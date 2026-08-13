# ⚡ WattWise AI — AI-Powered Energy Consumption Optimizer

**WattWise AI doesn't just monitor energy. It tells you what is happening, why it is happening, and what you can do about it.**

An intelligent energy-management platform that analyzes electricity consumption, detects inefficient or abnormal usage, predicts future demand, identifies probable causes of excessive consumption, recommends practical energy-saving actions, and estimates potential energy and monetary savings.

**Monitor → Understand → Detect → Predict → Diagnose → Recommend → Estimate Savings → Learn**

---

## Highlights

- **Hybrid AI/ML architecture** — ML determines *what* is happening (anomalies, forecasts, correlations); deterministic engines quantify *how much* (KPIs, savings, CO₂); agents reason about *why* (root cause); GenAI explains everything. The LLM **never invents numbers**.
- **Multi-method anomaly engine** — time-of-week baselines, rolling z-scores, IQR, and Isolation Forest; anomalies classified into 6 types with severity (critical/high/medium/low).
- **Forecasting** — seasonal-naive + trend + weather/occupancy sensitivity with 90% prediction intervals; next 24h / 7d / 30d.
- **Deterministic savings engine** — every savings figure is a calculation (baseline × reduction × tariff × emissions factor) with stated assumptions and confidence. No hallucinated savings.
- **AI Copilot** — a tool-calling assistant (`get_energy_summary`, `get_peak_demand`, `get_anomalies`, `get_forecast`, `calculate_savings`, …) that answers only from real data.
- **Energy Command Center UI** — dark, high-contrast dashboard: live panel, load profile, day×hour heatmap, anomaly center, recommendation board, what-if simulator, reports.
- **Realistic demo facility** — 120 days of hourly data with six deliberately embedded anomaly scenarios, weather/occupancy/production correlations, and a TOU tariff.
- **Multi-facility ready** — Facility → Building → Floor → Zone → Equipment → Meter hierarchy; CSV/Excel/JSON upload with validation, dedupe, and unit normalization.
- **Pluggable LLM layer** — OpenAI, Gemini, Ollama, or the built-in data-grounded mock (default, works offline).

---

## Quick start

### 1. Backend

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

# Seed: creates admin user + demo facility + runs the full analysis pipeline
.venv/bin/python -m backend.seed

# Run the API (serves the frontend too if frontend/dist exists)
.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

### 2. Frontend (development mode)

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173  (proxies /api → :8000)
```

For a single-server deployment, build the frontend once and FastAPI serves it:

```bash
cd frontend && npm run build
# then just run uvicorn — the SPA is served from http://localhost:8000
```

### 3. Log in

| Email | Password | Role |
|---|---|---|
| admin@wattwise.ai | admin123 | admin |

---

## Demo walkthrough (3–5 minutes)

1. **Dashboard** — headline insight ("consumption X% above expected"), KPIs, consumption vs baseline vs forecast, load profile, equipment donut, anomaly snapshot.
2. **Anomaly Center** — critical/high/medium cards with observed vs expected kWh, deviation %, probable causes.
3. **AI Copilot** — ask *"Why was energy consumption high this week?"* and watch it call tools, then answer from the data.
4. **Recommendations** — prioritized, quantified actions (e.g. *"Stop Machine-A running during non-operating hours — 46 kWh/night"*).
5. **Savings & What-If** — reduce HVAC runtime 20% → see energy/cost/peak deltas instantly.
6. **Forecast** — next 24h/7d/30d with prediction intervals and the expected-cost estimate.
7. **Reports** — generate the Energy Efficiency Report, export HTML/CSV/Excel.

The demo dataset contains six embedded scenarios the system detects automatically:

| Scenario | What happens |
|---|---|
| S1 High HVAC in hot weather | Heatwave weeks: HVAC consumption +40–60% |
| S2 Machine running after hours | Machine-A left on for 2 nights |
| S3 Weekend waste | HVAC-01 running on 3 Sundays |
| S4 Unexpected peak demand | Simultaneous machines + HVAC on a hot day |
| S5 Low occupancy, high energy | Holiday with HVAC left on |
| S6 Rising energy intensity | Machine-B degrading over 30 days |

---

## Project structure

```
backend/
  agents/          # orchestrator, analyzer, patterns, root cause, recommendation
  api/             # REST routers (auth, energy, anomalies, forecast, copilot, …)
  database/        # SQLAlchemy engine + models (User, Facility, Equipment, …)
  ml/              # anomaly detection, forecasting, efficiency, correlation
  schemas/         # Pydantic API contracts
  services/        # savings engine, tariff, copilot tools, alerts, data access, demo loader
  utils/           # CSV ingestion, LLM abstraction, security, demo data generator
  main.py          # FastAPI app
  seed.py          # demo seed script
frontend/
  src/
    charts/        # custom SVG chart library (line, bar, heatmap, donut, sparkline)
    components/    # layout, KPI cards, badges, controls
    pages/         # 11 pages (dashboard … settings)
    api/ hooks/ styles/
data/demo/         # sample CSV for manual upload
docs/              # architecture, API, agents, ML, database, setup docs
tests/             # 66 unit + integration tests
```

---

## Documentation

- [Architecture](docs/architecture.md) — system design, agent pipeline, hybrid AI/ML separation
- [Database schema](docs/database.md) — models and relationships
- [API reference](docs/api.md) — every endpoint with examples
- [Agents](docs/agents.md) — each agent's role, inputs, outputs
- [ML engine](docs/ml.md) — anomaly detection, forecasting, efficiency methods
- [Setup & environment](docs/setup.md) — full setup, env vars, deployment

---

## Running tests

```bash
.venv/bin/python -m pytest tests -q        # 66 tests
```

Coverage: ingestion (parsing/validation/dedupe/units), anomaly detection scenarios (normal, spike, night waste, weekend waste), forecasting, savings math, insight schema validation, LLM mock, and API integration (auth, upload, copilot, reports, exports, role enforcement).

---

## Key design principles

1. **ML determines WHAT** — statistical + scikit-learn models detect anomalies, forecast, and correlate. Never the LLM.
2. **Data analysis determines HOW MUCH** — KPIs, base load, peak, intensity are pure computations.
3. **Agent reasoning determines WHY** — root-cause hypotheses are ranked from measured evidence, never asserted as certainty.
4. **Optimization determines WHAT CAN BE DONE** — rules map problems to actions.
5. **Savings engine determines HOW MUCH CAN BE SAVED** — deterministic math with assumptions + confidence.
6. **GenAI explains everything** — grounded strictly in the numbers the other layers produced.

## Safety & accuracy guarantees

- Never invents energy readings · never fabricates savings · never claims an anomaly without data evidence
- Distinguishes correlation from causation · labels every estimate · shows assumptions and confidence
- Never pretends simulated data is live IoT (the UI shows a clear label)
- Avoids unsafe electrical instructions; refers high-voltage work to qualified professionals
