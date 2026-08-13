"""SQLAlchemy models for WattWise AI.

Entity hierarchy (multi-facility ready):

    Company(optional) -> Facility -> Building -> Floor -> Zone
                                       -> Meter -> EnergyReading
                                       -> Equipment -> EnergyReading (equipment meters)
                                       -> Tariff, OperatingSchedule
                                       -> WeatherReading / OccupancyReading / ProductionReading
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.engine import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


# --------------------------------------------------------------------------- #
# Identity & access
# --------------------------------------------------------------------------- #
class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="analyst")  # admin|manager|analyst|viewer
    facility_id: Mapped[int | None] = mapped_column(ForeignKey("facilities.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    facility: Mapped["Facility | None"] = relationship(back_populates="users")
    chat_sessions: Mapped[list["ChatSession"]] = relationship(back_populates="user")


class Facility(Base, TimestampMixin):
    __tablename__ = "facilities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    facility_type: Mapped[str] = mapped_column(String(64), default="industrial")  # industrial|building|office|commercial
    country: Mapped[str] = mapped_column(String(64), default="India")
    currency: Mapped[str] = mapped_column(String(8), default="₹")
    area_sqm: Mapped[float | None] = mapped_column(Float, nullable=True)
    employees: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operating_start: Mapped[str] = mapped_column(String(5), default="08:00")
    operating_end: Mapped[str] = mapped_column(String(5), default="18:00")
    working_days: Mapped[list] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4])  # Mon-Fri
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)

    users: Mapped[list[User]] = relationship(back_populates="facility")
    buildings: Mapped[list["Building"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    meters: Mapped[list["Meter"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    equipment: Mapped[list["Equipment"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    tariffs: Mapped[list["Tariff"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    schedules: Mapped[list["OperatingSchedule"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    weather: Mapped[list["WeatherReading"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    occupancy: Mapped[list["OccupancyReading"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    production: Mapped[list["ProductionReading"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    anomalies: Mapped[list["Anomaly"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="facility", cascade="all, delete-orphan")


class Building(Base, TimestampMixin):
    __tablename__ = "buildings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    facility: Mapped[Facility] = relationship(back_populates="buildings")
    floors: Mapped[list["Floor"]] = relationship(back_populates="building", cascade="all, delete-orphan")


class Floor(Base, TimestampMixin):
    __tablename__ = "floors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    building: Mapped[Building] = relationship(back_populates="floors")
    zones: Mapped[list["Zone"]] = relationship(back_populates="floor", cascade="all, delete-orphan")


class Zone(Base, TimestampMixin):
    __tablename__ = "zones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("floors.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    floor: Mapped[Floor] = relationship(back_populates="zones")


# --------------------------------------------------------------------------- #
# Metering & time series
# --------------------------------------------------------------------------- #
class Meter(Base, TimestampMixin):
    __tablename__ = "meters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), default="facility")  # facility|equipment|floor|zone
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id"), nullable=True)
    unit: Mapped[str] = mapped_column(String(16), default="kWh")
    is_main: Mapped[bool] = mapped_column(Boolean, default=False)

    facility: Mapped[Facility] = relationship(back_populates="meters")
    readings: Mapped[list["EnergyReading"]] = relationship(back_populates="meter", cascade="all, delete-orphan")


class EnergyReading(Base):
    """One row per meter per timestamp (kWh consumed during the interval).

    `power_kw` is the average power over the interval. Optional electrical
    quality columns are stored when provided (voltage, current, power_factor).
    """
    __tablename__ = "energy_readings"
    __table_args__ = (
        Index("ix_energy_meter_ts", "meter_id", "timestamp"),
        UniqueConstraint("meter_id", "timestamp", name="uq_meter_timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meters.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    voltage: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_a: Mapped[float | None] = mapped_column(Float, nullable=True)
    power_factor: Mapped[float | None] = mapped_column(Float, nullable=True)
    frequency_hz: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="upload")  # upload|demo|api|iot
    is_estimated: Mapped[bool] = mapped_column(Boolean, default=False)

    meter: Mapped[Meter] = relationship(back_populates="readings")


class WeatherReading(Base):
    __tablename__ = "weather_readings"
    __table_args__ = (Index("ix_weather_facility_ts", "facility_id", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    humidity_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    condition: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="csv")  # csv|api|demo|manual

    facility: Mapped[Facility] = relationship(back_populates="weather")


class OccupancyReading(Base):
    __tablename__ = "occupancy_readings"
    __table_args__ = (Index("ix_occupancy_facility_ts", "facility_id", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    occupancy_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    people: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="csv")

    facility: Mapped[Facility] = relationship(back_populates="occupancy")


class ProductionReading(Base):
    __tablename__ = "production_readings"
    __table_args__ = (Index("ix_production_facility_ts", "facility_id", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    production_units: Mapped[float | None] = mapped_column(Float, nullable=True)
    machine_runtime_h: Mapped[float | None] = mapped_column(Float, nullable=True)
    shift: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="csv")

    facility: Mapped[Facility] = relationship(back_populates="production")


# --------------------------------------------------------------------------- #
# Equipment
# --------------------------------------------------------------------------- #
class Equipment(Base, TimestampMixin):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="other")  # hvac|lighting|machinery|compressor|pump|office|other
    equipment_type: Mapped[str] = mapped_column(String(128), default="")
    rated_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    schedule_start: Mapped[str | None] = mapped_column(String(5), nullable=True)
    schedule_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    is_variable_load: Mapped[bool] = mapped_column(Boolean, default=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)

    facility: Mapped[Facility] = relationship(back_populates="equipment")
    meter: Mapped[Meter | None] = relationship(back_populates=None, uselist=False)
    anomalies: Mapped[list["Anomaly"]] = relationship(back_populates="equipment")


# --------------------------------------------------------------------------- #
# Tariff & schedules
# --------------------------------------------------------------------------- #
class Tariff(Base, TimestampMixin):
    """Electricity tariff. `kind`: flat | tou (time of use).

    For TOU, `periods` is a list of
    {"start": "22:00", "end": "06:00", "rate": 5.0, "label": "off-peak"}.
    """
    __tablename__ = "tariffs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    name: Mapped[str] = mapped_column(String(128), default="Default Tariff")
    kind: Mapped[str] = mapped_column(String(16), default="flat")  # flat|tou
    flat_rate: Mapped[float] = mapped_column(Float, default=8.0)
    periods: Mapped[list] = mapped_column(JSON, default=list)
    demand_charge_per_kw: Mapped[float] = mapped_column(Float, default=0.0)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    facility: Mapped[Facility] = relationship(back_populates="tariffs")


class OperatingSchedule(Base, TimestampMixin):
    __tablename__ = "operating_schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    days: Mapped[list] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4])
    start: Mapped[str] = mapped_column(String(5), default="08:00")
    end: Mapped[str] = mapped_column(String(5), default="18:00")
    notes: Mapped[str] = mapped_column(Text, default="")

    facility: Mapped[Facility] = relationship(back_populates="schedules")


# --------------------------------------------------------------------------- #
# Intelligence artefacts
# --------------------------------------------------------------------------- #
class Anomaly(Base, TimestampMixin):
    __tablename__ = "anomalies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id"), nullable=True)
    anomaly_type: Mapped[str] = mapped_column(String(64), nullable=False)
    # sudden_spike | sustained_overconsumption | nighttime_waste | weekend_waste
    # | equipment_anomaly | weather_adjusted_anomaly
    severity: Mapped[str] = mapped_column(String(16), default="medium")  # critical|high|medium|low
    start_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    end_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    observed_energy_kwh: Mapped[float] = mapped_column(Float, default=0.0)
    expected_energy_kwh: Mapped[float] = mapped_column(Float, default=0.0)
    deviation_pct: Mapped[float] = mapped_column(Float, default=0.0)
    description: Mapped[str] = mapped_column(Text, default="")
    probable_causes: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), default="open")  # open|acknowledged|resolved
    meta: Mapped[dict] = mapped_column(JSON, default=dict)

    facility: Mapped[Facility] = relationship(back_populates="anomalies")
    equipment: Mapped[Equipment | None] = relationship(back_populates="anomalies")


class Forecast(Base, TimestampMixin):
    __tablename__ = "forecasts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    horizon: Mapped[str] = mapped_column(String(16), default="hourly")  # hourly|daily
    target_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    predicted_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    lower_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    upper_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_pct: Mapped[float] = mapped_column(Float, default=90.0)
    model: Mapped[str] = mapped_column(String(64), default="seasonal_naive_trend")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class Recommendation(Base, TimestampMixin):
    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="operational")
    # operational|behavioral|automation|maintenance|hvac|lighting|machinery|electrical|long_term
    problem: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    action: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(16), default="medium")  # critical|high|medium|low
    board: Mapped[str] = mapped_column(String(32), default="high_impact")  # critical|high_impact|quick_wins|long_term
    difficulty: Mapped[str] = mapped_column(String(16), default="medium")  # low|medium|high
    est_energy_savings_kwh_day: Mapped[float] = mapped_column(Float, default=0.0)
    est_cost_savings_per_month: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)  # 0..1
    assumptions: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), default="open")  # open|planned|done|dismissed
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class SavingsEstimate(Base, TimestampMixin):
    __tablename__ = "savings_estimates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    scenario: Mapped[dict] = mapped_column(JSON, default=dict)  # input assumptions
    baseline_kwh_day: Mapped[float] = mapped_column(Float, default=0.0)
    optimized_kwh_day: Mapped[float] = mapped_column(Float, default=0.0)
    energy_savings_kwh_day: Mapped[float] = mapped_column(Float, default=0.0)
    cost_savings_per_month: Mapped[float] = mapped_column(Float, default=0.0)
    peak_demand_before_kw: Mapped[float] = mapped_column(Float, default=0.0)
    peak_demand_after_kw: Mapped[float] = mapped_column(Float, default=0.0)
    co2_kg_per_month: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    assumptions: Mapped[list] = mapped_column(JSON, default=list)


class Analysis(Base, TimestampMixin):
    """Snapshot of a full analysis run (pipeline results for a facility)."""
    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    kind: Mapped[str] = mapped_column(String(64), default="full_pipeline")
    status: Mapped[str] = mapped_column(String(32), default="running")  # running|done|failed
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")


# --------------------------------------------------------------------------- #
# Copilot
# --------------------------------------------------------------------------- #
class ChatSession(Base, TimestampMixin):
    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    title: Mapped[str] = mapped_column(String(255), default="New conversation")

    user: Mapped[User] = relationship(back_populates="chat_sessions")
    messages: Mapped[list["ChatMessage"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class ChatMessage(Base, TimestampMixin):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user|assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)  # tools used + results

    session: Mapped[ChatSession] = relationship(back_populates="messages")


# --------------------------------------------------------------------------- #
# Alerts & reports
# --------------------------------------------------------------------------- #
class Alert(Base, TimestampMixin):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="info")  # critical|high|medium|low|info
    channel: Mapped[str] = mapped_column(String(32), default="dashboard")  # dashboard|email|in_app|...
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    read: Mapped[bool] = mapped_column(Boolean, default=False)

    facility: Mapped[Facility] = relationship(back_populates="alerts")


class Report(Base, TimestampMixin):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    period_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    format: Mapped[str] = mapped_column(String(16), default="html")  # html|pdf|csv|xlsx


class FacilitySetting(Base, TimestampMixin):
    """Key/value settings per facility (targets, thresholds, flags)."""
    __tablename__ = "facility_settings"
    __table_args__ = (UniqueConstraint("facility_id", "key", name="uq_facility_setting"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), index=True)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
