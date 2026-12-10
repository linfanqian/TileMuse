"""Unpack and clean raw tileset archives (e.g. Kenney zip packs) or directories."""

from __future__ import annotations

import io
import math
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tileset.scripts.sheet import SHEET_COLUMNS, TILE_SIZE

MAX_ENTRY_BYTES = 50 * 1024 * 1024  # 50 MiB cap per archive entry


@dataclass(frozen=True)
class VariantSource:
    """One discoverable tileset variant inside a zip or folder (e.g. 'Default', 'Monochrome')."""

    name: str
    prefix: str  # posix relative prefix inside zip/dir ("" for root)
    tilemap_packed: str | None = None
    tilemap_spaced: str | None = None
    tiles_dir: str | None = None
    tilesheet_txt: str | None = None
    tile_size: int | None = None
    spacing: int | None = None


@dataclass(frozen=True)
class IngestResult:
    """Cleaned 16x16 RGBA tiles reflowed into a 12-column strip."""

    variant: VariantSource
    tiles: list[Image.Image]
    sheet: Image.Image
    rows: int
    original_count: int
    dropped_empty: int
    dropped_duplicates: int
    source_indices: list[int]  # original tile index for each kept local ID


def _parse_tilesheet_txt(text: str) -> tuple[int | None, int | None]:
    """Parse Kenney's Tilesheet.txt for (tile_size, spacing)."""
    size_match = re.search(r"Tile size\s*[•:\-]\s*(\d+)\s*px", text, re.IGNORECASE)
    space_match = re.search(r"Space between tiles\s*[•:\-]\s*(\d+)\s*px", text, re.IGNORECASE)
    tile_size = int(size_match.group(1)) if size_match else None
    spacing = int(space_match.group(1)) if space_match else None
    return tile_size, spacing


def _read_bounded(stream: io.BufferedIOBase, limit: int, label: str) -> bytes:
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Archive entry {label!r} exceeds size limit ({limit} bytes)")
    return data


def _iter_entries(source: Path) -> tuple[list[str], callable]:
    """Return (posix_file_paths, read_bytes_fn) for a .zip file or directory."""
    if source.is_file() and source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as zf:
            files = [n for n in zf.namelist() if not n.endswith("/") and "__MACOSX" not in n]

        def reader(rel: str) -> bytes:
            with zipfile.ZipFile(source) as handle:
                info = handle.getinfo(rel)
                if info.file_size > MAX_ENTRY_BYTES:
                    raise ValueError(
                        f"Archive entry {rel!r} is {info.file_size} bytes "
                        f"(limit: {MAX_ENTRY_BYTES} bytes)"
                    )
                with handle.open(info) as stream:
                    return _read_bounded(stream, MAX_ENTRY_BYTES, rel)

        return sorted(files), reader

    if source.is_dir():
        files = sorted(p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file())

        def dir_reader(rel: str) -> bytes:
            path = source / rel
            if path.stat().st_size > MAX_ENTRY_BYTES:
                raise ValueError(f"File {rel!r} exceeds size limit ({MAX_ENTRY_BYTES} bytes)")
            return path.read_bytes()

        return files, dir_reader

    raise FileNotFoundError(f"Tileset source must be a .zip file or directory: {source}")


def discover_variants(source: Path) -> list[VariantSource]:
    """Find all tileset style variants in `source` (e.g. Default, Dot Matrix, Monochrome)."""
    files, reader = _iter_entries(source)
    groups: dict[str, dict[str, object]] = {}

    def bucket(prefix: str) -> dict[str, object]:
        return groups.setdefault(
            prefix,
            {
                "tilemap_packed": None,
                "tilemap_spaced": None,
                "tiles_dir": None,
                "tilesheet_txt": None,
            },
        )

    for rel in files:
        lower = rel.lower()
        parts = rel.split("/")
        fname = parts[-1].lower()
        parent = "/".join(parts[:-1])

        if fname == "tilesheet.txt":
            bucket(parent)["tilesheet_txt"] = rel
        elif fname.endswith(".png"):
            if len(parts) >= 2 and parts[-2].lower() == "tilemap":
                prefix = "/".join(parts[:-2])
                if "packed" in fname:
                    bucket(prefix)["tilemap_packed"] = rel
                elif bucket(prefix)["tilemap_spaced"] is None:
                    bucket(prefix)["tilemap_spaced"] = rel
            elif len(parts) >= 2 and parts[-2].lower() == "tiles":
                prefix = "/".join(parts[:-2])
                bucket(prefix)["tiles_dir"] = "/".join(parts[:-1])
            elif "tilemap" in fname or "tilesheet" in fname:
                if "packed" in fname:
                    bucket(parent)["tilemap_packed"] = rel
                elif bucket(parent)["tilemap_spaced"] is None:
                    bucket(parent)["tilemap_spaced"] = rel
        elif lower.endswith(".png"):
            continue

    variants: list[VariantSource] = []
    for prefix, info in sorted(groups.items()):
        if not (info["tilemap_packed"] or info["tilemap_spaced"] or info["tiles_dir"]):
            continue
        tile_size: int | None = None
        spacing: int | None = None
        if info["tilesheet_txt"]:
            txt = reader(str(info["tilesheet_txt"])).decode("utf-8", errors="replace")
            tile_size, spacing = _parse_tilesheet_txt(txt)
        name = prefix.split("/")[-1] if prefix else source.stem
        variants.append(
            VariantSource(
                name=name,
                prefix=prefix,
                tilemap_packed=info["tilemap_packed"],  # type: ignore[arg-type]
                tilemap_spaced=info["tilemap_spaced"],  # type: ignore[arg-type]
                tiles_dir=info["tiles_dir"],  # type: ignore[arg-type]
                tilesheet_txt=info["tilesheet_txt"],  # type: ignore[arg-type]
                tile_size=tile_size,
                spacing=spacing,
            )
        )

    if not variants:
        raise ValueError(f"No tileset images found in {source}")
    return variants


def _slice_sheet(image: Image.Image, tile_size: int, spacing: int) -> list[Image.Image]:
    rgba = image.convert("RGBA")
    w, h = rgba.size
    step = tile_size + spacing
    cols = (w + spacing) // step
    rows = (h + spacing) // step
    if cols <= 0 or rows <= 0:
        raise ValueError(f"Image {rgba.size} is too small for tile_size={tile_size}")
    tiles: list[Image.Image] = []
    for row in range(rows):
        for col in range(cols):
            x = col * step
            y = row * step
            if x + tile_size <= w and y + tile_size <= h:
                tiles.append(rgba.crop((x, y, x + tile_size, y + tile_size)))
    return tiles


def _is_empty_tile(tile: Image.Image) -> bool:
    alpha = tile.getchannel("A")
    return alpha.getbbox() is None


def extract_tiles(
    source: Path,
    variant: VariantSource,
    *,
    drop_empty: bool = True,
    drop_duplicates: bool = False,
    resize_to: int | None = None,
) -> IngestResult:
    """Extract, clean, and reflow tiles from `variant` into a 12-column 16x16 RGBA strip."""
    files, reader = _iter_entries(source)
    tile_size = variant.tile_size or TILE_SIZE

    raw_tiles: list[Image.Image] = []
    if variant.tilemap_packed:
        img = Image.open(io.BytesIO(reader(variant.tilemap_packed)))
        raw_tiles = _slice_sheet(img, tile_size=tile_size, spacing=0)
    elif variant.tilemap_spaced:
        img = Image.open(io.BytesIO(reader(variant.tilemap_spaced)))
        spacing = (
            variant.spacing
            if variant.spacing is not None
            else (1 if (img.width + 1) % (tile_size + 1) == 0 else 0)
        )
        raw_tiles = _slice_sheet(img, tile_size=tile_size, spacing=spacing)
    elif variant.tiles_dir:
        prefix = variant.tiles_dir.rstrip("/") + "/"
        tile_files = [f for f in files if f.startswith(prefix) and f.lower().endswith(".png")]
        for tf in tile_files:
            raw_tiles.append(Image.open(io.BytesIO(reader(tf))).convert("RGBA"))
    else:
        raise ValueError(f"Variant {variant.name!r} has no readable image source")

    if not raw_tiles:
        raise ValueError(f"No tiles extracted from variant {variant.name!r}")

    kept: list[Image.Image] = []
    source_indices: list[int] = []
    seen_pixels: set[bytes] = set()
    dropped_empty = 0
    dropped_duplicates = 0

    for idx, tile in enumerate(raw_tiles):
        if tile.size != (TILE_SIZE, TILE_SIZE):
            if resize_to == TILE_SIZE:
                tile = tile.resize((TILE_SIZE, TILE_SIZE), Image.Resampling.NEAREST)
            else:
                raise ValueError(
                    f"Tile {idx} is {tile.size}, expected {(TILE_SIZE, TILE_SIZE)} "
                    "(pass resize_to=16 to resize with nearest-neighbor)"
                )
        if drop_empty and _is_empty_tile(tile):
            dropped_empty += 1
            continue
        raw_bytes = tile.tobytes()
        if drop_duplicates and raw_bytes in seen_pixels:
            dropped_duplicates += 1
            continue
        seen_pixels.add(raw_bytes)
        kept.append(tile)
        source_indices.append(idx)

    if not kept:
        raise ValueError(f"All {len(raw_tiles)} tiles in {variant.name!r} were empty")

    rows = math.ceil(len(kept) / SHEET_COLUMNS)
    strip = Image.new("RGBA", (SHEET_COLUMNS * TILE_SIZE, rows * TILE_SIZE), (0, 0, 0, 0))
    for i, tile in enumerate(kept):
        col = i % SHEET_COLUMNS
        row = i // SHEET_COLUMNS
        strip.paste(tile, (col * TILE_SIZE, row * TILE_SIZE))

    return IngestResult(
        variant=variant,
        tiles=kept,
        sheet=strip,
        rows=rows,
        original_count=len(raw_tiles),
        dropped_empty=dropped_empty,
        dropped_duplicates=dropped_duplicates,
        source_indices=source_indices,
    )


def render_numbered_grid(
    tiles: list[Image.Image],
    *,
    scale: int = 3,
    cols: int = SHEET_COLUMNS,
) -> Image.Image:
    """Render a numbered contact grid of local tile IDs for visual inspection and LLM labeling."""
    cell = TILE_SIZE * scale
    label_h = 16
    pad = 6
    rows = math.ceil(len(tiles) / cols)
    width = cols * (cell + pad) + pad
    height = rows * (cell + label_h + pad) + pad

    canvas = Image.new("RGBA", (width, height), (36, 38, 44, 255))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    for idx, tile in enumerate(tiles):
        c = idx % cols
        r = idx // cols
        x = pad + c * (cell + pad)
        y = pad + r * (cell + label_h + pad)
        draw.rectangle([x, y, x + cell - 1, y + cell - 1], fill=(56, 60, 68, 255))
        scaled = tile.resize((cell, cell), Image.Resampling.NEAREST)
        canvas.alpha_composite(scaled, (x, y))
        draw.text((x + 2, y + cell + 2), str(idx), fill=(230, 232, 238, 255), font=font)

    return canvas.convert("RGB")
