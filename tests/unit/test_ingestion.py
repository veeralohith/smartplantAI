"""Data ingestion tests: parsing, validation, dedupe, unit normalization."""
import io

import pandas as pd
import pytest

from backend.utils.csv_ingest import (detect_columns, parse_file, process_dataframe)


def test_detect_columns():
    mapping = detect_columns(["timestamp", "Energy (kWh)", "Power kW", "Temp", "occupancy_pct", "units"])
    assert mapping["timestamp"] == "timestamp"
    assert mapping["Energy (kWh)"] == "energy_kwh"
    assert mapping["Power kW"] == "power_kw"
    assert mapping["Temp"] == "temperature"
    assert mapping["occupancy_pct"] == "occupancy"
    assert mapping["units"] == "production"


def test_parse_csv():
    csv_text = "timestamp,energy_kwh,power_kw\n2026-01-01 00:00:00,10.5,10.5\n2026-01-01 01:00:00,11.2,11.2\n"
    df = parse_file("data.csv", csv_text.encode())
    assert len(df) == 2


def test_process_dedupe_and_missing():
    csv_text = (
        "timestamp,energy_kwh\n"
        "2026-01-01 00:00:00,10.5\n"
        "2026-01-01 00:00:00,10.5\n"   # duplicate
        "2026-01-01 01:00:00,\n"        # missing energy -> invalid
        "not-a-date,5.0\n"              # bad timestamp -> invalid
        "2026-01-01 02:00:00,-3\n"      # negative -> invalid
        "2026-01-01 03:00:00,12.0\n"
    )
    df = parse_file("data.csv", csv_text.encode())
    clean, report = process_dataframe(df)
    assert report.duplicates == 1
    assert report.invalid == 3
    assert len(clean) == 2
    assert report.valid == 2


def test_mwh_conversion():
    df = pd.DataFrame({
        "timestamp": ["2026-01-01 00:00:00", "2026-01-01 01:00:00"],
        "energy_mwh": [1.0, 2.0],
    })
    clean, report = process_dataframe(df)
    assert clean["energy_kwh"].tolist() == [1000.0, 2000.0]
    assert any("MWh" in issue for issue in report.issues)


def test_energy_from_power():
    df = pd.DataFrame({
        "timestamp": ["2026-01-01 00:00:00", "2026-01-01 01:00:00"],
        "power_kw": [5.0, 6.0],
    })
    clean, report = process_dataframe(df)
    assert clean["energy_kwh"].tolist() == [5.0, 6.0]
    assert any("inferred" in issue for issue in report.issues)


def test_no_energy_column_rejected():
    df = pd.DataFrame({"timestamp": ["2026-01-01 00:00:00"], "foo": [1]})
    clean, report = process_dataframe(df)
    assert len(clean) == 0
    assert report.issues


def test_frequency_detection():
    csv_text = "timestamp,energy_kwh\n" + "".join(
        f"2026-01-01 {h:02d}:00:00,{h}\n" for h in range(6))
    df = parse_file("data.csv", csv_text.encode())
    _clean, report = process_dataframe(df)
    assert report.frequency_h == 1.0


@pytest.mark.parametrize("filename", ["data.xlsx", "data.json"])
def test_other_formats_error_gracefully(filename):
    with pytest.raises(Exception):
        parse_file(filename, b"\x00\x01broken")
