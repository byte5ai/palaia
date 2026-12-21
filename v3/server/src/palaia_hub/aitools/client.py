"""The hub's side of the host helper's socket (SPEC-701 "The host helper").

The helper (:mod:`palaia_hub.aitools.helper`, running on the host as the
user whose AI tools it starts) listens on a Unix socket that the installer
mounts into the hub container; ``PALAIA_TOOLS_SOCKET`` names it. One request
per connection, newline-delimited JSON both ways:

* ``detect`` and ``run`` answer with one ``result`` (or ``error``) frame;
* ``install`` and ``login`` stream ``output`` frames (base64 bytes) and end
  with one ``exit`` frame; ``login`` also reads ``input``/``resize``/``close``
  frames from the hub while it runs.

Every frame is checked here before anything else in the hub sees it: a frame
that is not a JSON object of a known ``type`` with the expected field types
ends the exchange with :class:`HelperProtocolError`. Fields the hub does not
know are dropped, so nothing the helper might add in a later version is
passed on or stored unread.

Nothing that passes through ``install`` or ``login`` is logged or parsed
here; the callers relay the bytes and forget them.

No socket (compose and store installs have no helper) is not an error the
caller has to decode: :meth:`HelperClient.unavailable_reason` says so in
plain words, naming the API-key alternative.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import os
import stat
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import installed_with
from ..i18n import define_messages
from .model_settings import TOOL_NAMES, ToolName

#: The environment variable naming the helper's socket inside the container.
SOCKET_ENV = "PALAIA_TOOLS_SOCKET"

_T = define_messages(
    "aitools_client",
    {
        "en": {
            "no_helper": (
                "No AI tools helper is installed for this palaia server, so palaia cannot use "
                "AI tools on it. The helper comes with the palaia installer (get-palaia.sh) and "
                "the Raspberry Pi image; Docker Compose and app-store installs have none. Use an "
                "API key instead, or reinstall palaia with its installer to use your AI tools."
            ),
            "helper_bad_request": (
                "palaia and its helper on the server do not understand each other. Update "
                "palaia with its installer so both are the same version."
            ),
            "helper_not_confined": (
                "palaia cannot keep this tool confined on this server, so it does not use it. "
                "Settings › AI tools shows why."
            ),
            "helper_busy": (
                "palaia is already installing, signing in to or running this tool. Wait until "
                "that finishes, then try again."
            ),
            "helper_not_found": "This tool is not installed on the server.",
            "helper_unsupported": (
                "This tool has no sign-out command; sign out inside the tool itself."
            ),
            "helper_start_failed": "The tool could not be started on the server.",
            "helper_output_limit": (
                "The sign-in printed far more than a sign-in does, so palaia stopped it. "
                "Start the sign-in again."
            ),
            "helper_internal": (
                "The helper on the server ran into an error. Check again in a moment."
            ),
            "unknown_helper_error": (
                "The helper on the server refused this request. Check again in a moment; if it "
                "keeps happening, update palaia with its installer."
            ),
            "protocol_error": (
                "palaia's helper on the server answered something palaia does not understand. "
                "Update palaia with its installer so both are the same version."
            ),
            "not_answering": (
                "The AI tools helper on this palaia server is not answering. Fix: on the "
                "server, run `sudo systemctl restart palaia-tools.socket`, or reinstall "
                "palaia with its installer."
            ),
            "too_slow": (
                "The AI tools helper did not answer in time. Fix: try again; if it keeps "
                "happening, restart it on the server with `sudo systemctl restart "
                "palaia-tools.service`."
            ),
            "no_helper_pi": (
                "No AI tools helper answers for this palaia, so palaia cannot use AI tools on it. "
                "On the Raspberry Pi the helper is part of palaia: restart the Raspberry Pi. If "
                "it stays missing, the next update in Settings › Updates installs it again. Until "
                "then, use an API key."
            ),
            "helper_bad_request_pi": (
                "palaia and its helper on the server do not understand each other. Update palaia "
                "in Settings › Updates; the update brings the helper to the same version."
            ),
            "unknown_helper_error_pi": (
                "The helper on the server refused this request. Check again in a moment; if it "
                "keeps happening, update palaia in Settings › Updates."
            ),
            "protocol_error_pi": (
                "palaia's helper on the server answered something palaia does not understand. "
                "Update palaia in Settings › Updates; the update brings the helper to the same "
                "version."
            ),
            "not_answering_pi": (
                "The AI tools helper on this palaia server is not answering. Fix: restart the "
                "Raspberry Pi, or on it run `sudo systemctl restart palaia-tools.socket`."
            ),
            "closed": "The AI tools helper closed the connection.",
            "install_timeout": "The install did not finish within 30 minutes and was stopped.",
        },
        "de": {
            "no_helper": (
                "Für diesen palaia-Server ist kein KI-Werkzeug-Helfer installiert, deshalb kann "
                "palaia KI-Werkzeuge darauf nicht nutzen. Der Helfer gehört zum palaia-Installer "
                "(get-palaia.sh) und zum Raspberry-Pi-Image; Docker Compose und App-Store-"
                "Installationen haben keinen. Nimm stattdessen einen API-Schlüssel oder "
                "installiere palaia mit dem Installer neu, um deine KI-Werkzeuge zu nutzen."
            ),
            "helper_bad_request": (
                "palaia und sein Helfer auf dem Server verstehen sich nicht. Aktualisiere "
                "palaia mit dem Installer, damit beide dieselbe Version haben."
            ),
            "helper_not_confined": (
                "palaia kann dieses Tool auf diesem Server nicht abgeschottet halten und "
                "nutzt es deshalb nicht. Unter Einstellungen › KI-Werkzeuge steht der Grund."
            ),
            "helper_busy": (
                "palaia installiert dieses Tool gerade, meldet sich dort an oder führt es "
                "aus. Warte, bis das fertig ist, und versuch es dann noch einmal."
            ),
            "helper_not_found": "Dieses Tool ist auf dem Server nicht installiert.",
            "helper_unsupported": (
                "Dieses Tool hat keinen Abmelde-Befehl; melde dich im Tool selbst ab."
            ),
            "helper_start_failed": "Das Tool konnte auf dem Server nicht gestartet werden.",
            "helper_output_limit": (
                "Die Anmeldung hat weit mehr ausgegeben, als eine Anmeldung sollte, deshalb "
                "hat palaia sie gestoppt. Starte die Anmeldung neu."
            ),
            "helper_internal": (
                "Der Helfer auf dem Server hat einen Fehler gemeldet. Prüf es gleich noch einmal."
            ),
            "unknown_helper_error": (
                "Der Helfer auf dem Server hat diese Anfrage abgelehnt. Prüf es gleich noch "
                "einmal; wenn es so bleibt, aktualisiere palaia mit dem Installer."
            ),
            "protocol_error": (
                "Der Helfer von palaia auf dem Server hat etwas geantwortet, das palaia nicht "
                "versteht. Aktualisiere palaia mit dem Installer, damit beide dieselbe "
                "Version haben."
            ),
            "not_answering": (
                "Der KI-Werkzeug-Helfer auf diesem palaia-Server antwortet nicht. Führe auf dem "
                "Server `sudo systemctl restart palaia-tools.socket` aus oder installiere "
                "palaia mit dem Installer neu."
            ),
            "too_slow": (
                "Der KI-Werkzeug-Helfer hat nicht rechtzeitig geantwortet. Versuch es noch "
                "einmal; wenn es so bleibt, starte ihn auf dem Server mit `sudo systemctl "
                "restart palaia-tools.service` neu."
            ),
            "no_helper_pi": (
                "Für dieses palaia antwortet kein KI-Werkzeug-Helfer, deshalb kann palaia "
                "KI-Werkzeuge darauf nicht nutzen. Auf dem Raspberry Pi gehört der Helfer zu "
                "palaia: Starte den Raspberry Pi neu. Fehlt er dann noch, installiert ihn das "
                "nächste Update unter Einstellungen › Updates wieder. Nimm bis dahin einen "
                "API-Schlüssel."
            ),
            "helper_bad_request_pi": (
                "palaia und sein Helfer auf dem Server verstehen sich nicht. Aktualisiere palaia "
                "unter Einstellungen › Updates; das Update bringt den Helfer auf dieselbe "
                "Version."
            ),
            "unknown_helper_error_pi": (
                "Der Helfer auf dem Server hat diese Anfrage abgelehnt. Prüf es gleich noch "
                "einmal; wenn es so bleibt, aktualisiere palaia unter Einstellungen › Updates."
            ),
            "protocol_error_pi": (
                "Der Helfer von palaia auf dem Server hat etwas geantwortet, das palaia nicht "
                "versteht. Aktualisiere palaia unter Einstellungen › Updates; das Update bringt "
                "den Helfer auf dieselbe Version."
            ),
            "not_answering_pi": (
                "Der KI-Werkzeug-Helfer auf diesem palaia-Server antwortet nicht. Starte den "
                "Raspberry Pi neu oder führe auf ihm `sudo systemctl restart palaia-tools.socket` "
                "aus."
            ),
            "closed": "Der KI-Werkzeug-Helfer hat die Verbindung geschlossen.",
            "install_timeout": (
                "Die Installation wurde nicht innerhalb von 30 Minuten fertig und wurde gestoppt."
            ),
        },
        "es": {
            "no_helper": (
                "Este servidor de palaia no tiene instalado el ayudante de herramientas de IA, "
                "así que palaia no puede usar herramientas de IA en él. El ayudante viene con "
                "el instalador de palaia (get-palaia.sh) y con la imagen de Raspberry Pi; las "
                "instalaciones con Docker Compose o desde tiendas de apps no lo tienen. Usa "
                "una clave de API o reinstala palaia con su instalador para usar tus "
                "herramientas de IA."
            ),
            "helper_bad_request": (
                "palaia y su ayudante en el servidor no se entienden. Actualiza palaia con su "
                "instalador para que ambos tengan la misma versión."
            ),
            "helper_not_confined": (
                "palaia no puede mantener esta herramienta aislada en este servidor, así que "
                "no la usa. Ajustes › Herramientas de IA muestra el motivo."
            ),
            "helper_busy": (
                "palaia ya está instalando, iniciando sesión o ejecutando esta herramienta. "
                "Espera a que termine y vuelve a intentarlo."
            ),
            "helper_not_found": "Esta herramienta no está instalada en el servidor.",
            "helper_unsupported": (
                "Esta herramienta no tiene comando para cerrar sesión; ciérrala en la propia "
                "herramienta."
            ),
            "helper_start_failed": "No se pudo iniciar la herramienta en el servidor.",
            "helper_output_limit": (
                "El inicio de sesión imprimió mucho más de lo normal, así que palaia lo "
                "detuvo. Empieza el inicio de sesión de nuevo."
            ),
            "helper_internal": (
                "El ayudante del servidor encontró un error. Vuelve a comprobarlo en un momento."
            ),
            "unknown_helper_error": (
                "El ayudante del servidor rechazó esta petición. Vuelve a comprobarlo en un "
                "momento; si sigue pasando, actualiza palaia con su instalador."
            ),
            "protocol_error": (
                "El ayudante de palaia en el servidor respondió algo que palaia no entiende. "
                "Actualiza palaia con su instalador para que ambos tengan la misma versión."
            ),
            "not_answering": (
                "El ayudante de herramientas de IA de este servidor de palaia no responde. En "
                "el servidor, ejecuta `sudo systemctl restart palaia-tools.socket` o reinstala "
                "palaia con su instalador."
            ),
            "too_slow": (
                "El ayudante de herramientas de IA no respondió a tiempo. Vuelve a intentarlo; "
                "si sigue pasando, reinícialo en el servidor con `sudo systemctl restart "
                "palaia-tools.service`."
            ),
            "no_helper_pi": (
                "Ningún ayudante de herramientas de IA responde para este palaia, así que palaia "
                "no puede usar herramientas de IA en él. En la Raspberry Pi el ayudante forma "
                "parte de palaia: reinicia la Raspberry Pi. Si sigue faltando, la próxima "
                "actualización en Ajustes › Actualizaciones lo vuelve a instalar. Mientras tanto, "
                "usa una clave de API."
            ),
            "helper_bad_request_pi": (
                "palaia y su ayudante en el servidor no se entienden. Actualiza palaia en Ajustes "
                "› Actualizaciones; la actualización lleva el ayudante a la misma versión."
            ),
            "unknown_helper_error_pi": (
                "El ayudante del servidor rechazó esta petición. Vuelve a comprobarlo en un "
                "momento; si sigue pasando, actualiza palaia en Ajustes › Actualizaciones."
            ),
            "protocol_error_pi": (
                "El ayudante de palaia en el servidor respondió algo que palaia no entiende. "
                "Actualiza palaia en Ajustes › Actualizaciones; la actualización lleva el "
                "ayudante a la misma versión."
            ),
            "not_answering_pi": (
                "El ayudante de herramientas de IA de este servidor de palaia no responde. "
                "Reinicia la Raspberry Pi o ejecuta en ella `sudo systemctl restart "
                "palaia-tools.socket`."
            ),
            "closed": "El ayudante de herramientas de IA cerró la conexión.",
            "install_timeout": "La instalación no terminó en 30 minutos y se detuvo.",
        },
        "fr": {
            "no_helper": (
                "Aucun assistant d'outils d'IA n'est installé pour ce serveur palaia, donc "
                "palaia ne peut pas y utiliser d'outils d'IA. L'assistant est fourni avec "
                "l'installateur de palaia (get-palaia.sh) et l'image Raspberry Pi ; les "
                "installations Docker Compose et via une boutique d'applications n'en ont "
                "pas. Utilise plutôt une clé d'API, ou réinstalle palaia avec son installateur "
                "pour utiliser tes outils d'IA."
            ),
            "helper_bad_request": (
                "palaia et son assistant sur le serveur ne se comprennent pas. Mets palaia à "
                "jour avec son installateur pour que les deux aient la même version."
            ),
            "helper_not_confined": (
                "palaia ne peut pas garder cet outil confiné sur ce serveur, donc il ne "
                "l'utilise pas. Réglages › Outils d'IA en donne la raison."
            ),
            "helper_busy": (
                "palaia est déjà en train d'installer cet outil, de s'y connecter ou de "
                "l'exécuter. Attends que ce soit fini, puis réessaie."
            ),
            "helper_not_found": "Cet outil n'est pas installé sur le serveur.",
            "helper_unsupported": (
                "Cet outil n'a pas de commande de déconnexion ; déconnecte-toi dans l'outil "
                "lui-même."
            ),
            "helper_start_failed": "L'outil n'a pas pu être démarré sur le serveur.",
            "helper_output_limit": (
                "La connexion a affiché bien plus qu'une connexion ne le fait, donc palaia "
                "l'a arrêtée. Relance la connexion."
            ),
            "helper_internal": (
                "L'assistant sur le serveur a rencontré une erreur. Revérifie dans un instant."
            ),
            "unknown_helper_error": (
                "L'assistant sur le serveur a refusé cette demande. Revérifie dans un instant ; "
                "si cela continue, mets palaia à jour avec son installateur."
            ),
            "protocol_error": (
                "L'assistant de palaia sur le serveur a répondu quelque chose que palaia ne "
                "comprend pas. Mets palaia à jour avec son installateur pour que les deux "
                "aient la même version."
            ),
            "not_answering": (
                "L'assistant d'outils d'IA de ce serveur palaia ne répond pas. Sur le "
                "serveur, lance `sudo systemctl restart palaia-tools.socket`, ou réinstalle "
                "palaia avec son installateur."
            ),
            "too_slow": (
                "L'assistant d'outils d'IA n'a pas répondu à temps. Réessaie ; si cela "
                "continue, redémarre-le sur le serveur avec `sudo systemctl restart "
                "palaia-tools.service`."
            ),
            "no_helper_pi": (
                "Aucun assistant d'outils d'IA ne répond pour ce palaia, donc palaia ne peut pas "
                "y utiliser d'outils d'IA. Sur le Raspberry Pi, l'assistant fait partie de palaia "
                ": redémarre le Raspberry Pi. S'il manque toujours, la prochaine mise à jour dans "
                "Réglages › Mises à jour le réinstalle. D'ici là, utilise une clé d'API."
            ),
            "helper_bad_request_pi": (
                "palaia et son assistant sur le serveur ne se comprennent pas. Mets palaia à jour "
                "dans Réglages › Mises à jour ; la mise à jour amène l'assistant à la même "
                "version."
            ),
            "unknown_helper_error_pi": (
                "L'assistant sur le serveur a refusé cette demande. Revérifie dans un instant ; "
                "si cela continue, mets palaia à jour dans Réglages › Mises à jour."
            ),
            "protocol_error_pi": (
                "L'assistant de palaia sur le serveur a répondu quelque chose que palaia ne "
                "comprend pas. Mets palaia à jour dans Réglages › Mises à jour ; la mise à jour "
                "amène l'assistant à la même version."
            ),
            "not_answering_pi": (
                "L'assistant d'outils d'IA de ce serveur palaia ne répond pas. Redémarre le "
                "Raspberry Pi, ou lance dessus `sudo systemctl restart palaia-tools.socket`."
            ),
            "closed": "L'assistant d'outils d'IA a fermé la connexion.",
            "install_timeout": (
                "L'installation ne s'est pas terminée en 30 minutes et a été arrêtée."
            ),
        },
        "it": {
            "no_helper": (
                "Per questo server palaia non è installato l'helper degli strumenti di AI, "
                "quindi palaia non può usarvi strumenti di AI. L'helper arriva con "
                "l'installer di palaia (get-palaia.sh) e con l'immagine Raspberry Pi; le "
                "installazioni con Docker Compose o da app store non lo hanno. Usa invece una "
                "chiave API, oppure reinstalla palaia con il suo installer per usare i tuoi "
                "strumenti di AI."
            ),
            "helper_bad_request": (
                "palaia e il suo helper sul server non si capiscono. Aggiorna palaia con il "
                "suo installer, così entrambi hanno la stessa versione."
            ),
            "helper_not_confined": (
                "palaia non riesce a tenere confinato questo strumento su questo server, "
                "quindi non lo usa. Impostazioni › Strumenti di AI ne mostra il motivo."
            ),
            "helper_busy": (
                "palaia sta già installando, accedendo a o eseguendo questo strumento. "
                "Aspetta che finisca, poi riprova."
            ),
            "helper_not_found": "Questo strumento non è installato sul server.",
            "helper_unsupported": (
                "Questo strumento non ha un comando di disconnessione; disconnettiti dallo "
                "strumento stesso."
            ),
            "helper_start_failed": "Non è stato possibile avviare lo strumento sul server.",
            "helper_output_limit": (
                "L'accesso ha stampato molto più di quanto faccia un accesso, quindi palaia "
                "lo ha fermato. Riavvia l'accesso."
            ),
            "helper_internal": "L'helper sul server ha incontrato un errore. Ricontrolla tra poco.",
            "unknown_helper_error": (
                "L'helper sul server ha rifiutato questa richiesta. Ricontrolla tra poco; se "
                "continua, aggiorna palaia con il suo installer."
            ),
            "protocol_error": (
                "L'helper di palaia sul server ha risposto qualcosa che palaia non capisce. "
                "Aggiorna palaia con il suo installer, così entrambi hanno la stessa versione."
            ),
            "not_answering": (
                "L'helper degli strumenti di AI su questo server palaia non risponde. Sul "
                "server esegui `sudo systemctl restart palaia-tools.socket`, oppure "
                "reinstalla palaia con il suo installer."
            ),
            "too_slow": (
                "L'helper degli strumenti di AI non ha risposto in tempo. Riprova; se "
                "continua, riavvialo sul server con `sudo systemctl restart "
                "palaia-tools.service`."
            ),
            "no_helper_pi": (
                "Per questo palaia non risponde nessun helper degli strumenti di AI, quindi "
                "palaia non può usarvi strumenti di AI. Sul Raspberry Pi l'helper fa parte di "
                "palaia: riavvia il Raspberry Pi. Se manca ancora, il prossimo aggiornamento in "
                "Impostazioni › Aggiornamenti lo reinstalla. Nel frattempo usa una chiave API."
            ),
            "helper_bad_request_pi": (
                "palaia e il suo helper sul server non si capiscono. Aggiorna palaia in "
                "Impostazioni › Aggiornamenti; l'aggiornamento porta l'helper alla stessa "
                "versione."
            ),
            "unknown_helper_error_pi": (
                "L'helper sul server ha rifiutato questa richiesta. Ricontrolla tra poco; se "
                "continua, aggiorna palaia in Impostazioni › Aggiornamenti."
            ),
            "protocol_error_pi": (
                "L'helper di palaia sul server ha risposto qualcosa che palaia non capisce. "
                "Aggiorna palaia in Impostazioni › Aggiornamenti; l'aggiornamento porta l'helper "
                "alla stessa versione."
            ),
            "not_answering_pi": (
                "L'helper degli strumenti di AI su questo server palaia non risponde. Riavvia il "
                "Raspberry Pi, oppure esegui su di esso `sudo systemctl restart "
                "palaia-tools.socket`."
            ),
            "closed": "L'helper degli strumenti di AI ha chiuso la connessione.",
            "install_timeout": (
                "L'installazione non è terminata entro 30 minuti ed è stata fermata."
            ),
        },
    },
)

#: What the dashboard shows when this hub has no helper to talk to (English;
#: :meth:`HelperClient.unavailable_reason` answers in the request's language).
NO_HELPER_REASON = _T.text("no_helper", locale="en")

#: The messages whose fix is "update (or reinstall) palaia": on the Raspberry
#: Pi appliance that is the Pi's own update in Settings › Updates (or a
#: restart), never the installer, which a Pi does not use (issue #1237).
_PI_FIXES = frozenset(
    ("no_helper", "helper_bad_request", "unknown_helper_error", "protocol_error", "not_answering")
)


def _fix(key: str) -> str:
    """The message ``key`` in the request's language, with the fix for how
    this palaia was installed (``PALAIA_INSTALL``)."""
    if key in _PI_FIXES and installed_with() == "pi":
        return _T(f"{key}_pi")
    return _T(key)


#: Seconds to wait for the socket to accept a connection.
CONNECT_TIMEOUT = 5.0

#: Seconds a ``detect`` may take (a probe run for a tool without a status
#: command can take a while on a cold cache).
DETECT_TIMEOUT = 120.0

#: Extra seconds on top of a run's own time limit before the hub gives up
#: waiting for the helper's answer. The helper enforces the limit itself;
#: this only stops a wedged helper from wedging the hub.
RUN_GRACE_SECONDS = 60.0

#: Seconds an install may run before the hub stops waiting for it.
INSTALL_TIMEOUT = 1800.0

#: Hard cap on one login session (SPEC-701: "closes after 15 minutes at the
#: latest"). The helper enforces the same cap on its side.
LOGIN_MAX_SECONDS = 15 * 60

#: Longest line the hub accepts from the helper. A run's final text can be
#: long; a single frame beyond this is a protocol error, not a memory sink.
MAX_FRAME_BYTES = 16 * 1024 * 1024

#: Longest chunk the hub forwards in one ``input`` frame.
MAX_INPUT_BYTES = 64 * 1024

LoginAction = Literal["sign_in", "sign_out"]


class HelperUnavailable(RuntimeError):
    """There is no helper to ask: no socket configured, none there, or it
    refused the connection. The message is plain and names the way out."""


class HelperError(RuntimeError):
    """The helper answered with ``{"type": "error"}``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class HelperProtocolError(RuntimeError):
    """The helper sent something that is not a valid frame of this protocol."""


# ----------------------------------------------------------- plain messages

#: Every error code the helper sends (``helper.py``, ``_send_error``), as the
#: dashboard and the curator show it: plain words, what to do. The helper's
#: own message is for its journal; it names internals and is not shown.
HELPER_ERROR_MESSAGES: dict[str, str] = {
    code: _T.text(f"helper_{code}", locale="en")
    for code in (
        "bad_request",
        "not_confined",
        "busy",
        "not_found",
        "unsupported",
        "start_failed",
        "output_limit",
        "internal",
    )
}

#: For a code this hub does not know (a newer helper, say).
UNKNOWN_HELPER_ERROR = _T.text("unknown_helper_error", locale="en")

#: For a frame that is not this protocol.
PROTOCOL_ERROR_MESSAGE = _T.text("protocol_error", locale="en")

#: The HTTP status each helper code maps to: 409 for "not now / not in this
#: state", 502 for a helper that failed or speaks another version.
_HELPER_ERROR_STATUS: dict[str, int] = {
    "bad_request": 502,
    "not_confined": 409,
    "busy": 409,
    "not_found": 409,
    "unsupported": 409,
    "start_failed": 502,
    "output_limit": 502,
    "internal": 502,
}


@dataclass(frozen=True)
class HelperFailure:
    """A failed helper exchange as the hub reports it.

    ``code`` is stable for the dashboard to switch on: the helper's own code
    when this hub knows it, else ``helper_error``; ``helper_unavailable`` when
    there is no helper to ask; ``helper_protocol`` for a garbled answer.
    """

    status: int
    code: str
    detail: str


def describe_failure(exc: BaseException) -> HelperFailure:
    """The plain, user-facing form of a helper exception (never raises)."""
    if isinstance(exc, HelperUnavailable):
        return HelperFailure(503, "helper_unavailable", str(exc) or _fix("no_helper"))
    if isinstance(exc, HelperError):
        if exc.code in HELPER_ERROR_MESSAGES:
            return HelperFailure(
                _HELPER_ERROR_STATUS[exc.code], exc.code, _fix(f"helper_{exc.code}")
            )
        return HelperFailure(502, "helper_error", _fix("unknown_helper_error"))
    return HelperFailure(502, "helper_protocol", _fix("protocol_error"))


# --------------------------------------------------------------------- frames


class _Frame(BaseModel):
    # Strict on what the hub uses, deaf to anything else: a field the helper
    # adds later is dropped here, never forwarded or stored.
    model_config = ConfigDict(extra="ignore", strict=True)


class HelperInfo(_Frame):
    """Who and where the helper is (``detect``'s ``helper`` object)."""

    version: str
    user: str
    arch: str
    glibc: str | None = None
    mem_mb: int


Confinement = Literal["passed", "failed", "pending"]


class ToolStatus(_Frame):
    """One tool, as the helper's ``detect`` reports it."""

    tool: ToolName
    found: bool
    path: str | None = None
    version: str | None = None
    signed_in: bool | None = None
    plan: str | None = None
    confinement: Confinement
    confinement_reason: str | None = None
    can_sign_out: bool = False
    sign_in_hint: str | None = None


class DetectResult(_Frame):
    """``detect``'s answer."""

    helper: HelperInfo
    tools: list[ToolStatus]

    def tool(self, name: str) -> ToolStatus | None:
        return next((row for row in self.tools if row.tool == name), None)


class RunUsage(_Frame):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)


class RunResult(_Frame):
    """``run``'s answer."""

    exit_code: int
    timed_out: bool
    limit_hit: bool
    #: The run failed and the tool's own status, checked again right after,
    #: says it is not signed in (an expired or revoked sign-in). A helper
    #: older than this field never sends it.
    signed_out: bool = False
    text: str
    usage: RunUsage = Field(default_factory=RunUsage)
    # A float on the wire; JSON has no int/float distinction worth failing on.
    duration_seconds: float = Field(default=0.0, strict=False)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class OutputFrame:
    """Raw bytes a tool wrote to its terminal. Relayed, never read."""

    data: bytes


@dataclass(frozen=True, slots=True)
class ExitFrame:
    """The command ended."""

    code: int
    timed_out: bool = False


StreamFrame = OutputFrame | ExitFrame


def _decode_line(line: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(line)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HelperProtocolError("the AI tools helper sent a line that is not JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
        raise HelperProtocolError("the AI tools helper sent a frame without a type")
    return payload


def _raise_if_error(payload: dict[str, Any]) -> None:
    if payload["type"] != "error":
        return
    code = payload.get("code")
    message = payload.get("message")
    if not isinstance(code, str) or not isinstance(message, str):
        raise HelperProtocolError("the AI tools helper sent a malformed error frame")
    raise HelperError(code, message)


def _stream_frame(payload: dict[str, Any]) -> StreamFrame:
    _raise_if_error(payload)
    kind = payload["type"]
    if kind == "output":
        data = payload.get("data")
        if not isinstance(data, str):
            raise HelperProtocolError("the AI tools helper sent an output frame without data")
        try:
            return OutputFrame(base64.b64decode(data, validate=True))
        except (binascii.Error, ValueError) as exc:
            raise HelperProtocolError("the AI tools helper sent output that is not base64") from exc
    if kind == "exit":
        code = payload.get("code")
        timed_out = payload.get("timed_out", False)
        if type(code) is not int or not isinstance(timed_out, bool):
            raise HelperProtocolError("the AI tools helper sent a malformed exit frame")
        return ExitFrame(code=code, timed_out=timed_out)
    raise HelperProtocolError(f"the AI tools helper sent an unexpected {kind!r} frame")


def _check_tool(tool: str) -> ToolName:
    if tool not in TOOL_NAMES:
        raise ValueError(f"unknown AI tool {tool!r}; palaia knows {', '.join(TOOL_NAMES)}")
    return tool


# -------------------------------------------------------------- connections


class _Connection:
    """One request/response exchange over the helper's socket."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer

    async def send(self, frame: dict[str, Any]) -> None:
        self.writer.write(json.dumps(frame, separators=(",", ":")).encode("utf-8") + b"\n")
        await self.writer.drain()

    async def receive(self) -> dict[str, Any] | None:
        """The next frame, or ``None`` at a clean end of stream."""
        try:
            line = await self.reader.readline()
        except ValueError as exc:  # LimitOverrunError surfaces as ValueError
            raise HelperProtocolError("the AI tools helper sent an oversized frame") from exc
        if not line:
            return None
        if not line.endswith(b"\n"):
            raise HelperProtocolError("the AI tools helper closed the connection mid-frame")
        return _decode_line(line)

    async def close(self) -> None:
        self.writer.close()
        with contextlib.suppress(OSError, ConnectionError):
            await self.writer.wait_closed()


class LoginSession:
    """A running sign-in or sign-out command, as a duplex byte stream.

    ``frames()`` yields what the tool prints and finally its exit;
    ``send_input``/``resize`` reach the tool's terminal. Closing the session
    (or leaving its ``async with``) ends the command: the helper kills it on
    the hub's ``close`` frame or end of stream.
    """

    def __init__(self, connection: _Connection) -> None:
        self._connection = connection
        self._closed = False
        self._write_lock = asyncio.Lock()

    async def send_input(self, data: bytes) -> None:
        if self._closed or not data:
            return
        for start in range(0, len(data), MAX_INPUT_BYTES):
            chunk = data[start : start + MAX_INPUT_BYTES]
            await self._send({"type": "input", "data": base64.b64encode(chunk).decode("ascii")})

    async def resize(self, cols: int, rows: int) -> None:
        if self._closed:
            return
        await self._send({"type": "resize", "cols": int(cols), "rows": int(rows)})

    async def _send(self, frame: dict[str, Any]) -> None:
        async with self._write_lock:
            try:
                await self._connection.send(frame)
            except (OSError, ConnectionError):
                # The command already ended; its exit frame (or the end of
                # stream) tells the reader side.
                self._closed = True

    async def frames(self) -> AsyncIterator[StreamFrame]:
        while True:
            payload = await self._connection.receive()
            if payload is None:
                raise HelperProtocolError("the AI tools helper ended the session without an exit")
            frame = _stream_frame(payload)
            yield frame
            if isinstance(frame, ExitFrame):
                return

    async def aclose(self) -> None:
        if self._closed:
            await self._connection.close()
            return
        self._closed = True
        with contextlib.suppress(OSError, ConnectionError):
            await self._connection.send({"type": "close"})
        await self._connection.close()

    async def __aenter__(self) -> LoginSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()


class HelperClient:
    """Talks to the host helper over its Unix socket.

    Args:
        socket_path: the helper's socket. ``None`` means this hub has no
            helper (no ``PALAIA_TOOLS_SOCKET``): every call raises
            :class:`HelperUnavailable` with :data:`NO_HELPER_REASON`.
        connect_timeout: seconds to wait for the socket to accept.
    """

    def __init__(
        self, socket_path: Path | str | None, *, connect_timeout: float = CONNECT_TIMEOUT
    ) -> None:
        self.socket_path = Path(socket_path) if socket_path else None
        self._connect_timeout = connect_timeout

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> HelperClient:
        env = os.environ if environ is None else environ
        return cls(env.get(SOCKET_ENV, "").strip() or None)

    def unavailable_reason(self) -> str | None:
        """Why there is no helper to ask, or ``None`` when its socket is there.

        A socket that exists but does not answer is only found out by
        connecting; :meth:`detect` reports that case.
        """
        if self.socket_path is None:
            return _fix("no_helper")
        try:
            mode = self.socket_path.stat().st_mode
        except OSError:
            return _fix("no_helper")
        if not stat.S_ISSOCK(mode):
            return _fix("no_helper")
        return None

    async def _connect(self) -> _Connection:
        reason = self.unavailable_reason()
        if reason is not None or self.socket_path is None:
            raise HelperUnavailable(reason or _fix("no_helper"))
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(str(self.socket_path), limit=MAX_FRAME_BYTES),
                timeout=self._connect_timeout,
            )
        except (TimeoutError, OSError) as exc:
            raise HelperUnavailable(_fix("not_answering")) from exc
        return _Connection(reader, writer)

    async def _single(self, request: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        """Send one request and read its one ``result`` frame."""
        connection = await self._connect()
        try:
            await connection.send(request)
            try:
                payload = await asyncio.wait_for(connection.receive(), timeout=timeout)
            except TimeoutError as exc:
                raise HelperUnavailable(_T("too_slow")) from exc
            except (OSError, ConnectionError) as exc:
                raise HelperUnavailable(_T("closed")) from exc
        finally:
            await connection.close()
        if payload is None:
            raise HelperProtocolError("the AI tools helper closed the connection without answering")
        _raise_if_error(payload)
        if payload["type"] != "result":
            raise HelperProtocolError(
                f"the AI tools helper sent an unexpected {payload['type']!r} frame"
            )
        return payload

    async def detect(self, *, refresh: bool = False) -> DetectResult:
        """Which tools exist on the server, signed in or not, confined or not."""
        payload = await self._single(
            {"op": "detect", "refresh": bool(refresh)}, timeout=DETECT_TIMEOUT
        )
        try:
            return DetectResult.model_validate(payload)
        except ValidationError as exc:
            raise HelperProtocolError("the AI tools helper sent a malformed detect result") from exc

    async def run(
        self,
        *,
        tool: str,
        prompt: str,
        mcp_url: str,
        token: str,
        timeout: int,
        max_turns: int,
    ) -> RunResult:
        """One confined session of ``tool``; returns once it has ended."""
        request = {
            "op": "run",
            "tool": _check_tool(tool),
            "prompt": prompt,
            "mcp_url": mcp_url,
            "token": token,
            "timeout": int(timeout),
            "max_turns": int(max_turns),
        }
        payload = await self._single(request, timeout=float(timeout) + RUN_GRACE_SECONDS)
        try:
            return RunResult.model_validate(payload)
        except ValidationError as exc:
            raise HelperProtocolError("the AI tools helper sent a malformed run result") from exc

    async def install(self, tool: str) -> AsyncGenerator[StreamFrame, None]:
        """Run ``tool``'s official installer; yield its output, then its exit."""
        request = {"op": "install", "tool": _check_tool(tool)}
        connection = await self._connect()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + INSTALL_TIMEOUT
        try:
            await connection.send(request)
            while True:
                # A deadline per read, not one timeout around the loop: this
                # is a generator, and a scope spanning its `yield` would
                # cancel whatever the consumer is doing at that moment.
                try:
                    payload = await asyncio.wait_for(
                        connection.receive(), timeout=max(0.0, deadline - loop.time())
                    )
                except TimeoutError as exc:
                    raise HelperUnavailable(_T("install_timeout")) from exc
                if payload is None:
                    raise HelperProtocolError(
                        "the AI tools helper ended the install without an exit"
                    )
                frame = _stream_frame(payload)
                yield frame
                if isinstance(frame, ExitFrame):
                    return
        finally:
            await connection.close()

    async def login(self, tool: str, action: LoginAction, cols: int, rows: int) -> LoginSession:
        """Start ``tool``'s sign-in (or sign-out) in a terminal on the server."""
        if action not in ("sign_in", "sign_out"):
            raise ValueError(f"unknown login action {action!r}")
        request = {
            "op": "login",
            "tool": _check_tool(tool),
            "action": action,
            "cols": max(20, min(500, int(cols))),
            "rows": max(5, min(200, int(rows))),
        }
        connection = await self._connect()
        try:
            await connection.send(request)
        except (OSError, ConnectionError) as exc:
            await connection.close()
            raise HelperUnavailable(_T("closed")) from exc
        return LoginSession(connection)


__all__ = [
    "HELPER_ERROR_MESSAGES",
    "LOGIN_MAX_SECONDS",
    "NO_HELPER_REASON",
    "PROTOCOL_ERROR_MESSAGE",
    "SOCKET_ENV",
    "UNKNOWN_HELPER_ERROR",
    "DetectResult",
    "ExitFrame",
    "HelperClient",
    "HelperError",
    "HelperFailure",
    "HelperInfo",
    "HelperProtocolError",
    "HelperUnavailable",
    "LoginAction",
    "LoginSession",
    "OutputFrame",
    "RunResult",
    "RunUsage",
    "StreamFrame",
    "ToolStatus",
    "describe_failure",
]
