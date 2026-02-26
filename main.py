"""TiendaNova Payment Reconciliation Engine - FastAPI Application."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.routes import router
from config import APP_VERSION
from models.database import init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup."""
    init_db()
    yield


app = FastAPI(
    title="TiendaNova Payment Reconciliation Engine",
    description=(
        "Automated payment reconciliation service that matches TiendaNova's "
        "internal order records against payment provider settlement reports, "
        "identifying discrepancies and surfacing unmatched transactions."
    ),
    version=APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.include_router(router, prefix="/api/v1")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
