"""Seed script — creates the admin user and loads the demo facility with
120 days of realistic data, then runs the full analysis pipeline.

Usage:  python -m backend.seed [--force]
"""
from __future__ import annotations

import argparse
import sys
import time

from backend.database.engine import SessionLocal, init_db
from backend.database.models import User
from backend.utils.security import hash_password


def seed(force: bool = False) -> None:
    init_db()
    db = SessionLocal()
    try:
        from backend.database.models import Facility
        from sqlalchemy import select

        admin = db.execute(select(User).where(User.email == "admin@wattwise.ai")).scalars().first()
        if admin is None:
            admin = User(email="admin@wattwise.ai", name="Facility Manager",
                         password_hash=hash_password("admin123"), role="admin")
            db.add(admin)
            db.flush()
            print("✓ Created admin user: admin@wattwise.ai / admin123")

        from backend.services.demo_loader import DEMO_FACILITY_NAME, create_demo_facility
        existing = db.execute(
            select(Facility).where(Facility.name == DEMO_FACILITY_NAME)
        ).scalars().first()
        if existing is not None and not force:
            print("Demo facility already exists. Use --force to regenerate.")
            db.close()
            return

        t0 = time.monotonic()
        print(f"Generating demo facility ({DEMO_FACILITY_NAME}) …")
        facility = create_demo_facility(db, force=force)
        print(f"✓ Demo data inserted in {time.monotonic() - t0:.1f}s")

        print("Running the full analysis pipeline (anomalies, forecast, recommendations, alerts) …")
        from backend.agents.orchestrator import run_pipeline
        result = run_pipeline(db, facility.id, persist=True)
        sev: dict[str, int] = {}
        for a in result.get("anomalies", []):
            sev[a["severity"]] = sev.get(a["severity"], 0) + 1
        print(f"✓ Pipeline done in {result.get('duration_ms', 0)} ms")
        print(f"  anomalies detected : {len(result.get('anomalies', []))} {sev}")
        print(f"  recommendations  : {len(result.get('recommendations', []))}")
        print(f"  forecast 24h     : {result.get('forecast', {}).get('next_24h_kwh')} kWh")
        print("✓ Demo ready. Login: admin@wattwise.ai / admin123")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed WattWise AI with demo data")
    parser.add_argument("--force", action="store_true", help="Regenerate demo facility")
    args = parser.parse_args()
    seed(force=args.force)
