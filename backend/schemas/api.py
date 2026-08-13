"""Pydantic schemas — API contracts for WattWise AI."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    role: str
    facility_id: int | None = None


class AuthResponse(BaseModel):
    token: str
    user: UserOut


# --------------------------------------------------------------------------- #
# Facility
# --------------------------------------------------------------------------- #
class FacilityCreate(BaseModel):
    name: str
    facility_type: str = "industrial"
    country: str = "India"
    currency: str = "₹"
    area_sqm: float | None = None
    employees: int | None = None
    operating_start: str = "08:00"
    operating_end: str = "18:00"
    working_days: list[int] = [0, 1, 2, 3, 4]


class FacilityUpdate(BaseModel):
    name: str | None = None
    facility_type: str | None = None
    area_sqm: float | None = None
    employees: int | None = None
    operating_start: str | None = None
    operating_end: str | None = None
    working_days: list[int] | None = None


class FacilityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    facility_type: str
    country: str
    currency: str
    area_sqm: float | None = None
    employees: int | None = None
    operating_start: str
    operating_end: str
    working_days: list[int]
    meta: dict[str, Any] = {}


# --------------------------------------------------------------------------- #
# Tariff
# --------------------------------------------------------------------------- #
class TariffPeriod(BaseModel):
    start: str
    end: str
    rate: float
    label: str = ""


class TariffIn(BaseModel):
    name: str = "Default Tariff"
    kind: Literal["flat", "tou"] = "flat"
    flat_rate: float = 8.0
    periods: list[TariffPeriod] = []
    demand_charge_per_kw: float = 0.0


class TariffOut(TariffIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int


# --------------------------------------------------------------------------- #
# Equipment
# --------------------------------------------------------------------------- #
class EquipmentIn(BaseModel):
    name: str
    category: str = "other"
    equipment_type: str = ""
    rated_power_kw: float | None = None
    schedule_start: str | None = None
    schedule_end: str | None = None
    is_variable_load: bool = True


class EquipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    name: str
    category: str
    equipment_type: str
    rated_power_kw: float | None = None
    schedule_start: str | None = None
    schedule_end: str | None = None
    is_variable_load: bool


# --------------------------------------------------------------------------- #
# Energy analytics
# --------------------------------------------------------------------------- #
class KpiOut(BaseModel):
    label: str
    value: float | None = None
    unit: str = ""
    change_pct: float | None = None  # vs previous comparable period
    good_when: str = "neutral"  # lower|higher|neutral


class SummaryOut(BaseModel):
    facility_id: int
    facility_name: str
    currency: str
    period_start: datetime | None = None
    period_end: datetime | None = None
    data_points: int = 0
    kpis: list[KpiOut]
    is_demo_data: bool = False
    data_quality: dict[str, Any] = {}


class SeriesPoint(BaseModel):
    t: datetime
    value: float | None = None
    baseline: float | None = None
    forecast: float | None = None


class HeatmapCell(BaseModel):
    day: str  # ISO date
    hour: int
    value: float


class PeakInfo(BaseModel):
    peak_kw: float
    peak_time: datetime | None = None
    peak_window: str = ""
    normal_peak_kw: float | None = None
    excess_pct: float | None = None
    peak_cost: float | None = None
    duration_h: float | None = None
    top_contributors: list[dict[str, Any]] = []


class LoadProfilePoint(BaseModel):
    hour: int
    avg_kw: float
    peak_kw: float
    baseline_kw: float
    is_operating: bool
    is_peak_period: bool = False
    is_anomalous: bool = False


class BaseLoadOut(BaseModel):
    non_operating_energy_kwh: float
    non_operating_hours: float
    avoidable_monthly_cost: float
    currency: str
    tariff_used: float
    is_estimate: bool = True


class DayAnalysis(BaseModel):
    date: str
    energy_kwh: float
    peak_kw: float
    cost: float
    vs_expected_pct: float
    status: str = "normal"


# --------------------------------------------------------------------------- #
# Anomalies
# --------------------------------------------------------------------------- #
class AnomalyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    equipment_id: int | None = None
    equipment_name: str | None = None
    anomaly_type: str
    severity: str
    start_time: datetime | None = None
    end_time: datetime | None = None
    observed_energy_kwh: float = 0.0
    expected_energy_kwh: float = 0.0
    deviation_pct: float = 0.0
    description: str = ""
    probable_causes: list[str] = []
    status: str = "open"


class AnomalyCounts(BaseModel):
    critical: int
    high: int
    medium: int
    low: int
    total: int


# --------------------------------------------------------------------------- #
# Forecast
# --------------------------------------------------------------------------- #
class ForecastPoint(BaseModel):
    t: datetime
    predicted_kwh: float
    lower_kwh: float
    upper_kwh: float
    confidence_pct: float = 90.0


class ForecastOut(BaseModel):
    facility_id: int
    horizon: str
    points: list[ForecastPoint]
    total_predicted_kwh: float = 0.0
    peak_kw: float | None = None
    peak_time: datetime | None = None
    expected_cost: float | None = None
    vs_recent_pct: float | None = None
    model: str = ""
    note: str = ""


# --------------------------------------------------------------------------- #
# Recommendations
# --------------------------------------------------------------------------- #
class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    equipment_id: int | None = None
    equipment_name: str | None = None
    title: str
    category: str
    problem: str
    evidence: list[str]
    action: str
    priority: str
    board: str
    difficulty: str
    est_energy_savings_kwh_day: float
    est_cost_savings_per_month: float
    confidence: float
    assumptions: list[str]
    status: str


class SavingsRequest(BaseModel):
    facility_id: int
    baseline_kwh_day: float | None = None
    savings_kwh_day: float | None = None
    reduction_pct: float | None = None
    assumptions: list[str] = []


class SavingsResult(BaseModel):
    facility_id: int
    currency: str
    baseline_kwh_day: float
    optimized_kwh_day: float
    energy_savings_kwh_day: float
    cost_savings_per_day: float
    cost_savings_per_month: float
    cost_savings_per_year: float
    co2_kg_per_month: float
    emissions_factor_kg_per_kwh: float
    confidence: float
    assumptions: list[str]
    is_estimate: bool = True


# --------------------------------------------------------------------------- #
# What-if
# --------------------------------------------------------------------------- #
class WhatIfScenario(BaseModel):
    facility_id: int
    hvac_runtime_reduction_pct: float = 0.0
    lighting_runtime_reduction_pct: float = 0.0
    shift_peak_load_kw: float = 0.0
    power_factor_improvement_pct: float = 0.0
    base_load_reduction_pct: float = 0.0
    machinery_efficiency_pct: float = 0.0
    label: str = "Custom scenario"


class WhatIfResult(BaseModel):
    facility_id: int
    label: str
    currency: str
    current: dict[str, float]
    optimized: dict[str, float]
    savings: dict[str, float]


# --------------------------------------------------------------------------- #
# Copilot
# --------------------------------------------------------------------------- #
class ChatRequest(BaseModel):
    message: str
    session_id: int | None = None
    facility_id: int | None = None


class ChatToolCall(BaseModel):
    tool: str
    args: dict[str, Any] = {}
    result: Any = None
    duration_ms: int = 0


class ChatOut(BaseModel):
    session_id: int
    reply: str
    tool_calls: list[ChatToolCall] = []
    provider: str = "mock"
    is_simulated: bool = True
    sources: list[str] = []


# --------------------------------------------------------------------------- #
# Data import
# --------------------------------------------------------------------------- #
class ColumnInfo(BaseModel):
    name: str
    dtype: str
    missing: int
    mapped_to: str | None = None


class UploadPreview(BaseModel):
    filename: str
    rows: int
    columns: list[ColumnInfo]
    suggested_mapping: dict[str, str]
    issues: list[str]
    is_estimate: bool = False


class UploadResult(BaseModel):
    filename: str
    facility_id: int
    records_read: int
    valid: int
    missing: int
    duplicates: int
    invalid: int
    meter_name: str
    inserted: int
    issues: list[str]
    analysis_triggered: bool = False


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #
class ReportRequest(BaseModel):
    facility_id: int
    period_days: int = 30
    title: str = "Energy Efficiency Report"


class ReportOut(BaseModel):
    id: int
    title: str
    period_start: datetime | None = None
    period_end: datetime | None = None
    content: dict[str, Any]
    format: str
    generated_at: datetime


# --------------------------------------------------------------------------- #
# Alerts & settings
# --------------------------------------------------------------------------- #
class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    severity: str
    channel: str
    title: str
    message: str
    payload: dict[str, Any]
    read: bool
    created_at: datetime


class SettingIn(BaseModel):
    key: str
    value: dict[str, Any]


class SettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    key: str
    value: dict[str, Any]
