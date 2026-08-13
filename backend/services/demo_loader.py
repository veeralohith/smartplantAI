"""Reusable demo-facility loader (used by seed.py and the API)."""
from __future__ import annotations

import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import (EnergyReading, Equipment, Facility, Meter,
                                     OccupancyReading, OperatingSchedule,
                                     ProductionReading, Tariff, User,
                                     WeatherReading)
from backend.utils.demo_data import EQUIPMENT_SPECS, build_demo_frames

DEMO_FACILITY_NAME = "Apex Manufacturing (Demo)"


def create_demo_facility(db: Session, force: bool = False) -> Facility:
    """Create (or regenerate) the demo facility with equipment, tariff,
    schedules and ~120 days of realistic data. Returns the facility."""
    facility = db.execute(
        select(Facility).where(Facility.name == DEMO_FACILITY_NAME)
    ).scalars().first()
    if facility is not None and not force:
        return facility
    if facility is not None:
        for model in (WeatherReading, OccupancyReading, ProductionReading,
                      Meter, Equipment, Tariff, OperatingSchedule):
            if hasattr(model, "facility_id"):
                db.execute(model.__table__.delete().where(model.facility_id == facility.id))
        meter_ids = db.execute(
            select(Meter.id).where(Meter.facility_id == facility.id)
        ).scalars().all()
        if meter_ids:
            db.execute(EnergyReading.__table__.delete().where(EnergyReading.meter_id.in_(meter_ids)))
        db.delete(facility)
        db.flush()

    facility = Facility(
        name=DEMO_FACILITY_NAME,
        facility_type="industrial",
        country="India",
        currency="₹",
        area_sqm=4200.0,
        employees=86,
        operating_start="08:00",
        operating_end="18:00",
        working_days=[0, 1, 2, 3, 4],
        meta={"demo": True, "description": "Medium-sized manufacturing facility with HVAC, compressors, pumps and CNC machinery."},
    )
    db.add(facility)
    db.flush()

    admin = db.execute(select(User).where(User.email == "admin@wattwise.ai")).scalars().first()
    if admin:
        admin.facility_id = facility.id

    for name, category, etype, rated, s_start, s_end in EQUIPMENT_SPECS:
        eq = Equipment(facility_id=facility.id, name=name, category=category,
                       equipment_type=etype, rated_power_kw=rated,
                       schedule_start=s_start, schedule_end=s_end)
        db.add(eq)
        db.flush()
        db.add(Meter(facility_id=facility.id, name=f"{name} Meter", kind="equipment",
                     equipment_id=eq.id, unit="kWh"))
    main_meter = Meter(facility_id=facility.id, name="Facility Main Meter (Demo)",
                       kind="facility", is_main=True, unit="kWh")
    db.add(main_meter)
    db.flush()

    db.add(Tariff(
        facility_id=facility.id, name="TOU Tariff (Demo)", kind="tou",
        periods=[
            {"start": "22:00", "end": "06:00", "rate": 5.0, "label": "Off-peak"},
            {"start": "06:00", "end": "09:00", "rate": 8.0, "label": "Normal"},
            {"start": "09:00", "end": "18:00", "rate": 8.0, "label": "Normal"},
            {"start": "18:00", "end": "22:00", "rate": 12.0, "label": "Peak"},
        ],
        demand_charge_per_kw=320.0,
    ))
    db.add(OperatingSchedule(facility_id=facility.id, name="Facility production",
                             days=[0, 1, 2, 3, 4], start="08:00", end="18:00",
                             notes="Mon–Fri production window; Saturday half-day."))
    for name, _c, _t, _r, s_start, s_end in EQUIPMENT_SPECS:
        db.add(OperatingSchedule(facility_id=facility.id, name=f"{name} schedule",
                                 days=[0, 1, 2, 3, 4], start=s_start, end=s_end))
    db.commit()

    frames = build_demo_frames(days=settings.DEMO_DAYS)
    db.bulk_save_objects([WeatherReading(**dict(
        facility_id=facility.id, timestamp=row["timestamp"].to_pydatetime(),
        temperature_c=row["temperature_c"], humidity_pct=row["humidity_pct"],
        condition=row["condition"], source="demo"))
        for _, row in frames["weather"].iterrows()])
    db.bulk_save_objects([OccupancyReading(**dict(
        facility_id=facility.id, timestamp=row["timestamp"].to_pydatetime(),
        occupancy_pct=row["occupancy_pct"], source="demo"))
        for _, row in frames["occupancy"].iterrows()])
    db.bulk_save_objects([ProductionReading(**dict(
        facility_id=facility.id, timestamp=row["timestamp"].to_pydatetime(),
        production_units=row["production_units"], machine_runtime_h=row["machine_runtime_h"],
        source="demo"))
        for _, row in frames["production"].iterrows()])

    main_rows = [dict(
        meter_id=main_meter.id, timestamp=row["timestamp"].to_pydatetime(),
        energy_kwh=float(row["energy_kwh"]), power_kw=float(row["power_kw"]),
        voltage=float(row["voltage"]) if row.get("voltage") == row.get("voltage") else None,
        current_a=float(row["current_a"]) if row.get("current_a") == row.get("current_a") else None,
        power_factor=float(row["power_factor"]) if row.get("power_factor") == row.get("power_factor") else None,
        frequency_hz=float(row["frequency_hz"]) if row.get("frequency_hz") == row.get("frequency_hz") else None,
        source="demo", is_estimated=False)
        for _, row in frames["facility"].iterrows()]
    db.bulk_save_objects([EnergyReading(**r) for r in main_rows])

    meters = {m.name: m for m in db.execute(
        select(Meter).where(Meter.facility_id == facility.id, Meter.kind == "equipment")
    ).scalars().all()}
    for eq_name, frame in frames["equipment"].items():
        meter = meters.get(f"{eq_name} Meter")
        if meter is None:
            continue
        rows = [dict(
            meter_id=meter.id, timestamp=row["timestamp"].to_pydatetime(),
            energy_kwh=float(row["energy_kwh"]), power_kw=float(row["power_kw"]),
            source="demo", is_estimated=False)
            for _, row in frame.iterrows()]
        db.bulk_save_objects([EnergyReading(**r) for r in rows])
    db.commit()
    return facility
