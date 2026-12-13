from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from legal_api.app import create_app
from legal_api.settings import Settings


@pytest.fixture(scope="session")
def app(test_database_url: str) -> FastAPI:
    # One app (and one lifespan) per session: OpenTelemetry instrumentors are
    # process-wide singletons, and lifespan shutdown closes the tracer provider.
    return create_app(Settings(database_url=test_database_url))


@pytest.fixture(scope="session")
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
