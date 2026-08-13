# Database schema

SQLAlchemy 2.0 models in `backend/database/models.py`. Default engine: SQLite at
`data/wattwise.db` (WAL mode, busy-timeout 15s). Point `DATABASE_URL` at any
SQLAlchemy-supported database for production.

## Entity hierarchy (multi-facility)

```
Facility
 ├─ Building → Floor → Zone
 ├─ Meter → EnergyReading
 ├─ Equipment → Meter → EnergyReading
 ├─ Tariff · OperatingSchedule · FacilitySetting
 ├─ WeatherReading · OccupancyReading · ProductionReading
 ├─ Anomaly · Forecast · Recommendation · SavingsEstimate · Alert · Report · Analysis
 └─ User (facility_id)
```

## Tables

| Table | Purpose | Key columns |
|---|---|---|
| `users` | Auth & roles (admin/manager/analyst/viewer) | email, password_hash (PBKDF2), role |
| `facilities` | Site configuration | facility_type, operating_start/end, working_days, area_sqm, employees, currency |
| `buildings` / `floors` / `zones` | Location hierarchy | facility_id / building_id / floor_id |
| `meters` | Metering points (facility/equipment/zone) | is_main, equipment_id |
| `energy_readings` | Hourly readings (unique meter+timestamp) | energy_kwh, power_kw, voltage, current_a, power_factor, frequency_hz, source |
| `weather_readings` | Temperature/humidity/condition | temperature_c, humidity_pct |
| `occupancy_readings` | Occupancy % / people | occupancy_pct |
| `production_readings` | Industrial output | production_units, machine_runtime_h, shift |
| `equipment` | Machines with rated power & schedule | category, rated_power_kw, schedule_start/end |
| `tariffs` | Flat or TOU (periods JSON) | kind, flat_rate, periods, demand_charge_per_kw |
| `operating_schedules` | Named schedules | days, start, end |
| `anomalies` | Detected events | anomaly_type, severity, start/end, observed/expected kWh, deviation_pct, status |
| `forecasts` | Predicted consumption | horizon, target_time, predicted/lower/upper, confidence, model |
| `recommendations` | Actions with quantified savings | category, priority, board, difficulty, est kWh/day, est ₹/mo, confidence, assumptions |
| `savings_estimates` | Saved simulator scenarios | scenario JSON, baseline/optimized, cost, CO₂ |
| `analyses` | Pipeline run snapshots | kind, status, summary JSON |
| `chat_sessions` / `chat_messages` | Copilot conversations | role, content, tool_calls JSON |
| `alerts` | Notifications (pluggable channels) | severity, channel, read |
| `reports` | Generated reports | content JSON, format |
| `facility_settings` | Key/value settings | key, value JSON |

## Indexes

- `energy_readings(meter_id, timestamp)` + unique `(meter_id, timestamp)` — fast time-series reads & idempotent uploads
- `weather/occupancy/production(facility_id, timestamp)`
- `anomalies(facility_id)`, `forecasts(facility_id)`, `recommendations(facility_id)`

## Demo data

`backend/utils/demo_data.py` generates 120 days of hourly readings for 8 equipment
types + a facility main meter (~26k readings) with a fixed seed, real calendar-based
Sundays for weekend-waste injection, heatwave windows, holidays, production and
occupancy profiles, plus electrical-quality columns (voltage/current/pf/frequency).
