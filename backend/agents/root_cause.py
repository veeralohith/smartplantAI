"""AGENT 11 — Root Cause Analysis Agent.

Determines *probable* causes of abnormal consumption from evidence:

  observed fact   -> what the data shows (measured)
  probable cause  -> ranked hypotheses with supporting evidence

The agent never claims certainty: every hypothesis carries evidence and a
confidence score. Rules rank the evidence; the LLM (or mock) writes the
explanation using only the supplied facts.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from backend.agents.base import Insight
from backend.utils.llm import get_llm

CAUSE_RULES = {
    "hvac": {
        "label": "HVAC operation",
        "check": lambda ctx: ctx.get("hvac_delta_pct") is not None and ctx["hvac_delta_pct"] > 15,
        "weight": 3,
    },
    "weather": {
        "label": "Elevated outdoor temperature",
        "check": lambda ctx: ctx.get("temp_delta_c") is not None and ctx["temp_delta_c"] > 2.0,
        "weight": 2,
    },
    "lighting": {
        "label": "Lighting operating outside schedule",
        "check": lambda ctx: ctx.get("lighting_delta_pct") is not None and ctx["lighting_delta_pct"] > 15,
        "weight": 2,
    },
    "machinery": {
        "label": "Machinery running outside operating hours",
        "check": lambda ctx: ctx.get("machinery_overnight_kwh", 0) > 10,
        "weight": 3,
    },
    "production": {
        "label": "Increased production activity",
        "check": lambda ctx: ctx.get("production_delta_pct") is not None and ctx["production_delta_pct"] > 10,
        "weight": 2,
    },
    "occupancy": {
        "label": "Higher occupancy than expected",
        "check": lambda ctx: ctx.get("occupancy_delta_pct") is not None and ctx["occupancy_delta_pct"] > 15,
        "weight": 1,
    },
    "low_occupancy": {
        "label": "Low occupancy with high consumption",
        "check": lambda ctx: ctx.get("occupancy_delta_pct") is not None and ctx["occupancy_delta_pct"] < -30,
        "weight": 2,
    },
    "schedule": {
        "label": "Extended working hours / schedule violation",
        "check": lambda ctx: ctx.get("schedule_violation_hours", 0) > 1,
        "weight": 3,
    },
    "base_load": {
        "label": "Elevated base load (standby equipment)",
        "check": lambda ctx: ctx.get("base_load_delta_pct") is not None and ctx["base_load_delta_pct"] > 20,
        "weight": 2,
    },
    "power_factor": {
        "label": "Poor power factor",
        "check": lambda ctx: ctx.get("power_factor") is not None and ctx["power_factor"] < 0.82,
        "weight": 1,
    },
}


def analyze(
    anomaly: dict[str, Any],
    context: dict[str, Any],
) -> Insight:
    """context contains measured deltas for the anomaly window, e.g.
    hvac_delta_pct, temp_delta_c, machinery_overnight_kwh, ..."""
    evidence: list[str] = []
    causes: list[tuple[str, int, str]] = []  # (label, weight, evidence)

    for key, rule in CAUSE_RULES.items():
        if rule["check"](context):
            ev = _evidence_text(key, context)
            causes.append((rule["label"], rule["weight"], ev))

    # Observed fact from the anomaly itself.
    observed = (
        f"Observed: energy consumption was {anomaly.get('deviation_pct', 0):.0f}% above expected "
        f"({anomaly.get('observed_energy_kwh', 0):.0f} kWh vs {anomaly.get('expected_energy_kwh', 0):.0f} kWh expected) "
        f"from {anomaly.get('start_time')} to {anomaly.get('end_time')}."
    )
    evidence.append(observed)

    causes.sort(key=lambda c: -c[1])
    top = causes[:3]
    probable = [f"{label} (evidence: {ev})" for label, _w, ev in top]
    confidence = min(0.95, 0.35 + 0.18 * len(top))

    finding = (
        f"{top[0][0]} is the most likely contributor" if top
        else "No single cause is strongly supported by the available evidence."
    )

    # LLM explanation (or mock) — grounded strictly in the evidence strings.
    llm = get_llm()
    payload = {
        "_template": "{finding}\n\nEvidence:\n{evidence}\n\nProbable causes (ranked):\n{causes}",
        "finding": observed,
        "evidence": "\n".join(f"• {e}" for e in evidence),
        "causes": "\n".join(f"{i+1}. {c}" for i, c in enumerate(probable)) or "• none strongly supported",
    }
    explanation = llm.complete([
        {"role": "system", "content": (
            "You are the Root Cause Agent. State the observed fact, then list probable "
            "causes ranked by evidence. Never claim certainty. Use only the provided facts.")},
        {"role": "user", "content": "Explain the root cause for this anomaly.",
         "payload": payload},
    ]).strip()

    return Insight(
        finding=finding,
        evidence=evidence,
        severity=anomaly.get("severity", "medium"),
        probable_causes=probable,
        recommended_actions=[],
        confidence=confidence,
        assumptions=["Causes are hypotheses ranked from measured data, not confirmed diagnoses."],
        category="root_cause",
        meta={"explanation": explanation, "anomaly_id": anomaly.get("id")},
    )


def _evidence_text(key: str, ctx: dict[str, Any]) -> str:
    if key == "hvac":
        return f"HVAC consumption increased {ctx['hvac_delta_pct']:.0f}% during the window"
    if key == "weather":
        return f"outdoor temperature was {ctx['temp_delta_c']:+.1f}°C vs the same-period average"
    if key == "lighting":
        return f"lighting consumption increased {ctx['lighting_delta_pct']:.0f}%"
    if key == "machinery":
        return f"machinery consumed {ctx['machinery_overnight_kwh']:.0f} kWh outside operating hours"
    if key == "production":
        return f"production output was {ctx['production_delta_pct']:+.0f}% vs baseline"
    if key == "occupancy":
        return f"occupancy was {ctx['occupancy_delta_pct']:+.0f}% vs baseline"
    if key == "low_occupancy":
        return f"occupancy was only {ctx['occupancy_delta_pct']:+.0f}% vs baseline while consumption was elevated — waste despite low occupancy"
    if key == "schedule":
        return f"equipment ran {ctx['schedule_violation_hours']:.0f}h beyond schedule"
    if key == "base_load":
        return f"base load increased {ctx['base_load_delta_pct']:.0f}%"
    if key == "power_factor":
        return f"power factor was {ctx['power_factor']:.2f} (below 0.82)"
    return ""
