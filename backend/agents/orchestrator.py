"""Agent Orchestrator — runs the full analysis pipeline for a facility.

  ingest (already in DB) -> analyzer -> anomaly detection (ML) -> forecasting
  (ML) -> pattern discovery -> root cause -> recommendations -> savings
  -> alerts -> persistence

This is what the API triggers on demand / after uploads (as a background task).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents import patterns as patterns_agent
from backend.agents import recommendation as rec_agent
from backend.agents import root_cause as root_cause_agent
from backend.database import models
from backend.ml import anomaly as anomaly_ml
from backend.ml import efficiency as eff
from backend.ml.forecasting import forecast_daily, forecast_hourly
from backend.services import tariff as tariff_svc
from backend.services import data_access as da
from backend.services.alerts import dispatch

logger = logging.getLogger("wattwise.orchestrator")


def _json_safe(obj: Any) -> Any:
    """Convert datetimes/other non-JSON types for storage in JSON columns."""
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (datetime, pd.Timestamp)):
        return obj.isoformat()
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    return obj


def _window_context(db: Session, facility_id: int, facility: models.Facility,
                    event: anomaly_ml.AnomalyEvent) -> dict:
    """Measured context around an anomaly window for root-cause ranking."""
    ctx: dict = {}
    start = event.start_time - timedelta(hours=1)
    end = event.end_time + timedelta(hours=1)
    window_hours = pd.date_range(start, end, freq="h")
    hist = da.load_context_series(db, facility_id, days=60)

    # Weather delta
    temp = hist.get("temperature_c")
    if temp is not None and len(temp):
        win_temps = temp[(temp.index >= start) & (temp.index <= end)].dropna()
        baseline_temps = temp[~((temp.index >= start) & (temp.index <= end))].dropna()
        if len(win_temps) and len(baseline_temps):
            ctx["temp_delta_c"] = round(float(win_temps.mean() - baseline_temps.mean()), 1)

    # Production / occupancy deltas
    for key, label in (("production_units", "production_delta_pct"), ("occupancy_pct", "occupancy_delta_pct")):
        s = hist.get(key)
        if s is not None and len(s):
            win = s[(s.index >= start) & (s.index <= end)].dropna()
            base = s[~((s.index >= start) & (s.index <= end))].dropna()
            if len(win) and len(base) and float(base.mean()) > 0:
                ctx[label] = round((float(win.mean()) - float(base.mean())) / float(base.mean()) * 100, 1)

    # Equipment deltas within the window vs their own same-hour baselines
    eq_series = da.load_equipment_series(db, facility_id, days=60)
    hvac_deltas = []
    machinery_night = 0.0
    schedule_violation_h = 0.0
    for name, s in eq_series.items():
        win = s[(s.index >= start) & (s.index <= end)]
        if len(win) == 0:
            continue
        base = anomaly_ml.build_baseline(s)
        exp = float(base[(base.index >= start) & (base.index <= end)].sum())
        obs = float(win.sum())
        if exp > 0:
            delta = (obs - exp) / exp * 100
        else:
            delta = 0.0
        if name.startswith("HVAC"):
            hvac_deltas.append(delta)
        if name in ("Machine-A", "Machine-B") and (obs - exp) > 5:
            night = win[[ts.hour < 7 or ts.hour >= 19 for ts in win.index]]
            machinery_night += float(night.sum())
        # schedule violation: HVAC running outside schedule window
        if name.startswith("HVAC"):
            outside = win[[ts.hour < 7 or ts.hour >= 19 for ts in win.index]]
            if len(outside):
                running = outside[outside > 1.5]
                schedule_violation_h += len(running)
    if hvac_deltas:
        ctx["hvac_delta_pct"] = round(float(np.mean(hvac_deltas)), 1)
    if machinery_night > 0:
        ctx["machinery_overnight_kwh"] = round(machinery_night, 1)
    if schedule_violation_h > 0:
        ctx["schedule_violation_hours"] = round(schedule_violation_h, 1)

    # Lighting delta
    light = eq_series.get("Lighting")
    if light is not None and len(light):
        win = light[(light.index >= start) & (light.index <= end)]
        base = anomaly_ml.build_baseline(light)
        exp = float(base[(base.index >= start) & (base.index <= end)].sum())
        if exp > 0:
            ctx["lighting_delta_pct"] = round((float(win.sum()) - exp) / exp * 100, 1)

    # Base load delta (recent vs older min)
    fac = da.load_facility_series(db, facility_id, days=45)
    if len(fac) > 24 * 14:
        recent_min = float(fac.iloc[-24 * 7:].min())
        older_min = float(fac.iloc[:24 * 7].min())
        if older_min > 0:
            ctx["base_load_delta_pct"] = round((recent_min - older_min) / older_min * 100, 1)
        ctx["base_load_kw"] = round(recent_min, 2)
        ctx["base_load_baseline_kw"] = round(older_min, 2)

    # Power factor from latest reading
    meter = db.execute(
        select(models.Meter).where(models.Meter.facility_id == facility_id,
                                   models.Meter.is_main.is_(True))
    ).scalar_one_or_none()
    if meter is not None:
        last = db.execute(
            select(models.EnergyReading.power_factor)
            .where(models.EnergyReading.meter_id == meter.id)
            .order_by(models.EnergyReading.timestamp.desc()).limit(1)
        ).scalar_one_or_none()
        if last is not None:
            ctx["power_factor"] = float(last)
    return ctx


def _save_anomaly(db: Session, facility_id: int, event: anomaly_ml.AnomalyEvent,
                  equipment: models.Equipment | None) -> bool:
    """Persist an anomaly unless an overlapping one already exists."""
    if event.start_time is None:
        return False
    existing = db.execute(
        select(models.Anomaly).where(
            models.Anomaly.facility_id == facility_id,
            models.Anomaly.anomaly_type == event.anomaly_type,
            models.Anomaly.start_time >= event.start_time - timedelta(hours=2),
            models.Anomaly.start_time <= event.start_time + timedelta(hours=2),
        )
    ).scalars().first()
    if existing is not None:
        return False
    meta = dict(event.meta)
    if equipment is not None:
        meta["equipment_name"] = equipment.name
    anomaly = models.Anomaly(
        facility_id=facility_id,
        equipment_id=equipment.id if equipment else None,
        anomaly_type=event.anomaly_type,
        severity=event.severity,
        start_time=event.start_time,
        end_time=event.end_time,
        observed_energy_kwh=event.observed_energy_kwh,
        expected_energy_kwh=event.expected_energy_kwh,
        deviation_pct=event.deviation_pct,
        description=event.description,
        probable_causes=event.probable_causes,
        meta=meta,
    )
    db.add(anomaly)
    return True


def run_pipeline(db: Session, facility_id: int, persist: bool = True) -> dict:
    """Execute the full pipeline. Returns a summary dict (and persists)."""
    t0 = datetime.now()
    facility = da.get_facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=90)
    if len(series) < 24 * 7:
        return {"facility_id": facility_id, "status": "skipped",
                "reason": "insufficient data (< 1 week)"}

    context = da.load_context_series(db, facility_id, days=90)
    temp_series = context.get("temperature_c")
    occ_series = context.get("occupancy_pct")
    prod_series = context.get("production_units")
    tariff = da.get_tariff_dict(db, facility_id)
    eq_map = da.get_equipment_map(db, facility_id)

    # --- Context frame for ML (aligned to series index) ---
    ctx_df = pd.DataFrame(index=series.index)
    if temp_series is not None and len(temp_series):
        ctx_df["temperature_c"] = temp_series.reindex(series.index).values
    if occ_series is not None and len(occ_series):
        ctx_df["occupancy_pct"] = occ_series.reindex(series.index).values
    else:
        ctx_df["occupancy_pct"] = np.nan

    # --- 1. Anomaly detection (facility + equipment) ---
    events = anomaly_ml.detect_anomalies(
        series, ctx_df, equipment=None,
        operating_start_h=int(facility.operating_start[:2]),
        operating_end_h=int(facility.operating_end[:2]),
    )
    eq_series = da.load_equipment_series(db, facility_id, days=90)
    eq_events: list[anomaly_ml.AnomalyEvent] = []
    for name, s in eq_series.items():
        eq_df = pd.DataFrame(index=s.index)
        if temp_series is not None:
            eq_df["temperature_c"] = temp_series.reindex(s.index).values
        eq_df["occupancy_pct"] = np.nan
        eq_events.extend(anomaly_ml.detect_anomalies(s, eq_df, equipment=name))

    # Merge: equipment events that overlap a facility event become attribution
    # on the facility card (avoids duplicate cards for the same window).
    for e in sorted(eq_events, key=lambda x: -(x.observed_energy_kwh - x.expected_energy_kwh)):
        merged = False
        for f in events:
            if e.start_time is None or f.start_time is None:
                continue
            f_end = f.end_time or f.start_time
            e_end = e.end_time or e.start_time
            overlap = min(f_end, e_end) - max(f.start_time, e.start_time)
            if overlap.total_seconds() > 0:
                f.meta.setdefault("equipment_attribution", []).append({
                    "equipment": e.equipment,
                    "deviation_pct": round(e.deviation_pct, 1),
                    "observed_kwh": round(e.observed_energy_kwh, 1),
                    "expected_kwh": round(e.expected_energy_kwh, 1),
                    "excess_kwh": round(e.observed_energy_kwh - e.expected_energy_kwh, 1),
                    "severity": e.severity,
                })
                merged = True
                break
        if not merged:
            events.append(e)

    # Annotate facility events with their top contributor.
    for f in events:
        attr = f.meta.get("equipment_attribution") or []
        if attr:
            top = max(attr, key=lambda a: a["excess_kwh"])
            f.meta["top_contributor"] = f"{top['equipment']} (+{top['excess_kwh']:.0f} kWh excess)"
            f.description = f"{f.description} Top contributor: {top['equipment']}."

    events.sort(key=lambda e: (-e.deviation_pct, e.start_time or datetime.min))

    # --- 2. Forecasting ---
    f_rows, f_meta = forecast_hourly(series, horizon_hours=24, temperature=temp_series, occupancy=occ_series)
    d_rows = forecast_daily(series, horizon_days=30)

    # --- 3. Analytics / patterns / intensity ---
    daily = eff.daily_stats(series)
    peak = eff.peak_info(series, demand_charge_per_kw=tariff.get("demand_charge_per_kw", 0.0))
    base = eff.base_load(series, facility.operating_start, facility.operating_end, facility.working_days)
    intensity = eff.energy_intensity(series, production_units=prod_series,
                                     area_sqm=facility.area_sqm, employees=facility.employees)
    patterns = patterns_agent.discover(series, facility.operating_start, facility.operating_end,
                                       facility.working_days)

    # --- 4. Root cause for the top facility-level anomalies ---
    insights = []
    for event in events[:5]:
        wctx = _window_context(db, facility_id, facility, event)
        insight = root_cause_agent.analyze(event.to_dict(), wctx)
        insights.append(insight)

    # --- 5. Recommendations ---
    rate_now = tariff_svc.rate_at(tariff, datetime.now())
    weekend_mask = pd.Series([ts.weekday() >= 5 for ts in series.index], index=series.index)
    weekend_series = series[weekend_mask]
    weekend_baseline = anomaly_ml.build_baseline(series)
    weekend_waste = float(
        (weekend_series - weekend_baseline[weekend_mask])[weekend_series > weekend_baseline[weekend_mask]].sum()
    ) if len(weekend_series) else 0.0
    weekend_days = int(weekend_mask.sum() / 24) if len(weekend_mask) else 0
    non_op_mask = pd.Series([
        ts.weekday() not in (facility.working_days or [0, 1, 2, 3, 4])
        or ts.hour < int(facility.operating_start[:2])
        or ts.hour >= int(facility.operating_end[:2])
        for ts in series.index
    ], index=series.index)
    overnight_kwh = float(series[non_op_mask].sum())
    overnight_excess = float(
        (series[non_op_mask] - weekend_baseline[non_op_mask]).clip(lower=0).sum()
    ) if len(series[non_op_mask]) else 0.0
    window_days = max(1, int(len(series) / 24))
    facility_avg_day = float(daily["energy_kwh"].mean()) if len(daily) else 0.0
    forecast_total = sum(r.predicted_kwh for r in d_rows)

    # Base-load delta (recent week vs the week before)
    base_load_delta = None
    base_load_kw = base_load_baseline_kw = None
    if len(series) > 24 * 14:
        recent_min = float(series.iloc[-24 * 7:].min())
        older_min = float(series.iloc[:24 * 7].min())
        base_load_kw, base_load_baseline_kw = round(recent_min, 2), round(older_min, 2)
        if older_min > 0:
            base_load_delta = round((recent_min - older_min) / older_min * 100, 1)
    meter = db.execute(
        select(models.Meter).where(models.Meter.facility_id == facility_id,
                                   models.Meter.is_main.is_(True))
    ).scalar_one_or_none()
    pf_now = None
    if meter is not None:
        pf_now = db.execute(
            select(models.EnergyReading.power_factor)
            .where(models.EnergyReading.meter_id == meter.id)
            .order_by(models.EnergyReading.timestamp.desc()).limit(1)
        ).scalar_one_or_none()
        pf_now = float(pf_now) if pf_now is not None else None

    rec_context = {
        "tariff_rate": rate_now,
        "demand_charge_per_kw": float(tariff.get("demand_charge_per_kw", 0.0)),
        "currency": facility.currency,
        "anomalies": events,
        "equipment_series": eq_series,
        "facility_series": series,
        "peak": peak,
        "intensity": intensity,
        "overnight_kwh": overnight_kwh,
        "overnight_excess_kwh": overnight_excess,
        "weekend_waste_kwh": max(0.0, weekend_waste),
        "weekend_days": weekend_days,
        "power_factor": pf_now,
        "operating_window": f"{facility.operating_start}–{facility.operating_end}",
        "forecast_total_kwh": round(forecast_total, 0),
        "forecast_avg_daily_kwh": round(facility_avg_day, 1),
        "base_load_delta_pct": base_load_delta,
        "base_load_kw": base_load_kw,
        "base_load_baseline_kw": base_load_baseline_kw,
        "window_days": window_days,
    }
    recs = rec_agent.build_recommendations(rec_context)

    # --- Persist ---
    result = {
        "facility_id": facility_id,
        "status": "done",
        "anomalies": [e.to_dict() for e in events],
        "forecast": {
            "model": f_meta.get("model", ""),
            "next_24h_kwh": round(sum(r.predicted_kwh for r in f_rows), 1),
            "next_7d_kwh": round(sum(r.predicted_kwh for r in d_rows[:7]), 1),
            "next_30d_kwh": round(forecast_total, 1),
            "confidence_pct": f_rows[0].confidence_pct if f_rows else None,
        },
        "kpis": {
            "daily_energy_kwh": round(float(daily["energy_kwh"].iloc[-1]), 1),
            "peak_kw": peak["peak_kw"],
            "load_factor_pct": round(float(daily["load_factor_pct"].mean()), 1),
            "base_load_kw": round(float(daily["min_kw"].iloc[-1]), 1),
        },
        "patterns": patterns,
        "insights": [i.to_dict() for i in insights],
        "recommendations": [r.to_dict() for r in recs],
        "peak": peak,
        "base_load": base,
        "intensity": intensity,
        "duration_ms": int((datetime.now() - t0).total_seconds() * 1000),
    }

    if not persist:
        return result

    # Persist anomalies
    saved = 0
    for event in events:
        equipment = eq_map.get(event.equipment) if event.equipment else None
        if _save_anomaly(db, facility_id, event, equipment):
            saved += 1
    db.flush()

    # Persist forecasts (replace old ones for same horizon + facility)
    db.execute(models.Forecast.__table__.delete().where(
        models.Forecast.facility_id == facility_id))
    for r in f_rows:
        db.add(models.Forecast(facility_id=facility_id, horizon="hourly", target_time=r.t,
                               predicted_kwh=r.predicted_kwh, lower_kwh=r.lower_kwh,
                               upper_kwh=r.upper_kwh, confidence_pct=r.confidence_pct,
                               model=f_meta.get("model", "seasonal_naive_trend")))
    for r in d_rows:
        db.add(models.Forecast(facility_id=facility_id, horizon="daily", target_time=r.t,
                               predicted_kwh=r.predicted_kwh, lower_kwh=r.lower_kwh,
                               upper_kwh=r.upper_kwh, confidence_pct=r.confidence_pct,
                               model=f_meta.get("model", "seasonal_naive_trend")))

    # Persist recommendations (replace old open ones)
    db.execute(models.Recommendation.__table__.delete().where(
        models.Recommendation.facility_id == facility_id))
    for r in recs:
        equipment = eq_map.get(r.title.split(" ")[0]) if any(
            r.title.startswith(n) for n in eq_map) else None
        detail = r.savings
        db.add(models.Recommendation(
            facility_id=facility_id,
            equipment_id=equipment.id if equipment else None,
            title=r.title, category=r.category, problem=r.problem,
            evidence=r.evidence, action=r.action, priority=r.priority, board=r.board,
            difficulty=r.difficulty,
            est_energy_savings_kwh_day=detail["energy_savings_kwh_day"],
            est_cost_savings_per_month=detail["cost_savings_per_month"],
            confidence=r.confidence, assumptions=r.assumptions,
            meta={"savings_detail": detail},
        ))

    # Persist analysis snapshot
    analysis = models.Analysis(facility_id=facility_id, kind="full_pipeline", status="done",
                               summary=_json_safe(result))
    db.add(analysis)

    # Alerts for critical/high anomalies + top recommendation
    for event in events:
        if event.severity in ("critical", "high"):
            dispatch(
                db, facility_id, severity=event.severity,
                title=f"{event.anomaly_type.replace('_', ' ').title()} detected",
                message=event.description,
                payload={"anomaly_type": event.anomaly_type,
                         "deviation_pct": round(event.deviation_pct, 1),
                         "observed_kwh": round(event.observed_energy_kwh, 1)},
            )
    if recs and recs[0].priority in ("critical", "high"):
        dispatch(
            db, facility_id, severity="info",
            title="Top recommendation ready",
            message=f"{recs[0].title} — estimated {recs[0].savings['cost_savings_per_month']:.0f} {facility.currency}/month savings",
            payload={"recommendation": recs[0].title},
        )

    db.commit()
    result["saved"] = {"anomalies": saved, "recommendations": len(recs),
                       "forecast_points": len(f_rows) + len(d_rows)}
    return result
