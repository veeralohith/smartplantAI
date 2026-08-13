# ML engine

Location: `backend/ml/`. Everything here is deterministic and LLM-free.
Inputs are pandas Series indexed by timestamp.

## Anomaly detection (`anomaly.py`)

1. **Baseline** — for every hour, the expected value is the median of the same
   (weekday, hour) over the history, computed excluding the point itself.
   Fallback to a rolling median below 4 weeks of data.
2. **Deviation** — `(actual − baseline) / baseline × 100`.
3. **Signals**
   - Rolling z-score over a centered 24h window.
   - IQR on the deviation distribution (1.5 × IQR above Q3, min 10%).
   - Isolation Forest (contamination 2%) over features `[energy, hour, dow,
     temperature, occupancy]`; a flag only counts when deviation > 25%.
   - Adaptive threshold: `max(global 15%, 3 × MAD of the weekday+hour group)`
     so low night-time baselines don't turn noise into anomalies.
4. **Event grouping** — consecutive flagged hours (1h gap tolerance). Short events
   (<2h) require deviation ≥50%; equipment-level short events require ≥100%.
5. **Classification** — weather-adjusted (avg temp ≥33°C) → weekend → nighttime →
   equipment → spike/sustained.
6. **Severity** — critical (≥40% & ≥3h; weekend capped), high, medium, low.

## Forecasting (`forecasting.py`)

- **Model selection**: <48h of data → naive persistence. Otherwise:
  - baseline = median of (weekday, hour) over history
  - trend = linear slope of daily totals (per-hour correction)
  - weather sensitivity = linear fit of residuals vs temperature (clipped)
  - occupancy sensitivity = linear fit of residuals vs occupancy
- **Future features**: last-24h temperature profile per hour-of-day; last-week
  occupancy profile per (weekday, hour).
- **Intervals**: 90% (z=1.645) from hour-of-day residual std.
- **Confidence**: 55–93% scaled by weeks of history.
- Daily (7/30d) forecasts aggregate the same seasonal structure at day level.

## Efficiency & KPIs (`efficiency.py`)

- Daily stats: energy, peak, min, avg, std, load factor, variability.
- Base load: consumption outside the operating window + share.
- Peak info: peak, window, normal peak (10th-largest), excess, demand-charge cost.
- Load profile: 24h average/max per hour-of-day.
- Heatmap: day × hour matrix.
- Energy intensity: kWh/unit (production), kWh/1,000 m² (area), kWh/employee,
  with previous-period comparison and trend classification.
- Correlation: Pearson r with strength labels, ranked by |r|.

## Savings engine (`services/savings_engine.py`)

```
energy_saved  = clamp(baseline × reduction% | absolute savings)
cost          = energy_saved × tariff_rate          (day / 30 / 365)
co2           = energy_saved × 30 × emissions factor
confidence    = f(evidence_quality, assumptions)
```

## What-if simulator (`api/savings.py`)

Each lever maps to a measured consumption component (share of HVAC / lighting /
machinery energy, non-operating base load, PF losses, peak contribution) and is
recomputed deterministically; peak reduction is capped at 25% of current peak.

## Validation & testing

`tests/unit/` covers: baseline quality, normal-series rejection, spike/night/weekend
detection, short-noise rejection, forecast shape/range/seasonality, savings math,
tariff TOU/flat costing, intensity, correlation, ingestion edge cases, LLM mock
grounding. `tests/integration/` covers the API end-to-end with a real (temp) database.
