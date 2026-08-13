"""Realistic demo-data generator for WattWise AI.

Creates ~120 days of hourly readings for a medium manufacturing facility with
weather, occupancy and production correlation, plus deliberately embedded
anomaly scenarios (PRD §51–52):

  S1  High HVAC usage during hot weather (heatwave weeks).
  S2  Machine-A left running during non-operating hours (2 nights).
  S3  Weekend energy waste (HVAC-01 running on Sundays).
  S4  Unexpected peak demand (simultaneous machines + HVAC on a hot day).
  S5  Low occupancy but high consumption (holiday with HVAC left on).
  S6  Increasing energy intensity per production unit (Machine-B degrading).

Data is generated with a fixed seed so it is reproducible; the time axis ends
at the most recent complete hour.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

RNG_SEED = 20260813

# Populated by build_demo_frames: offsets (days before `end`) that are Sundays
# where HVAC-01 is left running (weekend-waste scenario).
SUNDAY_WASTE_OFFSETS: list[int] = []

EQUIPMENT_SPECS = [
    # name, category, type, rated_kw, schedule (start,end)
    ("HVAC-01", "hvac", "Air Handling Unit", 25.0, "07:00", "19:00"),
    ("HVAC-02", "hvac", "VRF / Split System", 15.0, "07:00", "19:00"),
    ("Compressor-01", "compressor", "Air Compressor", 22.0, "08:00", "18:00"),
    ("Pump-01", "pump", "Process Pump", 11.0, "08:00", "18:00"),
    ("Machine-A", "machinery", "CNC Machine", 20.0, "08:00", "18:00"),
    ("Machine-B", "machinery", "Injection Molding Machine", 18.0, "08:00", "18:00"),
    ("Lighting", "lighting", "Factory Lighting", 12.0, "06:30", "19:00"),
    ("Office Equipment", "office", "Office Load", 8.0, "08:30", "18:30"),
]


def _is_holiday(d: datetime, holiday_days_ago: list[int], end: datetime) -> bool:
    # Date-based comparison so holidays align with calendar days regardless of hour.
    return (end.date() - d.date()).days in holiday_days_ago


def _hourly_occupancy(d: datetime, end: datetime, rng: np.random.Generator) -> float:
    """Occupancy factor 0..1 for a given hour."""
    h = d.hour
    dow = d.weekday()
    days_ago = (end.date() - d.date()).days
    if _is_holiday(d, HOLIDAY_DAYS_AGO, end):
        return round(float(rng.normal(0.05, 0.02)), 3)
    if dow == 6:
        return round(float(rng.normal(0.08, 0.03)), 3)
    if dow == 5:
        if 8 <= h < 13:
            return round(float(rng.normal(0.3, 0.05)), 3)
        return round(float(rng.normal(0.08, 0.03)), 3)
    # Weekday
    if 8 <= h < 18:
        profile = [0.55, 0.8, 0.92, 0.95, 0.95, 0.75, 0.9, 0.95, 0.85, 0.6][h - 8]
        return round(float(max(0.05, profile * rng.normal(1.0, 0.06))), 3)
    if 7 <= h < 8 or 18 <= h < 19:
        return round(float(rng.normal(0.2, 0.05)), 3)
    return round(float(rng.normal(0.03, 0.015)), 3)


# Weekday holidays (days before `end`) — Thu, Fri, Thu so low-occupancy days
# fall on working days where the waste is visible.
HOLIDAY_DAYS_AGO = [7, 48, 84]


def _hourly_production(d: datetime, end: datetime, rng: np.random.Generator) -> float:
    """Production factor 0..1 (fraction of max throughput) for an hour."""
    h = d.hour
    dow = d.weekday()
    if _is_holiday(d, HOLIDAY_DAYS_AGO, end):
        return 0.0
    if dow == 6:
        return 0.0
    if dow == 5:
        if 8 <= h < 13:
            return round(float(rng.normal(0.35, 0.06)), 3)
        return 0.0
    if 8 <= h < 18:
        profile = [0.5, 0.8, 0.92, 0.97, 0.9, 0.62, 0.88, 0.95, 0.8, 0.55][h - 8]
        return round(float(max(0.0, profile * rng.normal(1.0, 0.07))), 3)
    return 0.0


def _temperature(d: datetime, end: datetime, rng: np.random.Generator) -> float:
    """Outdoor temperature (C) with season, diurnal cycle, noise and heatwaves."""
    h = d.hour
    days_ago = (end.date() - d.date()).days
    season = math.sin(2 * math.pi * (days_ago - 40) / 365.0)  # warm -> cooler trend
    diurnal = 4.6 * math.sin(2 * math.pi * (h - 9.5) / 24.0)
    base = 29.0 + 3.2 * season + diurnal
    # Heatwaves: days 8-14 and 33-39 ago
    boost = 0.0
    for start, peak in ((8, 6.0), (33, 7.5)):
        off = days_ago - start
        if 0 <= off < 7:
            boost = max(boost, peak * math.sin(math.pi * min(off + 0.5, 7) / 7.4))
    if days_ago in (3, 4):  # mild warm spell so "yesterday" is elevated
        boost += 2.5
    return round(float(base + boost + rng.normal(0, 1.1)), 2)


def _humidity(temp_c: float, rng: np.random.Generator) -> float:
    return round(float(np.clip(64.0 - 0.45 * (temp_c - 28.0) + rng.normal(0, 7), 38, 92)), 1)


def _weather_condition(temp_c: float, humidity: float, rng: np.random.Generator) -> str:
    r = rng.random()
    if r < 0.08:
        return "rainy"
    if temp_c >= 34:
        return "hot"
    if temp_c <= 24:
        return "cool"
    return "clear"


def _equipment_power(
    name: str,
    d: datetime,
    end: datetime,
    occ: float,
    prod: float,
    temp_c: float,
    rng: np.random.Generator,
) -> float:
    """Instantaneous power (kW) for one equipment at hour `d`."""
    h = d.hour
    dow = d.weekday()
    days_ago = (end.date() - d.date()).days
    base_noise = lambda s: float(rng.normal(1.0, s))  # noqa: E731

    if name == "Lighting":
        if 6 <= h < 19:
            return round(1.2 + 7.2 * occ * base_noise(0.04), 2)
        return round(1.3 + 0.4 * rng.random(), 2)

    if name == "Office Equipment":
        if 8 <= h < 19 and dow < 6 and not _is_holiday(d, HOLIDAY_DAYS_AGO, end):
            return round(0.8 + 4.2 * occ * base_noise(0.05), 2)
        return round(0.6 + 0.3 * rng.random(), 2)

    if name in ("HVAC-01", "HVAC-02"):
        cooling = max(0.0, temp_c - 21.0)
        factor = (cooling / 14.0) ** 1.15
        scheduled = (7 <= h < 19) and dow < 6 and not _is_holiday(d, HOLIDAY_DAYS_AGO, end)
        heatwave = any(8 <= days_ago <= 14 or 33 <= days_ago <= 39 for _ in [0])
        # S3: weekend waste — HVAC-01 runs on some Sundays (computed from the
        # actual calendar so the offsets always land on a Sunday).
        weekend_waste = name == "HVAC-01" and dow == 6 and days_ago in SUNDAY_WASTE_OFFSETS
        # Heatwave: extended runtime until 22:00 only on the hottest evenings
        extended = days_ago in (10, 11, 12, 35, 36, 37) and (19 <= h < 22) and dow < 6
        # S5: holiday (5 days ago) with HVAC left on
        holiday_waste = name == "HVAC-01" and _is_holiday(d, [HOLIDAY_DAYS_AGO[0]], end) and 8 <= h < 18
        on = scheduled or weekend_waste or extended or holiday_waste
        if not on:
            standby = 0.5 if name == "HVAC-01" else 0.3
            return round(standby + 0.2 * rng.random(), 2)
        if name == "HVAC-01":
            p = 1.4 + 10.5 * factor * max(0.35, occ) * base_noise(0.05)
            if heatwave:
                p *= 1.12
        else:
            p = 0.8 + 5.8 * factor * max(0.35, occ) * base_noise(0.05)
            if heatwave:
                p *= 1.15
        if weekend_waste:
            p *= 0.85  # reduced setpoint on weekend
        return round(float(p), 2)

    if name == "Compressor-01":
        if prod > 0:
            return round(3.5 + 8.5 * prod * base_noise(0.06), 2)
        return round(1.1 + 0.3 * rng.random(), 2)

    if name == "Pump-01":
        if prod > 0:
            return round(1.0 + 4.2 * prod * base_noise(0.05), 2)
        return round(0.9 + 0.2 * rng.random(), 2)

    if name == "Machine-A":
        # S2: left running overnight on 2 nights (days 21 and 20 ago)
        overnight_run = (days_ago in (21, 20)) and (0 <= h < 6) and (dow in (0, 1, 2, 3, 4))
        if overnight_run:
            return round(9.0 + 1.2 * rng.random(), 2)
        if prod > 0:
            return round(1.8 + 12.5 * prod * base_noise(0.05), 2)
        return round(1.6 + 0.4 * rng.random(), 2)

    if name == "Machine-B":
        # S6: degrading efficiency over the last 30 days (+15% power at same output)
        degradation = 0.0
        if days_ago < 30:
            degradation = 0.15 * (1 - days_ago / 30.0)
        if prod > 0:
            return round(1.5 + (10.5 * prod) * (1 + degradation) * base_noise(0.05), 2)
        return round(1.4 + 0.3 * rng.random(), 2)

    return round(float(rng.normal(2.0, 0.5)), 2)


def build_demo_frames(
    end: datetime | None = None, days: int = 120, seed: int = RNG_SEED
) -> dict[str, pd.DataFrame]:
    """Build all demo DataFrames. `end` defaults to the most recent full hour."""
    if end is None:
        end = datetime.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    global SUNDAY_WASTE_OFFSETS
    sundays = [i for i in range(days) if (end - timedelta(days=i)).weekday() == 6]
    # Pick the 1st, 3rd and 5th most recent Sundays for weekend-waste events.
    SUNDAY_WASTE_OFFSETS = sorted([sundays[0], sundays[2], sundays[4]]) if len(sundays) >= 5 else sundays[:3]
    rng = np.random.default_rng(seed)

    n_hours = days * 24
    start = end - timedelta(hours=n_hours - 1)
    index = pd.date_range(start=start, end=end, freq="h")

    temps = pd.Series([_temperature(d.to_pydatetime(), end, rng) for d in index], index=index)
    hums = pd.Series([_humidity(t, rng) for t in temps], index=index)
    conds = pd.Series([_weather_condition(t, h, rng) for t, h in zip(temps, hums)], index=index)
    occs = pd.Series([_hourly_occupancy(d.to_pydatetime(), end, rng) for d in index], index=index)
    prods = pd.Series([_hourly_production(d.to_pydatetime(), end, rng) for d in index], index=index)

    weather = pd.DataFrame(
        {
            "timestamp": index,
            "temperature_c": temps,
            "humidity_pct": hums,
            "condition": conds,
        }
    )
    occupancy = pd.DataFrame({"timestamp": index, "occupancy_pct": occs * 100.0})
    production = pd.DataFrame(
        {
            "timestamp": index,
            "production_units": (prods * rng.normal(132, 9, size=n_hours)).round(0),
            "machine_runtime_h": prods.round(3),
        }
    )

    equipment_frames: dict[str, pd.DataFrame] = {}
    for name, _cat, _typ, _rated, _s, _e in EQUIPMENT_SPECS:
        powers = pd.Series(
            [
                _equipment_power(name, d.to_pydatetime(), end, o, p, t, rng)
                for d, o, p, t in zip(index, occs, prods, temps)
            ],
            index=index,
        )
        equipment_frames[name] = pd.DataFrame(
            {
                "timestamp": index,
                "power_kw": powers.round(2),
                "energy_kwh": powers.round(2),  # 1h interval
            }
        )

    # Facility meter = sum of equipment + base load + line losses (~2%).
    facility_power = pd.Series(3.2, index=index)  # constant base load
    for frame in equipment_frames.values():
        facility_power = facility_power + frame["power_kw"]
    facility_power = (facility_power * 1.02).round(2)
    facility = pd.DataFrame(
        {
            "timestamp": index,
            "power_kw": facility_power,
            "energy_kwh": facility_power,
        }
    )
    # Add mild electrical-quality noise for the live panel.
    facility["voltage"] = pd.Series(rng.normal(415, 3.0, size=n_hours), index=index).round(1)
    facility["current_a"] = (facility_power / (1.732 * 415 * 0.9) * 1000).round(1)
    facility["power_factor"] = pd.Series(np.clip(rng.normal(0.9, 0.03), 0.78, 0.98), index=index).round(3)
    facility["frequency_hz"] = pd.Series(rng.normal(50.0, 0.05, size=n_hours), index=index).round(2)

    return {
        "weather": weather,
        "occupancy": occupancy,
        "production": production,
        "equipment": equipment_frames,
        "facility": facility,
    }
