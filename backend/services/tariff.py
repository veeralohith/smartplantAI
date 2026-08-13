"""Tariff engine (PRD §34): flat and time-of-use tariffs."""
from __future__ import annotations

from datetime import datetime, time as dtime

import pandas as pd


def rate_at(tariff: dict, ts: datetime) -> float:
    """Rate (₹/kWh) at a given timestamp."""
    if tariff.get("kind") == "tou" and tariff.get("periods"):
        t = ts.time()
        for period in tariff["periods"]:
            start = dtime.fromisoformat(period["start"])
            end = dtime.fromisoformat(period["end"])
            if start <= end:
                if start <= t < end:
                    return float(period["rate"])
            else:  # overnight window
                if t >= start or t < end:
                    return float(period["rate"])
    return float(tariff.get("flat_rate", 0.0))


def cost_of_series(series: pd.Series, tariff: dict) -> float:
    """Total cost of an hourly energy series under the tariff."""
    if len(series) == 0:
        return 0.0
    costs = [rate_at(tariff, ts) * float(v) for ts, v in series.items() if v == v]
    return float(sum(costs))


def expensive_periods(series: pd.Series, tariff: dict, top_n: int = 4) -> list[dict]:
    """Hours where spend is highest, to surface TOU opportunities."""
    rows = []
    for ts, v in series.items():
        if v != v:
            continue
        rows.append({
            "hour": ts.hour,
            "dow": ts.weekday(),
            "rate": rate_at(tariff, ts),
            "energy_kwh": round(float(v), 2),
            "cost": round(rate_at(tariff, ts) * float(v), 2),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return []
    grouped = df.groupby(["dow", "hour"]).agg(
        energy_kwh=("energy_kwh", "sum"), cost=("cost", "sum"), rate=("rate", "mean")
    ).reset_index().sort_values("cost", ascending=False)
    out = []
    for _, r in grouped.head(top_n).iterrows():
        out.append({
            "dow": int(r["dow"]),
            "hour": int(r["hour"]),
            "energy_kwh": round(float(r["energy_kwh"]), 1),
            "cost": round(float(r["cost"]), 0),
            "rate": round(float(r["rate"]), 2),
        })
    return out
