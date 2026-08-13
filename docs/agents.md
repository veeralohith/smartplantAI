# Agents

The agent layer (`backend/agents/`) implements the pipeline from the PRD.
Every agent follows the separation principle: numbers come from ML/statistics;
agents reason with them; the LLM only explains.

## Common output format (PRD §46)

Every major insight validates against:

```json
{
  "finding": "",
  "evidence": [],
  "severity": "",
  "probable_causes": [],
  "recommended_actions": [],
  "estimated_energy_savings_kwh": 0,
  "estimated_cost_savings": 0,
  "confidence": 0,
  "assumptions": []
}
```

Validation lives in `backend/agents/base.py` (`Insight.validate()`); invalid
responses (negative savings, out-of-range confidence, savings without assumptions)
are rejected before they reach the UI.

## Agent inventory

### 1. Data Ingestion Agent — `backend/utils/csv_ingest.py`
Parses CSV/TSV/Excel/JSON; detects and maps columns via alias table + fuzzy matching;
parses timestamps (multiple formats + Excel serials); converts units (Wh/MWh/GJ → kWh);
drops invalid readings; dedupes by meter+timestamp; detects measurement frequency.
Reports `{records_read, valid, missing, duplicates, invalid, issues}`.

### 2. Energy Data Analyzer — `backend/agents/analyzer.py`
Pure computation of KPIs: daily energy, peak/avg/min demand, load factor,
variability, base load, period totals, day-over-day deltas.

### 3. Pattern Discovery Agent — `backend/agents/patterns.py`
Auto-discovers (no manual rules): weekday vs weekend, day vs night, working vs
non-working hours, hourly profile peaks, morning vs evening, monthly trend.
Each finding carries evidence and a severity derived from the measured deltas.

### 4. Anomaly Detection Agent — `backend/ml/anomaly.py` (ML, not LLM)
Combines: time-of-week median baseline, rolling z-score, IQR on deviations,
Isolation Forest over engineered features, adaptive per-hour-of-week thresholds
(3 × MAD). Groups flagged hours into events; classifies:

`sudden_spike · sustained_overconsumption · nighttime_waste · weekend_waste ·
equipment_anomaly · weather_adjusted_anomaly`

Severity: critical (≥40% & ≥3h), high, medium, low — with weekend waste capped
below critical unless extreme. Equipment events overlapping facility events are
merged into facility cards as *attribution* (top contributor + excess kWh).

### 5. Peak Demand & Base Load — `backend/ml/efficiency.py`
Peak kW/time/window/normal-peak/excess/demand-charge cost; non-operating kWh with
monthly avoidable-cost estimate (labeled estimate).

### 6. Forecasting Agent — `backend/ml/forecasting.py`
Model selection by data volume: <48h → naive persistence; otherwise seasonal-naive
(weekday×hour medians) + linear trend + weather/occupancy sensitivity (residual
regression). 90% prediction intervals from residuals; confidence from history depth.

### 7. Root Cause Agent — `backend/agents/root_cause.py`
For each anomaly window it measures context: equipment deltas vs their own baselines,
temperature delta, machinery overnight kWh, schedule violations, occupancy/production
deltas, base-load delta, power factor. Rules rank probable causes by weight; the
agent returns ranked hypotheses with evidence and confidence, explicitly labeled as
hypotheses (observed fact vs probable cause).

### 8. Recommendation Agent — `backend/agents/recommendation.py`
ML detects problem → rules select actions → savings engine quantifies → LLM explains.
Savings use **excess over baseline per day** (never raw consumption). Categories:
operational, behavioral, automation, maintenance, HVAC, lighting, machinery,
electrical, long-term. Boards: critical, high_impact, quick_wins, long_term.

### 9. Savings Engine — `backend/services/savings_engine.py`
Deterministic: `saved = baseline × reduction%` (clamped), cost = saved × tariff,
CO₂ = saved × emissions factor, with assumptions + confidence. `is_estimate: true`.

### 10. Agent Orchestrator — `backend/agents/orchestrator.py`
Runs the whole pipeline for a facility (on demand / after uploads in background),
persists anomalies/forecasts/recommendations, fires alerts, stores an Analysis
snapshot with durations.

## Copilot tool suite — `backend/services/copilot_tools.py`

| Tool | Returns |
|---|---|
| `get_energy_summary` | KPIs, totals, cost, week-over-week |
| `get_peak_demand` | peak, window, normal peak, excess |
| `get_anomalies` | recent anomalies with severity/deviation |
| `get_equipment_consumption` | per-equipment kWh + share + current power |
| `get_forecast` | horizon points + intervals + peak + cost |
| `get_weather_data` / `get_occupancy_data` | recent context readings |
| `calculate_savings` | savings for a % reduction at current tariff |
| `get_tariff` | flat/TOU rates |
| `get_operating_schedule` | facility + equipment schedules |
| `get_historical_comparison` | recent vs previous period |

The copilot picks tools by intent (mock provider: keyword intent matching; real LLM:
tool-planning JSON), executes them against the database, and renders the answer
strictly from the tool results.
