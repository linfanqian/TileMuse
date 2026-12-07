"""Map -> Tiled JSON export (https://doc.mapeditor.org/en/stable/reference/json-map-format/).

The export has six layers. Floor, decor, scenery, walls, and objects draw the map with its kit's
tiles (see drawing.py). Doors marks each door that leads out with a `door` object on its cell, so
a game can find the exits. Tiles that block movement where the kit draws them (walls, an opening's
ends, and blocking objects) carry a `blocking` property, so a game can set up collision. The
tileset points to `tilesheet.png`, which must sit next to the exported file.

For a kit that draws dirt edges or forest, the tileset also carries Tiled terrain sets (corner
Wang sets), so Tiled's terrain brush extends dirt and forest with the edges TileMuse draws. They
come from the kit's pieces: a piece's name says where grass shows, which are the corners that
aren't dirt or forest. Forest is drawn on the walls layer over grass, so its open corners are
empty.

Checked with Tiled 1.12.2 for every kit: `tmxrasterizer` draws the export as expected, and
`tiled --export-map json` re-saves it with the same layers, tiles, and object types, and keeps
the door objects and the `blocking` properties.
"""

from collections import Counter
from typing import Any

from app.drawing import Layer, draw
from app.models import GameMap
from app.tileset import ThemeKit, TileEntry, load_tileset
from app.walkable import exits

FIRST_GID = 1  # Tiled's gid for sheet id 0. 0 means an empty cell.

# The corners of a Wang id, at its odd indexes; the even ones are edges, unused by corner sets.
CORNERS = ("tr", "br", "bl", "tl")


def _open_corners(piece: str) -> set[str]:
    """The corners of a dirt or forest piece where grass shows: an inner corner's one corner,
    or else the corners on the sides it names (none for "c", the inside)."""
    if piece.startswith("inner_"):
        return {piece.removeprefix("inner_")}
    return {corner for corner in CORNERS if any(side in corner for side in piece)}


def _wang_id(colors: dict[str, int]) -> list[int]:
    return [v for corner in CORNERS for v in (0, colors[corner])]


def _wang_sets(kit: ThemeKit, entries: dict[str, TileEntry]) -> list[dict[str, Any]]:
    """The kit's terrain sets: grass-dirt where it draws dirt edges, forest where it draws
    forest."""

    def wang_tile(name: str, open_color: int, color: int, piece: str = "c") -> dict[str, Any]:
        shows = _open_corners(piece)
        corners = {c: open_color if c in shows else color for c in CORNERS}
        return {"tileid": entries[name].id, "wangid": _wang_id(corners)}

    def color(name: str, hex_color: str, tile: str) -> dict[str, Any]:
        return {"name": name, "color": hex_color, "tile": entries[tile].id, "probability": 1}

    sets = []
    if kit.grass and kit.dirt and kit.dirt_edges:
        grass, dirt = 1, 2
        sets.append(
            {
                "name": "grass-dirt",
                "type": "corner",
                "tile": entries[kit.dirt].id,
                "colors": [
                    color("grass", "#5fa83a", kit.grass[0]),
                    color("dirt", "#a8743a", kit.dirt),
                ],
                "wangtiles": [
                    *(wang_tile(name, grass, grass) for name in dict.fromkeys(kit.grass)),
                    wang_tile(kit.dirt, grass, dirt),
                    *(wang_tile(n, grass, dirt, piece) for piece, n in kit.dirt_edges.items()),
                ],
            }
        )
    if kit.forest:
        sets.append(
            {
                "name": "forest",
                "type": "corner",
                "tile": entries[kit.forest["c"]].id,
                "colors": [color("forest", "#2f6b2a", kit.forest["c"])],
                "wangtiles": [
                    wang_tile(name, 0, 1, piece)
                    for piece, name in kit.forest.items()
                    if piece != "lone"
                ],
            }
        )
    return sets


def to_tiled(game_map: GameMap, kit: str) -> dict[str, Any]:
    tileset = load_tileset()
    catalog = tileset.catalog
    size = catalog.tile_size
    drawing = draw(game_map, kit)
    entries = {e.name: e for e in catalog.entries}

    def plain_object(object_id: int, kind: str, x: int, y: int) -> dict[str, Any]:
        return {
            "id": object_id,
            "name": kind,
            "type": kind,
            "x": x * size,
            "y": y * size,
            "width": size,
            "height": size,
            "rotation": 0,
            "visible": True,
        }

    def object_layer(layer_id: int, name: str, objects: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "id": layer_id,
            "name": name,
            "type": "objectgroup",
            "x": 0,
            "y": 0,
            "opacity": 1,
            "visible": True,
            "draworder": "topdown",
            "objects": objects,
        }

    def tile_layer(layer_id: int, name: str, layer: Layer) -> dict[str, Any]:
        return {
            "id": layer_id,
            "name": name,
            "type": "tilelayer",
            "x": 0,
            "y": 0,
            "width": drawing.width,
            "height": drawing.height,
            "opacity": 1,
            "visible": True,
            "data": [0 if tile is None else FIRST_GID + tile for row in layer for tile in row],
        }

    objects = []
    for i, obj in enumerate(drawing.objects, start=1):
        placed = plain_object(i, obj.kind, obj.x, obj.y)
        if obj.tile is not None:
            # A tile object's y is its bottom edge.
            placed |= {"gid": FIRST_GID + obj.tile, "y": (obj.y + 1) * size}
        objects.append(placed)
    # Object ids are unique across the whole map, so the doors count on from the objects.
    door_cells = [("door", cell) for cell in exits(game_map.tiles)]
    door_cells += [(f"{b.kind}_door", b.door_cell()) for b in game_map.buildings]
    doors = [
        plain_object(i, kind, x, y + drawing.shift)
        for i, (kind, (x, y)) in enumerate(door_cells, start=len(objects) + 1)
    ]

    # Tile properties: what blocks, and how often the terrain brush picks each grass variant,
    # weighted as the kit repeats it.
    tiles: dict[int, dict[str, Any]] = {}
    for tile in tileset.blocking_tiles(kit):
        tiles[tile] = {
            "id": tile,
            "properties": [{"name": "blocking", "type": "bool", "value": True}],
        }
    grass = tileset.kits[kit].grass
    for name, count in Counter(grass).items():
        if count != 1 or len(grass) > 1:
            tile = entries[name].id
            tiles[tile] = {"id": tile, **tiles.get(tile, {}), "probability": count}

    return {
        "type": "map",
        "version": "1.10",
        "orientation": "orthogonal",
        "renderorder": "right-down",
        "infinite": False,
        "width": drawing.width,
        "height": drawing.height,
        "tilewidth": size,
        "tileheight": size,
        "nextlayerid": 7,
        "nextobjectid": len(objects) + len(doors) + 1,
        "layers": [
            tile_layer(1, "floor", drawing.floor),
            tile_layer(2, "decor", drawing.decor),
            tile_layer(3, "scenery", drawing.scenery),
            tile_layer(4, "walls", drawing.walls),
            object_layer(5, "objects", objects),
            object_layer(6, "doors", doors),
        ],
        "tilesets": [
            {
                "firstgid": FIRST_GID,
                "name": "tilemuse",
                "image": catalog.image,
                "imagewidth": catalog.columns * size,
                "imageheight": catalog.rows * size,
                "tilewidth": size,
                "tileheight": size,
                "tilecount": catalog.columns * catalog.rows,
                "columns": catalog.columns,
                "margin": 0,
                "spacing": 0,
                "tiles": sorted(tiles.values(), key=lambda t: t["id"]),
                "wangsets": _wang_sets(tileset.kits[kit], entries),
            }
        ],
    }
