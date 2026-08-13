# Setup & environment

## Prerequisites

- Python 3.10+ (tested 3.11)
- Node 18+ (tested 22)
- No API keys required — the default `mock` LLM provider is fully data-grounded.

## Backend

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt

# Optional: configure via environment (see .env.example)
cp .env.example .env               # adjust as needed

# Seed demo data (admin user + demo facility + full analysis pipeline)
python -m backend.seed

# Run API
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Health check: `curl http://localhost:8000/api/health`
OpenAPI docs: `http://localhost:8000/docs`

## Frontend

```bash
cd frontend
npm install
npm run dev              # http://localhost:5173 (proxies /api → :8000)
```

Production build (FastAPI then serves the SPA on :8000):

```bash
cd frontend && npm run build
uvicorn backend.main:app --host 0.0.0.0 --port 8000   # from repo root
```

## Tests

```bash
python -m pytest tests -q
```

## Environment variables (`backend/config.py`)

| Variable | Default | Description |
|---|---|---|
| `DEBUG` | `false` | verbose logging + permissive CORS |
| `SECRET_KEY` | dev key | JWT signing secret — **change in production** |
| `TOKEN_TTL_HOURS` | `72` | session length |
| `DATABASE_URL` | `sqlite:///./data/wattwise.db` | any SQLAlchemy URL |
| `WATTWISE_DB_PATH` | `data/wattwise.db` | SQLite file path override |
| `CORS_ORIGINS` | localhost:5173 | comma-separated |
| `LLM_PROVIDER` | `mock` | `mock` \| `openai` \| `gemini` \| `ollama` |
| `MODEL_NAME` | `gpt-4o-mini` | OpenAI model |
| `OPENAI_API_KEY` | — | OpenAI key |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | — / `gemini-1.5-flash` | Gemini key/model |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | localhost:11434 / `llama3.1` | local LLM |
| `LLM_TIMEOUT_S` | `30` | LLM request timeout |
| `EMISSIONS_FACTOR_KG_PER_KWH` | `0.7` | CO₂ per kWh |
| `ANOMALY_ZSCORE_THRESHOLD` | `3.0` | z-score gate |
| `ANOMALY_DEVIATION_PCT` | `15.0` | minimum deviation % |
| `DEMO_DAYS` | `120` | demo dataset length |
| `CACHE_TTL_S` | `300` | analysis cache TTL |

## LLM providers

- **mock (default)** — deterministic template filling; every number comes from the
  data payload passed by the caller. Clearly labeled in the UI (`is_simulated`).
- **openai** — set `LLM_PROVIDER=openai` + `OPENAI_API_KEY`.
- **gemini** — set `LLM_PROVIDER=gemini` + `GEMINI_API_KEY`.
- **ollama** — set `LLM_PROVIDER=ollama` (optionally `OLLAMA_MODEL`).

If a configured provider fails, the client falls back to the rule-based answer and
says so — the app never breaks because of an LLM outage.

## Deployment

Single server: build the frontend and run uvicorn (serves API + SPA).
For heavier loads: run uvicorn workers behind nginx, point `DATABASE_URL` at
PostgreSQL, and keep `SECRET_KEY` in the environment. Background analysis runs in
the request's BackgroundTasks; for multi-worker deployments move pipeline runs to a
queue (Celery/RQ) — the orchestrator is already a plain function
(`run_pipeline(db, facility_id)`).

## Security notes

- Passwords: PBKDF2-SHA256 (240k iterations), never stored in plaintext.
- JWT: HS256, signed with `SECRET_KEY`, TTL configurable.
- Uploads: type whitelist (CSV/TSV/XLSX/XLS/JSON), 200 MB cap, parsed as data only.
- API keys live only in backend environment variables — never in frontend code.
- Role-based authorization enforced at every endpoint (`viewer/analyst/manager/admin`).
