"""Data ingestion utilities: CSV/Excel/JSON parsing, validation and normalization.

Pipeline (Agent 1 — Data Ingestion):
  parse -> validate rows -> drop invalid -> dedupe -> normalize units/timestamps
  -> map columns -> bulk insert (batch).
"""
from __future__ import annotations

import io
import json
import re
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

# Known column aliases -> canonical column names.
COLUMN_ALIASES: dict[str, list[str]] = {
    "timestamp": ["timestamp", "time", "datetime", "date_time", "ts", "reading_time", "local_time"],
    "energy_kwh": ["energy_kwh", "energy", "consumption_kwh", "kwh", "energy_consumption", "usage_kwh", "kwh_consumed", "energy_kwh_reading"],
    "power_kw": ["power_kw", "power", "demand_kw", "kw", "active_power", "power_kw_reading", "load_kw"],
    "voltage": ["voltage", "voltage_v", "v"],
    "current": ["current", "current_a", "amps", "amperage", "current_a"],
    "power_factor": ["power_factor", "pf", "cos_phi"],
    "frequency": ["frequency_hz", "frequency", "hz"],
    "temperature": ["temperature", "temperature_c", "temp_c", "outdoor_temp_c", "temp"],
    "humidity": ["humidity", "humidity_pct", "humidity_percent", "rel_humidity"],
    "occupancy": ["occupancy", "occupancy_pct", "occupancy_percent", "people", "occupants"],
    "production": ["production_units", "production", "units_produced", "output_units", "prod_units", "units", "unit"],
    "equipment": ["equipment", "equipment_name", "machine", "asset", "meter"],
    "facility": ["facility", "facility_name", "site", "plant"],
    "status": ["equipment_status", "status", "state"],
}

UNIT_NORMALIZERS: dict[str, tuple[float, str]] = {
    "wh": (1 / 1000, "kWh"),
    "mwh": (1000.0, "kWh"),
    "gj": (1000 / 3.6, "kWh"),
}

DATETIME_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%m/%d/%Y %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%d",
]


def _match_column(col: str) -> str | None:
    c = re.sub(r"[^a-z0-9_]", "", col.strip().lower())
    for canonical, aliases in COLUMN_ALIASES.items():
        if c in aliases:
            return canonical
        # fuzzy: energy_kwh should match "energy_kwh (kWh)" -> strip units
        base = re.sub(r"(mwh|kwh|kw|wh|c|pct|%|h|hz|v|units|unit)$", "", c).strip("_")
        for alias in aliases:
            if base == alias or (len(base) > 4 and (base in alias or alias in base)):
                return canonical
    return None


def detect_columns(columns: list[str]) -> dict[str, str]:
    """Map raw column names to canonical names."""
    mapping: dict[str, str] = {}
    for col in columns:
        canonical = _match_column(col)
        if canonical:
            mapping[col] = canonical
    return mapping


def _parse_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime().replace(tzinfo=None)
    s = str(value).strip()
    if not s:
        return None
    # Excel serial number (e.g. 45123.5)
    if re.fullmatch(r"\d{5}(\.\d+)?", s):
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(s))).replace(tzinfo=None)
        except (ValueError, OverflowError):
            return None
    s = s.replace("Z", "+00:00")
    if "+" in s or "T" in s:
        try:
            dt = datetime.fromisoformat(s)
            return dt.replace(tzinfo=None)
        except ValueError:
            pass
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(",", "")
    if not s or s in {"-", "--", "na", "n/a", "null", "None", "nan", "NaN"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


class IngestReport:
    def __init__(self) -> None:
        self.records_read = 0
        self.valid = 0
        self.missing = 0
        self.duplicates = 0
        self.invalid = 0
        self.issues: list[str] = []
        self.mapped_columns: dict[str, str] = {}
        self.frequency_h: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "records_read": self.records_read,
            "valid": self.valid,
            "missing": self.missing,
            "duplicates": self.duplicates,
            "invalid": self.invalid,
            "issues": self.issues,
            "mapped_columns": self.mapped_columns,
            "frequency_h": self.frequency_h,
        }


def _normalize_energy(series: pd.Series, col_name: str) -> tuple[pd.Series, str | None]:
    """Convert energy values to kWh if the column name carries a unit hint."""
    name = col_name.lower()
    if "mwh" in name:
        return series * 1000.0, "kWh (converted from MWh)"
    if "wh" in name and "kwh" not in name:
        return series / 1000.0, "kWh (converted from Wh)"
    if "gj" in name:
        return series * (1000.0 / 3.6), "kWh (converted from GJ)"
    return series, None


def parse_file(filename: str, raw: bytes) -> pd.DataFrame:
    """Parse CSV / Excel / JSON bytes into a DataFrame."""
    if filename.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(raw))
    if filename.lower().endswith(".json"):
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, dict) and "readings" in data:
            data = data["readings"]
        return pd.DataFrame(data)
    # CSV / TSV / generic text
    try:
        sep = "\t" if filename.lower().endswith(".tsv") else ","
        df = pd.read_csv(io.BytesIO(raw), sep=sep)
        if df.shape[1] == 1 and "," in str(df.columns[0]):
            df = pd.read_csv(io.BytesIO(raw), sep=",")
        return df
    except Exception:
        return pd.read_csv(io.BytesIO(raw), sep=None, engine="python")


def process_dataframe(
    df: pd.DataFrame, meter_name: str | None = None, facility: str | None = None
) -> tuple[pd.DataFrame, IngestReport]:
    """Validate, normalize and dedupe a DataFrame of raw readings.

    Returns (clean rows with canonical columns, report).
    """
    report = IngestReport()
    report.records_read = len(df)
    df = df.copy()

    # --- Column mapping ---
    mapping = detect_columns(list(df.columns))
    report.mapped_columns = mapping
    # Remember the original energy column name so unit hints (MWh/Wh) survive the rename.
    energy_orig = next((c for c, m in mapping.items() if m == "energy_kwh"), None)
    df = df.rename(columns=mapping)

    if "timestamp" not in df.columns:
        report.invalid = len(df)
        report.issues.append("No timestamp column found; cannot ingest.")
        return df.head(0), report

    # --- Timestamps ---
    df["timestamp"] = df["timestamp"].apply(_parse_timestamp)
    missing_ts = df["timestamp"].isna()
    df = df[~missing_ts].copy()

    # --- Energy ---
    if "energy_kwh" not in df.columns and "power_kw" in df.columns:
        # Derive energy from average power over 1h intervals when only power exists.
        df["energy_kwh"] = df["power_kw"]
        report.issues.append("No energy column found; energy_kwh inferred from power_kw (1h interval assumption).")
    if "energy_kwh" not in df.columns:
        report.invalid = len(df) + int(missing_ts.sum())
        report.issues.append("Neither energy_kwh nor power_kw found; cannot compute consumption.")
        return df.head(0), report

    raw_energy_col = energy_orig or "energy_kwh"
    df["energy_kwh"], unit_note = _normalize_energy(
        df["energy_kwh"].apply(_to_float), raw_energy_col
    )
    if unit_note:
        report.issues.append(unit_note)

    # --- Numeric coercion ---
    for col in ["power_kw", "voltage", "current", "power_factor", "frequency",
                "temperature", "humidity", "occupancy", "production"]:
        if col in df.columns:
            df[col] = df[col].apply(_to_float)

    # --- Invalid / missing ---
    invalid_mask = df["energy_kwh"].isna() | (df["energy_kwh"] < 0) | (df["energy_kwh"] > 1_000_000)
    n_invalid = int(invalid_mask.sum())
    df = df[~invalid_mask]
    report.invalid = n_invalid + int(missing_ts.sum())

    # --- Dedupe (same meter + timestamp) ---
    key_cols = ["timestamp"]
    if "equipment" in df.columns:
        key_cols.append("equipment")
    if "facility" in df.columns:
        key_cols.append("facility")
    before = len(df)
    df = df.drop_duplicates(subset=key_cols, keep="first")
    report.duplicates = before - len(df)

    # --- Sort ---
    df = df.sort_values("timestamp").reset_index(drop=True)

    report.missing = int(df["energy_kwh"].isna().sum())
    report.valid = len(df)

    # --- Frequency detection ---
    if len(df) > 2:
        diffs = df["timestamp"].diff().dropna().dt.total_seconds() / 3600.0
        diffs = diffs[(diffs > 0) & (diffs < 48)]
        if len(diffs):
            median_h = float(diffs.median())
            if median_h <= 0.26:
                report.frequency_h = 0.25
            elif median_h <= 0.75:
                report.frequency_h = 0.5
            elif median_h <= 1.75:
                report.frequency_h = 1.0
            else:
                report.frequency_h = round(median_h)
    if report.frequency_h is None:
        report.frequency_h = 1.0
        report.issues.append("Could not determine measurement frequency; assumed 1h.")

    return df, report


def group_by_meter(df: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    """Split a clean frame into (meter_name, rows) groups by equipment/facility columns."""
    if "equipment" in df.columns and df["equipment"].notna().any():
        groups = []
        for name, g in df.groupby("equipment", dropna=False):
            groups.append((str(name), g.drop(columns=["equipment"])))
        return groups
    return [("facility_main", df)]
