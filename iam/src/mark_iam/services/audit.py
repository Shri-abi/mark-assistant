"""Canonical, hash-chained security audit events."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType

from mark_iam.domain.identifiers import EntityId

GENESIS_HASH = "0" * 64
_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_FORBIDDEN_DETAIL_KEYS = frozenset(
    {
        "access_token",
        "authorization_code",
        "challenge",
        "client_secret",
        "password",
        "recovery_code",
        "refresh_token",
        "secret",
        "session_cookie",
    }
)


@dataclass(frozen=True, slots=True)
class AuditDraft:
    event_id: EntityId
    occurred_at: datetime
    actor_id: EntityId
    action: str
    reason: str
    correlation_id: str
    resource_id: EntityId | None = None
    decision: str | None = None
    details: Mapping[str, str | int | bool | None] = MappingProxyType({})

    def __post_init__(self) -> None:
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")
        lowered = {key.casefold() for key in self.details}
        forbidden = lowered & _FORBIDDEN_DETAIL_KEYS
        if forbidden:
            raise ValueError(f"audit details contain forbidden secret fields: {sorted(forbidden)}")


@dataclass(frozen=True, slots=True)
class AuditEvent:
    draft: AuditDraft
    previous_hash: str
    event_hash: str


def canonical_payload(draft: AuditDraft, previous_hash: str) -> bytes:
    if not _HASH_PATTERN.fullmatch(previous_hash):
        raise ValueError("previous hash is invalid")
    payload = {
        "action": draft.action,
        "actor_id": str(draft.actor_id),
        "correlation_id": draft.correlation_id,
        "decision": draft.decision,
        "details": dict(sorted(draft.details.items())),
        "event_id": str(draft.event_id),
        "occurred_at": draft.occurred_at.isoformat(),
        "previous_hash": previous_hash,
        "reason": draft.reason,
        "resource_id": str(draft.resource_id) if draft.resource_id else None,
        "schema": "mark.audit.v1",
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def chain_event(draft: AuditDraft, previous_hash: str = GENESIS_HASH) -> AuditEvent:
    digest = hashlib.sha256(
        b"MARK-AUDIT-V1\x00" + canonical_payload(draft, previous_hash)
    ).hexdigest()
    return AuditEvent(draft=draft, previous_hash=previous_hash, event_hash=digest)


def verify_chain(events: Sequence[AuditEvent]) -> bool:
    expected_previous = GENESIS_HASH
    seen_ids: set[EntityId] = set()
    for event in events:
        if event.draft.event_id in seen_ids or event.previous_hash != expected_previous:
            return False
        expected = chain_event(event.draft, expected_previous)
        if event.event_hash != expected.event_hash:
            return False
        seen_ids.add(event.draft.event_id)
        expected_previous = event.event_hash
    return True
