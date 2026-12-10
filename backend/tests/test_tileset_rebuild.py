"""Tests for tileset/scripts/sheet.py and CLI rebuild/list."""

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
from tileset.scripts.sheet import TILESET_ROOT, load_packs, rebuild  # noqa: E402


def test_builtin_packs_load_in_expected_order():
    packs = load_packs(TILESET_ROOT)
    assert [p.name for p in packs] == [
        "tiny_dungeon",
        "tiny_town",
        "tiny_farm",
        "tiny_factory",
    ]
    assert all(p.builtin for p in packs)
    assert [(p.id_start, p.id_end) for p in packs] == [
        (0, 132),
        (132, 264),
        (264, 396),
        (396, 528),
    ]


def test_committed_merged_artifacts_match_rebuild(tmp_path: Path):
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")

    rebuild(work)

    committed_img = Image.open(TILESET_ROOT / "tilesheet.png").convert("RGBA")
    rebuilt_img = Image.open(work / "tilesheet.png").convert("RGBA")
    assert committed_img.size == rebuilt_img.size
    assert committed_img.tobytes() == rebuilt_img.tobytes()

    assert yaml.safe_load((TILESET_ROOT / "catalog.yaml").read_text(encoding="utf-8")) == (
        yaml.safe_load((work / "catalog.yaml").read_text(encoding="utf-8"))
    )
    committed_kits = yaml.safe_load((TILESET_ROOT / "kits.yaml").read_text(encoding="utf-8"))
    rebuilt_kits = yaml.safe_load((work / "kits.yaml").read_text(encoding="utf-8"))
    assert committed_kits == rebuilt_kits
    assert list(committed_kits.keys()) == list(rebuilt_kits.keys())


def test_rebuild_rejects_bad_sheet_dimensions(tmp_path: Path):
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")

    Image.new("RGBA", (32, 32)).save(work / "packs" / "tiny_dungeon" / "sheet.png")
    with pytest.raises(ValueError, match="expected"):
        rebuild(work)


def test_rebuild_rejects_out_of_range_local_id(tmp_path: Path):
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")

    cat_path = work / "packs" / "tiny_dungeon" / "catalog.yaml"
    cat = yaml.safe_load(cat_path.read_text(encoding="utf-8"))
    cat["entries"][0]["id"] = 999
    cat_path.write_text(yaml.safe_dump(cat, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="out-of-range id"):
        rebuild(work)


def test_rebuild_rejects_duplicate_entry_name_across_packs(tmp_path: Path):
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")

    cat_path = work / "packs" / "tiny_town" / "catalog.yaml"
    cat = yaml.safe_load(cat_path.read_text(encoding="utf-8"))
    cat["entries"][0]["name"] = "sand_floor_a"
    cat_path.write_text(yaml.safe_dump(cat, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate catalog entry name"):
        rebuild(work)


def test_rebuild_rejects_invalid_kit_without_overwriting_artifacts(tmp_path: Path):
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")
    rebuild(work)

    before_kits = (work / "kits.yaml").read_text(encoding="utf-8")
    kit_path = work / "kits" / "dungeon.yaml"
    kit = yaml.safe_load(kit_path.read_text(encoding="utf-8"))
    kit["floor"] = "nonexistent_tile"
    kit_path.write_text(yaml.safe_dump(kit, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="nonexistent_tile"):
        rebuild(work)
    assert (work / "kits.yaml").read_text(encoding="utf-8") == before_kits


def test_rebuild_allows_new_prop_kind_not_in_repo_kits(tmp_path: Path):
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")

    kit_path = work / "kits" / "dungeon.yaml"
    kit = yaml.safe_load(kit_path.read_text(encoding="utf-8"))
    sample_tile = next(iter(kit["props"].values()))
    kit["props"]["custom_prop_for_test"] = sample_tile
    kit_path.write_text(yaml.safe_dump(kit, sort_keys=False), encoding="utf-8")

    rebuild(work)
    rebuilt_kits = yaml.safe_load((work / "kits.yaml").read_text(encoding="utf-8"))
    assert rebuilt_kits["dungeon"]["props"]["custom_prop_for_test"] == sample_tile


def test_cli_list_and_rebuild(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    work = tmp_path / "tileset"
    shutil.copytree(TILESET_ROOT / "packs", work / "packs")
    shutil.copytree(TILESET_ROOT / "kits", work / "kits")

    assert main(["--root", str(work), "list"]) == 0
    out = capsys.readouterr().out
    assert "tiny_dungeon" in out
    assert "builtin" in out

    assert main(["--root", str(work), "rebuild"]) == 0
    assert (work / "tilesheet.png").is_file()
    assert (work / "catalog.yaml").is_file()
    assert (work / "kits.yaml").is_file()
