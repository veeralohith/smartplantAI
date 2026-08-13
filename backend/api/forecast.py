"""Forecast API (PRD §28)."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import Forecast, User
from backend.ml.forecasting import forecast_daily, forecast_hourly
from backend.schemas.api import ForecastOut
from backend.services import data_access as da
from backend.services import tariff as tariff_svc

router = APIRouter(prefix="/api/forecast", tags=["forecast"])


@router.get("", response_model=ForecastOut)
def get_forecast(facility_id: int, horizon: str = Query(default="24h", pattern="^(24h|7d|30d)$"),
                 db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    from backend.database.models import Facility
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")

    # Prefer persisted forecasts if fresh (< 6h old).
    cache_horizon = "hourly" if horizon == "24h" else "daily"
    fresh = db.execute(
        select(Forecast).where(Forecast.facility_id == facility_id,
                               Forecast.horizon == cache_horizon,
                               Forecast.created_at >= datetime.now() - timedelta(hours=6))
        .order_by(Forecast.target_time)
    ).scalars().all()

    series = da.load_facility_series(db, facility_id, days=60)
    ctx = da.load_context_series(db, facility_id, days=60)
    tariff = da.get_tariff_dict(db, facility_id)

    if fresh:
        points = [
            {"t": f.target_time.isoformat(), "predicted_kwh": f.predicted_kwh,
             "lower_kwh": f.lower_kwh, "upper_kwh": f.upper_kwh,
             "confidence_pct": f.confidence_pct}
            for f in fresh
        ]
        model = fresh[0].model if fresh else "seasonal_naive_trend"
    elif horizon == "24h" and len(series) >= 48:
        rows, meta = forecast_hourly(series, horizon_hours=24,
                                     temperature=ctx.get("temperature_c"),
                                     occupancy=ctx.get("occupancy_pct"))
        points = [{"t": r.t.isoformat(), "predicted_kwh": r.predicted_kwh,
                   "lower_kwh": r.lower_kwh, "upper_kwh": r.upper_kwh,
                   "confidence_pct": r.confidence_pct} for r in rows]
        model = meta.get("model", "seasonal_naive_trend")
    elif len(series) >= 48:
        days_n = 7 if horizon == "7d" else 30
        rows = forecast_daily(series, horizon_days=days_n)
        points = [{"t": r.t.isoformat(), "predicted_kwh": r.predicted_kwh,
                   "lower_kwh": r.lower_kwh, "upper_kwh": r.upper_kwh,
                   "confidence_pct": r.confidence_pct} for r in rows]
        model = "seasonal_naive_trend"
    else:
        return ForecastOut(facility_id=facility_id, horizon=horizon, points=[],
                           note="Insufficient data for forecasting (< 48 hours).")

    total = sum(p["predicted_kwh"] for p in points)
    peak_p = max(points, key=lambda p: p["predicted_kwh"]) if points else None
    cost = 0.0
    for p in points:
        ts = datetime.fromisoformat(p["t"])
        cost += tariff_svc.rate_at(tariff, ts) * p["predicted_kwh"]

    # Comparison vs recent actual average (per period unit).
    vs_recent = None
    if len(series) >= 24 * 7:
        recent_daily = float(series.iloc[-24 * 7:].resample("D").sum().mean())
        if horizon == "24h" and len(points):
            avg_daily_forecast = sum(p["predicted_kwh"] for p in points)
            vs_recent = round((avg_daily_forecast - recent_daily) / recent_daily * 100, 1)
        elif len(points):
            avg_fc = sum(p["predicted_kwh"] for p in points) / len(points)
            vs_recent = round((avg_fc - recent_daily) / recent_daily * 100, 1)

    note = ""
    if vs_recent is not None and vs_recent > 5:
        note = (f"Expected consumption is {vs_recent:.1f}% higher than the recent daily average "
                f"— review the forecasted peak and operating schedule.")
    elif vs_recent is not None and vs_recent < -5:
        note = f"Expected consumption is {abs(vs_recent):.1f}% below the recent daily average."

    return ForecastOut(
        facility_id=facility_id,
        horizon=horizon,
        points=points,
        total_predicted_kwh=round(total, 1),
        peak_kw=round(peak_p["predicted_kwh"], 1) if peak_p else None,
        peak_time=datetime.fromisoformat(peak_p["t"]) if peak_p else None,
        expected_cost=round(cost, 0),
        vs_recent_pct=vs_recent,
        model=model,
        note=note,
    )
