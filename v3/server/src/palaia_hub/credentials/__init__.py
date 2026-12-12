"""Credentials and the credential gateway (SPEC-705).

A user enters an API credential once, in the dashboard; every agent they
allow can then call that API, and none of them ever holds the credential:
palaia puts it into each request on the way out ("use, never reveal").

* :mod:`.models` — a credential's shape (binding, env, rules, grants).
* :mod:`.presets` — bearer, custom header, Higgsfield; the placeholders.
* :mod:`.store` — shapes, journal and daily counters beside the secret store.
* :mod:`.engine` — the gateway's seven steps.
* :mod:`.service` — the pieces together, with the backup-password gate.
* :mod:`.api` — ``/api/credentials`` for the dashboard.
* :mod:`.http` — ``/gateway/v1/config`` and ``/gateway/v1/forward`` for devices.
* :mod:`.tools` — ``palaia_credentials_list`` and ``palaia_api_request``.

The protocol is in ``v3/docs/credential-gateway.md``.
"""

from .devices import DeviceDirectory, DeviceRef, HubDevices
from .engine import Caller, GatewayEngine, Refusal, TestSeam
from .models import Credential
from .service import CredentialService
from .store import CredentialError, CredentialStore

__all__ = [
    "Caller",
    "Credential",
    "CredentialError",
    "CredentialService",
    "CredentialStore",
    "DeviceDirectory",
    "DeviceRef",
    "GatewayEngine",
    "HubDevices",
    "Refusal",
    "TestSeam",
]
