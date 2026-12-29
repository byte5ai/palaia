"""What an installed add-on uses of its memory limit (issue #1350)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class AddonMemoryOut(BaseModel):
    """What one running add-on uses, in bytes."""

    model_config = ConfigDict(extra="forbid")

    used: int
    limit: int
    #: Whether it is close to its limit.
    high: bool
    #: When palaia last saw the kernel end a part of it for lack of memory
    #: (Unix seconds); ``None``: not since palaia started.
    ran_out_at: float | None = None


__all__ = ["AddonMemoryOut"]
