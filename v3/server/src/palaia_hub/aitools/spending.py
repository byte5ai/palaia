"""The monthly spending ledger for API-key runs (SPEC-701 "API keys").

One small JSON file, ``model_usage.json`` in the hub's data directory,
keyed by calendar month in UTC::

    {"2026-12": {"cost_usd": 0.42, "input_tokens": 180000,
                 "output_tokens": 6000, "runs": 7}}

Nothing else goes in: no prompts, no responses, no keys, no model names.
The cost comes from the token counts each API response reports, times the
price per million tokens (the settings' override, else the provider's
default, :func:`palaia_hub.aitools.providers.resolve_prices`). Writes are
atomic (temp file, fsync, rename) and the file is ``0600``.

An unreadable ledger is an error, not an empty month: a runner that cannot
tell what was spent must not spend more (:class:`SpendingLedgerError`).
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..vault.atomic import atomic_write_bytes
from .model_settings import ApiModelSettings
from .providers import resolve_prices

USAGE_FILE = "model_usage.json"

_FIELDS = ("cost_usd", "input_tokens", "output_tokens", "runs")


class SpendingLedgerError(RuntimeError):
    """The ledger file exists but cannot be read or written."""


@dataclass(frozen=True, slots=True)
class MonthUsage:
    """What API-key runs used in one calendar month (UTC)."""

    month: str
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    runs: int = 0

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def call_cost(settings: ApiModelSettings, input_tokens: int, output_tokens: int) -> float:
    """USD for one model call with these token counts under ``settings``' prices."""
    price_in, price_out = resolve_prices(settings)
    return (max(0, input_tokens) * price_in + max(0, output_tokens) * price_out) / 1_000_000


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SpendingLedger:
    """Reads and updates ``model_usage.json`` under ``data_dir``.

    Args:
        data_dir: the hub's data directory (created on the first write).
        clock: returns the current time; the month key is its UTC calendar
            month. Injectable so tests can cross a month boundary.
    """

    def __init__(self, data_dir: Path, *, clock: Callable[[], datetime] = _utc_now) -> None:
        self.path = Path(data_dir) / USAGE_FILE
        self._clock = clock
        self._lock = threading.Lock()

    def current_month(self) -> str:
        now = self._clock()
        if now.tzinfo is not None:
            now = now.astimezone(UTC)
        return now.strftime("%Y-%m")

    # -- reading -----------------------------------------------------------

    def _load(self) -> dict[str, dict[str, float | int]]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return {}
        except OSError as exc:
            raise SpendingLedgerError(
                f"cannot read the spending ledger {self.path}: {exc.strerror}"
            ) from exc
        try:
            payload = json.loads(raw)
        except ValueError as exc:
            raise SpendingLedgerError(
                f"the spending ledger {self.path} is not valid JSON. Fix: repair or "
                "remove it (removing it resets this month's recorded spending)."
            ) from exc
        if not isinstance(payload, dict):
            raise SpendingLedgerError(f"the spending ledger {self.path} is not a JSON object.")
        months: dict[str, dict[str, float | int]] = {}
        for month, entry in payload.items():
            try:
                if not isinstance(entry, dict):
                    raise TypeError(month)
                months[str(month)] = {
                    "cost_usd": float(entry.get("cost_usd", 0.0)),
                    "input_tokens": int(entry.get("input_tokens", 0)),
                    "output_tokens": int(entry.get("output_tokens", 0)),
                    "runs": int(entry.get("runs", 0)),
                }
            except (TypeError, ValueError) as exc:
                raise SpendingLedgerError(
                    f"the spending ledger {self.path} has a malformed entry for {month!r}."
                ) from exc
        return months

    def _save(self, months: dict[str, dict[str, float | int]]) -> None:
        data = (json.dumps(months, indent=2, sort_keys=True) + "\n").encode("utf-8")
        try:
            atomic_write_bytes(self.path, data)
            os.chmod(self.path, 0o600)
        except OSError as exc:
            raise SpendingLedgerError(
                f"cannot write the spending ledger {self.path}: {exc.strerror}"
            ) from exc

    def usage(self, month: str | None = None) -> MonthUsage:
        """The usage recorded for ``month`` (default: the current month)."""
        key = month or self.current_month()
        with self._lock:
            entry = self._load().get(key)
        if entry is None:
            return MonthUsage(month=key)
        return MonthUsage(
            month=key,
            cost_usd=float(entry["cost_usd"]),
            input_tokens=int(entry["input_tokens"]),
            output_tokens=int(entry["output_tokens"]),
            runs=int(entry["runs"]),
        )

    def limit_reached(self, settings: ApiModelSettings) -> bool:
        """Has this month's cost reached ``settings.monthly_limit_usd``?"""
        return self.usage().cost_usd >= settings.monthly_limit_usd

    # -- writing -----------------------------------------------------------

    def _add(
        self, *, cost_usd: float = 0.0, input_tokens: int = 0, output_tokens: int = 0, runs: int = 0
    ) -> MonthUsage:
        key = self.current_month()
        with self._lock:
            months = self._load()
            entry = months.setdefault(key, {field: 0 for field in _FIELDS})
            entry["cost_usd"] = float(entry["cost_usd"]) + cost_usd
            entry["input_tokens"] = int(entry["input_tokens"]) + max(0, input_tokens)
            entry["output_tokens"] = int(entry["output_tokens"]) + max(0, output_tokens)
            entry["runs"] = int(entry["runs"]) + runs
            self._save(months)
            snapshot = dict(entry)
        return MonthUsage(
            month=key,
            cost_usd=float(snapshot["cost_usd"]),
            input_tokens=int(snapshot["input_tokens"]),
            output_tokens=int(snapshot["output_tokens"]),
            runs=int(snapshot["runs"]),
        )

    def record_run(self) -> MonthUsage:
        """Count one started API-key run in the current month."""
        return self._add(runs=1)

    def record_call(
        self, settings: ApiModelSettings, input_tokens: int, output_tokens: int
    ) -> MonthUsage:
        """Add one model call's token counts and their cost to the current month."""
        return self._add(
            cost_usd=call_cost(settings, input_tokens, output_tokens),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )


__all__ = [
    "USAGE_FILE",
    "MonthUsage",
    "SpendingLedger",
    "SpendingLedgerError",
    "call_cost",
]
