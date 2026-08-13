"""Energy KPI / efficiency tests."""
import numpy as np
import pandas as pd
import pytest

from backend.ml import efficiency as eff
from backend.services.tariff import cost_of_series, rate_at


def make_series(days: int = 14) -> pd.Series:
    rng = np.random.default_rng(1)
    idx = pd.date_range(end=pd.Timestamp("2026-06-01"), periods=days * 24, freq="h")
    vals = []
    for ts in idx:
        if ts.weekday() >= 5:
            base = 8.0
        elif 8 <= ts.hour < 18:
            base = 30.0
        else:
            base = 5.0
        vals.append(base + rng.normal(0, 0.5))
    return pd.Series(vals, index=idx)


def test_daily_stats_shapes():
    s = make_series()
    daily = eff.daily_stats(s)
    assert len(daily) >= 14  # calendar-day buckets may include a partial day
    assert set(["energy_kwh", "peak_kw", "min_kw", "avg_kw", "load_factor_pct", "variability_pct"]).issubset(daily.columns)


def test_load_factor_between_0_and_100():
    s = make_series()
    daily = eff.daily_stats(s)
    assert daily["load_factor_pct"].between(0, 100).all()


def test_base_load_weekday_window():
    s = make_series()
    info = eff.base_load(s, "08:00", "18:00", working_days=[0, 1, 2, 3, 4])
    assert info["non_operating_hours"] > 0
    assert info["operating_hours"] > 0
    assert info["non_operating_energy_kwh"] + info["operating_energy_kwh"] == pytest.approx(float(s.sum()), abs=1)


def test_peak_info():
    s = make_series()
    info = eff.peak_info(s)
    assert info["peak_kw"] == pytest.approx(float(s.max()), abs=0.11)
    assert info["normal_peak_kw"] <= info["peak_kw"]
    assert info["peak_window"] != ""


def test_heatmap_shape():
    s = make_series(days=7)
    hm = eff.heatmap(s)
    assert hm.shape[0] >= 7
    assert hm.shape[1] == 24


def test_load_profile_24_hours():
    s = make_series()
    prof = eff.load_profile(s)
    assert len(prof) == 24


def test_energy_intensity_units():
    s = make_series()
    prod = pd.Series(100.0, index=s.index)
    out = eff.energy_intensity(s, production_units=prod)
    metrics = {m["key"]: m for m in out["metrics"]}
    assert "energy_intensity_kwh_per_unit" in metrics
    # 100 units/h * 24h = 2400 units/day; ~14*24*20 kWh/day avg
    assert metrics["energy_intensity_kwh_per_unit"]["value"] > 0


def test_occupancy_analysis_flags_low_occupancy_high_energy():
    s = make_series(days=21)
    occ = pd.Series(60.0, index=s.index)  # typical weekday occupancy
    occ[s.index.weekday >= 5] = 8.0
    # One Thursday: occupancy collapses to 5% but consumption stays at weekday level
    thu = s.index[s.index.weekday == 3][-1].normalize()
    occ.loc[thu:thu + pd.Timedelta(hours=23)] = 5.0
    s.loc[thu:thu + pd.Timedelta(hours=23)] = s.loc[thu - pd.Timedelta(days=7):thu - pd.Timedelta(days=7) + pd.Timedelta(hours=23)].values
    out = eff.occupancy_analysis(s, occ)
    days = {d["date"] for d in out["days"]}
    assert thu.date().isoformat() in days
    flagged = [d for d in out["days"] if d["date"] == thu.date().isoformat()][0]
    assert flagged["occupancy_pct"] < 15
    assert flagged["energy_ratio_vs_normal"] > 0.5


def test_occupancy_analysis_no_flags_for_normal_days():
    s = make_series(days=21)
    occ = pd.Series(60.0, index=s.index)
    occ[s.index.weekday >= 5] = 8.0
    out = eff.occupancy_analysis(s, occ)
    assert out["count"] == 0


def test_correlation():
    s = make_series()
    temp = pd.Series(30 + np.arange(len(s)) / len(s) * 10, index=s.index)
    corrs = eff.correlation(pd.DataFrame({"temperature_c": temp}), s)
    assert len(corrs) == 1
    assert corrs[0]["feature"] == "temperature_c"


def test_tariff_tou():
    tariff = {"kind": "tou", "periods": [
        {"start": "22:00", "end": "06:00", "rate": 5.0},
        {"start": "06:00", "end": "22:00", "rate": 8.0},
    ]}
    assert rate_at(tariff, pd.Timestamp("2026-06-01 02:00")) == 5.0
    assert rate_at(tariff, pd.Timestamp("2026-06-01 12:00")) == 8.0
    flat = {"kind": "flat", "flat_rate": 7.0}
    assert rate_at(flat, pd.Timestamp("2026-06-01 12:00")) == 7.0


def test_tariff_cost():
    s = make_series(days=1)
    flat = {"kind": "flat", "flat_rate": 10.0}
    assert cost_of_series(s, flat) == pytest.approx(float(s.sum()) * 10.0)
