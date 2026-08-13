"""Forecasting tests."""
import numpy as np
import pandas as pd
import pytest

from backend.ml.forecasting import forecast_daily, forecast_hourly


def make_series(days: int = 60) -> pd.Series:
    rng = np.random.default_rng(42)
    idx = pd.date_range(end=pd.Timestamp("2026-06-01"), periods=days * 24, freq="h")
    vals = []
    for ts in idx:
        if ts.weekday() >= 5:
            base = 9.0
        elif 8 <= ts.hour < 18:
            base = 32.0
        else:
            base = 6.0
        vals.append(base + rng.normal(0, 1.0))
    return pd.Series(vals, index=idx)


def test_hourly_forecast_length_and_range():
    s = make_series()
    rows, meta = forecast_hourly(s, horizon_hours=24)
    assert len(rows) == 24
    assert meta["model"] == "seasonal_naive_trend"
    for r in rows:
        assert r.lower_kwh <= r.predicted_kwh <= r.upper_kwh
        assert r.predicted_kwh > 0
        assert r.confidence_pct > 0


def test_hourly_forecast_weekday_shape():
    s = make_series()
    rows, _ = forecast_hourly(s, horizon_hours=24)
    # The last day of data is 2026-06-01 (Monday) -> next 24h are Monday 00:00-23:00
    work_hours = [r.predicted_kwh for r in rows if 8 <= r.t.hour < 18]
    off_hours = [r.predicted_kwh for r in rows if r.t.hour < 8]
    assert np.mean(work_hours) > np.mean(off_hours) * 2


def test_forecast_with_weather_sensitivity():
    s = make_series()
    temp = pd.Series(30.0 + np.sin(np.arange(len(s)) / 24) * 4, index=s.index)
    rows, meta = forecast_hourly(s, horizon_hours=12, temperature=temp)
    assert len(rows) == 12
    assert "temperature_sensitivity_kwh_per_c" in meta


def test_daily_forecast():
    s = make_series(days=30)
    rows = forecast_daily(s, horizon_days=7)
    assert len(rows) == 7
    for r in rows:
        assert r.lower_kwh <= r.predicted_kwh <= r.upper_kwh


def test_short_history_fallback():
    s = make_series(days=1)
    rows, meta = forecast_hourly(s, horizon_hours=6)
    assert len(rows) == 6
    assert meta["model"] == "naive_persistence"
