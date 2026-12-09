"""The API providers SPEC-701 offers, and how the hub talks to each.

Two wire formats cover all of them: Anthropic's Messages API, and OpenAI's
chat completions, which OpenAI, Google Gemini (its OpenAI-compatible
endpoint), xAI and any ``openai_compatible`` server (a local model server
included) speak. :mod:`palaia_hub.aitools.api_runner` implements both.

Each provider has a default model: current, capable of careful note
curation with tool use, but not the provider's top-priced tier. Its default
price is the provider's published standard (non-batch, uncached) rate per
million tokens, taken from the official pricing page named next to it. A
user who picks another model sets its prices in ``model.api``
(:class:`~palaia_hub.aitools.model_settings.ApiModelSettings`); unset, the
default model's prices apply.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .model_settings import PROVIDER_NAMES, ApiModelSettings, ProviderName

#: ``anthropic``: ``POST <base>/v1/messages``. ``openai_chat``:
#: ``POST <base>/chat/completions``.
WireFormat = Literal["anthropic", "openai_chat"]


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    """One API provider: its wire format, defaults and default prices."""

    id: ProviderName
    label: str
    wire: WireFormat
    #: ``None`` only where the user must name the base URL.
    default_base_url: str | None
    #: Empty only where the user must name the model.
    default_model: str
    #: US dollars per million input / output tokens for ``default_model``.
    default_price_input_per_mtok: float
    default_price_output_per_mtok: float
    needs_base_url: bool = False


PROVIDERS: dict[ProviderName, ProviderInfo] = {
    "anthropic": ProviderInfo(
        id="anthropic",
        label="Anthropic",
        wire="anthropic",
        default_base_url="https://api.anthropic.com",
        default_model="claude-sonnet-5-5",
        # https://platform.claude.com/docs/en/about-claude/pricing (2026-12-09):
        # Claude Sonnet 5.5, $2 input / $10 output per MTok.
        default_price_input_per_mtok=2.0,
        default_price_output_per_mtok=10.0,
    ),
    "openai": ProviderInfo(
        id="openai",
        label="OpenAI",
        wire="openai_chat",
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-6.2-sol",
        # https://developers.openai.com/api/docs/pricing (2026-12-09):
        # gpt-6.2-sol Standard, $2.00 input / $10.00 output per 1M tokens
        # (requests up to 272K input tokens).
        default_price_input_per_mtok=2.0,
        default_price_output_per_mtok=10.0,
    ),
    "gemini": ProviderInfo(
        id="gemini",
        label="Google Gemini",
        wire="openai_chat",
        # https://ai.google.dev/gemini-api/docs/openai (2026-12-09)
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        default_model="gemini-4-hydrogen",
        # https://ai.google.dev/gemini-api/docs/pricing (2026-12-09):
        # Gemini 4 Hydrogen paid tier, $1.50 input / $7.50 output per 1M tokens.
        default_price_input_per_mtok=1.5,
        default_price_output_per_mtok=7.5,
    ),
    "xai": ProviderInfo(
        id="xai",
        label="xAI",
        wire="openai_chat",
        default_base_url="https://api.x.ai/v1",
        default_model="grok-4.7",
        # https://docs.x.ai/docs/models (2026-12-09): grok-4.7, $2.00 input /
        # $6.00 output per 1M tokens (requests up to 200K context).
        default_price_input_per_mtok=2.0,
        default_price_output_per_mtok=6.0,
    ),
    "openai_compatible": ProviderInfo(
        id="openai_compatible",
        label="OpenAI-compatible endpoint",
        wire="openai_chat",
        default_base_url=None,
        default_model="",
        # Unknown endpoint, often a local model server: free unless the user
        # sets prices.
        default_price_input_per_mtok=0.0,
        default_price_output_per_mtok=0.0,
        needs_base_url=True,
    ),
}

assert tuple(PROVIDERS) == PROVIDER_NAMES, "every ProviderName needs a table entry"


def provider_info(provider: ProviderName) -> ProviderInfo:
    """The table entry for ``provider``."""
    return PROVIDERS[provider]


def resolve_model(settings: ApiModelSettings) -> str:
    """The model id a run uses: the configured one, else the provider's default.

    Empty for ``openai_compatible`` without a configured model; the runner
    refuses to start then.
    """
    return settings.model.strip() or PROVIDERS[settings.provider].default_model


def resolve_base_url(settings: ApiModelSettings) -> str:
    """The API base URL a run uses, without a trailing slash."""
    base = settings.base_url or PROVIDERS[settings.provider].default_base_url or ""
    return base.rstrip("/")


def resolve_prices(settings: ApiModelSettings) -> tuple[float, float]:
    """USD per million input and output tokens: the settings' override, else
    the provider's default model price."""
    info = PROVIDERS[settings.provider]
    price_in = (
        settings.price_input_per_mtok
        if settings.price_input_per_mtok is not None
        else info.default_price_input_per_mtok
    )
    price_out = (
        settings.price_output_per_mtok
        if settings.price_output_per_mtok is not None
        else info.default_price_output_per_mtok
    )
    return price_in, price_out


__all__ = [
    "PROVIDERS",
    "ProviderInfo",
    "WireFormat",
    "provider_info",
    "resolve_base_url",
    "resolve_model",
    "resolve_prices",
]
