"""Energy forecasting engine (PRD §9, §10).

Model selection is dataset-size aware:

  * < 4 weeks of data  -> naive persistence + rolling mean
  * >= 4 weeks         -> seasonal-naive (weekday x hour medians) blended with a
                          linear trend, plus weather/occupancy sensitivity
                          (linear regression of residuals) when those features exist

Outputs prediction intervals from historical residuals and a confidence score.
The engine is fully deterministic — no LLM involved.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd


@dataclass
class ForecastRow:
    t: datetime
    predicted_kwh: float
    lower_kwh: float
    upper_kwh: float
    confidence_pct: float


def _residual_std_by_hour(residuals: pd.Series) -> pd.Series:
    """Std of residuals per hour-of-day (robust: winsorized)."""
    df = pd.DataFrame({"res": residuals, "hour": residuals.index.hour})
    out = df.groupby("hour")["res"].agg(
        lambda s: np.percentile(s.abs(), 85) if len(s) > 3 else float("nan")
    )
    return out


def _trend_slope(series: pd.Series) -> float:
    """Linear trend slope per day (kW/day) using weekly aggregates."""
    daily = series.resample("D").sum()
    if len(daily) < 14:
        return 0.0
    x = np.arange(len(daily))
    y = daily.values.astype(float)
    slope = np.polyfit(x, y, 1)[0]
    return float(slope) / 24.0  # per-hour


def forecast_hourly(
    series: pd.Series,
    horizon_hours: int = 24,
    temperature: pd.Series | None = None,
    occupancy: pd.Series | None = None,
    operating_schedule: dict | None = None,
) -> tuple[list[ForecastRow], dict]:
    """Forecast the next `horizon_hours` hours.

    series: hourly energy (kWh) indexed by datetime (end = now).
    Returns (rows, metadata).
    """
    meta: dict = {}
    if len(series) < 48:
        meta["model"] = "naive_persistence"
        last = float(series.iloc[-1])
        rows = [ForecastRow(
            t=series.index[-1] + timedelta(hours=i + 1),
            predicted_kwh=last,
            lower_kwh=last * 0.8,
            upper_kwh=last * 1.2,
            confidence_pct=50.0,
        ) for i in range(horizon_hours)]
        return rows, meta

    history = series.dropna()
    has_weeks = len(history) >= 24 * 7 * 4
    meta["model"] = "seasonal_naive_trend" if has_weeks else "seasonal_naive"

    # --- Baseline: median of same weekday+hour (or hour-only for short history) ---
    hist_df = pd.DataFrame({"v": history.values})
    hist_df["dow"] = history.index.weekday
    hist_df["hour"] = history.index.hour
    if has_weeks:
        baseline_lookup = hist_df.groupby(["dow", "hour"])["v"].median()
    else:
        baseline_lookup = hist_df.groupby("hour")["v"].median()

    # --- Trend correction ---
    slope_per_hour = _trend_slope(history)
    trend_corr = slope_per_hour * np.arange(1, horizon_hours + 1)

    # --- Weather / occupancy sensitivity (residual regression) ---
    temp_slope = 0.0
    occ_slope = 0.0
    if temperature is not None and len(temperature) >= len(history) * 0.8:
        resid = history - history.groupby([history.index.weekday, history.index.hour]).transform("median")
        aligned = pd.concat(
            [resid.rename("res"),
             temperature.reindex(resid.index).rename("temp")], axis=1
        ).dropna()
        if len(aligned) > 60:
            temp_slope = float(np.polyfit(aligned["temp"], aligned["res"], 1)[0])
            temp_slope = float(np.clip(temp_slope, -0.5, 0.5))
            meta["temperature_sensitivity_kwh_per_c"] = round(temp_slope, 3)
    if occupancy is not None and len(occupancy) >= len(history) * 0.8:
        resid = history - history.groupby([history.index.weekday, history.index.hour]).transform("median")
        aligned = pd.concat(
            [resid.rename("res"),
             occupancy.reindex(resid.index).rename("occ")], axis=1
        ).dropna()
        if len(aligned) > 60:
            occ_slope = float(np.clip(np.polyfit(aligned["occ"], aligned["res"], 1)[0], -0.3, 0.5))
            meta["occupancy_sensitivity_kwh_per_pct"] = round(occ_slope, 4)

    # --- Future features (assume last week's profile if not provided) ---
    future_idx = pd.date_range(history.index[-1] + timedelta(hours=1), periods=horizon_hours, freq="h")
    if temperature is not None:
        temp_lookup = temperature.dropna()
        if len(temp_lookup):
            last_day = temp_lookup[temp_lookup.index >= history.index[-1] - timedelta(hours=24)]
            if len(last_day):
                hourly_avg = last_day.groupby(last_day.index.hour).mean()
                vals = future_idx.hour.map(hourly_avg).fillna(hourly_avg.mean())
                future_temp = pd.Series(vals.values, index=future_idx)
            else:
                future_temp = pd.Series(temp_lookup.mean(), index=future_idx)
        else:
            future_temp = pd.Series(30.0, index=future_idx)
    else:
        future_temp = pd.Series(0.0, index=future_idx)
    if occupancy is not None:
        occ_lookup = occupancy.dropna()
        if len(occ_lookup):
            last_week = occ_lookup[occ_lookup.index >= history.index[-1] - timedelta(days=7)]
            if len(last_week):
                weekly_avg = last_week.groupby([last_week.index.weekday, last_week.index.hour]).mean()
                vals = [weekly_avg.get((ts.weekday(), ts.hour), 0.0) for ts in future_idx]
                future_occ = pd.Series(vals, index=future_idx)
            else:
                future_occ = pd.Series(0.0, index=future_idx)
        else:
            future_occ = pd.Series(0.0, index=future_idx)
    else:
        future_occ = pd.Series(0.0, index=future_idx)

    # --- Build predictions ---
    rows: list[ForecastRow] = []
    for i, ts in enumerate(future_idx):
        if has_weeks:
            base = float(baseline_lookup.get((ts.weekday(), ts.hour), np.nan))
        else:
            base = float(baseline_lookup.get(ts.hour, np.nan))
        if np.isnan(base) or base <= 0:
            base = float(history.iloc[-1])
        pred = base + trend_corr[i] + temp_slope * (future_temp.iloc[i] - history.mean()) \
            + occ_slope * (future_occ.iloc[i] - (occupancy.mean() if occupancy is not None else 0))
        pred = max(0.0, pred)
        rows.append((ts, pred, base))

    # --- Residual-based prediction intervals ---
    residuals = history - history.groupby([history.index.weekday, history.index.hour]).transform("median")
    res_std = float(residuals.std())
    res_std = res_std if res_std > 0 else float(history.std() * 0.15)
    z = 1.645  # 90% interval
    out: list[ForecastRow] = []
    for ts, pred, _base in rows:
        hour_std = float(residuals[residuals.index.hour == ts.hour].std()) if len(residuals) else res_std
        hour_std = hour_std if hour_std > 0 else res_std
        out.append(ForecastRow(
            t=ts.to_pydatetime(),
            predicted_kwh=round(float(pred), 2),
            lower_kwh=round(max(0.0, float(pred - z * hour_std)), 2),
            upper_kwh=round(float(pred + z * hour_std), 2),
            confidence_pct=90.0,
        ))

    # --- Confidence from data volume ---
    n_weeks = len(history) / (24 * 7)
    confidence = float(np.clip(0.55 + 0.08 * n_weeks, 0.55, 0.93))
    meta["confidence"] = round(confidence, 2)
    for r in out:
        r.confidence_pct = round(confidence * 100, 1)
    meta["history_weeks"] = round(n_weeks, 1)
    return out, meta


def forecast_daily(series: pd.Series, horizon_days: int = 7) -> list[ForecastRow]:
    """Daily-level forecast (sum of hourly predictions is used by the API, so
    this is a convenience for the report/aggregate views)."""
    if len(series) < 24 * 7:
        last_day = float(series.resample("D").sum().iloc[-1]) if len(series) else 0.0
        rows = []
        for i in range(horizon_days):
            rows.append(ForecastRow(
                t=(series.index[-1] + timedelta(days=i + 1)).to_pydatetime(),
                predicted_kwh=round(last_day, 1),
                lower_kwh=round(last_day * 0.85, 1),
                upper_kwh=round(last_day * 1.15, 1),
                confidence_pct=60.0,
            ))
        return rows
    daily = series.resample("D").sum()
    if len(daily) >= 14:
        x = np.arange(len(daily))
        slope = float(np.polyfit(x, daily.values, 1)[0])
    else:
        slope = 0.0
    resid = daily - daily.mean()
    std = float(resid.std()) if len(resid) > 2 else daily.mean() * 0.1
    last = float(daily.iloc[-1])
    rows = []
    for i in range(horizon_days):
        pred = max(0.0, last + slope * (i + 1))
        rows.append(ForecastRow(
            t=(daily.index[-1] + timedelta(days=i + 1)).to_pydatetime(),
            predicted_kwh=round(pred, 1),
            lower_kwh=round(max(0.0, pred - 1.645 * std), 1),
            upper_kwh=round(pred + 1.645 * std, 1),
            confidence_pct=85.0,
        ))
    return rows
