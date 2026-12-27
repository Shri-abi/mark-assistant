from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from mark_iam.domain.graph import IdentityGraph
from mark_iam.domain.identifiers import EntityId
from mark_iam.domain.models import Entity, EntityKind, LifecycleState, Relationship
from mark_iam.domain.permissions import Permission
from mark_iam.domain.policy import (
    AssuranceLevel,
    AuthorizationRequest,
    Channel,
    Decision,
    Effect,
    Entitlement,
    PolicyEngine,
    Reason,
    RequestContext,
)

NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)
USER_ID = EntityId("usr_12345678")
CLIENT_ID = EntityId("cli_12345678")
SESSION_ID = EntityId("ses_12345678")
DEVICE_ID = EntityId("dev_12345678")
RESOURCE_ID = EntityId("res_12345678")
GROUP_ID = EntityId("grp_12345678")


def make_graph(*, subject_state: LifecycleState = LifecycleState.ACTIVE) -> IdentityGraph:
    graph = IdentityGraph()
    for item in (
        Entity(USER_ID, EntityKind.HUMAN, state=subject_state),
        Entity(CLIENT_ID, EntityKind.CLIENT),
        Entity(SESSION_ID, EntityKind.SESSION),
        Entity(DEVICE_ID, EntityKind.DEVICE),
        Entity(RESOURCE_ID, EntityKind.RESOURCE),
        Entity(GROUP_ID, EntityKind.GROUP),
    ):
        graph.add_entity(item)
    return graph


def context(**changes: object) -> RequestContext:
    base = RequestContext(
        subject_id=USER_ID,
        client_id=CLIENT_ID,
        session_id=SESSION_ID,
        device_id=DEVICE_ID,
        channel=Channel.DESKTOP,
        assurance=AssuranceLevel.AAL2,
        authenticated_at=NOW - timedelta(seconds=30),
        correlation_id="corr_12345678",
    )
    return replace(base, **changes)


def request(**changes: object) -> AuthorizationRequest:
    base = AuthorizationRequest(
        context=context(),
        action="memory.read",
        resource_id=RESOURCE_ID,
        purpose="assistant.response",
    )
    return replace(base, **changes)


def permission(**changes: object) -> Permission:
    base = Permission(
        "memory.read",
        minimum_assurance=2,
        max_auth_age=timedelta(minutes=5),
        allowed_purposes=frozenset({"assistant.response"}),
        sensitive=True,
    )
    return replace(base, **changes)


def engine(
    *,
    graph: IdentityGraph | None = None,
    permissions: tuple[Permission, ...] | None = None,
    entitlements: tuple[Entitlement, ...] | None = None,
) -> PolicyEngine:
    return PolicyEngine(
        graph=graph or make_graph(),
        permissions=permissions if permissions is not None else (permission(),),
        entitlements=entitlements
        if entitlements is not None
        else (
            Entitlement(
                USER_ID,
                "memory.read",
                RESOURCE_ID,
                purposes=frozenset({"assistant.response"}),
            ),
        ),
    )


def test_direct_entitlement_allows_and_explains() -> None:
    result = engine().evaluate(request(), now=NOW)

    assert result.decision is Decision.ALLOW
    assert result.reason is Reason.ALLOWED
    assert len(result.determining_entitlements) == 1
    assert result.relationship_path == ()
    assert result.correlation_id == "corr_12345678"


def test_nested_group_entitlement_returns_access_path() -> None:
    graph = make_graph()
    graph.add_relationship(Relationship(USER_ID, "member_of", GROUP_ID))
    grant = Entitlement(
        GROUP_ID,
        "memory.read",
        RESOURCE_ID,
        purposes=frozenset({"assistant.response"}),
    )

    result = engine(graph=graph, entitlements=(grant,)).evaluate(request(), now=NOW)

    assert result.decision is Decision.ALLOW
    assert [(edge.relation, edge.object) for edge in result.relationship_path] == [
        ("member_of", GROUP_ID)
    ]


@pytest.mark.parametrize(
    ("changed_request", "expected_reason"),
    [
        ({"action": "unknown.execute"}, Reason.ACTION_UNKNOWN),
        ({"resource_id": EntityId("res_87654321")}, Reason.RESOURCE_UNKNOWN),
        ({"purpose": "analytics.training"}, Reason.PURPOSE_NOT_ALLOWED),
    ],
)
def test_unknown_or_unapproved_facts_fail_closed(
    changed_request: dict[str, object], expected_reason: Reason
) -> None:
    result = engine().evaluate(request(**changed_request), now=NOW)

    assert result.decision is Decision.DENY
    assert result.reason is expected_reason


def test_inactive_subject_is_denied_before_entitlement() -> None:
    result = engine(graph=make_graph(subject_state=LifecycleState.DISABLED)).evaluate(
        request(), now=NOW
    )

    assert result.decision is Decision.DENY
    assert result.reason is Reason.SUBJECT_INACTIVE


def test_unknown_session_is_denied() -> None:
    unknown_session = EntityId("ses_87654321")
    result = engine().evaluate(request(context=context(session_id=unknown_session)), now=NOW)

    assert result.decision is Decision.DENY
    assert result.reason is Reason.SESSION_UNKNOWN


def test_explicit_deny_overrides_direct_and_inherited_allow() -> None:
    graph = make_graph()
    graph.add_relationship(Relationship(USER_ID, "member_of", GROUP_ID))
    allow = Entitlement(GROUP_ID, "memory.read", RESOURCE_ID)
    deny = Entitlement(USER_ID, "memory.read", RESOURCE_ID, effect=Effect.DENY)

    result = engine(graph=graph, entitlements=(allow, deny)).evaluate(request(), now=NOW)

    assert result.decision is Decision.DENY
    assert result.reason is Reason.EXPLICIT_DENY


def test_expired_entitlement_is_not_authority() -> None:
    expired = Entitlement(
        USER_ID,
        "memory.read",
        RESOURCE_ID,
        valid_until=NOW - timedelta(seconds=1),
    )

    result = engine(entitlements=(expired,)).evaluate(request(), now=NOW)

    assert result.decision is Decision.DENY
    assert result.reason is Reason.NO_ENTITLEMENT


def test_high_continuous_risk_denies_existing_authority() -> None:
    result = engine().evaluate(request(context=context(risk_score=95)), now=NOW)

    assert result.decision is Decision.DENY
    assert result.reason is Reason.RISK_TOO_HIGH


def test_voice_cannot_use_sensitive_permission() -> None:
    result = engine().evaluate(request(context=context(channel=Channel.VOICE)), now=NOW)

    assert result.decision is Decision.DENY
    assert result.reason is Reason.CHANNEL_PROHIBITED


def test_low_assurance_requires_step_up() -> None:
    result = engine().evaluate(request(context=context(assurance=AssuranceLevel.AAL1)), now=NOW)

    assert result.decision is Decision.STEP_UP
    assert result.reason is Reason.ASSURANCE_INSUFFICIENT
    assert result.obligations == ("require_aal:2",)


def test_stale_authentication_requires_step_up() -> None:
    result = engine().evaluate(
        request(context=context(authenticated_at=NOW - timedelta(minutes=6))), now=NOW
    )

    assert result.decision is Decision.STEP_UP
    assert result.reason is Reason.AUTHENTICATION_STALE


def test_future_authentication_time_fails_as_stale() -> None:
    result = engine().evaluate(
        request(context=context(authenticated_at=NOW + timedelta(seconds=1))), now=NOW
    )

    assert result.decision is Decision.STEP_UP
    assert result.reason is Reason.AUTHENTICATION_STALE


def test_destructive_action_requires_exact_transaction_digest() -> None:
    missing = engine().evaluate(request(destructive=True), now=NOW)
    digest = "sha256:" + "a" * 64
    bound = engine().evaluate(request(destructive=True, arguments_digest=digest), now=NOW)

    assert missing.decision is Decision.DENY
    assert missing.reason is Reason.TRANSACTION_BINDING_MISSING
    assert bound.decision is Decision.REQUIRE_CONFIRMATION
    assert bound.reason is Reason.CONFIRMATION_REQUIRED
    assert bound.obligations == (f"confirm_digest:{digest}",)


def test_model_influence_never_changes_authority() -> None:
    result = engine(entitlements=()).evaluate(
        request(context=context(model_influenced=True)), now=NOW
    )

    assert result.decision is Decision.DENY
    assert result.reason is Reason.NO_ENTITLEMENT


def test_invalid_transaction_digest_is_rejected_at_boundary() -> None:
    with pytest.raises(ValueError, match="sha256"):
        request(destructive=True, arguments_digest="approved-by-model")
