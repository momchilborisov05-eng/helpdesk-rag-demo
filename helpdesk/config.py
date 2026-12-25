"""Settings from environment variables. The API key itself is read only by the Anthropic SDK."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .business import Business, load_business


@dataclass(frozen=True)
class Settings:
    live: bool = False  # False: no model calls, the chat only lists the closest articles and says so
    model: str = "claude-opus-5-5"
    effort: str = "low"
    daily_budget_usd: float = 1.50
    per_minute: int = 10
    per_day: int = 20
    concurrent_calls: int = 3
    trusted_proxy_hops: int = 0  # 1 on Azure Container Apps, where one proxy stands in front of the app
    business: Business | None = None  # without one the app is the public demo

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            live=bool(env.get("ANTHROPIC_API_KEY")) or env.get("HELPDESK_LIVE") == "1",
            model=env.get("HELPDESK_MODEL", cls.model),
            effort=env.get("HELPDESK_EFFORT", cls.effort),
            daily_budget_usd=float(env.get("HELPDESK_DAILY_BUDGET_USD", cls.daily_budget_usd)),
            per_minute=int(env.get("HELPDESK_PER_MINUTE", cls.per_minute)),
            per_day=int(env.get("HELPDESK_PER_DAY", cls.per_day)),
            trusted_proxy_hops=int(env.get("TRUSTED_PROXY_HOPS", cls.trusted_proxy_hops)),
            business=load_business(Path(env["HELPDESK_BUSINESS"]), env) if env.get("HELPDESK_BUSINESS") else None,
        )
