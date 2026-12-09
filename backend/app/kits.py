"""Reads kits.yaml, the one list of kits. Imports nothing from app, so spec.py can use it.

The spec's allowed values and the LLM prompts come from this file, so a new kit needs no code
change. `tileset.py` checks the kits in full, at startup.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "tileset"


@lru_cache
def read_kits() -> dict[str, Any]:
    return yaml.safe_load((ASSETS / "kits.yaml").read_text(encoding="utf-8"))


def kit_names(field: str) -> tuple[str, ...]:
    """Every name the kits list under `field`, in the order kits.yaml first lists them."""
    return tuple(
        dict.fromkeys(name for kit in read_kits().values() for name in kit.get(field) or {})
    )


def zone_size(kit: str, kind: str) -> tuple[int, int]:
    """A zone kind's default width and height: as `kit` lists it, or else as the first kit that
    lists it does, as `Tileset.zone` finds it."""
    kits = read_kits()
    for zones in (kits[kit].get("zones") or {}, *(k.get("zones") or {} for k in kits.values())):
        if kind in zones:
            width, height = zones[kind]["size"]
            return width, height
    raise KeyError(kind)
