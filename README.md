# TileMuse

TileMuse is an AI-assisted 2D map design tool that turns a vague idea into an editable, gameplay-validated Tiled map. A guided interview translates your idea into a structured spec, a deterministic generator builds the map, and the editor validates rules in real time before exporting to Tiled (`.tmj` / `.zip`).

## Demo

### 1. Guided Interview -> Structured Spec

![TileMuse Interview](docs/demo/interview.png)

### 2. Visual Editor, Live Validation & Tiled Export

![TileMuse Editor](docs/demo/editor.png)

## How to Run

Requires [uv](https://docs.astral.sh/uv/) and Node.js 22.12+ or 24+ (Vitest does not support Node 25).

1. Configure your Anthropic API key (required for the AI interview and suggested zones; generation, validation, and export work without it):

```sh
cp backend/.env.example backend/.env
# Set ANTHROPIC_API_KEY in backend/.env
```

2. Start the backend and frontend in two terminals:

```sh
# Terminal 1: backend on :8000
cd backend
uv sync
uv run fastapi dev

# Terminal 2: frontend on :5173 (proxies /api to the backend)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

### Custom Tileset Installation

TileMuse ships with built-in kits (`dungeon`, `town`, `farm`, `factory`) and supports installing your own 16x16 tileset pack from a `.zip` archive or folder via the tileset CLI (run from the repo root):

```sh
# Install a custom tileset pack (uses Claude Vision to propose labels, then lets you review interactively)
uv run --project backend python -m tileset.scripts install path/to/tileset.zip

# Install without LLM labeling (configure manually in the terminal)
uv run --project backend python -m tileset.scripts install path/to/tileset.zip --no-llm

# List installed packs and kits
uv run --project backend python -m tileset.scripts list

# Uninstall a custom pack
uv run --project backend python -m tileset.scripts uninstall <pack_name>
```

Restart the backend server after installing or uninstalling a tileset so it loads the updated sheet and kits.
