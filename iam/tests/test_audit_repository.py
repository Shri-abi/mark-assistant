from sqlalchemy import update
from test_audit import draft

from mark_iam.db import create_schema, make_engine, make_session_factory
from mark_iam.db.audit_repository import AuditAppendConflict, SqlAuditRepository
from mark_iam.db.models import AuditEventRecord


async def test_repository_persists_and_verifies_chain() -> None:
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    await create_schema(engine)
    repository = SqlAuditRepository(make_session_factory(engine))

    first = await repository.append(draft(1))
    second = await repository.append(draft(2))

    assert second.previous_hash == first.event_hash
    assert await repository.read_all() == (first, second)
    assert await repository.verify()
    await engine.dispose()


async def test_repository_rejects_duplicate_event_id() -> None:
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    await create_schema(engine)
    repository = SqlAuditRepository(make_session_factory(engine))
    await repository.append(draft(1))

    try:
        await repository.append(draft(1))
    except AuditAppendConflict:
        pass
    else:
        raise AssertionError("duplicate audit event was accepted")
    await engine.dispose()


async def test_repository_detects_persisted_tampering() -> None:
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    await create_schema(engine)
    sessions = make_session_factory(engine)
    repository = SqlAuditRepository(sessions)
    await repository.append(draft(1))

    async with sessions() as session, session.begin():
        await session.execute(update(AuditEventRecord).values(reason="tampered"))

    assert not await repository.verify()
    await engine.dispose()
