"""CLI entry point: `uv run --project backend python -m tileset.scripts <command>`."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from tileset.scripts.ingest import (
    VariantSource,
    discover_variants,
    extract_tiles,
    render_numbered_grid,
)
from tileset.scripts.label import (
    interactive_configure_kit,
    propose_empty,
    propose_with_claude,
    slugify,
)
from tileset.scripts.sheet import (
    REPO_ROOT,
    TILE_SIZE,
    TILESET_ROOT,
    existing_catalog_entries,
    existing_kit_definitions,
    install_pack,
    load_packs,
    rebuild,
    uninstall_pack,
)
from tileset.scripts.verify import render_sample_room, sync_frontend_api


def _choose_variant(
    variants: list[VariantSource],
    requested: str | None,
    *,
    interactive: bool,
    input_fn: Callable[[str], str],
    print_fn: Callable[[str], None],
) -> VariantSource:
    if requested:
        for v in variants:
            if v.name.lower() == requested.lower():
                return v
        names = ", ".join(v.name for v in variants)
        raise ValueError(f"Variant {requested!r} not found. Available: {names}")

    if len(variants) == 1 or not interactive:
        return variants[0]

    print_fn("Found multiple style variants in archive:")
    for i, v in enumerate(variants, 1):
        size_note = f"{v.tile_size}x{v.tile_size}" if v.tile_size else "auto"
        print_fn(f"  {i}. {v.name} ({size_note})")
    while True:
        ans = input_fn(f"Select variant [1-{len(variants)}, default 1]: ").strip()
        if not ans:
            return variants[0]
        if ans.isdigit() and 1 <= int(ans) <= len(variants):
            return variants[int(ans) - 1]
        for v in variants:
            if v.name.lower() == ans.lower():
                return v
        print_fn(f"  Enter a number 1-{len(variants)} or a variant name.")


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


def _cmd_install(
    args: argparse.Namespace,
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> int:
    source = args.source.resolve()
    root = args.root
    interactive = not args.non_interactive

    variants = discover_variants(source)
    variant = _choose_variant(
        variants,
        args.variant,
        interactive=interactive,
        input_fn=input_fn,
        print_fn=print_fn,
    )

    resize_to = TILE_SIZE if args.resize else None
    if variant.tile_size and variant.tile_size != TILE_SIZE and resize_to is None:
        if interactive:
            ans = input_fn(
                f"Tiles are {variant.tile_size}px (TileMuse uses {TILE_SIZE}px). "
                "Resize with nearest-neighbor? [Y/n]: "
            ).strip()
            if ans.lower() in ("", "y", "yes"):
                resize_to = TILE_SIZE

    result = extract_tiles(
        source,
        variant,
        drop_empty=not args.keep_empty,
        drop_duplicates=args.dedupe,
        resize_to=resize_to,
    )
    print_fn(
        f"Ingested {variant.name!r}: kept {len(result.tiles)}/{result.original_count} tiles "
        f"(dropped {result.dropped_empty} empty, {result.dropped_duplicates} duplicates) -> "
        f"{result.rows} rows."
    )

    default_pack = slugify(args.pack or source.stem.removeprefix("kenney_"))
    if interactive and not args.pack:
        ans = input_fn(f"Pack name [{default_pack}]: ").strip()
        pack_name = slugify(ans) if ans else default_pack
    else:
        pack_name = default_pack

    grid = render_numbered_grid(result.tiles)
    if args.preview:
        preview_path = args.preview
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        grid.save(preview_path)
    else:
        fd, raw_path = tempfile.mkstemp(prefix=f"{pack_name}_grid_", suffix=".png")
        preview_path = Path(raw_path)
        with os.fdopen(fd, "wb") as handle:
            grid.save(handle, format="PNG")
    print_fn(f"Saved numbered tile grid for reference: {preview_path}")

    existing = existing_catalog_entries(root)
    if args.no_llm:
        proposal = propose_empty(pack_name, len(result.tiles), set(existing))
    else:
        print_fn("Calling Claude Vision to draft tile labels and kit slots...")
        proposal = propose_with_claude(grid, pack_name, len(result.tiles), set(existing))

    default_kit = slugify(args.kit or pack_name)
    kit_name, entries, kit_dict = interactive_configure_kit(
        proposal,
        pack_name=pack_name,
        kit_name=default_kit,
        tile_count=len(result.tiles),
        existing_catalog=existing,
        existing_kits=existing_kit_definitions(root),
        interactive=interactive,
        input_fn=input_fn,
        print_fn=print_fn,
    )

    packs = install_pack(
        root,
        pack_name=pack_name,
        sheet_image=result.sheet,
        rows=result.rows,
        entries=entries,
        kit_name=kit_name,
        kit_dict=kit_dict,
        source=f"{source.name} ({variant.name})",
    )
    print_fn(
        f"Installed pack {pack_name!r} and kit {kit_name!r} "
        f"(total packs: {len(packs)}, total rows: {sum(p.rows for p in packs)})."
    )

    if args.sample_preview:
        render_sample_room(kit_name, args.sample_preview, root=root)
        print_fn(f"Rendered sample room preview: {args.sample_preview}")

    if not args.skip_gen_api and root.resolve() == TILESET_ROOT.resolve():
        _try_sync_frontend_api(print_fn)

    return 0


def _try_sync_frontend_api(print_fn: Callable[[str], None]) -> None:
    print_fn("Syncing frontend/src/api/schema.d.ts...")
    try:
        sync_frontend_api(REPO_ROOT)
    except (RuntimeError, OSError) as exc:
        print_fn(
            f"Warning: could not update frontend/src/api/schema.d.ts ({exc}). "
            "Run `npm run gen:api` in frontend/ when ready."
        )
    else:
        print_fn("Updated frontend/src/api/schema.d.ts.")


def _cmd_uninstall(
    args: argparse.Namespace,
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> int:
    root = args.root
    packs = load_packs(root)
    if args.pack not in {p.name for p in packs}:
        available = ", ".join(p.name for p in packs) or "none"
        print_fn(f"Error: pack {args.pack!r} is not installed. Installed packs: {available}")
        return 1

    if not args.yes:
        ans = input_fn(f"Uninstall pack {args.pack!r} and its owned kits? [y/N]: ").strip()
        if ans.lower() not in ("y", "yes"):
            print_fn("Cancelled.")
            return 0

    pack, removed_kits = uninstall_pack(root, args.pack, force=args.force)
    kits_note = ", ".join(removed_kits) if removed_kits else "none"
    print_fn(f"Uninstalled pack {pack.name!r} (removed kits: {kits_note}).")

    if not args.skip_gen_api and root.resolve() == TILESET_ROOT.resolve():
        _try_sync_frontend_api(print_fn)

    return 0


def main(
    argv: list[str] | None = None,
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tileset.scripts",
        description="Install, uninstall, list, and rebuild TileMuse tileset packs and kits.",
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

    p_inst = sub.add_parser("install", help="Install a tileset pack from a .zip archive or folder")
    p_inst.add_argument("source", type=Path, help="Path to tileset .zip archive or folder")
    p_inst.add_argument("--variant", help="Style variant name (e.g. 'Default', 'Monochrome')")
    p_inst.add_argument("--pack", help="Pack directory name (default: derived from archive)")
    p_inst.add_argument("--kit", help="Kit name to create (default: same as pack)")
    p_inst.add_argument(
        "--no-llm", action="store_true", help="Skip Claude Vision labeling; configure interactively"
    )
    p_inst.add_argument(
        "--non-interactive",
        action="store_true",
        help="Accept defaults without prompting (requires complete proposal)",
    )
    p_inst.add_argument(
        "--keep-empty", action="store_true", help="Keep fully transparent tiles when slicing"
    )
    p_inst.add_argument(
        "--dedupe", action="store_true", help="Drop pixel-identical duplicate tiles"
    )
    p_inst.add_argument(
        "--resize",
        action="store_true",
        help="Resize non-16x16 tiles to 16x16 using nearest-neighbor",
    )
    p_inst.add_argument(
        "--preview", type=Path, help="Path to save the numbered tile grid PNG for reference"
    )
    p_inst.add_argument(
        "--sample-preview",
        type=Path,
        help="Optional path to render a sample room PNG after install",
    )
    p_inst.add_argument(
        "--skip-gen-api",
        action="store_true",
        help="Do not regenerate frontend/src/api/schema.d.ts",
    )

    p_uninst = sub.add_parser("uninstall", help="Uninstall a tileset pack and its owned kits")
    p_uninst.add_argument("pack", help="Installed pack name to remove")
    p_uninst.add_argument(
        "--force",
        action="store_true",
        help="Allow uninstalling built-in packs (still blocks packs referenced by other kits)",
    )
    p_uninst.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt")
    p_uninst.add_argument(
        "--skip-gen-api",
        action="store_true",
        help="Do not regenerate frontend/src/api/schema.d.ts",
    )

    args = parser.parse_args(argv)
    try:
        if args.command == "rebuild":
            return _cmd_rebuild(args.root)
        if args.command == "list":
            return _cmd_list(args.root)
        if args.command == "install":
            return _cmd_install(args, input_fn=input_fn, print_fn=print_fn)
        if args.command == "uninstall":
            return _cmd_uninstall(args, input_fn=input_fn, print_fn=print_fn)
    except (FileNotFoundError, PermissionError, ValueError, RuntimeError) as exc:
        print_fn(f"Error: {exc}")
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
