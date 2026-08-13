"""Energy analytics API (PRD §22–26, §35–37)."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import (EnergyReading, Facility, Meter, User)
from backend.ml import anomaly as anomaly_ml
from backend.ml import efficiency as eff
from backend.schemas.api import BaseLoadOut, KpiOut, SummaryOut
from backend.services import data_access as da
from backend.services import tariff as tariff_svc

router = APIRouter(prefix="/api/energy", tags=["energy"])


def _facility(db: Session, facility_id: int) -> Facility:
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")
    return facility


@router.get("/summary", response_model=SummaryOut)
def summary(facility_id: int, days: int = Query(default=14, ge=1, le=365),
            db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    facility = _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    tariff = da.get_tariff_dict(db, facility_id)
    if len(series) == 0:
        return SummaryOut(facility_id=facility_id, facility_name=facility.name,
                          currency=facility.currency, kpis=[],
                          data_quality={"readings": 0})

    daily = eff.daily_stats(series)
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today = series[series.index >= today_start]
    yesterday_end = today_start - timedelta(minutes=1)
    yesterday_start = today_start - timedelta(days=1)
    yesterday = daily[(daily.index >= yesterday_start) & (daily.index <= yesterday_end)]
    if len(yesterday) == 0 and len(daily):
        yesterday = daily.iloc[[-1]]

    yesterday_kwh = float(yesterday["energy_kwh"].iloc[0]) if len(yesterday) else 0.0
    prev_day_kwh = float(daily["energy_kwh"].iloc[-2]) if len(daily) > 1 else yesterday_kwh
    yoy = (yesterday_kwh - prev_day_kwh) / prev_day_kwh * 100 if prev_day_kwh else None

    today_so_far = float(today.sum()) if len(today) else 0.0
    baseline_series = anomaly_ml.build_baseline(series) if len(series) > 24 * 7 else None
    expected_today = float(baseline_series[today.index].sum()) if baseline_series is not None and len(today) else 0.0
    today_vs_expected = (today_so_far - expected_today) / expected_today * 100 if expected_today else None

    current_power = float(series.iloc[-1]) if len(series) else 0.0
    # "Yesterday's peak" = peak of the last complete day in the data.
    peak_yesterday = float(yesterday["peak_kw"].iloc[0]) if len(yesterday) else None
    prev_peak = float(daily["peak_kw"].iloc[-2]) if len(daily) > 1 else None
    cost_yesterday = tariff_svc.cost_of_series(series[(series.index >= yesterday_start) & (series.index <= yesterday_end)], tariff)
    total_cost = tariff_svc.cost_of_series(series, tariff)

    last7 = series[series.index >= series.index[-1] - timedelta(days=7)]
    prev7 = series[series.index < series.index[-1] - timedelta(days=7)]
    woy = (float(last7.sum()) - float(prev7.sum())) / float(prev7.sum()) * 100 if len(prev7) and float(prev7.sum()) else None

    is_demo = bool(db.execute(
        select(Meter).where(Meter.facility_id == facility_id, Meter.name.like("%Demo%"))
    ).scalars().first())

    kpis = [
        KpiOut(label="Today's Consumption", value=round(today_so_far, 1), unit="kWh",
               change_pct=round(today_vs_expected, 1) if today_vs_expected is not None else None,
               good_when="lower"),
        KpiOut(label="Current Demand", value=round(current_power, 1), unit="kW"),
        KpiOut(label="Yesterday's Peak Demand", value=round(peak_yesterday or 0, 1), unit="kW",
               change_pct=round((peak_yesterday - prev_peak) / prev_peak * 100, 1)
               if peak_yesterday and prev_peak else None, good_when="lower"),
        KpiOut(label="Yesterday's Energy", value=round(yesterday_kwh, 1), unit="kWh",
               change_pct=round(yoy, 1) if yoy is not None else None, good_when="lower"),
        KpiOut(label="Estimated Cost (last 14d)", value=round(total_cost, 0), unit=facility.currency),
        KpiOut(label="Load Factor", value=round(float(daily["load_factor_pct"].mean()), 1), unit="%",
               good_when="higher"),
    ]

    return SummaryOut(
        facility_id=facility_id,
        facility_name=facility.name,
        currency=facility.currency,
        period_start=series.index[0].to_pydatetime(),
        period_end=series.index[-1].to_pydatetime(),
        data_points=int(len(series)),
        kpis=kpis,
        is_demo_data=is_demo,
        data_quality={
            "readings": int(len(series)),
            "days": int(len(daily)),
            "week_over_week_pct": round(woy, 1) if woy is not None else None,
            "yesterday_cost": round(cost_yesterday, 0),
        },
    )


@router.get("/hourly")
def hourly(facility_id: int, days: int = Query(default=7, ge=1, le=90),
           db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    if len(series) == 0:
        return {"points": []}
    baseline = anomaly_ml.build_baseline(series)
    return {
        "points": [
            {
                "t": ts.isoformat(),
                "value": round(float(v), 2) if v == v else None,
                "baseline": round(float(b), 2) if b == b and not pd_isna(b) else None,
            }
            for ts, v, b in zip(series.index, series.values, baseline.values)
        ]
    }


def pd_isna(v: float) -> bool:
    return v != v


@router.get("/daily")
def daily(facility_id: int, days: int = Query(default=30, ge=1, le=730),
          db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    facility = _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    if len(series) == 0:
        return {"points": []}
    daily_df = eff.daily_stats(series)
    tariff = da.get_tariff_dict(db, facility_id)
    return {
        "points": [
            {
                "t": idx.date().isoformat(),
                "value": round(float(row["energy_kwh"]), 1),
                "peak_kw": round(float(row["peak_kw"]), 1),
                "load_factor_pct": round(float(row["load_factor_pct"]), 1),
                "cost": round(tariff_svc.cost_of_series(
                    series[(series.index.date == idx.date())], tariff), 0),
            }
            for idx, row in daily_df.iterrows()
        ],
        "currency": facility.currency,
    }


@router.get("/heatmap")
def heatmap(facility_id: int, days: int = Query(default=35, ge=7, le=180),
            metric: str = Query(default="kwh", pattern="^(kwh|kw|cost|anomaly)$"),
            db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    if len(series) == 0:
        return {"days": [], "hours": list(range(24)), "cells": []}
    tariff = da.get_tariff_dict(db, facility_id)
    matrix = eff.heatmap(series)
    cells = []
    for date, row in matrix.iterrows():
        for hour in range(24):
            v = row.get(hour)
            if v is None or v != v:
                continue
            if metric == "kwh":
                value = float(v)
            elif metric == "kw":
                value = float(v)
            elif metric == "cost":
                value = tariff_svc.rate_at(tariff, datetime.combine(date, datetime.min.time()).replace(hour=hour)) * float(v)
            else:  # anomaly score: deviation from baseline, normalized
                value = float(v)
            cells.append({"day": date.isoformat(), "hour": hour, "value": round(value, 2)})
    return {"days": sorted({c["day"] for c in cells}), "hours": list(range(24)), "cells": cells}


@router.get("/load-profile")
def load_profile(facility_id: int, days: int = Query(default=14, ge=1, le=90),
                 db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    facility = _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    if len(series) == 0:
        return {"points": []}
    prof = eff.load_profile(series)
    baseline = anomaly_ml.build_baseline(series)
    hourly_base = baseline.groupby(baseline.index.hour).mean()
    op_start, op_end = int(facility.operating_start[:2]), int(facility.operating_end[:2])
    points = []
    for hour, row in prof.iterrows():
        points.append({
            "hour": int(hour),
            "avg_kw": round(float(row["avg_kw"]), 1) if row["avg_kw"] == row["avg_kw"] else 0.0,
            "peak_kw": round(float(row["peak_kw"]), 1) if row["peak_kw"] == row["peak_kw"] else 0.0,
            "baseline_kw": round(float(hourly_base.get(hour, 0.0)), 1),
            "is_operating": op_start <= hour < op_end if op_start < op_end else (hour >= op_start or hour < op_end),
            "is_peak_period": bool(row["avg_kw"] == prof["avg_kw"].max()) if row["avg_kw"] == row["avg_kw"] else False,
        })
    return {"points": points, "operating_window": f"{facility.operating_start}–{facility.operating_end}"}


@router.get("/base-load", response_model=BaseLoadOut)
def base_load(facility_id: int, days: int = Query(default=7, ge=1, le=90),
              db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    facility = _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    if len(series) == 0:
        return BaseLoadOut(non_operating_energy_kwh=0.0, non_operating_hours=0.0,
                           avoidable_monthly_cost=0.0, currency=facility.currency, tariff_used=0.0)
    info = eff.base_load(series, facility.operating_start, facility.operating_end, facility.working_days)
    tariff = da.get_tariff_dict(db, facility_id)
    rate = tariff_svc.rate_at(tariff, datetime.now())
    # Non-operating hours per day * rate * 30 days -> monthly-equivalent avoidable cost.
    per_day = info["non_operating_energy_kwh"] / max(1, days) if days else 0
    monthly = per_day * 30 * rate
    return BaseLoadOut(
        non_operating_energy_kwh=info["non_operating_energy_kwh"],
        non_operating_hours=float(info["non_operating_hours"]),
        avoidable_monthly_cost=round(monthly, 0),
        currency=facility.currency,
        tariff_used=rate,
    )


@router.get("/peak")
def peak(facility_id: int, days: int = Query(default=30, ge=1, le=365),
         db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    facility = _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    tariff = da.get_tariff_dict(db, facility_id)
    if len(series) == 0:
        return {"peak_kw": 0.0}
    info = eff.peak_info(series, demand_charge_per_kw=tariff.get("demand_charge_per_kw", 0.0))
    info["currency"] = facility.currency
    info["peak_time"] = info["peak_time"].isoformat() if info.get("peak_time") else None
    return info


@router.get("/correlation")
def correlation(facility_id: int, days: int = Query(default=45, ge=7, le=365),
                db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    ctx = da.load_context_series(db, facility_id, days=days)
    if len(series) == 0:
        return {"correlations": [], "note": "no data"}
    features = {}
    for key in ("temperature_c", "occupancy_pct", "production_units"):
        s = ctx.get(key)
        if s is not None and len(s):
            features[key] = s.reindex(series.index).ffill()
    if not features:
        return {"correlations": [], "note": "no contextual features available"}
    return {"correlations": eff.correlation(pd.DataFrame(features), series), "note": ""}


@router.get("/intensity")
def intensity(facility_id: int, days: int = Query(default=60, ge=14, le=730),
              db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    facility = _facility(db, facility_id)
    series = da.load_facility_series(db, facility_id, days=days)
    ctx = da.load_context_series(db, facility_id, days=days)
    if len(series) == 0:
        return {"metrics": [], "trend": "stable", "explanation": "no data"}
    out = eff.energy_intensity(series, production_units=ctx.get("production_units"),
                               area_sqm=facility.area_sqm, employees=facility.employees)
    occ = ctx.get("occupancy_pct")
    if occ is not None and len(occ):
        out["occupancy"] = eff.occupancy_analysis(series, occ)
    return out


@router.get("/live")
def live(facility_id: int, db: Session = Depends(get_db),
         _: User = Depends(require_role("viewer"))):
    """Latest readings for the live panel (clearly labeled as last-known)."""
    facility = _facility(db, facility_id)
    meter = db.execute(
        select(Meter).where(Meter.facility_id == facility_id, Meter.is_main.is_(True))
    ).scalar_one_or_none()
    if meter is None:
        meter = db.execute(select(Meter).where(Meter.facility_id == facility_id).limit(1)).scalar_one_or_none()
    if meter is None:
        return {"available": False, "note": "no meter configured"}
    row = db.execute(
        select(EnergyReading).where(EnergyReading.meter_id == meter.id)
        .order_by(EnergyReading.timestamp.desc()).limit(1)
    ).scalars().first()
    if row is None:
        return {"available": False, "note": "no readings"}
    return {
        "available": True,
        "is_realtime": False,
        "label": "Latest reading (historical/simulated data — not live IoT)",
        "timestamp": row.timestamp.isoformat(),
        "power_kw": row.power_kw if row.power_kw is not None else row.energy_kwh,
        "energy_kwh": row.energy_kwh,
        "voltage": row.voltage,
        "current_a": row.current_a,
        "power_factor": row.power_factor,
        "frequency_hz": row.frequency_hz,
        "currency": facility.currency,
    }


# pandas import kept at the bottom to keep module top clean
import pandas as pd  # noqa: E402
