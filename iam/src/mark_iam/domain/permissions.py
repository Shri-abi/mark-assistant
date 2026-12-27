"""Stable action vocabulary and assurance requirements."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta

_ACTION_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$")
_PURPOSE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$")


@dataclass(frozen=True, slots=True)
class Permission:
    action: str
    minimum_assurance: int = 1
    max_auth_age: timedelta | None = None
    allowed_purposes: frozenset[str] = frozenset()
    sensitive: bool = False

    def __post_init__(self) -> None:
        if not _ACTION_PATTERN.fullmatch(self.action):
            raise ValueError("action must use a resource.action vocabulary")
        if self.minimum_assurance not in {1, 2, 3}:
            raise ValueError("minimum assurance must be 1, 2, or 3")
        if self.max_auth_age is not None and self.max_auth_age.total_seconds() <= 0:
            raise ValueError("max_auth_age must be positive")
        if any(not _PURPOSE_PATTERN.fullmatch(purpose) for purpose in self.allowed_purposes):
            raise ValueError("invalid allowed purpose")


def validate_purpose(purpose: str) -> None:
    if not _PURPOSE_PATTERN.fullmatch(purpose):
        raise ValueError("purpose must be a stable dotted name")
