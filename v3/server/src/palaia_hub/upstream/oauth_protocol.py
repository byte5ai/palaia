"""The OAuth client protocol for signing in to an outside MCP server (SPEC-706).

Stateless steps of the MCP authorization spec (revision 2026-07-28), each a
function over an :class:`httpx.AsyncClient`, so the flow around them
(:mod:`palaia_hub.upstream.oauth`) can run them one at a time — the browser
step happens between two requests to the dashboard, never inside a live MCP
request:

1. :func:`discover` — an unauthenticated MCP request, the ``401`` and its
   ``WWW-Authenticate`` challenge, Protected Resource Metadata (RFC 9728),
   and Authorization Server Metadata (RFC 8414, else OpenID Connect
   Discovery), with every check the spec makes a MUST: the metadata's
   ``resource`` belongs to the server palaia talks to, the ``issuer`` is
   identical to the one the metadata was fetched for, and the server
   supports PKCE with ``S256`` (``code_challenge_methods_supported``
   present and naming it; palaia refuses otherwise).
2. :func:`register_client` — Dynamic Client Registration (RFC 7591) as a
   public client.
3. :func:`authorization_url` / :func:`pkce_pair` — PKCE ``S256`` and the
   ``resource`` indicator (RFC 8707) in the authorization request.
4. :func:`check_authorization_response` — ``iss`` (RFC 9207) before the
   code is used or an error is shown.
5. :func:`exchange_code` / :func:`refresh` — the token requests, both with
   ``resource``.

Why not the MCP SDK's ``OAuthClientProvider`` (mcp 1.30.0): it runs the
browser step inside a live request, waiting on a callback under a lock, which
a headless hub cannot do; it neither checks ``iss`` in the authorization
response nor ``code_challenge_methods_supported``; and its pydantic URL types
rewrite an issuer such as ``https://a.example`` to ``https://a.example/``,
which breaks the simple string comparison both checks require. Every value
here is therefore kept exactly as the server sent it.

**Nothing secret is logged or put into an exception.** Errors name the
server, the address and the OAuth ``error`` code, never a token, a code, a
verifier or a client secret; an authorization server's
``error_description`` is shortened and kept only for an ``iss``-checked
answer.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import re
import secrets
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

import httpcore
import httpx

from ..credentials.addresses import (
    CheckedBackend,
    CheckedTransport,
    Resolved,
    Resolver,
    UnresolvedHost,
    environment_proxy_mounts,
    is_address_literal,
    is_public,
    system_resolve,
)
from ..credentials.paths import canonical_path, is_plain
from ..i18n import Text, define_messages
from ..netroute.transport import wrap
from ..security.bounded_fetch import BoundedResponse, ResponseTooLargeError, send_bounded

#: How long one discovery or registration request may take.
REQUEST_TIMEOUT = 8.0
#: How long one token request (code exchange or refresh) may take. Bounded so
#: a refresh never holds a tool call longer than the call's own timeout.
TOKEN_TIMEOUT = 8.0
#: How long the whole discovery (challenge and every metadata document) may
#: take, however the server paces its answers.
DISCOVERY_TIMEOUT = 20.0
#: The most a metadata document, registration or token answer may weigh.
MAX_DOCUMENT_BYTES = 64 * 1024

#: The MCP request palaia sends without a token to see the server's
#: challenge. Any MCP server answers ``initialize``.
_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "palaia", "version": "3"},
    },
}


_T = define_messages(
    "upstream_oauth_protocol",
    {
        "en": {
            "what_sign_in_address": "sign-in address",
            "what_token_address": "token address",
            "what_registration_address": "registration address",
            "what_resource_metadata": "resource metadata",
            "what_authorization_server": "authorization server",
            "unusable_address": "the {what} {url!r} is not a usable address.",
            "no_host": "the {what} {url!r} has no host.",
            "not_https": (
                "the {what} {url!r} does not use HTTPS. palaia sends sign-in requests over "
                "HTTPS only."
            ),
            "private_endpoint": (
                "the {what} {url!r} points into a private network; palaia does not send "
                "sign-in requests there."
            ),
            "unreachable_private": (
                "{url} points into a private network; palaia does not send sign-in requests there."
            ),
            "unreachable_timeout": "{url} did not answer in time.",
            "unreachable_other": "{url} could not be reached ({error}).",
            "registration_unreachable": "the registration at {issuer}: {reason}",
            "token_unreachable": "the token address of {issuer}: {reason}",
            "too_large": "{url} answered with a document that is too large.",
            "no_json": "{url} did not answer with JSON.",
            "no_json_object": "{url} did not answer with a JSON object.",
            "not_protected": "{url} answered with {status} and does not ask for a sign-in.",
            "other_issuer": (
                "the sign-in metadata at {issuer} names another issuer; palaia does not use it."
            ),
            "no_pkce": (
                "the authorization server {issuer} does not say it supports PKCE with S256, "
                "which the MCP specification requires; palaia does not sign in there."
            ),
            "no_endpoints": "the authorization server {issuer} names no sign-in or token address.",
            "discovery_timeout": (
                "finding out how to sign in to {url} took too long; try again later."
            ),
            "no_resource_metadata": (
                "{url} asks for a sign-in but publishes no OAuth protected resource "
                "metadata, so palaia cannot find where to sign in."
            ),
            "other_resource": (
                "the resource metadata of {url} describes another server; palaia does not use it."
            ),
            "no_authorization_server": (
                "the resource metadata of {url} names no authorization server."
            ),
            "no_server_metadata": (
                "the authorization server {issuer} publishes no metadata (RFC 8414 or OpenID "
                "Connect Discovery)."
            ),
            "cannot_register": (
                "the authorization server {issuer} does not let palaia register itself."
            ),
            "registration_too_large": (
                "the registration at {issuer} answered with a document that is too large."
            ),
            "registration_refused": (
                "{issuer} refused palaia's registration ({status}{code}). It may not accept "
                "the redirect address {redirect}; register palaia there yourself and enter "
                "its client ID instead."
            ),
            "no_client_id": "{issuer} registered palaia without a client ID.",
            "answer_other_server": (
                "the sign-in answer came from another authorization server than the one "
                "palaia sent you to; palaia ignored it. Start the sign-in again."
            ),
            "answer_without_iss": (
                "the sign-in answer does not say it came from {issuer}, which says it always "
                "does; palaia ignored it. Start the sign-in again."
            ),
            "answer_error": "{issuer} did not grant the sign-in ({label}{reason}).",
            "an_error": "an error",
            "answer_without_code": "the sign-in answer carries no authorization code.",
            "token_too_large": (
                "the token address of {issuer} answered with a document that is too large."
            ),
            "token_unavailable": (
                "the token address of {issuer} answered {status}; try again later."
            ),
            "refresh_rejected": (
                "{issuer} no longer accepts palaia's sign-in{label}. Sign in again."
            ),
            "token_refused": "{issuer} refused to issue a token{label}.",
            "no_access_token": "{issuer} answered without an access token.",
            "bad_access_token": (
                "{issuer} issued an access token palaia cannot send (it holds spaces, line "
                "breaks or other characters no token has)."
            ),
            "not_bearer": "{issuer} issued a token palaia cannot use (not a bearer token).",
        },
        "de": {
            "what_sign_in_address": "Anmeldeadresse",
            "what_token_address": "Token-Adresse",
            "what_registration_address": "Registrierungsadresse",
            "what_resource_metadata": "Ressourcen-Metadaten",
            "what_authorization_server": "Autorisierungsserver",
            "unusable_address": "Die als {what} angegebene Adresse {url!r} ist nicht verwendbar.",
            "no_host": "Die als {what} angegebene Adresse {url!r} hat keinen Host.",
            "not_https": (
                "Die als {what} angegebene Adresse {url!r} nutzt kein HTTPS. palaia schickt "
                "Anmeldeanfragen nur über HTTPS."
            ),
            "private_endpoint": (
                "Die als {what} angegebene Adresse {url!r} führt in ein privates Netzwerk; "
                "palaia schickt dorthin keine Anmeldeanfragen."
            ),
            "unreachable_private": (
                "{url} führt in ein privates Netzwerk; palaia schickt dorthin keine "
                "Anmeldeanfragen."
            ),
            "unreachable_timeout": "{url} hat nicht rechtzeitig geantwortet.",
            "unreachable_other": "{url} war nicht erreichbar ({error}).",
            "registration_unreachable": "Die Registrierung bei {issuer}: {reason}",
            "token_unreachable": "Die Token-Adresse von {issuer}: {reason}",
            "too_large": "{url} hat mit einem zu großen Dokument geantwortet.",
            "no_json": "{url} hat nicht mit JSON geantwortet.",
            "no_json_object": "{url} hat nicht mit einem JSON-Objekt geantwortet.",
            "not_protected": "{url} hat mit {status} geantwortet und verlangt keine Anmeldung.",
            "other_issuer": (
                "Die Anmelde-Metadaten bei {issuer} nennen einen anderen Aussteller; palaia "
                "verwendet sie nicht."
            ),
            "no_pkce": (
                "Der Autorisierungsserver {issuer} sagt nicht, dass er PKCE mit S256 "
                "unterstützt, was die MCP-Spezifikation verlangt; palaia meldet sich dort "
                "nicht an."
            ),
            "no_endpoints": (
                "Der Autorisierungsserver {issuer} nennt weder eine Anmelde- noch eine "
                "Token-Adresse."
            ),
            "discovery_timeout": (
                "Herauszufinden, wie man sich bei {url} anmeldet, hat zu lange gedauert; "
                "versuch es später noch einmal."
            ),
            "no_resource_metadata": (
                "{url} verlangt eine Anmeldung, veröffentlicht aber keine OAuth-Metadaten "
                "der geschützten Ressource, deshalb findet palaia den Anmeldeort nicht."
            ),
            "other_resource": (
                "Die Ressourcen-Metadaten von {url} beschreiben einen anderen Server; palaia "
                "verwendet sie nicht."
            ),
            "no_authorization_server": (
                "Die Ressourcen-Metadaten von {url} nennen keinen Autorisierungsserver."
            ),
            "no_server_metadata": (
                "Der Autorisierungsserver {issuer} veröffentlicht keine Metadaten (RFC 8414 "
                "oder OpenID Connect Discovery)."
            ),
            "cannot_register": (
                "Der Autorisierungsserver {issuer} lässt palaia sich nicht selbst registrieren."
            ),
            "registration_too_large": (
                "Die Registrierung bei {issuer} hat mit einem zu großen Dokument geantwortet."
            ),
            "registration_refused": (
                "{issuer} hat die Registrierung von palaia abgelehnt ({status}{code}). "
                "Vielleicht akzeptiert er die Weiterleitungsadresse {redirect} nicht; "
                "registriere palaia dort selbst und gib stattdessen die Client-ID ein."
            ),
            "no_client_id": "{issuer} hat palaia ohne Client-ID registriert.",
            "answer_other_server": (
                "Die Anmeldeantwort kam von einem anderen Autorisierungsserver als dem, zu "
                "dem palaia dich geschickt hat; palaia hat sie ignoriert. Starte die "
                "Anmeldung noch einmal."
            ),
            "answer_without_iss": (
                "Die Anmeldeantwort sagt nicht, dass sie von {issuer} kommt, obwohl er das "
                "immer tut; palaia hat sie ignoriert. Starte die Anmeldung noch einmal."
            ),
            "answer_error": "{issuer} hat die Anmeldung nicht gewährt ({label}{reason}).",
            "an_error": "ein Fehler",
            "answer_without_code": "Die Anmeldeantwort enthält keinen Autorisierungscode.",
            "token_too_large": (
                "Die Token-Adresse von {issuer} hat mit einem zu großen Dokument geantwortet."
            ),
            "token_unavailable": (
                "Die Token-Adresse von {issuer} hat mit {status} geantwortet; versuch es "
                "später noch einmal."
            ),
            "refresh_rejected": (
                "{issuer} akzeptiert die Anmeldung von palaia nicht mehr{label}. Melde dich neu an."
            ),
            "token_refused": "{issuer} hat die Ausgabe eines Tokens verweigert{label}.",
            "no_access_token": "{issuer} hat ohne Zugriffstoken geantwortet.",
            "bad_access_token": (
                "{issuer} hat ein Zugriffstoken ausgegeben, das palaia nicht senden kann (es "
                "enthält Leerzeichen, Zeilenumbrüche oder andere Zeichen, die kein Token hat)."
            ),
            "not_bearer": (
                "{issuer} hat ein Token ausgegeben, das palaia nicht verwenden kann (kein "
                "Bearer-Token)."
            ),
        },
        "es": {
            "what_sign_in_address": "dirección de inicio de sesión",
            "what_token_address": "dirección del token",
            "what_registration_address": "dirección de registro",
            "what_resource_metadata": "metadatos del recurso",
            "what_authorization_server": "servidor de autorización",
            "unusable_address": ("La dirección indicada como {what}, {url!r}, no se puede usar."),
            "no_host": "La dirección indicada como {what}, {url!r}, no tiene host.",
            "not_https": (
                "La dirección indicada como {what}, {url!r}, no usa HTTPS. palaia envía las "
                "solicitudes de inicio de sesión solo por HTTPS."
            ),
            "private_endpoint": (
                "La dirección indicada como {what}, {url!r}, apunta a una red privada; "
                "palaia no envía solicitudes de inicio de sesión allí."
            ),
            "unreachable_private": (
                "{url} apunta a una red privada; palaia no envía solicitudes de inicio de "
                "sesión allí."
            ),
            "unreachable_timeout": "{url} no respondió a tiempo.",
            "unreachable_other": "No se pudo acceder a {url} ({error}).",
            "registration_unreachable": "El registro en {issuer}: {reason}",
            "token_unreachable": "La dirección del token de {issuer}: {reason}",
            "too_large": "{url} respondió con un documento demasiado grande.",
            "no_json": "{url} no respondió con JSON.",
            "no_json_object": "{url} no respondió con un objeto JSON.",
            "not_protected": "{url} respondió con {status} y no pide iniciar sesión.",
            "other_issuer": (
                "Los metadatos de inicio de sesión de {issuer} nombran a otro emisor; palaia "
                "no los usa."
            ),
            "no_pkce": (
                "El servidor de autorización {issuer} no indica que admita PKCE con S256, "
                "algo que exige la especificación de MCP; palaia no inicia sesión allí."
            ),
            "no_endpoints": (
                "El servidor de autorización {issuer} no nombra ninguna dirección de inicio "
                "de sesión ni de token."
            ),
            "discovery_timeout": (
                "Averiguar cómo iniciar sesión en {url} tardó demasiado; vuelve a intentarlo "
                "más tarde."
            ),
            "no_resource_metadata": (
                "{url} pide iniciar sesión, pero no publica metadatos OAuth del recurso "
                "protegido, así que palaia no encuentra dónde iniciar sesión."
            ),
            "other_resource": (
                "Los metadatos del recurso de {url} describen otro servidor; palaia no los usa."
            ),
            "no_authorization_server": (
                "Los metadatos del recurso de {url} no nombran ningún servidor de autorización."
            ),
            "no_server_metadata": (
                "El servidor de autorización {issuer} no publica metadatos (RFC 8414 u "
                "OpenID Connect Discovery)."
            ),
            "cannot_register": (
                "El servidor de autorización {issuer} no deja que palaia se registre sola."
            ),
            "registration_too_large": (
                "El registro en {issuer} respondió con un documento demasiado grande."
            ),
            "registration_refused": (
                "{issuer} rechazó el registro de palaia ({status}{code}). Puede que no acepte "
                "la dirección de redirección {redirect}; registra palaia allí tú mismo e "
                "introduce en su lugar el ID de cliente."
            ),
            "no_client_id": "{issuer} registró palaia sin un ID de cliente.",
            "answer_other_server": (
                "La respuesta del inicio de sesión llegó de un servidor de autorización "
                "distinto de aquel al que palaia te envió; palaia la ignoró. Empieza el "
                "inicio de sesión de nuevo."
            ),
            "answer_without_iss": (
                "La respuesta del inicio de sesión no indica que venga de {issuer}, que "
                "siempre lo indica; palaia la ignoró. Empieza el inicio de sesión de nuevo."
            ),
            "answer_error": "{issuer} no concedió el inicio de sesión ({label}{reason}).",
            "an_error": "un error",
            "answer_without_code": (
                "La respuesta del inicio de sesión no trae ningún código de autorización."
            ),
            "token_too_large": (
                "La dirección del token de {issuer} respondió con un documento demasiado grande."
            ),
            "token_unavailable": (
                "La dirección del token de {issuer} respondió {status}; vuelve a intentarlo "
                "más tarde."
            ),
            "refresh_rejected": (
                "{issuer} ya no acepta el inicio de sesión de palaia{label}. Inicia sesión "
                "de nuevo."
            ),
            "token_refused": "{issuer} se negó a emitir un token{label}.",
            "no_access_token": "{issuer} respondió sin un token de acceso.",
            "bad_access_token": (
                "{issuer} emitió un token de acceso que palaia no puede enviar (contiene "
                "espacios, saltos de línea u otros caracteres que ningún token tiene)."
            ),
            "not_bearer": (
                "{issuer} emitió un token que palaia no puede usar (no es un token bearer)."
            ),
        },
        "fr": {
            "what_sign_in_address": "adresse de connexion",
            "what_token_address": "adresse du jeton",
            "what_registration_address": "adresse d'enregistrement",
            "what_resource_metadata": "métadonnées de la ressource",
            "what_authorization_server": "serveur d'autorisation",
            "unusable_address": "L'adresse indiquée comme {what}, {url!r}, n'est pas utilisable.",
            "no_host": "L'adresse indiquée comme {what}, {url!r}, n'a pas d'hôte.",
            "not_https": (
                "L'adresse indiquée comme {what}, {url!r}, n'utilise pas HTTPS. palaia "
                "n'envoie les demandes de connexion que par HTTPS."
            ),
            "private_endpoint": (
                "L'adresse indiquée comme {what}, {url!r}, mène à un réseau privé ; palaia "
                "n'y envoie pas de demandes de connexion."
            ),
            "unreachable_private": (
                "{url} mène à un réseau privé ; palaia n'y envoie pas de demandes de connexion."
            ),
            "unreachable_timeout": "{url} n'a pas répondu à temps.",
            "unreachable_other": "{url} est injoignable ({error}).",
            "registration_unreachable": "L'enregistrement chez {issuer} : {reason}",
            "token_unreachable": "L'adresse du jeton de {issuer} : {reason}",
            "too_large": "{url} a répondu avec un document trop volumineux.",
            "no_json": "{url} n'a pas répondu en JSON.",
            "no_json_object": "{url} n'a pas répondu avec un objet JSON.",
            "not_protected": "{url} a répondu {status} et ne demande pas de connexion.",
            "other_issuer": (
                "Les métadonnées de connexion de {issuer} désignent un autre émetteur ; palaia "
                "ne les utilise pas."
            ),
            "no_pkce": (
                "Le serveur d'autorisation {issuer} n'indique pas qu'il prend en charge PKCE "
                "avec S256, ce que la spécification MCP exige ; palaia ne s'y connecte pas."
            ),
            "no_endpoints": (
                "Le serveur d'autorisation {issuer} ne donne ni adresse de connexion ni "
                "adresse de jeton."
            ),
            "discovery_timeout": (
                "Trouver comment se connecter à {url} a pris trop de temps ; réessaie plus tard."
            ),
            "no_resource_metadata": (
                "{url} demande une connexion mais ne publie aucune métadonnée OAuth de la "
                "ressource protégée, donc palaia ne trouve pas où se connecter."
            ),
            "other_resource": (
                "Les métadonnées de la ressource de {url} décrivent un autre serveur ; palaia "
                "ne les utilise pas."
            ),
            "no_authorization_server": (
                "Les métadonnées de la ressource de {url} ne désignent aucun serveur "
                "d'autorisation."
            ),
            "no_server_metadata": (
                "Le serveur d'autorisation {issuer} ne publie aucune métadonnée (RFC 8414 ou "
                "OpenID Connect Discovery)."
            ),
            "cannot_register": (
                "Le serveur d'autorisation {issuer} ne laisse pas palaia s'enregistrer seul."
            ),
            "registration_too_large": (
                "L'enregistrement chez {issuer} a répondu avec un document trop volumineux."
            ),
            "registration_refused": (
                "{issuer} a refusé l'enregistrement de palaia ({status}{code}). Il n'accepte "
                "peut-être pas l'adresse de redirection {redirect} ; enregistre palaia toi-même "
                "là-bas et saisis plutôt son ID client."
            ),
            "no_client_id": "{issuer} a enregistré palaia sans ID client.",
            "answer_other_server": (
                "La réponse de connexion vient d'un autre serveur d'autorisation que celui "
                "vers lequel palaia t'a envoyé ; palaia l'a ignorée. Recommence la connexion."
            ),
            "answer_without_iss": (
                "La réponse de connexion n'indique pas qu'elle vient de {issuer}, qui "
                "l'indique toujours ; palaia l'a ignorée. Recommence la connexion."
            ),
            "answer_error": "{issuer} n'a pas accordé la connexion ({label}{reason}).",
            "an_error": "une erreur",
            "answer_without_code": "La réponse de connexion ne contient aucun code d'autorisation.",
            "token_too_large": (
                "L'adresse du jeton de {issuer} a répondu avec un document trop volumineux."
            ),
            "token_unavailable": (
                "L'adresse du jeton de {issuer} a répondu {status} ; réessaie plus tard."
            ),
            "refresh_rejected": (
                "{issuer} n'accepte plus la connexion de palaia{label}. Reconnecte-toi."
            ),
            "token_refused": "{issuer} a refusé d'émettre un jeton{label}.",
            "no_access_token": "{issuer} a répondu sans jeton d'accès.",
            "bad_access_token": (
                "{issuer} a émis un jeton d'accès que palaia ne peut pas envoyer (il contient "
                "des espaces, des sauts de ligne ou d'autres caractères qu'aucun jeton n'a)."
            ),
            "not_bearer": (
                "{issuer} a émis un jeton que palaia ne peut pas utiliser (ce n'est pas un "
                "jeton bearer)."
            ),
        },
        "it": {
            "what_sign_in_address": "indirizzo di accesso",
            "what_token_address": "indirizzo del token",
            "what_registration_address": "indirizzo di registrazione",
            "what_resource_metadata": "metadati della risorsa",
            "what_authorization_server": "server di autorizzazione",
            "unusable_address": "L'indirizzo indicato come {what}, {url!r}, non è utilizzabile.",
            "no_host": "L'indirizzo indicato come {what}, {url!r}, non ha un host.",
            "not_https": (
                "L'indirizzo indicato come {what}, {url!r}, non usa HTTPS. palaia invia le "
                "richieste di accesso solo tramite HTTPS."
            ),
            "private_endpoint": (
                "L'indirizzo indicato come {what}, {url!r}, porta a una rete privata; palaia "
                "non vi invia richieste di accesso."
            ),
            "unreachable_private": (
                "{url} porta a una rete privata; palaia non vi invia richieste di accesso."
            ),
            "unreachable_timeout": "{url} non ha risposto in tempo.",
            "unreachable_other": "{url} non è raggiungibile ({error}).",
            "registration_unreachable": "La registrazione presso {issuer}: {reason}",
            "token_unreachable": "L'indirizzo del token di {issuer}: {reason}",
            "too_large": "{url} ha risposto con un documento troppo grande.",
            "no_json": "{url} non ha risposto con JSON.",
            "no_json_object": "{url} non ha risposto con un oggetto JSON.",
            "not_protected": "{url} ha risposto con {status} e non chiede un accesso.",
            "other_issuer": (
                "I metadati di accesso presso {issuer} indicano un altro emittente; palaia non "
                "li usa."
            ),
            "no_pkce": (
                "Il server di autorizzazione {issuer} non dichiara di supportare PKCE con "
                "S256, come richiede la specifica MCP; palaia non vi accede."
            ),
            "no_endpoints": (
                "Il server di autorizzazione {issuer} non indica né un indirizzo di accesso "
                "né uno del token."
            ),
            "discovery_timeout": (
                "Scoprire come accedere a {url} ha richiesto troppo tempo; riprova più tardi."
            ),
            "no_resource_metadata": (
                "{url} chiede un accesso ma non pubblica metadati OAuth della risorsa "
                "protetta, quindi palaia non trova dove accedere."
            ),
            "other_resource": (
                "I metadati della risorsa di {url} descrivono un altro server; palaia non li usa."
            ),
            "no_authorization_server": (
                "I metadati della risorsa di {url} non indicano alcun server di autorizzazione."
            ),
            "no_server_metadata": (
                "Il server di autorizzazione {issuer} non pubblica metadati (RFC 8414 o "
                "OpenID Connect Discovery)."
            ),
            "cannot_register": (
                "Il server di autorizzazione {issuer} non permette a palaia di registrarsi da sola."
            ),
            "registration_too_large": (
                "La registrazione presso {issuer} ha risposto con un documento troppo grande."
            ),
            "registration_refused": (
                "{issuer} ha rifiutato la registrazione di palaia ({status}{code}). Forse non "
                "accetta l'indirizzo di reindirizzamento {redirect}; registra palaia lì "
                "tu stesso e inserisci invece il suo ID client."
            ),
            "no_client_id": "{issuer} ha registrato palaia senza un ID client.",
            "answer_other_server": (
                "La risposta di accesso proviene da un server di autorizzazione diverso da "
                "quello a cui palaia ti ha mandato; palaia l'ha ignorata. Ricomincia "
                "l'accesso."
            ),
            "answer_without_iss": (
                "La risposta di accesso non dice di provenire da {issuer}, che lo dice "
                "sempre; palaia l'ha ignorata. Ricomincia l'accesso."
            ),
            "answer_error": "{issuer} non ha concesso l'accesso ({label}{reason}).",
            "an_error": "un errore",
            "answer_without_code": (
                "La risposta di accesso non contiene alcun codice di autorizzazione."
            ),
            "token_too_large": (
                "L'indirizzo del token di {issuer} ha risposto con un documento troppo grande."
            ),
            "token_unavailable": (
                "L'indirizzo del token di {issuer} ha risposto {status}; riprova più tardi."
            ),
            "refresh_rejected": (
                "{issuer} non accetta più l'accesso di palaia{label}. Accedi di nuovo."
            ),
            "token_refused": "{issuer} ha rifiutato di emettere un token{label}.",
            "no_access_token": "{issuer} ha risposto senza un token di accesso.",
            "bad_access_token": (
                "{issuer} ha emesso un token di accesso che palaia non può inviare (contiene "
                "spazi, interruzioni di riga o altri caratteri che nessun token ha)."
            ),
            "not_bearer": (
                "{issuer} ha emesso un token che palaia non può usare (non è un token bearer)."
            ),
        },
    },
)


class OAuthError(RuntimeError):
    """A step of the sign-in failed. The message is for the owner: plain,
    naming the server and what to do, never carrying a secret.

    It is a ``str`` or a :class:`~palaia_hub.i18n.Text`; ``str(error)`` puts
    it into the language current at that moment, :attr:`message` is what
    to keep when it is shown later (and :meth:`english` for logs).
    """

    def __init__(self, message: str | Text) -> None:
        super().__init__(message)
        self.message = message

    def english(self) -> str:
        """The message in English, for logs and the agent-facing errors."""
        return self.message.render("en") if isinstance(self.message, Text) else self.message


class NotProtectedError(OAuthError):
    """The server answered without asking for a sign-in."""


class NeedsClientError(OAuthError):
    """The authorization server offers no self-registration and no client
    ID was entered for it."""


class RegistrationRefusedError(OAuthError):
    """The authorization server refused what palaia asked to register
    (RFC 7591 section 3.2.2), which another return address may change."""


class RefreshRejectedError(OAuthError):
    """The authorization server refused the refresh token: a new sign-in in
    the browser is needed."""


class TokenEndpointUnavailableError(OAuthError):
    """The token endpoint could not be reached or answered with a server
    error: the stored sign-in may still be good, try again later."""


#: The ``error`` codes palaia repeats from an authorization server's answer
#: (RFC 6749 sections 4.1.2.1 and 5.2, RFC 7591 section 3.2.2, RFC 8707
#: section 2). Any other value is the server's own text, which may reflect
#: what palaia sent; it is replaced by the status, never shown or logged.
KNOWN_ERROR_CODES = frozenset(
    {
        "access_denied",
        "invalid_client",
        "invalid_client_metadata",
        "invalid_grant",
        "invalid_redirect_uri",
        "invalid_request",
        "invalid_scope",
        "invalid_software_statement",
        "invalid_target",
        "server_error",
        "temporarily_unavailable",
        "unapproved_software_statement",
        "unauthorized_client",
        "unsupported_grant_type",
        "unsupported_response_type",
    }
)


def known_error(code: object) -> str | None:
    """``code`` if it is one of :data:`KNOWN_ERROR_CODES`, else ``None``."""
    return code if isinstance(code, str) and code in KNOWN_ERROR_CODES else None


# ------------------------------------------------------------ challenges


@dataclass(frozen=True, slots=True)
class Challenge:
    """The ``Bearer`` challenge of a ``WWW-Authenticate`` header."""

    resource_metadata: str | None = None
    scope: tuple[str, ...] | None = None
    error: str | None = None


def _auth_params(text: str) -> list[tuple[str, dict[str, str]]]:
    """Split a ``WWW-Authenticate`` value into ``(scheme, params)``
    challenges (RFC 9110 section 11.6.1), quoted strings included."""
    challenges: list[tuple[str, dict[str, str]]] = []
    i, n = 0, len(text)
    current: tuple[str, dict[str, str]] | None = None
    while i < n:
        while i < n and text[i] in " ,\t":
            i += 1
        start = i
        while i < n and text[i] not in " ,=\t":
            i += 1
        token = text[start:i]
        if not token:
            i += 1
            continue
        j = i
        while j < n and text[j] in " \t":
            j += 1
        if j < n and text[j] == "=" and current is not None and not text[j:].startswith("=="):
            j += 1
            while j < n and text[j] in " \t":
                j += 1
            if j < n and text[j] == '"':
                j += 1
                value_chars: list[str] = []
                while j < n and text[j] != '"':
                    if text[j] == "\\" and j + 1 < n:
                        j += 1
                    value_chars.append(text[j])
                    j += 1
                value = "".join(value_chars)
                j += 1
            else:
                vstart = j
                while j < n and text[j] not in " ,\t":
                    j += 1
                value = text[vstart:j]
            current[1][token.lower()] = value
            i = j
            continue
        # A new challenge starts with a scheme name (a token68 after it is
        # ignored: Bearer challenges use auth-params).
        current = (token.lower(), {})
        challenges.append(current)
    return challenges


def parse_challenge(header_values: Sequence[str]) -> Challenge | None:
    """The ``Bearer`` challenge among ``header_values``, or ``None``."""
    for value in header_values:
        for scheme, params in _auth_params(value):
            if scheme != "bearer":
                continue
            scope = params.get("scope")
            return Challenge(
                resource_metadata=params.get("resource_metadata") or None,
                scope=tuple(scope.split()) if scope is not None and scope.strip() else None,
                error=params.get("error") or None,
            )
    return None


# ------------------------------------------------------------ addresses


def is_loopback_host(host: str) -> bool:
    """Whether ``host`` (lower case) names this machine."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_endpoint(url: str, *, resource_url: str, what: str) -> str:
    """Return ``url`` if palaia may send a sign-in request there, else raise.

    MCP's security considerations: every authorization server endpoint is
    HTTPS. The one exception is a server on the hub's own machine
    (``resource_url`` on a loopback address), whose endpoints may be plain
    ``http`` on a loopback address too. An address given as a private,
    link-local or otherwise non-global IP literal is refused, so a server's
    metadata cannot point the hub at the network it runs in; only a server
    on the hub's own machine may name a loopback address. A host name is
    checked where it is connected to: :func:`sign_in_client` checks the
    addresses it resolves to by the same rule.
    """
    parts = urlsplit(url)
    if parts.username is not None or parts.password is not None or parts.fragment:
        raise OAuthError(_T.later("unusable_address", what=_what(what), url=url))
    host = (parts.hostname or "").lower()
    if not host:
        raise OAuthError(_T.later("no_host", what=_what(what), url=url))
    resource_host = (urlsplit(resource_url).hostname or "").lower()
    local_resource = is_loopback_host(resource_host)
    if parts.scheme == "https":
        pass
    elif parts.scheme == "http" and local_resource and is_loopback_host(host):
        pass
    else:
        raise OAuthError(_T.later("not_https", what=_what(what), url=url))
    literal = host.strip("[]")
    try:
        ipaddress.ip_address(literal)
    except ValueError:
        return url
    if not may_connect(literal, local_resource=local_resource):
        raise OAuthError(_T.later("private_endpoint", what=_what(what), url=url))
    return url


def _what(what: str) -> str | Text:
    """The name of an address in :func:`check_endpoint`'s ``what``, in words
    (a name palaia has no words for stays as given)."""
    key = "what_" + what.replace("-", "_").replace(" ", "_")
    return _T.later(key) if key in _T.by_locale["en"] else what


def may_connect(address: str, *, local_resource: bool) -> bool:
    """Whether a sign-in request may go to the IP ``address``: a public one,
    or a loopback one for a server that is itself on this machine."""
    if is_public(address):
        return True
    try:
        return local_resource and ipaddress.ip_address(address.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    port = parts.port
    if port is None:
        port = 443 if parts.scheme == "https" else 80 if parts.scheme == "http" else None
    return parts.scheme.lower(), (parts.hostname or "").lower(), port


def _canonical(path: str) -> str:
    """``path`` in one spelling (RFC 3986 section 6.2.2), or as it is when
    it is not plain: :func:`canonical_path` would resolve its dot segments."""
    if not is_plain(path or "/"):
        return path
    try:
        return canonical_path(path or "/")
    except ValueError:
        return path


def is_unambiguous_path(url: str) -> bool:
    """Whether the path of ``url`` means the same to every server on its way.

    No dot segment, raw or percent-encoded, no empty segment, no encoded
    slash and no backslash (the credential gateway's rule, SPEC-705): a
    reverse proxy that resolves ``/mcp/%2e%2e/admin`` would otherwise hand
    a request whose text starts with ``/mcp`` to another service.
    """
    try:
        # The bytes on the request line, as they are: an escaped dot is
        # what a proxy might resolve (``is_plain`` decodes it to look).
        raw = httpx.URL(url).raw_path.decode("ascii").partition("?")[0]
        return is_plain(raw or "/")
    except (httpx.InvalidURL, UnicodeDecodeError, ValueError):
        return False


def host_header_matches(url: str, host: str) -> bool:
    """Whether a ``Host`` header names the host and port of ``url``.

    A ``Host`` header set on a request goes with it unchanged; a reverse
    proxy that routes by it would deliver the request to whatever virtual
    host it names, whatever the address says.
    """
    try:
        parts = urlsplit("//" + host.strip())
        port = parts.port
        if parts.path or parts.query or parts.fragment or parts.username is not None:
            return False
        scheme, url_host, url_port = _origin(url)
    except ValueError:
        return False
    if port is None:
        port = 443 if scheme == "https" else 80 if scheme == "http" else None
    return (parts.hostname or "").lower() == url_host and port == url_port


def same_address(first: str, second: str) -> bool:
    """Whether two server addresses name the same resource.

    The case of scheme and host, a default port written out and an escaped
    unreserved character in the path do not count (RFC 3986 section 6.2.2);
    every other difference does.
    """
    if first == second:
        return True
    try:
        a, b = urlsplit(first), urlsplit(second)
        return (
            _origin(first) == _origin(second)
            and _canonical(a.path) == _canonical(b.path)
            and a.query == b.query
            and a.fragment == b.fragment
            and (a.username, a.password) == (b.username, b.password)
        )
    except ValueError:
        return False


def resource_matches(resource: str, server_url: str) -> bool:
    """Whether a metadata document's ``resource`` names ``server_url``.

    RFC 9728 section 3.3 wants it identical to the address palaia used.
    Accepted too: the same origin with a path that is a prefix of the
    server's path on a segment boundary (``https://a.example`` for
    ``https://a.example/mcp``), which servers publish when one resource
    covers several endpoints. Anything on another origin is refused
    (impersonation, RFC 9728 section 7.3). Paths are compared in one
    spelling (:func:`~palaia_hub.credentials.paths.canonical_path`), as
    :func:`same_address` does.
    """
    if resource == server_url:
        return True
    if _origin(resource) != _origin(server_url):
        return False
    bound, target = urlsplit(resource), urlsplit(server_url)
    if bound.query:
        # A resource with a query names that one address only: the same
        # path and the same query, in any spelling of the origin.
        return _canonical(bound.path) == _canonical(target.path) and bound.query == target.query
    base = _canonical(bound.path).rstrip("/")
    path = _canonical(target.path).rstrip("/")
    return base == "" or path == base or path.startswith(base + "/")


# ------------------------------------------------------------ network


class PrivateNetworkError(httpcore.ConnectError):
    """A host of a sign-in request resolved into a private network; no
    connection was made."""


class SignInBackend(CheckedBackend):
    """Connects a sign-in's requests only where :func:`may_connect` allows.

    The name is resolved once per connection, every address is checked,
    and the connection goes to exactly the address checked (issue #933's
    rule for credentials): a server's metadata cannot name a host that
    resolves into the hub's own network, whatever certificate it holds
    there. The host of the server's own address (``owner_host``) is the
    one exception: the owner chose it, and palaia connects to it for the
    server's tools anyway. With a ``proxy`` the tunnel goes to the checked
    address too (:class:`CheckedBackend`, issue #1045).
    """

    def __init__(
        self,
        *,
        owner_host: str,
        local_resource: bool,
        resolve: Resolver,
        proxy: httpx.Proxy | None = None,
    ) -> None:
        # Not ``allow_private``: that would let a proxy resolve the name.
        # This class checks every address itself, in :meth:`addresses`.
        super().__init__(
            allow_private=False,
            resolve=resolve,
            proxy=proxy,
            proxy_ssl_context=httpx.create_ssl_context(trust_env=True) if proxy else None,
        )
        self._sign_in_resolve = resolve
        self._owner_host = owner_host.lower().strip("[]")
        self._local_resource = local_resource

    async def addresses(self, host: str, port: int) -> Resolved:
        if is_address_literal(host):
            found: Resolved = [(host.strip("[]"), port)]
        else:
            try:
                found = await self._sign_in_resolve(host, port)
            except UnresolvedHost:
                found = []
        if not found:
            # httpx's own resolver fails the same way: the server is unreachable.
            raise httpcore.ConnectError(f"{host} has no address")
        if host.lower().strip("[]") == self._owner_host:
            return found
        if not all(may_connect(a, local_resource=self._local_resource) for a, _ in found):
            raise PrivateNetworkError(f"{host} points into a private network")
        return found

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:  # pragma: no cover - never asked for
        raise httpcore.ConnectError("a sign-in connects only over TCP")


def sign_in_client(server_url: str, *, resolve: Resolver = system_resolve) -> httpx.AsyncClient:
    """The HTTP client for the sign-in steps of the server at ``server_url``:
    no redirects followed, every connection checked by :class:`SignInBackend`.
    On the hub's network route (SPEC-709), or behind an outbound proxy of
    the hub's environment on the direct route, the requests go through it,
    tunnelled to the checked addresses."""
    host = (urlsplit(server_url).hostname or "").lower()

    def backend(proxy: httpx.Proxy | None = None) -> SignInBackend:
        return SignInBackend(
            owner_host=host, local_resource=is_loopback_host(host), resolve=resolve, proxy=proxy
        )

    return httpx.AsyncClient(
        transport=wrap(
            CheckedTransport(verify=True, backend=backend()),
            direct_mounts=environment_proxy_mounts(True, backend),
            proxied=lambda url: CheckedTransport(verify=True, backend=backend(httpx.Proxy(url))),
            resolve=resolve,
        ),
        follow_redirects=False,
        trust_env=False,
    )


def _unreachable(url: str, exc: BaseException) -> Text:
    """Why ``url`` could not be reached, for the owner; never a value."""
    if isinstance(exc.__cause__, PrivateNetworkError) or isinstance(exc, PrivateNetworkError):
        return _T.later("unreachable_private", url=url)
    if isinstance(exc, TimeoutError):
        return _T.later("unreachable_timeout", url=url)
    return _T.later("unreachable_other", url=url, error=type(exc).__name__)


async def _send(
    client: httpx.AsyncClient, method: str, url: str, *, timeout: float, **kwargs: Any
) -> BoundedResponse:
    """One request with a capped body and a fixed deadline for all of it:
    connecting, the headers and every byte of the body. Raises
    :class:`ResponseTooLargeError`, :class:`httpx.HTTPError` or
    :class:`TimeoutError`."""
    async with asyncio.timeout(timeout):
        return await send_bounded(
            client, method, url, max_bytes=MAX_DOCUMENT_BYTES, timeout=timeout, **kwargs
        )


# ------------------------------------------------------------ metadata


@dataclass(frozen=True, slots=True)
class ServerMetadata:
    """What palaia uses of an authorization server's metadata."""

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str | None
    scopes_supported: tuple[str, ...] | None
    #: RFC 9207: whether its authorization responses carry ``iss``.
    iss_supported: bool
    token_auth_methods: tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class Discovery:
    """Everything a sign-in needs to know about one server, checked."""

    server_url: str
    #: The ``resource`` value sent in every authorization and token request.
    resource: str
    #: The scopes the server's challenge named, if any.
    challenge_scopes: tuple[str, ...] | None
    #: The protected resource's ``scopes_supported``, if any.
    scopes_supported: tuple[str, ...] | None
    server: ServerMetadata

    @property
    def default_scopes(self) -> tuple[str, ...]:
        """MCP's scope selection: the challenge's, else ``scopes_supported``."""
        if self.challenge_scopes:
            return self.challenge_scopes
        return self.scopes_supported or ()

    @property
    def offered_scopes(self) -> tuple[str, ...]:
        """Every scope the server named, challenge first, without repeats."""
        return tuple(
            dict.fromkeys([*(self.challenge_scopes or ()), *(self.scopes_supported or ())])
        )


async def _get_json(client: httpx.AsyncClient, url: str) -> dict[str, Any] | None:
    """``GET url`` as JSON, or ``None`` for a 4xx/5xx; bounded in size and time."""
    try:
        response = await _send(
            client,
            "GET",
            url,
            timeout=REQUEST_TIMEOUT,
            headers={"Accept": "application/json"},
            error_body=False,
        )
    except ResponseTooLargeError as exc:
        raise OAuthError(_T.later("too_large", url=url)) from exc
    except (httpx.HTTPError, TimeoutError) as exc:
        raise OAuthError(_unreachable(url, exc)) from exc
    if response.status_code >= 400:
        return None
    try:
        document = response.json()
    except ValueError as exc:
        raise OAuthError(_T.later("no_json", url=url)) from exc
    if not isinstance(document, dict):
        raise OAuthError(_T.later("no_json_object", url=url))
    return document


def _str_list(value: Any) -> tuple[str, ...] | None:
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    return None


async def fetch_challenge(client: httpx.AsyncClient, server_url: str) -> Challenge | None:
    """Send an unauthenticated MCP ``initialize``; the ``Bearer`` challenge
    of its ``401``. Raises :class:`NotProtectedError` when the server
    answers without asking for a sign-in.

    Only the status and the headers are read: the answer is closed right
    after them, so a server that answers with an open event stream cannot
    hold the request, and the whole request has :data:`REQUEST_TIMEOUT`.
    """
    try:
        async with (
            asyncio.timeout(REQUEST_TIMEOUT),
            client.stream(
                "POST",
                server_url,
                json=_INITIALIZE,
                headers={"Accept": "application/json, text/event-stream"},
                timeout=REQUEST_TIMEOUT,
            ) as response,
        ):
            status = response.status_code
            challenges = response.headers.get_list("www-authenticate")
    except (httpx.HTTPError, TimeoutError) as exc:
        raise OAuthError(_unreachable(server_url, exc)) from exc
    if status != 401:
        raise NotProtectedError(_T.later("not_protected", url=server_url, status=status))
    return parse_challenge(challenges)


def _resource_metadata_urls(server_url: str) -> list[str]:
    parts = urlsplit(server_url)
    root = urlunsplit((parts.scheme, parts.netloc, "/.well-known/oauth-protected-resource", "", ""))
    path = parts.path.rstrip("/")
    if path:
        return [
            urlunsplit(
                (parts.scheme, parts.netloc, f"/.well-known/oauth-protected-resource{path}", "", "")
            ),
            root,
        ]
    return [root]


def _server_metadata_urls(issuer: str) -> list[str]:
    """RFC 8414 section 3.1 and the MCP spec's discovery order."""
    parts = urlsplit(issuer)
    path = parts.path.rstrip("/")

    def at(p: str) -> str:
        return urlunsplit((parts.scheme, parts.netloc, p, "", ""))

    if path:
        return [
            at(f"/.well-known/oauth-authorization-server{path}"),
            at(f"/.well-known/openid-configuration{path}"),
            at(f"{path}/.well-known/openid-configuration"),
        ]
    return [at("/.well-known/oauth-authorization-server"), at("/.well-known/openid-configuration")]


def _server_metadata(document: dict[str, Any], issuer: str, resource_url: str) -> ServerMetadata:
    if document.get("issuer") != issuer:
        # RFC 8414 section 3.3: identical, or the metadata is not used.
        raise OAuthError(_T.later("other_issuer", issuer=issuer))
    methods = _str_list(document.get("code_challenge_methods_supported"))
    if methods is None or "S256" not in methods:
        raise OAuthError(_T.later("no_pkce", issuer=issuer))
    authorization_endpoint = document.get("authorization_endpoint")
    token_endpoint = document.get("token_endpoint")
    if not isinstance(authorization_endpoint, str) or not isinstance(token_endpoint, str):
        raise OAuthError(_T.later("no_endpoints", issuer=issuer))
    check_endpoint(authorization_endpoint, resource_url=resource_url, what="sign-in address")
    check_endpoint(token_endpoint, resource_url=resource_url, what="token address")
    registration = document.get("registration_endpoint")
    if registration is not None:
        if not isinstance(registration, str):
            registration = None
        else:
            check_endpoint(registration, resource_url=resource_url, what="registration address")
    return ServerMetadata(
        issuer=issuer,
        authorization_endpoint=authorization_endpoint,
        token_endpoint=token_endpoint,
        registration_endpoint=registration,
        scopes_supported=_str_list(document.get("scopes_supported")),
        iss_supported=document.get("authorization_response_iss_parameter_supported") is True,
        token_auth_methods=_str_list(document.get("token_endpoint_auth_methods_supported")),
    )


async def discover(client: httpx.AsyncClient, server_url: str) -> Discovery:
    """Find and check how to sign in to the MCP server at ``server_url``,
    within :data:`DISCOVERY_TIMEOUT` in all.

    Raises:
        NotProtectedError: the server does not ask for a sign-in.
        OAuthError: any check failed; the message says which.
    """
    try:
        async with asyncio.timeout(DISCOVERY_TIMEOUT):
            return await _discover(client, server_url)
    except TimeoutError as exc:
        raise OAuthError(_T.later("discovery_timeout", url=server_url)) from exc


async def _discover(client: httpx.AsyncClient, server_url: str) -> Discovery:
    challenge = await fetch_challenge(client, server_url)
    if challenge is not None and challenge.resource_metadata:
        candidates = [
            check_endpoint(
                challenge.resource_metadata, resource_url=server_url, what="resource metadata"
            )
        ]
    else:
        candidates = _resource_metadata_urls(server_url)
    resource_document: dict[str, Any] | None = None
    for url in candidates:
        resource_document = await _get_json(client, url)
        if resource_document is not None:
            break
    if resource_document is None:
        raise OAuthError(_T.later("no_resource_metadata", url=server_url))
    resource = resource_document.get("resource")
    if not isinstance(resource, str) or not resource_matches(resource, server_url):
        raise OAuthError(_T.later("other_resource", url=server_url))
    servers = _str_list(resource_document.get("authorization_servers"))
    if not servers:
        raise OAuthError(_T.later("no_authorization_server", url=server_url))
    issuer = check_endpoint(servers[0], resource_url=server_url, what="authorization server")
    server: ServerMetadata | None = None
    for url in _server_metadata_urls(issuer):
        document = await _get_json(client, url)
        if document is not None:
            server = _server_metadata(document, issuer, server_url)
            break
    if server is None:
        raise OAuthError(_T.later("no_server_metadata", issuer=issuer))
    return Discovery(
        server_url=server_url,
        resource=resource,
        challenge_scopes=challenge.scope if challenge is not None else None,
        scopes_supported=_str_list(resource_document.get("scopes_supported")),
        server=server,
    )


async def detect_sign_in(client: httpx.AsyncClient, server_url: str) -> bool:
    """Whether ``server_url`` asks for an OAuth sign-in: a ``401`` with a
    ``Bearer`` challenge. Never raises; anything else is ``False``."""
    try:
        challenge = await fetch_challenge(client, server_url)
    except OAuthError:
        return False
    return challenge is not None


async def asks_for_sign_in(server_url: str) -> bool:
    """:func:`detect_sign_in` with a client of its own, for the consent screen."""
    async with sign_in_client(server_url) as client:
        return await detect_sign_in(client, server_url)


# ------------------------------------------------------------ registration


@dataclass(frozen=True, slots=True)
class ClientRegistration:
    """palaia's client at one authorization server."""

    client_id: str
    client_secret: str | None
    #: ``none``, ``client_secret_basic`` or ``client_secret_post``.
    auth_method: str
    redirect_uri: str
    #: ``pre-registered`` (entered by the owner) or ``dynamic`` (RFC 7591).
    source: str

    def to_json(self) -> dict[str, Any]:
        return {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "auth_method": self.auth_method,
            "redirect_uri": self.redirect_uri,
            "source": self.source,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> ClientRegistration:
        return cls(
            client_id=str(data["client_id"]),
            client_secret=data.get("client_secret") or None,
            auth_method=str(data.get("auth_method") or "none"),
            redirect_uri=str(data.get("redirect_uri") or ""),
            source=str(data.get("source") or "dynamic"),
        )


def secret_auth_method(server: ServerMetadata) -> str:
    """How a client with a secret authenticates at ``server``'s token
    endpoint: ``client_secret_basic`` unless only ``client_secret_post`` is
    offered (RFC 8414's default is ``client_secret_basic``)."""
    methods = server.token_auth_methods
    if methods and "client_secret_basic" not in methods and "client_secret_post" in methods:
        return "client_secret_post"
    return "client_secret_basic"


async def register_client(
    client: httpx.AsyncClient,
    server: ServerMetadata,
    *,
    redirect_uri: str,
    client_name: str,
    loopback: bool,
) -> ClientRegistration:
    """Dynamic Client Registration (RFC 7591) as a public client with PKCE."""
    if server.registration_endpoint is None:
        raise NeedsClientError(_T.later("cannot_register", issuer=server.issuer))
    body = {
        "client_name": client_name,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        # MCP: native for a loopback redirect, web for a dashboard on HTTPS.
        "application_type": "native" if loopback else "web",
    }
    try:
        response = await _send(
            client, "POST", server.registration_endpoint, json=body, timeout=REQUEST_TIMEOUT
        )
    except ResponseTooLargeError as exc:
        raise OAuthError(_T.later("registration_too_large", issuer=server.issuer)) from exc
    except (httpx.HTTPError, TimeoutError) as exc:
        raise OAuthError(
            _T.later(
                "registration_unreachable",
                issuer=server.issuer,
                reason=_unreachable(server.registration_endpoint, exc),
            )
        ) from exc
    document = _json_object(response)
    if response.status_code not in (200, 201) or document is None:
        code = known_error(document.get("error")) if document else None
        # Some services answer an address they do not take with a 401, a 409
        # or a 500; only what says "not now" is no answer to the address.
        refused = (
            OAuthError if response.status_code in (429, 502, 503, 504) else RegistrationRefusedError
        )
        raise refused(
            _T.later(
                "registration_refused",
                issuer=server.issuer,
                status=response.status_code,
                code=", " + code if code else "",
                redirect=redirect_uri,
            )
        )
    client_id = document.get("client_id")
    if not isinstance(client_id, str) or not client_id:
        raise OAuthError(_T.later("no_client_id", issuer=server.issuer))
    secret = document.get("client_secret")
    method = document.get("token_endpoint_auth_method")
    if isinstance(secret, str) and secret:
        auth_method = (
            method
            if method in ("client_secret_basic", "client_secret_post")
            else secret_auth_method(server)
        )
    else:
        secret, auth_method = None, "none"
    return ClientRegistration(
        client_id=client_id,
        client_secret=secret,
        auth_method=str(auth_method),
        redirect_uri=redirect_uri,
        source="dynamic",
    )


def _json_object(response: BoundedResponse) -> dict[str, Any] | None:
    try:
        document = response.json()
    except ValueError:
        return None
    return document if isinstance(document, dict) else None


# ------------------------------------------------------------ authorization


def pkce_pair() -> tuple[str, str]:
    """A fresh PKCE ``(code_verifier, S256 code_challenge)`` (RFC 7636)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorization_url(
    server: ServerMetadata,
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    resource: str,
    scopes: Sequence[str],
) -> str:
    """The address the owner's browser opens to sign in."""
    parts = urlsplit(server.authorization_endpoint)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query += [
        ("response_type", "code"),
        ("client_id", client_id),
        ("redirect_uri", redirect_uri),
        ("state", state),
        ("code_challenge", code_challenge),
        ("code_challenge_method", "S256"),
        ("resource", resource),
    ]
    if scopes:
        query.append(("scope", " ".join(scopes)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


class AuthorizationResponseError(OAuthError):
    """The authorization response was refused or carried an error."""


def check_authorization_response(
    params: Mapping[str, str], *, issuer: str, iss_supported: bool
) -> str:
    """The authorization code of a checked authorization response.

    RFC 9207 section 2.4 as the MCP spec tabulates it: a present ``iss`` is
    compared to ``issuer`` by simple string comparison, with no
    normalization; an absent one is refused when the server's metadata says
    it sends one. Only after that is an ``error`` looked at, so an answer
    from the wrong server is never shown.
    """
    iss = params.get("iss")
    if iss is not None:
        if iss != issuer:
            raise AuthorizationResponseError(_T.later("answer_other_server"))
    elif iss_supported:
        raise AuthorizationResponseError(_T.later("answer_without_iss", issuer=issuer))
    error = params.get("error")
    if error:
        description = (params.get("error_description") or "").strip().splitlines()
        text = description[0][:200] if description else ""
        # The server's own words stay as it wrote them.
        raise AuthorizationResponseError(
            _T.later(
                "answer_error",
                issuer=issuer,
                label=known_error(error) or _T.later("an_error"),
                reason=": " + text if text else "",
            )
        )
    code = params.get("code")
    if not code:
        raise AuthorizationResponseError(_T.later("answer_without_code"))
    return code


# ------------------------------------------------------------ tokens


#: An access token as a request header carries it (RFC 6750 section 2.1, a
#: little wider: any visible ASCII character).
_ACCESS_TOKEN_RE = re.compile(r"[\x21-\x7e]+")


def is_access_token(value: str) -> bool:
    """Whether ``value`` can be sent as a bearer token. One with a space or a
    line break would be refused by the HTTP client with an error that quotes
    it (issue #1310)."""
    return _ACCESS_TOKEN_RE.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class TokenSet:
    """Tokens as stored in the secret store."""

    access_token: str
    refresh_token: str | None
    #: Unix time the access token expires, if the server said.
    expires_at: float | None
    #: The scopes granted (the server's ``scope``, else those requested).
    scopes: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "scopes": list(self.scopes),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> TokenSet:
        expires = data.get("expires_at")
        access = str(data["access_token"])
        if not is_access_token(access):  # stored before palaia checked it
            raise ValueError("the stored access token cannot be sent")
        return cls(
            access_token=access,
            refresh_token=data.get("refresh_token") or None,
            expires_at=float(expires) if isinstance(expires, int | float) else None,
            scopes=tuple(data.get("scopes") or ()),
        )


def _client_auth(
    registration: ClientRegistration, form: dict[str, str]
) -> tuple[dict[str, str], httpx.BasicAuth | None]:
    if registration.client_secret and registration.auth_method == "client_secret_basic":
        # RFC 6749 section 2.3.1: each part form-encoded first, so a client
        # ID with a colon (or any reserved character) stays one value.
        return form, httpx.BasicAuth(
            quote_plus(registration.client_id, safe=""),
            quote_plus(registration.client_secret, safe=""),
        )
    form = {**form, "client_id": registration.client_id}
    if registration.client_secret and registration.auth_method == "client_secret_post":
        form["client_secret"] = registration.client_secret
    return form, None


async def _token_request(
    client: httpx.AsyncClient,
    server: ServerMetadata,
    registration: ClientRegistration,
    form: dict[str, str],
    *,
    requested: Sequence[str],
    previous_refresh: str | None = None,
    refreshing: bool = False,
    now: float,
) -> TokenSet:
    data, basic = _client_auth(registration, form)
    try:
        response = await _send(
            client,
            "POST",
            server.token_endpoint,
            data=data,
            auth=basic if basic is not None else httpx.USE_CLIENT_DEFAULT,
            headers={"Accept": "application/json"},
            timeout=TOKEN_TIMEOUT,
        )
    except ResponseTooLargeError as exc:
        raise TokenEndpointUnavailableError(
            _T.later("token_too_large", issuer=server.issuer)
        ) from exc
    except (httpx.HTTPError, TimeoutError) as exc:
        raise TokenEndpointUnavailableError(
            _T.later(
                "token_unreachable",
                issuer=server.issuer,
                reason=_unreachable(server.token_endpoint, exc),
            )
        ) from exc
    document = _json_object(response)
    if response.status_code >= 500 or response.status_code == 429:
        raise TokenEndpointUnavailableError(
            _T.later("token_unavailable", issuer=server.issuer, status=response.status_code)
        )
    if response.status_code != 200 or document is None:
        code = known_error(document.get("error")) if document else None
        label = f" ({code})" if code else f" ({response.status_code})"
        if refreshing:
            raise RefreshRejectedError(
                _T.later("refresh_rejected", issuer=server.issuer, label=label)
            )
        raise OAuthError(_T.later("token_refused", issuer=server.issuer, label=label))
    access = document.get("access_token")
    token_type = document.get("token_type")
    if not isinstance(access, str) or not access:
        raise OAuthError(_T.later("no_access_token", issuer=server.issuer))
    if not is_access_token(access):
        raise OAuthError(_T.later("bad_access_token", issuer=server.issuer))
    if not isinstance(token_type, str) or token_type.lower() != "bearer":
        raise OAuthError(_T.later("not_bearer", issuer=server.issuer))
    refresh_token = document.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        # RFC 6749 section 6: a refresh answer without a new refresh token
        # leaves the old one in force.
        refresh_token = previous_refresh
    expires_in = document.get("expires_in")
    expires_at = (
        now + float(expires_in)
        if isinstance(expires_in, int | float) and not isinstance(expires_in, bool)
        else None
    )
    scope = document.get("scope")
    scopes = tuple(scope.split()) if isinstance(scope, str) and scope.strip() else tuple(requested)
    return TokenSet(
        access_token=access, refresh_token=refresh_token, expires_at=expires_at, scopes=scopes
    )


async def exchange_code(
    client: httpx.AsyncClient,
    server: ServerMetadata,
    registration: ClientRegistration,
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    resource: str,
    requested: Sequence[str],
    now: float,
) -> TokenSet:
    """The authorization code grant, with PKCE and ``resource``."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
        "resource": resource,
    }
    return await _token_request(client, server, registration, form, requested=requested, now=now)


async def refresh(
    client: httpx.AsyncClient,
    server: ServerMetadata,
    registration: ClientRegistration,
    *,
    refresh_token: str,
    resource: str,
    scopes: Sequence[str],
    now: float,
) -> TokenSet:
    """The refresh token grant, with ``resource`` and no wider scope."""
    form = {"grant_type": "refresh_token", "refresh_token": refresh_token, "resource": resource}
    return await _token_request(
        client,
        server,
        registration,
        form,
        requested=scopes,
        previous_refresh=refresh_token,
        refreshing=True,
        now=now,
    )


def server_to_json(server: ServerMetadata) -> dict[str, Any]:
    return {
        "issuer": server.issuer,
        "authorization_endpoint": server.authorization_endpoint,
        "token_endpoint": server.token_endpoint,
        "registration_endpoint": server.registration_endpoint,
        "scopes_supported": list(server.scopes_supported)
        if server.scopes_supported is not None
        else None,
        "iss_supported": server.iss_supported,
        "token_auth_methods": list(server.token_auth_methods)
        if server.token_auth_methods is not None
        else None,
    }


def server_from_json(data: Mapping[str, Any]) -> ServerMetadata:
    return ServerMetadata(
        issuer=str(data["issuer"]),
        authorization_endpoint=str(data["authorization_endpoint"]),
        token_endpoint=str(data["token_endpoint"]),
        registration_endpoint=data.get("registration_endpoint") or None,
        scopes_supported=_str_list(data.get("scopes_supported")),
        iss_supported=bool(data.get("iss_supported")),
        token_auth_methods=_str_list(data.get("token_auth_methods")),
    )


def encode(data: Mapping[str, Any]) -> str:
    return json.dumps(data, separators=(",", ":"), sort_keys=True)


__all__ = [
    "DISCOVERY_TIMEOUT",
    "KNOWN_ERROR_CODES",
    "MAX_DOCUMENT_BYTES",
    "REQUEST_TIMEOUT",
    "TOKEN_TIMEOUT",
    "AuthorizationResponseError",
    "Challenge",
    "ClientRegistration",
    "Discovery",
    "NeedsClientError",
    "NotProtectedError",
    "OAuthError",
    "PrivateNetworkError",
    "RefreshRejectedError",
    "RegistrationRefusedError",
    "ServerMetadata",
    "SignInBackend",
    "TokenEndpointUnavailableError",
    "TokenSet",
    "asks_for_sign_in",
    "authorization_url",
    "check_authorization_response",
    "check_endpoint",
    "detect_sign_in",
    "discover",
    "encode",
    "exchange_code",
    "fetch_challenge",
    "host_header_matches",
    "is_loopback_host",
    "is_unambiguous_path",
    "known_error",
    "may_connect",
    "parse_challenge",
    "pkce_pair",
    "refresh",
    "register_client",
    "resource_matches",
    "same_address",
    "secret_auth_method",
    "server_from_json",
    "server_to_json",
    "sign_in_client",
]
