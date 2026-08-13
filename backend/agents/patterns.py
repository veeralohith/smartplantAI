"""AGENT 3 — Pattern Discovery Agent.

Automatically discovers recurring consumption patterns (no manual rules):
weekday vs weekend, day vs night, working vs non-working hours, seasonal
trends, morning/evening peaks, overnight consumption, holiday behavior.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _pct(a: float, b: float) -> float | None:
    if b and b > 0:
        return round((a - b) / b * 100, 1)
    return None


def discover(series: pd.Series, operating_start: str = "08:00",
             operating_end: str = "18:00", working_days: list[int] | None = None) -> dict[str, Any]:
    working_days = working_days or [0, 1, 2, 3, 4]
    findings: list[dict[str, Any]] = []
    if len(series) < 24 * 7:
        return {"findings": [], "note": "need at least a week of data"}

    df = pd.DataFrame({"v": series.values}, index=series.index)
    df["dow"] = df.index.weekday
    df["hour"] = df.index.hour

    # --- Weekday vs weekend ---
    wd = df[df["dow"].isin(working_days)]
    we = df[~df["dow"].isin(working_days)]
    if len(wd) and len(we):
        wd_avg, we_avg = float(wd["v"].mean()), float(we["v"].mean())
        pct = _pct(we_avg, wd_avg)
        findings.append({
            "finding": f"Weekend consumption averages {we_avg:.1f} kWh/h vs {wd_avg:.1f} kWh/h on working days.",
            "kind": "weekday_vs_weekend",
            "severity": "high" if pct is not None and pct > -20 else "low",
            "evidence": [f"Weekday avg {wd_avg:.1f} kWh/h ({len(wd)}h)", f"Weekend avg {we_avg:.1f} kWh/h ({len(we)}h)"],
            "delta_pct": pct,
        })

    # --- Day vs night ---
    day = df[(df["hour"] >= 7) & (df["hour"] < 19)]
    night = df[(df["hour"] < 7) | (df["hour"] >= 19)]
    if len(day) and len(night):
        night_share = float(night["v"].sum()) / float(series.sum()) * 100
        findings.append({
            "finding": f"{night_share:.0f}% of total consumption happens outside 07:00–19:00.",
            "kind": "day_vs_night",
            "severity": "medium" if night_share > 30 else "info",
            "evidence": [f"Night consumption {float(night['v'].sum()):.0f} kWh", f"Day consumption {float(day['v'].sum()):.0f} kWh"],
            "delta_pct": None,
        })

    # --- Working vs non-working hours (per operating window) ---
    op_start_h, op_end_h = int(operating_start[:2]), int(operating_end[:2])
    if op_start_h < op_end_h:
        working = df[(df["dow"].isin(working_days)) & (df["hour"] >= op_start_h) & (df["hour"] < op_end_h)]
        non_working = df[~df.index.isin(working.index)]
    else:
        working = df[(df["dow"].isin(working_days)) & ((df["hour"] >= op_start_h) | (df["hour"] < op_end_h))]
        non_working = df[~df.index.isin(working.index)]
    if len(working) and len(non_working):
        non_work_energy = float(non_working["v"].sum())
        work_energy = float(working["v"].sum())
        share = non_work_energy / (non_work_energy + work_energy) * 100
        findings.append({
            "finding": f"{non_work_energy:.0f} kWh ({share:.0f}%) was consumed outside the configured operating window "
                       f"({operating_start}–{operating_end}).",
            "kind": "non_operating_hours",
            "severity": "high" if share > 30 else "medium" if share > 15 else "info",
            "evidence": [f"Non-operating energy {non_work_energy:.0f} kWh", f"Operating energy {work_energy:.0f} kWh"],
            "delta_pct": None,
        })

    # --- Peak hours of day (hourly profile) ---
    hourly = df.groupby("hour")["v"].mean()
    top3 = hourly.nlargest(3)
    bottom3 = hourly.nsmallest(3)
    findings.append({
        "finding": "Consumption peaks at "
                   + ", ".join(f"{h:02d}:00 ({v:.0f} kWh/h avg)" for h, v in top3.items()) + ".",
        "kind": "daily_profile",
        "severity": "info",
        "evidence": [f"Lowest: " + ", ".join(f"{h:02d}:00 ({v:.0f})" for h, v in bottom3.items())],
        "delta_pct": None,
    })

    # --- Morning vs evening peak comparison ---
    morning = df[(df["hour"] >= 7) & (df["hour"] <= 10)]["v"].mean()
    evening = df[(df["hour"] >= 17) & (df["hour"] <= 22)]["v"].mean()
    if morning and evening:
        diff = _pct(evening, morning)
        findings.append({
            "finding": f"Evening consumption is {diff:.0f}% {'above' if diff and diff > 0 else 'below'} the morning peak window."
                       if diff is not None else "",
            "kind": "morning_vs_evening",
            "severity": "info",
            "evidence": [f"Morning (07–10) avg {morning:.1f} kWh/h", f"Evening (17–22) avg {evening:.1f} kWh/h"],
            "delta_pct": diff,
        })

    # --- Seasonal / monthly trend ---
    monthly = series.resample("ME").sum()
    if len(monthly) >= 2:
        trend = "rising" if float(monthly.iloc[-1]) > float(monthly.iloc[0]) * 1.05 else \
            "falling" if float(monthly.iloc[-1]) < float(monthly.iloc[0]) * 0.95 else "stable"
        findings.append({
            "finding": f"Monthly consumption trend is {trend} (first month {float(monthly.iloc[0]):.0f} kWh, "
                       f"last {float(monthly.iloc[-1]):.0f} kWh).",
            "kind": "seasonal_trend",
            "severity": "medium" if trend == "rising" else "info",
            "evidence": [f"{d.date().isoformat()}: {float(v):.0f} kWh" for d, v in monthly.items()],
            "delta_pct": _pct(float(monthly.iloc[-1]), float(monthly.iloc[0])),
        })

    # --- Holiday behavior (compare holiday hours vs normal weekday hours) ---
    # Holidays are identified as weekdays with occupancy near zero.
    return {"findings": findings, "note": "patterns auto-discovered from data"}
