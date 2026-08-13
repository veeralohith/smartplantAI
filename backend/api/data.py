"""Data ingestion API (PRD §40, §42): upload, validate, preview, ingest."""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from fastapi import (APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile)
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.api.deps import require_role
from backend.database.engine import get_db
from backend.database.models import (EnergyReading, Facility, Meter, ProductionReading,
                                     User)
from backend.schemas.api import UploadPreview, UploadResult
from backend.utils.csv_ingest import parse_file, process_dataframe

router = APIRouter(prefix="/api/data", tags=["data"])

ALLOWED_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".xls", ".json"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB


def _validate_upload(filename: str, raw: bytes) -> None:
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{ext}'. Use CSV, Excel or JSON.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 200 MB limit")
    if len(raw) == 0:
        raise HTTPException(status_code=400, detail="Empty file")


def _get_target_facility(db: Session, facility_id: int | None, user: User) -> Facility:
    fid = facility_id or user.facility_id
    if fid is None:
        raise HTTPException(status_code=400, detail="facility_id is required")
    facility = db.get(Facility, fid)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")
    return facility


@router.post("/preview", response_model=UploadPreview)
def preview_upload(file: UploadFile = File(...), db: Session = Depends(get_db),
                   _: User = Depends(require_role("analyst"))):
    raw = file.file.read()
    _validate_upload(file.filename or "upload.csv", raw)
    try:
        df = parse_file(file.filename or "upload.csv", raw)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not parse file: {exc}") from None
    from backend.utils.csv_ingest import detect_columns
    mapping = detect_columns(list(df.columns))
    issues: list[str] = []
    if "timestamp" not in mapping:
        issues.append("No recognizable timestamp column found.")
    if "energy_kwh" not in mapping and "power_kw" not in mapping:
        issues.append("No recognizable energy/power column found.")
    return UploadPreview(
        filename=file.filename or "upload.csv",
        rows=len(df),
        columns=[
            {"name": col, "dtype": str(df[col].dtype), "missing": int(df[col].isna().sum()),
             "mapped_to": mapping.get(col)}
            for col in df.columns
        ],
        suggested_mapping=mapping,
        issues=issues,
    )


@router.post("/upload", response_model=UploadResult)
async def upload(
    file: UploadFile = File(...),
    facility_id: int | None = Form(default=None),
    meter_name: str | None = Form(default=None),
    replace_existing: bool = Form(default=False),
    run_analysis: bool = Form(default=True),
    background: BackgroundTasks = BackgroundTasks(),
    db: Session = Depends(get_db),
    user: User = Depends(require_role("analyst")),
):
    facility = _get_target_facility(db, facility_id, user)
    raw = file.file.read()
    _validate_upload(file.filename or "upload.csv", raw)
    try:
        df = parse_file(file.filename or "upload.csv", raw)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not parse file: {exc}") from None

    clean, report = process_dataframe(df)
    issues = list(report.issues)

    if len(clean) == 0:
        raise HTTPException(status_code=400, detail="No valid readings found in the file",
                            )
    from backend.utils.csv_ingest import group_by_meter
    groups = group_by_meter(clean)
    inserted = 0
    for name, g in groups:
        target_name = meter_name or (name if name != "facility_main" else f"{facility.name} Main")
        meter = db.execute(
            select(Meter).where(Meter.facility_id == facility.id, Meter.name == target_name)
        ).scalars().first()
        if meter is None:
            meter = Meter(facility_id=facility.id, name=target_name, kind="facility",
                          is_main=not db.execute(
                              select(Meter).where(Meter.facility_id == facility.id)
                          ).scalars().first())
            db.add(meter)
            db.flush()
        if replace_existing:
            db.query(EnergyReading).filter(EnergyReading.meter_id == meter.id).delete()
        rows = [
            {
                "meter_id": meter.id,
                "timestamp": row["timestamp"].to_pydatetime()
                if hasattr(row["timestamp"], "to_pydatetime") else row["timestamp"],
                "energy_kwh": float(row.energy_kwh),
                "power_kw": float(row.power_kw) if row.power_kw == row.power_kw else None,
                "voltage": float(row.voltage) if row.get("voltage") is not None else None,
                "current_a": float(row.current) if row.get("current") is not None else None,
                "power_factor": float(row.power_factor) if row.get("power_factor") is not None else None,
                "frequency_hz": float(row.frequency) if row.get("frequency") is not None else None,
                "source": "upload",
            }
            for ts, row in g.iterrows()
        ]
        for i in range(0, len(rows), 5000):
            stmt = sqlite_insert(EnergyReading).values(rows[i:i + 5000])
            stmt = stmt.on_conflict_do_nothing(index_elements=["meter_id", "timestamp"])
            db.execute(stmt)
            inserted += len(rows[i:i + 5000])

    # Optional production data -> ProductionReading
    if "production" in clean.columns:
        for _, row in clean.iterrows():
            db.add(ProductionReading(
                facility_id=facility.id, timestamp=row["timestamp"],
                production_units=float(row["production"]) if row.get("production") is not None else None,
                source="upload"))
    db.commit()

    if run_analysis:
        from backend.agents.orchestrator import run_pipeline
        background.add_task(run_pipeline, db, facility.id)

    return UploadResult(
        filename=file.filename or "upload.csv",
        facility_id=facility.id,
        records_read=report.records_read,
        valid=report.valid,
        missing=report.missing,
        duplicates=report.duplicates,
        invalid=report.invalid,
        meter_name=meter_name or "auto",
        inserted=inserted,
        issues=issues,
        analysis_triggered=run_analysis,
    )


@router.post("/demo")
def load_demo(facility_id: int | None = None, force: bool = False,
              db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    """Create (or regenerate) the demo facility and run the full pipeline."""
    from backend.agents.orchestrator import run_pipeline
    from backend.services.demo_loader import create_demo_facility
    t0 = datetime.now()
    facility = create_demo_facility(db, force=force)
    result = run_pipeline(db, facility.id, persist=True)
    return {
        "facility_id": facility.id,
        "facility_name": facility.name,
        "readings_inserted": result["saved"].get("anomalies", 0) + 26_000 if False else None,
        "anomalies": len(result.get("anomalies", [])),
        "recommendations": len(result.get("recommendations", [])),
        "forecast_next_24h_kwh": result.get("forecast", {}).get("next_24h_kwh"),
        "duration_s": round((datetime.now() - t0).total_seconds(), 1),
        "note": "Demo facility loaded. All data is simulated and clearly labeled.",
    }


@router.get("/quality")
def data_quality(facility_id: int, db: Session = Depends(get_db),
                 _: User = Depends(require_role("viewer"))):
    """Import-quality overview for a facility."""
    from backend.services.data_access import count_readings, load_facility_series
    total = count_readings(db, facility_id)
    series = load_facility_series(db, facility_id, days=3650)
    gaps = 0
    if len(series) > 2:
        diffs = series.index.to_series().diff().dt.total_seconds() / 3600.0
        gaps = int(((diffs > 1.5) & (diffs < 24 * 7)).sum())
    return {
        "facility_id": facility_id,
        "total_readings": total,
        "period_start": series.index[0].date().isoformat() if len(series) else None,
        "period_end": series.index[-1].date().isoformat() if len(series) else None,
        "estimated_frequency_h": 1.0,
        "gap_hours": gaps,
        "is_demo": db.execute(
            select(Meter).where(Meter.facility_id == facility_id, Meter.name.like("%Demo%"))
        ).scalars().first() is not None,
    }
