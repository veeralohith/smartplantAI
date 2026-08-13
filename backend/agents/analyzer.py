"""AGENT 2 — Energy Data Analyzer.

Computes consumption KPIs (daily/peak/base/avg/min/max, load factor,
variability) from the actual data. Pure computation — no LLM.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from backend.ml import efficiency as eff


def analyze(series: pd.Series, operating_start: str = "08:00",
            operating_end: str = "18:00", working_days: list[int] | None = None) -> dict[str, Any]:
    if len(series) == 0:
        return {"kpis": [], "daily": [], "note": "no data"}

    daily = eff.daily_stats(series)
    last = daily.iloc[-1]
    prev = daily.iloc[-2] if len(daily) > 1 else last

    def delta(cur: float, old: float) -> float | None:
        if old:
            return round((cur - old) / old * 100, 1)
        return None

    kpis = [
        {"key": "energy_today_kwh", "label": "Daily Energy", "value": round(float(last["energy_kwh"]), 1),
         "unit": "kWh", "change_pct": delta(float(last["energy_kwh"]), float(prev["energy_kwh"])),
         "good_when": "lower"},
        {"key": "peak_demand_kw", "label": "Peak Demand", "value": round(float(last["peak_kw"]), 1),
         "unit": "kW", "change_pct": delta(float(last["peak_kw"]), float(prev["peak_kw"])),
         "good_when": "lower"},
        {"key": "avg_demand_kw", "label": "Average Demand", "value": round(float(last["avg_kw"]), 1),
         "unit": "kW", "change_pct": None, "good_when": "lower"},
        {"key": "min_demand_kw", "label": "Minimum Load", "value": round(float(last["min_kw"]), 1),
         "unit": "kW", "change_pct": None, "good_when": "lower"},
        {"key": "load_factor_pct", "label": "Load Factor", "value": round(float(last["load_factor_pct"]), 1),
         "unit": "%", "change_pct": delta(float(last["load_factor_pct"]), float(prev["load_factor_pct"])),
         "good_when": "higher"},
        {"key": "variability_pct", "label": "Consumption Variability", "value": round(float(last["variability_pct"]), 1),
         "unit": "%", "change_pct": None, "good_when": "lower"},
        {"key": "base_load_kw", "label": "Base Load (min)", "value": round(float(last["min_kw"]), 1),
         "unit": "kW", "change_pct": delta(float(last["min_kw"]), float(prev["min_kw"])),
         "good_when": "lower"},
        {"key": "period_energy_kwh", "label": "Period Energy", "value": round(float(daily["energy_kwh"].sum()), 1),
         "unit": "kWh", "change_pct": None, "good_when": "lower"},
    ]

    return {
        "kpis": kpis,
        "daily": [
            {
                "date": idx.date().isoformat(),
                "energy_kwh": round(float(row["energy_kwh"]), 1),
                "peak_kw": round(float(row["peak_kw"]), 1),
                "avg_kw": round(float(row["avg_kw"]), 1),
                "load_factor_pct": round(float(row["load_factor_pct"]), 1),
            }
            for idx, row in daily.iterrows()
        ],
        "period": f"{series.index[0].date()} → {series.index[-1].date()}",
        "days": len(daily),
    }
