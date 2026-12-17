"""Signing in to an AI tool on behalf of an AI app (SPEC-703 "AI tools").

The dashboard shows a tool's sign-in in a terminal panel. An AI app that
manages palaia (SPEC-703) has no terminal: it starts the same sign-in here,
gets back the link and the device code the tool printed, hands them to the
user, and — for the tools that ask for a code to be pasted back (Claude
Code, Antigravity) — passes on the code the user gives it.

The sign-in command keeps running in the background between those calls,
exactly as in the terminal panel: a device-code flow (Codex, Grok) finishes
by itself once the user confirmed in the browser. What the tool prints is
held in memory only while the sign-in runs, read for the link and the code,
and dropped when it ends; nothing of it is logged or stored, and it ends
after 15 minutes at the latest (the helper's own cap as well).
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..i18n import define_messages
from .client import ExitFrame, HelperClient, LoginSession, OutputFrame
from .model_settings import ToolName

#: How long a sign-in may stay open, like the dashboard's terminal panel.
SIGN_IN_LIMIT_SECONDS = 15 * 60
#: How long :meth:`AgentSignIns.start` waits for the tool to print its link.
LINK_WAIT_SECONDS = 30.0
#: How long :meth:`AgentSignIns.send_code` waits for the command to end.
CODE_WAIT_SECONDS = 60.0
#: The output kept per sign-in (the newest part), in bytes.
OUTPUT_KEEP_BYTES = 64 * 1024
#: Wide enough that no tool wraps its sign-in link.
SIGN_IN_COLS = 400
SIGN_IN_ROWS = 40

#: Tools whose sign-in asks for a code to be pasted back into it.
PASTES_CODE: frozenset[str] = frozenset({"claude", "agy"})

#: Tools whose sign-in first asks, in a menu, which account to use (Grok Build
#: 2.x: "Sign in with Cursor" or "Sign in with Grok"). Without a terminal there
#: is no one to answer it, so these sign in from the dashboard only.
MENU_SIGN_IN: frozenset[str] = frozenset({"grok"})

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
_URL = re.compile(r"https?://[^\s\"'<>`]+")
_TRAILING = re.compile(r"[.,;:!?)\]}'\"]+$")
# The same rule as the dashboard's (web/src/lib/terminalText.ts): RFC 8628
# style user codes, on a line of their own or on a line that says "code".
_CODE = re.compile(r"(?<![\w-])([A-Z0-9]{4,6}(?:-[A-Z0-9]{4,6}){1,2})(?![\w-])")
_ALONE = re.compile(r"^[\s\"'`:>*•-]*([A-Z0-9]{4,6}(?:-[A-Z0-9]{4,6}){1,2})[\s\"'`.]*$")
_SAYS_CODE = re.compile(r"\bcode\b", re.IGNORECASE)
#: What the user may pass back: one line of printable text.
_PASTED_CODE = re.compile(r"^[\x21-\x7e]{1,400}$")


def screen_text(raw: bytes) -> str:
    """Output as a terminal would show it: no colour codes, no redrawn parts."""
    text = _ANSI.sub("", raw.decode("utf-8", errors="replace")).replace("\r\n", "\n")
    return "\n".join(line.rsplit("\r", 1)[-1] for line in text.split("\n"))


def find_links(text: str) -> list[str]:
    found: list[str] = []
    for match in _URL.finditer(text):
        link = _TRAILING.sub("", match.group(0))
        if link not in found:
            found.append(link)
    return found


def find_device_code(text: str) -> str | None:
    code: str | None = None
    for raw in text.split("\n"):
        line = _URL.sub(" ", raw)
        alone = _ALONE.match(line)
        if alone and re.search(r"[A-Z]", alone.group(1)):
            code = alone.group(1)
            continue
        if not _SAYS_CODE.search(line):
            continue
        for match in _CODE.finditer(line):
            if re.search(r"[A-Z]", match.group(1)):
                code = match.group(1)
    return code


_T = define_messages(
    "aitools_agent_sign_in",
    {
        "en": {
            "unknown_sign_in": (
                "There is no such sign-in (it ended more than 15 minutes ago, or palaia "
                "restarted). Start a new one."
            ),
            "unsupported": (
                "This tool asks in its own sign-in window which account to use, so it is "
                "signed in from palaia's dashboard: Settings › AI tools › Sign in."
            ),
            "sign_in_ended": "This sign-in already ended. Start a new one if needed.",
            "bad_code": (
                "The code must be one line of letters, digits and punctuation, as the "
                "browser showed it."
            ),
        },
        "de": {
            "unknown_sign_in": (
                "Diese Anmeldung gibt es nicht (sie ist vor mehr als 15 Minuten zu Ende "
                "gegangen, oder palaia wurde neu gestartet). Starte eine neue."
            ),
            "unsupported": (
                "Dieses Tool fragt in seinem eigenen Anmeldefenster, welches Konto genutzt "
                "werden soll, deshalb meldest du es im Dashboard von palaia an: "
                "Einstellungen › KI-Werkzeuge › Anmelden."
            ),
            "sign_in_ended": "Diese Anmeldung ist schon zu Ende. Starte bei Bedarf eine neue.",
            "bad_code": (
                "Der Code muss eine Zeile aus Buchstaben, Ziffern und Satzzeichen sein, so "
                "wie ihn der Browser zeigt."
            ),
        },
        "es": {
            "unknown_sign_in": (
                "No existe ese inicio de sesión (terminó hace más de 15 minutos o palaia se "
                "reinició). Empieza uno nuevo."
            ),
            "unsupported": (
                "Esta herramienta pregunta en su propia ventana de inicio de sesión qué "
                "cuenta usar, así que se inicia sesión desde el panel de palaia: Ajustes › "
                "Herramientas de IA › Iniciar sesión."
            ),
            "sign_in_ended": "Este inicio de sesión ya terminó. Empieza uno nuevo si hace falta.",
            "bad_code": (
                "El código debe ser una sola línea de letras, dígitos y signos de puntuación, "
                "tal como lo mostró el navegador."
            ),
        },
        "fr": {
            "unknown_sign_in": (
                "Cette connexion n'existe pas (elle s'est terminée il y a plus de 15 minutes, "
                "ou palaia a redémarré). Lance-en une nouvelle."
            ),
            "unsupported": (
                "Cet outil demande dans sa propre fenêtre de connexion quel compte utiliser, "
                "donc on s'y connecte depuis le tableau de bord de palaia : Réglages › Outils "
                "d'IA › Se connecter."
            ),
            "sign_in_ended": "Cette connexion est déjà terminée. Lance-en une nouvelle si besoin.",
            "bad_code": (
                "Le code doit tenir sur une seule ligne de lettres, de chiffres et de "
                "ponctuation, tel que le navigateur l'a affiché."
            ),
        },
        "it": {
            "unknown_sign_in": (
                "Questo accesso non esiste (è terminato più di 15 minuti fa, oppure palaia si "
                "è riavviato). Avviane uno nuovo."
            ),
            "unsupported": (
                "Questo strumento chiede nella sua finestra di accesso quale account usare, "
                "quindi si accede dalla dashboard di palaia: Impostazioni › Strumenti di AI › "
                "Accedi."
            ),
            "sign_in_ended": "Questo accesso è già terminato. Avviane uno nuovo se serve.",
            "bad_code": (
                "Il codice deve essere una sola riga di lettere, cifre e punteggiatura, come "
                "l'ha mostrato il browser."
            ),
        },
    },
)


class SignInError(Exception):
    """A plain-language reason a sign-in call cannot go ahead."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


@dataclass
class _SignIn:
    id: str
    tool: ToolName
    session: LoginSession
    started: float
    output: bytearray = field(default_factory=bytearray)
    exit_code: int | None = None
    timed_out: bool = False
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    pump: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        return self.exit_code is None

    def view(self) -> dict[str, object]:
        text = screen_text(bytes(self.output))
        links = find_links(text)
        remaining = max(0, int(self.started + SIGN_IN_LIMIT_SECONDS - time.monotonic()))
        return {
            "sign_in_id": self.id,
            "tool": self.tool,
            "running": self.running,
            "links": links,
            "link": links[-1] if links else None,
            "device_code": find_device_code(text),
            "asks_for_code": self.tool in PASTES_CODE and self.running,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "expires_in": remaining if self.running else 0,
        }


class AgentSignIns:
    """The sign-ins AI apps started, at most one per tool, in memory only."""

    def __init__(
        self, client: HelperClient, *, on_finished: Callable[[ToolName], None] | None = None
    ) -> None:
        self._client = client
        self._by_id: dict[str, _SignIn] = {}
        self._on_finished = on_finished

    def _running_for(self, tool: ToolName) -> _SignIn | None:
        for item in self._by_id.values():
            if item.tool == tool and item.running:
                return item
        return None

    def get(self, sign_in_id: str) -> dict[str, object]:
        item = self._by_id.get(sign_in_id)
        if item is None:
            raise SignInError(404, "unknown_sign_in", _T("unknown_sign_in"))
        return item.view()

    async def start(self, tool: ToolName) -> dict[str, object]:
        """Start ``tool``'s sign-in and wait until it shows its link."""
        if tool in MENU_SIGN_IN:
            raise SignInError(409, "unsupported", _T("unsupported"))
        current = self._running_for(tool)
        if current is not None:
            return current.view()
        session = await self._client.login(tool, "sign_in", SIGN_IN_COLS, SIGN_IN_ROWS)
        item = _SignIn(
            id=secrets.token_urlsafe(12), tool=tool, session=session, started=time.monotonic()
        )
        self._forget_finished()
        self._by_id[item.id] = item
        item.pump = asyncio.create_task(self._pump(item))
        await self._wait(item, LINK_WAIT_SECONDS, lambda: bool(item.view()["link"]))
        return item.view()

    async def send_code(self, sign_in_id: str, code: str) -> dict[str, object]:
        """Type the code the user got in the browser into the sign-in."""
        item = self._by_id.get(sign_in_id)
        if item is None:
            self.get(sign_in_id)  # raises the plain "no such sign-in"
            raise AssertionError("unreachable")  # pragma: no cover
        if not item.running:
            raise SignInError(409, "sign_in_ended", _T("sign_in_ended"))
        code = code.strip()
        if not _PASTED_CODE.match(code):
            raise SignInError(422, "bad_code", _T("bad_code"))
        await item.session.send_input(code.encode("ascii") + b"\r")
        await self._wait(item, CODE_WAIT_SECONDS, lambda: not item.running)
        return item.view()

    async def _wait(self, item: _SignIn, seconds: float, done: Callable[[], bool]) -> None:
        deadline = time.monotonic() + seconds
        while True:
            # Cleared before the check, so a frame arriving in between still
            # wakes the wait below.
            item.changed.clear()
            left = deadline - time.monotonic()
            if done() or not item.running or left <= 0:
                return
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(item.changed.wait(), timeout=left)

    async def _pump(self, item: _SignIn) -> None:
        try:
            async with asyncio.timeout(SIGN_IN_LIMIT_SECONDS):
                async for frame in item.session.frames():
                    if isinstance(frame, OutputFrame):
                        item.output += frame.data
                        del item.output[:-OUTPUT_KEEP_BYTES]
                    elif isinstance(frame, ExitFrame):
                        item.exit_code = frame.code
                        item.timed_out = frame.timed_out
                    item.changed.set()
        except TimeoutError:
            item.exit_code, item.timed_out = -1, True
        except Exception:  # noqa: BLE001 - a broken stream ends the sign-in
            item.exit_code = -1 if item.exit_code is None else item.exit_code
        finally:
            await item.session.aclose()
            item.output.clear()  # the link and code are needed no longer
            item.changed.set()
            if self._on_finished is not None:
                self._on_finished(item.tool)

    def _forget_finished(self) -> None:
        horizon = time.monotonic() - SIGN_IN_LIMIT_SECONDS
        for key in [k for k, v in self._by_id.items() if not v.running and v.started < horizon]:
            del self._by_id[key]

    async def aclose(self) -> None:
        for item in list(self._by_id.values()):
            if item.pump is not None:
                item.pump.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await item.pump


__all__ = [
    "MENU_SIGN_IN",
    "PASTES_CODE",
    "SIGN_IN_LIMIT_SECONDS",
    "AgentSignIns",
    "SignInError",
    "find_device_code",
    "find_links",
    "screen_text",
]
