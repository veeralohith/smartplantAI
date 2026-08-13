"""WattWise Copilot tool suite (PRD §19).

Every tool reads real structured data from the database and returns a compact
dict. The copilot decides which tools to call; the tools themselves are plain
functions — no LLM involved, so answers are grounded in actual data.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database import models
from backend.ml import efficiency as eff
from backend.ml.forecasting import forecast_hourly
from backend.services import tariff as tariff_svc
from backend.services.data_access import (
    get_facility,
    get_tariff_dict,
    load_context_series,
    load_facility_series,
)
from backend.services.savings_engine import calculate_savings


def get_energy_summary(db: Session, facility_id: int, days: int = 14) -> dict[str, Any]:
    facility = get_facility(db, facility_id)
    series = load_facility_series(db, facility_id, days=max(days, 3))
    tariff = get_tariff_dict(db, facility_id)
    if len(series) == 0:
        return {"facility": facility.name, "note": "no energy data available", "kpis": {}}
    daily = eff.daily_stats(series)
    today = series[series.index >= datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)]
    yesterday = daily[daily.index.date == (datetime.now().date() - timedelta(days=1))] if len(daily) else daily.iloc[[-1]]
    total = float(series.sum())
    cost = tariff_svc.cost_of_series(series, tariff)
    last7 = series[series.index >= series.index[-1] - timedelta(days=7)]
    prev7 = series[series.index < series.index[-1] - timedelta(days=7)]
    change = (float(last7.sum()) - float(prev7.sum())) / float(prev7.sum()) * 100 if len(prev7) and float(prev7.sum()) else None
    return {
        "facility": facility.name,
        "currency": facility.currency,
        "period": f"{series.index[0].date()} → {series.index[-1].date()}",
        "total_energy_kwh": round(total, 1),
        "total_cost": round(cost, 0),
        "avg_daily_kwh": round(float(series.resample("D").sum().mean()), 1),
        "peak_kw": round(float(series.max()), 1),
        "today_so_far_kwh": round(float(today.sum()), 1) if len(today) else 0.0,
        "yesterday_kwh": round(float(yesterday["energy_kwh"].iloc[0]), 1) if len(yesterday) else None,
        "vs_previous_7d_pct": round(change, 1) if change is not None else None,
        "kpis": {
            "load_factor_pct": round(float(daily["load_factor_pct"].mean()), 1),
            "avg_demand_kw": round(float(series.mean()), 1),
            "min_demand_kw": round(float(series.min()), 1),
        },
    }


def get_peak_demand(db: Session, facility_id: int, days: int = 30) -> dict[str, Any]:
    facility = get_facility(db, facility_id)
    series = load_facility_series(db, facility_id, days=days)
    tariff = get_tariff_dict(db, facility_id)
    if len(series) == 0:
        return {"facility": facility.name, "note": "no data"}
    info = eff.peak_info(series, demand_charge_per_kw=tariff.get("demand_charge_per_kw", 0.0))
    recent = series[series.index >= series.index[-1] - timedelta(days=2)]
    info["recent_peak_kw"] = round(float(recent.max()), 1)
    info["recent_peak_time"] = recent.idxmax().to_pydatetime().isoformat() if len(recent) else None
    info["currency"] = facility.currency
    return info


def get_anomalies(db: Session, facility_id: int, days: int = 14, limit: int = 10) -> dict[str, Any]:
    since = datetime.now() - timedelta(days=days)
    rows = db.execute(
        select(models.Anomaly).where(
            models.Anomaly.facility_id == facility_id,
            models.Anomaly.start_time >= since,
        ).order_by(models.Anomaly.severity.desc(), models.Anomaly.deviation_pct.desc()).limit(limit)
    ).all()
    anomalies = []
    for a in rows:
        anomalies.append({
            "id": a.id, "type": a.anomaly_type, "severity": a.severity,
            "start": a.start_time.isoformat() if a.start_time else None,
            "observed_kwh": round(a.observed_energy_kwh, 1),
            "expected_kwh": round(a.expected_energy_kwh, 1),
            "deviation_pct": round(a.deviation_pct, 1),
            "description": a.description,
            "equipment": a.meta.get("equipment_name") if isinstance(a.meta, dict) else None,
        })
    return {"count": len(anomalies), "anomalies": anomalies}


def get_equipment_consumption(db: Session, facility_id: int, days: int = 14) -> dict[str, Any]:
    facility = get_facility(db, facility_id)
    equipments = db.execute(
        select(models.Equipment).where(models.Equipment.facility_id == facility_id)
    ).scalars().all()
    since = datetime.now() - timedelta(days=days)
    out = []
    for eq in equipments:
        meters = db.execute(
            select(models.Meter).where(models.Meter.facility_id == facility_id,
                                       models.Meter.equipment_id == eq.id)
        ).scalars().all()
        total = 0.0
        peak = 0.0
        latest_power = None
        latest_ts = None
        for meter in meters:
            row = db.execute(
                select(func.sum(models.EnergyReading.energy_kwh),
                       func.max(models.EnergyReading.power_kw),
                       func.max(models.EnergyReading.timestamp))
                .where(models.EnergyReading.meter_id == meter.id,
                       models.EnergyReading.timestamp >= since)
            ).one()
            total += float(row[0] or 0.0)
            peak = max(peak, float(row[1] or 0.0))
            if row[2] is not None and (latest_ts is None or row[2] > latest_ts):
                latest_ts = row[2]
        if latest_ts is not None:
            latest = db.execute(
                select(models.EnergyReading.power_kw)
                .where(models.EnergyReading.meter_id.in_([m.id for m in meters]),
                       models.EnergyReading.timestamp == latest_ts)
            ).scalars().all() if meters else []
            latest_power = round(float(sum(x or 0.0 for x in latest)), 1) if latest else None
        out.append({
            "id": eq.id, "name": eq.name, "category": eq.category,
            "energy_kwh_last_14d": round(total, 1),
            "peak_kw": round(peak, 1),
            "current_power_kw": latest_power,
            "share_pct": None,
            "rated_power_kw": eq.rated_power_kw,
        })
    facility_series = load_facility_series(db, facility_id, days=days)
    fac_total = float(facility_series.sum()) if len(facility_series) else 0.0
    for item in out:
        if fac_total:
            item["share_pct"] = round(item["energy_kwh_last_14d"] / fac_total * 100, 1)
    out.sort(key=lambda x: -x["energy_kwh_last_14d"])
    return {"facility": facility.name, "period_days": days, "total_facility_kwh": round(fac_total, 1),
            "equipment": out}


def get_forecast(db: Session, facility_id: int, hours: int = 24) -> dict[str, Any]:
    facility = get_facility(db, facility_id)
    series = load_facility_series(db, facility_id, days=60)
    ctx = load_context_series(db, facility_id, days=60)
    temp, occ, prod = ctx["temperature_c"], ctx["occupancy_pct"], ctx["production_units"]
    if len(series) < 48:
        return {"facility": facility.name, "note": "insufficient data for forecasting", "points": []}
    rows, meta = forecast_hourly(series, horizon_hours=hours, temperature=temp, occupancy=occ)
    total = sum(r.predicted_kwh for r in rows)
    peak = max((r.predicted_kwh for r in rows), default=0.0)
    peak_row = max(rows, key=lambda r: r.predicted_kwh) if rows else None
    tariff = get_tariff_dict(db, facility_id)
    cost = sum(tariff_svc.rate_at(tariff, r.t) * r.predicted_kwh for r in rows)
    return {
        "facility": facility.name,
        "horizon_hours": hours,
        "model": meta.get("model", "seasonal_naive"),
        "confidence_pct": rows[0].confidence_pct if rows else None,
        "total_predicted_kwh": round(total, 1),
        "peak_kw": round(peak, 1),
        "peak_time": peak_row.t.isoformat() if peak_row else None,
        "expected_cost": round(cost, 0),
        "points": [{"t": r.t.isoformat(), "predicted": r.predicted_kwh,
                    "lower": r.lower_kwh, "upper": r.upper_kwh} for r in rows],
        "meta": meta,
    }


def get_weather_data(db: Session, facility_id: int, days: int = 7) -> dict[str, Any]:
    since = datetime.now() - timedelta(days=days)
    rows = db.execute(
        select(models.WeatherReading.timestamp, models.WeatherReading.temperature_c,
               models.WeatherReading.humidity_pct, models.WeatherReading.condition)
        .where(models.WeatherReading.facility_id == facility_id,
               models.WeatherReading.timestamp >= since)
        .order_by(models.WeatherReading.timestamp)
    ).all()
    if not rows:
        return {"note": "no weather data available", "points": []}
    temps = [r[1] for r in rows if r[1] is not None]
    return {
        "points": [{"t": r[0].isoformat(), "temperature_c": r[1], "humidity_pct": r[2], "condition": r[3]} for r in rows],
        "avg_temperature_c": round(sum(temps) / len(temps), 1) if temps else None,
        "max_temperature_c": round(max(temps), 1) if temps else None,
    }


def get_occupancy_data(db: Session, facility_id: int, days: int = 7) -> dict[str, Any]:
    since = datetime.now() - timedelta(days=days)
    rows = db.execute(
        select(models.OccupancyReading.timestamp, models.OccupancyReading.occupancy_pct)
        .where(models.OccupancyReading.facility_id == facility_id,
               models.OccupancyReading.timestamp >= since)
        .order_by(models.OccupancyReading.timestamp)
    ).all()
    if not rows:
        return {"note": "no occupancy data available", "points": []}
    vals = [r[1] for r in rows if r[1] is not None]
    return {
        "points": [{"t": r[0].isoformat(), "occupancy_pct": r[1]} for r in rows],
        "avg_occupancy_pct": round(sum(vals) / len(vals), 1) if vals else None,
    }


def get_tariff(db: Session, facility_id: int) -> dict[str, Any]:
    facility = get_facility(db, facility_id)
    tariff = get_tariff_dict(db, facility_id)
    tariff["facility"] = facility.name
    tariff["currency"] = facility.currency
    return tariff


def get_operating_schedule(db: Session, facility_id: int) -> dict[str, Any]:
    facility = get_facility(db, facility_id)
    schedules = db.execute(
        select(models.OperatingSchedule).where(models.OperatingSchedule.facility_id == facility_id)
    ).scalars().all()
    return {
        "facility": facility.name,
        "operating_start": facility.operating_start,
        "operating_end": facility.operating_end,
        "working_days": facility.working_days,
        "schedules": [
            {"name": s.name, "equipment_id": s.equipment_id, "days": s.days,
             "start": s.start, "end": s.end} for s in schedules
        ],
    }


def get_historical_comparison(db: Session, facility_id: int, days: int = 30) -> dict[str, Any]:
    series = load_facility_series(db, facility_id, days=days)
    if len(series) == 0:
        return {"note": "no data"}
    recent = series[series.index >= series.index[-1] - timedelta(days=7)]
    previous = series[series.index < series.index[-1] - timedelta(days=7)]
    recent_daily = float(recent.resample("D").sum().mean())
    previous_daily = float(previous.resample("D").sum().mean()) if len(previous) else 0.0
    change = (recent_daily - previous_daily) / previous_daily * 100 if previous_daily else None
    return {
        "last_7d_avg_daily_kwh": round(recent_daily, 1),
        "previous_7d_avg_daily_kwh": round(previous_daily, 1),
        "change_pct": round(change, 1) if change is not None else None,
    }


def calculate_savings_tool(db: Session, facility_id: int, reduction_pct: float = 10.0) -> dict[str, Any]:
    facility = get_facility(db, facility_id)
    series = load_facility_series(db, facility_id, days=14)
    tariff = get_tariff_dict(db, facility_id)
    baseline = float(series.resample("D").sum().mean()) if len(series) else 0.0
    result = calculate_savings(
        baseline_kwh_day=baseline,
        reduction_pct=reduction_pct,
        tariff_rate=tariff_svc.rate_at(tariff, datetime.now()),
        assumptions=[f"{reduction_pct:.0f}% reduction in targeted consumption",
                     "Same operating schedule and occupancy",
                     f"Tariff {facility.currency}{tariff_svc.rate_at(tariff, datetime.now()):.0f}/kWh"],
        evidence_quality=0.7 if len(series) else 0.3,
    )
    result["facility"] = facility.name
    result["currency"] = facility.currency
    return result


TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "get_energy_summary": {"fn": get_energy_summary, "desc": "Overall energy KPIs, totals, cost, recent trend"},
    "get_peak_demand": {"fn": get_peak_demand, "desc": "Peak demand, time, normal peak, excess"},
    "get_anomalies": {"fn": get_anomalies, "desc": "Recent detected anomalies with severity"},
    "get_equipment_consumption": {"fn": get_equipment_consumption, "desc": "Per-equipment energy use and share"},
    "get_forecast": {"fn": get_forecast, "desc": "Forecasted consumption with intervals"},
    "get_weather_data": {"fn": get_weather_data, "desc": "Recent weather readings"},
    "get_occupancy_data": {"fn": get_occupancy_data, "desc": "Recent occupancy readings"},
    "calculate_savings": {"fn": calculate_savings_tool, "desc": "Compute savings for a % reduction"},
    "get_tariff": {"fn": get_tariff, "desc": "Current electricity tariff"},
    "get_operating_schedule": {"fn": get_operating_schedule, "desc": "Facility and equipment schedules"},
    "get_historical_comparison": {"fn": get_historical_comparison, "desc": "Compare recent vs previous period"},
}

TOOL_SPECS: list[dict[str, Any]] = [
    {"name": name, "description": spec["desc"]} for name, spec in TOOL_REGISTRY.items()
]


def call_tool(db: Session, name: str, facility_id: int, **kwargs: Any) -> dict[str, Any]:
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        return {"error": f"unknown tool: {name}"}
    return spec["fn"](db, facility_id=facility_id, **kwargs)
