"""Open-mode hardening checklist (SPEC-205 deliverable #4).

MASTERPLAN §5.5: 'open' mode is the one where the operator "consciously
wants the dashboard itself on the internet" — its auth table entry reads
"Mandatory + hardening checklist". Each item below is either checked for
real against the running hub's own config/state (``auto=True``) or stated
honestly as something only the operator can confirm (``auto=False``,
``passed=None``) — this module never marks an item green it did not
actually check, matching the wizard's public-URL self-test's own "no fake
green" rule.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import HubConfig
from ..i18n import define_messages
from .selftest import SelfTestResult

_T = define_messages(
    "modes.hardening",
    {
        "en": {
            "auth_title": "Authentication is required",
            "auth_detail": "Every MCP client must present a bearer token or an OAuth access token.",
            "rate_title": "Auth endpoints are rate-limited",
            "rate_detail": "Sign-in, token, and client-registration endpoints throttle "
            "repeated attempts.",
            "tls_title": "The public URL serves valid TLS",
            "tls_unchecked": "Run the self-test below to confirm — not checked yet.",
            "tls_checked": "Last self-test against {url}: {result}",
            "tls_ok": "reachable over a valid TLS handshake.",
            "tls_bad": "not reachable ({error})",
            "owner_title": "The owner account has its own password",
            "owner_manual": "Confirm you have run `palaia oauth set-password` yourself "
            "and are not relying on a default credential.",
            "owner_auto": "A local owner account is configured.",
            "exposed_title": "You understand the admin dashboard itself is now public",
            "exposed_detail": "'open' mode puts vault contents, tokens, and hooks "
            "management on the public internet, not just the memory endpoints. Only "
            "pick this mode if you mean it — 'cloud' mode gives "
            "claude.ai/ChatGPT/phone access while keeping the dashboard on your "
            "VPN/tailnet.",
        },
        "de": {
            "auth_title": "Anmeldung ist Pflicht",
            "auth_detail": "Jeder MCP-Client muss ein Bearer-Token oder ein "
            "OAuth-Zugriffstoken vorlegen.",
            "rate_title": "Anmelde-Endpunkte sind ratenbegrenzt",
            "rate_detail": "Endpunkte für Anmeldung, Token und Client-Registrierung "
            "bremsen wiederholte Versuche.",
            "tls_title": "Die öffentliche URL liefert gültiges TLS",
            "tls_unchecked": "Führ unten den Selbsttest aus, um das zu bestätigen — "
            "noch nicht geprüft.",
            "tls_checked": "Letzter Selbsttest gegen {url}: {result}",
            "tls_ok": "erreichbar über einen gültigen TLS-Handshake.",
            "tls_bad": "nicht erreichbar ({error})",
            "owner_title": "Das Inhaber-Konto hat ein eigenes Passwort",
            "owner_manual": "Bestätige, dass du `palaia oauth set-password` selbst "
            "ausgeführt hast und dich nicht auf Standard-Zugangsdaten verlässt.",
            "owner_auto": "Ein lokales Inhaber-Konto ist eingerichtet.",
            "exposed_title": "Du weißt, dass das Admin-Dashboard selbst jetzt öffentlich ist",
            "exposed_detail": "Der Modus „open“ stellt Gedächtnis-Inhalte, Tokens und "
            "die Hook-Verwaltung ins öffentliche Internet, nicht nur die "
            "Gedächtnis-Endpunkte. Wähl diesen Modus nur, wenn du es wirklich willst — "
            "der Modus „cloud“ gibt dir Zugriff über claude.ai, ChatGPT und das Handy "
            "und lässt das Dashboard in deinem VPN/Tailnet.",
        },
        "es": {
            "auth_title": "Se exige autenticación",
            "auth_detail": "Cada cliente MCP debe presentar un token bearer o un token "
            "de acceso OAuth.",
            "rate_title": "Los endpoints de autenticación tienen límite de frecuencia",
            "rate_detail": "Los endpoints de inicio de sesión, de tokens y de registro "
            "de clientes frenan los intentos repetidos.",
            "tls_title": "La URL pública sirve TLS válido",
            "tls_unchecked": "Ejecuta la autoprueba de abajo para confirmarlo — aún no "
            "se ha comprobado.",
            "tls_checked": "Última autoprueba contra {url}: {result}",
            "tls_ok": "accesible con un handshake TLS válido.",
            "tls_bad": "no accesible ({error})",
            "owner_title": "La cuenta del propietario tiene su propia contraseña",
            "owner_manual": "Confirma que has ejecutado `palaia oauth set-password` tú "
            "mismo y que no dependes de una credencial por defecto.",
            "owner_auto": "Hay una cuenta de propietario local configurada.",
            "exposed_title": "Entiendes que el propio panel de administración ahora es público",
            "exposed_detail": "El modo Público pone el contenido de las memorias, los "
            "tokens y la gestión de hooks en internet, no solo los endpoints de la "
            "memoria. Elige este modo solo si lo quieres de verdad — el modo Nube "
            "da acceso desde claude.ai, ChatGPT y el móvil y mantiene el panel en tu "
            "VPN/tailnet.",
        },
        "fr": {
            "auth_title": "L'authentification est obligatoire",
            "auth_detail": "Chaque client MCP doit présenter un jeton bearer ou un "
            "jeton d'accès OAuth.",
            "rate_title": "Les points d'accès d'authentification sont limités en débit",
            "rate_detail": "Les points d'accès de connexion, de jeton et "
            "d'enregistrement de client freinent les tentatives répétées.",
            "tls_title": "L'URL publique sert un TLS valide",
            "tls_unchecked": "Lance l'autotest ci-dessous pour le confirmer — pas encore vérifié.",
            "tls_checked": "Dernier autotest sur {url} : {result}",
            "tls_ok": "joignable avec une négociation TLS valide.",
            "tls_bad": "injoignable ({error})",
            "owner_title": "Le compte propriétaire a son propre mot de passe",
            "owner_manual": "Confirme que tu as exécuté `palaia oauth set-password` "
            "toi-même et que tu ne dépends pas d'un identifiant par défaut.",
            "owner_auto": "Un compte propriétaire local est configuré.",
            "exposed_title": "Tu sais que le tableau de bord d'administration lui-même "
            "est désormais public",
            "exposed_detail": "Le mode « open » met le contenu des mémoires, les "
            "jetons et la gestion des hooks sur Internet, pas seulement les points "
            "d'accès de la mémoire. Ne choisis ce mode que si tu le veux vraiment — le "
            "mode « cloud » donne accès depuis claude.ai, ChatGPT et le téléphone tout "
            "en gardant le tableau de bord dans ton VPN/tailnet.",
        },
        "it": {
            "auth_title": "L'autenticazione è obbligatoria",
            "auth_detail": "Ogni client MCP deve presentare un token bearer o un token "
            "di accesso OAuth.",
            "rate_title": "Gli endpoint di autenticazione hanno un limite di frequenza",
            "rate_detail": "Gli endpoint di accesso, di token e di registrazione dei "
            "client rallentano i tentativi ripetuti.",
            "tls_title": "L'URL pubblico serve TLS valido",
            "tls_unchecked": "Esegui l'autotest qui sotto per confermarlo — non ancora verificato.",
            "tls_checked": "Ultimo autotest su {url}: {result}",
            "tls_ok": "raggiungibile con un handshake TLS valido.",
            "tls_bad": "non raggiungibile ({error})",
            "owner_title": "L'account del proprietario ha una password propria",
            "owner_manual": "Conferma di aver eseguito tu stesso `palaia oauth "
            "set-password` e di non fare affidamento su credenziali predefinite.",
            "owner_auto": "È configurato un account locale del proprietario.",
            "exposed_title": "Sai che la dashboard di amministrazione stessa ora è pubblica",
            "exposed_detail": "La modalità «open» mette contenuti delle memorie, token "
            "e gestione degli hook su internet, non solo gli endpoint della memoria. "
            "Scegli questa modalità solo se lo vuoi davvero — la modalità «cloud» dà "
            "accesso da claude.ai, ChatGPT e dal telefono e tiene la dashboard nella "
            "tua VPN/tailnet.",
        },
    },
)


@dataclass(frozen=True, slots=True)
class ChecklistItem:
    id: str
    title: str
    detail: str
    #: True: the hub checked this itself, ``passed`` is authoritative.
    #: False: the hub cannot check this — the operator must confirm it
    #: manually, and ``passed`` is always ``None``.
    auto: bool
    passed: bool | None


def build_checklist(
    config: HubConfig,
    *,
    rate_limiting_active: bool,
    last_self_test: SelfTestResult | None = None,
    owner_account_configured: bool | None = None,
) -> list[ChecklistItem]:
    """Build the checklist for ``config``'s current/candidate mode.

    Args:
        rate_limiting_active: whether the rate-limit middleware is actually
            mounted on the running app (:mod:`palaia_hub.modes.rate_limit`)
            — always true for a hub built in cloud/open, so this is really
            "did the caller pass the live app's own answer", not a config
            re-derivation.
        last_self_test: the most recent public-URL self-test result, if the
            wizard has run one this session. ``None`` renders as "not run
            yet" rather than as a failure.
        owner_account_configured: whether a local owner account exists
            (``palaia oauth set-password``) — the caller looks this up
            against the OAuth store, since this module has no store access
            of its own. ``None`` when the caller cannot check (no OAuth
            store mounted), rendered as manual.
    """
    items: list[ChecklistItem] = []

    items.append(
        ChecklistItem(
            id="auth_mandatory",
            title=_T("auth_title"),
            detail=_T("auth_detail"),
            auto=True,
            passed=config.auth_enabled or config.oauth.enabled,
        )
    )
    items.append(
        ChecklistItem(
            id="rate_limited",
            title=_T("rate_title"),
            detail=_T("rate_detail"),
            auto=True,
            passed=rate_limiting_active,
        )
    )

    if last_self_test is None:
        items.append(
            ChecklistItem(
                id="tls",
                title=_T("tls_title"),
                detail=_T("tls_unchecked"),
                auto=False,
                passed=None,
            )
        )
    else:
        items.append(
            ChecklistItem(
                id="tls",
                title=_T("tls_title"),
                detail=_T(
                    "tls_checked",
                    url=last_self_test.checked_url,
                    result=(
                        _T("tls_ok")
                        if last_self_test.reachable
                        else _T("tls_bad", error=last_self_test.error)
                    ),
                ),
                auto=True,
                passed=last_self_test.reachable,
            )
        )

    if owner_account_configured is None:
        items.append(
            ChecklistItem(
                id="owner_account",
                title=_T("owner_title"),
                detail=_T("owner_manual"),
                auto=False,
                passed=None,
            )
        )
    else:
        items.append(
            ChecklistItem(
                id="owner_account",
                title=_T("owner_title"),
                detail=_T("owner_auto"),
                auto=True,
                passed=owner_account_configured,
            )
        )

    items.append(
        ChecklistItem(
            id="dashboard_exposure_acknowledged",
            title=_T("exposed_title"),
            detail=_T("exposed_detail"),
            auto=False,
            passed=None,
        )
    )
    return items


__all__ = ["ChecklistItem", "build_checklist"]
