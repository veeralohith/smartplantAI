"""Savings API (PRD §31, §32, §33): deterministic savings + what-if simulator."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import Facility, SavingsEstimate, User
from backend.schemas.api import SavingsRequest, SavingsResult, WhatIfResult, WhatIfScenario
from backend.services import data_access as da
from backend.services import tariff as tariff_svc
from backend.services.savings_engine import calculate_savings

router = APIRouter(prefix="/api/savings", tags=["savings"])


@router.post("/calculate", response_model=SavingsResult)
def calculate(body: SavingsRequest, db: Session = Depends(get_db),
              _: User = Depends(require_role("viewer"))):
    facility = db.get(Facility, body.facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")
    tariff = da.get_tariff_dict(db, facility_id=body.facility_id)
    rate = tariff_svc.rate_at(tariff, __import__("datetime").datetime.now())

    baseline = body.baseline_kwh_day
    if baseline is None:
        series = da.load_facility_series(db, body.facility_id, days=14)
        baseline = float(series.resample("D").sum().mean()) if len(series) else 0.0

    result = calculate_savings(
        baseline_kwh_day=baseline,
        reduction_pct=body.reduction_pct,
        savings_kwh_day=body.savings_kwh_day,
        tariff_rate=rate,
        assumptions=body.assumptions or [
            f"Tariff ₹{rate:.0f}/kWh",
            "Similar operating schedule",
            "Savings are estimates, not guarantees",
        ],
        evidence_quality=0.7,
    )
    return SavingsResult(
        facility_id=body.facility_id, currency=facility.currency,
        baseline_kwh_day=result["baseline_kwh_day"],
        optimized_kwh_day=result["optimized_kwh_day"],
        energy_savings_kwh_day=result["energy_savings_kwh_day"],
        cost_savings_per_day=result["cost_savings_per_day"],
        cost_savings_per_month=result["cost_savings_per_month"],
        cost_savings_per_year=result["cost_savings_per_year"],
        co2_kg_per_month=result["co2_kg_per_month"],
        emissions_factor_kg_per_kwh=result["emissions_factor_kg_per_kwh"],
        confidence=result["confidence"],
        assumptions=result["assumptions"],
    )


@router.post("/what-if", response_model=WhatIfResult)
def what_if(body: WhatIfScenario, db: Session = Depends(get_db),
            _: User = Depends(require_role("viewer"))):
    """Interactive optimization simulator: current vs optimized state.

    Each lever maps to a deterministic consumption component estimated from
    the facility's actual data:
      * HVAC runtime reduction  -> share of HVAC energy in the base period
      * lighting runtime reduction -> share of lighting energy
      * base load reduction     -> non-operating consumption
      * machinery efficiency    -> production-linked consumption
      * load shifting           -> peak demand only (not total energy)
      * power factor            -> ~2% loss reduction when PF < 0.85
    """
    facility = db.get(Facility, body.facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")
    series = da.load_facility_series(db, body.facility_id, days=30)
    if len(series) == 0:
        raise HTTPException(status_code=400, detail="No energy data for this facility")
    eq_series = da.load_equipment_series(db, body.facility_id, days=30)
    tariff = da.get_tariff_dict(db, body.facility_id)
    rate = tariff_svc.rate_at(tariff, __import__("datetime").datetime.now())

    daily = series.resample("D").sum()
    current_kwh_day = float(daily.mean())
    current_cost_day = tariff_svc.cost_of_series(series, tariff) / max(1, len(series) / 24)
    current_peak_kw = float(series.max())

    def share(prefix: str, weight: float = 1.0) -> float:
        total = sum(float(s.sum()) for s in eq_series.values()) or current_kwh_day * 30
        part = sum(float(s.sum()) for name, s in eq_series.items() if name.startswith(prefix))
        return current_kwh_day * (part / total) * weight if total else 0.0

    # Component baselines (kWh/day)
    hvac_kwh = share("HVAC")
    lighting_kwh = share("Lighting")
    machinery_kwh = share(("Machine", "Compressor"))
    base_load_kwh = float(series[(series.index.hour < 7) | (series.index.hour >= 19)].mean()) * 24 * 0.35

    reductions: dict[str, float] = {}
    # HVAC
    if body.hvac_runtime_reduction_pct > 0:
        reductions["HVAC runtime"] = hvac_kwh * body.hvac_runtime_reduction_pct / 100
    if body.lighting_runtime_reduction_pct > 0:
        reductions["Lighting runtime"] = lighting_kwh * body.lighting_runtime_reduction_pct / 100
    if body.base_load_reduction_pct > 0:
        reductions["Base load"] = base_load_kwh * body.base_load_reduction_pct / 100
    if body.machinery_efficiency_pct > 0:
        reductions["Machinery efficiency"] = machinery_kwh * body.machinery_efficiency_pct / 100
    if body.power_factor_improvement_pct > 0:
        reductions["Power factor"] = current_kwh_day * 0.02 * body.power_factor_improvement_pct / 100

    energy_saved = sum(reductions.values())
    optimized_kwh = max(0.0, current_kwh_day - energy_saved)

    # Peak demand: load shifting + HVAC/lighting reductions lower the peak.
    hvac_share_of_peak = min(0.55, hvac_kwh / max(1.0, current_kwh_day))
    lighting_share_of_peak = min(0.2, lighting_kwh / max(1.0, current_kwh_day))
    peak_reduction = current_peak_kw * (
        (body.hvac_runtime_reduction_pct / 100) * hvac_share_of_peak
        + (body.lighting_runtime_reduction_pct / 100) * lighting_share_of_peak
    )
    if body.shift_peak_load_kw > 0:
        peak_reduction = max(peak_reduction, min(body.shift_peak_load_kw, current_peak_kw * 0.25))
    optimized_peak = max(0.0, current_peak_kw - peak_reduction)

    cost_day = rate * optimized_kwh
    result = {
        "current": {
            "energy_kwh_day": round(current_kwh_day, 1),
            "cost_per_day": round(current_cost_day, 0),
            "cost_per_month": round(current_cost_day * 30, 0),
            "peak_kw": round(current_peak_kw, 1),
        },
        "optimized": {
            "energy_kwh_day": round(optimized_kwh, 1),
            "cost_per_day": round(cost_day, 0),
            "cost_per_month": round(cost_day * 30, 0),
            "peak_kw": round(optimized_peak, 1),
        },
        "savings": {
            "energy_kwh_day": round(energy_saved, 1),
            "cost_per_month": round((current_cost_day - cost_day) * 30, 0),
            "peak_kw": round(peak_reduction, 1),
            "reduction_pct": round(energy_saved / current_kwh_day * 100, 1) if current_kwh_day else 0.0,
        },
        "levers": reductions,
    }
    return WhatIfResult(facility_id=body.facility_id, label=body.label,
                        currency=facility.currency, **result)


@router.get("/scenarios")
def saved_scenarios(facility_id: int, db: Session = Depends(get_db),
                    _: User = Depends(require_role("viewer"))):
    rows = db.execute(
        select(SavingsEstimate).where(SavingsEstimate.facility_id == facility_id)
        .order_by(SavingsEstimate.created_at.desc()).limit(50)
    ).scalars().all()
    return [
        {
            "id": r.id, "name": r.name, "scenario": r.scenario,
            "baseline_kwh_day": r.baseline_kwh_day,
            "energy_savings_kwh_day": r.energy_savings_kwh_day,
            "cost_savings_per_month": r.cost_savings_per_month,
            "co2_kg_per_month": r.co2_kg_per_month,
            "confidence": r.confidence,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
