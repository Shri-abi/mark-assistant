"""Pure, fail-closed, explainable authorization policy contract."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum, StrEnum

from mark_iam.domain.graph import IdentityGraph
from mark_iam.domain.identifiers import EntityId
from mark_iam.domain.models import LifecycleState, Relationship
from mark_iam.domain.permissions import Permission, validate_purpose

_CORRELATION_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_DIGEST_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


class AssuranceLevel(IntEnum):
    AAL1 = 1
    AAL2 = 2
    AAL3 = 3


class Channel(StrEnum):
    DESKTOP = "desktop"
    CLI = "cli"
    VOICE = "voice"
    API = "api"
    BACKGROUND = "background"


class Decision(StrEnum):
    DENY = "deny"
    ALLOW = "allow"
    STEP_UP = "step_up"
    REQUIRE_CONFIRMATION = "require_confirmation"


class Effect(StrEnum):
    ALLOW = "allow"
    DENY = "deny"


class Reason(StrEnum):
    ALLOWED = "allowed"
    SUBJECT_UNKNOWN = "subject_unknown"
    SUBJECT_INACTIVE = "subject_inactive"
    CLIENT_UNKNOWN = "client_unknown"
    CLIENT_INACTIVE = "client_inactive"
    SESSION_UNKNOWN = "session_unknown"
    SESSION_INACTIVE = "session_inactive"
    DEVICE_UNKNOWN = "device_unknown"
    DEVICE_INACTIVE = "device_inactive"
    RESOURCE_UNKNOWN = "resource_unknown"
    RESOURCE_INACTIVE = "resource_inactive"
    ACTION_UNKNOWN = "action_unknown"
    PURPOSE_NOT_ALLOWED = "purpose_not_allowed"
    EXPLICIT_DENY = "explicit_deny"
    NO_ENTITLEMENT = "no_entitlement"
    RISK_TOO_HIGH = "risk_too_high"
    CHANNEL_PROHIBITED = "channel_prohibited"
    ASSURANCE_INSUFFICIENT = "assurance_insufficient"
    AUTHENTICATION_STALE = "authentication_stale"
    TRANSACTION_BINDING_MISSING = "transaction_binding_missing"
    CONFIRMATION_REQUIRED = "confirmation_required"


@dataclass(frozen=True, slots=True)
class RequestContext:
    subject_id: EntityId
    client_id: EntityId
    session_id: EntityId | None
    device_id: EntityId | None
    channel: Channel
    assurance: AssuranceLevel
    authenticated_at: datetime
    correlation_id: str
    risk_score: int = 0
    model_influenced: bool = False

    def __post_init__(self) -> None:
        if self.authenticated_at.tzinfo is None:
            raise ValueError("authenticated_at must be timezone-aware")
        if not _CORRELATION_PATTERN.fullmatch(self.correlation_id):
            raise ValueError("invalid correlation identifier")
        if not 0 <= self.risk_score <= 100:
            raise ValueError("risk_score must be between 0 and 100")


@dataclass(frozen=True, slots=True)
class AuthorizationRequest:
    context: RequestContext
    action: str
    resource_id: EntityId
    purpose: str
    destructive: bool = False
    arguments_digest: str | None = None

    def __post_init__(self) -> None:
        validate_purpose(self.purpose)
        if self.arguments_digest is not None and not _DIGEST_PATTERN.fullmatch(
            self.arguments_digest
        ):
            raise ValueError("arguments_digest must be a lowercase sha256 digest")


@dataclass(frozen=True, slots=True)
class Entitlement:
    principal_id: EntityId
    action: str
    resource_id: EntityId
    effect: Effect = Effect.ALLOW
    purposes: frozenset[str] = frozenset()
    valid_from: datetime | None = None
    valid_until: datetime | None = None

    def __post_init__(self) -> None:
        for purpose in self.purposes:
            validate_purpose(purpose)
        for value in (self.valid_from, self.valid_until):
            if value is not None and value.tzinfo is None:
                raise ValueError("entitlement times must be timezone-aware")
        if self.valid_from and self.valid_until and self.valid_from >= self.valid_until:
            raise ValueError("entitlement validity interval is empty")

    def active_at(self, now: datetime) -> bool:
        return (self.valid_from is None or self.valid_from <= now) and (
            self.valid_until is None or now < self.valid_until
        )


@dataclass(frozen=True, slots=True)
class PolicyResult:
    decision: Decision
    reason: Reason
    correlation_id: str
    policy_version: str
    determining_entitlements: tuple[Entitlement, ...] = ()
    relationship_path: tuple[Relationship, ...] = ()
    obligations: tuple[str, ...] = ()


class PolicyEngine:
    """Reference policy engine with deny precedence and explainable inheritance."""

    INHERITABLE_RELATIONS = frozenset({"member_of", "acts_as"})

    def __init__(
        self,
        *,
        graph: IdentityGraph,
        permissions: tuple[Permission, ...],
        entitlements: tuple[Entitlement, ...],
        policy_version: str = "mark-policy-v1",
        high_risk_threshold: int = 90,
    ) -> None:
        self._graph = graph
        self._permissions = {permission.action: permission for permission in permissions}
        self._entitlements = entitlements
        self._policy_version = policy_version
        self._high_risk_threshold = high_risk_threshold
        if not 1 <= high_risk_threshold <= 100:
            raise ValueError("high_risk_threshold must be between 1 and 100")

    def evaluate(
        self, request: AuthorizationRequest, *, now: datetime | None = None
    ) -> PolicyResult:
        evaluated_at = now or datetime.now(UTC)
        if evaluated_at.tzinfo is None:
            raise ValueError("evaluation time must be timezone-aware")
        context = request.context

        subject = self._graph.get_entity(context.subject_id)
        if subject is None:
            return self._result(request, Decision.DENY, Reason.SUBJECT_UNKNOWN)
        if subject.state is not LifecycleState.ACTIVE:
            return self._result(request, Decision.DENY, Reason.SUBJECT_INACTIVE)
        client = self._graph.get_entity(context.client_id)
        if client is None:
            return self._result(request, Decision.DENY, Reason.CLIENT_UNKNOWN)
        if client.state is not LifecycleState.ACTIVE:
            return self._result(request, Decision.DENY, Reason.CLIENT_INACTIVE)
        if context.session_id is not None:
            session = self._graph.get_entity(context.session_id)
            if session is None:
                return self._result(request, Decision.DENY, Reason.SESSION_UNKNOWN)
            if session.state is not LifecycleState.ACTIVE:
                return self._result(request, Decision.DENY, Reason.SESSION_INACTIVE)
        if context.device_id is not None:
            device = self._graph.get_entity(context.device_id)
            if device is None:
                return self._result(request, Decision.DENY, Reason.DEVICE_UNKNOWN)
            if device.state is not LifecycleState.ACTIVE:
                return self._result(request, Decision.DENY, Reason.DEVICE_INACTIVE)
        resource = self._graph.get_entity(request.resource_id)
        if resource is None:
            return self._result(request, Decision.DENY, Reason.RESOURCE_UNKNOWN)
        if resource.state is not LifecycleState.ACTIVE:
            return self._result(request, Decision.DENY, Reason.RESOURCE_INACTIVE)
        permission = self._permissions.get(request.action)
        if permission is None:
            return self._result(request, Decision.DENY, Reason.ACTION_UNKNOWN)
        if context.risk_score >= self._high_risk_threshold:
            return self._result(request, Decision.DENY, Reason.RISK_TOO_HIGH)
        if permission.sensitive and context.channel is Channel.VOICE:
            return self._result(request, Decision.DENY, Reason.CHANNEL_PROHIBITED)
        if permission.allowed_purposes and request.purpose not in permission.allowed_purposes:
            return self._result(request, Decision.DENY, Reason.PURPOSE_NOT_ALLOWED)

        matches: list[tuple[Entitlement, tuple[Relationship, ...]]] = []
        for entitlement in self._entitlements:
            if (
                entitlement.action != request.action
                or entitlement.resource_id != request.resource_id
                or not entitlement.active_at(evaluated_at)
                or (entitlement.purposes and request.purpose not in entitlement.purposes)
            ):
                continue
            path = self._graph.find_path(
                context.subject_id,
                entitlement.principal_id,
                allowed_relations=self.INHERITABLE_RELATIONS,
            )
            if path is not None:
                matches.append((entitlement, path))

        denies = [
            (entitlement, path)
            for entitlement, path in matches
            if entitlement.effect is Effect.DENY
        ]
        if denies:
            return self._result(
                request,
                Decision.DENY,
                Reason.EXPLICIT_DENY,
                entitlements=tuple(item[0] for item in denies),
                path=denies[0][1],
            )
        allows = [
            (entitlement, path)
            for entitlement, path in matches
            if entitlement.effect is Effect.ALLOW
        ]
        if not allows:
            return self._result(request, Decision.DENY, Reason.NO_ENTITLEMENT)

        determining = tuple(item[0] for item in allows)
        path = allows[0][1]
        if int(context.assurance) < permission.minimum_assurance:
            return self._result(
                request,
                Decision.STEP_UP,
                Reason.ASSURANCE_INSUFFICIENT,
                entitlements=determining,
                path=path,
                obligations=(f"require_aal:{permission.minimum_assurance}",),
            )
        if permission.max_auth_age is not None:
            auth_age = evaluated_at - context.authenticated_at
            if auth_age.total_seconds() < 0 or auth_age > permission.max_auth_age:
                return self._result(
                    request,
                    Decision.STEP_UP,
                    Reason.AUTHENTICATION_STALE,
                    entitlements=determining,
                    path=path,
                    obligations=(f"max_auth_age:{int(permission.max_auth_age.total_seconds())}",),
                )
        if request.destructive:
            if request.arguments_digest is None:
                return self._result(
                    request,
                    Decision.DENY,
                    Reason.TRANSACTION_BINDING_MISSING,
                    entitlements=determining,
                    path=path,
                )
            return self._result(
                request,
                Decision.REQUIRE_CONFIRMATION,
                Reason.CONFIRMATION_REQUIRED,
                entitlements=determining,
                path=path,
                obligations=(f"confirm_digest:{request.arguments_digest}",),
            )
        return self._result(
            request,
            Decision.ALLOW,
            Reason.ALLOWED,
            entitlements=determining,
            path=path,
        )

    def _result(
        self,
        request: AuthorizationRequest,
        decision: Decision,
        reason: Reason,
        *,
        entitlements: tuple[Entitlement, ...] = (),
        path: tuple[Relationship, ...] = (),
        obligations: tuple[str, ...] = (),
    ) -> PolicyResult:
        return PolicyResult(
            decision=decision,
            reason=reason,
            correlation_id=request.context.correlation_id,
            policy_version=self._policy_version,
            determining_entitlements=entitlements,
            relationship_path=path,
            obligations=obligations,
        )
