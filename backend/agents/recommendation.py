"""AGENT 14/45 — Recommendation Agent (hybrid engine).

Pipeline: ML/data detects the problem -> rules select candidate actions ->
deterministic savings engine quantifies impact -> LLM (or mock) writes the
explanation.

IMPORTANT: every savings figure is *excess over the measured baseline*,
normalized to a per-day rate — never raw consumption treated as avoidable.
"""
from __future__ import annotations

from typing import Any, Callable

import pandas as pd

from backend.ml.anomaly import build_baseline
from backend.services.savings_engine import annotate_confidence, calculate_savings
from backend.utils.llm import get_llm


class Rec:
    def __init__(self, title: str, category: str, problem: str, action: str,
                 evidence: list[str], priority: str, board: str, difficulty: str,
                 savings: dict, assumptions: list[str]) -> None:
        self.title = title
        self.category = category
        self.problem = problem
        self.action = action
        self.evidence = evidence
        self.priority = priority
        self.board = board
        self.difficulty = difficulty
        self.savings = savings
        self.assumptions = assumptions
        self.confidence = annotate_confidence(
            len(evidence), savings.get("energy_savings_kwh_day", 0) > 0, len(assumptions)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "category": self.category,
            "problem": self.problem,
            "evidence": self.evidence,
            "action": self.action,
            "priority": self.priority,
            "board": self.board,
            "difficulty": self.difficulty,
            "est_energy_savings_kwh_day": round(self.savings.get("energy_savings_kwh_day", 0.0), 1),
            "est_cost_savings_per_month": round(self.savings.get("cost_savings_per_month", 0.0), 0),
            "confidence": self.confidence,
            "assumptions": self.assumptions,
            "savings_detail": self.savings,
        }


def _base_assumptions(tariff_rate: float) -> list[str]:
    return [
        f"Tariff ₹{tariff_rate:.0f}/kWh",
        "Similar operating schedule and occupancy",
        "Savings are estimates, not guarantees",
    ]


def _excess_per_day(series: pd.Series, mask: pd.Series, window_days: int) -> tuple[float, float]:
    """(excess kWh/day above baseline, raw kWh/day) for hours matching `mask`."""
    if series is None or len(series) == 0:
        return 0.0, 0.0
    baseline = build_baseline(series)
    m = mask & series.index.isin(series.index)
    if not m.any():
        return 0.0, 0.0
    raw = float(series[m].sum())
    excess = float((series[m] - baseline[m]).clip(lower=0).sum())
    days = max(1, window_days)
    return excess / days, raw / days


def _demand_savings(excess_kw: float, demand_charge_per_kw: float, assumptions: list[str]) -> dict:
    monthly = excess_kw * demand_charge_per_kw
    return {
        "baseline_kwh_day": 0.0,
        "optimized_kwh_day": 0.0,
        "energy_savings_kwh_day": 0.0,
        "reduction_pct": 0.0,
        "cost_savings_per_day": 0.0,
        "cost_savings_per_month": round(monthly, 0),
        "cost_savings_per_year": round(monthly * 12, 0),
        "co2_kg_per_month": 0.0,
        "emissions_factor_kg_per_kwh": 0.0,
        "confidence": 0.6,
        "assumptions": assumptions,
        "is_estimate": True,
    }


def build_recommendations(context: dict[str, Any]) -> list[Rec]:
    """Generate prioritized recommendations from measured context.

    context keys (all measured, never invented):
      tariff_rate, demand_charge_per_kw, currency, anomalies,
      equipment_series, facility_series, peak, intensity,
      overnight_excess_kwh, overnight_kwh, weekend_waste_kwh,
      weekend_days, power_factor, forecast_total_kwh, forecast_avg_daily_kwh,
      base_load_kw, base_load_baseline_kw, operating_window, window_days
    """
    recs: list[Rec] = []
    tariff_rate = float(context.get("tariff_rate", 8.0))
    demand_charge = float(context.get("demand_charge_per_kw", 0.0))
    assumptions = _base_assumptions(tariff_rate)
    anomalies = context.get("anomalies", [])
    eq_series: dict[str, pd.Series] = context.get("equipment_series", {})
    facility_series = context.get("facility_series")
    window_days = int(context.get("window_days", 90))
    currency = context.get("currency", "₹")

    def baseline_day() -> float:
        if facility_series is not None and len(facility_series):
            return float(facility_series.resample("D").sum().mean())
        return 0.0

    # --- 1. Non-operating-hours waste (excess over baseline) ---
    overnight_excess = float(context.get("overnight_excess_kwh", 0.0))
    overnight_raw = float(context.get("overnight_kwh", 0.0))
    if overnight_excess >= 5:
        excess_day = overnight_excess / max(1, window_days)
        raw_day = overnight_raw / max(1, window_days)
        savings = calculate_savings(
            baseline_kwh_day=baseline_day(),
            savings_kwh_day=excess_day,
            tariff_rate=tariff_rate,
            assumptions=assumptions + [
                f"{overnight_raw:.0f} kWh consumed outside {context.get('operating_window', 'operating hours')} "
                f"over {window_days} days ({raw_day:.0f} kWh/day, of which ~{excess_day:.0f} kWh/day is excess over baseline)",
                "Only the excess over the normal off-hours baseline is counted",
            ],
            evidence_quality=0.8,
        )
        recs.append(Rec(
            title="Eliminate non-operating-hours consumption",
            category="operational",
            problem=f"The facility consumed ~{raw_day:.0f} kWh/day outside operating hours "
                    f"({overnight_raw:.0f} kWh over {window_days} days) — ~{excess_day:.0f} kWh/day of that is excess over the off-hours baseline.",
            action="Identify which equipment runs after hours (compare equipment night profiles), shut it down or add interlocks.",
            evidence=[
                f"{overnight_raw:.0f} kWh outside {context.get('operating_window', '08:00–18:00')} in {window_days} days",
                f"Excess over off-hours baseline: ~{excess_day:.0f} kWh/day",
            ],
            priority="high", board="high_impact", difficulty="low",
            savings=savings, assumptions=savings["assumptions"],
        ))

    # --- 2. Weekend waste (excess over weekend baseline) ---
    weekend_waste = float(context.get("weekend_waste_kwh", 0.0))
    weekend_days = int(context.get("weekend_days", 1))
    if weekend_waste >= 10 and weekend_days > 0:
        per_day = weekend_waste / max(1, weekend_days)
        savings = calculate_savings(
            baseline_kwh_day=per_day, savings_kwh_day=per_day,
            tariff_rate=tariff_rate,
            assumptions=assumptions + [
                f"Weekend excess of {weekend_waste:.0f} kWh over {weekend_days} weekend days",
                "Assumes weekend operation can be prevented without affecting production",
            ],
            evidence_quality=0.75,
        )
        recs.append(Rec(
            title="Prevent weekend operation of HVAC/equipment",
            category="automation",
            problem=f"Weekend consumption exceeded the weekend baseline by ~{per_day:.0f} kWh per weekend day.",
            action="Add time-based automation (timer/PLC/BMS schedule) so HVAC and machines stay off on weekends; allow manual override with approval.",
            evidence=[
                f"Weekend excess: {weekend_waste:.0f} kWh over {weekend_days} weekend day(s)",
                "Weekend baseline is near-zero when nothing is scheduled",
            ],
            priority="high", board="high_impact", difficulty="medium",
            savings=savings, assumptions=savings["assumptions"],
        ))

    # --- 3. HVAC after-hours (excess over HVAC baseline) ---
    hvac_excess_day, hvac_raw_day = 0.0, 0.0
    for name in ("HVAC-01", "HVAC-02"):
        s = eq_series.get(name)
        if s is None:
            continue
        mask = pd.Series([ts.hour >= 19 or ts.hour < 7 for ts in s.index], index=s.index)
        ex, raw = _excess_per_day(s, mask, min(14, window_days))
        hvac_excess_day += ex
        hvac_raw_day += raw
    if hvac_excess_day >= 2:
        savings = calculate_savings(
            baseline_kwh_day=hvac_raw_day * 24 / 14 if False else baseline_day(),
            savings_kwh_day=hvac_excess_day,
            tariff_rate=tariff_rate,
            assumptions=assumptions + [
                f"HVAC excess after 19:00 / before 07:00: ~{hvac_excess_day:.1f} kWh/day "
                f"(raw after-hours use {hvac_raw_day:.1f} kWh/day)",
                "Excess is vs the HVAC's own time-of-day baseline",
            ],
            evidence_quality=0.8,
        )
        recs.append(Rec(
            title="Reduce HVAC operation after 19:00",
            category="hvac",
            problem=f"HVAC consumed ~{hvac_raw_day:.1f} kWh/day after hours, of which ~{hvac_excess_day:.1f} kWh/day is excess over its baseline.",
            action="Shift HVAC off-time to 18:30, raise setpoint 1–2°C in the last hour, use pre-cooling before peak tariff hours.",
            evidence=[f"HVAC after-hours excess: ~{hvac_excess_day:.1f} kWh/day"],
            priority="high", board="quick_wins", difficulty="low",
            savings=savings, assumptions=savings["assumptions"],
        ))

    # --- 4. Peak demand / load shifting ---
    peak = context.get("peak", {})
    if peak.get("excess_pct", 0) > 10:
        excess_kw = float(peak.get("peak_kw", 0)) - float(peak.get("normal_peak_kw", 0))
        shift_assumptions = assumptions + [
            f"Peak {peak.get('peak_kw')} kW exceeds normal peak ({peak.get('normal_peak_kw')} kW) by {peak.get('excess_pct')}%",
            f"Demand charge ₹{demand_charge:.0f}/kW/month" if demand_charge else "No demand charge configured",
            "Load shifting reduces peak (and demand charge), not total energy",
        ]
        if demand_charge > 0:
            savings = _demand_savings(excess_kw, demand_charge, shift_assumptions)
        else:
            savings = calculate_savings(
                baseline_kwh_day=baseline_day(), reduction_pct=0.0,
                tariff_rate=tariff_rate, assumptions=shift_assumptions, evidence_quality=0.6,
            )
        recs.append(Rec(
            title=f"Shift load away from peak hours (reduce peak by ~{excess_kw:.0f} kW)",
            category="machinery",
            problem=f"Peak demand of {peak.get('peak_kw')} kW exceeds the normal peak ({peak.get('normal_peak_kw')} kW) by {peak.get('excess_pct')}%.",
            action="Stagger Machine-A/Machine-B start times, avoid simultaneous high-load starts, run heavy loads during off-peak tariff windows.",
            evidence=[
                f"Peak {peak.get('peak_kw')} kW at {peak.get('peak_window')}",
                f"Excess {excess_kw:.1f} kW vs normal peak",
            ],
            priority="high", board="high_impact", difficulty="medium",
            savings=savings, assumptions=shift_assumptions,
        ))

    # --- 5. Lighting after hours (excess over baseline) ---
    light_s = eq_series.get("Lighting")
    if light_s is not None:
        mask = pd.Series([ts.hour >= 19 or ts.hour < 6 for ts in light_s.index], index=light_s.index)
        ex, raw = _excess_per_day(light_s, mask, min(14, window_days))
        if ex >= 1:
            savings = calculate_savings(
                baseline_kwh_day=baseline_day(), savings_kwh_day=ex * 0.8,
                tariff_rate=tariff_rate,
                assumptions=assumptions + [
                    f"Lighting excess outside 06:00–19:00: ~{ex:.1f} kWh/day",
                    "80% of that is assumed avoidable with controls",
                ],
                evidence_quality=0.7,
            )
            recs.append(Rec(
                title="Add occupancy controls for lighting",
                category="lighting",
                problem=f"Lighting used ~{raw:.1f} kWh/day outside 06:00–19:00, of which ~{ex:.1f} kWh/day is excess.",
                action="Install occupancy sensors / timers in low-traffic areas; replace remaining halogens with LED.",
                evidence=[f"Night-time lighting excess: ~{ex:.1f} kWh/day"],
                priority="medium", board="quick_wins", difficulty="medium",
                savings=savings, assumptions=savings["assumptions"],
            ))

    # --- 6. Machine running overnight (equipment anomaly events) ---
    def machine_night_excess(machine_name: str) -> tuple[float, int]:
        """Excess kWh + affected nights for a machine, read from facility-event
        attribution and standalone equipment events."""
        excess = 0.0
        days: set = set()
        for e in anomalies:
            if e.start_time is None:
                continue
            if e.equipment == machine_name and e.anomaly_type in ("nighttime_waste", "weekend_waste"):
                excess += max(0.0, e.observed_energy_kwh - e.expected_energy_kwh)
                days.add(e.start_time.date())
            for attr in (e.meta.get("equipment_attribution") or []):
                if attr.get("equipment") == machine_name and e.anomaly_type in ("nighttime_waste", "weekend_waste"):
                    excess += max(0.0, float(attr.get("excess_kwh", 0.0)))
                    days.add(e.start_time.date())
        return excess, len(days)

    for name in ("Machine-A", "Machine-B"):
        excess, days = machine_night_excess(name)
        if excess >= 5 and days > 0:
            per_night = excess / days
            savings = calculate_savings(
                baseline_kwh_day=baseline_day(), savings_kwh_day=per_night,
                tariff_rate=tariff_rate,
                assumptions=assumptions + [
                    f"{name} ran outside operating hours on {days} night(s), excess ~{per_night:.0f} kWh per night",
                    "Savings apply on nights when the machine currently runs",
                ],
                evidence_quality=0.85,
            )
            recs.append(Rec(
                title=f"Stop {name} running during non-operating hours",
                category="behavioral",
                problem=f"{name} consumed ~{excess:.0f} kWh outside operating hours across {days} night(s) "
                        f"(~{per_night:.0f} kWh per affected night).",
                action="Enforce end-of-shift shutdown checklist; add an automatic cut-off for this machine.",
                evidence=[f"{name} ran outside schedule on {days} night(s)", f"Excess ~{per_night:.0f} kWh/night"],
                priority="critical", board="critical", difficulty="low",
                savings=savings, assumptions=savings["assumptions"],
            ))

    # --- 7. Machine efficiency degradation (energy intensity) ---
    intensity = context.get("intensity", {})
    for m in intensity.get("metrics", []):
        if m.get("key") == "energy_intensity_kwh_per_unit" and m.get("change_pct", 0) > 8:
            cur, prev = m["value"], m["previous_value"]
            extra_per_day = baseline_day() * (m["change_pct"] / 100) / (1 + m["change_pct"] / 100)
            savings = calculate_savings(
                baseline_kwh_day=baseline_day(),
                savings_kwh_day=extra_per_day,
                tariff_rate=tariff_rate,
                assumptions=assumptions + [
                    f"Energy intensity rose {m['change_pct']:.0f}% ({prev} → {cur} kWh/unit)",
                    f"Estimated avoidable consumption ~{extra_per_day:.1f} kWh/day at current production",
                ],
                evidence_quality=0.7,
            )
            recs.append(Rec(
                title="Inspect machinery for efficiency degradation",
                category="maintenance",
                problem=f"Energy intensity rose {m['change_pct']:.0f}% to {cur} kWh/unit — output per kWh is falling.",
                action="Check Machine-B for wear (compressor seals, friction, calibration); schedule maintenance and re-baseline efficiency.",
                evidence=[
                    f"Intensity {prev} → {cur} kWh/unit",
                    f"≈{extra_per_day:.1f} kWh/day of avoidable consumption",
                ],
                priority="medium", board="long_term", difficulty="high",
                savings=savings, assumptions=savings["assumptions"],
            ))

    # --- 8. Power factor ---
    pf = context.get("power_factor")
    if pf is not None and pf < 0.85:
        savings = calculate_savings(
            baseline_kwh_day=baseline_day(), reduction_pct=2.0,
            tariff_rate=tariff_rate,
            assumptions=assumptions + [
                f"Power factor {pf:.2f}; improving to 0.95 reduces losses ~2%",
                "KVAh penalties not included in the estimate",
            ],
            evidence_quality=0.5,
        )
        recs.append(Rec(
            title="Improve power factor (capacitor bank)",
            category="electrical",
            problem=f"Power factor is {pf:.2f}, below the 0.85–0.95 healthy range — reactive losses and possible penalties.",
            action="Inspect capacitor bank / add correction; verify with a qualified electrician before any change.",
            evidence=[f"Measured power factor {pf:.2f}"],
            priority="medium", board="long_term", difficulty="high",
            savings=savings, assumptions=savings["assumptions"],
        ))

    # --- 9. Base load reduction ---
    base_load_delta = context.get("base_load_delta_pct")
    if base_load_delta and base_load_delta > 20:
        base_kw = float(context.get("base_load_kw", 0.0) or 0.0)
        baseline_kw = float(context.get("base_load_baseline_kw", 0.0) or 0.0)
        excess_kwh_day = max(0.0, (base_kw - baseline_kw) * 24)
        savings = calculate_savings(
            baseline_kwh_day=baseline_day(),
            savings_kwh_day=excess_kwh_day * 0.5,
            tariff_rate=tariff_rate,
            assumptions=assumptions + [
                f"Base load is {base_load_delta:.0f}% above baseline ({baseline_kw:.1f} → {base_kw:.1f} kW)",
                "50% of the excess base load is assumed avoidable standby waste",
            ],
            evidence_quality=0.65,
        )
        recs.append(Rec(
            title="Cut elevated standby/base load",
            category="behavioral",
            problem=f"Base load is {base_load_delta:.0f}% above its normal level — equipment may be idling in standby.",
            action="Audit standby equipment at night; power off idle compressors/pumps and surplus units.",
            evidence=[f"Base load {base_kw:.1f} kW vs {baseline_kw:.1f} kW baseline"],
            priority="medium", board="quick_wins", difficulty="low",
            savings=savings, assumptions=savings["assumptions"],
        ))

    # --- 10. Forecast-based pre-emptive action ---
    if context.get("forecast_total_kwh") and context.get("forecast_avg_daily_kwh"):
        f_total = float(context["forecast_total_kwh"])
        f_avg = float(context["forecast_avg_daily_kwh"])
        if f_avg and f_total / 30 > f_avg * 1.1:
            savings = calculate_savings(
                baseline_kwh_day=f_avg, reduction_pct=8.0, tariff_rate=tariff_rate,
                assumptions=assumptions + [
                    "Forecast suggests the next month will run >10% above recent average",
                    "8% reduction target via schedule tuning",
                ],
                evidence_quality=0.5,
            )
            recs.append(Rec(
                title="Prepare for above-average forecasted demand",
                category="operational",
                problem=f"Forecast for the next 30 days is {f_total / 30 / f_avg * 100:.0f}% of the recent daily average.",
                action="Pre-emptively tune HVAC setpoints, pre-cool before peak tariff hours and defer non-critical loads.",
                evidence=[f"30-day forecast {f_total:.0f} kWh vs recent average {f_avg:.0f} kWh/day"],
                priority="medium", board="high_impact", difficulty="medium",
                savings=savings, assumptions=savings["assumptions"],
            ))

    # --- Rank & order ---
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    recs.sort(key=lambda r: (order.get(r.priority, 4), -r.savings.get("cost_savings_per_month", 0.0)))
    return recs


def explain(recommendation: Rec) -> str:
    """LLM (or mock) writes the user-facing explanation from the measured facts."""
    llm = get_llm()
    payload = {
        "_template": (
            "**{title}** ({category}, priority {priority})\n\n"
            "Problem: {problem}\n\nEvidence:\n{evidence}\n\nAction: {action}\n\n"
            "Estimated savings: {kwh} kWh/day (~{cost} per month) — estimate.\n"
            "Confidence: {confidence:.0%}\nAssumptions: {assumptions}"
        ),
        "title": recommendation.title,
        "category": recommendation.category,
        "priority": recommendation.priority,
        "problem": recommendation.problem,
        "evidence": "\n".join(f"• {e}" for e in recommendation.evidence),
        "action": recommendation.action,
        "kwh": recommendation.savings.get("energy_savings_kwh_day", 0.0),
        "cost": recommendation.savings.get("cost_savings_per_month", 0.0),
        "confidence": recommendation.confidence,
        "assumptions": "; ".join(recommendation.assumptions),
    }
    return llm.complete([
        {"role": "system", "content": "You are the WattWise recommendation agent. "
                                      "Explain this recommendation using only the supplied facts and numbers."},
        {"role": "user", "content": "Explain the recommendation.", "payload": payload},
    ]).strip()
