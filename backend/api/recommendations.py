"""Recommendations API (PRD §30)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import Recommendation, User
from backend.schemas.api import RecommendationOut

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])

BOARD_ORDER = {"critical": 0, "high_impact": 1, "quick_wins": 2, "long_term": 3}


def _to_out(r: Recommendation) -> RecommendationOut:
    meta = r.meta if isinstance(r.meta, dict) else {}
    return RecommendationOut(
        id=r.id, facility_id=r.facility_id, equipment_id=r.equipment_id,
        title=r.title, category=r.category, problem=r.problem,
        evidence=r.evidence or [], action=r.action, priority=r.priority,
        board=r.board or "high_impact", difficulty=r.difficulty,
        est_energy_savings_kwh_day=r.est_energy_savings_kwh_day,
        est_cost_savings_per_month=r.est_cost_savings_per_month,
        confidence=r.confidence, assumptions=r.assumptions or [], status=r.status,
        equipment_name=meta.get("equipment_name"),
    )


@router.get("", response_model=list[RecommendationOut])
def list_recommendations(facility_id: int, board: str | None = None,
                         status: str | None = None,
                         db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    q = select(Recommendation).where(Recommendation.facility_id == facility_id)
    if board:
        q = q.where(Recommendation.board == board)
    if status:
        q = q.where(Recommendation.status == status)
    rows = db.execute(q).scalars().all()
    rows = sorted(rows, key=lambda r: (BOARD_ORDER.get(r.board, 9), -r.est_cost_savings_per_month))
    return [_to_out(r) for r in rows]


@router.post("/{rec_id}/status", response_model=RecommendationOut)
def set_status(rec_id: int, status: str, db: Session = Depends(get_db),
               _: User = Depends(require_role("analyst"))):
    rec = db.get(Recommendation, rec_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    if status not in {"open", "planned", "done", "dismissed"}:
        raise HTTPException(status_code=400, detail="Invalid status")
    rec.status = status
    db.commit()
    db.refresh(rec)
    return _to_out(rec)
