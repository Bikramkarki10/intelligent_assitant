"""Initial schema: documents, instruments, provision graph, index snapshots.

Every integrity rule in this milestone lives here, in the database, not in
application code:

* extensions ltree, vector, pg_search (and btree_gist, which the exclusion
  constraint needs so a GiST index can compare ``text`` with ``=``);
* an exclusion constraint so no two versions of one provision have
  overlapping ``in_force`` ranges. A provision URN is ``<work>@<version>``;
  the "urn without version" is ``split_part(urn, '@', 1)``;
* CHECK constraints on ``provision_node.kind`` and ``provision_node.status``;
* GiST on ``path``, btree on ``urn``, btree on ``(instrument_id, path)``.

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


UPGRADE = """
CREATE EXTENSION IF NOT EXISTS ltree;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_search;
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE source_document (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sha256            text NOT NULL,
    storage_uri       text,
    source_authority  text,
    retrieved_at      timestamptz,
    page_count        int,
    original_filename text,
    CONSTRAINT uq_source_document_sha256 UNIQUE (sha256)
);

CREATE TABLE instrument (
    id                        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    urn                       text NOT NULL,
    instrument_type           text NOT NULL,
    title_ne                  text,
    title_en                  text,
    year_bs                   int,
    year_ad                   int,
    jurisdiction_tier         text NOT NULL,
    instrument_rank           int  NOT NULL,
    status                    text NOT NULL,
    source_document_id        uuid REFERENCES source_document (id),
    enacted_on                date,
    repealed_on               date,
    repealed_by_instrument_id uuid REFERENCES instrument (id),
    CONSTRAINT uq_instrument_urn UNIQUE (urn)
);

CREATE TABLE provision_node (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    urn                text NOT NULL,
    instrument_id      uuid NOT NULL REFERENCES instrument (id),
    parent_id          uuid REFERENCES provision_node (id),
    path               ltree NOT NULL,
    kind               text NOT NULL,
    ordinal            text NOT NULL,
    ordinal_normalised int,
    citation_label_ne  text,
    citation_label_en  text,
    text_ne            text,
    text_en            text,
    in_force           tstzrange NOT NULL,
    status             text NOT NULL,
    deferred_to_rules  boolean DEFAULT false,
    source_document_id uuid REFERENCES source_document (id),
    page               int,
    bbox               jsonb,
    text_sha256        text,
    gap_confirmed      boolean DEFAULT false,
    review_state       text DEFAULT 'unreviewed',

    CONSTRAINT ck_provision_node_kind CHECK (kind IN (
        'part', 'chapter', 'section', 'subsection', 'clause',
        'subclause', 'proviso', 'explanation', 'schedule'
    )),
    CONSTRAINT ck_provision_node_status CHECK (status IN (
        'draft_bill', 'enacted', 'in_force', 'amended', 'repealed', 'saved'
    )),
    CONSTRAINT ex_provision_node_version_overlap EXCLUDE USING gist (
        (split_part(urn, '@', 1)) WITH =,
        in_force WITH &&
    )
);

-- The unique btree index on urn is the "btree on urn": one index serves both
-- uniqueness and lookup.
CREATE UNIQUE INDEX ix_provision_node_urn ON provision_node USING btree (urn);
CREATE INDEX ix_provision_node_path ON provision_node USING gist (path);
CREATE INDEX ix_provision_node_instrument_path
    ON provision_node USING btree (instrument_id, path);

CREATE TABLE node_edge (
    id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    from_node uuid NOT NULL REFERENCES provision_node (id),
    to_node   uuid NOT NULL REFERENCES provision_node (id),
    edge_type text NOT NULL,
    note      text,
    CONSTRAINT uq_node_edge_from_to_type UNIQUE (from_node, to_node, edge_type)
);

CREATE TABLE index_snapshot (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at      timestamptz DEFAULT now(),
    graph_checksum  text,
    embedding_model text,
    status          text
);
"""

DOWNGRADE = """
DROP TABLE index_snapshot;
DROP TABLE node_edge;
DROP TABLE provision_node;
DROP TABLE instrument;
DROP TABLE source_document;
"""
# Extensions are left installed on downgrade: other objects in the database
# may depend on them, and CREATE EXTENSION IF NOT EXISTS makes re-upgrade safe.


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
