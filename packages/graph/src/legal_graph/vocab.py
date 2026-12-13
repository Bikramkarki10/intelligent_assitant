"""Controlled vocabularies.

The database enforces these with CHECK constraints (see the initial Alembic
migration). These tuples mirror them for application code and tests; the
migration is the source of truth and deliberately does not import this module.
"""

from typing import Final

PROVISION_KINDS: Final = (
    "part",
    "chapter",
    "section",
    "subsection",
    "clause",
    "subclause",
    "proviso",
    "explanation",
    "schedule",
)

PROVISION_STATUSES: Final = (
    "draft_bill",
    "enacted",
    "in_force",
    "amended",
    "repealed",
    "saved",
)

URN_VERSION_SEPARATOR: Final = "@"
"""A provision URN is ``<work urn>@<version>``. Rows sharing the part before the
separator are versions of one provision and must not have overlapping
``in_force`` ranges."""


def urn_without_version(urn: str) -> str:
    """Mirror of the database expression ``split_part(urn, '@', 1)``."""
    return urn.split(URN_VERSION_SEPARATOR, 1)[0]


NODE_EDGE_TYPES: Final = (
    "parent",
    "refers_to",
    "defines",
    "proviso_of",
    "exception_to",
    "explanation_of",
    "penalty_for",
    "schedule_of",
)

INSTRUMENT_EDGE_TYPES: Final = ("amends", "repeals", "saved_by", "refers_to")

GRAPH_EXCEPTION_KINDS: Final = (
    "unresolved_reference",
    "external_reference",
    "unresolved_instrument",
)

CLOSURE_EDGE_TYPES: Final = (
    "parent",
    "defines",
    "refers_to",
    "proviso_of",
    "exception_to",
    "penalty_for",
    "schedule_of",
)
"""Edges the depth-3 closure walks. ``refers_to`` is followed forwards only (a
provision needs what it cites, not everything that cites it); the others are
followed both ways (a section needs its children and its provisos)."""

CLOSURE_DEPTH: Final = 3

INSTRUMENT_RANKS: Final = {
    "constitution": 1,
    "act": 2,
    "ordinance": 2,
    "rules": 3,
    "regulation": 3,
    "directive": 4,
    "circular": 5,
}
"""Lower is higher in the hierarchy of norms."""
