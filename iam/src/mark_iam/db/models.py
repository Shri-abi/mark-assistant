"""Normalized persistence schema for graph, policy, and audit records."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from mark_iam.db.base import Base


class EntityRecord(Base):
    __tablename__ = "entities"

    id: Mapped[str] = mapped_column(String(161), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    attributes: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    security_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __table_args__ = (CheckConstraint("security_version >= 1", name="ck_entity_security_version"),)


class RelationshipRecord(Base):
    __tablename__ = "relationships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    relation: Mapped[str] = mapped_column(String(64), nullable=False)
    object_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("subject_id", "relation", "object_id", name="uq_relationship_tuple"),
        CheckConstraint("subject_id <> object_id", name="ck_relationship_not_self"),
        Index("ix_relationship_object_relation", "object_id", "relation"),
    )


class PermissionRecord(Base):
    __tablename__ = "permissions"

    action: Mapped[str] = mapped_column(String(160), primary_key=True)
    minimum_assurance: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_auth_age_seconds: Mapped[int | None] = mapped_column(Integer)
    allowed_purposes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (
        CheckConstraint("minimum_assurance BETWEEN 1 AND 3", name="ck_permission_assurance"),
        CheckConstraint(
            "max_auth_age_seconds IS NULL OR max_auth_age_seconds > 0",
            name="ck_permission_auth_age",
        ),
    )


class EntitlementRecord(Base):
    __tablename__ = "entitlements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    principal_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(
        ForeignKey("permissions.action", ondelete="CASCADE"), nullable=False
    )
    resource_id: Mapped[str] = mapped_column(
        ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    effect: Mapped[str] = mapped_column(String(8), nullable=False)
    purposes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("effect IN ('allow', 'deny')", name="ck_entitlement_effect"),
        CheckConstraint(
            "valid_from IS NULL OR valid_until IS NULL OR valid_from < valid_until",
            name="ck_entitlement_interval",
        ),
        Index("ix_entitlement_lookup", "principal_id", "action", "resource_id"),
    )


class AuditEventRecord(Base):
    __tablename__ = "audit_events"

    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(161), nullable=False, unique=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(161), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    resource_id: Mapped[str | None] = mapped_column(String(161), index=True)
    decision: Mapped[str | None] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(String(96), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    details_json: Mapped[str] = mapped_column(Text, nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    __table_args__ = (
        CheckConstraint("length(previous_hash) = 64", name="ck_audit_previous_hash"),
        CheckConstraint("length(event_hash) = 64", name="ck_audit_event_hash"),
    )
