"""The target store: ``targets.yaml`` under the hub's home (issue #1103).

Same shape as :class:`palaia_hub.automations.store.AutomationStore`: a YAML
list of records, written atomically, ``0600``. Records carry secret *names*
only (:mod:`palaia_hub.targets.models`).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import TypeAdapter, ValidationError

from ..config import palaia_home
from ..i18n import define_messages
from ..security.files import harden_file
from ..vault.atomic import atomic_write_text
from .models import TargetConfig, collecting_problems

logger = logging.getLogger("palaia_hub.targets.store")

TARGETS_FILE = "targets.yaml"

_HEADER = (
    "# palaia agent targets — the outside agents and services automations and\n"
    "# Telegram rules can hand work to. Secrets are referenced by name only.\n"
    "# See v3/docs/targets.md.\n"
)

_ADAPTER: TypeAdapter[TargetConfig] = TypeAdapter(TargetConfig)

_T = define_messages(
    "targets_store",
    {
        "en": {
            "exists": "a target named {name!r} already exists. Fix: pick another name.",
            "not_found": "there is no target named {name!r}.",
            "rename": "a target's name cannot change. Fix: create a new target instead.",
            "kind_change": (
                "a target's kind cannot change from {old!r} to {new!r}. Fix: create a new "
                "target of that kind instead."
            ),
            "invalid_enable": (
                "target {name!r} cannot be switched on as it is saved. Edit it and save it "
                "again: {problem}"
            ),
        },
        "de": {
            "exists": "Ein Ziel namens {name!r} gibt es schon. Lösung: Wähl einen anderen Namen.",
            "not_found": "Es gibt kein Ziel namens {name!r}.",
            "rename": (
                "Der Name eines Ziels lässt sich nicht ändern. Lösung: Leg stattdessen ein "
                "neues Ziel an."
            ),
            "kind_change": (
                "Die Art eines Ziels lässt sich nicht von {old!r} zu {new!r} ändern. Lösung: "
                "Leg stattdessen ein neues Ziel dieser Art an."
            ),
            "invalid_enable": (
                "Das Ziel {name!r} lässt sich so, wie es gespeichert ist, nicht einschalten. "
                "Bearbeite es und speicher es erneut: {problem}"
            ),
        },
        "es": {
            "exists": "Ya existe un destino llamado {name!r}. Solución: elige otro nombre.",
            "not_found": "No hay ningún destino llamado {name!r}.",
            "rename": (
                "El nombre de un destino no puede cambiar. Solución: crea un destino nuevo."
            ),
            "kind_change": (
                "El tipo de un destino no puede pasar de {old!r} a {new!r}. Solución: crea un "
                "destino nuevo de ese tipo."
            ),
            "invalid_enable": (
                "El destino {name!r} no se puede encender tal como está guardado. Edítalo y "
                "vuelve a guardarlo: {problem}"
            ),
        },
        "fr": {
            "exists": "Une cible nommée {name!r} existe déjà. Solution : choisis un autre nom.",
            "not_found": "Il n'y a aucune cible nommée {name!r}.",
            "rename": (
                "Le nom d'une cible ne peut pas changer. Solution : crée plutôt une nouvelle cible."
            ),
            "kind_change": (
                "Le type d'une cible ne peut pas passer de {old!r} à {new!r}. Solution : crée "
                "plutôt une nouvelle cible de ce type."
            ),
            "invalid_enable": (
                "La cible {name!r} ne peut pas être activée telle qu'elle est enregistrée. "
                "Modifie-la et enregistre-la à nouveau : {problem}"
            ),
        },
        "it": {
            "exists": (
                "Esiste già una destinazione chiamata {name!r}. Soluzione: scegli un altro nome."
            ),
            "not_found": "Non esiste nessuna destinazione chiamata {name!r}.",
            "rename": (
                "Il nome di una destinazione non può cambiare. Soluzione: crea invece una nuova "
                "destinazione."
            ),
            "kind_change": (
                "Il tipo di una destinazione non può passare da {old!r} a {new!r}. Soluzione: "
                "crea invece una nuova destinazione di quel tipo."
            ),
            "invalid_enable": (
                "La destinazione {name!r} non si può accendere così come è salvata. Modificala "
                "e salvala di nuovo: {problem}"
            ),
        },
    },
)


class TargetError(ValueError):
    """A target cannot be created, changed or found. Plain-language message."""


class TargetNotFoundError(TargetError):
    """No target has the name asked for."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_target(data: Mapping[str, Any]) -> TargetConfig:
    """``data`` as a target record; :class:`pydantic.ValidationError` otherwise."""
    return _ADAPTER.validate_python(dict(data))


def _describe(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in error['loc']) or '<record>'}: {error['msg']}"
        for error in exc.errors()
    )


class TargetStore:
    """Create, list, change, switch and delete targets."""

    def __init__(self, home: Path | None = None) -> None:
        self.home = Path(home).expanduser() if home is not None else palaia_home()
        self._records: dict[str, TargetConfig] = {}
        #: What is wrong with a record loaded switched off (issue #1196).
        self._problems: dict[str, str] = {}
        #: Records of ``targets.yaml`` that are wrong in shape: kept as they
        #: are and written back unchanged, so a hand-edit can still fix them.
        self._unreadable: list[Any] = []
        self._load()

    @property
    def store_path(self) -> Path:
        return self.home / TARGETS_FILE

    def _load(self) -> None:
        path = self.store_path
        if not path.exists():
            return
        try:
            raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise TargetError(
                f"{path}: could not parse YAML ({exc}). Fix: correct the syntax, or delete "
                "the file to start with no targets."
            ) from exc
        if not raw:
            return
        if not isinstance(raw, Mapping) or not isinstance(raw.get("targets"), list):
            raise TargetError(
                f"{path}: expected a 'targets:' list of records. Fix: correct the file, or "
                "delete it to start over."
            )
        for index, item in enumerate(raw["targets"], start=1):
            data = item if isinstance(item, Mapping) else {}
            try:
                record = parse_target(data)
            except ValidationError as exc:
                # One bad record must not stop the hub (issue #1196): a target
                # an earlier build accepted, or a hand-edited one, loads
                # switched off, with what is wrong, and stays editable; the
                # service refuses to call it until it is saved valid again.
                loaded = self._load_invalid(path, index, data, exc)
                if loaded is None:
                    self._unreadable.append(item)
                    continue
                record = loaded
            self._records[record.name] = record

    def _load_invalid(
        self, path: Path, index: int, data: Mapping[str, Any], exc: ValidationError
    ) -> TargetConfig | None:
        try:
            with collecting_problems() as problems:
                record = parse_target(data)
        except ValidationError as shape:
            logger.warning(
                "%s: target record #%d is invalid and was not loaded (%s). Fix: correct that "
                "record in the file, or remove it.",
                path,
                index,
                _describe(shape),
            )
            return None
        problem = " ".join(problems) or _describe(exc)
        logger.warning(
            "%s: target %r is invalid, so it was loaded switched off. Edit it and save it "
            "again: %s",
            path,
            record.name,
            problem,
        )
        self._problems[record.name] = problem
        return record.model_copy(update={"enabled": False})

    def _commit(self, records: dict[str, TargetConfig]) -> None:
        """Write ``records`` atomically, then make them the current state.

        In that order: a write that fails leaves the running hub on the state
        ``targets.yaml`` still holds, so the API's error and what applies
        agree, before and after a restart.
        """
        self.home.mkdir(parents=True, exist_ok=True)
        payload = {
            "targets": [r.model_dump(mode="json", exclude_none=True) for r in records.values()]
            + list(self._unreadable)
        }
        text = _HEADER + yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
        atomic_write_text(self.store_path, text)
        harden_file(self.store_path)
        self._records = records

    # ------------------------------------------------------------- queries

    def records(self) -> list[TargetConfig]:
        return list(self._records.values())

    def get(self, name: str) -> TargetConfig | None:
        return self._records.get(name)

    def require(self, name: str) -> TargetConfig:
        record = self._records.get(name)
        if record is None:
            raise TargetNotFoundError(_T("not_found", name=name))
        return record

    def problem(self, name: str) -> str | None:
        """What is wrong with the target ``name`` as it was loaded, or
        ``None`` when it is valid (issue #1196)."""
        return self._problems.get(name)

    def secret_names(self) -> set[str]:
        """Every secret any target names (so nothing else takes one over)."""
        names: set[str] = set()
        for record in self._records.values():
            names |= record.secret_names()
        return names

    # ----------------------------------------------------------- mutations

    def create(self, target: TargetConfig) -> TargetConfig:
        if target.name in self._records:
            raise TargetError(_T("exists", name=target.name))
        now = _now()
        record = target.model_copy(update={"created_at": now, "updated_at": now})
        self._commit({**self._records, record.name: record})
        logger.info("created target %r (%s)", record.name, record.kind)
        return record

    def replace(self, name: str, target: TargetConfig) -> TargetConfig:
        old = self.require(name)
        if target.name != name:
            raise TargetError(_T("rename"))
        if target.kind != old.kind:
            raise TargetError(_T("kind_change", old=old.kind, new=target.kind))
        record = target.model_copy(update={"created_at": old.created_at, "updated_at": _now()})
        self._commit({**self._records, name: record})
        # It was validated as it came in, so whatever was wrong is fixed.
        self._problems.pop(name, None)
        logger.info("changed target %r", name)
        return record

    def set_enabled(self, name: str, enabled: bool) -> TargetConfig:
        old = self.require(name)
        problem = self._problems.get(name)
        if enabled and problem is not None:
            raise TargetError(_T("invalid_enable", name=name, problem=problem))
        record = old.model_copy(update={"enabled": enabled, "updated_at": _now()})
        self._commit({**self._records, name: record})
        return record

    def delete(self, name: str) -> None:
        self.require(name)
        self._commit({key: record for key, record in self._records.items() if key != name})
        self._problems.pop(name, None)
        logger.info("deleted target %r", name)


__all__ = [
    "TARGETS_FILE",
    "TargetError",
    "TargetNotFoundError",
    "TargetStore",
    "parse_target",
]
