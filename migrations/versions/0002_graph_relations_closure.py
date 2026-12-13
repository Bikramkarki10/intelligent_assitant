"""Graph build: instrument relations, exceptions, closure.

* ``node_edge.edge_type`` gets its vocabulary as a CHECK constraint;
* ``instrument.status`` is checked against the provision statuses, so a
  repealed-but-saved instrument is ``saved``;
* ``instrument_edge``: amends / repeals / saved_by (and refers_to, for a
  reference to a whole instrument), with the provision it came from;
* ``graph_exception``: references and citations the build could not resolve.
  They are recorded, never dropped;
* ``node_closure``: for each node, the nodes reachable within depth 3,
  computed for one ``index_snapshot``; the snapshot now counts what it covers.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = """
ALTER TABLE node_edge ADD CONSTRAINT ck_node_edge_type CHECK (edge_type IN (
    'parent', 'refers_to', 'defines', 'proviso_of', 'exception_to',
    'explanation_of', 'penalty_for', 'schedule_of'
));

ALTER TABLE instrument ADD CONSTRAINT ck_instrument_status CHECK (status IN (
    'draft_bill', 'enacted', 'in_force', 'amended', 'repealed', 'saved'
));

CREATE TABLE instrument_edge (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    from_instrument uuid NOT NULL REFERENCES instrument (id),
    to_instrument   uuid NOT NULL REFERENCES instrument (id),
    edge_type       text NOT NULL,
    source_node     uuid REFERENCES provision_node (id),
    note            text,
    CONSTRAINT ck_instrument_edge_type CHECK (edge_type IN (
        'amends', 'repeals', 'saved_by', 'refers_to'
    )),
    CONSTRAINT uq_instrument_edge UNIQUE (from_instrument, to_instrument, edge_type)
);

CREATE TABLE graph_exception (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    instrument_id uuid NOT NULL REFERENCES instrument (id),
    node_id       uuid REFERENCES provision_node (id),
    kind          text NOT NULL,
    surface       text NOT NULL,
    detail        text,
    created_at    timestamptz DEFAULT now(),
    CONSTRAINT ck_graph_exception_kind CHECK (kind IN (
        'unresolved_reference', 'external_reference', 'unresolved_instrument'
    ))
);
CREATE INDEX ix_graph_exception_instrument ON graph_exception (instrument_id);

ALTER TABLE index_snapshot ADD COLUMN node_count int;
ALTER TABLE index_snapshot ADD COLUMN closure_count int;
ALTER TABLE index_snapshot ADD CONSTRAINT ck_index_snapshot_status
    CHECK (status IN ('building', 'published', 'superseded'));

CREATE TABLE node_closure (
    snapshot_id  uuid NOT NULL REFERENCES index_snapshot (id),
    node_id      uuid NOT NULL REFERENCES provision_node (id),
    reachable_id uuid NOT NULL REFERENCES provision_node (id),
    depth        smallint NOT NULL,
    CONSTRAINT pk_node_closure PRIMARY KEY (snapshot_id, node_id, reachable_id),
    CONSTRAINT ck_node_closure_depth CHECK (depth BETWEEN 1 AND 3),
    CONSTRAINT ck_node_closure_not_self CHECK (node_id <> reachable_id)
);
"""

DOWNGRADE = """
DROP TABLE node_closure;
ALTER TABLE index_snapshot DROP CONSTRAINT ck_index_snapshot_status;
ALTER TABLE index_snapshot DROP COLUMN closure_count;
ALTER TABLE index_snapshot DROP COLUMN node_count;
DROP TABLE graph_exception;
DROP TABLE instrument_edge;
ALTER TABLE instrument DROP CONSTRAINT ck_instrument_status;
ALTER TABLE node_edge DROP CONSTRAINT ck_node_edge_type;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
