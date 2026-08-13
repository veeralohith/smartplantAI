"""Equipment API (PRD §12, §29, §37)."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import Anomaly, Equipment, Meter, User
from backend.ml import anomaly as anomaly_ml
from backend.ml import efficiency as eff
from backend.schemas.api import EquipmentIn, EquipmentOut
from backend.services import data_access as da

router = APIRouter(prefix="/api/equipment", tags=["equipment"])


@router.get("", response_model=list[EquipmentOut])
def list_equipment(facility_id: int, db: Session = Depends(get_db),
                   _: User = Depends(require_role("viewer"))):
    return db.execute(
        select(Equipment).where(Equipment.facility_id == facility_id).order_by(Equipment.id)
    ).scalars().all()


@router.post("", response_model=EquipmentOut)
def create_equipment(facility_id: int, body: EquipmentIn,
                     db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    eq = Equipment(facility_id=facility_id, **body.model_dump())
    db.add(eq)
    db.commit()
    db.refresh(eq)
    meter = Meter(facility_id=facility_id, name=eq.name, kind="equipment",
                  equipment_id=eq.id, unit="kWh")
    db.add(meter)
    db.commit()
    return eq


@router.get("/consumption")
def consumption_overview(facility_id: int, days: int = Query(default=14, ge=1, le=90),
                         db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    """Per-equipment energy + share of facility total (for dashboard donut)."""
    from backend.services.copilot_tools import get_equipment_consumption
    return get_equipment_consumption(db, facility_id=facility_id, days=days)


@router.get("/{equipment_id}/analysis")
def equipment_analysis(equipment_id: int, days: int = Query(default=30, ge=1, le=365),
                       db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    eq = db.get(Equipment, equipment_id)
    if eq is None:
        raise HTTPException(status_code=404, detail="Equipment not found")
    meter_ids = [m.id for m in db.execute(
        select(Meter).where(Meter.facility_id == eq.facility_id, Meter.equipment_id == eq.id)
    ).scalars().all()]
    if not meter_ids:
        return {"equipment": EquipmentOut.model_validate(eq).model_dump(), "note": "no meter"}

    from backend.services.data_access import load_facility_series
    series = da.load_equipment_series(db, eq.facility_id, days=days).get(eq.name)
    facility_series = load_facility_series(db, eq.facility_id, days=days)
    if series is None or len(series) == 0:
        return {"equipment": EquipmentOut.model_validate(eq).model_dump(), "note": "no readings"}

    ctx = da.load_context_series(db, eq.facility_id, days=days)
    eq_df = __import__("pandas").DataFrame(index=series.index)
    temp = ctx.get("temperature_c")
    if temp is not None:
        eq_df["temperature_c"] = temp.reindex(series.index).values
    eq_df["occupancy_pct"] = 0.0

    events = anomaly_ml.detect_anomalies(series, eq_df, equipment=eq.name,
                                         operating_start_h=int((eq.schedule_start or "08:00")[:2]),
                                         operating_end_h=int((eq.schedule_end or "18:00")[:2]))
    daily = eff.daily_stats(series)
    status = "OFF"
    latest = float(series.iloc[-1])
    schedule = (eq.schedule_start or "00:00", eq.schedule_end or "23:59")
    current_hour = datetime.now().hour
    if eq.schedule_start and eq.schedule_end:
        sh, eh = int(eq.schedule_start[:2]), int(eq.schedule_end[:2])
        status = "ON" if (sh <= current_hour < eh if sh < eh else (current_hour >= sh or current_hour < eh)) else "OFF"
    elif latest > (float(series.quantile(0.5)) * 0.3 if len(series) else 1):
        status = "ON"

    share = None
    if facility_series is not None and len(facility_series):
        share = round(float(series.sum()) / float(facility_series.sum()) * 100, 1)

    savings_potential = 0.0
    if events:
        top = max(events, key=lambda e: e.observed_energy_kwh - e.expected_energy_kwh)
        savings_potential = round((top.observed_energy_kwh - top.expected_energy_kwh) * 30 / max(1, days) / days * 30, 0)

    return {
        "equipment": EquipmentOut.model_validate(eq).model_dump(),
        "status": status,
        "current_power_kw": round(latest, 1),
        "historical_avg_kw": round(float(series.mean()), 1),
        "efficiency_pct": round(float((daily["load_factor_pct"].mean())), 1) if len(daily) else None,
        "anomalies_detected": len(events),
        "anomalies": [e.to_dict() for e in events[:5]],
        "consumption_today_kwh": round(float(series.iloc[-24:].sum()), 1),
        "consumption_period_kwh": round(float(series.sum()), 1),
        "share_of_facility_pct": share,
        "schedule": {"start": eq.schedule_start, "end": eq.schedule_end},
        "potential_savings_per_month": savings_potential,
        "hourly": [
            {"t": ts.isoformat(), "value": round(float(v), 2)}
            for ts, v in series.iloc[-24 * 7:].items()
        ],
    }
