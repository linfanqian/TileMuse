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
        (stage / "catalog.yaml").write_text(catalog_text, encoding="utf-8", newline="\n")
        (stage / "kits.yaml").write_text(kits_text, encoding="utf-8", newline="\n")
        _validate_staged(stage)
        for name in ("catalog.yaml", "kits.yaml"):
            shutil.copy2(stage / name, root / name)
        dest_sheet = root / "tilesheet.png"
        if not _same_image_pixels(dest_sheet, merged_sheet):
            shutil.copy2(stage / "tilesheet.png", dest_sheet)
    return packs


def _same_image_pixels(path: Path, image: Image.Image) -> bool:
    if not path.is_file():
        return False
    try:
        with Image.open(path) as existing:
            rgba = existing.convert("RGBA")
            return rgba.size == image.size and rgba.tobytes() == image.tobytes()
    except OSError:
        return False


def existing_catalog_entries(root: Path = TILESET_ROOT) -> dict[str, dict[str, Any]]:
    """Return `{name: entry_dict}` for all catalog entries currently installed across all packs."""
    entries: dict[str, dict[str, Any]] = {}
    for pack in load_packs(root):
        for entry in _load_pack_entries(pack):
            entries[str(entry["name"])] = entry
    return entries


def existing_kit_definitions(root: Path = TILESET_ROOT) -> dict[str, dict[str, Any]]:
    """Return `{kit_name: kit_dict}` for all kits currently under `root/kits/`."""
    kits: dict[str, dict[str, Any]] = {}
    for kit_file in sorted((root / "kits").glob("*.yaml")):
        data = yaml.safe_load(kit_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            kits[kit_file.stem] = data
    return kits


_KIT_SCALAR_TILE_FIELDS = (
    "floor",
    "floor_shadow_top",
    "dirt",
    "paving",
    "face_end_left",
    "face_end_right",
    "inner_face_left",
    "inner_face_right",
)
_KIT_LIST_TILE_FIELDS = ("grass",)
_KIT_MAP_TILE_FIELDS = (
    "dirt_edges",
    "walls",
    "forest",
    "doors",
    "house",
    "tilled",
    "gate_posts",
    "animals",
    "decor",
    "props",
)
_KIT_MAP_LIST_TILE_FIELDS = ("crops", "objects")


def _kit_tile_names(kit_data: dict[str, Any]) -> set[str]:
    """Extract only catalog tile names referenced by a kit dict (never prop/decor/zone keys)."""
    names: set[str] = set()
    for field in _KIT_SCALAR_TILE_FIELDS:
        val = kit_data.get(field)
        if isinstance(val, str):
            names.add(val)
    for field in _KIT_LIST_TILE_FIELDS:
        val = kit_data.get(field)
        if isinstance(val, list):
            names.update(v for v in val if isinstance(v, str))
    for field in _KIT_MAP_TILE_FIELDS:
        mapping = kit_data.get(field)
        if isinstance(mapping, dict):
            names.update(v for v in mapping.values() if isinstance(v, str))
    for field in _KIT_MAP_LIST_TILE_FIELDS:
        mapping = kit_data.get(field)
        if isinstance(mapping, dict):
            for v in mapping.values():
                if isinstance(v, str):
                    names.add(v)
                elif isinstance(v, list):
                    names.update(item for item in v if isinstance(item, str))
    return names


def find_pack_references(
    root: Path,
    pack_name: str,
    *,
    exclude_kits: set[str] | None = None,
) -> dict[str, list[str]]:
    """Find other kits under `root/kits/` that reference tiles defined in `pack_name`."""
    packs = {p.name: p for p in load_packs(root)}
    if pack_name not in packs:
        raise KeyError(f"Pack {pack_name!r} is not installed")
    pack = packs[pack_name]
    pack_tiles = {str(e["name"]) for e in _load_pack_entries(pack)}
    skip = exclude_kits or set()

    refs: dict[str, list[str]] = {}
    for kit_file in sorted((root / "kits").glob("*.yaml")):
        kit_name = kit_file.stem
        if kit_name in skip:
            continue
        data = yaml.safe_load(kit_file.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            continue
        used = sorted(_kit_tile_names(data) & pack_tiles)
        if used:
            refs[kit_name] = used
    return refs


def install_pack(
    root: Path,
    *,
    pack_name: str,
    sheet_image: Image.Image,
    rows: int,
    entries: list[dict[str, Any]],
    kit_name: str | None,
    kit_dict: dict[str, Any] | None,
    source: str,
    builtin: bool = False,
) -> list[PackInfo]:
    """Install a new pack (and optional kit) into `root` and rebuild, rolling back on failure."""
    from tileset.scripts.verify import restore_tileset, snapshot_tileset

    pack_dir = root / "packs" / pack_name
    if pack_dir.exists():
        raise FileExistsError(f"Pack {pack_name!r} already exists at {pack_dir}")
    if kit_name and (root / "kits" / f"{kit_name}.yaml").exists():
        raise FileExistsError(f"Kit {kit_name!r} already exists")

    existing = load_packs(root)
    next_order = max((p.order for p in existing), default=0) + 1

    with tempfile.TemporaryDirectory() as backup_tmp:
        backup = Path(backup_tmp)
        snapshot_tileset(root, backup)
        try:
            pack_dir.mkdir(parents=True, exist_ok=True)
            sheet_image.save(pack_dir / "sheet.png")
            meta = {
                "name": pack_name,
                "order": next_order,
                "builtin": builtin,
                "tile_size": TILE_SIZE,
                "columns": SHEET_COLUMNS,
                "rows": rows,
                "kits": [kit_name] if kit_name else [],
                "source": source,
            }
            (pack_dir / "meta.yaml").write_text(dump_yaml(meta), encoding="utf-8", newline="\n")
            (pack_dir / "catalog.yaml").write_text(
                dump_yaml({"entries": entries}), encoding="utf-8", newline="\n"
            )
            if kit_name and kit_dict is not None:
                (root / "kits" / f"{kit_name}.yaml").write_text(
                    dump_yaml(kit_dict), encoding="utf-8", newline="\n"
                )
            return rebuild(root)
        except Exception:
            restore_tileset(root, backup)
            raise


def uninstall_pack(
    root: Path,
    pack_name: str,
    *,
    force: bool = False,
) -> tuple[PackInfo, list[str]]:
    """Uninstall `pack_name` and its owned kits, rebuild, and roll back on failure."""
    from tileset.scripts.verify import restore_tileset, snapshot_tileset

    packs = {p.name: p for p in load_packs(root)}
    if pack_name not in packs:
        raise KeyError(f"Pack {pack_name!r} is not installed")
    pack = packs[pack_name]

    if pack.builtin and not force:
        raise PermissionError(
            f"Pack {pack_name!r} is a built-in pack; pass --force to uninstall it."
        )

    owned_kits = set(pack.kits)
    refs = find_pack_references(root, pack_name, exclude_kits=owned_kits)
    if refs:
        summary = "; ".join(f"{k} ({', '.join(tiles)})" for k, tiles in refs.items())
        raise ValueError(
            f"Cannot uninstall {pack_name!r}: other kits still reference its tiles: {summary}. "
            "Uninstall or update those kits first."
        )

    if len(packs) <= 1:
        raise ValueError("Cannot uninstall the last remaining tileset pack")

    with tempfile.TemporaryDirectory() as backup_tmp:
        backup = Path(backup_tmp)
        snapshot_tileset(root, backup)
        try:
            shutil.rmtree(pack.directory)
            removed_kits: list[str] = []
            for kit_name in sorted(owned_kits):
                kit_file = root / "kits" / f"{kit_name}.yaml"
                if kit_file.is_file():
                    kit_file.unlink()
                    removed_kits.append(kit_name)
            rebuild(root)
            return pack, removed_kits
        except Exception:
            restore_tileset(root, backup)
            raise
