"""Create graph, policy, entitlement, and audit tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260902_01"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "entities",
        sa.Column("id", sa.String(161), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("attributes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("security_version", sa.Integer(), nullable=False),
        sa.CheckConstraint("security_version >= 1", name="ck_entity_security_version"),
    )
    op.create_index("ix_entities_kind", "entities", ["kind"])
    op.create_index("ix_entities_state", "entities", ["state"])

    op.create_table(
        "relationships",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("subject_id", sa.String(161), nullable=False),
        sa.Column("relation", sa.String(64), nullable=False),
        sa.Column("object_id", sa.String(161), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("subject_id <> object_id", name="ck_relationship_not_self"),
        sa.ForeignKeyConstraint(["subject_id"], ["entities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["object_id"], ["entities.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("subject_id", "relation", "object_id", name="uq_relationship_tuple"),
    )
    op.create_index("ix_relationship_object_relation", "relationships", ["object_id", "relation"])

    op.create_table(
        "permissions",
        sa.Column("action", sa.String(160), primary_key=True),
        sa.Column("minimum_assurance", sa.Integer(), nullable=False),
        sa.Column("max_auth_age_seconds", sa.Integer(), nullable=True),
        sa.Column("allowed_purposes", sa.JSON(), nullable=False),
        sa.Column("sensitive", sa.Boolean(), nullable=False),
        sa.CheckConstraint("minimum_assurance BETWEEN 1 AND 3", name="ck_permission_assurance"),
        sa.CheckConstraint(
            "max_auth_age_seconds IS NULL OR max_auth_age_seconds > 0",
            name="ck_permission_auth_age",
        ),
    )

    op.create_table(
        "entitlements",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("principal_id", sa.String(161), nullable=False),
        sa.Column("action", sa.String(160), nullable=False),
        sa.Column("resource_id", sa.String(161), nullable=False),
        sa.Column("effect", sa.String(8), nullable=False),
        sa.Column("purposes", sa.JSON(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("effect IN ('allow', 'deny')", name="ck_entitlement_effect"),
        sa.CheckConstraint(
            "valid_from IS NULL OR valid_until IS NULL OR valid_from < valid_until",
            name="ck_entitlement_interval",
        ),
        sa.ForeignKeyConstraint(["principal_id"], ["entities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resource_id"], ["entities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["action"], ["permissions.action"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_entitlement_lookup", "entitlements", ["principal_id", "action", "resource_id"]
    )

    op.create_table(
        "audit_events",
        sa.Column("sequence", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.String(161), nullable=False, unique=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.String(161), nullable=False),
        sa.Column("action", sa.String(160), nullable=False),
        sa.Column("resource_id", sa.String(161), nullable=True),
        sa.Column("decision", sa.String(32), nullable=True),
        sa.Column("reason", sa.String(96), nullable=False),
        sa.Column("correlation_id", sa.String(128), nullable=False),
        sa.Column("details_json", sa.Text(), nullable=False),
        sa.Column("previous_hash", sa.String(64), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False, unique=True),
        sa.CheckConstraint("length(previous_hash) = 64", name="ck_audit_previous_hash"),
        sa.CheckConstraint("length(event_hash) = 64", name="ck_audit_event_hash"),
    )
    for column in ("actor_id", "action", "resource_id", "correlation_id"):
        op.create_index(f"ix_audit_events_{column}", "audit_events", [column])


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("entitlements")
    op.drop_table("permissions")
    op.drop_table("relationships")
    op.drop_table("entities")
