# API reference

Base URL: `http://localhost:8000` (dev) — the Vite dev server proxies `/api` on :5173.
Interactive docs: `http://localhost:8000/docs` (OpenAPI).

All endpoints except `POST /api/auth/login` and `/api/health` require:

```
Authorization: Bearer <token>
```

## Auth

| Method | Path | Body | Description |
|---|---|---|---|
| POST | `/api/auth/login` | `{email, password}` | Returns `{token, user}` |
| GET | `/api/auth/me` | — | Current user |

## Facilities & configuration

| Method | Path | Description |
|---|---|---|
| GET/POST | `/api/facilities` | List / create facilities (create = admin) |
| GET/PUT | `/api/facilities/{id}` | Read / update facility |
| GET/PUT | `/api/facilities/{id}/tariff` | Read / update tariff (flat or TOU) |
| GET | `/api/facilities/{id}/schedules` | Operating schedules |
| GET/PUT | `/api/facilities/{id}/settings/{key}` | Facility settings |

## Data ingestion

| Method | Path | Description |
|---|---|---|
| POST | `/api/data/preview` | Multipart file → column mapping preview + issues |
| POST | `/api/data/upload` | Multipart file + `facility_id` → validate, dedupe, insert, trigger analysis |
| POST | `/api/data/demo` | Create/regenerate the demo facility + run pipeline (admin) |
| GET | `/api/data/quality?facility_id=` | Import quality overview |

Upload result example:

```json
{"records_read": 24520, "valid": 24310, "missing": 210, "duplicates": 0,
 "invalid": 0, "inserted": 24310, "issues": [], "analysis_triggered": true}
```

## Energy analytics

| Method | Path | Description |
|---|---|---|
| GET | `/api/energy/summary?facility_id=&days=` | KPI cards (today, current demand, peaks, cost, load factor) |
| GET | `/api/energy/hourly?facility_id=&days=` | Hourly series with baseline |
| GET | `/api/energy/daily?facility_id=&days=` | Daily series with peak & cost |
| GET | `/api/energy/heatmap?facility_id=&days=&metric=` | Day×hour cells (kwh\|kw\|cost) |
| GET | `/api/energy/load-profile?facility_id=&days=` | 24h average/peak curve with operating window |
| GET | `/api/energy/base-load?facility_id=&days=` | Non-operating kWh + monthly avoidable cost estimate |
| GET | `/api/energy/peak?facility_id=&days=` | Peak, window, normal peak, excess, demand-charge cost |
| GET | `/api/energy/correlation?facility_id=&days=` | Pearson correlations vs weather/occupancy/production |
| GET | `/api/energy/intensity?facility_id=&days=` | kWh/unit · kWh/1,000 m² · kWh/employee with trend |
| GET | `/api/energy/live?facility_id=` | Last-known readings (clearly labeled not-live) |

## Anomalies

| Method | Path | Description |
|---|---|---|
| GET | `/api/anomalies?facility_id=&days=&severity=&status=` | Anomaly cards (sorted by severity) |
| GET | `/api/anomalies/counts?facility_id=&days=` | `{critical, high, medium, low, total}` |
| GET | `/api/anomalies/{id}` | Single anomaly |
| POST | `/api/anomalies/{id}/status?status=` | open \| acknowledged \| resolved |

## Forecast

| Method | Path | Description |
|---|---|---|
| GET | `/api/forecast?facility_id=&horizon=24h\|7d\|30d` | Points with 90% intervals, peak, expected cost, note |

## Equipment

| Method | Path | Description |
|---|---|---|
| GET/POST | `/api/equipment?facility_id=` | List / create equipment |
| GET | `/api/equipment/consumption?facility_id=&days=` | Per-equipment energy + share |
| GET | `/api/equipment/{id}/analysis?days=` | Deep dive: history, efficiency, anomalies, savings potential |

## Recommendations

| Method | Path | Description |
|---|---|---|
| GET | `/api/recommendations?facility_id=&board=&status=` | Prioritized list |
| POST | `/api/recommendations/{id}/status?status=` | open \| planned \| done \| dismissed |

## Savings

| Method | Path | Description |
|---|---|---|
| POST | `/api/savings/calculate` | `{facility_id, baseline_kwh_day?, reduction_pct?, savings_kwh_day?, assumptions[]}` → full savings result |
| POST | `/api/savings/what-if` | Multi-lever simulation (HVAC/lighting/base load/machinery/shift/PF) → current vs optimized |
| GET | `/api/savings/scenarios?facility_id=` | Saved scenarios |

What-if body example:

```json
{"facility_id": 1, "hvac_runtime_reduction_pct": 20,
 "lighting_runtime_reduction_pct": 20, "shift_peak_load_kw": 0,
 "power_factor_improvement_pct": 0, "base_load_reduction_pct": 0,
 "machinery_efficiency_pct": 0}
```

## AI Copilot

| Method | Path | Description |
|---|---|---|
| POST | `/api/copilot/chat` | `{message, session_id?, facility_id}` → `{reply, tool_calls[], provider, is_simulated, sources}` |
| GET | `/api/copilot/sessions?facility_id=` | Conversation list |
| GET | `/api/copilot/sessions/{id}/messages` | Conversation history |

## Reports

| Method | Path | Description |
|---|---|---|
| POST | `/api/reports/generate` | `{facility_id, period_days, title}` → report with full content |
| GET | `/api/reports?facility_id=` | Report list |
| GET | `/api/reports/{id}/export.html` | HTML report (print → PDF) |
| GET | `/api/reports/{id}/export.csv` | CSV export |
| GET | `/api/reports/{id}/export.xlsx` | Excel export |

## Alerts & pipeline

| Method | Path | Description |
|---|---|---|
| GET | `/api/alerts?facility_id=&unread_only=` | Alerts |
| POST | `/api/alerts/{id}/read` · `/api/alerts/read-all?facility_id=` | Mark read |
| POST | `/api/analysis/run?facility_id=` | Run full pipeline in background (manager+) |
| GET | `/api/analysis/status?facility_id=` | Pipeline run history |
| GET | `/api/health` · `/api/config` | Health / public config |

## Roles

| Role | Read | Mutate data | Admin (facilities, tariff, settings) |
|---|---|---|---|
| viewer | ✅ | — | — |
| analyst | ✅ | upload, anomaly/rec status | — |
| manager | ✅ | ✅ | — |
| admin | ✅ | ✅ | ✅ |
