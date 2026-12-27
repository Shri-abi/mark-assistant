from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from mark_iam.domain.identifiers import EntityId
from mark_iam.services.audit import GENESIS_HASH, AuditDraft, chain_event, verify_chain


def draft(sequence: int) -> AuditDraft:
    return AuditDraft(
        event_id=EntityId(f"evt_{sequence:08d}"),
        occurred_at=datetime(2026, 9, 1, tzinfo=UTC) + timedelta(seconds=sequence),
        actor_id=EntityId("usr_12345678"),
        action="memory.read",
        reason="allowed",
        correlation_id=f"corr_{sequence:08d}",
        resource_id=EntityId("res_12345678"),
        decision="allow",
        details={"channel": "desktop", "risk": 10},
    )


def test_audit_chain_is_deterministic_and_verifiable() -> None:
    first = chain_event(draft(1))
    second = chain_event(draft(2), first.event_hash)

    assert first.previous_hash == GENESIS_HASH
    assert chain_event(draft(1)).event_hash == first.event_hash
    assert verify_chain((first, second))


def test_audit_chain_detects_content_tampering() -> None:
    first = chain_event(draft(1))
    second = chain_event(draft(2), first.event_hash)
    tampered = replace(second, draft=replace(second.draft, reason="allowed_after_tamper"))

    assert not verify_chain((first, tampered))


def test_audit_chain_detects_reordering_and_duplicate_ids() -> None:
    first = chain_event(draft(1))
    second = chain_event(draft(2), first.event_hash)
    duplicate = chain_event(draft(1), second.event_hash)

    assert not verify_chain((second, first))
    assert not verify_chain((first, second, duplicate))


@pytest.mark.parametrize(
    "secret_key",
    ["password", "refresh_token", "Access_Token", "recovery_code", "challenge"],
)
def test_audit_rejects_secret_bearing_fields(secret_key: str) -> None:
    with pytest.raises(ValueError, match="forbidden secret"):
        replace(draft(1), details={secret_key: "must-not-be-logged"})
