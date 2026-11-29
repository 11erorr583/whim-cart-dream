import logging

from fastapi import FastAPI, Response
from sqlalchemy.exc import SQLAlchemyError

from app.database import check_database

app = FastAPI(title="Whim Cart Dream", version="0.1.0")
logger = logging.getLogger(__name__)


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "simulation"}


@app.get("/api/v1/ready", responses={503: {"description": "Database unavailable"}})
def ready(response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    try:
        available = check_database()
    except (SQLAlchemyError, KeyError, ValueError, RuntimeError):
        logger.warning("Database readiness check failed")
        available = False
    if not available:
        response.status_code = 503
    return {"status": "ready" if available else "unavailable"}
