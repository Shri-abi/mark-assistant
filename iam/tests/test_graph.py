from datetime import UTC, datetime

import pytest

from mark_iam.domain.graph import IdentityGraph
from mark_iam.domain.identifiers import EntityId
from mark_iam.domain.models import Entity, EntityKind, Relationship


def entity(value: str, kind: EntityKind) -> Entity:
    return Entity(EntityId(value), kind, created_at=datetime(2026, 9, 1, tzinfo=UTC))


def test_graph_returns_explainable_nested_path() -> None:
    graph = IdentityGraph()
    user = entity("usr_12345678", EntityKind.HUMAN)
    team = entity("grp_12345678", EntityKind.GROUP)
    admins = entity("grp_abcdefgh", EntityKind.GROUP)
    for item in (user, team, admins):
        graph.add_entity(item)
    graph.add_relationship(Relationship(user.id, "member_of", team.id))
    graph.add_relationship(Relationship(team.id, "member_of", admins.id))

    path = graph.find_path(user.id, admins.id, allowed_relations=frozenset({"member_of"}))

    assert path is not None
    assert [edge.relation for edge in path] == ["member_of", "member_of"]
    assert [edge.object for edge in path] == [team.id, admins.id]


def test_graph_never_traverses_unapproved_relationship_types() -> None:
    graph = IdentityGraph()
    user = entity("usr_12345678", EntityKind.HUMAN)
    device = entity("dev_12345678", EntityKind.DEVICE)
    for item in (user, device):
        graph.add_entity(item)
    graph.add_relationship(Relationship(user.id, "owns", device.id))

    assert graph.find_path(user.id, device.id, allowed_relations=frozenset({"member_of"})) is None


def test_graph_is_cycle_safe() -> None:
    graph = IdentityGraph()
    user = entity("usr_12345678", EntityKind.HUMAN)
    group_a = entity("grp_12345678", EntityKind.GROUP)
    group_b = entity("grp_abcdefgh", EntityKind.GROUP)
    missing = EntityId("grp_87654321")
    for item in (user, group_a, group_b):
        graph.add_entity(item)
    graph.add_relationship(Relationship(user.id, "member_of", group_a.id))
    graph.add_relationship(Relationship(group_a.id, "member_of", group_b.id))
    graph.add_relationship(Relationship(group_b.id, "member_of", group_a.id))

    assert graph.find_path(user.id, missing, allowed_relations=frozenset({"member_of"})) is None


def test_relationship_requires_existing_endpoints() -> None:
    graph = IdentityGraph()
    user = entity("usr_12345678", EntityKind.HUMAN)
    graph.add_entity(user)

    with pytest.raises(ValueError, match="endpoints"):
        graph.add_relationship(Relationship(user.id, "member_of", EntityId("grp_12345678")))
