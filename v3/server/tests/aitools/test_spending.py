"""SpendingLedger and the provider price table (SPEC-701 "API keys")."""

from __future__ import annotations

import json
import stat
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from palaia_hub.aitools.model_settings import ApiModelSettings
from palaia_hub.aitools.providers import (
    PROVIDERS,
    resolve_base_url,
    resolve_model,
    resolve_prices,
)
from palaia_hub.aitools.spending import (
    USAGE_FILE,
    SpendingLedger,
    SpendingLedgerError,
    call_cost,
)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


# --- cost math -----------------------------------------------------------------


def test_cost_uses_the_provider_default_prices() -> None:
    settings = ApiModelSettings(provider="anthropic")
    # Sonnet 5.5: $2 / $10 per million tokens.
    assert call_cost(settings, 1_000_000, 1_000_000) == pytest.approx(12.0)
    assert call_cost(settings, 250_000, 0) == pytest.approx(0.5)
    assert call_cost(ApiModelSettings(provider="xai"), 0, 1_000_000) == pytest.approx(6.0)


def test_overrides_replace_each_price_separately() -> None:
    both = ApiModelSettings(provider="openai", price_input_per_mtok=3.0, price_output_per_mtok=0.0)
    assert call_cost(both, 1_000_000, 1_000_000) == pytest.approx(3.0)
    # Only the output price set: input stays at the default $2.
    output_only = ApiModelSettings(provider="openai", price_output_per_mtok=1.0)
    assert resolve_prices(output_only) == (2.0, 1.0)
    # An explicit 0 is an override, not "unset".
    free = ApiModelSettings(provider="gemini", price_input_per_mtok=0.0)
    assert resolve_prices(free) == (0.0, PROVIDERS["gemini"].default_price_output_per_mtok)


def test_openai_compatible_is_free_unless_priced() -> None:
    settings = ApiModelSettings(
        provider="openai_compatible", base_url="http://localhost:11434/v1", model="m"
    )
    assert call_cost(settings, 10_000_000, 10_000_000) == 0.0
    assert PROVIDERS["openai_compatible"].default_model == ""
    assert PROVIDERS["openai_compatible"].needs_base_url is True


def test_model_and_base_url_resolution() -> None:
    assert resolve_model(ApiModelSettings(provider="gemini")) == "gemini-4-hydrogen"
    assert resolve_model(ApiModelSettings(provider="gemini", model=" gemini-x ")) == "gemini-x"
    assert resolve_base_url(ApiModelSettings(provider="openai")) == "https://api.openai.com/v1"
    custom = ApiModelSettings(provider="anthropic", base_url="https://proxy.example/")
    assert resolve_base_url(custom) == "https://proxy.example"


# --- the ledger file ---------------------------------------------------------------


def test_records_accumulate_in_a_private_file_with_only_counts(tmp_path: Path) -> None:
    clock = Clock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    ledger = SpendingLedger(tmp_path / "data", clock=clock)
    settings = ApiModelSettings(provider="anthropic")

    ledger.record_run()
    ledger.record_call(settings, 1000, 100)
    usage = ledger.record_call(settings, 2000, 200)

    assert (usage.month, usage.input_tokens, usage.output_tokens, usage.runs) == (
        "2026-12",
        3000,
        300,
        1,
    )
    assert usage.cost_usd == pytest.approx((3000 * 2 + 300 * 10) / 1_000_000)

    path = tmp_path / "data" / USAGE_FILE
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert list(payload) == ["2026-12"]
    assert set(payload["2026-12"]) == {"cost_usd", "input_tokens", "output_tokens", "runs"}
    # A fresh ledger over the same directory reads the same numbers back.
    assert SpendingLedger(tmp_path / "data", clock=clock).usage() == usage
    assert [p.name for p in path.parent.iterdir()] == [USAGE_FILE]


def test_month_rolls_over_in_utc(tmp_path: Path) -> None:
    clock = Clock(datetime(2026, 12, 31, 23, 59, tzinfo=UTC))
    ledger = SpendingLedger(tmp_path, clock=clock)
    settings = ApiModelSettings(provider="anthropic", monthly_limit_usd=1.0)

    ledger.record_call(settings, 500_000, 0)  # $1.00
    assert ledger.limit_reached(settings) is True

    clock.now = datetime(2027, 1, 1, 0, 0, tzinfo=UTC)
    assert ledger.current_month() == "2027-01"
    assert ledger.usage().cost_usd == 0.0
    assert ledger.limit_reached(settings) is False
    ledger.record_call(settings, 1000, 0)
    assert ledger.usage("2026-12").cost_usd == pytest.approx(1.0)
    assert ledger.usage("2027-01").input_tokens == 1000

    # 00:30 on Jan 1 in UTC+2 is still December in UTC.
    clock.now = datetime(2027, 1, 1, 0, 30, tzinfo=timezone(timedelta(hours=2)))
    assert ledger.current_month() == "2026-12"


def test_limit_is_reached_at_the_limit_not_only_above(tmp_path: Path) -> None:
    ledger = SpendingLedger(tmp_path)
    settings = ApiModelSettings(provider="openai", monthly_limit_usd=2.0)
    ledger.record_call(settings, 999_999, 0)
    assert ledger.limit_reached(settings) is False
    ledger.record_call(settings, 1, 0)  # exactly $2.00
    assert ledger.limit_reached(settings) is True
    assert ledger.limit_reached(settings.model_copy(update={"monthly_limit_usd": 0.0}))


@pytest.mark.parametrize(
    "content",
    ["{not json", "[]", '{"2026-12": "x"}', '{"2026-12": {"cost_usd": "lots"}}'],
    ids=["invalid-json", "not-an-object", "entry-not-an-object", "bad-number"],
)
def test_an_unreadable_ledger_is_an_error_not_an_empty_month(tmp_path: Path, content: str) -> None:
    (tmp_path / USAGE_FILE).write_text(content, encoding="utf-8")
    ledger = SpendingLedger(tmp_path)
    with pytest.raises(SpendingLedgerError):
        ledger.limit_reached(ApiModelSettings())
    with pytest.raises(SpendingLedgerError):
        ledger.record_run()
    assert (tmp_path / USAGE_FILE).read_text(encoding="utf-8") == content
