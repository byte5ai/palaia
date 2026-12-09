"""The add-on supervisor (ADR-008): the only palaia component with Docker access.

It runs as its own container from the hub's image (``palaia supervisor``),
holds the docker socket, and serves an add-on-level API to the hub over a
unix socket in a shared volume. See :mod:`.policy` for the rules it
enforces and :mod:`.server` for how it runs.
"""

from .policy import AddonSpec, PolicyError
from .service import AddonStatus, AddonSupervisor, SupervisorInfo

__all__ = ["AddonSpec", "AddonStatus", "AddonSupervisor", "PolicyError", "SupervisorInfo"]
