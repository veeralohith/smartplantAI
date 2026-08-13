"""Energy efficiency / KPI calculations (PRD §2, §8, §13, §24–26)."""
from __future__ import annotations

from datetime import datetime, time as dtime

import numpy as np
import pandas as pd


def daily_stats(series: pd.Series) -> pd.DataFrame:
    """Per-day KPIs from an hourly series (indexed by datetime)."""
    if len(series) == 0:
        return pd.DataFrame()
    daily = series.resample("D").agg(["sum", "max", "min", "mean", "std"])
    daily.columns = ["energy_kwh", "peak_kw", "min_kw", "avg_kw", "std_kw"]
    daily["load_factor_pct"] = (daily["avg_kw"] / daily["peak_kw"].replace(0, np.nan) * 100).round(1)
    daily["variability_pct"] = (daily["std_kw"] / daily["avg_kw"].replace(0, np.nan) * 100).round(1)
    return daily


def base_load(series: pd.Series, operating_start: str = "08:00", operating_end: str = "18:00",
              working_days: list[int] | None = None) -> dict:
    """Non-operating-hours consumption (PRD §8).

    Returns kWh consumed outside the operating window, the number of
    non-operating hours, and a monthly-equivalent avoidable cost estimate
    (computed by the caller with the tariff).
    """
    working_days = working_days or [0, 1, 2, 3, 4]
    start = dtime.fromisoformat(operating_start)
    end = dtime.fromisoformat(operating_end)

    def is_operating(ts: pd.Timestamp) -> bool:
        if ts.weekday() not in working_days:
            return False
        t = ts.time()
        if start < end:
            return start <= t < end
        return t >= start or t < end  # overnight shift

    operating = series[[is_operating(ts) for ts in series.index]]
    non_operating = series[[not is_operating(ts) for ts in series.index]]
    return {
        "operating_energy_kwh": round(float(operating.sum()), 1),
        "non_operating_energy_kwh": round(float(non_operating.sum()), 1),
        "non_operating_hours": int(len(non_operating)),
        "non_operating_share_pct": round(float(non_operating.sum() / series.sum() * 100), 1)
        if series.sum() else 0.0,
        "operating_hours": int(len(operating)),
    }


def peak_info(series: pd.Series, demand_charge_per_kw: float = 0.0) -> dict:
    """Peak demand details from an hourly kW series (PRD §7)."""
    if len(series) == 0:
        return {"peak_kw": 0.0}
    peak_kw = float(series.max())
    peak_idx = series.idxmax()
    window_start = peak_idx - pd.Timedelta(hours=1)
    window_end = peak_idx + pd.Timedelta(hours=1)
    normal_peak = float(series.nlargest(10).min()) if len(series) >= 10 else peak_kw
    return {
        "peak_kw": round(peak_kw, 1),
        "peak_time": peak_idx.to_pydatetime(),
        "peak_window": f"{window_start.strftime('%H:%M')}–{window_end.strftime('%H:%M')}",
        "normal_peak_kw": round(normal_peak, 1),
        "excess_pct": round((peak_kw - normal_peak) / normal_peak * 100, 1) if normal_peak else 0.0,
        "peak_cost": round(peak_kw * demand_charge_per_kw, 0),
    }


def load_profile(series: pd.Series, operating_start: str = "08:00", operating_end: str = "18:00") -> pd.DataFrame:
    """24h load curve: average & peak per hour of day (PRD §25)."""
    if len(series) == 0:
        return pd.DataFrame()
    df = pd.DataFrame({"v": series.values, "hour": series.index.hour})
    prof = df.groupby("hour")["v"].agg(["mean", "max"])
    prof.columns = ["avg_kw", "peak_kw"]
    prof = prof.reindex(range(24))
    prof["hour"] = prof.index
    return prof


def heatmap(series: pd.Series, value: str = "energy_kwh") -> pd.DataFrame:
    """Day x hour matrix (PRD §26). Rows = dates, columns = hours."""
    if len(series) == 0:
        return pd.DataFrame()
    df = pd.DataFrame({"value": series.values, "date": series.index.date, "hour": series.index.hour})
    pivot = df.pivot_table(index="date", columns="hour", values="value", aggfunc="sum")
    pivot = pivot.reindex(columns=range(24))
    return pivot


def energy_intensity(
    series: pd.Series,
    production_units: pd.Series | None = None,
    area_sqm: float | None = None,
    employees: int | None = None,
) -> dict:
    """kWh/unit, kWh/m², kWh/employee — with previous-period comparison (PRD §13)."""
    daily = daily_stats(series)
    out: dict = {"metrics": [], "trend": "stable", "explanation": ""}
    if len(daily) == 0:
        return out

    def compare(current: float, previous: float) -> float | None:
        if previous and previous > 0:
            return round((current - previous) / previous * 100, 1)
        return None

    split = max(1, len(daily) // 2)
    recent, earlier = daily.iloc[split:], daily.iloc[:split]

    if production_units is not None and len(production_units):
        prod_daily = production_units.resample("D").sum()
        aligned = daily.join(prod_daily.rename("prod"), how="inner").dropna(subset=["prod"])
        if len(aligned):
            aligned["intensity"] = aligned["energy_kwh"] / aligned["prod"].replace(0, np.nan)
            recent_i = aligned.iloc[len(aligned) // 2:]
            earlier_i = aligned.iloc[:len(aligned) // 2]
            cur = float(recent_i["intensity"].median())
            prev = float(earlier_i["intensity"].median())
            change = compare(cur, prev)
            out["metrics"].append({
                "key": "energy_intensity_kwh_per_unit",
                "label": "Energy intensity",
                "value": round(cur, 2),
                "unit": "kWh/unit",
                "previous_value": round(prev, 2),
                "change_pct": change,
                "target": None,
            })
    if area_sqm:
        cur = float(daily["energy_kwh"].mean() / area_sqm * 1000)  # kWh per 1000 m²
        prev = float(daily.iloc[:len(daily) // 2]["energy_kwh"].mean() / area_sqm * 1000) if len(daily) > 2 else cur
        out["metrics"].append({
            "key": "energy_intensity_kwh_per_sqm",
            "label": "Energy intensity",
            "value": round(cur, 1),
            "unit": "kWh/1,000 m²",
            "previous_value": round(prev, 1),
            "change_pct": compare(cur, prev),
            "target": None,
        })
    if employees:
        cur = float(daily["energy_kwh"].mean() / employees)
        prev = float(daily.iloc[:len(daily) // 2]["energy_kwh"].mean() / employees) if len(daily) > 2 else cur
        out["metrics"].append({
            "key": "energy_intensity_kwh_per_employee",
            "label": "Energy intensity",
            "value": round(cur, 1),
            "unit": "kWh/employee",
            "previous_value": round(prev, 1),
            "change_pct": compare(cur, prev),
            "target": None,
        })

    # Trend direction from the most useful metric.
    if out["metrics"]:
        m = out["metrics"][0]
        if m["change_pct"] is None:
            out["trend"] = "stable"
        elif m["change_pct"] <= -1:
            out["trend"] = "improved"
        elif m["change_pct"] >= 1:
            out["trend"] = "deteriorated"
        else:
            out["trend"] = "stable"
        out["explanation"] = (
            f"{m['label']} is {m['value']} {m['unit'].strip()}"
            + (f", {abs(m['change_pct']):.1f}% {'higher (worse)' if m['change_pct'] and m['change_pct'] > 0 else 'lower (better)'} vs the previous period."
               if m["change_pct"] is not None else ".")
        )
    return out


def occupancy_analysis(series: pd.Series, occupancy: pd.Series) -> dict:
    """Low-occupancy + high-energy days (PRD §36).

    Flags *weekdays* where occupancy is below 40% of typical but consumption
    is still >= 25% of the same-weekday median — e.g. a holiday with HVAC left
    on. Returns the flagged days with the measured occupancy/energy ratio.
    """
    if occupancy is None or len(occupancy) == 0:
        return {"days": [], "count": 0, "note": "no occupancy data"}
    daily_e = series.resample("D").sum().rename("energy")
    daily_o = occupancy.resample("D").mean().rename("occ")
    df = pd.concat([daily_e, daily_o], axis=1).dropna()
    if len(df) < 14:
        return {"days": [], "count": 0, "note": "need ≥14 days with occupancy data"}
    df["dow"] = df.index.weekday
    dow_energy = df.groupby("dow")["energy"].transform("median")
    dow_occ = df.groupby("dow")["occ"].transform("median")
    flagged = []
    for idx, row in df.iterrows():
        if row["dow"] >= 5:  # weekends handled by weekend-waste detection
            continue
        typical_occ = float(dow_occ.loc[idx])
        if typical_occ <= 0 or row["occ"] >= 0.5 * typical_occ:
            continue
        normal = float(dow_energy.loc[idx])
        if normal <= 0:
            continue
        ratio = float(row["energy"] / normal)
        if ratio >= 0.25:
            flagged.append({
                "date": idx.date().isoformat(),
                "occupancy_pct": round(float(row["occ"]), 0),
                "typical_occupancy_pct": round(typical_occ, 0),
                "energy_kwh": round(float(row["energy"]), 0),
                "normal_energy_kwh": round(normal, 0),
                "energy_ratio_vs_normal": round(ratio, 2),
            })
    flagged.sort(key=lambda d: -d["energy_ratio_vs_normal"])
    return {"days": flagged, "count": len(flagged),
            "note": "weekday with occupancy below half its typical level but consumption >=25% of its weekday median"}


def correlation(features: pd.DataFrame, target: pd.Series) -> list[dict]:
    """Pearson correlation of contextual features vs energy (PRD §35–36)."""
    out = []
    df = features.copy()
    df["__target__"] = target
    for col in df.columns:
        if col == "__target__":
            continue
        pair = df[[col, "__target__"]].dropna()
        if len(pair) < 30 or pair[col].nunique() < 3:
            continue
        corr = float(np.corrcoef(pair[col], pair["__target__"])[0, 1])
        if np.isnan(corr):
            continue
        strength = "strong" if abs(corr) >= 0.6 else "moderate" if abs(corr) >= 0.35 else "weak"
        out.append({"feature": col, "correlation": round(corr, 3), "strength": strength})
    return sorted(out, key=lambda r: -abs(r["correlation"]))
