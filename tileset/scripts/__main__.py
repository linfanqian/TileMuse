"""CLI entry point: `uv run --project backend python -m tileset.scripts <command>`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tileset.scripts.sheet import TILESET_ROOT, load_packs, rebuild


def _cmd_rebuild(root: Path) -> int:
    packs = rebuild(root)
    total_rows = sum(p.rows for p in packs)
    print(f"Rebuilt {root / 'tilesheet.png'} ({len(packs)} packs, {total_rows} rows)")
    return 0


def _cmd_list(root: Path) -> int:
    packs = load_packs(root)
    for pack in packs:
        tag = "builtin" if pack.builtin else "custom"
        kits = ", ".join(pack.kits) if pack.kits else "-"
        row_end = pack.row_start + pack.rows - 1
        print(
            f"{pack.name:<16} [{tag:<7}]  rows {pack.row_start:>2}-{row_end:<2}  "
            f"ids {pack.id_start:>3}-{pack.id_end - 1:<3}  kits: {kits}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tileset.scripts",
        description="Manage TileMuse tileset packs and kits.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=TILESET_ROOT,
        help="Path to the tileset directory (default: repo tileset/).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser(
        "rebuild", help="Merge packs/ and kits/ into tilesheet.png, catalog.yaml, kits.yaml"
    )
    sub.add_parser("list", help="List installed tileset packs and their tile ID ranges")

    args = parser.parse_args(argv)
    if args.command == "rebuild":
        return _cmd_rebuild(args.root)
    if args.command == "list":
        return _cmd_list(args.root)
    return 1


if __name__ == "__main__":
    sys.exit(main())
