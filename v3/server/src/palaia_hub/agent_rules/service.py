"""Agent rules: the store and every change to it (SPEC-710).

One :class:`~palaia_hub.state.StateFile` holds the whole document; every
change runs under its lock — read, check, write — so two changes never
interleave and a computer comparing ``revision`` sees exactly one state.

Checks on every write: lengths, the block markers, control characters,
known apps and projects, overrides only of less specific rules, and the
budget: no change may make any briefing longer than the owner's limit
(SPEC-710 "Budgets are enforced when writing").

Who may call these is decided by the routes (owner-only) and the admin
guard; this module records who did (``by``) and keeps every version.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Final

from ..i18n import Text, define_messages
from ..state import StateFile
from .models import (
    AGENT_TEXT_MAX,
    APP_NAMES,
    APPS,
    BRIEFING_MAX,
    BRIEFING_MIN,
    CONTROL_RE,
    HISTORY_MAX,
    HOOK_APPS,
    HOOK_COMMAND_MAX,
    HOOK_EVENT_NAMES,
    HOOK_FIELDS,
    MARKER_RE,
    PROJECT_FIELDS,
    REASON_MAX,
    RULE_FIELDS,
    RULE_TEXT_MAX,
    TRIGGER_MAX,
    AgentRulesDoc,
    AgentText,
    DeviceEntry,
    Hook,
    Project,
    Rule,
    Settings,
    Stamp,
    Version,
    normalize_remote,
    rule_level,
)
from .render import longest_briefing, render_digest

STORE_RELATIVE_PATH: Final = Path("agent_rules.json")

_T = define_messages(
    "agent_rules",
    {
        "en": {
            "not_found_rule": "There is no rule {id}.",
            "not_found_project": "There is no project {id}.",
            "not_found_hook": "There is no hook {id}.",
            "not_found_version": "{what} has no version {version}.",
            "project_exists": "A project with the id {id} already exists. Pick another id.",
            "project_in_use": (
                "Project {id} still has rules: {rules}. Remove them or move them to another "
                "project first."
            ),
            "too_long": "{field} is {length} characters long; at most {limit} fit.",
            "empty": "{field} is empty. Write what it should say.",
            "marker": (
                "{field} contains “palaia:begin” or “palaia:end”, palaia's own "
                "markers in instruction files. Write it without them."
            ),
            "control": "{field} contains an invisible control character. Remove it.",
            "app_unknown": "{app} is not an app palaia knows. Known apps: {apps}.",
            "project_unknown": "There is no project {id}. Create it first under Projects.",
            "needs_when": "A situational rule needs a “when”: the moment it is about.",
            "override_unknown": "The rule to override, {id}, does not exist.",
            "override_level": (
                "A rule can only override a more general rule. {id} is as specific as this "
                "one or more."
            ),
            "override_self": "A rule cannot override itself.",
            "overridden_by": (
                "Rule {id} overrides this one, and a rule can only override a more general "
                "rule. With this change this rule would be as specific as {id} or more, or in "
                "another project. Remove the override from {id} first."
            ),
            "budget": (
                "With this change the briefing for {app}{project} would be {chars} characters "
                "long, over your limit of {limit}. Shorten rules, make some situational (they "
                "take one line), or raise the limit under Settings on the Agent rules page."
            ),
            "budget_below": (
                "The longest briefing now is {chars} characters ({app}{project}); the limit "
                "cannot go below that. Shorten rules first."
            ),
            "budget_range": "The limit must be between {low} and {high} characters.",
            "remote_invalid": (
                "{remote} is not a git address palaia can read. Use one like "
                "github.com/owner/repo or git@github.com:owner/repo.git."
            ),
            "path_invalid": (
                "{path} is not a folder path. Use an absolute path or one starting with ~/."
            ),
            "project_match": "Give the project at least one git address or folder.",
            "hook_apps": "A hook needs at least one of these apps: {apps}.",
            "hook_event": "None of the chosen apps has the event {event}. {details}",
            "hook_timeout": "The timeout must be between 1 and 600 seconds.",
            "import_empty": (
                "There is no rule in the text. Write one rule per line, starting with -."
            ),
            "import_long": "Rule {n} of the text is {length} characters long; at most {limit} fit.",
        },
        "de": {
            "not_found_rule": "Es gibt keine Regel {id}.",
            "not_found_project": "Es gibt kein Projekt {id}.",
            "not_found_hook": "Es gibt keinen Hook {id}.",
            "not_found_version": "{what} hat keine Version {version}.",
            "project_exists": "Es gibt schon ein Projekt mit der Kennung {id}. Wähl eine andere.",
            "project_in_use": (
                "Projekt {id} hat noch Regeln: {rules}. Entferne sie oder verschieb sie zuerst "
                "in ein anderes Projekt."
            ),
            "too_long": "{field} ist {length} Zeichen lang; höchstens {limit} passen.",
            "empty": "{field} ist leer. Schreib, was dort stehen soll.",
            "marker": (
                "{field} enthält „palaia:begin“ oder „palaia:end“, palaias eigene "
                "Markierungen in Anweisungsdateien. Schreib es ohne sie."
            ),
            "control": "{field} enthält ein unsichtbares Steuerzeichen. Entfern es.",
            "app_unknown": "{app} ist keine App, die palaia kennt. Bekannte Apps: {apps}.",
            "project_unknown": "Es gibt kein Projekt {id}. Leg es zuerst unter Projekte an.",
            "needs_when": "Eine Regel für bestimmte Momente braucht ein „Wann“.",
            "override_unknown": "Die Regel, die ersetzt werden soll, {id}, gibt es nicht.",
            "override_level": (
                "Eine Regel kann nur eine allgemeinere Regel ersetzen. {id} ist genauso "
                "speziell wie diese oder spezieller."
            ),
            "override_self": "Eine Regel kann sich nicht selbst ersetzen.",
            "overridden_by": (
                "Regel {id} ersetzt diese Regel, und eine Regel kann nur eine allgemeinere "
                "ersetzen. Mit dieser Änderung wäre diese Regel genauso speziell wie {id} oder "
                "spezieller, oder in einem anderen Projekt. Nimm das Ersetzen zuerst aus {id} "
                "heraus."
            ),
            "budget": (
                "Mit dieser Änderung wäre das Briefing für {app}{project} {chars} Zeichen lang, "
                "über deinem Limit von {limit}. Kürz Regeln, mach manche zu Regeln für "
                "bestimmte Momente (sie brauchen eine Zeile) oder erhöh das Limit in den "
                "Einstellungen der Seite Agent-Regeln."
            ),
            "budget_below": (
                "Das längste Briefing hat jetzt {chars} Zeichen ({app}{project}); darunter kann "
                "das Limit nicht liegen. Kürz zuerst Regeln."
            ),
            "budget_range": "Das Limit muss zwischen {low} und {high} Zeichen liegen.",
            "remote_invalid": (
                "{remote} ist keine Git-Adresse, die palaia lesen kann. Nimm eine wie "
                "github.com/owner/repo oder git@github.com:owner/repo.git."
            ),
            "path_invalid": (
                "{path} ist kein Ordnerpfad. Nimm einen absoluten Pfad oder einen mit ~/."
            ),
            "project_match": "Gib dem Projekt mindestens eine Git-Adresse oder einen Ordner.",
            "hook_apps": "Ein Hook braucht mindestens eine dieser Apps: {apps}.",
            "hook_event": "Keine der gewählten Apps kennt das Ereignis {event}. {details}",
            "hook_timeout": "Die Zeitgrenze muss zwischen 1 und 600 Sekunden liegen.",
            "import_empty": (
                "Im Text steht keine Regel. Schreib eine Regel pro Zeile, beginnend mit -."
            ),
            "import_long": "Regel {n} im Text ist {length} Zeichen lang; höchstens {limit} passen.",
        },
        "es": {
            "not_found_rule": "No existe la regla {id}.",
            "not_found_project": "No existe el proyecto {id}.",
            "not_found_hook": "No existe el hook {id}.",
            "not_found_version": "{what} no tiene la versión {version}.",
            "project_exists": "Ya existe un proyecto con el identificador {id}. Elige otro.",
            "project_in_use": (
                "El proyecto {id} todavía tiene reglas: {rules}. Quítalas o muévelas antes a "
                "otro proyecto."
            ),
            "too_long": "{field} tiene {length} caracteres; caben como máximo {limit}.",
            "empty": "{field} está vacío. Escribe lo que debe decir.",
            "marker": (
                "{field} contiene «palaia:begin» o «palaia:end», las marcas propias "
                "de palaia en los archivos de instrucciones. Escríbelo sin ellas."
            ),
            "control": "{field} contiene un carácter de control invisible. Quítalo.",
            "app_unknown": "{app} no es una app que palaia conozca. Apps conocidas: {apps}.",
            "project_unknown": "No existe el proyecto {id}. Créalo antes en Proyectos.",
            "needs_when": "Una regla para momentos concretos necesita un «cuándo».",
            "override_unknown": "La regla que se quiere reemplazar, {id}, no existe.",
            "override_level": (
                "Una regla solo puede reemplazar a otra más general. {id} es tan específica "
                "como esta o más."
            ),
            "override_self": "Una regla no puede reemplazarse a sí misma.",
            "overridden_by": (
                "La regla {id} reemplaza a esta, y una regla solo puede reemplazar a otra más "
                "general. Con este cambio, esta regla sería tan específica como {id} o más, o "
                "estaría en otro proyecto. Quita primero el reemplazo de {id}."
            ),
            "budget": (
                "Con este cambio el resumen para {app}{project} tendría {chars} caracteres, por "
                "encima de tu límite de {limit}. Acorta reglas, convierte algunas en reglas "
                "para momentos concretos (ocupan una línea) o sube el límite en los ajustes de "
                "la página Reglas de agentes."
            ),
            "budget_below": (
                "El resumen más largo tiene ahora {chars} caracteres ({app}{project}); el límite "
                "no puede quedar por debajo. Acorta reglas primero."
            ),
            "budget_range": "El límite debe estar entre {low} y {high} caracteres.",
            "remote_invalid": (
                "{remote} no es una dirección git que palaia pueda leer. Usa una como "
                "github.com/owner/repo o git@github.com:owner/repo.git."
            ),
            "path_invalid": (
                "{path} no es una ruta de carpeta. Usa una ruta absoluta o una que empiece por ~/."
            ),
            "project_match": "Dale al proyecto al menos una dirección git o una carpeta.",
            "hook_apps": "Un hook necesita al menos una de estas apps: {apps}.",
            "hook_event": "Ninguna de las apps elegidas tiene el evento {event}. {details}",
            "hook_timeout": "El tiempo límite debe estar entre 1 y 600 segundos.",
            "import_empty": (
                "El texto no tiene ninguna regla. Escribe una regla por línea, empezando por -."
            ),
            "import_long": (
                "La regla {n} del texto tiene {length} caracteres; caben como máximo {limit}."
            ),
        },
        "fr": {
            "not_found_rule": "La règle {id} n'existe pas.",
            "not_found_project": "Le projet {id} n'existe pas.",
            "not_found_hook": "Le hook {id} n'existe pas.",
            "not_found_version": "{what} n'a pas de version {version}.",
            "project_exists": "Un projet avec l'identifiant {id} existe déjà. Choisis-en un autre.",
            "project_in_use": (
                "Le projet {id} a encore des règles : {rules}. Supprime-les ou déplace-les "
                "d'abord dans un autre projet."
            ),
            "too_long": "{field} fait {length} caractères ; au plus {limit} tiennent.",
            "empty": "{field} est vide. Écris ce qu'il doit dire.",
            "marker": (
                "{field} contient « palaia:begin » ou « palaia:end », les marqueurs "
                "de palaia dans les fichiers d'instructions. Écris-le sans eux."
            ),
            "control": "{field} contient un caractère de contrôle invisible. Supprime-le.",
            "app_unknown": "{app} n'est pas une app que palaia connaît. Apps connues : {apps}.",
            "project_unknown": "Le projet {id} n'existe pas. Crée-le d'abord sous Projets.",
            "needs_when": "Une règle pour des moments précis a besoin d'un « quand ».",
            "override_unknown": "La règle à remplacer, {id}, n'existe pas.",
            "override_level": (
                "Une règle ne peut remplacer qu'une règle plus générale. {id} est aussi précise "
                "que celle-ci, ou plus."
            ),
            "override_self": "Une règle ne peut pas se remplacer elle-même.",
            "overridden_by": (
                "La règle {id} remplace celle-ci, et une règle ne peut remplacer qu'une règle "
                "plus générale. Avec cette modification, celle-ci serait aussi précise que "
                "{id}, ou plus, ou dans un autre projet. Retire d'abord le remplacement de {id}."
            ),
            "budget": (
                "Avec cette modification, le briefing pour {app}{project} ferait {chars} "
                "caractères, au-delà de ta limite de {limit}. Raccourcis des règles, fais-en "
                "des règles pour des moments précis (une ligne chacune) ou relève la limite "
                "dans les réglages de la page Règles des agents."
            ),
            "budget_below": (
                "Le briefing le plus long fait maintenant {chars} caractères ({app}{project}) ; "
                "la limite ne peut pas descendre en dessous. Raccourcis d'abord des règles."
            ),
            "budget_range": "La limite doit être comprise entre {low} et {high} caractères.",
            "remote_invalid": (
                "{remote} n'est pas une adresse git que palaia sait lire. Utilise une adresse "
                "comme github.com/owner/repo ou git@github.com:owner/repo.git."
            ),
            "path_invalid": (
                "{path} n'est pas un chemin de dossier. Utilise un chemin absolu ou "
                "commençant par ~/."
            ),
            "project_match": "Donne au projet au moins une adresse git ou un dossier.",
            "hook_apps": "Un hook a besoin d'au moins une de ces apps : {apps}.",
            "hook_event": "Aucune des apps choisies n'a l'événement {event}. {details}",
            "hook_timeout": "Le délai doit être compris entre 1 et 600 secondes.",
            "import_empty": (
                "Le texte ne contient aucune règle. Écris une règle par ligne, commençant par -."
            ),
            "import_long": (
                "La règle {n} du texte fait {length} caractères ; au plus {limit} tiennent."
            ),
        },
        "it": {
            "not_found_rule": "La regola {id} non esiste.",
            "not_found_project": "Il progetto {id} non esiste.",
            "not_found_hook": "L'hook {id} non esiste.",
            "not_found_version": "{what} non ha la versione {version}.",
            "project_exists": (
                "Esiste già un progetto con l'identificativo {id}. Scegline un altro."
            ),
            "project_in_use": (
                "Il progetto {id} ha ancora delle regole: {rules}. Rimuovile o spostale prima "
                "in un altro progetto."
            ),
            "too_long": "{field} è lungo {length} caratteri; ne entrano al massimo {limit}.",
            "empty": "{field} è vuoto. Scrivi cosa deve dire.",
            "marker": (
                "{field} contiene «palaia:begin» o «palaia:end», i marcatori di "
                "palaia nei file di istruzioni. Scrivilo senza."
            ),
            "control": "{field} contiene un carattere di controllo invisibile. Toglilo.",
            "app_unknown": "{app} non è un'app che palaia conosce. App conosciute: {apps}.",
            "project_unknown": "Il progetto {id} non esiste. Crealo prima in Progetti.",
            "needs_when": "Una regola per momenti precisi ha bisogno di un «quando».",
            "override_unknown": "La regola da sostituire, {id}, non esiste.",
            "override_level": (
                "Una regola può sostituire solo una regola più generale. {id} è specifica "
                "quanto questa o di più."
            ),
            "override_self": "Una regola non può sostituire sé stessa.",
            "overridden_by": (
                "La regola {id} sostituisce questa, e una regola può sostituire solo una regola "
                "più generale. Con questa modifica questa regola sarebbe specifica quanto {id} "
                "o di più, oppure in un altro progetto. Togli prima la sostituzione da {id}."
            ),
            "budget": (
                "Con questa modifica il briefing per {app}{project} sarebbe lungo {chars} "
                "caratteri, oltre il tuo limite di {limit}. Accorcia delle regole, rendine "
                "alcune regole per momenti precisi (occupano una riga) o alza il limite nelle "
                "impostazioni della pagina Regole degli agenti."
            ),
            "budget_below": (
                "Il briefing più lungo ora è di {chars} caratteri ({app}{project}); il limite "
                "non può scendere sotto. Accorcia prima delle regole."
            ),
            "budget_range": "Il limite deve essere tra {low} e {high} caratteri.",
            "remote_invalid": (
                "{remote} non è un indirizzo git che palaia sa leggere. Usane uno come "
                "github.com/owner/repo o git@github.com:owner/repo.git."
            ),
            "path_invalid": (
                "{path} non è il percorso di una cartella. Usa un percorso assoluto o che "
                "inizia con ~/."
            ),
            "project_match": "Dai al progetto almeno un indirizzo git o una cartella.",
            "hook_apps": "Un hook ha bisogno di almeno una di queste app: {apps}.",
            "hook_event": "Nessuna delle app scelte ha l'evento {event}. {details}",
            "hook_timeout": "Il tempo limite deve essere tra 1 e 600 secondi.",
            "import_empty": (
                "Nel testo non c'è nessuna regola. Scrivi una regola per riga, iniziando con -."
            ),
            "import_long": (
                "La regola {n} del testo è lunga {length} caratteri; ne entrano al massimo {limit}."
            ),
        },
    },
)


_F = define_messages(
    "agent_rules_fields",
    {
        "en": {
            "rule": "The rule",
            "when": "“When”",
            "recall": "“What to look up”",
            "reason": "The reason",
            "name": "The name",
            "agent_text": "The agent text",
            "command": "The command",
            "matcher": "The matcher",
        },
        "de": {
            "rule": "Die Regel",
            "when": "„Wann“",
            "recall": "„Was nachschlagen“",
            "reason": "Die Begründung",
            "name": "Der Name",
            "agent_text": "Der Agent-Text",
            "command": "Der Befehl",
            "matcher": "Der Filter",
        },
        "es": {
            "rule": "La regla",
            "when": "«Cuándo»",
            "recall": "«Qué consultar»",
            "reason": "El motivo",
            "name": "El nombre",
            "agent_text": "El texto para agentes",
            "command": "El comando",
            "matcher": "El filtro",
        },
        "fr": {
            "rule": "La règle",
            "when": "« Quand »",
            "recall": "« Quoi consulter »",
            "reason": "La raison",
            "name": "Le nom",
            "agent_text": "Le texte pour les agents",
            "command": "La commande",
            "matcher": "Le filtre",
        },
        "it": {
            "rule": "La regola",
            "when": "«Quando»",
            "recall": "«Cosa consultare»",
            "reason": "Il motivo",
            "name": "Il nome",
            "agent_text": "Il testo per gli agenti",
            "command": "Il comando",
            "matcher": "Il filtro",
        },
    },
)


class AgentRulesError(Exception):
    """A refused change: ``status`` for HTTP, ``message`` in the caller's language."""

    def __init__(self, status: int, message: Text) -> None:
        super().__init__(str(message))
        self.status = status
        self.message = message

    def __str__(self) -> str:
        return str(self.message)


def _refuse(status: int, key: str, **params: object) -> AgentRulesError:
    return AgentRulesError(status, _T.later(key, **params))


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_id(prefix: str, taken: set[str]) -> str:
    alphabet = "abcdefghijkmnpqrstuvwxyz23456789"
    while True:
        candidate = prefix + "".join(secrets.choice(alphabet) for _ in range(6))
        if candidate not in taken:
            return candidate


def _check_text(field_key: str, value: str, limit: int, *, required: bool = True) -> str:
    field = _F.later(field_key)
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if required and not text:
        raise _refuse(400, "empty", field=field)
    if len(text) > limit:
        raise _refuse(400, "too_long", field=field, length=len(text), limit=limit)
    if MARKER_RE.search(text):
        raise _refuse(400, "marker", field=field)
    if CONTROL_RE.search(text):
        raise _refuse(400, "control", field=field)
    return text


def _check_apps(apps: Sequence[str]) -> list[str]:
    out: list[str] = []
    for app in apps:
        if app not in APPS or app == "generic":
            raise _refuse(400, "app_unknown", app=app, apps=", ".join(APPS[:-1]))
        if app not in out:
            out.append(app)
    return out


_PATH_RE: Final = re.compile(r"^(~/|/|[A-Za-z]:[\\/]).+")


def _snapshot(item: Any, fields: Sequence[str]) -> dict[str, Any]:
    data: dict[str, Any] = item.model_dump(mode="json")
    return {name: data[name] for name in fields}


def _push_history(
    item: Any, fields: Sequence[str], stamp: Stamp, change: str, **extra: Any
) -> None:
    item.history.append(
        Version(
            version=item.version,
            at=stamp.at,
            by=stamp.by,
            change=change,  # type: ignore[arg-type]
            snapshot=_snapshot(item, fields),
            **extra,
        )
    )
    if len(item.history) > HISTORY_MAX:
        del item.history[: len(item.history) - HISTORY_MAX]


def hook_sha(event: str, matcher: str, command: str, timeout_s: int) -> str:
    raw = "\n".join([event, matcher, command, str(timeout_s)]).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _parse(raw: bytes) -> AgentRulesDoc:
    return AgentRulesDoc.model_validate_json(raw)


def _dump(doc: AgentRulesDoc) -> bytes:
    return doc.model_dump_json(indent=1).encode("utf-8")


@dataclass(frozen=True)
class RuleInput:
    text: str
    kind: str = "always"
    when: str | None = None
    recall: str | None = None
    project: str | None = None
    apps: Sequence[str] = ()
    overrides: Sequence[str] = ()
    reason: str = ""
    review_by: date | None = None
    enabled: bool = True
    order: int | None = None


@dataclass(frozen=True)
class ProjectInput:
    name: str
    remotes: Sequence[str] = ()
    paths: Sequence[str] = ()


@dataclass(frozen=True)
class HookInput:
    name: str
    event: str
    command: str
    apps: Sequence[str]
    matcher: str = ""
    timeout_s: int = 30
    enabled: bool = True


#: Called after a change was written: ``(what, id, change, by, revision)``.
OnChange = Callable[[str, str, str, str, int], None]


class AgentRulesService:
    """Every read and change of the agent rules document."""

    def __init__(
        self,
        path: Path,
        *,
        on_change: OnChange | None = None,
        on_digest_change: Callable[[], None] | None = None,
    ) -> None:
        self.path = path
        self._state: StateFile[AgentRulesDoc] = StateFile(
            path,
            what="the agent rules",
            parse=_parse,
            dump=_dump,
            default=AgentRulesDoc,
            fix=(
                "Fix: restore the file from a backup. Removing it deletes every rule, "
                "project, agent text and hook kept in palaia."
            ),
        )
        self.on_change = on_change
        self.on_digest_change = on_digest_change
        with self._state.lock:
            self._state.sweep()

    # ---- reading -------------------------------------------------------------------------

    def load(self) -> AgentRulesDoc:
        with self._state.lock:
            return self._state.load()

    def digest(self) -> str | None:
        return render_digest(self.load())

    # ---- the write path ------------------------------------------------------------------

    def _change(
        self,
        what: str,
        by: str,
        mutate: Callable[[AgentRulesDoc, Stamp], tuple[str, str, Any]],
        *,
        check_budget: bool = True,
    ) -> Any:
        """Load, change, check, write — under the lock; then tell listeners."""
        with self._state.lock:
            doc = self._state.load()
            digest_before = render_digest(doc)
            work = doc.model_copy(deep=True)
            stamp = Stamp(at=_now(), by=by)
            item_id, change, result = mutate(work, stamp)
            if check_budget:
                self._check_budget(work, longest_briefing(doc)[0])
            work.revision = doc.revision + 1
            self._state.save(work)
            digest_after = render_digest(work)
        if self.on_change is not None:
            self.on_change(what, item_id, change, by, work.revision)
        if digest_after != digest_before and self.on_digest_change is not None:
            self.on_digest_change()
        return result

    @staticmethod
    def _check_budget(doc: AgentRulesDoc, chars_before: int) -> None:
        """Refuse a change that leaves a briefing over the limit. One already
        over it (rc23 let a removal do that) may still be made shorter: only
        a change that does not shorten the longest one is refused."""
        chars, app, project = longest_briefing(doc)
        limit = doc.settings.briefing_max_chars
        if chars > limit and chars >= chars_before:
            raise _refuse(
                400,
                "budget",
                app=APP_NAMES[app],
                project=f" / {project}" if project else "",
                chars=chars,
                limit=limit,
            )

    # ---- rules ---------------------------------------------------------------------------

    def _validated_rule(
        self,
        doc: AgentRulesDoc,
        data: RuleInput,
        rule_id: str,
        *,
        check_overridden: bool = True,
    ) -> dict[str, Any]:
        """The checked fields of rule ``rule_id`` as ``data`` would set them:
        every override it names points at a more general rule, and every
        rule that overrides it stays more specific than it
        (``check_overridden``; off only for a rule that is gone after the
        change)."""
        text = _check_text("rule", data.text, RULE_TEXT_MAX)
        kind = data.kind if data.kind in ("always", "situational") else "always"
        when = _check_text("when", data.when or "", TRIGGER_MAX, required=False) or None
        recall = _check_text("recall", data.recall or "", TRIGGER_MAX, required=False)
        if kind == "situational" and not when:
            raise _refuse(400, "needs_when")
        if kind == "always":
            when, recall = None, ""
        reason = _check_text("reason", data.reason, REASON_MAX, required=False)
        project = data.project or None
        if project is not None and doc.project(project) is None:
            raise _refuse(400, "project_unknown", id=project)
        apps = _check_apps(data.apps)
        level = 1 + (1 if apps else 0) + (2 if project else 0)
        overrides: list[str] = []
        for target_id in data.overrides:
            if target_id == rule_id:
                raise _refuse(400, "override_self")
            target = doc.rule(target_id)
            if target is None or target.removed:
                raise _refuse(400, "override_unknown", id=target_id)
            if rule_level(target) >= level or (
                target.project is not None and target.project != project
            ):
                raise _refuse(400, "override_level", id=target_id)
            if target_id not in overrides:
                overrides.append(target_id)
        if check_overridden:
            # The other direction (pre-rc23 review): a rule that overrides this
            # one must stay the more specific one. Otherwise its override hides
            # a rule that should win — or, when this one overrides it back,
            # both drop out of every briefing.
            for other in doc.rules:
                if other.id == rule_id or other.removed or rule_id not in other.overrides:
                    continue
                if level >= rule_level(other) or (project is not None and project != other.project):
                    raise _refuse(400, "overridden_by", id=other.id)
        return {
            "text": text,
            "kind": kind,
            "when": when,
            "recall": recall or None,
            "project": project,
            "apps": apps,
            "overrides": overrides,
            "reason": reason,
            "review_by": data.review_by,
            "enabled": data.enabled,
        }

    def create_rule(self, data: RuleInput, *, by: str) -> Rule:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Rule]:
            rule_id = _new_id("r-", {r.id for r in doc.rules})
            fields = self._validated_rule(doc, data, rule_id)
            order = data.order
            if order is None:
                order = 1 + max((r.order for r in doc.rules), default=0)
            rule = Rule(id=rule_id, order=order, created=stamp, updated=stamp, **fields)
            _push_history(rule, RULE_FIELDS, stamp, "created")
            doc.rules.append(rule)
            return rule.id, "created", rule

        rule: Rule = self._change("rule", by, mutate)
        return rule

    def _require_rule(self, doc: AgentRulesDoc, rule_id: str) -> Rule:
        rule = doc.rule(rule_id)
        if rule is None:
            raise _refuse(404, "not_found_rule", id=rule_id)
        return rule

    def rule_history(self, rule_id: str) -> list[Version]:
        return list(self._require_rule(self.load(), rule_id).history)

    def update_rule(self, rule_id: str, data: RuleInput, *, by: str) -> Rule:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Rule]:
            rule = self._require_rule(doc, rule_id)
            fields = self._validated_rule(doc, data, rule_id)
            for name, value in fields.items():
                setattr(rule, name, value)
            if data.order is not None:
                rule.order = data.order
            rule.removed = False
            rule.version += 1
            rule.updated = stamp
            _push_history(rule, RULE_FIELDS, stamp, "edited")
            return rule.id, "edited", rule

        rule: Rule = self._change("rule", by, mutate)
        return rule

    def remove_rule(self, rule_id: str, *, by: str) -> Rule:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Rule]:
            rule = self._require_rule(doc, rule_id)
            rule.removed = True
            rule.version += 1
            rule.updated = stamp
            _push_history(rule, RULE_FIELDS, stamp, "removed")
            # Nothing may keep overriding a rule that is gone.
            self._drop_override(doc, rule_id, stamp)
            return rule.id, "removed", rule

        # Checked too (issue #1258): the rules it overrode apply again, and
        # they can be longer than it was.
        rule: Rule = self._change("rule", by, mutate)
        return rule

    @staticmethod
    def _drop_override(doc: AgentRulesDoc, rule_id: str, stamp: Stamp) -> None:
        """Take ``rule_id`` out of every rule that overrides it; each rule
        changed that way gets its own new version (issue #1258)."""
        for other in doc.rules:
            if rule_id in other.overrides:
                other.overrides = [o for o in other.overrides if o != rule_id]
                other.version += 1
                other.updated = stamp
                _push_history(other, RULE_FIELDS, stamp, "edited")

    def restore_rule(self, rule_id: str, version: int, *, by: str) -> Rule:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Rule]:
            rule = self._require_rule(doc, rule_id)
            old = next((v for v in rule.history if v.version == version), None)
            if old is None:
                raise _refuse(404, "not_found_version", what=rule_id, version=version)
            snap = old.snapshot
            fields = self._validated_rule(
                doc,
                RuleInput(
                    text=snap["text"],
                    kind=snap["kind"],
                    when=snap["when"],
                    recall=snap["recall"],
                    project=snap["project"],
                    apps=snap["apps"],
                    overrides=[
                        o for o in snap["overrides"] if (t := doc.rule(o)) and not t.removed
                    ],
                    reason=snap["reason"],
                    review_by=date.fromisoformat(snap["review_by"]) if snap["review_by"] else None,
                    enabled=snap["enabled"],
                ),
                rule_id,
                check_overridden=not snap["removed"],
            )
            for name, value in fields.items():
                setattr(rule, name, value)
            rule.removed = bool(snap["removed"])
            if rule.removed:
                # As for a removal: nothing keeps overriding a rule that is gone.
                self._drop_override(doc, rule_id, stamp)
            rule.order = int(snap["order"])
            rule.version += 1
            rule.updated = stamp
            _push_history(rule, RULE_FIELDS, stamp, "restored", restored_from=version)
            return rule.id, "restored", rule

        rule: Rule = self._change("rule", by, mutate)
        return rule

    def import_rules(
        self,
        text: str,
        *,
        project: str | None,
        apps: Sequence[str],
        kind: str,
        when: str | None,
        apply: bool,
        by: str,
    ) -> list[str]:
        """One rule per bullet (or paragraph). ``apply=False`` only lists them;
        ``apply=True`` adds all or none."""
        items = split_rules(text)
        if not items:
            raise _refuse(400, "import_empty")
        for n, item in enumerate(items, start=1):
            if len(item) > RULE_TEXT_MAX:
                raise _refuse(400, "import_long", n=n, length=len(item), limit=RULE_TEXT_MAX)
        if not apply:
            # Check the shared fields now, so the preview fails where the
            # import would.
            doc = self.load()
            self._validated_rule(
                doc,
                RuleInput(text=items[0], kind=kind, when=when, project=project, apps=apps),
                "",
            )
            return items

        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, list[str]]:
            ids: list[str] = []
            order = max((r.order for r in doc.rules), default=0)
            for item in items:
                rule_id = _new_id("r-", {r.id for r in doc.rules})
                fields = self._validated_rule(
                    doc,
                    RuleInput(text=item, kind=kind, when=when, project=project, apps=apps),
                    rule_id,
                )
                order += 1
                rule = Rule(id=rule_id, order=order, created=stamp, updated=stamp, **fields)
                _push_history(rule, RULE_FIELDS, stamp, "created")
                doc.rules.append(rule)
                ids.append(rule_id)
            return ",".join(ids), "created", ids

        result: list[str] = self._change("rule", f"import:{by}", mutate)
        return result

    # ---- projects ------------------------------------------------------------------------

    def _validated_project(self, data: ProjectInput) -> dict[str, Any]:
        name = _check_text("name", data.name, 80)
        remotes: list[str] = []
        for remote in data.remotes:
            normal = normalize_remote(remote)
            if not normal:
                raise _refuse(400, "remote_invalid", remote=remote)
            if normal not in remotes:
                remotes.append(normal)
        paths: list[str] = []
        for path in data.paths:
            clean = path.strip().rstrip("/\\") or path.strip()
            if not _PATH_RE.match(clean) or CONTROL_RE.search(clean):
                raise _refuse(400, "path_invalid", path=path)
            if clean not in paths:
                paths.append(clean)
        if not remotes and not paths:
            raise _refuse(400, "project_match")
        return {"name": name, "remotes": remotes, "paths": paths}

    def create_project(self, project_id: str, data: ProjectInput, *, by: str) -> Project:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Project]:
            if doc.project(project_id) is not None:
                raise _refuse(409, "project_exists", id=project_id)
            fields = self._validated_project(data)
            project = Project(id=project_id, created=stamp, updated=stamp, **fields)
            _push_history(project, PROJECT_FIELDS, stamp, "created")
            doc.projects.append(project)
            return project.id, "created", project

        project: Project = self._change("project", by, mutate)
        return project

    def _require_project(self, doc: AgentRulesDoc, project_id: str) -> Project:
        project = doc.project(project_id)
        if project is None:
            raise _refuse(404, "not_found_project", id=project_id)
        return project

    def update_project(self, project_id: str, data: ProjectInput, *, by: str) -> Project:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Project]:
            project = self._require_project(doc, project_id)
            for name, value in self._validated_project(data).items():
                setattr(project, name, value)
            project.version += 1
            project.updated = stamp
            _push_history(project, PROJECT_FIELDS, stamp, "edited")
            return project.id, "edited", project

        project: Project = self._change("project", by, mutate)
        return project

    def delete_project(self, project_id: str, *, by: str) -> None:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, None]:
            self._require_project(doc, project_id)
            users = [r.id for r in doc.rules if r.project == project_id and not r.removed]
            if users:
                raise _refuse(409, "project_in_use", id=project_id, rules=", ".join(users))
            # Removed rules of the project keep their history, without a project.
            for rule in doc.rules:
                if rule.project == project_id:
                    rule.project = None
            doc.projects = [p for p in doc.projects if p.id != project_id]
            return project_id, "removed", None

        self._change("project", by, mutate, check_budget=False)

    # ---- agent texts ---------------------------------------------------------------------

    def _text_doc(self, doc: AgentRulesDoc, key: str) -> AgentText:
        if key == "global":
            return doc.global_text
        if key.startswith("project:"):
            return self._require_project(doc, key[len("project:") :]).text
        raise _refuse(404, "not_found_project", id=key)

    def set_text(self, key: str, body: str, *, by: str) -> AgentText:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, AgentText]:
            text = self._text_doc(doc, key)
            text.body = _check_text("agent_text", body, AGENT_TEXT_MAX, required=False)
            text.version += 1
            text.updated = stamp
            _push_history(text, ("body",), stamp, "edited")
            return key, "edited", text

        text: AgentText = self._change("text", by, mutate, check_budget=False)
        return text

    def restore_text(self, key: str, version: int, *, by: str) -> AgentText:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, AgentText]:
            text = self._text_doc(doc, key)
            old = next((v for v in text.history if v.version == version), None)
            if old is None:
                raise _refuse(404, "not_found_version", what=key, version=version)
            text.body = str(old.snapshot["body"])
            text.version += 1
            text.updated = stamp
            _push_history(text, ("body",), stamp, "restored", restored_from=version)
            return key, "restored", text

        text: AgentText = self._change("text", by, mutate, check_budget=False)
        return text

    def text_history(self, key: str) -> list[Version]:
        return list(self._text_doc(self.load(), key).history)

    # ---- hooks ---------------------------------------------------------------------------

    def _validated_hook(self, data: HookInput) -> dict[str, Any]:
        name = _check_text("name", data.name, 80)
        command = _check_text("command", data.command, HOOK_COMMAND_MAX)
        matcher = _check_text("matcher", data.matcher, 200, required=False)
        apps = [a for a in _check_apps(data.apps)]
        hook_apps = [a for a in apps if a in HOOK_APPS]
        if not hook_apps or len(hook_apps) != len(apps):
            raise _refuse(400, "hook_apps", apps=", ".join(APP_NAMES[a] for a in HOOK_APPS))
        names = HOOK_EVENT_NAMES.get(data.event)
        if names is None or not any(a in names for a in apps):
            missing = ", ".join(APP_NAMES[a] for a in apps)
            raise _refuse(400, "hook_event", event=data.event, details=missing)
        if not 1 <= data.timeout_s <= 600:
            raise _refuse(400, "hook_timeout")
        return {
            "name": name,
            "event": data.event,
            "matcher": matcher,
            "command": command,
            "timeout_s": data.timeout_s,
            "apps": apps,
            "enabled": data.enabled,
            "sha": hook_sha(data.event, matcher, command, data.timeout_s),
        }

    def create_hook(self, data: HookInput, *, by: str) -> Hook:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Hook]:
            hook_id = _new_id("h-", {h.id for h in doc.hooks})
            hook = Hook(id=hook_id, created=stamp, updated=stamp, **self._validated_hook(data))
            _push_history(hook, HOOK_FIELDS, stamp, "created")
            doc.hooks.append(hook)
            return hook.id, "created", hook

        hook: Hook = self._change("hook", by, mutate, check_budget=False)
        return hook

    def _require_hook(self, doc: AgentRulesDoc, hook_id: str) -> Hook:
        hook = doc.hook(hook_id)
        if hook is None:
            raise _refuse(404, "not_found_hook", id=hook_id)
        return hook

    def update_hook(self, hook_id: str, data: HookInput, *, by: str) -> Hook:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Hook]:
            hook = self._require_hook(doc, hook_id)
            for name, value in self._validated_hook(data).items():
                setattr(hook, name, value)
            hook.removed = False
            hook.version += 1
            hook.updated = stamp
            _push_history(hook, HOOK_FIELDS, stamp, "edited")
            return hook.id, "edited", hook

        hook: Hook = self._change("hook", by, mutate, check_budget=False)
        return hook

    def delete_hook(self, hook_id: str, *, by: str) -> Hook:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Hook]:
            hook = self._require_hook(doc, hook_id)
            hook.removed = True
            hook.version += 1
            hook.updated = stamp
            _push_history(hook, HOOK_FIELDS, stamp, "removed")
            return hook.id, "removed", hook

        hook: Hook = self._change("hook", by, mutate, check_budget=False)
        return hook

    # ---- settings ------------------------------------------------------------------------

    def set_settings(
        self, *, briefing_max_chars: int | None, instructions_digest: bool | None, by: str
    ) -> Settings:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, Settings]:
            if briefing_max_chars is not None:
                if not BRIEFING_MIN <= briefing_max_chars <= BRIEFING_MAX:
                    raise _refuse(400, "budget_range", low=BRIEFING_MIN, high=BRIEFING_MAX)
                chars, app, project = longest_briefing(doc)
                if chars > briefing_max_chars:
                    raise _refuse(
                        400,
                        "budget_below",
                        chars=chars,
                        app=APP_NAMES[app],
                        project=f" / {project}" if project else "",
                    )
                doc.settings.briefing_max_chars = briefing_max_chars
            if instructions_digest is not None:
                doc.settings.instructions_digest = instructions_digest
            return "settings", "edited", doc.settings

        settings: Settings = self._change("settings", by, mutate)
        return settings

    # ---- computers -----------------------------------------------------------------------

    def device(self, device_id: str) -> DeviceEntry:
        return self.load().devices.get(device_id) or DeviceEntry()

    def set_device_stopped(self, device_id: str, stopped: bool, *, by: str) -> DeviceEntry:
        def mutate(doc: AgentRulesDoc, stamp: Stamp) -> tuple[str, str, DeviceEntry]:
            entry = doc.devices.get(device_id) or DeviceEntry()
            entry.stopped = stopped
            doc.devices[device_id] = entry
            return device_id, "stopped" if stopped else "resumed", entry

        entry: DeviceEntry = self._change("device", by, mutate, check_budget=False)
        return entry

    def record_report(
        self, device_id: str, report: dict[str, Any]
    ) -> tuple[DeviceEntry, list[dict[str, Any]]]:
        """Keep a computer's latest report; return the files that newly show
        a conflict (``changed``, ``removed``, ``damaged``)."""
        with self._state.lock:
            doc = self._state.load()
            entry = doc.devices.get(device_id) or DeviceEntry()
            before = {
                key: f.get("state")
                for f in _file_entries(entry.report)
                if (key := _file_key(f)) is not None
            }
            entry.report = report
            entry.reported_at = _now()
            doc.devices[device_id] = entry
            # A report is no change of rules: the revision stays.
            self._state.save(doc)
        conflicts = [
            f
            for f in _file_entries(report)
            if f.get("state") in ("changed", "removed", "damaged")
            and (key := _file_key(f)) is not None
            and before.get(key) != f.get("state")
        ]
        return entry, conflicts

    def forget_device(self, device_id: str) -> None:
        with self._state.lock:
            doc = self._state.load()
            if device_id in doc.devices:
                del doc.devices[device_id]
                self._state.save(doc)


def _file_entries(report: dict[str, Any] | None) -> list[dict[str, Any]]:
    files = (report or {}).get("files")
    return [f for f in files if isinstance(f, dict)] if isinstance(files, list) else []


def _file_key(entry: dict[str, Any]) -> tuple[str | None, str | None, str | None] | None:
    """What tells a reported file from the others; ``None`` for an entry that
    is no valid one (rc23 stored whatever a computer sent, issue #1258)."""
    slot, repo, level = entry.get("slot"), entry.get("repo"), entry.get("level")
    if all(value is None or isinstance(value, str) for value in (slot, repo, level)):
        return slot, repo, level
    return None


_BULLET_RE: Final = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")


def split_rules(text: str) -> list[str]:
    """The rules in pasted Markdown: one per bullet or numbered item, with its
    indented continuation lines; without any bullet, one per paragraph.
    Headings are left out."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    has_bullets = any(_BULLET_RE.match(line) for line in lines)
    items: list[list[str]] = []
    if has_bullets:
        current: list[str] | None = None
        for line in lines:
            match = _BULLET_RE.match(line)
            if match is not None and not line.startswith(("    ", "\t")):
                current = [match.group(1).strip()]
                items.append(current)
            elif current is not None and line.strip() and line[:1] in (" ", "\t"):
                current.append(line.strip())
            elif not line.strip() or line.lstrip().startswith("#"):
                current = None if line.lstrip().startswith("#") else current
            else:
                current = None
    else:
        paragraph: list[str] = []
        for line in [*lines, ""]:
            if line.strip() and not line.lstrip().startswith("#"):
                paragraph.append(line.strip())
            elif paragraph:
                items.append(paragraph)
                paragraph = []
    return [" ".join(part for part in item if part).strip() for item in items if any(item)]


__all__ = [
    "STORE_RELATIVE_PATH",
    "AgentRulesError",
    "AgentRulesService",
    "HookInput",
    "ProjectInput",
    "RuleInput",
    "hook_sha",
    "split_rules",
]
