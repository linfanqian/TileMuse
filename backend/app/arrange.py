"""Lays out an arranged zone's props: its mark, then its pieces, by the kit's recipe. Shared, so
the generator and the editor's sets (through `/api/draw`) lay one out the same way."""

from random import Random

from app.models import Prop, Zone
from app.tileset import ZoneEntry, ZonePiece

Cell = tuple[int, int]


def arrange(
    zone: Zone, entry: ZoneEntry, sizes: dict[str, tuple[int, int]], rng: Random
) -> list[Prop]:
    """An arranged zone's mark and pieces, each wholly inside the zone and on no other. Kinds
    the kit has no tile for are left out; without its mark, the zone lays out nothing."""
    inside = {(zone.x + dx, zone.y + dy) for dy in range(zone.height) for dx in range(zone.width)}
    taken: set[Cell] = set()
    props: list[Prop] = []

    def put(kind: str, x: int, y: int) -> bool:
        w, h = sizes[kind]
        cells = {(x + dx, y + dy) for dy in range(h) for dx in range(w)}
        if not cells <= inside or not taken.isdisjoint(cells):
            return False
        taken.update(cells)
        props.append(Prop(kind=kind, x=x, y=y))
        return True

    if entry.mark not in sizes:
        return []
    mark_w, mark_h = sizes[entry.mark]
    mark_x = zone.x + (zone.width - mark_w) // 2
    top = zone.height - mark_h if entry.mark_at == "bottom" else (zone.height - mark_h) // 2
    if not put(entry.mark, mark_x, zone.y + top):
        return []
    mark = (mark_x, zone.y + top, mark_w, mark_h)
    for piece in entry.pieces:
        kinds = [k for k in piece.kinds if k in sizes]
        if not kinds:
            continue
        size = (max(sizes[k][0] for k in kinds), max(sizes[k][1] for k in kinds))
        spots = _piece_spots(zone, piece, size, mark)
        if piece.place in ("column", "scatter"):
            rng.shuffle(spots)
        count = rng.randint(*piece.count) if piece.count else len(spots)
        for x, y in spots:
            if count == 0:
                break
            count -= put(rng.choice(kinds), x, y)
    return props


def _piece_spots(
    zone: Zone, piece: ZonePiece, size: tuple[int, int], mark: tuple[int, int, int, int]
) -> list[Cell]:
    """The top-left cells a zone's piece may go on, in order."""
    w, h = size
    step_x, step_y = w + piece.gap, h + piece.gap
    left, top, right, bottom = zone.x, zone.y, zone.x + zone.width, zone.y + zone.height
    mark_x, mark_y, mark_w, _ = mark
    column = mark_x + (mark_w - w) // 2

    def run(start: int, length: int, size: int, step: int) -> range:
        """As many pieces as fit in `length`, `step` apart and centered."""
        fit = (length + piece.gap) // step
        return range(
            start + (length - fit * step + piece.gap) // 2, start + length - size + 1, step
        )

    match piece.place:
        case "top_row":
            return [(x, top) for x in run(left, zone.width, w, step_x)]
        case "column":
            return [(column, y) for y in range(top, bottom - h + 1, step_y)]
        case "column_top":
            return [(column, top)]
        case "column_bottom":
            return [(column, bottom - h)]
        case "rows":
            return [
                (x, y)
                for y in run(top, zone.height, h, step_y)
                for x in run(left, zone.width, w, step_x)
            ]
        case "corners":
            return [(left, top), (right - w, top), (left, bottom - h), (right - w, bottom - h)]
        case "beside_mark":
            return [(mark_x - w - piece.gap, mark_y), (mark_x + mark_w + piece.gap, mark_y)]
        case "scatter":
            return [(x, y) for y in range(top, bottom - h + 1) for x in range(left, right - w + 1)]
