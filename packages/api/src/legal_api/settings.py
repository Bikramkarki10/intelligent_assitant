"""API settings, read from the environment."""

from legal_graph.db import DEFAULT_DATABASE_URL
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = DEFAULT_DATABASE_URL
    service_name: str = "legal-api"
    # OTLP/HTTP base endpoint of the collector; "/v1/traces" is appended.
    otel_exporter_otlp_endpoint: str = "http://localhost:4318"
