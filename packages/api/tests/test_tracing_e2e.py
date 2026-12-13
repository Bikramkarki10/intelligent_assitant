"""One API request produces one trace that arrives, end to end, in the collector.

The client sends a W3C ``traceparent`` with a fresh trace id. The request goes
through the FastAPI instrumentation and the SQLAlchemy instrumentation, is
exported over OTLP/HTTP to the docker-compose collector, and the collector's
file exporter writes it to ``.otel-data/traces.jsonl``. The test finds both the
server span and the database span of that trace in that file.
"""

import json
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider

TRACES_FILE = Path(__file__).resolve().parents[3] / ".otel-data" / "traces.jsonl"
SERVER, CLIENT = 2, 3  # OTLP SpanKind values


def spans_in_collector(trace_id: str) -> list[dict[str, Any]]:
    if not TRACES_FILE.exists():
        return []
    found: list[dict[str, Any]] = []
    for line in TRACES_FILE.read_text(encoding="utf-8").splitlines():
        if trace_id not in line:
            continue
        for resource_spans in json.loads(line)["resourceSpans"]:
            attributes = {
                a["key"]: a["value"].get("stringValue")
                for a in resource_spans["resource"]["attributes"]
            }
            for scope_spans in resource_spans["scopeSpans"]:
                found.extend(
                    {**span, "service.name": attributes.get("service.name")}
                    for span in scope_spans["spans"]
                    if span["traceId"] == trace_id
                )
    return found


def test_request_trace_reaches_collector(app: FastAPI, client: TestClient) -> None:
    trace_id = secrets.token_hex(16)
    parent_span_id = secrets.token_hex(8)

    response = client.get("/readyz", headers={"traceparent": f"00-{trace_id}-{parent_span_id}-01"})
    assert response.status_code == 200

    provider: TracerProvider = app.state.tracer_provider
    assert provider.force_flush(timeout_millis=10_000)

    deadline = time.monotonic() + 20
    spans = spans_in_collector(trace_id)
    while time.monotonic() < deadline and not ({SERVER, CLIENT} <= {s["kind"] for s in spans}):
        time.sleep(0.25)
        spans = spans_in_collector(trace_id)

    assert spans, f"trace {trace_id} never reached the collector ({TRACES_FILE})"
    server = [s for s in spans if s["kind"] == SERVER]
    database = [s for s in spans if s["kind"] == CLIENT and s["name"].startswith("SELECT")]
    assert len(server) == 1, spans
    assert server[0]["parentSpanId"] == parent_span_id
    assert server[0]["service.name"] == "legal-api"
    assert server[0]["name"] == "GET /readyz"
    assert database, f"no database span in trace {trace_id}: {spans}"
