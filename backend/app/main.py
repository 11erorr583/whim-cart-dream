import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from sqlalchemy.exc import SQLAlchemyError

from app.config import validate_startup
from app.database import check_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_startup()
    yield


app = FastAPI(title="Whim Cart Dream", version="0.1.0", debug=False, lifespan=lifespan)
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
