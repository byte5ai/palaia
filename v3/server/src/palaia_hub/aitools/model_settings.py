"""The ``model:`` section of ``config.yaml`` (SPEC-701 "Choosing").

Which model the curator (SPEC-206) and consolidation (SPEC-702) use:
an AI tool on the palaia server through the host helper, a provider API
with a key from the hub's secret store, or none. The key itself never
lives here: :func:`api_key_secret_name` names the secret that holds it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

#: The four AI tools SPEC-701 names; more need a spec change.
ToolName = Literal["claude", "codex", "agy", "grok"]
TOOL_NAMES: tuple[ToolName, ...] = ("claude", "codex", "agy", "grok")

#: The API providers SPEC-701 names. ``openai_compatible`` covers any
#: endpoint that speaks OpenAI's chat-completions API (a local model server
#: included) and is the only one that needs a base URL.
ProviderName = Literal["anthropic", "openai", "gemini", "xai", "openai_compatible"]
PROVIDER_NAMES: tuple[ProviderName, ...] = (
    "anthropic",
    "openai",
    "gemini",
    "xai",
    "openai_compatible",
)

ModelChoice = Literal["none", "tool", "api"]

#: Default monthly spending limit for API-key runs, in US dollars.
DEFAULT_MONTHLY_LIMIT_USD = 10.0


def api_key_secret_name(provider: ProviderName) -> str:
    """The secret-store name holding ``provider``'s API key.

    Fixed per provider, so the dashboard stores it through the existing
    write-only ``PUT /api/secrets/<name>`` and nothing else ever names it.
    """
    return f"model-api-key-{provider.replace('_', '-')}"


class ApiModelSettings(BaseModel):
    """An API provider, its model and the monthly spending limit."""

    model_config = ConfigDict(extra="forbid")

    provider: ProviderName = "anthropic"
    #: The provider's model id. Empty means the provider's default
    #: (:mod:`palaia_hub.aitools.providers`).
    model: str = ""
    #: Only for ``openai_compatible``: the API's base URL, e.g.
    #: ``http://localhost:11434/v1``.
    base_url: str | None = None
    #: Runs stop for the rest of the calendar month (UTC) once the cost
    #: computed from the API's token counts reaches this.
    monthly_limit_usd: float = Field(default=DEFAULT_MONTHLY_LIMIT_USD, ge=0.0, le=100000.0)
    #: Price per million input/output tokens in US dollars. Unset means the
    #: provider's default model price; a custom model or endpoint sets them.
    price_input_per_mtok: float | None = Field(default=None, ge=0.0)
    price_output_per_mtok: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def _base_url_only_where_needed(self) -> ApiModelSettings:
        if self.provider == "openai_compatible" and not self.base_url:
            raise ValueError(
                "model.api.base_url is required for provider openai_compatible. "
                "Fix: set it to the API's base URL, e.g. http://localhost:11434/v1."
            )
        if self.base_url is not None and not self.base_url.startswith(("http://", "https://")):
            raise ValueError("model.api.base_url must start with http:// or https://.")
        return self


class ModelSettings(BaseModel):
    """Which model the hub's background sessions use (SPEC-701)."""

    model_config = ConfigDict(extra="forbid")

    choice: ModelChoice = "none"
    #: The AI tool on the palaia server, when ``choice`` is ``tool``.
    tool: ToolName | None = None
    #: The API provider, when ``choice`` is ``api``.
    api: ApiModelSettings | None = None
    #: The endpoint each provider's stored key was set up for, recorded by
    #: palaia whenever Settings › Model saves API settings. ``api`` holds the
    #: current provider's; this keeps the others' when another provider is
    #: chosen, so their key stays bound to its endpoint (#1194).
    key_endpoints: dict[ProviderName, str] = Field(default_factory=dict)

    @property
    def declined(self) -> bool:
        """The person chose "No model" (a saved ``choice: none``).

        Not the same as never choosing: without a ``model:`` section, or
        without ``choice`` in it, the hub's historical default may still run
        (:meth:`palaia_hub.aitools.runner.ModelSessionRunner.resolve`).
        """
        return self.choice == "none" and "choice" in self.model_fields_set

    @model_validator(mode="after")
    def _choice_has_its_details(self) -> ModelSettings:
        if self.choice == "tool" and self.tool is None:
            raise ValueError("model.tool is required when model.choice is 'tool'.")
        if self.choice == "api" and self.api is None:
            raise ValueError("model.api is required when model.choice is 'api'.")
        return self


__all__ = [
    "DEFAULT_MONTHLY_LIMIT_USD",
    "PROVIDER_NAMES",
    "TOOL_NAMES",
    "ApiModelSettings",
    "ModelChoice",
    "ModelSettings",
    "ProviderName",
    "ToolName",
    "api_key_secret_name",
]
