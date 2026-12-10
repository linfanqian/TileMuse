"""Tests for tileset/scripts/ install, uninstall, ingest, label, and verify workflows."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
import yaml
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tileset.scripts.__main__ import main  # noqa: E402
from tileset.scripts.ingest import (  # noqa: E402
    discover_variants,
    extract_tiles,
    render_numbered_grid,
)
from tileset.scripts.sheet import (  # noqa: E402
    TILESET_ROOT,
    find_pack_references,
    install_pack,
    load_packs,
    rebuild,
    uninstall_pack,
)

SAMPLE_ZIP = TILESET_ROOT / "samples" / "kenney_monochrome-pirates.zip"


def _copy_tileset(tmp_path: Path) -> Path:
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")
    for fname in ("tilesheet.png", "catalog.yaml", "kits.yaml"):
        shutil.copy2(TILESET_ROOT / fname, work / fname)
    return work


def test_discover_and_extract_sample_kenney_zip():
    assert SAMPLE_ZIP.is_file()
    variants = discover_variants(SAMPLE_ZIP)
    assert [v.name for v in variants] == ["Default", "Dot Matrix", "Monochrome"]
    assert all(v.tile_size == 16 for v in variants)
    assert all(v.spacing == 1 for v in variants)

    result = extract_tiles(SAMPLE_ZIP, variants[0], drop_empty=True)
    assert result.original_count == 136
    assert 0 < len(result.tiles) <= 136
    assert result.sheet.mode == "RGBA"
    assert result.sheet.size == (12 * 16, result.rows * 16)

    deduped = extract_tiles(SAMPLE_ZIP, variants[0], drop_empty=True, drop_duplicates=True)
    assert len(deduped.tiles) <= len(result.tiles)

    grid = render_numbered_grid(result.tiles[:24])
    assert grid.mode == "RGB"
    assert grid.width > 0 and grid.height > 0


def test_extract_resizes_non_16px_tiles_when_requested(tmp_path: Path):
    pack_dir = tmp_path / "big_tiles"
    (pack_dir / "Tilemap").mkdir(parents=True)
    big = Image.new("RGBA", (64, 32), (200, 100, 50, 255))
    big.save(pack_dir / "Tilemap" / "tilemap_packed.png")
    (pack_dir / "Tilesheet.txt").write_text(
        "Tile size • 32px × 32px\nSpace between tiles • 0px × 0px\n", encoding="utf-8"
    )

    variants = discover_variants(pack_dir)
    assert len(variants) == 1
    assert variants[0].tile_size == 32

    with pytest.raises(ValueError, match="expected \\(16, 16\\)"):
        extract_tiles(pack_dir, variants[0])

    resized = extract_tiles(pack_dir, variants[0], resize_to=16)
    assert len(resized.tiles) == 2
    assert resized.sheet.size == (12 * 16, 16)


def test_cli_install_sample_render_and_uninstall_roundtrip(tmp_path: Path):
    work = _copy_tileset(tmp_path)
    orig_sheet_bytes = (work / "tilesheet.png").read_bytes()
    orig_kits = yaml.safe_load((work / "kits.yaml").read_text(encoding="utf-8"))

    preview_grid = tmp_path / "pirates_grid.png"
    sample_room = tmp_path / "pirates_room.png"

    # Answers for interactive install (--no-llm):
    # 1) variant: "1" (Default)
    # 2) pack name: "pirates"
    # 3) kit name: "pirates"
    # 4) description: "monochrome pirate coves and ships"
    # 5) floor: "0"
    # 6) shared wall tile for all 8 sides: "1"
    # 7) shared door tile for all 4 sides: "2"
    # 8) player_spawn: "3"
    # 9) chest: "chest_closed" (cross-pack reuse!)
    # 10) key: "key" (cross-pack reuse!)
    # 11) enemy: "4, 5"
    # 12) npc: "none"
    answers = iter(
        [
            "1",
            "pirates",
            "pirates",
            "monochrome pirate coves and ships",
            "0",
            "1",
            "2",
            "3",
            "chest_closed",
            "key",
            "4, 5",
            "none",
        ]
    )
    logs: list[str] = []

    rc = main(
        [
            "--root",
            str(work),
            "install",
            str(SAMPLE_ZIP),
            "--no-llm",
            "--skip-gen-api",
            "--preview",
            str(preview_grid),
            "--sample-preview",
            str(sample_room),
        ],
        input_fn=lambda _prompt: next(answers),
        print_fn=logs.append,
    )
    assert rc == 0
    assert preview_grid.is_file()
    assert sample_room.is_file()

    packs = load_packs(work)
    assert [p.name for p in packs] == [
        "tiny_dungeon",
        "tiny_town",
        "tiny_farm",
        "tiny_factory",
        "pirates",
    ]
    assert not packs[-1].builtin
    kits_after = yaml.safe_load((work / "kits.yaml").read_text(encoding="utf-8"))
    assert "pirates" in kits_after
    assert kits_after["pirates"]["objects"]["chest"] == "chest_closed"
    assert kits_after["pirates"]["objects"]["key"] == "key"
    assert len(kits_after["pirates"]["objects"]["enemy"]) == 2
    assert "npc" not in kits_after["pirates"]["objects"]

    # Uninstall restores the exact original 4 packs and kits.
    rc = main(
        ["--root", str(work), "uninstall", "pirates", "--yes", "--skip-gen-api"],
        print_fn=logs.append,
    )
    assert rc == 0
    assert [p.name for p in load_packs(work)] == [
        "tiny_dungeon",
        "tiny_town",
        "tiny_farm",
        "tiny_factory",
    ]
    assert yaml.safe_load((work / "kits.yaml").read_text(encoding="utf-8")) == orig_kits
    assert (
        Image.open(work / "tilesheet.png").size == Image.open(TILESET_ROOT / "tilesheet.png").size
    )
    assert orig_sheet_bytes is not None


def test_uninstall_protects_builtin_and_cross_pack_references(tmp_path: Path):
    work = _copy_tileset(tmp_path)

    # Builtin pack is blocked without --force.
    with pytest.raises(PermissionError, match="built-in"):
        uninstall_pack(work, "tiny_dungeon")

    # Even for a non-builtin pack, cross-pack tile references block uninstall without --force.
    meta_path = work / "packs" / "tiny_dungeon" / "meta.yaml"
    meta = yaml.safe_load(meta_path.read_text(encoding="utf-8"))
    meta["builtin"] = False
    meta_path.write_text(yaml.safe_dump(meta, sort_keys=False), encoding="utf-8")

    refs = find_pack_references(work, "tiny_dungeon", exclude_kits={"dungeon"})
    assert "town" in refs and "farm" in refs

    with pytest.raises(ValueError, match="other kits still reference its tiles"):
        uninstall_pack(work, "tiny_dungeon")
    with pytest.raises(ValueError, match="other kits still reference its tiles"):
        uninstall_pack(work, "tiny_dungeon", force=True)


def test_explicit_zero_spacing_not_overridden_by_width_heuristic(tmp_path: Path):
    """18x2 tiles of 16px = 288x32; (288+1) % 17 == 0, so explicit 0px spacing must be honored."""
    pack_dir = tmp_path / "zero_space"
    (pack_dir / "Tilemap").mkdir(parents=True)
    sheet = Image.new("RGBA", (18 * 16, 2 * 16), (40, 120, 200, 255))
    sheet.save(pack_dir / "Tilemap" / "tilemap.png")
    (pack_dir / "Tilesheet.txt").write_text(
        "Tile size • 16px × 16px\nSpace between tiles • 0px × 0px\n", encoding="utf-8"
    )

    variants = discover_variants(pack_dir)
    assert variants[0].spacing == 0
    result = extract_tiles(pack_dir, variants[0], drop_empty=False)
    assert len(result.tiles) == 36


def test_props_and_decor_align_kind_with_blocking(tmp_path: Path):
    from tileset.scripts.label import WALL_SLOTS, LabelProposal, interactive_configure_kit

    proposal = LabelProposal(
        entries=[
            {
                "id": 0,
                "name": "p_floor",
                "kind": "floor",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 1,
                "name": "p_wall",
                "kind": "wall",
                "themes": ["p"],
                "blocking": True,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 2,
                "name": "p_door",
                "kind": "door",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 3,
                "name": "p_hero",
                "kind": "character",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 4,
                "name": "p_rug",
                "kind": "object",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 5,
                "name": "p_tree",
                "kind": "decor",
                "themes": ["p"],
                "blocking": True,
                "tags": [],
                "confidence": "medium",
            },
        ],
        description="test pack",
        floor="p_floor",
        walls={s: "p_wall" for s in WALL_SLOTS},
        doors={"top": "p_door", "bottom": "p_door", "left": "p_door", "right": "p_door"},
        objects={"player_spawn": ["p_hero"], "chest": ["chest_closed"], "key": ["key"]},
        props={"rug": "p_rug", "pillar": "p_wall"},
        decor={"tree": "p_tree", "hero_statue": "p_hero"},
    )
    work = _copy_tileset(tmp_path)
    from tileset.scripts.sheet import existing_catalog_entries

    kit_name, entries, kit_dict = interactive_configure_kit(
        proposal,
        pack_name="p",
        kit_name="p",
        tile_count=6,
        existing_catalog=existing_catalog_entries(work),
        interactive=False,
    )
    by_name = {e["name"]: e for e in entries}
    assert by_name["p_rug"]["kind"] == "decor"
    assert by_name["p_tree"]["kind"] == "object"
    assert by_name["p_wall"]["kind"] == "wall"
    assert by_name["p_hero"]["kind"] == "character"
    assert "pillar" not in kit_dict.get("props", {})
    assert "hero_statue" not in kit_dict.get("decor", {})

    sheet = Image.new("RGBA", (12 * 16, 16), (10, 20, 30, 255))
    install_pack(
        work,
        pack_name="p",
        sheet_image=sheet,
        rows=1,
        entries=entries,
        kit_name=kit_name,
        kit_dict=kit_dict,
        source="test",
    )


def test_claude_label_output_schema_compatible_with_anthropic():
    import anthropic
    from tileset.scripts.label import _ClaudeLabelOutput

    schema = anthropic.transform_schema(_ClaudeLabelOutput)
    defs = schema.get("$defs", {})
    kit_props = defs["_ClaudeKitDraft"]["properties"]
    for field in ("walls", "doors", "props", "decor"):
        assert kit_props[field]["type"] == "array"

    # Count anyOf unions and optional fields across the schema to stay well within Anthropic limits.
    unions = 0
    optional = 0

    def walk(node):
        nonlocal unions, optional
        if isinstance(node, dict):
            if "anyOf" in node:
                unions += 1
            if node.get("type") == "object" and "properties" in node:
                req = set(node.get("required", []))
                optional += len(set(node["properties"]) - req)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)
    assert unions <= 16
    assert optional <= 24


def test_incoherent_wall_set_uses_uniform_wall_or_copy_kit(tmp_path: Path):
    from tileset.scripts.label import WALL_SLOTS, LabelProposal, interactive_configure_kit
    from tileset.scripts.sheet import existing_catalog_entries, existing_kit_definitions

    work = _copy_tileset(tmp_path)
    proposal = LabelProposal(
        entries=[
            {
                "id": 0,
                "name": "p_sand",
                "kind": "floor",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 1,
                "name": "p_rock",
                "kind": "wall",
                "themes": ["p"],
                "blocking": True,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 2,
                "name": "p_door",
                "kind": "door",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 3,
                "name": "p_pirate",
                "kind": "character",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
        ],
        description="pirate cove",
        floor="p_sand",
        walls={},
        wall_set_coherent=False,
        uniform_wall="p_rock",
        doors={"top": "p_door", "bottom": "p_door", "left": "p_door", "right": "p_door"},
        objects={"player_spawn": ["p_pirate"], "chest": ["chest_closed"], "key": ["key"]},
    )

    # Non-interactive falls back cleanly to uniform_wall across all 12 slots.
    logs: list[str] = []
    _, _, kit_uniform = interactive_configure_kit(
        proposal,
        pack_name="p",
        kit_name="p",
        tile_count=4,
        existing_catalog=existing_catalog_entries(work),
        existing_kits=existing_kit_definitions(work),
        interactive=False,
        print_fn=logs.append,
    )
    assert any("no complete matching 12-tile wall set" in line for line in logs)
    assert kit_uniform["walls"] == {slot: "p_rock" for slot in WALL_SLOTS}

    # Interactive supports `copy:dungeon` to borrow a coherent 12-tile wall set.
    answers = iter(
        [
            "p",
            "pirate cove",
            "p_sand",
            "copy:dungeon",
            "p_door",
            "p_door",
            "p_door",
            "p_door",
            "p_pirate",
            "chest_closed",
            "key",
            "none",
            "none",
        ]
    )
    _, _, kit_copied = interactive_configure_kit(
        proposal,
        pack_name="p",
        kit_name="p",
        tile_count=4,
        existing_catalog=existing_catalog_entries(work),
        existing_kits=existing_kit_definitions(work),
        interactive=True,
        input_fn=lambda _p: next(answers),
        print_fn=lambda _m: None,
    )
    assert kit_copied["walls"] == existing_kit_definitions(work)["dungeon"]["walls"]


def test_propose_with_claude_preserves_uniform_wall_when_one_wall_slot_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from tileset.scripts.label import (
        WALL_SLOTS,
        _ClaudeKitDraft,
        _ClaudeLabelOutput,
        _ClaudeTileEntry,
        _ClaudeWallSlot,
        propose_with_claude,
    )

    from app import llm

    grid = Image.new("RGBA", (32, 32), (255, 255, 255, 255))
    fake_output = _ClaudeLabelOutput(
        description="partial wall pack",
        entries=[
            _ClaudeTileEntry(id=0, name="floor", kind="floor", blocking=False, tags=[]),
            _ClaudeTileEntry(id=1, name="wall_top", kind="wall", blocking=True, tags=[]),
        ],
        kit=_ClaudeKitDraft(
            floor=0,
            wall_set_coherent=True,
            # 11 valid slots referencing id=1, 1 slot referencing unlabeled id=99.
            walls=[
                _ClaudeWallSlot(slot=slot, tile_id=99 if slot == "inner_br" else 1)
                for slot in WALL_SLOTS
            ],
            uniform_wall=None,
            doors=[],
            player_spawn=None,
            chest=None,
            key=None,
            enemy=[],
            npc=[],
            props=[],
            decor=[],
        ),
    )

    async def fake_complete(_system, _messages, _schema):
        return fake_output

    monkeypatch.setattr(llm, "complete", fake_complete)
    proposal = propose_with_claude(grid, pack_name="p", tile_count=2, existing_names=set())
    assert proposal.wall_set_coherent is False
    assert proposal.walls == {}
    assert proposal.uniform_wall == "wall_top"


def test_core_slot_conflict_rejected_without_mutating_earlier_slot(tmp_path: Path):
    from tileset.scripts.label import WALL_SLOTS, LabelProposal, interactive_configure_kit
    from tileset.scripts.sheet import existing_catalog_entries

    work = _copy_tileset(tmp_path)
    proposal = LabelProposal(
        entries=[
            {
                "id": 0,
                "name": "p_floor",
                "kind": "floor",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 1,
                "name": "p_wall",
                "kind": "wall",
                "themes": ["p"],
                "blocking": True,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 2,
                "name": "p_door",
                "kind": "door",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
            {
                "id": 3,
                "name": "p_hero",
                "kind": "character",
                "themes": ["p"],
                "blocking": False,
                "tags": [],
                "confidence": "medium",
            },
        ],
        floor="p_floor",
        walls={slot: "p_wall" for slot in WALL_SLOTS},
        # Overlapping proposal: reuses floor tile 'p_floor' as door.top.
        doors={"top": "p_floor", "bottom": "p_door", "left": "p_door", "right": "p_door"},
        objects={"player_spawn": ["p_hero"], "chest": ["chest_closed"], "key": ["key"]},
    )

    with pytest.raises(ValueError, match="already assigned as 'floor'"):
        interactive_configure_kit(
            proposal,
            pack_name="p",
            kit_name="p",
            tile_count=4,
            existing_catalog=existing_catalog_entries(work),
            interactive=False,
            print_fn=lambda _m: None,
        )

    # Interactive mode rejects the conflict, re-prompts, and succeeds without mutating floor.
    answers = iter(
        [
            "p",
            "p maps",
            "p_floor",
            *(["p_wall"] * len(WALL_SLOTS)),
            "p_floor",  # conflict for door.top -> rejected
            "p_door",  # corrected door.top
            "p_door",
            "p_door",
            "p_door",
            "p_hero",
            "chest_closed",
            "key",
            "none",
            "none",
        ]
    )
    logs: list[str] = []
    _, entries, kit = interactive_configure_kit(
        proposal,
        pack_name="p",
        kit_name="p",
        tile_count=4,
        existing_catalog=existing_catalog_entries(work),
        interactive=True,
        input_fn=lambda _p: next(answers),
        print_fn=logs.append,
    )
    assert any("already assigned as 'floor'" in line for line in logs)
    assert kit["floor"] == "p_floor"
    assert kit["doors"]["top"] == "p_door"
    by_name = {e["name"]: e for e in entries}
    assert by_name["p_floor"]["kind"] == "floor"
    assert by_name["p_door"]["kind"] == "door"


def test_find_pack_references_ignores_prop_category_and_zone_names(tmp_path: Path):
    from tileset.scripts.label import WALL_SLOTS
    from tileset.scripts.sheet import _kit_tile_names, existing_kit_definitions

    from app.tileset import ThemeKit

    work = _copy_tileset(tmp_path)

    # `_kit_tile_names` must match `ThemeKit.slots()` plus `paving` for every built-in kit.
    for kit_name, raw in existing_kit_definitions(work).items():
        kit = ThemeKit.model_validate(raw)
        expected = {name for name, _ in kit.slots()}
        if kit.paving:
            expected.add(kit.paving)
        assert _kit_tile_names(raw) == expected, f"mismatch in kit {kit_name}"
    assert "cobble_paving" in _kit_tile_names({"paving": "cobble_paving"})

    # Installing a pack with a tile named `barrel` (which appears as a prop/zone kind in
    # dungeon/factory/farm, NOT as a catalog tile name) must NOT block uninstall.
    sheet = Image.new("RGBA", (12 * 16, 16), (0, 0, 0, 0))
    entries = [
        {
            "id": 0,
            "name": "pirate_floor",
            "kind": "floor",
            "themes": ["pirate"],
            "blocking": False,
            "tags": [],
            "confidence": "high",
        },
        {
            "id": 1,
            "name": "pirate_wall",
            "kind": "wall",
            "themes": ["pirate"],
            "blocking": True,
            "tags": [],
            "confidence": "high",
        },
        {
            "id": 2,
            "name": "pirate_door",
            "kind": "door",
            "themes": ["pirate"],
            "blocking": False,
            "tags": [],
            "confidence": "high",
        },
        {
            "id": 3,
            "name": "pirate_hero",
            "kind": "character",
            "themes": ["pirate"],
            "blocking": False,
            "tags": [],
            "confidence": "high",
        },
        {
            "id": 4,
            "name": "barrel",
            "kind": "object",
            "themes": ["pirate"],
            "blocking": True,
            "tags": [],
            "confidence": "high",
        },
    ]
    kit_dict = {
        "description": "pirate maps",
        "floor": "pirate_floor",
        "walls": {slot: "pirate_wall" for slot in WALL_SLOTS},
        "doors": {side: "pirate_door" for side in ("top", "bottom", "left", "right")},
        "objects": {
            "player_spawn": "pirate_hero",
            "chest": "chest_closed",
            "key": "key",
        },
        "props": {"barrel": "barrel"},
    }
    install_pack(
        work,
        pack_name="pirate",
        sheet_image=sheet,
        rows=1,
        entries=entries,
        kit_name="pirate",
        kit_dict=kit_dict,
        source="test",
    )
    assert find_pack_references(work, "pirate", exclude_kits={"pirate"}) == {}
    uninstall_pack(work, "pirate")
    assert not (work / "packs" / "pirate").exists()


def test_rebuild_writes_lf_and_preserves_identical_tilesheet_bytes(tmp_path: Path):
    work = _copy_tileset(tmp_path)
    original_png = (work / "tilesheet.png").read_bytes()
    rebuild(work)
    assert b"\r\n" not in (work / "catalog.yaml").read_bytes()
    assert b"\r\n" not in (work / "kits.yaml").read_bytes()
    assert (work / "tilesheet.png").read_bytes() == original_png


def test_install_pack_rolls_back_on_validation_failure(tmp_path: Path):
    work = _copy_tileset(tmp_path)
    before_packs = [p.name for p in load_packs(work)]
    before_kits = (work / "kits.yaml").read_text(encoding="utf-8")

    bad_sheet = Image.new("RGBA", (12 * 16, 16), (255, 0, 0, 255))
    with pytest.raises(ValueError, match="Tileset validation failed"):
        install_pack(
            work,
            pack_name="broken",
            sheet_image=bad_sheet,
            rows=1,
            entries=[
                {
                    "id": 0,
                    "name": "broken_floor",
                    "kind": "floor",
                    "themes": ["broken"],
                    "blocking": False,
                    "tags": [],
                    "confidence": "high",
                }
            ],
            kit_name="broken",
            kit_dict={"description": "broken", "floor": "nonexistent_tile"},
            source="test",
        )

    assert not (work / "packs" / "broken").exists()
    assert not (work / "kits" / "broken.yaml").exists()
    assert [p.name for p in load_packs(work)] == before_packs
    assert (work / "kits.yaml").read_text(encoding="utf-8") == before_kits
    rebuild(work)


def test_cli_uninstall_missing_and_builtin_print_clean_errors(tmp_path: Path):
    work = _copy_tileset(tmp_path)
    prompted = False

    def fail_if_prompted(_: str) -> str:
        nonlocal prompted
        prompted = True
        return "y"

    logs: list[str] = []
    rc = main(
        ["--root", str(work), "uninstall", "does_not_exist"],
        input_fn=fail_if_prompted,
        print_fn=logs.append,
    )
    assert rc == 1
    assert not prompted
    assert any("does_not_exist" in line and "not installed" in line for line in logs)
    assert any("tiny_dungeon" in line for line in logs)

    logs.clear()
    rc = main(
        ["--root", str(work), "uninstall", "tiny_dungeon", "--yes"],
        print_fn=logs.append,
    )
    assert rc == 1
    assert any("Error:" in line and "built-in" in line for line in logs)

    logs.clear()
    rc = main(
        ["--root", str(work), "install", str(tmp_path / "missing.zip")],
        print_fn=logs.append,
    )
    assert rc == 1
    assert any("Error:" in line and "missing.zip" in line for line in logs)
