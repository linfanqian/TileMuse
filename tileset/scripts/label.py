"""Automatic labeling (Claude Vision) and interactive CLI kit configuration."""

from __future__ import annotations

import base64
import io
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

from tileset.scripts.sheet import REPO_ROOT

WALL_SLOTS = (
    "top",
    "bottom",
    "left",
    "right",
    "corner_tl",
    "corner_tr",
    "corner_bl",
    "corner_br",
    "inner_tl",
    "inner_tr",
    "inner_bl",
    "inner_br",
)
DOOR_SLOTS = ("top", "bottom", "left", "right")
VALID_KINDS = ("floor", "wall", "door", "object", "decor", "character", "item")
OBJECT_KIND_FOR_ROLE = {
    "player_spawn": "character",
    "chest": "object",
    "key": "item",
    "enemy": "character",
    "npc": "character",
}


@dataclass
class LabelProposal:
    """Draft catalog entries (with local tile IDs) and proposed kit slot assignments."""

    entries: list[dict[str, Any]]
    description: str = ""
    floor: str | None = None
    walls: dict[str, str] = field(default_factory=dict)
    doors: dict[str, str] = field(default_factory=dict)
    objects: dict[str, list[str]] = field(default_factory=dict)
    props: dict[str, str] = field(default_factory=dict)
    decor: dict[str, str] = field(default_factory=dict)


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    return slug or "tile"


def _load_api_key() -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    env_file = REPO_ROOT / "backend" / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("ANTHROPIC_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def propose_empty(pack_name: str, tile_count: int, existing_names: set[str]) -> LabelProposal:
    """Offline fallback: generate placeholder catalog entries for every cleaned tile."""
    prefix = slugify(pack_name)
    entries: list[dict[str, Any]] = []
    used = set(existing_names)
    for i in range(tile_count):
        base = f"{prefix}_tile_{i:03d}"
        name = base
        n = 2
        while name in used:
            name = f"{base}_{n}"
            n += 1
        used.add(name)
        entries.append(
            {
                "id": i,
                "name": name,
                "kind": "decor",
                "themes": [prefix],
                "blocking": False,
                "tags": [],
                "confidence": "low",
            }
        )
    return LabelProposal(entries=entries, description=f"{prefix.replace('_', ' ')} maps")


def propose_with_claude(
    grid_image: Image.Image,
    pack_name: str,
    tile_count: int,
    existing_names: set[str],
    *,
    model: str = "claude-sonnet-4-20250514",
) -> LabelProposal:
    """Use Claude Vision to draft catalog labels and kit slot suggestions from a numbered grid."""
    api_key = _load_api_key()
    if not api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY not found in environment or backend/.env. "
            "Set it or re-run with --no-llm."
        )

    import anthropic

    buf = io.BytesIO()
    grid_image.save(buf, format="PNG")
    b64 = base64.standard_b64encode(buf.getvalue()).decode("ascii")

    prefix = slugify(pack_name)
    tool_schema = {
        "name": "submit_tileset_labels",
        "description": "Submit labeled catalog entries and a draft theme kit for this tileset.",
        "input_schema": {
            "type": "object",
            "required": ["description", "entries", "kit"],
            "properties": {
                "description": {
                    "type": "string",
                    "description": "Short phrase describing when the LLM should choose this kit.",
                },
                "entries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["id", "name", "kind", "blocking"],
                        "properties": {
                            "id": {"type": "integer", "minimum": 0, "maximum": tile_count - 1},
                            "name": {"type": "string"},
                            "kind": {"type": "string", "enum": list(VALID_KINDS)},
                            "blocking": {"type": "boolean"},
                            "tags": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                },
                "kit": {
                    "type": "object",
                    "properties": {
                        "floor": {"type": "integer"},
                        "walls": {
                            "type": "object",
                            "properties": {s: {"type": "integer"} for s in WALL_SLOTS},
                        },
                        "doors": {
                            "type": "object",
                            "properties": {s: {"type": "integer"} for s in DOOR_SLOTS},
                        },
                        "player_spawn": {"type": "integer"},
                        "chest": {"type": "integer"},
                        "key": {"type": "integer"},
                        "enemy": {"type": "array", "items": {"type": "integer"}},
                        "npc": {"type": "array", "items": {"type": "integer"}},
                        "props": {
                            "type": "object",
                            "additionalProperties": {"type": "integer"},
                        },
                        "decor": {
                            "type": "object",
                            "additionalProperties": {"type": "integer"},
                        },
                    },
                },
            },
        },
    }

    client = anthropic.Anthropic(api_key=api_key)
    resp = client.messages.create(
        model=model,
        max_tokens=4096,
        tools=[tool_schema],
        tool_choice={"type": "tool", "name": "submit_tileset_labels"},
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": b64},
                    },
                    {
                        "type": "text",
                        "text": (
                            f"Label the numbered 16x16 pixel-art tiles (0..{tile_count - 1}) "
                            f"from the '{pack_name}' tileset for a 2D top-down map editor.\n"
                            "Give concise snake_case names (unique within this pack). "
                            "Choose the best local tile IDs for floor, 8 wall pieces, 4 door "
                            "sides, player_spawn, chest, key (omit if none fits), optional "
                            "enemy/npc character lists, and useful props/decor."
                        ),
                    },
                ],
            }
        ],
    )

    payload: dict[str, Any] | None = None
    for block in resp.content:
        if getattr(block, "type", None) == "tool_use" and block.name == "submit_tileset_labels":
            payload = block.input
            break
    if not payload:
        raise RuntimeError("Claude returned no structured tileset labels")

    used = set(existing_names)
    entries: list[dict[str, Any]] = []
    id_to_name: dict[int, str] = {}

    for raw in payload.get("entries") or []:
        tid = int(raw["id"])
        if not (0 <= tid < tile_count) or tid in id_to_name:
            continue
        base = slugify(raw.get("name") or f"{prefix}_tile_{tid:03d}")
        name = base if base not in used else f"{prefix}_{base}"
        n = 2
        while name in used:
            name = f"{prefix}_{base}_{n}"
            n += 1
        used.add(name)
        kind = raw.get("kind") if raw.get("kind") in VALID_KINDS else "decor"
        entries.append(
            {
                "id": tid,
                "name": name,
                "kind": kind,
                "themes": [prefix],
                "blocking": bool(raw.get("blocking", kind in ("wall", "object"))),
                "tags": [str(t) for t in (raw.get("tags") or [])],
                "confidence": "medium",
            }
        )
        id_to_name[tid] = name

    kit_raw = payload.get("kit") or {}

    def ref(val: Any) -> str | None:
        if isinstance(val, int) and val in id_to_name:
            return id_to_name[val]
        return None

    walls = {
        s: n for s in WALL_SLOTS if (n := ref((kit_raw.get("walls") or {}).get(s))) is not None
    }
    doors = {
        s: n for s in DOOR_SLOTS if (n := ref((kit_raw.get("doors") or {}).get(s))) is not None
    }
    objects: dict[str, list[str]] = {}
    for role in ("player_spawn", "chest", "key"):
        if (n := ref(kit_raw.get(role))) is not None:
            objects[role] = [n]
    for role in ("enemy", "npc"):
        vals = [n for v in (kit_raw.get(role) or []) if (n := ref(v)) is not None]
        if vals:
            objects[role] = vals

    props = {
        slugify(k): n for k, v in (kit_raw.get("props") or {}).items() if (n := ref(v)) is not None
    }
    decor = {
        slugify(k): n for k, v in (kit_raw.get("decor") or {}).items() if (n := ref(v)) is not None
    }

    return LabelProposal(
        entries=entries,
        description=str(payload.get("description") or f"{prefix.replace('_', ' ')} maps"),
        floor=ref(kit_raw.get("floor")),
        walls=walls,
        doors=doors,
        objects=objects,
        props=props,
        decor=decor,
    )


def _ensure_entry(
    entries_by_id: dict[int, dict[str, Any]],
    entries_by_name: dict[str, dict[str, Any]],
    existing_catalog: dict[str, dict[str, Any]],
    token: str,
    *,
    pack_name: str,
    required_kind: str,
    blocking: bool | None = None,
) -> str:
    """Resolve a user-provided local tile ID (e.g. '12') or existing catalog name (e.g. 'key').

    Promotes pack-local entries to `confidence: high` and sets `kind` to match the kit slot.
    """
    token = token.strip()
    if token.isdigit():
        tid = int(token)
        if tid in entries_by_id:
            entry = entries_by_id[tid]
        else:
            name = f"{slugify(pack_name)}_{required_kind}_{tid:03d}"
            while name in entries_by_name or name in existing_catalog:
                name += "_x"
            entry = {
                "id": tid,
                "name": name,
                "kind": required_kind,
                "themes": [slugify(pack_name)],
                "blocking": required_kind in ("wall", "object") if blocking is None else blocking,
                "tags": [],
                "confidence": "high",
            }
            entries_by_id[tid] = entry
            entries_by_name[name] = entry
        entry["kind"] = required_kind
        entry["confidence"] = "high"
        if blocking is not None:
            entry["blocking"] = blocking
        return str(entry["name"])

    if token in entries_by_name:
        entry = entries_by_name[token]
        entry["kind"] = required_kind
        entry["confidence"] = "high"
        if blocking is not None:
            entry["blocking"] = blocking
        return token

    if token in existing_catalog:
        return token

    raise ValueError(f"Unknown tile ID or catalog name: {token!r}")


def interactive_configure_kit(
    proposal: LabelProposal,
    *,
    pack_name: str,
    kit_name: str,
    tile_count: int,
    existing_catalog: dict[str, dict[str, Any]],
    interactive: bool = True,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Prompt the user to confirm/adjust kit slots and finalize catalog entries.

    Returns `(kit_name, finalized_pack_entries, kit_dict)`.
    """
    entries_by_id = {int(e["id"]): dict(e) for e in proposal.entries}
    entries_by_name = {str(e["name"]): e for e in entries_by_id.values()}

    def ask(prompt: str, default: str = "") -> str:
        if not interactive:
            return default
        suffix = f" [{default}]" if default else ""
        ans = input_fn(f"{prompt}{suffix}: ").strip()
        return ans if ans else default

    def ask_tile(
        prompt: str,
        default: str | None,
        *,
        required_kind: str,
        blocking: bool | None = None,
    ) -> str:
        default_str = default or ""
        while True:
            raw = ask(prompt, default_str)
            if not raw:
                if not interactive:
                    raise ValueError(f"Missing required tile for {prompt} in non-interactive mode")
                print_fn("  Please enter a local tile ID (e.g. 0) or an existing catalog name.")
                continue
            if raw.isdigit() and not (0 <= int(raw) < tile_count):
                if not interactive:
                    raise ValueError(f"Tile ID {raw} out of range 0..{tile_count - 1}")
                print_fn(f"  Tile ID must be between 0 and {tile_count - 1}.")
                continue
            try:
                return _ensure_entry(
                    entries_by_id,
                    entries_by_name,
                    existing_catalog,
                    raw,
                    pack_name=pack_name,
                    required_kind=required_kind,
                    blocking=blocking,
                )
            except ValueError as exc:
                if not interactive:
                    raise
                print_fn(f"  {exc}")

    def ask_tile_list(
        prompt: str,
        defaults: list[str],
        *,
        required_kind: str,
    ) -> list[str]:
        default_str = ", ".join(defaults)
        while True:
            if not interactive:
                raw = default_str
            else:
                suffix = f" [{default_str}]" if default_str else " [none]"
                ans = input_fn(f"{prompt} (comma-separated IDs/names, or 'none'){suffix}: ").strip()
                if ans.lower() == "none":
                    return []
                raw = ans if ans else default_str
            if not raw:
                return []
            tokens = [t.strip() for t in raw.split(",") if t.strip()]
            try:
                resolved: list[str] = []
                for tok in tokens:
                    if tok.isdigit() and not (0 <= int(tok) < tile_count):
                        raise ValueError(f"Tile ID {tok} out of range 0..{tile_count - 1}")
                    resolved.append(
                        _ensure_entry(
                            entries_by_id,
                            entries_by_name,
                            existing_catalog,
                            tok,
                            pack_name=pack_name,
                            required_kind=required_kind,
                            blocking=False,
                        )
                    )
                return list(dict.fromkeys(resolved))
            except ValueError as exc:
                if not interactive:
                    raise
                print_fn(f"  {exc}")

    chosen_kit = slugify(ask("Kit name", kit_name))
    description = ask("Kit description (for LLM)", proposal.description or f"{chosen_kit} maps")

    print_fn("\nCore tiles (enter a local tile ID from the numbered grid, or an existing name):")
    floor = ask_tile("  floor", proposal.floor, required_kind="floor", blocking=False)

    # Walls: allow a single default wall tile to fill all 12 slots quickly, or per-side.
    default_wall = proposal.walls.get("top") or next(iter(proposal.walls.values()), None)
    walls: dict[str, str] = {}
    if interactive and not proposal.walls:
        while True:
            shared_wall = ask(
                "  wall tile for all 12 sides/corners (or leave blank to set each separately)", ""
            )
            if not shared_wall:
                break
            if shared_wall.isdigit() and not (0 <= int(shared_wall) < tile_count):
                print_fn(f"  Tile ID must be between 0 and {tile_count - 1}.")
                continue
            try:
                wname = _ensure_entry(
                    entries_by_id,
                    entries_by_name,
                    existing_catalog,
                    shared_wall,
                    pack_name=pack_name,
                    required_kind="wall",
                    blocking=True,
                )
                walls = {slot: wname for slot in WALL_SLOTS}
                break
            except ValueError as exc:
                print_fn(f"  {exc}")
    if not walls:
        for slot in WALL_SLOTS:
            walls[slot] = ask_tile(
                f"  wall.{slot}",
                proposal.walls.get(slot) or default_wall,
                required_kind="wall",
                blocking=True,
            )

    default_door = proposal.doors.get("top") or next(iter(proposal.doors.values()), None)
    doors: dict[str, str] = {}
    if interactive and not proposal.doors:
        while True:
            shared_door = ask(
                "  door tile for all 4 sides (or leave blank to set each side separately)", ""
            )
            if not shared_door:
                break
            if shared_door.isdigit() and not (0 <= int(shared_door) < tile_count):
                print_fn(f"  Tile ID must be between 0 and {tile_count - 1}.")
                continue
            try:
                dname = _ensure_entry(
                    entries_by_id,
                    entries_by_name,
                    existing_catalog,
                    shared_door,
                    pack_name=pack_name,
                    required_kind="door",
                    blocking=False,
                )
                doors = {slot: dname for slot in DOOR_SLOTS}
                break
            except ValueError as exc:
                print_fn(f"  {exc}")
    if not doors:
        for slot in DOOR_SLOTS:
            doors[slot] = ask_tile(
                f"  door.{slot}",
                proposal.doors.get(slot) or default_door,
                required_kind="door",
                blocking=False,
            )

    print_fn(
        "\nGameplay objects (you can reuse existing catalog names like 'chest_closed', 'key'):"
    )
    objects: dict[str, Any] = {}
    objects["player_spawn"] = ask_tile(
        "  player_spawn",
        (proposal.objects.get("player_spawn") or [None])[0],
        required_kind="character",
        blocking=False,
    )
    objects["chest"] = ask_tile(
        "  chest",
        (
            proposal.objects.get("chest")
            or ["chest_closed" if "chest_closed" in existing_catalog else None]
        )[0],
        required_kind="object",
        blocking=True,
    )
    objects["key"] = ask_tile(
        "  key",
        (proposal.objects.get("key") or ["key" if "key" in existing_catalog else None])[0],
        required_kind="item",
        blocking=False,
    )

    for role in ("enemy", "npc"):
        picked = ask_tile_list(
            f"  {role} (optional)",
            proposal.objects.get(role) or [],
            required_kind=OBJECT_KIND_FOR_ROLE[role],
        )
        if picked:
            objects[role] = picked if len(picked) > 1 else picked[0]

    # Promote proposed props and decor (excluding any tile already used as a wall)
    wall_set = set(walls.values())
    props: dict[str, str] = {}
    for prop_kind, tile_name in proposal.props.items():
        if tile_name in entries_by_name or tile_name in existing_catalog:
            props[prop_kind] = _ensure_entry(
                entries_by_id,
                entries_by_name,
                existing_catalog,
                tile_name,
                pack_name=pack_name,
                required_kind="object",
            )

    decor: dict[str, str] = {}
    for decor_kind, tile_name in proposal.decor.items():
        if tile_name in wall_set:
            continue
        if tile_name in entries_by_name or tile_name in existing_catalog:
            decor[decor_kind] = _ensure_entry(
                entries_by_id,
                entries_by_name,
                existing_catalog,
                tile_name,
                pack_name=pack_name,
                required_kind="decor",
            )

    kit_dict: dict[str, Any] = {
        "description": description,
        "floor": floor,
        "walls": walls,
        "doors": doors,
        "objects": objects,
    }
    if props:
        kit_dict["props"] = props
    if decor:
        kit_dict["decor"] = decor

    finalized = sorted(entries_by_id.values(), key=lambda e: int(e["id"]))
    return chosen_kit, finalized, kit_dict
