"""Facility, tariff, schedule and settings API."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import Facility, FacilitySetting, OperatingSchedule, Tariff, User
from backend.schemas.api import (
    FacilityCreate,
    FacilityOut,
    FacilityUpdate,
    SettingIn,
    SettingOut,
    TariffIn,
    TariffOut,
)

router = APIRouter(prefix="/api", tags=["facilities"])


def _get_facility(db: Session, facility_id: int) -> Facility:
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")
    return facility


@router.get("/facilities", response_model=list[FacilityOut])
def list_facilities(db: Session = Depends(get_db), _: User = Depends(require_role("viewer"))):
    return db.execute(select(Facility).order_by(Facility.id)).scalars().all()


@router.post("/facilities", response_model=FacilityOut)
def create_facility(body: FacilityCreate, db: Session = Depends(get_db),
                    _: User = Depends(require_role("admin"))):
    facility = Facility(**body.model_dump())
    db.add(facility)
    db.commit()
    db.refresh(facility)
    # Default tariff + schedule
    db.add(Tariff(facility_id=facility.id, name="Default Flat Tariff", kind="flat", flat_rate=8.0))
    db.add(OperatingSchedule(facility_id=facility.id, name="Default operating schedule",
                             days=facility.working_days, start=facility.operating_start,
                             end=facility.operating_end))
    db.commit()
    return facility


@router.get("/facilities/{facility_id}", response_model=FacilityOut)
def get_facility(facility_id: int, db: Session = Depends(get_db),
                 _: User = Depends(require_role("viewer"))):
    return _get_facility(db, facility_id)


@router.put("/facilities/{facility_id}", response_model=FacilityOut)
def update_facility(facility_id: int, body: FacilityUpdate, db: Session = Depends(get_db),
                    _: User = Depends(require_role("admin"))):
    facility = _get_facility(db, facility_id)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(facility, key, value)
    db.commit()
    db.refresh(facility)
    return facility


# --------------------------------------------------------------------------- #
# Tariff
# --------------------------------------------------------------------------- #
@router.get("/facilities/{facility_id}/tariff", response_model=TariffOut)
def get_tariff(facility_id: int, db: Session = Depends(get_db),
               _: User = Depends(require_role("viewer"))):
    _get_facility(db, facility_id)
    tariff = db.execute(
        select(Tariff).where(Tariff.facility_id == facility_id).order_by(Tariff.id.desc())
    ).scalars().first()
    if tariff is None:
        raise HTTPException(status_code=404, detail="No tariff configured")
    return tariff


@router.put("/facilities/{facility_id}/tariff", response_model=TariffOut)
def update_tariff(facility_id: int, body: TariffIn, db: Session = Depends(get_db),
                  _: User = Depends(require_role("admin"))):
    _get_facility(db, facility_id)
    tariff = db.execute(
        select(Tariff).where(Tariff.facility_id == facility_id).order_by(Tariff.id.desc())
    ).scalars().first()
    if tariff is None:
        tariff = Tariff(facility_id=facility_id)
        db.add(tariff)
    tariff.name = body.name
    tariff.kind = body.kind
    tariff.flat_rate = body.flat_rate
    tariff.periods = [p.model_dump() for p in body.periods]
    tariff.demand_charge_per_kw = body.demand_charge_per_kw
    db.commit()
    db.refresh(tariff)
    return tariff


# --------------------------------------------------------------------------- #
# Operating schedules
# --------------------------------------------------------------------------- #
@router.get("/facilities/{facility_id}/schedules")
def get_schedules(facility_id: int, db: Session = Depends(get_db),
                  _: User = Depends(require_role("viewer"))):
    _get_facility(db, facility_id)
    rows = db.execute(
        select(OperatingSchedule).where(OperatingSchedule.facility_id == facility_id)
    ).scalars().all()
    return [
        {"id": s.id, "name": s.name, "equipment_id": s.equipment_id, "days": s.days,
         "start": s.start, "end": s.end, "notes": s.notes} for s in rows
    ]


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
@router.get("/facilities/{facility_id}/settings", response_model=list[SettingOut])
def get_settings(facility_id: int, db: Session = Depends(get_db),
                 _: User = Depends(require_role("viewer"))):
    _get_facility(db, facility_id)
    return db.execute(
        select(FacilitySetting).where(FacilitySetting.facility_id == facility_id)
    ).scalars().all()


@router.put("/facilities/{facility_id}/settings/{key}", response_model=SettingOut)
def upsert_setting(facility_id: int, key: str, body: SettingIn,
                   db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    _get_facility(db, facility_id)
    setting = db.execute(
        select(FacilitySetting).where(FacilitySetting.facility_id == facility_id,
                                      FacilitySetting.key == key)
    ).scalars().first()
    if setting is None:
        setting = FacilitySetting(facility_id=facility_id, key=key, value=body.value)
        db.add(setting)
    else:
        setting.value = body.value
    db.commit()
    db.refresh(setting)
    return setting
