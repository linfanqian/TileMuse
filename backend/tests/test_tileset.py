import struct
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from app.kits import read_kits, zone_size
from app.models import AnimalKind, CropPlant, DecorKind, PropKind
from app.spec import ObjectKind, ZoneKind
from app.tileset import (
    ASSETS,
    OBJECT_TILE_KINDS,
    Catalog,
    Kind,
    ThemeKit,
    TileEntry,
    Tileset,
    load_tileset,
)


def entry(name: str = "tile", **overrides: Any) -> dict[str, Any]:
    return {
        "id": 0,
        "name": name,
        "kind": "floor",
        "themes": ["dungeon"],
        "blocking": False,
        "confidence": "high",
        **overrides,
    }


def catalog(*entries: dict[str, Any]) -> dict[str, Any]:
    return {
        "image": "tilesheet.png",
        "tile_size": 16,
        "columns": 4,
        "rows": 2,
        "entries": list(entries),
    }


def tiles(**overrides: Any) -> list[dict[str, Any]]:
    """One catalog entry per kind, named after its kind, each on its own tile. Walls and objects
    block, since the kit below uses `object` only for kinds that block."""
    return [
        entry(kind, kind=kind, id=i, blocking=kind in ("wall", "object"), **overrides)
        for i, kind in enumerate(get_args(Kind))
    ]


def kit(**overrides: Any) -> dict[str, Any]:
    """A complete kit that uses the entries from `tiles`."""
    pieces = ("top", "bottom", "left", "right")
    corners = ("corner_tl", "corner_tr", "corner_bl", "corner_br")
    corners += ("inner_tl", "inner_tr", "inner_bl", "inner_br")
    return {
        "description": "a kit",
        "floor": "floor",
        "walls": dict.fromkeys(pieces + corners, "wall"),
        "doors": dict.fromkeys(pieces, "door"),
        "objects": dict(OBJECT_TILE_KINDS),
        **overrides,
    }


def test_load_tileset_keeps_the_first_kits():
    assert {"dungeon", "town", "farm", "factory"} <= set(load_tileset().kits)


def test_sheet_image_matches_catalog():
    sheet = load_tileset().catalog
    with (ASSETS / sheet.image).open("rb") as image:
        header = image.read(24)
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", header[16:24])
    assert (width, height) == (sheet.columns * sheet.tile_size, sheet.rows * sheet.tile_size)


def test_valid_tileset_passes():
    Tileset(catalog=catalog(*tiles()), kits={"dungeon": kit()})


def test_entry_rejects_wrong_part_count():
    with pytest.raises(ValidationError, match="2 parts"):
        TileEntry(**entry(footprint=(1, 3), parts=[0, 1]))


def test_entry_rejects_multi_cell_without_parts():
    with pytest.raises(ValidationError, match="0 parts for a 2x2 entry"):
        TileEntry(**entry(footprint=(2, 2)))


def test_catalog_rejects_duplicate_name():
    with pytest.raises(ValidationError, match="unique: tile"):
        Catalog(**catalog(entry(), entry()))


@pytest.mark.parametrize("tiles", [{"id": 8}, {"footprint": (2, 1), "parts": [0, 8]}])
def test_catalog_rejects_id_outside_sheet(tiles):
    with pytest.raises(ValidationError, match="outside"):
        Catalog(**catalog(entry(**tiles)))


def test_kit_rejects_missing_description():
    no_description = {k: v for k, v in kit().items() if k != "description"}
    with pytest.raises(ValidationError, match="description"):
        ThemeKit(**no_description)


def test_kit_rejects_missing_wall_piece():
    walls = kit()["walls"]
    del walls["corner_br"]
    with pytest.raises(ValidationError, match="missing wall piece: corner_br"):
        ThemeKit(**kit(walls=walls))


def test_kit_rejects_missing_door_side():
    doors = kit()["doors"]
    del doors["left"]
    with pytest.raises(ValidationError, match="missing door side: left"):
        ThemeKit(**kit(doors=doors))


def test_kit_rejects_missing_object_kind():
    objects = kit()["objects"]
    del objects[ObjectKind.KEY]
    with pytest.raises(ValidationError, match="missing object kind: key"):
        ThemeKit(**kit(objects=objects))


def test_every_object_kind_has_a_tile_kind():
    assert set(OBJECT_TILE_KINDS) == set(ObjectKind)


def test_tileset_rejects_unknown_tile_name():
    with pytest.raises(ValidationError, match="no catalog entry named nope"):
        Tileset(catalog=catalog(*tiles()), kits={"dungeon": kit(floor="nope")})


def test_tileset_rejects_unreviewed_tile():
    with pytest.raises(ValidationError, match="has not been reviewed"):
        Tileset(catalog=catalog(*tiles(confidence="medium")), kits={"dungeon": kit()})


@pytest.mark.parametrize(
    ("slot", "message"),
    [
        ({"floor": "object"}, "object is object, not floor"),
        ({"floor_shadow_top": "wall"}, "wall is wall, not floor"),
        ({"face_end_left": "floor"}, "floor is floor, not wall"),
        ({"face_end_right": "door"}, "door is door, not wall"),
        ({"walls": {**kit()["walls"], "left": "door"}}, "door is door, not wall"),
        ({"doors": {**kit()["doors"], "top": "wall"}}, "wall is wall, not door"),
        ({"objects": {**kit()["objects"], ObjectKind.KEY: "object"}}, "object is object, not item"),
        (
            {"objects": {**kit()["objects"], ObjectKind.GUARD: "item"}},
            "item is item, not character",
        ),
    ],
)
def test_tileset_rejects_tile_of_wrong_kind(slot, message):
    with pytest.raises(ValidationError, match=message):
        Tileset(catalog=catalog(*tiles()), kits={"dungeon": kit(**slot)})


def test_tileset_allows_tile_from_another_pack():
    knight = entry("knight", kind="character", themes=["dungeon"])
    objects = {**kit()["objects"], ObjectKind.GUARD: "knight"}
    Tileset(catalog=catalog(*tiles(), knight), kits={"town": kit(objects=objects)})


def test_tileset_rejects_multi_cell_object():
    wide = entry("wide", kind="object", footprint=(2, 1), parts=[0, 1])
    objects = {**kit()["objects"], ObjectKind.CHEST: "wide"}
    with pytest.raises(ValidationError, match="chest tile wide must fill one cell"):
        Tileset(catalog=catalog(*tiles(), wide), kits={"dungeon": kit(objects=objects)})


@pytest.mark.parametrize(
    ("name", "blocking"),
    [("object", False), ("item", True)],  # Chest and cover use "object"; key uses "item".
)
def test_tileset_rejects_object_tile_that_disagrees_with_the_game(name, blocking):
    # The generator and validator decide what blocks by object kind, so the tile must agree.
    flipped = [{**e, "blocking": blocking} if e["name"] == name else e for e in tiles()]
    with pytest.raises(ValidationError, match=f"tile {name} must have blocking {not blocking}"):
        Tileset(catalog=catalog(*flipped), kits={"dungeon": kit()})


@pytest.mark.parametrize(("name", "role"), [("wall", "wall"), ("floor", "floor or door")])
def test_tileset_rejects_catalog_flag_that_disagrees_with_the_kit(name, role):
    flipped = [{**e, "blocking": not e["blocking"]} if e["name"] == name else e for e in tiles()]
    with pytest.raises(ValidationError, match=f"{name} is a {role}"):
        Tileset(catalog=catalog(*flipped), kits={"dungeon": kit()})


def test_tileset_rejects_tile_that_both_blocks_and_is_walked_on():
    # The opening's ends stand where walls are, but its first part is the floor's tile.
    opening = entry("opening", kind="door", footprint=(3, 1), parts=[0, 2, 1])
    doors = {**kit()["doors"], "bottom": "opening"}
    with pytest.raises(ValidationError, match=r"tiles \[0\] both block and can be walked on"):
        Tileset(catalog=catalog(*tiles(), opening), kits={"dungeon": kit(doors=doors)})


@pytest.mark.parametrize("slot", ["grass", "dirt"])
def test_tileset_rejects_ground_that_shares_a_wall_tile(slot):
    wall_id = get_args(Kind).index("wall")
    meadow = entry("meadow", id=wall_id)
    ground = {"grass": ["meadow"]} if slot == "grass" else {"dirt": "meadow"}
    with pytest.raises(ValidationError, match=rf"tiles \[{wall_id}\] both block"):
        Tileset(catalog=catalog(*tiles(), meadow), kits={"dungeon": kit(**ground)})


def test_blocking_tiles_follow_how_the_kit_uses_them():
    # Tile 1 is a wall here, though a walkable entry elsewhere shares it.
    end = entry("end", kind="decor", id=1)
    opening = entry("opening", kind="door", footprint=(3, 1), parts=[1, 0, 1])
    doors = {**kit()["doors"], "left": "opening"}
    tileset = Tileset(catalog=catalog(*tiles(), end, opening), kits={"dungeon": kit(doors=doors)})
    # Wall (1) and object (3) block; the opening's middle (floor, 0) and the door (2) don't.
    assert tileset.blocking_tiles("dungeon") == [1, 3]


HOUSE_PIECES = (
    "roof_l", "roof", "roof_r", "roof_vent", "eave_l", "eave", "eave_r",
    "wall_l", "wall", "wall_r", "window",
)  # fmt: skip


def test_kit_rejects_missing_house_piece():
    with pytest.raises(ValidationError, match="missing house piece: roof_l"):
        ThemeKit.model_validate(kit(house={"roof": "wall"}))


def test_house_walls_block_and_its_door_does_not():
    house = {**dict.fromkeys(HOUSE_PIECES, "wall"), "door": "door"}
    tileset = Tileset(catalog=catalog(*tiles()), kits={"dungeon": kit(house=house)})
    assert tileset.blocking_tiles("dungeon") == [1, 3]
    shut = entry("shut", kind="door", id=2, blocking=True)
    with pytest.raises(ValidationError, match="house door shut must have blocking False"):
        Tileset(
            catalog=catalog(*tiles(), shut), kits={"dungeon": kit(house={**house, "door": "shut"})}
        )


def test_tileset_rejects_multi_cell_house_piece():
    wide = entry("wide", kind="wall", blocking=True, footprint=(2, 1), parts=[1, 1])
    house = {**dict.fromkeys(HOUSE_PIECES, "wall"), "roof": "wide", "door": "door"}
    with pytest.raises(ValidationError, match="roof tile wide must fill one cell"):
        Tileset(catalog=catalog(*tiles(), wide), kits={"dungeon": kit(house=house)})


def test_kit_rejects_missing_tilled_piece_and_crops_without_every_stage():
    with pytest.raises(ValidationError, match="missing tilled piece: t"):
        ThemeKit.model_validate(kit(tilled={"v": "floor"}))
    with pytest.raises(ValidationError, match="corn needs 3 growth stages, not 2"):
        ThemeKit.model_validate(kit(crops={"corn": ["decor", "decor"]}))


def test_tilled_rows_and_crops_are_walked_on():
    tilled = dict.fromkeys(("t", "v", "b", "l", "h", "r", "single"), "floor")
    farm = kit(tilled=tilled, crops={"corn": ["decor"] * 3})
    tileset = Tileset(catalog=catalog(*tiles()), kits={"dungeon": farm})
    decor = next(i for i, kind in enumerate(get_args(Kind)) if kind == "decor")
    assert decor not in tileset.blocking_tiles("dungeon")
    weeds = entry("weeds", kind="decor", id=decor, blocking=True)
    with pytest.raises(ValidationError, match="weeds is a floor or door, so blocking must be"):
        Tileset(
            catalog=catalog(*tiles(), weeds),
            kits={"dungeon": kit(crops={"corn": ["weeds"] * 3})},
        )


def test_kit_rejects_a_missing_gate_post():
    with pytest.raises(ValidationError, match="missing gate post: right"):
        ThemeKit.model_validate(kit(gate_posts={"left": "wall"}))


def test_gate_posts_block_and_animals_are_walked_on():
    character = next(i for i, kind in enumerate(get_args(Kind)) if kind == "character")
    pen = kit(gate_posts={"left": "wall", "right": "wall"}, animals={"cow": "character"})
    tileset = Tileset(catalog=catalog(*tiles()), kits={"dungeon": pen})
    assert character not in tileset.blocking_tiles("dungeon")
    bull = entry("bull", kind="character", id=character, blocking=True)
    with pytest.raises(ValidationError, match="bull is a floor or door, so blocking must be"):
        Tileset(catalog=catalog(*tiles(), bull), kits={"dungeon": kit(animals={"cow": "bull"})})


def test_decor_blocks_where_its_tile_does():
    flat_kit = kit(decor={"sprout": "decor", "pine": "object"})
    tileset = Tileset(catalog=catalog(*tiles()), kits={"dungeon": flat_kit})
    names = {e.name: e.id for e in tileset.catalog.entries}
    assert names["object"] in tileset.blocking_tiles("dungeon")
    assert names["decor"] not in tileset.blocking_tiles("dungeon")
    assert tileset.blocking_decor("dungeon") == {"pine"}
    # The name doesn't decide: a tree drawn with a flat tile is walked over.
    flat_tree = Tileset(catalog=catalog(*tiles()), kits={"dungeon": kit(decor={"pine": "decor"})})
    assert flat_tree.blocking_decor("dungeon") == set()
    stump = entry("stump", kind="object", id=names["object"], blocking=False)
    with pytest.raises(ValidationError, match="stump is object, not decor"):
        Tileset(catalog=catalog(*tiles(), stump), kits={"dungeon": kit(decor={"pine": "stump"})})


def test_decor_cant_use_a_wall_s_tile():
    corners = ("corner_tl", "corner_tr", "corner_bl", "corner_br")
    corners += ("inner_tl", "inner_tr", "inner_bl", "inner_br")
    forest = dict.fromkeys(("top", "bottom", "left", "right", *corners), "object")
    Tileset(catalog=catalog(*tiles()), kits={"dungeon": kit(forest=forest)})
    Tileset(catalog=catalog(*tiles()), kits={"dungeon": kit(decor={"pine": "object"})})
    with pytest.raises(ValidationError, match="decor pine uses object, which is a wall"):
        Tileset(
            catalog=catalog(*tiles()),
            kits={"dungeon": kit(forest=forest, decor={"pine": "object"})},
        )


def test_decor_weights_need_a_decor_tile():
    decor = {"sprout": "decor", "pine": "object"}
    good = kit(decor=decor, decor_weights={"sprout": 3})
    Tileset(catalog=catalog(*tiles()), kits={"dungeon": good})
    with pytest.raises(ValidationError, match="but no decor tile"):
        Tileset(
            catalog=catalog(*tiles()),
            kits={"dungeon": kit(decor=decor, decor_weights={"weeds": 2})},
        )
    with pytest.raises(ValidationError):
        Tileset(
            catalog=catalog(*tiles()),
            kits={"dungeon": kit(decor=decor, decor_weights={"sprout": 0})},
        )


@pytest.mark.parametrize(
    ("kind", "field"),
    [
        (DecorKind, "decor"),
        (CropPlant, "crops"),
        (AnimalKind, "animals"),
        (PropKind, "props"),
        (ZoneKind, "zones"),
    ],
)
def test_decor_crop_animal_prop_and_zone_names_are_the_ones_kits_yaml_lists(kind, field):
    listed = {name for k in read_kits().values() for name in k.get(field) or {}}
    assert set(get_args(kind)) == listed


def test_props_cover_their_footprint_and_block_where_their_tile_does():
    table = entry("table", kind="object", id=3, footprint=(3, 1), parts=[3, 7, 3], blocking=True)
    rug = entry("rug", kind="decor", id=4, footprint=(1, 2), parts=[4, 4])
    props = kit(props={"work_table": "table", "grave": "rug"})
    tileset = Tileset(catalog=catalog(*tiles(), table, rug), kits={"dungeon": props})
    assert tileset.prop_sizes("dungeon") == {"work_table": (3, 1), "grave": (1, 2)}
    assert tileset.blocking_props("dungeon") == {"work_table"}
    assert {3, 7} <= set(tileset.blocking_tiles("dungeon"))
    assert 4 not in tileset.blocking_tiles("dungeon")
    # As with decor, a tile that blocks is an object, and one that doesn't is decor.
    flat = entry("flat", kind="object", id=4, footprint=(1, 2), parts=[4, 4])
    with pytest.raises(ValidationError, match="flat is object, not decor"):
        Tileset(catalog=catalog(*tiles(), flat), kits={"dungeon": kit(props={"grave": "flat"})})


def grove(fill: str = "grove") -> dict[str, Any]:
    return {"grove": {"fill": fill, "size": [4, 3], "about": "a grove of trees"}}


def test_a_zone_needs_the_pieces_it_fills_in_with():
    decor = {"pine": "object"}
    ThemeKit(**kit(decor=decor, zones=grove()))
    with pytest.raises(ValidationError, match="grove fills in as grove, but the kit has no decor"):
        ThemeKit(**kit(zones=grove()))
    with pytest.raises(ValidationError, match="but the kit has no animals"):
        ThemeKit(**kit(decor=decor, zones=grove("pen")))


def test_a_paved_zone_needs_the_kits_paving_and_ground_of_its_own():
    decor = {"pine": "object"}
    paved = {"grove": {**grove()["grove"], "paved": True}}
    ThemeKit(**kit(decor=decor, paving="floor", zones=paved))
    with pytest.raises(ValidationError, match="zone grove is paved, but the kit has no paving"):
        ThemeKit(**kit(decor=decor, zones=paved))
    with pytest.raises(ValidationError, match="a pen zone has ground of its own"):
        ThemeKit(**kit(decor=decor, zones={"grove": {**grove("pen")["grove"], "paved": True}}))


def test_a_zone_fills_in_the_same_way_in_every_kit_that_lists_it():
    decor = {"pine": "object"}
    trees = kit(decor=decor, zones=grove())
    pens = kit(decor=decor, animals={"sheep": "pine"}, zones=grove("pen"))
    with pytest.raises(ValidationError, match="town kit: zone grove fills in as pen"):
        Tileset(catalog=catalog(*tiles()), kits={"dungeon": trees, "town": pens})


def test_a_kit_without_a_zone_takes_it_from_the_first_kit_that_lists_it():
    tileset = load_tileset()
    assert "house" not in tileset.kits["factory"].zones
    assert tileset.zone("factory", "house") == tileset.kits["town"].zones["house"]
    assert tileset.zone("town", "library") == tileset.kits["dungeon"].zones["library"]
    for name in tileset.kits:
        for kind in get_args(ZoneKind):
            assert zone_size(name, kind) == tileset.zone(name, kind).size


def library(**fields):
    return {"library": {"fill": "arrange", "size": [5, 4], "about": "a library", **fields}}


def test_an_arranged_zone_lays_out_the_kit_s_props_around_its_mark():
    props = {"table": "table", "stool": "stool"}
    stools = [{"kinds": ["stool"], "place": "beside_mark"}]
    ThemeKit(**kit(props=props, zones=library(mark="table", pieces=stools)))
    with pytest.raises(ValidationError, match="an arranged zone, and only one, has a mark"):
        ThemeKit(**kit(props=props, zones=library()))
    with pytest.raises(ValidationError, match="an arranged zone, and only one, has a mark"):
        ThemeKit(
            **kit(
                props=props,
                decor={"pine": "t"},
                zones=grove() | {"grove": {**grove()["grove"], "mark": "table"}},
            )
        )
    with pytest.raises(ValidationError, match="but the kit has no props"):
        ThemeKit(**kit(zones=library(mark="table")))
    with pytest.raises(
        ValidationError, match="zone library lays out anvil, but the kit has no such"
    ):
        ThemeKit(**kit(props=props, zones=library(mark="anvil")))
    with pytest.raises(ValidationError, match="scattered pieces need a count"):
        ThemeKit(
            **kit(
                props=props,
                zones=library(mark="table", pieces=[{"kinds": ["stool"], "place": "scatter"}]),
            )
        )
    with pytest.raises(ValidationError, match=r"count \[3, 1\] runs backward"):
        ThemeKit(
            **kit(
                props=props,
                zones=library(
                    mark="table", pieces=[{"kinds": ["stool"], "place": "scatter", "count": [3, 1]}]
                ),
            )
        )


def test_no_zone_lays_out_another_zone_s_mark():
    # The validator counts a zone by its mark, so another zone's would count too.
    props = {"table": "table", "stool": "stool"}
    stools = [{"kinds": ["stool"], "place": "beside_mark"}]
    zones = library(mark="table") | {
        "crypt": {
            **library(mark="stool")["library"],
            "pieces": [{"kinds": ["table"], "place": "corners"}],
        }
    }
    with pytest.raises(ValidationError, match="zone crypt lays out table, zone library's mark"):
        ThemeKit(**kit(props=props, zones=zones))
    with pytest.raises(
        ValidationError, match="zone library lays out its mark stool as a piece too"
    ):
        ThemeKit(**kit(props=props, zones=library(mark="stool", pieces=stools)))


def test_props_on_the_floor_may_be_items():
    potion = entry("potion", kind="item", id=5)
    tileset = Tileset(
        catalog=catalog(*tiles(), potion), kits={"dungeon": kit(props={"table": "potion"})}
    )
    assert tileset.blocking_props("dungeon") == set()
