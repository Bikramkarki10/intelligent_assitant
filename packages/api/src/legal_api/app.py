"""FastAPI application factory.

Run with ``uvicorn --factory legal_api.app:create_app``.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from legal_graph.db import make_engine
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from sqlalchemy import Engine, text

from legal_api.citation import router as citation_router
from legal_api.settings import Settings
from legal_api.telemetry import make_tracer_provider


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    tracer_provider = make_tracer_provider(settings)
    engine = make_engine(settings.database_url)
    # The instrumentation package ships no type hints for its constructor.
    SQLAlchemyInstrumentor().instrument(  # type: ignore[no-untyped-call]
        engine=engine, tracer_provider=tracer_provider
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()
        tracer_provider.shutdown()

    app = FastAPI(title="Legal Knowledge System", lifespan=lifespan)
    app.state.engine = engine
    app.state.tracer_provider = tracer_provider

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(request: Request) -> dict[str, str]:
        db: Engine = request.app.state.engine
        with db.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    app.include_router(citation_router)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=tracer_provider)
    return app
