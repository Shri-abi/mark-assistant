"""Persistence boundary for the append-only audit chain."""

from __future__ import annotations

import json
from datetime import UTC

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mark_iam.db.models import AuditEventRecord
from mark_iam.domain.identifiers import EntityId
from mark_iam.services.audit import GENESIS_HASH, AuditDraft, AuditEvent, chain_event, verify_chain


class AuditAppendConflict(RuntimeError):
    """Raised when an event cannot be appended to the current chain head."""


class SqlAuditRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def append(self, draft: AuditDraft) -> AuditEvent:
        """Atomically append a draft using the current persisted chain head."""

        async with self._sessions() as session, session.begin():
            latest = await session.scalar(
                select(AuditEventRecord).order_by(AuditEventRecord.sequence.desc()).limit(1)
            )
            event = chain_event(draft, latest.event_hash if latest else GENESIS_HASH)
            session.add(self._to_record(event))
            try:
                await session.flush()
            except IntegrityError as error:
                message = "audit event conflicts with the persisted chain"
                raise AuditAppendConflict(message) from error
        return event

    async def read_all(self) -> tuple[AuditEvent, ...]:
        async with self._sessions() as session:
            records = (
                await session.scalars(
                    select(AuditEventRecord).order_by(AuditEventRecord.sequence.asc())
                )
            ).all()
        return tuple(self._to_event(record) for record in records)

    async def verify(self) -> bool:
        return verify_chain(await self.read_all())

    @staticmethod
    def _to_record(event: AuditEvent) -> AuditEventRecord:
        draft = event.draft
        return AuditEventRecord(
            event_id=str(draft.event_id),
            occurred_at=draft.occurred_at,
            actor_id=str(draft.actor_id),
            action=draft.action,
            resource_id=str(draft.resource_id) if draft.resource_id else None,
            decision=draft.decision,
            reason=draft.reason,
            correlation_id=draft.correlation_id,
            details_json=json.dumps(dict(draft.details), sort_keys=True, separators=(",", ":")),
            previous_hash=event.previous_hash,
            event_hash=event.event_hash,
        )

    @staticmethod
    def _to_event(record: AuditEventRecord) -> AuditEvent:
        occurred_at = record.occurred_at
        if occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=UTC)
        draft = AuditDraft(
            event_id=EntityId(record.event_id),
            occurred_at=occurred_at,
            actor_id=EntityId(record.actor_id),
            action=record.action,
            reason=record.reason,
            correlation_id=record.correlation_id,
            resource_id=EntityId(record.resource_id) if record.resource_id else None,
            decision=record.decision,
            details=json.loads(record.details_json),
        )
        return AuditEvent(
            draft=draft,
            previous_hash=record.previous_hash,
            event_hash=record.event_hash,
        )
