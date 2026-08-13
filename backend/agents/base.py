"""Standard insight format + schema validation (PRD §46)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Insight:
    """Every major AI insight follows this structure and is validated."""
    finding: str
    evidence: list[str] = field(default_factory=list)
    severity: str = "info"  # critical|high|medium|low|info
    probable_causes: list[str] = field(default_factory=list)
    recommended_actions: list[str] = field(default_factory=list)
    estimated_energy_savings_kwh: float = 0.0
    estimated_cost_savings: float = 0.0
    confidence: float = 0.5
    assumptions: list[str] = field(default_factory=list)
    category: str = "insight"
    meta: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        """Schema validation: returns list of problems (empty = valid)."""
        problems = []
        if not self.finding or len(str(self.finding)) < 8:
            problems.append("finding is empty or too short")
        if not 0.0 <= self.confidence <= 1.0:
            problems.append("confidence must be in [0, 1]")
        if self.estimated_energy_savings_kwh < 0:
            problems.append("energy savings cannot be negative")
        if self.estimated_cost_savings < 0:
            problems.append("cost savings cannot be negative")
        if self.severity not in {"critical", "high", "medium", "low", "info"}:
            problems.append(f"invalid severity: {self.severity}")
        if self.estimated_cost_savings > 0 and not self.assumptions:
            problems.append("cost savings present without assumptions")
        if self.estimated_energy_savings_kwh > 0 and not self.assumptions:
            problems.append("energy savings present without assumptions")
        return problems

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding": self.finding,
            "evidence": self.evidence,
            "severity": self.severity,
            "probable_causes": self.probable_causes,
            "recommended_actions": self.recommended_actions,
            "estimated_energy_savings_kwh": round(self.estimated_energy_savings_kwh, 1),
            "estimated_cost_savings": round(self.estimated_cost_savings, 0),
            "confidence": self.confidence,
            "assumptions": self.assumptions,
            "category": self.category,
            "meta": self.meta,
        }


def validate_insight_dict(data: dict[str, Any]) -> list[str]:
    """Validate a raw dict against the AI response schema."""
    insight = Insight(
        finding=str(data.get("finding", "")),
        evidence=list(data.get("evidence", [])),
        severity=str(data.get("severity", "info")),
        probable_causes=list(data.get("probable_causes", [])),
        recommended_actions=list(data.get("recommended_actions", [])),
        estimated_energy_savings_kwh=float(data.get("estimated_energy_savings_kwh", 0) or 0),
        estimated_cost_savings=float(data.get("estimated_cost_savings", 0) or 0),
        confidence=float(data.get("confidence", 0.5) or 0.5),
        assumptions=list(data.get("assumptions", [])),
    )
    return insight.validate()
