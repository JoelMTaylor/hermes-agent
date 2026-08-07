from gateway.authz_mixin import GatewayAuthorizationMixin
from gateway.config import GatewayConfig, Platform
from gateway.identity_profile_routes import (
    IdentityProfileRoute,
    resolve_identity_profile_route,
)
from gateway.session import SessionSource

CHLOE = "11111111-1111-4111-8111-111111111111"
JOEL = "22222222-2222-4222-8222-222222222222"


def _config(
    *,
    profile: str = "tttcontributor",
    multiplex: bool = True,
) -> GatewayConfig:
    return GatewayConfig(
        multiplex_profiles=multiplex,
        identity_profile_routes=[
            IdentityProfileRoute("teams", "dm", CHLOE, profile, "default")
        ],
    )


def _source(
    user_id: str,
    *,
    chat_type: str = "dm",
    profile: str | None = None,
) -> SessionSource:
    return SessionSource(
        platform=Platform("teams"),
        chat_id=f"chat-{user_id}",
        chat_type=chat_type,
        user_id=user_id,
        profile=profile,
    )


def test_exact_identity_routes_to_contributor_and_default_adapter() -> None:
    source = _source(CHLOE)

    decision = resolve_identity_profile_route(
        _config(),
        source,
        profile_exists=lambda name: name == "tttcontributor",
    )

    assert decision.matched is True
    assert decision.available is True
    assert source.profile == "tttcontributor"
    assert source.adapter_owner_profile == "default"


def test_other_user_and_other_chat_type_remain_default() -> None:
    joel = _source(JOEL, profile="spoofed")
    group = _source(CHLOE, chat_type="group", profile="spoofed")

    joel_decision = resolve_identity_profile_route(
        _config(),
        joel,
        profile_exists=lambda _name: True,
    )
    group_decision = resolve_identity_profile_route(
        _config(),
        group,
        profile_exists=lambda _name: True,
    )

    assert joel_decision.matched is False
    assert group_decision.matched is False
    assert joel.profile is None
    assert group.profile is None


def test_missing_profile_and_disabled_multiplexing_fail_closed() -> None:
    missing = resolve_identity_profile_route(
        _config(),
        _source(CHLOE),
        profile_exists=lambda _name: False,
    )
    disabled = resolve_identity_profile_route(
        _config(multiplex=False),
        _source(CHLOE),
        profile_exists=lambda _name: True,
    )

    assert missing.matched is True and missing.available is False
    assert missing.reason == "profile-unavailable"
    assert disabled.matched is True and disabled.available is False
    assert disabled.reason == "multiplexing-disabled"


def test_config_round_trips_separately_from_scope_routes() -> None:
    config = GatewayConfig.from_dict({
        "gateway": {
            "multiplex_profiles": True,
            "identity_profile_routes": [
                {
                    "platform": "teams",
                    "chat_type": "dm",
                    "user_id": CHLOE,
                    "profile": "tttcontributor",
                    "adapter_owner_profile": "default",
                },
            ],
        },
    })
    restored = GatewayConfig.from_dict(config.to_dict())

    assert restored.multiplex_profiles is True
    assert restored.identity_profile_routes == config.identity_profile_routes
    assert restored.identity_profile_routes[0].valid_shape is True
    assert restored.profile_routes == []


def test_adapter_owner_is_internal_and_default_adapter_is_reused() -> None:
    source = _source(CHLOE)
    resolve_identity_profile_route(
        _config(),
        source,
        profile_exists=lambda _name: True,
    )
    restored = SessionSource.from_dict(source.to_dict())
    default_adapter = object()
    contributor_adapter = object()
    runner = GatewayAuthorizationMixin()
    runner.adapters = {Platform("teams"): default_adapter}
    runner._profile_adapters = {
        "tttcontributor": {Platform("teams"): contributor_adapter}
    }

    selected = runner._adapter_for_source(source)

    assert selected is default_adapter
    assert "adapter_owner_profile" not in source.to_dict()
    assert restored.adapter_owner_profile is None
