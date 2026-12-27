"""Cycle-safe, explainable identity relationship graph."""

from __future__ import annotations

from collections import defaultdict, deque

from mark_iam.domain.identifiers import EntityId
from mark_iam.domain.models import Entity, Relationship


class IdentityGraph:
    """In-memory graph used by the pure policy domain.

    Persistence adapters will reconstruct this graph from authoritative tuples.
    """

    def __init__(self) -> None:
        self._entities: dict[EntityId, Entity] = {}
        self._outgoing: dict[EntityId, list[Relationship]] = defaultdict(list)

    def add_entity(self, entity: Entity) -> None:
        if entity.id in self._entities:
            raise ValueError(f"duplicate entity: {entity.id}")
        self._entities[entity.id] = entity

    def get_entity(self, entity_id: EntityId) -> Entity | None:
        return self._entities.get(entity_id)

    def add_relationship(self, relationship: Relationship) -> None:
        if relationship.subject not in self._entities or relationship.object not in self._entities:
            raise ValueError("relationship endpoints must exist")
        if relationship in self._outgoing[relationship.subject]:
            raise ValueError("duplicate relationship")
        self._outgoing[relationship.subject].append(relationship)

    def find_path(
        self,
        start: EntityId,
        target: EntityId,
        *,
        allowed_relations: frozenset[str],
        max_depth: int = 8,
    ) -> tuple[Relationship, ...] | None:
        if max_depth < 1 or max_depth > 32:
            raise ValueError("max_depth must be between 1 and 32")
        if start == target:
            return ()
        if start not in self._entities or target not in self._entities:
            return None

        queue: deque[tuple[EntityId, tuple[Relationship, ...], frozenset[EntityId]]] = deque()
        queue.append((start, (), frozenset({start})))
        while queue:
            node, path, visited = queue.popleft()
            if len(path) >= max_depth:
                continue
            for edge in self._outgoing.get(node, ()):
                if edge.relation not in allowed_relations or edge.object in visited:
                    continue
                next_path = (*path, edge)
                if edge.object == target:
                    return next_path
                queue.append((edge.object, next_path, visited | {edge.object}))
        return None
