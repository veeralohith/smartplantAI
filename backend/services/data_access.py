"""Data access helpers shared by agents, tools and API routers."""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database import models


def load_facility_series(db: Session, facility_id: int, days: int = 45) -> pd.Series:
    """Hourly energy series (kWh) for the facility's main meter."""
    meter = db.execute(
        select(models.Meter).where(
            models.Meter.facility_id == facility_id, models.Meter.is_main.is_(True)
        )
    ).scalar_one_or_none()
    if meter is None:
        meter = db.execute(
            select(models.Meter).where(models.Meter.facility_id == facility_id).limit(1)
        ).scalar_one_or_none()
    if meter is None:
        return pd.Series(dtype=float)
    since = datetime.now() - timedelta(days=days)
    rows = db.execute(
        select(models.EnergyReading.timestamp, models.EnergyReading.energy_kwh)
        .where(models.EnergyReading.meter_id == meter.id, models.EnergyReading.timestamp >= since)
        .order_by(models.EnergyReading.timestamp)
    ).all()
    if not rows:
        return pd.Series(dtype=float)
    s = pd.Series([r[1] for r in rows], index=pd.DatetimeIndex([r[0] for r in rows]))
    return s[~s.index.duplicated(keep="last")].sort_index()


def load_equipment_series(db: Session, facility_id: int, days: int = 45) -> dict[str, pd.Series]:
    """Map equipment name -> hourly series (kWh)."""
    out: dict[str, pd.Series] = {}
    equipments = db.execute(
        select(models.Equipment).where(models.Equipment.facility_id == facility_id)
    ).scalars().all()
    since = datetime.now() - timedelta(days=days)
    for eq in equipments:
        meter_ids = [
            m.id for m in db.execute(
                select(models.Meter).where(models.Meter.facility_id == facility_id,
                                           models.Meter.equipment_id == eq.id)
            ).scalars().all()
        ]
        if not meter_ids:
            continue
        rows = db.execute(
            select(models.EnergyReading.timestamp, models.EnergyReading.energy_kwh)
            .where(models.EnergyReading.meter_id.in_(meter_ids),
                   models.EnergyReading.timestamp >= since)
            .order_by(models.EnergyReading.timestamp)
        ).all()
        if rows:
            s = pd.Series([r[1] for r in rows], index=pd.DatetimeIndex([r[0] for r in rows]))
            out[eq.name] = s[~s.index.duplicated(keep="last")].sort_index()
    return out


def load_context_series(db: Session, facility_id: int, days: int = 45) -> dict[str, pd.Series | None]:
    """Weather / occupancy / production hourly series (may be empty)."""
    since = datetime.now() - timedelta(days=days)
    out: dict[str, pd.Series | None] = {"temperature_c": None, "occupancy_pct": None, "production_units": None}
    rows = db.execute(
        select(models.WeatherReading.timestamp, models.WeatherReading.temperature_c)
        .where(models.WeatherReading.facility_id == facility_id, models.WeatherReading.timestamp >= since)
    ).all()
    if rows:
        s = pd.Series([r[1] for r in rows], index=pd.DatetimeIndex([r[0] for r in rows])).dropna()
        if len(s):
            out["temperature_c"] = s
    rows = db.execute(
        select(models.OccupancyReading.timestamp, models.OccupancyReading.occupancy_pct)
        .where(models.OccupancyReading.facility_id == facility_id, models.OccupancyReading.timestamp >= since)
    ).all()
    if rows:
        s = pd.Series([r[1] for r in rows], index=pd.DatetimeIndex([r[0] for r in rows])).dropna()
        if len(s):
            out["occupancy_pct"] = s
    rows = db.execute(
        select(models.ProductionReading.timestamp, models.ProductionReading.production_units)
        .where(models.ProductionReading.facility_id == facility_id, models.ProductionReading.timestamp >= since)
    ).all()
    if rows:
        s = pd.Series([r[1] for r in rows], index=pd.DatetimeIndex([r[0] for r in rows])).dropna()
        if len(s):
            out["production_units"] = s
    return out


def get_tariff_dict(db: Session, facility_id: int) -> dict:
    tariff = db.execute(
        select(models.Tariff).where(models.Tariff.facility_id == facility_id)
        .order_by(models.Tariff.id.desc())
    ).scalars().first()
    if tariff is None:
        return {"kind": "flat", "flat_rate": 8.0, "periods": [], "demand_charge_per_kw": 0.0}
    return {"kind": tariff.kind, "flat_rate": tariff.flat_rate,
            "periods": tariff.periods or [], "demand_charge_per_kw": tariff.demand_charge_per_kw}


def get_equipment_map(db: Session, facility_id: int) -> dict[str, models.Equipment]:
    return {
        eq.name: eq for eq in db.execute(
            select(models.Equipment).where(models.Equipment.facility_id == facility_id)
        ).scalars().all()
    }


def get_facility(db: Session, facility_id: int) -> models.Facility:
    facility = db.get(models.Facility, facility_id)
    if facility is None:
        raise ValueError(f"Facility {facility_id} not found")
    return facility


def energy_stats_for_period(series: pd.Series, start: datetime, end: datetime) -> dict:
    window = series[(series.index >= start) & (series.index <= end)]
    return {
        "energy_kwh": round(float(window.sum()), 1) if len(window) else 0.0,
        "peak_kw": round(float(window.max()), 1) if len(window) else 0.0,
        "avg_kw": round(float(window.mean()), 1) if len(window) else 0.0,
    }


def count_readings(db: Session, facility_id: int) -> int:
    meter_ids = [m.id for m in db.execute(
        select(models.Meter).where(models.Meter.facility_id == facility_id)
    ).scalars().all()]
    if not meter_ids:
        return 0
    return int(db.execute(
        select(func.count(models.EnergyReading.id)).where(models.EnergyReading.meter_id.in_(meter_ids))
    ).scalar_one() or 0)
