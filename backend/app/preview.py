"""Renders generated maps to PNG, one per seed plus a contact sheet, for tuning and PR review.

    uv run python -m app.preview --kit town --shape organic --boundary forest --seeds 1-12

Images go to backend/output/previews/ (gitignored). They use the same draw() as the editor.
"""

import argparse
import math
from pathlib import Path
from random import Random
from typing import get_args

from PIL import Image, ImageDraw

from app.drawing import Drawing, draw
from app.generator import generate
from app.kits import ASSETS
from app.models import Boundary, Zone
from app.spec import DecorDensity, Kit, MapSpec, Shape, ZoneRequirement
from app.tileset import load_tileset
from app.validator import validate

OUTPUT = Path(__file__).resolve().parent.parent / "output" / "previews"
OBJECTS = [
    {"kind": "player_spawn", "count": 1},
    {"kind": "chest", "count": 2},
    {"kind": "cover", "count": 8},
]
BACKGROUND = (40, 40, 40, 255)
ZONE_OUTLINE = (255, 255, 255, 255)
GAP = 8
LABEL = 16


def parse_seeds(text: str) -> list[int]:
    """Seeds from "1-12", "3,7,9", or a mix like "1-4,10"."""
    seeds: list[int] = []
    for part in text.split(","):
        start, _, end = part.strip().partition("-")
        first, last = int(start), int(end or start)
        if last < first:
            raise ValueError(f"seed range {part.strip()} runs backwards")
        seeds.extend(range(first, last + 1))
    return seeds


def parse_zones(text: str) -> list[ZoneRequirement]:
    """Zones from "house:2,farm_plot:1", or "" for none."""
    zones = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        kind, _, count = part.partition(":")
        zones.append(ZoneRequirement.model_validate({"kind": kind, "count": int(count or 1)}))
    return zones


def outline_zones(image: Image.Image, zones: list[Zone], shift: int, scale: int = 2) -> None:
    """Outlines each zone, which otherwise draws as plain ground, as the editor's overlay does."""
    pen = ImageDraw.Draw(image)
    cell = load_tileset().catalog.tile_size * scale
    for zone in zones:
        left, top = zone.x * cell, (zone.y + shift) * cell
        box = (left, top, left + zone.width * cell - 1, top + zone.height * cell - 1)
        pen.rectangle(box, outline=ZONE_OUTLINE, width=scale)


def render(drawing: Drawing, scale: int = 2) -> Image.Image:
    """The drawing as an image: floor, then walls, then objects, each tile from the sheet."""
    catalog = load_tileset().catalog
    sheet = Image.open(ASSETS / catalog.image).convert("RGBA")
    size = catalog.tile_size

    def tile(sheet_id: int) -> Image.Image:
        x, y = sheet_id % catalog.columns * size, sheet_id // catalog.columns * size
        return sheet.crop((x, y, x + size, y + size))

    image = Image.new("RGBA", (drawing.width * size, drawing.height * size), BACKGROUND)
    for layer in (drawing.floor, drawing.decor, drawing.scenery, drawing.walls):
        for y, row in enumerate(layer):
            for x, sheet_id in enumerate(row):
                if sheet_id is not None:
                    image.alpha_composite(tile(sheet_id), (x * size, y * size))
    for obj in drawing.objects:
        if obj.tile is not None:
            image.alpha_composite(tile(obj.tile), (obj.x * size, obj.y * size))
    return image.resize((image.width * scale, image.height * scale), Image.Resampling.NEAREST)


def contact_sheet(images: dict[int, Image.Image]) -> Image.Image:
    """The images in a grid, each labeled with its seed."""
    columns = math.ceil(math.sqrt(len(images)))
    rows = math.ceil(len(images) / columns)
    cell_w = max(i.width for i in images.values()) + GAP
    cell_h = max(i.height for i in images.values()) + GAP + LABEL
    sheet = Image.new("RGBA", (columns * cell_w + GAP, rows * cell_h + GAP), BACKGROUND)
    pen = ImageDraw.Draw(sheet)
    for n, (seed, image) in enumerate(images.items()):
        x, y = GAP + n % columns * cell_w, GAP + n // columns * cell_h
        pen.text((x, y), f"seed {seed}", fill=(230, 230, 230, 255))
        sheet.alpha_composite(image, (x, y + LABEL))
    return sheet


def main(argv: list[str] | None = None) -> list[Path]:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kit", choices=get_args(Kit), default="town")
    parser.add_argument("--shape", choices=get_args(Shape), default="organic")
    parser.add_argument("--boundary", choices=get_args(Boundary), default="wall")
    parser.add_argument("--decor", choices=get_args(DecorDensity), default="none")
    parser.add_argument("--seeds", type=parse_seeds, default=parse_seeds("1-12"))
    parser.add_argument("--width", type=int, default=30)
    parser.add_argument("--height", type=int, default=20)
    parser.add_argument("--doors", type=int, default=2)
    parser.add_argument("--zones", type=parse_zones, default=[], help='e.g. "house:2,plaza:1"')
    parser.add_argument("--scale", type=int, default=2)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)

    spec = MapSpec(
        theme="preview",
        mood="preview",
        kit=args.kit,
        width=args.width,
        height=args.height,
        shape=args.shape,
        boundary=args.boundary,
        decor=args.decor,
        doors=args.doors,
        objects=OBJECTS,
        zones=args.zones,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"{args.kit}-{args.shape}-{args.boundary}"
    if args.decor != "none":
        stem += f"-{args.decor}"
    images = {}
    paths = []
    for seed in args.seeds:
        game_map = generate(spec, Random(seed))
        drawing = draw(game_map, args.kit)
        images[seed] = render(drawing, args.scale)
        outline_zones(images[seed], game_map.zones, drawing.shift, args.scale)
        paths.append(args.out / f"{stem}-seed{seed}.png")
        images[seed].save(paths[-1])
        codes = sorted({v.code for v in validate(game_map, spec)})
        print(paths[-1], f"({', '.join(codes)})" if codes else "")
    paths.append(args.out / f"{stem}-sheet.png")
    contact_sheet(images).save(paths[-1])
    print(paths[-1])
    return paths


if __name__ == "__main__":
    main()
