"""Spec -> zones for its scene. The LLM only writes recipes, as a kit lists its arranged zones;
the generator lays them out, so it never places pieces."""

import json
from functools import cache
from typing import Annotated, Literal

from pydantic import BaseModel, Field, create_model

from app.llm import complete
from app.spec import MAX_KINDS, MAX_RECIPES, MapSpec, Recipe, ZonePiece
from app.tileset import load_tileset

RECIPES_SYSTEM = f"""\
You suggest zones for a top-down 2D game map: small sets of props that belong together in the \
scene, like a forge or a reading corner. A user places them on the map as one piece.

Suggest up to {MAX_RECIPES} zones that fit the scene and that the kit's own zones don't \
already cover. Each zone has:
- name: lower-case words joined by underscores, not one of the kit's zone names.
- about: what it is, in a few words.
- size: its width and height in tiles, each 2-10. It must hold its mark and pieces.
- mark: the one prop that shows the zone is there. It goes in the middle.
- pieces: the other props, in order. Each lists the kinds to pick from, where they go, and \
optionally a count range [low, high] (required for scatter) and a gap of tiles between them. \
Without a count, as many as fit go there.

Where pieces go: top_row (along the top row), column (down the column through the mark), \
column_top and column_bottom (at that column's top or bottom end), rows (in rows and columns \
over the zone), corners (the four corners), beside_mark (either side of the mark), scatter \
(anywhere left).

Use only the kit's props, and leave room to walk between them."""


@cache
def _output(kit: str) -> type[BaseModel]:
    """Recipes as Claude writes them for this kit. The schema lists only its props, so Claude
    can't pick another kit's."""
    props = Literal[tuple(load_tileset().kits[kit].props)]
    piece = create_model(
        "SuggestedPiece",
        __base__=ZonePiece,
        kinds=(Annotated[list[props], Field(min_length=1, max_length=MAX_KINDS)], ...),
    )
    recipe = create_model(
        "SuggestedRecipe",
        __base__=Recipe,
        mark=(props, ...),
        pieces=(Annotated[list[piece], Field(max_length=6)], []),
    )
    return create_model(
        "Suggestions", recipes=(Annotated[list[recipe], Field(max_length=MAX_RECIPES)], ...)
    )


def _kit_context(kit: str) -> str:
    """The kit's props, with their sizes, and its own arranged zones, as examples."""
    tileset = load_tileset()
    sizes = tileset.prop_sizes(kit)
    props = ", ".join(f"{k} ({w}x{h})" for k, (w, h) in sizes.items())
    zones = {
        name: entry.model_dump(include={"about", "size", "mark", "pieces"}, exclude_none=True)
        for name, entry in tileset.kits[kit].zones.items()
        if entry.fill == "arrange"
    }
    names = ", ".join(tileset.kits[kit].zones)
    return (
        f"The kit's props, width x height in tiles: {props}.\n"
        f"The kit's zones: {names}. Its arranged ones, as examples:\n{json.dumps(zones)}"
    )


async def suggest(spec: MapSpec) -> list[Recipe]:
    """Up to MAX_RECIPES zones for the spec's scene, from its kit's props, each named once.

    Raises LLMUnavailable or LLMError.
    """
    scene = f"The scene: {spec.theme}, {spec.mood}. The kit: {spec.kit}.\n{_kit_context(spec.kit)}"
    reply = await complete(RECIPES_SYSTEM, [{"role": "user", "content": scene}], _output(spec.kit))
    named: dict[str, Recipe] = {}
    for suggested in reply.recipes:  # type: ignore[attr-defined]
        recipe = Recipe.model_validate(suggested.model_dump())
        named.setdefault(recipe.name, recipe)
    return list(named.values())
