"""Exact inbound identity routes for shared-adapter profile multiplexing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from gateway.config import GatewayConfig, Platform
from gateway.session import SessionSource


@dataclass(frozen=True)
class IdentityProfileRoute:
    """Route one authenticated platform identity into an isolated profile."""

    platform: str
    chat_type: str
    user_id: str
    profile: str
    adapter_owner_profile: str = "default"

    @classmethod
    def from_dict(cls, value: Any) -> "IdentityProfileRoute":
        if not isinstance(value, dict):
            return cls("", "", "", "", "")
        return cls(
            platform=str(value.get("platform") or "").strip().lower(),
            chat_type=str(value.get("chat_type") or "").strip().lower(),
            user_id=str(value.get("user_id") or "").strip().lower(),
            profile=str(value.get("profile") or "").strip(),
            adapter_owner_profile=str(
                value.get("adapter_owner_profile") or "default"
            ).strip(),
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "platform": self.platform,
            "chat_type": self.chat_type,
            "user_id": self.user_id,
            "profile": self.profile,
            "adapter_owner_profile": self.adapter_owner_profile,
        }

    @property
    def valid_shape(self) -> bool:
        try:
            Platform(self.platform)
            platform_valid = True
        except ValueError:
            platform_valid = False
        return bool(
            platform_valid
            and self.chat_type in {"dm", "group", "channel", "thread", "forum"}
            and self.user_id
            and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", self.profile)
            and self.adapter_owner_profile == "default"
        )


@dataclass(frozen=True)
class IdentityProfileRouteDecision:
    matched: bool
    available: bool
    profile: str | None = None
    adapter_owner_profile: str | None = None
    reason: str | None = None


def parse_identity_profile_routes(raw: Any) -> list[IdentityProfileRoute]:
    if not isinstance(raw, list):
        return []
    return [IdentityProfileRoute.from_dict(value) for value in raw]


def resolve_identity_profile_route(
    config: GatewayConfig,
    source: SessionSource,
    *,
    profile_exists: Callable[[str], bool],
) -> IdentityProfileRouteDecision:
    """Resolve before auth/session lookup; any matched bad route fails closed."""
    routes = list(getattr(config, "identity_profile_routes", None) or [])
    if not routes:
        return IdentityProfileRouteDecision(False, True)

    platform = str(getattr(getattr(source, "platform", None), "value", "")).lower()
    chat_type = str(getattr(source, "chat_type", "") or "").lower()
    user_id = str(getattr(source, "user_id", "") or "").strip().lower()

    # Wire-supplied profile fields are not identity routes. For a governed
    # platform, unmatched events stay on the active/default profile.
    if any(route.platform == platform for route in routes):
        source.profile = None
        source.adapter_owner_profile = None

    exact = [
        route
        for route in routes
        if route.platform == platform
        and route.chat_type == chat_type
        and route.user_id == user_id
    ]
    if not exact:
        malformed = [
            route
            for route in routes
            if route.platform == platform
            and route.user_id == user_id
            and not route.valid_shape
        ]
        if malformed:
            return IdentityProfileRouteDecision(
                True,
                False,
                reason="invalid-route",
            )
        return IdentityProfileRouteDecision(False, True)
    if len(exact) != 1:
        return IdentityProfileRouteDecision(True, False, reason="ambiguous-route")

    route = exact[0]
    if not getattr(config, "multiplex_profiles", False):
        return IdentityProfileRouteDecision(
            True,
            False,
            reason="multiplexing-disabled",
        )
    if not route.valid_shape:
        return IdentityProfileRouteDecision(True, False, reason="invalid-route")
    if not profile_exists(route.profile):
        return IdentityProfileRouteDecision(
            True,
            False,
            reason="profile-unavailable",
        )

    source.profile = route.profile
    source.adapter_owner_profile = route.adapter_owner_profile
    return IdentityProfileRouteDecision(
        True,
        True,
        profile=route.profile,
        adapter_owner_profile=route.adapter_owner_profile,
    )
