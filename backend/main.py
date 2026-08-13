"""WattWise AI — FastAPI application entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import settings

logging.basicConfig(level=logging.DEBUG if settings.DEBUG else logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("wattwise")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from backend.database.engine import init_db
    init_db()
    logger.info("WattWise AI backend started (LLM provider: %s)", settings.LLM_PROVIDER)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="WattWise AI",
        description="AI-Powered Energy Consumption Optimizer — Monitor → Understand → Detect → Predict → Diagnose → Recommend → Estimate Savings → Learn",
        version=settings.VERSION,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS + ["*"] if settings.DEBUG else settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from backend.api import (alerts, anomalies, auth, copilot, data, energy,
                             equipment, facilities, forecast, recommendations,
                             reports, savings)
    for router in (auth.router, facilities.router, data.router, energy.router,
                   anomalies.router, forecast.router, equipment.router,
                   recommendations.router, savings.router, copilot.router,
                   reports.router, alerts.router):
        app.include_router(router)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "app": settings.APP_NAME, "version": settings.VERSION,
                "llm_provider": settings.LLM_PROVIDER}

    @app.get("/api/config")
    def public_config():
        """Non-secret config the frontend needs."""
        return {
            "app_name": settings.APP_NAME,
            "version": settings.VERSION,
            "llm_provider": settings.LLM_PROVIDER,
            "emissions_factor_kg_per_kwh": settings.EMISSIONS_FACTOR_KG_PER_KWH,
            "currency": "₹",
        }

    return app


app = create_app()
