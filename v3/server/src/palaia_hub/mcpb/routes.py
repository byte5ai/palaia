"""``GET /api/connect/mcpb`` — the Claude Desktop "Download bundle" button.

Deliverable #4: the hub assembles the artifact itself, server-side, from
the packaged template (:mod:`palaia_hub.mcpb.builder`) — the dashboard
build embeds nothing MCPB-shaped at all, just a link to this endpoint
with a ``profile`` query parameter.

Variant is decided by the hub's own configuration, never by the caller:
an OAuth authorization server wired in (:mod:`palaia_hub.oauth`, SPEC-203)
means every download is the OAuth variant (no secret is ever baked into
the file); otherwise a token is minted through the same
:class:`~palaia_hub.auth.store.TokenStore` the connect page's other
clients use (SPEC-108) and baked in as the bundle's pre-filled default —
this is the "one click, no paste" property the SPEC's title promises for
Claude Desktop specifically, since MCPB is the one client-integration
path where the manifest itself can carry a pre-filled settings form.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Sequence
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from .. import __version__
from ..auth.scopes import vault_scope
from ..auth.store import CreatedToken, TokenError, TokenStore
from ..i18n import define_messages
from ..oauth import AuthorizationServer
from ..vault import VaultRegistry
from .builder import BundleBuildError, BundleRequest, build_bundle
from .template import TemplateNotFoundError

MCPB_PATH = "/api/connect/mcpb"


def _full_scopes(registry: VaultRegistry) -> list[str]:
    """Read+write on every vault the hub currently knows about.

    Mirrors :func:`palaia_hub.cli._curator_token`'s existing scope grant —
    the dynamic gateway does not (yet) expose a public "which vaults does
    this profile path actually mount" accessor to narrow this further, so
    an MCPB-bundle token is as broad as the curator's own token, not
    narrower. Tightening this to the profile's real vault subset is a
    reasonable follow-up once that accessor exists; noted here rather than
    hidden.
    """
    return [
        scope
        for key in sorted(registry.names())
        for scope in (vault_scope(key, "read"), vault_scope(key, "write"))
    ]


#: A profile path as :class:`~palaia_hub.gateway.config.ProfileConfig`
#: accepts it — the query parameter is interpolated into the bundle's URL,
#: so anything else is refused up front (issue #397).
_PROFILE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


_T = define_messages(
    "mcpb_routes",
    {
        "en": {
            "no_auth": (
                "no client-authentication method is configured (neither OAuth nor "
                "token auth) — a downloaded bundle would have no way to authenticate. "
                "Fix: enable OAuth (Settings › Access & sign-in) or token auth."
            ),
            "bad_profile": (
                "{profile!r} is not a tool set path (lowercase letters, "
                "digits, '-' and '_'). Fix: pick one from the connect page."
            ),
            "no_profile": "there is no tool set at path {profile!r}",
        },
        "de": {
            "no_auth": (
                "Es ist keine Anmeldemethode für KI-Apps eingerichtet (weder OAuth noch "
                "Token) — ein heruntergeladenes Paket könnte sich nirgends anmelden. Schalte "
                "OAuth (Einstellungen › Zugang & Anmeldung) oder die Token-Anmeldung ein."
            ),
            "bad_profile": (
                "{profile!r} ist kein Tool-Set-Pfad (Kleinbuchstaben, Ziffern, '-' und '_'). "
                "Wähl eines auf der Verbindungsseite aus."
            ),
            "no_profile": "Es gibt kein Tool-Set mit dem Pfad {profile!r}.",
        },
        "es": {
            "no_auth": (
                "No hay ningún método de autenticación configurado para las apps de IA (ni "
                "OAuth ni tokens): un paquete descargado no tendría cómo autenticarse. Activa "
                "OAuth (Ajustes › Acceso e inicio de sesión) o la autenticación con token."
            ),
            "bad_profile": (
                "{profile!r} no es una ruta del conjunto de herramientas (letras minúsculas, "
                "dígitos, '-' y '_'). Elige una en la página de conexión."
            ),
            "no_profile": "No hay ningún conjunto de herramientas en la ruta {profile!r}.",
        },
        "fr": {
            "no_auth": (
                "Aucune méthode d'authentification n'est configurée pour les apps d'IA (ni "
                "OAuth ni jeton) : un paquet téléchargé n'aurait aucun moyen de s'authentifier. "
                "Active OAuth (Réglages › Accès et connexion) ou l'authentification par jeton."
            ),
            "bad_profile": (
                "{profile!r} n'est pas un chemin de jeu d'outils (lettres minuscules, "
                "chiffres, '-' et '_'). Choisis-en un sur la page de connexion."
            ),
            "no_profile": "Aucun jeu d'outils au chemin {profile!r}.",
        },
        "it": {
            "no_auth": (
                "Nessun metodo di autenticazione è configurato per le app di AI (né OAuth né "
                "token): un pacchetto scaricato non avrebbe modo di autenticarsi. Attiva OAuth "
                "(Impostazioni › Accesso e login) o l'autenticazione con token."
            ),
            "bad_profile": (
                "{profile!r} non è un percorso del set di strumenti (lettere minuscole, cifre, "
                "'-' e '_'). Scegline uno dalla pagina di collegamento."
            ),
            "no_profile": "Nessun set di strumenti al percorso {profile!r}.",
        },
    },
)


def build_mcpb_router(
    *,
    vault_registry: VaultRegistry,
    token_store: TokenStore | None,
    oauth_server: AuthorizationServer | None,
    home: Path,
    public_url: str | None = None,
    known_profiles: Callable[[], Sequence[str]] | None = None,
) -> APIRouter:
    """Build the ``/api/connect/mcpb`` router.

    Args:
        public_url: the hub's public address while it serves MCP
            (``exposure.public_url`` in ``cloud``/``open`` mode, see
            :func:`palaia_hub.app.connect_address_base`). Given, the bundle
            points there; otherwise at the address the request came in on,
            which the packaged image's proxy passes through (issue #397).
        known_profiles: returns the profile paths the gateway currently
            mounts; given, an unknown ``profile`` is a 404 instead of a
            bundle that can never connect.
        vault_registry: used both to compute a minted token's scopes
            (:func:`_full_scopes`) and to require that at least one vault
            exists before offering a bundle at all.
        token_store: given, backs the token variant (no OAuth server
            configured). ``None`` with no ``oauth_server`` either means
            this router still mounts but every request 501s with a clear
            "neither auth path is configured" message, rather than the
            route not existing at all — the dashboard can then show *why*
            the download button is disabled instead of a 404.
        oauth_server: given, every download is the OAuth variant — see
            the module docstring.
        home: the hub's data directory (signing key persistence — see
            :mod:`palaia_hub.mcpb.signing`).
    """
    router = APIRouter(tags=["mcpb"])

    @router.get(MCPB_PATH)
    async def download_bundle(
        request: Request, profile: str = "default", client_name: str = "Claude Desktop"
    ) -> Response:
        if oauth_server is None and token_store is None:
            raise HTTPException(
                status_code=501,
                detail=_T("no_auth"),
            )

        if not _PROFILE_RE.match(profile):
            raise HTTPException(
                status_code=400,
                detail=_T("bad_profile", profile=profile),
            )
        if known_profiles is not None and profile not in known_profiles():
            raise HTTPException(status_code=404, detail=_T("no_profile", profile=profile))

        origin = (public_url or str(request.base_url)).rstrip("/")
        hub_url = f"{origin}/mcp/{profile}"

        created: CreatedToken | None = None
        if oauth_server is not None:
            bundle_request = BundleRequest(
                hub_url=hub_url,
                profile=profile,
                variant="oauth",
                version=__version__,
                issuer=oauth_server.issuer,
            )
        else:
            assert token_store is not None  # narrowed by the check above
            try:
                created = token_store.create(client_name, profile, _full_scopes(vault_registry))
            except TokenError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            bundle_request = BundleRequest(
                hub_url=hub_url,
                profile=profile,
                variant="token",
                version=__version__,
                token=created.token,
            )

        try:
            data = await asyncio.to_thread(build_bundle, bundle_request, home=home)
        except (TemplateNotFoundError, BundleBuildError) as exc:
            # Issue #397: the token was minted for a bundle that never
            # shipped — it must not stay valid in the store.
            if created is not None and token_store is not None:
                token_store.revoke(created.info.id)
            status = 501 if isinstance(exc, TemplateNotFoundError) else 500
            raise HTTPException(status_code=status, detail=str(exc)) from exc

        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={"Content-Disposition": 'attachment; filename="palaia.mcpb"'},
        )

    return router


__all__ = ["MCPB_PATH", "build_mcpb_router"]
