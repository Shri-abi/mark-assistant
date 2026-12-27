"""Identity graph entities and relationships."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from mark_iam.domain.identifiers import EntityId

_RELATION_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


class EntityKind(StrEnum):
    HUMAN = "human"
    WORKLOAD = "workload"
    DEVICE = "device"
    CLIENT = "client"
    GROUP = "group"
    RESOURCE = "resource"
    SESSION = "session"
    EXTERNAL_IDENTITY = "external_identity"


class LifecycleState(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DISABLED = "disabled"
    DELETED = "deleted"


Attribute = tuple[str, str]


@dataclass(frozen=True, slots=True)
class Entity:
    id: EntityId
    kind: EntityKind
    state: LifecycleState = LifecycleState.ACTIVE
    attributes: tuple[Attribute, ...] = ()
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    security_version: int = 1

    def __post_init__(self) -> None:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.security_version < 1:
            raise ValueError("security_version must be positive")
        keys = [key for key, _ in self.attributes]
        if len(keys) != len(set(keys)):
            raise ValueError("entity attributes must have unique keys")


@dataclass(frozen=True, slots=True)
class Relationship:
    subject: EntityId
    relation: str
    object: EntityId
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if not _RELATION_PATTERN.fullmatch(self.relation):
            raise ValueError("invalid relationship name")
        if self.subject == self.object:
            raise ValueError("self relationships are not allowed")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
