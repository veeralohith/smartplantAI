"""Deterministic savings estimation engine (PRD §16, §17).

The LLM never invents savings: every figure here is computed from
baseline energy, the reduction assumption, the configured tariff and the
emissions factor. All assumptions and confidence are returned with the result.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from backend.config import settings


def calculate_savings(
    baseline_kwh_day: float,
    reduction_pct: float | None = None,
    savings_kwh_day: float | None = None,
    tariff_rate: float = 8.0,
    emissions_factor: float | None = None,
    assumptions: list[str] | None = None,
    evidence_quality: float = 0.7,
) -> dict[str, Any]:
    """Compute savings from a baseline and either a % reduction or absolute kWh.

    Returns the full result object including energy, cost (day/month/year),
    CO2, confidence and assumptions. Pure math — no randomness.
    """
    assumptions = list(assumptions or [])
    baseline = max(0.0, float(baseline_kwh_day))

    if savings_kwh_day is not None:
        saved = float(np.clip(savings_kwh_day, 0, baseline))
        reduction = (saved / baseline * 100) if baseline else 0.0
    elif reduction_pct is not None:
        reduction = float(np.clip(reduction_pct, 0, 100))
        saved = baseline * reduction / 100.0
    else:
        reduction, saved = 0.0, 0.0

    optimized = baseline - saved
    rate = max(0.0, float(tariff_rate))
    per_day = saved * rate
    per_month = per_day * 30
    per_year = per_day * 365

    factor = emissions_factor if emissions_factor is not None else settings.EMISSIONS_FACTOR_KG_PER_KWH
    co2_month = saved * 30 * factor

    # Confidence: combination of evidence quality and assumption coverage.
    confidence = round(float(np.clip(0.35 + 0.45 * evidence_quality
                                     + 0.1 * (0.5 if assumptions else 0.0), 0.1, 0.95)), 2)

    return {
        "baseline_kwh_day": round(baseline, 1),
        "optimized_kwh_day": round(optimized, 1),
        "energy_savings_kwh_day": round(saved, 1),
        "reduction_pct": round(reduction, 1),
        "cost_savings_per_day": round(per_day, 0),
        "cost_savings_per_month": round(per_month, 0),
        "cost_savings_per_year": round(per_year, 0),
        "co2_kg_per_month": round(co2_month, 1),
        "emissions_factor_kg_per_kwh": factor,
        "confidence": confidence,
        "assumptions": assumptions,
        "is_estimate": True,
    }


def annotate_confidence(evidence_count: int, has_quantified: bool, n_assumptions: int) -> float:
    """Small helper for recommendation confidence scoring."""
    score = 0.3
    score += min(0.3, 0.06 * evidence_count)
    score += 0.25 if has_quantified else 0.0
    score += min(0.15, 0.05 * n_assumptions)
    return round(float(np.clip(score, 0.1, 0.95)), 2)
