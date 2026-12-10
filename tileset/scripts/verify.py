"""Verification, rollback snapshots, sample room rendering, and frontend API sync."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from tileset.scripts.sheet import REPO_ROOT, TILESET_ROOT


def snapshot_tileset(root: Path, backup_dir: Path) -> None:
    """Copy current tileset sources and merged artifacts into `backup_dir` for rollback."""
    for name in ("packs", "kits"):
        src = root / name
        if src.is_dir():
            shutil.copytree(src, backup_dir / name)
    for name in ("tilesheet.png", "catalog.yaml", "kits.yaml"):
        src = root / name
        if src.is_file():
            shutil.copy2(src, backup_dir / name)


def restore_tileset(root: Path, backup_dir: Path) -> None:
    """Restore `root` from a snapshot created by `snapshot_tileset`."""
    for name in ("packs", "kits"):
        dst = root / name
        if dst.is_dir():
            shutil.rmtree(dst)
        src = backup_dir / name
        if src.is_dir():
            shutil.copytree(src, dst)
    for name in ("tilesheet.png", "catalog.yaml", "kits.yaml"):
        dst = root / name
        src = backup_dir / name
        if src.is_file():
            shutil.copy2(src, dst)
        elif dst.is_file():
            dst.unlink()


def render_sample_room(
    kit_name: str,
    out_path: Path,
    *,
    root: Path = TILESET_ROOT,
    seed: int = 1,
) -> Path:
    """Generate and render a sample room PNG for `kit_name` in a fresh Python subprocess."""
    code = """
import random, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import app.kits
app.kits.ASSETS = Path(sys.argv[2])
from app.drawing import draw
from app.generator import generate
from app.preview import render
from app.spec import MapSpec
from app.tileset import load_tileset

kit_name = sys.argv[3]
out_path = Path(sys.argv[4])
seed = int(sys.argv[5])
kit = load_tileset().kits[kit_name]
objects = [
    {"kind": "player_spawn", "count": 1},
    {"kind": "chest", "count": 2},
    {"kind": "key", "count": 1},
]
for role in ("enemy", "npc"):
    if any(k.value == role for k in kit.objects):
        objects.append({"kind": role, "count": 2})
spec = MapSpec(
    theme=f"{kit_name} sample",
    mood="quiet",
    kit=kit_name,
    width=14,
    height=10,
    shape="rect",
    boundary="wall",
    decor="none",
    doors=2,
    objects=objects,
)
img = render(draw(generate(spec, random.Random(seed)), kit_name), scale=2)
out_path.parent.mkdir(parents=True, exist_ok=True)
img.save(out_path)
"""
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            code,
            str(REPO_ROOT / "backend"),
            str(root),
            kit_name,
            str(out_path),
            str(seed),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Sample room render failed:\n{detail}")
    return out_path


def sync_frontend_api(repo_root: Path = REPO_ROOT) -> None:
    """Regenerate `frontend/src/api/schema.d.ts` directly from backend OpenAPI schema."""
    frontend_dir = repo_root / "frontend"
    backend_dir = repo_root / "backend"
    if not (frontend_dir / "node_modules").is_dir():
        raise RuntimeError(
            f"Frontend dependencies not installed in {frontend_dir}; "
            "run `npm install` then `npm run gen:api`."
        )

    with tempfile.TemporaryDirectory() as tmp:
        openapi_path = Path(tmp) / "openapi.json"
        dump_code = (
            "import json, sys; from pathlib import Path; "
            "sys.path.insert(0, sys.argv[1]); "
            "from app.main import app; "
            "Path(sys.argv[2]).write_text(json.dumps(app.openapi()), encoding='utf-8')"
        )
        proc = subprocess.run(
            [sys.executable, "-c", dump_code, str(backend_dir), str(openapi_path)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"OpenAPI export failed:\n{(proc.stderr or proc.stdout).strip()}")

        npx = shutil.which("npx") or shutil.which("npx.cmd")
        if not npx:
            raise RuntimeError(
                "Could not find `npx` on PATH; run `npm run gen:api` manually in frontend/."
            )
        gen = subprocess.run(
            [npx, "openapi-typescript", str(openapi_path), "-o", "src/api/schema.d.ts"],
            cwd=frontend_dir,
            capture_output=True,
            text=True,
        )
        if gen.returncode != 0:
            raise RuntimeError(f"openapi-typescript failed:\n{(gen.stderr or gen.stdout).strip()}")
