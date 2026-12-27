"""Opaque identifiers used at domain boundaries."""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import uuid4

_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,31}_[A-Za-z0-9_-]{8,128}$")


@dataclass(frozen=True, slots=True, order=True)
class EntityId:
    """Stable opaque identifier; display names and emails are never identifiers."""

    value: str

    def __post_init__(self) -> None:
        if not _ID_PATTERN.fullmatch(self.value):
            raise ValueError("entity identifier must be a valid opaque prefixed identifier")

    @classmethod
    def new(cls, prefix: str) -> EntityId:
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,31}", prefix):
            raise ValueError("invalid entity identifier prefix")
        return cls(f"{prefix}_{uuid4().hex}")

    def __str__(self) -> str:
        return self.value
