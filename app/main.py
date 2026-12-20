"""FastAPI app: the door. Routes only translate HTTP; the rules live in services."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.middleware import MaxBodySizeMiddleware
from app.api.routes import router
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import setup_logging
from app.db.session import wait_for_database

log = logging.getLogger("clinic")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()                 # a wrong .env stops the app here, naming the field
    setup_logging(s.LOG_LEVEL.value)
    s.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    wait_for_database()                # fail early, not in the middle of a booking
    log.info("clinic assistant started (prompt=%s, model=%s)", s.PROMPT_VERSION, s.LLM_MODEL)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Nile Family Clinic Assistant", version="1.0.0", lifespan=lifespan,
                  description="An assistant that answers from the clinic's "
                              "own documents and books appointments, only after the patient's yes.")
    app.add_middleware(MaxBodySizeMiddleware, max_bytes=s.max_upload_bytes + 64 * 1024)

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Name the field and the problem; NEVER echo the value back (it may be a phone number).
        details = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "problem": e["msg"]}
                   for e in exc.errors()]
        return JSONResponse(status_code=422, content={"code": "validation_error",
                                                      "message": "The request is not valid.", "details": details})

    app.include_router(router)
    return app


app = create_app()
