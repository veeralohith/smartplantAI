"""Alerts API (PRD §48) + analysis pipeline trigger."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import Alert, Analysis, User
from backend.schemas.api import AlertOut

router = APIRouter(prefix="/api", tags=["alerts"])


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(facility_id: int, unread_only: bool = False, limit: int = 50,
                db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    q = select(Alert).where(Alert.facility_id == facility_id)
    if unread_only:
        q = q.where(Alert.read.is_(False))
    rows = db.execute(q.order_by(Alert.created_at.desc()).limit(limit)).scalars().all()
    return [
        AlertOut(id=a.id, facility_id=a.facility_id, severity=a.severity, channel=a.channel,
                 title=a.title, message=a.message, payload=a.payload or {}, read=a.read,
                 created_at=a.created_at)
        for a in rows
    ]


@router.post("/alerts/{alert_id}/read")
def mark_read(alert_id: int, db: Session = Depends(get_db),
              _: User = Depends(require_role("viewer"))):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.read = True
    db.commit()
    return {"ok": True}


@router.post("/alerts/read-all")
def read_all(facility_id: int, db: Session = Depends(get_db),
             _: User = Depends(require_role("viewer"))):
    rows = db.execute(
        select(Alert).where(Alert.facility_id == facility_id, Alert.read.is_(False))
    ).scalars().all()
    for a in rows:
        a.read = True
    db.commit()
    return {"marked": len(rows)}


# --------------------------------------------------------------------------- #
# Analysis pipeline
# --------------------------------------------------------------------------- #
@router.post("/analysis/run")
def run_analysis(facility_id: int, background: BackgroundTasks = BackgroundTasks(),
                 db: Session = Depends(get_db), _: User = Depends(require_role("manager"))):
    from backend.agents.orchestrator import run_pipeline
    record = Analysis(facility_id=facility_id, kind="full_pipeline", status="running")
    db.add(record)
    db.commit()
    db.refresh(record)
    background.add_task(run_pipeline, db, facility_id)
    return {"analysis_id": record.id, "status": "running", "note": "pipeline running in background"}


@router.get("/analysis/status")
def analysis_status(facility_id: int, db: Session = Depends(get_db),
                    _: User = Depends(require_role("viewer"))):
    rows = db.execute(
        select(Analysis).where(Analysis.facility_id == facility_id)
        .order_by(Analysis.created_at.desc()).limit(10)
    ).scalars().all()
    return [
        {"id": a.id, "kind": a.kind, "status": a.status,
         "summary": a.summary, "error": a.error,
         "created_at": a.created_at.isoformat() if a.created_at else None}
        for a in rows
    ]
