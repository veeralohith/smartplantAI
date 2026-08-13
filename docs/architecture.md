# Architecture

## System overview

```
                ┌───────────────────┐
                │     USER / IoT    │
                └─────────┬─────────┘
                          ↓
                ┌───────────────────┐
                │  Data Ingestion   │   backend/utils/csv_ingest.py + /api/data
                └─────────┬─────────┘
                          ↓
                ┌───────────────────┐
                │ Data Processing   │   validation · dedupe · normalization
                └─────────┬─────────┘
                          ↓
         ┌─────────────────────────────────┐
         │          AI / ML Layer          │   backend/ml/*
         │                                 │
         │ Anomaly │ Forecast │ Efficiency │
         └────────────────┬────────────────┘
                          ↓
                ┌───────────────────┐
                │ Agent Orchestrator │   backend/agents/orchestrator.py
                └─────────┬─────────┘
                          ↓
      ┌───────────────────┼───────────────────┐
      ↓                   ↓                   ↓
Root Cause          Recommendation       Savings
   Agent               Agent             Engine
      └───────────────────┼───────────────────┘
                          ↓
                ┌───────────────────┐
                │   WattWise AI     │
                │     Copilot       │   tool-calling, grounded answers
                └─────────┬─────────┘
                          ↓
                ┌───────────────────┐
                │ Energy Dashboard  │   React SPA (dark command center)
                └───────────────────┘
```

## Tech stack

| Layer | Technology |
|---|---|
| API | Python 3.11 · FastAPI · Pydantic v2 |
| Database | SQLAlchemy 2 · SQLite (default, zero-config) · any SQLAlchemy DB via `DATABASE_URL` |
| ML | NumPy · pandas · scikit-learn (Isolation Forest, linear regression) |
| Frontend | React 18 · TypeScript · Vite · custom SVG charts (no chart library) |
| Auth | PBKDF2 password hashing · signed JWT (HS256) · role-based authorization |
| LLM | pluggable: OpenAI / Gemini / Ollama / deterministic mock |

## The hybrid AI/ML separation (core principle)

```
ML determines           WHAT is happening      anomaly engine, forecast, correlation
Data analysis           HOW MUCH               KPIs, base load, peak, intensity
Agent reasoning         WHY it may happen      root-cause agent (evidence-ranked)
Optimization            WHAT CAN BE DONE       rule-based action selection
Savings engine          HOW MUCH CAN BE SAVED  deterministic math
GenAI                   EXPLAINS               copilot, recommendation narrative, reports
```

The LLM abstraction (`backend/utils/llm.py`) exposes `complete()` and `structured()`
and is used **only** for explanation/planning. All numerical outputs pass through
schema validation (`backend/agents/base.py` — the Insight format, PRD §46).

## Pipeline (run by `backend/agents/orchestrator.py`)

1. Load facility series + equipment series + context (weather/occupancy/production) from DB.
2. **Anomaly detection** on the facility meter and every equipment meter.
   Equipment events overlapping facility events become *attribution* on the facility card
   (no duplicate cards), each facility card lists its top contributor.
3. **Forecasting**: hourly (24h) + daily (7/30d), persisted with prediction intervals.
4. **Pattern discovery** (auto, no manual rules): weekday vs weekend, day vs night,
   working vs non-working hours, morning/evening peaks, monthly trend.
5. **Root cause** for the top anomalies: measured context deltas (equipment deltas,
   temperature delta, schedule violations, overnight machinery kWh, occupancy delta,
   base-load delta, power factor) → ranked hypotheses with confidence.
6. **Recommendations**: rules select candidate actions; the savings engine quantifies
   each (excess-over-baseline, per-day rates only); LLM writes the explanation.
7. **Persistence + alerts**: anomalies, forecasts, recommendations, analysis snapshot,
   dashboard/in-app alerts for critical & high severity.

## Data flow notes

- **Honesty**: simulated demo data is labeled everywhere (`is_demo_data`, "Latest readings
  shown (historical/simulated — not live IoT)" in the UI top bar).
- **Estimates**: every savings/CO₂ figure returns `is_estimate: true` with `assumptions[]`
  and `confidence`.
- **Background jobs**: analysis runs via FastAPI `BackgroundTasks`; SQLite uses WAL +
  busy-timeout so background writes don't block reads.

## Frontend

- `src/pages/` — 11 routes: Dashboard, Energy Analytics, Anomaly Center, Forecast,
  Equipment, Recommendations, Savings & What-If, AI Copilot, Reports, Data Import, Settings.
- `src/charts/` — hand-rolled SVG components: `LineChart` (multi-series, prediction band,
  hover crosshair), `BarChart`, `Heatmap` (day × hour), `Donut`, `Sparkline`.
- Design language: dark "Energy Command Center" — high contrast, monospaced numerals,
  semantic colors (green=good, yellow=warn, red=critical, blue=info) always paired with
  labels/icons.
- `vite.config.ts` proxies `/api` to the backend so the browser talks to one origin.
