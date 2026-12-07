from random import Random

import pytest
from PIL import Image

from app.drawing import draw
from app.generator import generate
from app.models import Zone
from app.preview import (
    BACKGROUND,
    ZONE_OUTLINE,
    contact_sheet,
    main,
    outline_zones,
    parse_seeds,
    parse_zones,
    render,
)


def test_parse_seeds_reads_ranges_and_lists():
    assert parse_seeds("1-3") == [1, 2, 3]
    assert parse_seeds("4,9") == [4, 9]
    assert parse_seeds("1-2,7") == [1, 2, 7]


def test_parse_seeds_rejects_a_backwards_range():
    with pytest.raises(ValueError, match="backwards"):
        parse_seeds("12-1")


def test_render_draws_every_tile_of_the_drawing(make_spec):
    spec = make_spec(kit="town", objects=[{"kind": "player_spawn", "count": 1}])
    drawing = draw(generate(spec, Random(1)), "town")
    image = render(drawing, scale=2)
    assert image.size == (drawing.width * 32, drawing.height * 32)
    assert image.getpixel((image.width // 2, image.height // 2)) != BACKGROUND
    assert len(image.getcolors(maxcolors=1 << 16)) > 2


def test_contact_sheet_fits_every_image():
    images = {seed: Image.new("RGBA", (40, 30)) for seed in range(5)}
    sheet = contact_sheet(images)
    assert sheet.width >= 3 * 40 and sheet.height >= 2 * 30


def test_main_writes_a_png_per_seed_and_a_sheet(tmp_path):
    paths = main(
        [
            "--kit",
            "town",
            "--shape",
            "organic",
            "--boundary",
            "forest",
            "--seeds",
            "1-2",
            "--width",
            "16",
            "--height",
            "12",
            "--out",
            str(tmp_path),
        ]
    )
    assert [p.name for p in paths] == [
        "town-organic-forest-seed1.png",
        "town-organic-forest-seed2.png",
        "town-organic-forest-sheet.png",
    ]
    assert all(p.is_file() for p in paths)


def test_parse_zones():
    zones = parse_zones("house:2, plaza")
    assert [(z.kind, z.count) for z in zones] == [("house", 2), ("plaza", 1)]
    assert parse_zones("") == []


def test_zone_outline_marks_its_edge():
    image = Image.new("RGBA", (128, 128), BACKGROUND)
    outline_zones(image, [Zone(kind="plaza", x=1, y=0, width=2, height=2)], shift=1, scale=2)
    assert image.getpixel((32, 32)) == ZONE_OUTLINE  # Top-left corner, one row down.
    assert image.getpixel((48, 48)) == BACKGROUND  # Inside.
    assert image.getpixel((8, 8)) == BACKGROUND
