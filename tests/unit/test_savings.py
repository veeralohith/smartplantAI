"""Deterministic savings engine tests."""
import pytest

from backend.services.savings_engine import calculate_savings
from backend.agents.base import Insight, validate_insight_dict


def test_basic_calculation():
    r = calculate_savings(baseline_kwh_day=500, reduction_pct=12, tariff_rate=8)
    assert r["energy_savings_kwh_day"] == pytest.approx(60.0)
    assert r["optimized_kwh_day"] == pytest.approx(440.0)
    assert r["cost_savings_per_day"] == pytest.approx(480.0)
    assert r["cost_savings_per_month"] == pytest.approx(14400.0)
    assert r["cost_savings_per_year"] == pytest.approx(175200.0)
    assert r["is_estimate"] is True


def test_absolute_savings_clamped():
    r = calculate_savings(baseline_kwh_day=100, savings_kwh_day=500, tariff_rate=8)
    assert r["energy_savings_kwh_day"] == 100.0
    assert r["optimized_kwh_day"] == 0.0


def test_co2():
    r = calculate_savings(baseline_kwh_day=500, savings_kwh_day=500, emissions_factor=0.7)
    assert r["co2_kg_per_month"] == pytest.approx(500 * 30 * 0.7)
    assert r["emissions_factor_kg_per_kwh"] == 0.7


def test_confidence_bounds():
    r = calculate_savings(baseline_kwh_day=100, savings_kwh_day=10, evidence_quality=0.0)
    assert 0.0 < r["confidence"] <= 0.95
    r2 = calculate_savings(baseline_kwh_day=100, savings_kwh_day=10, evidence_quality=1.0,
                           assumptions=["a", "b"])
    assert r2["confidence"] >= r["confidence"]


def test_zero_inputs():
    r = calculate_savings(baseline_kwh_day=0, reduction_pct=10)
    assert r["energy_savings_kwh_day"] == 0.0
    assert r["cost_savings_per_month"] == 0.0


def test_negative_reduction_clamped():
    r = calculate_savings(baseline_kwh_day=100, reduction_pct=-5)
    assert r["energy_savings_kwh_day"] == 0.0


def test_insight_schema_validation():
    good = {
        "finding": "Consumption is 42% above baseline for 3 hours.",
        "evidence": ["42% deviation"],
        "severity": "critical",
        "probable_causes": ["HVAC"],
        "recommended_actions": ["Reduce runtime"],
        "estimated_energy_savings_kwh": 24.0,
        "estimated_cost_savings": 192.0,
        "confidence": 0.8,
        "assumptions": ["tariff ₹8/kWh"],
    }
    assert validate_insight_dict(good) == []
    bad = {**good, "confidence": 1.5, "severity": "bogus",
           "estimated_cost_savings": -5, "assumptions": []}
    problems = validate_insight_dict(bad)
    assert len(problems) >= 3


def test_insight_dataclass():
    i = Insight(finding="test finding here", severity="high", confidence=0.5,
                estimated_cost_savings=10, assumptions=["x"])
    assert i.validate() == []
