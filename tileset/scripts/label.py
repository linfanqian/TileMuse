"""Automatic labeling (Claude Vision) and interactive CLI kit configuration."""

from __future__ import annotations

import asyncio
import base64
import io
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from PIL import Image
from pydantic import BaseModel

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
    wall_set_coherent: bool = True
    uniform_wall: str | None = None
    doors: dict[str, str] = field(default_factory=dict)
    objects: dict[str, list[str]] = field(default_factory=dict)
    props: dict[str, str] = field(default_factory=dict)
    decor: dict[str, str] = field(default_factory=dict)


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    return slug or "tile"


class _ClaudeTileEntry(BaseModel):
    id: int
    name: str
    kind: Literal["floor", "wall", "door", "object", "decor", "character", "item"]
    blocking: bool
    tags: list[str]


class _ClaudeWallSlot(BaseModel):
    slot: Literal[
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
    ]
    tile_id: int


class _ClaudeDoorSlot(BaseModel):
    slot: Literal["top", "bottom", "left", "right"]
    tile_id: int


class _ClaudeNamedTile(BaseModel):
    kind: str
    tile_id: int


class _ClaudeKitDraft(BaseModel):
    floor: int | None
    wall_set_coherent: bool
    walls: list[_ClaudeWallSlot]
    uniform_wall: int | None
    doors: list[_ClaudeDoorSlot]
    player_spawn: int | None
    chest: int | None
    key: int | None
    enemy: list[int]
    npc: list[int]
    props: list[_ClaudeNamedTile]
    decor: list[_ClaudeNamedTile]


class _ClaudeLabelOutput(BaseModel):
    description: str
    entries: list[_ClaudeTileEntry]
    kit: _ClaudeKitDraft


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
) -> LabelProposal:
    """Use the shared `backend/app/llm.py` client to draft catalog labels and kit slots."""
    backend_dir = str(REPO_ROOT / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from app import llm

    buf = io.BytesIO()
    grid_image.save(buf, format="PNG")
    b64 = base64.standard_b64encode(buf.getvalue()).decode("ascii")

    prefix = slugify(pack_name)
    system = (
        "You label numbered 16x16 pixel-art tiles for a 2D top-down map editor (TileMuse). "
        "Use concise snake_case names unique within the pack. For props/decor, tiles that block "
        "movement must have kind='object' and blocking=true; non-blocking tiles must have "
        "kind='decor' or 'item' and blocking=false. "
        "CRITICAL wall rule: all 12 wall pieces (4 edges, 4 outer corners, 4 inner corners) MUST "
        "come from ONE single matching, mutually connecting wall/fence/cliff set of the same "
        "material and thickness. NEVER mix unrelated fragments (e.g. a cabin wall + railing + post "
        "+ ship hull). If the tileset does not contain a complete coherent 12-tile wall set, set "
        "wall_set_coherent=false, leave walls=[], and pick ONE solid uniform blocking tile for "
        "uniform_wall (e.g. a solid block, rock, crate, or water edge) that looks clean when "
        "repeated around a room border (or null if none fits)."
    )
    messages: list[Any] = [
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
                        f"from the '{pack_name}' tileset.\n"
                        "Choose the best local tile IDs for floor, a single coherent 12-piece wall "
                        "set (top, bottom, left, right, corner_tl/tr/bl/br, inner_tl/tr/bl/br) — "
                        "or set wall_set_coherent=false with a single uniform_wall if no complete "
                        "matching wall set exists — plus 4 door sides, player_spawn, chest, key "
                        "(null if none fits), optional enemy/npc character lists, and useful "
                        "props/decor."
                    ),
                },
            ],
        }
    ]
    parsed = asyncio.run(llm.complete(system, messages, _ClaudeLabelOutput))
    payload = parsed.model_dump()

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
        item["slot"]: n
        for item in (kit_raw.get("walls") or [])
        if item.get("slot") in WALL_SLOTS and (n := ref(item.get("tile_id"))) is not None
    }
    wall_set_coherent = bool(kit_raw.get("wall_set_coherent", True)) and len(walls) == len(
        WALL_SLOTS
    )
    uniform_wall = ref(kit_raw.get("uniform_wall"))
    if not wall_set_coherent:
        if uniform_wall is None and walls:
            uniform_wall = walls.get("top") or next(iter(walls.values()))
        walls = {}
    doors = {
        item["slot"]: n
        for item in (kit_raw.get("doors") or [])
        if item.get("slot") in DOOR_SLOTS and (n := ref(item.get("tile_id"))) is not None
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
        slugify(item["kind"]): n
        for item in (kit_raw.get("props") or [])
        if (n := ref(item.get("tile_id"))) is not None
    }
    decor = {
        slugify(item["kind"]): n
        for item in (kit_raw.get("decor") or [])
        if (n := ref(item.get("tile_id"))) is not None
    }

    return LabelProposal(
        entries=entries,
        description=str(payload.get("description") or f"{prefix.replace('_', ' ')} maps"),
        floor=ref(kit_raw.get("floor")),
        walls=walls,
        wall_set_coherent=wall_set_coherent,
        uniform_wall=uniform_wall,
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
    assigned_kinds: dict[str, str] | None = None,
) -> str:
    """Resolve a user-provided local tile ID (e.g. '12') or existing catalog name (e.g. 'key').

    Promotes pack-local entries to `confidence: high` and sets `kind` to match the kit slot,
    rejecting reuse of a local tile already assigned to a core slot with a different kind.
    """
    token = token.strip()
    entry: dict[str, Any] | None = None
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
    elif token in entries_by_name:
        entry = entries_by_name[token]
    elif token in existing_catalog:
        return token
    else:
        raise ValueError(f"Unknown tile ID or catalog name: {token!r}")

    name = str(entry["name"])
    if assigned_kinds is not None:
        prev_kind = assigned_kinds.get(name)
        if prev_kind is not None and prev_kind != required_kind:
            raise ValueError(
                f"Tile {name!r} is already assigned as '{prev_kind}' "
                f"and cannot be reused as '{required_kind}'."
            )
        assigned_kinds[name] = required_kind
    entry["kind"] = required_kind
    entry["confidence"] = "high"
    if blocking is not None:
        entry["blocking"] = blocking
    return name


def interactive_configure_kit(
    proposal: LabelProposal,
    *,
    pack_name: str,
    kit_name: str,
    tile_count: int,
    existing_catalog: dict[str, dict[str, Any]],
    existing_kits: dict[str, dict[str, Any]] | None = None,
    interactive: bool = True,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Prompt the user to confirm/adjust kit slots and finalize catalog entries.

    Returns `(kit_name, finalized_pack_entries, kit_dict)`.
    """
    entries_by_id = {int(e["id"]): dict(e) for e in proposal.entries}
    entries_by_name = {str(e["name"]): e for e in entries_by_id.values()}
    assigned_kinds: dict[str, str] = {}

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
                    assigned_kinds=assigned_kinds,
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
                trial_by_id = {k: dict(v) for k, v in entries_by_id.items()}
                trial_by_name = {str(e["name"]): e for e in trial_by_id.values()}
                trial_assigned = dict(assigned_kinds)
                resolved: list[str] = []
                for tok in tokens:
                    if tok.isdigit() and not (0 <= int(tok) < tile_count):
                        raise ValueError(f"Tile ID {tok} out of range 0..{tile_count - 1}")
                    resolved.append(
                        _ensure_entry(
                            trial_by_id,
                            trial_by_name,
                            existing_catalog,
                            tok,
                            pack_name=pack_name,
                            required_kind=required_kind,
                            blocking=False,
                            assigned_kinds=trial_assigned,
                        )
                    )
                entries_by_id.clear()
                entries_by_id.update(trial_by_id)
                entries_by_name.clear()
                entries_by_name.update(trial_by_name)
                assigned_kinds.clear()
                assigned_kinds.update(trial_assigned)
                return list(dict.fromkeys(resolved))
            except ValueError as exc:
                if not interactive:
                    raise
                print_fn(f"  {exc}")

    chosen_kit = slugify(ask("Kit name", kit_name))
    description = ask("Kit description (for LLM)", proposal.description or f"{chosen_kit} maps")

    print_fn("\nCore tiles (enter a local tile ID from the numbered grid, or an existing name):")
    floor = ask_tile("  floor", proposal.floor, required_kind="floor", blocking=False)

    # Walls: allow a single uniform wall tile or `copy:<kit>` to fill all 12 slots, or per-side.
    default_wall = (
        proposal.walls.get("top")
        or next(iter(proposal.walls.values()), None)
        or proposal.uniform_wall
    )
    walls: dict[str, str] = {}
    kits_map = existing_kits or {}
    if not proposal.wall_set_coherent:
        copy_hint = f" or 'copy:<kit>' ({', '.join(sorted(kits_map))})" if kits_map else ""
        print_fn(
            "  Note: no complete matching 12-tile wall set was detected in this pack. "
            f"Pick one uniform border tile{copy_hint} to avoid mismatched wall fragments."
        )
    if interactive and not proposal.walls:
        copy_opt = f", 'copy:<kit>' ({'/'.join(sorted(kits_map))})" if kits_map else ""
        while True:
            shared_wall = ask(
                f"  uniform wall tile for all 12 sides/corners{copy_opt}, "
                "or 'custom' to set each side separately",
                proposal.uniform_wall or "",
            )
            if not shared_wall or shared_wall.lower() == "custom":
                break
            if shared_wall.lower().startswith("copy:"):
                src_kit = shared_wall.split(":", 1)[1].strip()
                src_walls = (kits_map.get(src_kit) or {}).get("walls")
                if isinstance(src_walls, dict) and all(s in src_walls for s in WALL_SLOTS):
                    walls = {slot: str(src_walls[slot]) for slot in WALL_SLOTS}
                    break
                avail = ", ".join(sorted(kits_map)) or "none"
                print_fn(f"  Unknown kit {src_kit!r} (available: {avail}).")
                continue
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
                    assigned_kinds=assigned_kinds,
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

    # Promote proposed props and decor, keeping `kind` consistent with `blocking` as required by
    # backend/app/tileset.py: blocking -> "object", non-blocking -> "decor" or "item".
    # Never mutate `kind` on tiles already claimed by core slots (floor, walls, doors, objects).
    core_tiles: set[str] = {floor, *walls.values(), *doors.values()}
    for val in objects.values():
        if isinstance(val, list):
            core_tiles.update(val)
        elif isinstance(val, str):
            core_tiles.add(val)

    def _flexible_compatible(entry: dict[str, Any]) -> bool:
        blocks = bool(entry.get("blocking"))
        wants = ("object",) if blocks else ("decor", "item")
        return entry.get("kind") in wants

    def promote_flexible(tile_name: str) -> str | None:
        if tile_name in entries_by_name:
            entry = entries_by_name[tile_name]
            if tile_name in core_tiles:
                return tile_name if _flexible_compatible(entry) else None
            entry["confidence"] = "high"
            if entry.get("blocking"):
                entry["kind"] = "object"
            elif entry.get("kind") not in ("decor", "item"):
                entry["kind"] = "decor"
            return tile_name
        if tile_name in existing_catalog:
            ref = existing_catalog[tile_name]
            if ref.get("confidence") == "high" and _flexible_compatible(ref):
                return tile_name
        return None

    wall_set = set(walls.values())
    props: dict[str, str] = {}
    for prop_kind, tile_name in proposal.props.items():
        resolved = promote_flexible(tile_name)
        if resolved:
            props[prop_kind] = resolved

    decor: dict[str, str] = {}
    for decor_kind, tile_name in proposal.decor.items():
        if tile_name in wall_set:
            continue
        resolved = promote_flexible(tile_name)
        if resolved:
            decor[decor_kind] = resolved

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
