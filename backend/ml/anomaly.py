"""Anomaly detection engine (PRD §4, §5, §6).

Hybrid statistical + ML approach — the LLM is never used for detection:

  * time-of-week baseline (median of same weekday+hour over history)
  * rolling z-score vs a moving baseline
  * IQR on deviations
  * Isolation Forest over engineered features (when enough data)

Consecutive anomalous hours are grouped into events and classified by type:
  sudden_spike | sustained_overconsumption | nighttime_waste | weekend_waste
  | equipment_anomaly | weather_adjusted_anomaly
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd

from backend.config import settings


@dataclass
class AnomalyEvent:
    anomaly_type: str
    severity: str
    start_time: datetime
    end_time: datetime
    observed_energy_kwh: float
    expected_energy_kwh: float
    deviation_pct: float
    description: str = ""
    probable_causes: list[str] = field(default_factory=list)
    equipment: str | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "anomaly_type": self.anomaly_type,
            "severity": self.severity,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "observed_energy_kwh": round(self.observed_energy_kwh, 2),
            "expected_energy_kwh": round(self.expected_energy_kwh, 2),
            "deviation_pct": round(self.deviation_pct, 1),
            "description": self.description,
            "probable_causes": self.probable_causes,
            "equipment": self.equipment,
            "meta": self.meta,
        }


def build_baseline(series: pd.Series, min_weeks: int = 4) -> pd.Series:
    """Expected value for each hour = median of same (weekday, hour) in history,
    computed excluding the point itself."""
    idx = series.index
    baseline = pd.Series(np.nan, index=idx)
    if len(series) < 24 * 7 * min_weeks:
        # Not enough history: rolling median fallback.
        return series.rolling(24 * 7, min_periods=48, center=True).median()
    df = pd.DataFrame({"v": series.values})
    df["dow"] = idx.weekday
    df["hour"] = idx.hour
    for (dow, hour), grp in df.groupby(["dow", "hour"]):
        med = float(grp["v"].median())
        baseline[(idx.weekday == dow) & (idx.hour == hour)] = med
    return baseline


def _zscore(series: pd.Series) -> pd.Series:
    roll_mean = series.rolling(24, min_periods=12, center=True).mean()
    roll_std = series.rolling(24, min_periods=12, center=True).std().replace(0, np.nan)
    z = (series - roll_mean) / roll_std
    return z


def _iqr_flags(deviations: pd.Series) -> pd.Series:
    q1, q3 = deviations.quantile(0.25), deviations.quantile(0.75)
    iqr = q3 - q1
    if iqr == 0 or np.isnan(iqr):
        return pd.Series(False, index=deviations.index)
    upper = q3 + 1.5 * iqr
    return (deviations > upper) & (deviations > 10.0)


def _isolation_forest_flags(df: pd.DataFrame, value_col: str) -> pd.Series:
    """Isolation Forest over engineered features. Returns boolean flags."""
    try:
        from sklearn.ensemble import IsolationForest
    except ImportError:  # pragma: no cover
        return pd.Series(False, index=df.index)
    feats = df[[value_col]].copy()
    feats["hour"] = df.index.hour
    feats["dow"] = df.index.weekday
    if "temperature_c" in df.columns:
        feats["temp"] = df["temperature_c"].fillna(df["temperature_c"].median())
    if "occupancy_pct" in df.columns:
        feats["occ"] = df["occupancy_pct"].fillna(0)
    feats = feats.fillna(feats.median())
    if len(feats) < 200:
        return pd.Series(False, index=df.index)
    model = IsolationForest(contamination=0.02, random_state=42, n_jobs=-1)
    preds = model.fit_predict(feats)
    return pd.Series(preds == -1, index=df.index)


def classify_event(flags: pd.Series, series: pd.Series, baseline: pd.Series,
                   df: pd.DataFrame, equipment: str | None) -> list[AnomalyEvent]:
    """Group flagged hours into contiguous events and classify them."""
    events: list[AnomalyEvent] = []
    flagged = flags[flags].index
    if len(flagged) == 0:
        return events

    # Contiguous grouping (allow 1-hour gaps).
    groups: list[list[pd.Timestamp]] = []
    current: list[pd.Timestamp] = []
    for ts in flagged:
        if current and (ts - current[-1]).total_seconds() > 7200:
            groups.append(current)
            current = []
        current.append(ts)
    if current:
        groups.append(current)

    for grp in groups:
        if len(grp) < 1:
            continue
        start, end = grp[0], grp[-1]
        obs = float(series.loc[grp].sum())
        exp = float(baseline.loc[grp].sum())
        exp = exp if exp > 0 else float(baseline.median()) * len(grp)
        dev = (obs - exp) / exp * 100 if exp > 0 else 0.0
        if dev < settings.ANOMALY_DEVIATION_PCT:
            continue  # below minimum reporting threshold

        duration_h = (end - start).total_seconds() / 3600 + 1
        # De-noise: very short events need a strong deviation to be reported.
        if duration_h < 2 and dev < 50:
            continue
        if equipment is not None and duration_h < 2 and dev < 100:
            continue
        temps = df.loc[grp, "temperature_c"].dropna() if "temperature_c" in df.columns else pd.Series(dtype=float)
        avg_temp = float(temps.mean()) if len(temps) else np.nan
        hours = {ts.hour for ts in grp}
        weekday_flags = {ts.weekday() for ts in grp}
        night_hours = [h for h in hours if h < 7 or h >= 19]
        is_weekend = all(d >= 5 for d in weekday_flags)

        # --- Classification ---
        # Weather-adjusted takes precedence: a hot Saturday looks like weekend
        # waste but is really driven by temperature.
        if avg_temp >= 33 and duration_h >= 3:
            etype = "weather_adjusted_anomaly"
        elif is_weekend and duration_h >= 6:
            etype = "weekend_waste"
        elif len(night_hours) >= max(2, int(duration_h * 0.5)):
            etype = "nighttime_waste"
        elif equipment is not None:
            etype = "equipment_anomaly"
        elif duration_h <= 3:
            etype = "sudden_spike"
        else:
            etype = "sustained_overconsumption"

        # --- Severity ---
        if etype == "weekend_waste":
            # Weekend waste is capped below critical unless extreme.
            severity = "critical" if dev >= 100 and duration_h >= 8 else "high" if dev >= 40 else "medium"
        elif etype == "nighttime_waste" and dev >= 100 and duration_h >= 3:
            severity = "critical"
        elif dev >= 40 and duration_h >= 3:
            severity = "critical"
        elif dev >= 30 or duration_h >= 8 or (etype == "nighttime_waste" and dev >= 25):
            severity = "high"
        elif dev >= settings.ANOMALY_DEVIATION_PCT:
            severity = "medium"
        else:
            severity = "low"

        events.append(
            AnomalyEvent(
                anomaly_type=etype,
                severity=severity,
                start_time=start.to_pydatetime(),
                end_time=end.to_pydatetime(),
                observed_energy_kwh=obs,
                expected_energy_kwh=exp,
                deviation_pct=dev,
                equipment=equipment,
                meta={
                    "duration_h": round(duration_h, 1),
                    "avg_temperature_c": None if np.isnan(avg_temp) else round(avg_temp, 1),
                    "hours": sorted(hours),
                },
            )
        )
    return events


def detect_anomalies(
    series: pd.Series,
    df: pd.DataFrame | None = None,
    equipment: str | None = None,
    operating_start_h: int = 8,
    operating_end_h: int = 18,
) -> list[AnomalyEvent]:
    """Main detection entry point.

    series: hourly energy (kWh) indexed by datetime.
    df: optional frame with temperature_c / occupancy_pct columns (same index).
    """
    if len(series) < 24 * 10:
        return []
    df = df if df is not None else pd.DataFrame(index=series.index)
    for col in ("temperature_c", "occupancy_pct"):
        if col not in df.columns:
            df[col] = np.nan
    value_col = series.name or "energy_kwh"
    df = df.copy()
    df[value_col] = series.values

    baseline = build_baseline(series)
    deviations = (series - baseline) / baseline.replace(0, np.nan) * 100

    z = _zscore(series)
    iqr = _iqr_flags(deviations)
    iflags = _isolation_forest_flags(df, value_col)

    # Adaptive per-hour-of-week deviation threshold: max(global, 3 × robust
    # noise scale of that weekday+hour). This prevents low night-time baselines
    # from turning ordinary noise into false anomalies.
    dev_df = pd.DataFrame({"dev": deviations.values})
    dev_df["dow"] = series.index.weekday
    dev_df["hour"] = series.index.hour
    mad = dev_df.groupby(["dow", "hour"])["dev"].transform(
        lambda g: np.nanmedian(np.abs(g - np.nanmedian(g))) * 1.4826 if g.notna().sum() > 3 else np.nan
    )
    adaptive_threshold = pd.Series(
        np.maximum(settings.ANOMALY_DEVIATION_PCT, 3.0 * mad.values), index=series.index
    )

    high_dev = deviations > adaptive_threshold
    strong_dev = deviations > max(40.0, settings.ANOMALY_DEVIATION_PCT * 2)
    # Isolation Forest flags need a clearly elevated deviation to count —
    # otherwise noise around a low night-time baseline gets flagged.
    iflags_strong = iflags & (deviations > 25.0)
    flags = high_dev & ((z > 2.5) | iqr | iflags_strong)
    flags = flags | (strong_dev & high_dev)

    events = classify_event(flags, series, baseline, df, equipment)
    for ev in events:
        ev.description = _describe(ev, avg_temp=ev.meta.get("avg_temperature_c"))
    return events


def _describe(ev: AnomalyEvent, avg_temp: float | None) -> str:
    dur = ev.meta.get("duration_h", 1)
    direction = "above"
    scope = f"over the last {dur:.0f} hours" if dur >= 2 else "in the last hour"
    parts = [f"Energy consumption is {ev.deviation_pct:.0f}% {direction} the expected baseline {scope}."]
    if ev.anomaly_type == "nighttime_waste":
        parts.append("Consumption remains high outside normal operating hours.")
    elif ev.anomaly_type == "weekend_waste":
        parts.append("Consumption stayed near weekday levels during the weekend.")
    elif ev.anomaly_type == "weather_adjusted_anomaly":
        parts.append(f"It is unusually high even for the weather (avg {avg_temp:.0f}°C)." if avg_temp else
                     "It is unusually high even after accounting for weather.")
    elif ev.anomaly_type == "equipment_anomaly" and ev.equipment:
        parts.append(f"{ev.equipment} shows unusual energy behavior.")
    return " ".join(parts)


def anomaly_counts(events: list[AnomalyEvent]) -> dict[str, int]:
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": len(events)}
    for ev in events:
        counts[ev.severity] = counts.get(ev.severity, 0) + 1
    return counts
