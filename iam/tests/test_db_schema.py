from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError

from mark_iam.db import create_schema, make_engine, make_session_factory
from mark_iam.db.models import EntityRecord, RelationshipRecord


@pytest.mark.asyncio
async def test_sqlite_enforces_relationship_foreign_keys() -> None:
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    await create_schema(engine)
    sessions = make_session_factory(engine)

    async with sessions() as session:
        session.add(
            RelationshipRecord(
                subject_id="usr_12345678",
                relation="member_of",
                object_id="grp_12345678",
                created_at=datetime.now(UTC),
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()

    await engine.dispose()


@pytest.mark.asyncio
async def test_database_rejects_duplicate_relationship_tuple() -> None:
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    await create_schema(engine)
    sessions = make_session_factory(engine)

    async with sessions() as session:
        session.add_all(
            [
                EntityRecord(
                    id="usr_12345678",
                    kind="human",
                    state="active",
                    attributes={},
                    created_at=datetime.now(UTC),
                    security_version=1,
                ),
                EntityRecord(
                    id="grp_12345678",
                    kind="group",
                    state="active",
                    attributes={},
                    created_at=datetime.now(UTC),
                    security_version=1,
                ),
            ]
        )
        await session.commit()
        relationship = {
            "subject_id": "usr_12345678",
            "relation": "member_of",
            "object_id": "grp_12345678",
            "created_at": datetime.now(UTC),
        }
        session.add_all([RelationshipRecord(**relationship), RelationshipRecord(**relationship)])
        with pytest.raises(IntegrityError):
            await session.commit()

    await engine.dispose()
