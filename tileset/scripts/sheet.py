"""Deterministic merger for per-pack and per-kit tileset sources.

Reads `tileset/packs/<pack>/{meta.yaml,catalog.yaml,sheet.png}` and
`tileset/kits/<kit>.yaml`, and writes the merged runtime artifacts:
`tileset/tilesheet.png`, `tileset/catalog.yaml`, and `tileset/kits.yaml`.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from PIL import Image

TILESET_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TILESET_ROOT.parent
TILE_SIZE = 16
SHEET_COLUMNS = 12


def _validate_staged(stage_dir: Path) -> None:
    """Validate staged artifacts in a fresh Python process so dynamic Literal kinds
    (Kit, PropKind, DecorKind, ZoneKind, etc.) are loaded from the staged kits.yaml."""
    code = (
        "import sys; from pathlib import Path; "
        "sys.path.insert(0, sys.argv[1]); "
        "import app.kits; app.kits.ASSETS = Path(sys.argv[2]); "
        "from app.tileset import load_tileset; load_tileset()"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code, str(REPO_ROOT / "backend"), str(stage_dir)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise ValueError(f"Tileset validation failed:\n{detail}")


@dataclass(frozen=True)
class PackInfo:
    name: str
    order: int
    builtin: bool
    tile_size: int
    columns: int
    rows: int
    kits: tuple[str, ...]
    source: str
    directory: Path
    row_start: int = 0

    @property
    def id_start(self) -> int:
        return self.row_start * self.columns

    @property
    def id_end(self) -> int:
        return (self.row_start + self.rows) * self.columns


def dump_yaml(data: Any) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)


def load_packs(root: Path = TILESET_ROOT) -> list[PackInfo]:
    """Load all pack metadata under `root/packs/`, ordered deterministically with row offsets."""
    packs_dir = root / "packs"
    if not packs_dir.is_dir():
        raise FileNotFoundError(f"Packs directory not found: {packs_dir}")

    raw_packs: list[PackInfo] = []
    for meta_path in sorted(packs_dir.glob("*/meta.yaml")):
        pack_dir = meta_path.parent
        meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
        name = str(meta.get("name") or pack_dir.name)
        if name != pack_dir.name:
            raise ValueError(f"Pack name {name!r} does not match directory {pack_dir.name!r}")
        tile_size = int(meta.get("tile_size", TILE_SIZE))
        columns = int(meta.get("columns", SHEET_COLUMNS))
        rows = int(meta["rows"])
        if tile_size != TILE_SIZE:
            raise ValueError(f"Pack {name!r} has tile_size={tile_size}, expected {TILE_SIZE}")
        if columns != SHEET_COLUMNS:
            raise ValueError(f"Pack {name!r} has columns={columns}, expected {SHEET_COLUMNS}")
        if rows <= 0:
            raise ValueError(f"Pack {name!r} must have rows > 0, got {rows}")

        raw_packs.append(
            PackInfo(
                name=name,
                order=int(meta.get("order", 1000)),
                builtin=bool(meta.get("builtin", False)),
                tile_size=tile_size,
                columns=columns,
                rows=rows,
                kits=tuple(meta.get("kits") or ()),
                source=str(meta.get("source") or ""),
                directory=pack_dir,
            )
        )

    if not raw_packs:
        raise ValueError(f"No packs found under {packs_dir}")

    raw_packs.sort(key=lambda p: (p.order, p.name))

    positioned: list[PackInfo] = []
    row_cursor = 0
    for pack in raw_packs:
        positioned.append(
            PackInfo(
                name=pack.name,
                order=pack.order,
                builtin=pack.builtin,
                tile_size=pack.tile_size,
                columns=pack.columns,
                rows=pack.rows,
                kits=pack.kits,
                source=pack.source,
                directory=pack.directory,
                row_start=row_cursor,
            )
        )
        row_cursor += pack.rows
    return positioned


def _load_pack_entries(pack: PackInfo) -> list[dict[str, Any]]:
    catalog_path = pack.directory / "catalog.yaml"
    data = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    entries = data.get("entries") or []
    max_local_id = pack.rows * pack.columns
    offset = pack.id_start
    shifted: list[dict[str, Any]] = []
    for raw in entries:
        entry = dict(raw)
        local_id = int(entry["id"])
        if not (0 <= local_id < max_local_id):
            raise ValueError(
                f"Pack {pack.name!r} entry {entry.get('name')!r} has out-of-range id {local_id}"
            )
        entry["id"] = local_id + offset
        if entry.get("parts") is not None:
            parts = [int(p) for p in entry["parts"]]
            for p in parts:
                if not (0 <= p < max_local_id):
                    raise ValueError(
                        f"Pack {pack.name!r} entry {entry.get('name')!r} has out-of-range part {p}"
                    )
            entry["parts"] = [p + offset for p in parts]
        shifted.append(entry)
    return shifted


def _load_kits(root: Path, packs: list[PackInfo]) -> dict[str, Any]:
    kits_dir = root / "kits"
    if not kits_dir.is_dir():
        raise FileNotFoundError(f"Kits directory not found: {kits_dir}")

    files = {p.stem: p for p in sorted(kits_dir.glob("*.yaml"))}
    ordered_names: list[str] = []
    for pack in packs:
        for kit_name in pack.kits:
            if kit_name in files and kit_name not in ordered_names:
                ordered_names.append(kit_name)
    for kit_name in sorted(files):
        if kit_name not in ordered_names:
            ordered_names.append(kit_name)

    merged: dict[str, Any] = {}
    for kit_name in ordered_names:
        data = yaml.safe_load(files[kit_name].read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Kit file {files[kit_name]} must contain a YAML mapping")
        merged[kit_name] = data
    return merged


def rebuild(root: Path = TILESET_ROOT) -> list[PackInfo]:
    """Rebuild merged `tilesheet.png`, `catalog.yaml`, and `kits.yaml` from `packs/` and `kits/`.

    Raises on invalid pack/kit data without leaving partially written artifacts behind.
    """
    packs = load_packs(root)
    total_rows = sum(p.rows for p in packs)
    merged_sheet = Image.new(
        "RGBA", (SHEET_COLUMNS * TILE_SIZE, total_rows * TILE_SIZE), (0, 0, 0, 0)
    )

    merged_entries: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for pack in packs:
        sheet_path = pack.directory / "sheet.png"
        sub = Image.open(sheet_path).convert("RGBA")
        expected_size = (pack.columns * pack.tile_size, pack.rows * pack.tile_size)
        if sub.size != expected_size:
            raise ValueError(
                f"Pack {pack.name!r} sheet.png is {sub.size}, expected {expected_size}"
            )
        merged_sheet.paste(sub, (0, pack.row_start * TILE_SIZE))

        for entry in _load_pack_entries(pack):
            name = entry["name"]
            if name in seen_names:
                raise ValueError(f"Duplicate catalog entry name {name!r} in pack {pack.name!r}")
            seen_names.add(name)
            merged_entries.append(entry)

    merged_catalog = {
        "image": "tilesheet.png",
        "tile_size": TILE_SIZE,
        "columns": SHEET_COLUMNS,
        "rows": total_rows,
        "entries": merged_entries,
    }
    merged_kits = _load_kits(root, packs)

    catalog_text = (
        "# Generated by `python -m tileset.scripts rebuild` from tileset/packs/*/catalog.yaml.\n"
        + dump_yaml(merged_catalog)
    )
    kits_text = (
        "# Generated by `python -m tileset.scripts rebuild` from tileset/kits/*.yaml.\n"
        + dump_yaml(merged_kits)
    )

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        merged_sheet.save(stage / "tilesheet.png")
        (stage / "catalog.yaml").write_text(catalog_text, encoding="utf-8")
        (stage / "kits.yaml").write_text(kits_text, encoding="utf-8")
        _validate_staged(stage)
        for name in ("tilesheet.png", "catalog.yaml", "kits.yaml"):
            shutil.copy2(stage / name, root / name)
    return packs
