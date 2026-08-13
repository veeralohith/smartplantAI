"""Application configuration.

All secrets / provider settings come from environment variables (see .env.example).
No provider-specific values are hard-coded.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("WATTWISE_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.getenv("WATTWISE_DB_PATH", DATA_DIR / "wattwise.db"))


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    # --- Core ---
    APP_NAME: str = "WattWise AI"
    VERSION: str = "1.0.0"
    DEBUG: bool = _env_bool("DEBUG", False)

    # --- Database ---
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH}")

    # --- Auth ---
    SECRET_KEY: str = os.getenv("SECRET_KEY", "wattwise-dev-secret-change-me-0123456789abcdef")
    TOKEN_TTL_HOURS: int = int(os.getenv("TOKEN_TTL_HOURS", "72"))

    # --- CORS (frontend dev server) ---
    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if o.strip()
    ]

    # --- LLM abstraction (see backend/utils/llm.py) ---
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "mock")  # mock | openai | gemini | ollama
    MODEL_NAME: str = os.getenv("MODEL_NAME", "gpt-4o-mini")
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.1")
    LLM_TIMEOUT_S: int = int(os.getenv("LLM_TIMEOUT_S", "30"))

    # --- Emissions (CO2 factor, kg per kWh) ---
    EMISSIONS_FACTOR_KG_PER_KWH: float = float(
        os.getenv("EMISSIONS_FACTOR_KG_PER_KWH", "0.7")
    )

    # --- Analysis thresholds ---
    ANOMALY_ZSCORE_THRESHOLD: float = float(os.getenv("ANOMALY_ZSCORE_THRESHOLD", "3.0"))
    ANOMALY_DEVIATION_PCT: float = float(os.getenv("ANOMALY_DEVIATION_PCT", "15.0"))

    # --- Demo data ---
    DEMO_DAYS: int = int(os.getenv("DEMO_DAYS", "120"))

    # --- Performance ---
    CACHE_TTL_S: int = int(os.getenv("CACHE_TTL_S", "300"))


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
