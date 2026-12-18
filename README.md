# Stats Workspace

AI statistical research workspace for the Burn The Chat hackathon.
The AI plans the analysis and composes the UI with OpenUI. Python computes every number. The AI never writes statistics.

- `backend/`: FastAPI with 20 statistical methods, an AI planner, integrity checks (Bonferroni/BH, assumptions) and SQLite run history. See `backend/README.md`.
- `frontend/`: Next.js app with OpenUI-composed workspace, live reruns, run comparison, integrity rail and a fallback layout.
- `demo/`: `students.csv`, a **synthetic** demo dataset (120 made-up students, fixed seed) and its generator. See `demo/README.md`.
- `FRONTEND_DESIGN.md`: visual direction, component catalogue and the demo MVP cut.
- PRD v0.2 is shared separately as a docx.

## Run it locally

You need Python 3.11+ with [uv](https://docs.astral.sh/uv/), and Node 20+.

**1. Backend** (terminal 1)
```bash
cd backend
uv sync --locked
cp .env.example .env   # fill in LLM_BASE_URL / LLM_API_KEY / LLM_MODEL (ask for the key)
uv run uvicorn api.main:app --reload
```
API docs: http://127.0.0.1:8000/docs

**2. Frontend** (terminal 2)
```bash
cd frontend
npm ci
cp .env.example .env.local   # same provider as the backend: OPENUI_BASE_URL / THESYS_API_KEY / OPENUI_MODEL
npm run dev
```
Open http://localhost:3000

- Without a key, everything works except AI planning and AI layout. The UI falls back to the fixed layout.
- UI only, no backend: set `NEXT_PUBLIC_USE_MOCK=true` in `frontend/.env.local`.

**Current provider:** FortyTwo (`https://api.fortytwo.network/v1`, model `qwen/qwen3.8-27b`), which is OpenAI-compatible. The key is never committed. Ask for it privately.

## Demo flow
1. Attach `demo/students.csv` (synthetic data).
2. Ask "do afternoon classes score differently from morning classes?". The AI proposes a plan (ranked methods, column roles, sampling design, clarifying questions). Nothing runs until you click **Confirm & run**.
3. Change the confidence level to rerun and compare. Ask "does score relate to study_hours?" for a second test; the integrity rail shows 2 tests with adjusted p-values.
4. Type "explore a sigmoid function" (also exponential, logarithmic, polynomial) for the function explorer. Curves are computed from a fixed whitelist of formulas in the browser, never from model output.

"choose method manually" in the design card lists every registry method from `GET /methods`.

## Tests
```bash
cd backend && uv run pytest -q          # 60 tests, incl. 22 reference fixtures
cd frontend && node scripts/test-compose.mjs   # proves no statistics are sent to the LLM
```

## Shared server
A running copy lives on the team VPS at `/opt/stats-workspace` (tmux session `stats`, ports 3000/8000, localhost only).
