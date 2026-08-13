"""Anomaly Center API (PRD §27)."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import Anomaly, User
from backend.schemas.api import AnomalyCounts, AnomalyOut

router = APIRouter(prefix="/api/anomalies", tags=["anomalies"])

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _to_out(a: Anomaly) -> AnomalyOut:
    meta = a.meta if isinstance(a.meta, dict) else {}
    return AnomalyOut(
        id=a.id, facility_id=a.facility_id, equipment_id=a.equipment_id,
        equipment_name=meta.get("equipment_name"),
        anomaly_type=a.anomaly_type, severity=a.severity,
        start_time=a.start_time, end_time=a.end_time,
        observed_energy_kwh=a.observed_energy_kwh,
        expected_energy_kwh=a.expected_energy_kwh,
        deviation_pct=a.deviation_pct, description=a.description,
        probable_causes=a.probable_causes or [], status=a.status,
    )


@router.get("", response_model=list[AnomalyOut])
def list_anomalies(facility_id: int, days: int = Query(default=30, ge=1, le=365),
                   severity: str | None = None, status: str | None = None,
                   db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    since = datetime.now() - timedelta(days=days)
    q = select(Anomaly).where(Anomaly.facility_id == facility_id, Anomaly.start_time >= since)
    if severity:
        q = q.where(Anomaly.severity == severity)
    if status:
        q = q.where(Anomaly.status == status)
    rows = db.execute(q).scalars().all()
    rows = sorted(rows, key=lambda a: (SEVERITY_ORDER.get(a.severity, 9), -a.deviation_pct))
    return [_to_out(a) for a in rows]


@router.get("/counts", response_model=AnomalyCounts)
def counts(facility_id: int, days: int = Query(default=30, ge=1, le=365),
           db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    since = datetime.now() - timedelta(days=days)
    rows = db.execute(
        select(Anomaly).where(Anomaly.facility_id == facility_id, Anomaly.start_time >= since)
    ).scalars().all()
    c = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for a in rows:
        if a.severity in c:
            c[a.severity] += 1
    return AnomalyCounts(**c, total=len(rows))


@router.get("/{anomaly_id}", response_model=AnomalyOut)
def get_anomaly(anomaly_id: int, db: Session = Depends(get_db),
                _: User = Depends(require_role("viewer"))):
    anomaly = db.get(Anomaly, anomaly_id)
    if anomaly is None:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    return _to_out(anomaly)


@router.post("/{anomaly_id}/status", response_model=AnomalyOut)
def set_status(anomaly_id: int, status: str,
               db: Session = Depends(get_db), _: User = Depends(require_role("analyst"))):
    anomaly = db.get(Anomaly, anomaly_id)
    if anomaly is None:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    if status not in {"open", "acknowledged", "resolved"}:
        raise HTTPException(status_code=400, detail="Invalid status")
    anomaly.status = status
    db.commit()
    db.refresh(anomaly)
    return _to_out(anomaly)
