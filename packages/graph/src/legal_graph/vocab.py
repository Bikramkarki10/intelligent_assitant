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
