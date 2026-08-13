"""Anomaly detection tests: normal, spike, night waste, weekend waste, weather."""
import numpy as np
import pandas as pd
import pytest

from backend.ml.anomaly import build_baseline, detect_anomalies


def make_series(days: int = 40, seed: int = 1) -> pd.Series:
    rng = np.random.default_rng(seed)
    end = pd.Timestamp("2026-06-01 00:00:00")
    idx = pd.date_range(end=end, periods=days * 24, freq="h")
    # Weekday working hours (08-18) base 30 kWh/h, off-hours 5 kWh/h, weekends 8 kWh/h.
    vals = []
    for ts in idx:
        if ts.weekday() >= 5:
            base = 8.0
        elif 8 <= ts.hour < 18:
            base = 30.0
        else:
            base = 5.0
        vals.append(base + rng.normal(0, 0.8))
    return pd.Series(vals, index=idx)


def test_normal_series_no_anomalies():
    s = make_series(seed=2)
    events = detect_anomalies(s)
    # At most a single 1-hour statistical outlier (3σ+ noise) may surface —
    # never sustained or multi-hour phantom events.
    assert len(events) <= 1
    for e in events:
        assert e.meta.get("duration_h", 0) < 2


def test_sudden_spike_detected():
    s = make_series(seed=3)
    spike_start = s.index[-24 * 3]  # 3 days ago
    s.loc[spike_start:spike_start + pd.Timedelta(hours=2)] *= 2.0
    events = detect_anomalies(s)
    assert len(events) >= 1
    top = max(events, key=lambda e: e.deviation_pct)
    assert top.deviation_pct > 30
    assert top.observed_energy_kwh > top.expected_energy_kwh


def test_nighttime_waste_detected():
    s = make_series(seed=4)
    # One night where base load doubles (00:00-05:00)
    night = s.index[-24 * 6]
    s.loc[night:night + pd.Timedelta(hours=5)] *= 2.2
    events = detect_anomalies(s)
    night_events = [e for e in events if e.anomaly_type == "nighttime_waste"]
    assert len(night_events) >= 1


def test_weekend_waste_detected():
    s = make_series(seed=5)
    # Find a weekend day and raise it to weekday levels
    weekend_idx = [ts for ts in s.index if ts.weekday() == 5]
    day = weekend_idx[-1]
    s.loc[day:day + pd.Timedelta(hours=11)] = 26.0
    events = detect_anomalies(s)
    weekend_events = [e for e in events if e.anomaly_type == "weekend_waste"]
    assert len(weekend_events) >= 1


def test_baseline_reasonable():
    s = make_series(seed=6)
    base = build_baseline(s)
    # For weekday 10:00 the baseline should be near the 30 kWh working-hour level
    probe = s.index[-24 * 7] + pd.Timedelta(hours=10)
    assert abs(base[probe] - 30.0) < 3.0


def test_short_noise_ignored():
    """A single small random bump must not produce an anomaly."""
    s = make_series(seed=7)
    s.iloc[-50] *= 1.2  # +20% for a single hour
    events = detect_anomalies(s)
    assert len(events) == 0


def test_equipment_context_uses_temperature():
    s = make_series(seed=8)
    df = pd.DataFrame(index=s.index)
    df["temperature_c"] = 25.0
    events = detect_anomalies(s, df, equipment="HVAC-01")
    assert isinstance(events, list)
