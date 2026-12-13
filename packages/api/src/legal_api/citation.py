"""``GET /citation/resolve``: a lookup, with no model on the path.

* 200: the provision in force on ``as_of``, its closure, its citation labels
  and its source anchor;
* 300: the citation fits several provisions; the candidates, none chosen;
* 404: nothing fits (the reason says why);
* 422: a malformed ``as_of``.

The citation index is built once and cached on the app; it is rebuilt when a
new index snapshot is published.
"""

import threading
from datetime import UTC, date, datetime, time
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from legal_graph.citation import Ambiguous, Unresolved, format
from legal_graph.citation_index import CitationIndex, load_index
from legal_graph.citation_service import resolve, to_json
from legal_graph.models import IndexSnapshot
from sqlalchemy import Connection, Engine, select

router = APIRouter(prefix="/citation", tags=["citation"])
_lock = threading.Lock()


def _as_of(value: str | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), time(), tzinfo=UTC)
        moment = datetime.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(422, f"as_of must be an ISO date or date-time: {value!r}") from exc
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _index(request: Request, conn: Connection) -> CitationIndex:
    """The cached index, rebuilt when the published snapshot changes."""
    published = conn.execute(
        select(IndexSnapshot.id).where(IndexSnapshot.status == "published")
    ).scalar_one_or_none()
    cached: CitationIndex | None = getattr(request.app.state, "citation_index", None)
    if cached is not None and cached.snapshot == published:
        return cached
    with _lock:
        cached = getattr(request.app.state, "citation_index", None)
        if cached is None or cached.snapshot != published:
            cached = load_index(conn)
            request.app.state.citation_index = cached
    return cached


@router.get("/resolve", response_model=None)
def resolve_citation(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=500, description="The citation")],
    as_of: Annotated[str | None, Query(description="ISO date; default: now")] = None,
    instrument: Annotated[str | None, Query(description="Governing instrument URN")] = None,
    from_: Annotated[
        str | None, Query(alias="from", description="URN of the citing provision")
    ] = None,
) -> dict[str, Any] | JSONResponse:
    moment = _as_of(as_of)
    engine: Engine = request.app.state.engine
    with engine.connect() as conn:
        index = _index(request, conn)
        result = resolve(conn, index, q, as_of=moment, instrument=instrument, from_urn=from_)
    if isinstance(result, Ambiguous):
        candidates = []
        for ref in result.candidates:
            meta = index.version(ref.instrument, ref.address, moment)
            if meta is not None:
                candidates.append(
                    {
                        "urn": meta.urn,
                        "instrument": ref.instrument,
                        "citation": {lang: format(meta, lang, "full") for lang in ("ne", "en")},
                    }
                )
        return JSONResponse(
            {"status": "ambiguous", "reason": result.reason, "candidates": candidates},
            status_code=300,
        )
    if isinstance(result, Unresolved):
        return JSONResponse({"status": "unresolved", "reason": result.reason}, status_code=404)
    return {"status": "resolved", **to_json(result)}
