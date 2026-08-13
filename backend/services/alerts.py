"""Alert service (PRD §48).

Channels are pluggable: `dashboard`, `in_app` and `email` are registered;
adding a channel means implementing a `Channel` with a `send()` method and
registering it in CHANNELS. Email is a clean stub (logs + stores) unless an
SMTP configuration is added — it never blocks the pipeline.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy.orm import Session

from backend.database.models import Alert, Facility

logger = logging.getLogger("wattwise.alerts")


class Channel(Protocol):
    name: str

    def send(self, db: Session, alert: Alert) -> None: ...


class DashboardChannel:
    """Alerts are already persisted in the DB; dashboard reads them live."""

    name = "dashboard"

    def send(self, db: Session, alert: Alert) -> None:  # noqa: ARG002
        return None


class InAppChannel:
    """Same storage; marks the alert for the notification bell."""

    name = "in_app"

    def send(self, db: Session, alert: Alert) -> None:  # noqa: ARG002
        return None


class EmailChannel:
    """Stub: records that an email would be sent. Wire SMTP here later."""

    name = "email"

    def send(self, db: Session, alert: Alert) -> None:  # noqa: ARG002
        logger.info("Email channel stub: would send alert #%s (%s)", alert.id, alert.title)


CHANNELS: dict[str, Channel] = {
    "dashboard": DashboardChannel(),
    "in_app": InAppChannel(),
    "email": EmailChannel(),
}


def dispatch(
    db: Session,
    facility_id: int,
    severity: str,
    title: str,
    message: str,
    payload: dict[str, Any] | None = None,
    channels: list[str] | None = None,
) -> Alert | None:
    facility = db.get(Facility, facility_id)
    if facility is None:
        return None
    alert = Alert(
        facility_id=facility_id,
        severity=severity,
        title=title,
        message=message,
        payload=payload or {},
        channel=channels[0] if channels else "dashboard",
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    for ch_name in (channels or ["dashboard", "in_app"]):
        channel = CHANNELS.get(ch_name)
        if channel:
            try:
                channel.send(db, alert)
            except Exception:  # noqa: BLE001 — alerts must never crash pipeline
                logger.exception("Alert channel %s failed", ch_name)
    return alert
