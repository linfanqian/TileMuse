"""Violations -> human-readable explanations. One template per violation code."""

import logging
from typing import Any

from app.models import Explanation, Violation

# Violation code -> str.format template, filled from details plus code, x and y.
TEMPLATES: dict[str, str] = {
    "missing_object": "Too few of {kind}: the spec asks for {expected}, but the map has {found}.",
    "extra_object": "Too many of {kind}: the spec asks for {expected}, but the map has {found}.",
    "door_count": "Wrong number of doors: the spec asks for {expected}, but the map has {found}.",
    "object_on_wall": "The {kind} at ({x}, {y}) is inside a wall.",
    "object_off_map": "The {kind} at ({x}, {y}) is outside the map.",
    "door_unreachable": "The door at ({x}, {y}) can't be reached.",
    "object_unreachable": "The {kind} at ({x}, {y}) can't be reached.",
    "missing_zone": (
        "Too few {kind} areas: the spec asks for {expected}, but the map has {found}."
    ),
    "extra_zone": ("Too many {kind} areas: the spec asks for {expected}, but the map has {found}."),
    "zone_unreachable": "The {kind} area at ({x}, {y}) can't be reached.",
    "house_door_unreachable": "The door of the {kind} at ({x}, {y}) can't be reached.",
    "max_density": (
        "Too many objects ({objects}): the spec allows at most {max} objects per tile inside "
        "the map's edge."
    ),
    "min_distance": (
        "The {kind} at ({x}, {y}) is too close to the {other} at ({other_x}, {other_y}): "
        "distance {distance}, but the spec asks for at least {tiles}."
    ),
}

# Codes without a template, or whose template can't be filled, still get explained, never
# dropped.
FALLBACK_TEMPLATE = "Rule '{code}' was violated."

logger = logging.getLogger(__name__)


# Details that hold an object kind, like player_spawn. They are shown as words: player spawn.
KIND_DETAILS = {"kind", "other"}


def _plain(key: str, value: Any) -> Any:
    return value.replace("_", " ") if key in KIND_DETAILS and isinstance(value, str) else value


def _text(v: Violation) -> str:
    values = {
        **{key: _plain(key, value) for key, value in v.details.items()},
        "code": v.code,
        "x": v.x,
        "y": v.y,
    }
    template = TEMPLATES.get(v.code, FALLBACK_TEMPLATE)
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError, TypeError, AttributeError):
        # A template that names a detail the violation lacks is a bug, but it must not cost
        # the user the violation.
        logger.warning("Template for %r can't be filled from %r", v.code, sorted(values))
        return FALLBACK_TEMPLATE.format(code=v.code)


def explain(violations: list[Violation]) -> list[Explanation]:
    return [Explanation(code=v.code, text=_text(v)) for v in violations]
