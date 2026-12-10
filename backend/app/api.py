"""HTTP routes. The only module that wires pipeline stages together."""

import io
import json
import logging
import zipfile
from collections.abc import AsyncIterable, Sequence
from contextlib import aclosing
from functools import lru_cache
from random import Random
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.drawing import Drawing, Placeable, draw, placeables, tool_tiles, zone_placeable
from app.explainer import explain
from app.generator import generate
from app.interview import ChatMessage, InterviewResult, interview
from app.kits import ASSETS
from app.llm import LLMError, LLMUnavailable, TextDelta
from app.models import Explanation, GameMap, Violation, cut_zone
from app.recipes import suggest
from app.spec import (
    Kit,
    LayoutSpec,
    MapSpec,
    Recipe,
    Recipes,
    RecipeZone,
    SpecDraft,
    ZoneKind,
    check_recipes,
)
from app.tiled import to_tiled
from app.tileset import load_tileset
from app.validator import validate

router = APIRouter()
logger = logging.getLogger(__name__)


MAX_MESSAGES = 39


class InterviewRequest(BaseModel):
    """The whole chat so far, which the frontend keeps, and the draft from the last turn.

    At the message cap the frontend drops the oldest question and answer after the first idea.
    """

    # Odd, since turns alternate and both start and end with the user.
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    draft: SpecDraft = Field(default_factory=SpecDraft)

    @model_validator(mode="after")
    def check_turns(self) -> Self:
        # Claude replies to the user's latest message, so turns alternate from user to user.
        for i, message in enumerate(self.messages):
            if message.role != ("user" if i % 2 == 0 else "assistant"):
                raise ValueError("messages must alternate user and assistant, starting with user")
        if self.messages[-1].role != "user":
            raise ValueError("the last message must be from the user")
        return self


# Responses always include `type`, so the schema marks it required for the frontend to narrow on.
_EVENT_CONFIG = ConfigDict(json_schema_serialization_defaults_required=True)


class InterviewText(BaseModel):
    """The next piece of the message to the user."""

    model_config = _EVENT_CONFIG
    type: Literal["text"] = "text"
    text: str


class InterviewDone(InterviewResult):
    model_config = _EVENT_CONFIG
    type: Literal["done"] = "done"


class InterviewError(BaseModel):
    """The turn failed. The client discards any text streamed before it."""

    model_config = _EVENT_CONFIG
    type: Literal["error"] = "error"
    message: str


InterviewEvent = Annotated[
    InterviewText | InterviewDone | InterviewError, Field(discriminator="type")
]


class GenerateRequest(BaseModel):
    spec: MapSpec
    seed: int


class ValidateRequest(BaseModel):
    spec: MapSpec
    map: GameMap

    @model_validator(mode="after")
    def check_size(self) -> Self:
        # Spec-specific rules, like density and door placement, assume the map is the spec's size.
        if (self.map.width, self.map.height) != (self.spec.width, self.spec.height):
            raise ValueError(
                f"map is {self.map.width}x{self.map.height}, "
                f"but the spec asks for {self.spec.width}x{self.spec.height}"
            )
        return self


class ExportRequest(BaseModel):
    spec: MapSpec  # Its kit picks the tiles.
    map: GameMap


class DrawRequest(BaseModel):
    kit: Kit
    map: GameMap
    # The spec's suggested zones, which the editor places with the kit's.
    recipes: Recipes = []

    @model_validator(mode="after")
    def check_recipes(self) -> Self:
        check_recipes(self.kit, self.recipes)
        return self


class RecipesRequest(BaseModel):
    spec: MapSpec


class DrawResult(Drawing):
    """The map's tiles, as sheet ids, and how to find an id on the sheet: its cell is
    (id % columns, id // columns), each `tile_size` pixels square."""

    tile_size: int
    columns: int
    # The sheet ids each editor tool paints in this kit, so its palette shows the kit's tiles.
    tools: dict[str, list[int]]
    # Each prop kind's width and height in cells, in this kit. A kind missing here covers one.
    prop_sizes: dict[str, tuple[int, int]]
    # What the editor can place in this kit, and how each looks.
    placeables: list[Placeable]
    # The zone kinds this kit fills in, which the Spec tab offers to add.
    zones: list[ZoneKind]


class ZoneRequest(BaseModel):
    kit: Kit
    kind: ZoneKind
    width: int = Field(ge=1, le=32)
    height: int = Field(ge=1, le=32)

    @model_validator(mode="after")
    def check_size(self) -> Self:
        entry = load_tileset().kits[self.kit].zones.get(self.kind)
        if entry is None or entry.fill in ("house", "pen"):
            raise ValueError(f"the {self.kit} kit has no {self.kind} zone to place")
        if not entry.fits(self.width, self.height):
            raise ValueError(f"a {self.kind} can't be {self.width}x{self.height}")
        return self


class ValidationResult(BaseModel):
    violations: list[Violation]
    explanations: list[Explanation]


class GenerateResult(ValidationResult):
    map: GameMap


def check(game_map: GameMap, spec: MapSpec) -> ValidationResult:
    violations = validate(game_map, spec)
    return ValidationResult(violations=violations, explanations=explain(violations))


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/interview")
async def interview_turn(req: InterviewRequest) -> AsyncIterable[InterviewEvent]:
    """Streams JSON Lines: text events, then done or error. The status is sent before Claude
    replies, so failures arrive as an error event instead of a 5xx."""
    try:
        async with aclosing(interview(req.messages, req.draft)) as events:
            async for event in events:
                if isinstance(event, TextDelta):
                    yield InterviewText(text=event.text)
                else:
                    yield InterviewDone.model_validate(event, from_attributes=True)
    except LLMUnavailable as e:
        yield InterviewError(message=str(e))
    except LLMError:
        yield InterviewError(message="Couldn't get the next question from the LLM. Try again.")
    except Exception:
        # Every stream still ends in done or error, so the client needn't handle a cut-off one.
        logger.exception("Interview turn failed")
        yield InterviewError(message="Something went wrong. Try again.")


@router.post("/generate")
def generate_map(req: GenerateRequest) -> GenerateResult:
    game_map = generate(req.spec, Random(req.seed))
    result = check(game_map, req.spec)
    return GenerateResult(
        map=game_map, violations=result.violations, explanations=result.explanations
    )


@router.post("/validate")
def validate_map(req: ValidateRequest) -> ValidationResult:
    return check(req.map, req.spec)


@router.post("/draw")
def draw_map(req: DrawRequest) -> DrawResult:
    """The tiles the editor draws, the same ones the export uses."""
    catalog = load_tileset().catalog
    drawing = draw(req.map, req.kit)
    # The drawing is already checked, so it is passed on as is rather than checked again.
    return DrawResult.model_construct(
        **dict(drawing),
        tile_size=catalog.tile_size,
        columns=catalog.columns,
        tools=tool_tiles(req.kit, req.map.boundary),
        prop_sizes=load_tileset().prop_sizes(req.kit),
        placeables=placeables(
            req.kit, [*_recipe_layouts(req.kit, req.recipes), *_zone_layouts(req.kit)], req.recipes
        ),
        zones=load_tileset().kits[req.kit].zone_kinds,
    )


@router.post("/recipes")
async def suggest_recipes(req: RecipesRequest) -> list[Recipe]:
    """Zones the LLM suggests for the spec's scene, each of which lays out in its kit. None
    without an API key, or when the LLM fails: the editor then offers only the kit's zones."""
    try:
        recipes = await suggest(req.spec)
    except LLMUnavailable:
        return []
    except LLMError:
        logger.warning("Suggesting zones failed", exc_info=True)
        return []
    return [r for r in recipes if _zone_layout(req.spec.kit, r.name, *r.size, r.model_dump_json())]


@router.post("/zone")
def lay_out_zone(req: ZoneRequest) -> Placeable | None:
    """A zone the editor can place, laid out at this size, or None if nothing fits in it."""
    layout = _zone_layout(req.kit, req.kind, req.width, req.height)
    return layout and zone_placeable(req.kit, layout)


# Seeds to lay a zone out with, in turn, until one fills it, so a zone looks the same each time.
ZONE_SEEDS = range(4)


@lru_cache(maxsize=256)
def _zone_layout(
    kit: str, kind: str, width: int, height: int, recipe: str | None = None
) -> GameMap | None:
    """A zone as the generator fills it in, on a map with room for nothing else, as a map of its
    own: one of the kit's, or the `recipe`, as JSON, named `kind`. None if no seed fills it."""
    spec = LayoutSpec(
        theme=kind,
        mood="plain",
        kit=kit,
        width=width + 6,
        height=height + 6,
        zones=[RecipeZone(kind=kind, count=1, width=width, height=height)],
        recipes=[Recipe.model_validate_json(recipe)] if recipe else [],
    )
    for seed in ZONE_SEEDS:
        game_map = generate(spec, Random(seed))
        if game_map.zones:
            return cut_zone(game_map, 0)
    return None


def _recipe_layouts(kit: str, recipes: Sequence[Recipe]) -> list[GameMap]:
    """The recipes' zones, each at its size, but for any that lays out nothing."""
    layouts = (_zone_layout(kit, r.name, *r.size, r.model_dump_json()) for r in recipes)
    return [layout for layout in layouts if layout]


def _zone_layouts(kit: str) -> list[GameMap]:
    """The zones the kit can place, each at its size: all but houses and pens, which place as
    buildings."""
    entries = load_tileset().kits[kit].zones
    layouts = (
        _zone_layout(kit, kind, *entry.size)
        for kind, entry in entries.items()
        if entry.fill not in ("house", "pen")
    )
    return [layout for layout in layouts if layout]


@router.get("/tilesheet.png", response_class=FileResponse)
def tilesheet() -> FileResponse:
    """The sheet every kit's tiles come from."""
    return FileResponse(ASSETS / load_tileset().catalog.image, media_type="image/png")


EXPORT_NAME = "tilemuse-map"


@router.post(
    "/export",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}, "description": "The map and its sheet"}},
)
def export_map(req: ExportRequest) -> Response:
    """A zip with the Tiled map and the tile sheet it points to, ready to open in Tiled."""
    image = load_tileset().catalog.image
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            f"{EXPORT_NAME}.tmj", json.dumps(to_tiled(req.map, req.spec.kit), indent=2)
        )
        archive.write(ASSETS / image, image)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{EXPORT_NAME}.zip"'},
    )
