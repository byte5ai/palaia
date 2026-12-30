"""Issues #1350 and #1397: what the memory watch reads, and when it warns."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from palaia_hub.disk_space import low_below, read_disks
from palaia_hub.market.installed_store import InstalledAddonRecord, InstalledAddonStore
from palaia_hub.market.supervisor_client import SupervisorUnavailable
from palaia_hub.memory_use import MemoryWatch, read_meminfo, server_low_below
from palaia_hub.notifications.store import NotificationStore
from palaia_hub.supervisor.service import AddonMemory, MemoryReport

pytestmark = pytest.mark.anyio

GB = 1024**3


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class World:
    """A server, a supervisor and a clock."""

    def __init__(self, tmp_path: Path) -> None:
        self.now = 1_000_000.0
        self.available = 6 * GB
        self.used: dict[str, float] = {}
        self.limit = GB
        self.out: list[str] = []
        self.supervisor = True
        self.asked: list[int | None] = []
        installed = InstalledAddonStore(tmp_path / "installed.json")
        for key, name in (("phone", "Phone"), ("browser", "Browser")):
            installed.put(
                InstalledAddonRecord(
                    upstream_key=f"palaia-{key}",
                    entry_id=f"palaia.{key}",
                    name=name,
                    kind="container",
                    provenance="official",
                    installed_ref="i",
                    image="i",
                    container_name=None,
                    installed_at=0,
                    addon_key=key,
                )
            )
        self.notifications = NotificationStore(tmp_path / "n.sqlite3")
        self.watch = MemoryWatch(
            runtime=self,
            installed=installed,
            notifications=self.notifications,
            disks=lambda: [tmp_path],
            meminfo=lambda: (8 * GB, self.available),
            clock=lambda: self.now,
        )

    async def memory(self, *, since: int | None = None) -> MemoryReport | None:
        if not self.supervisor:
            raise SupervisorUnavailable("no socket")
        self.asked.append(since)
        out, self.out = self.out, []
        return MemoryReport(
            at=int(self.now),
            addons=[
                AddonMemory(key=key, used=int(share * self.limit), limit=self.limit)
                for key, share in self.used.items()
            ],
            out_of_memory=out,
        )

    async def after(self, seconds: float) -> list[str]:
        """The titles of what is new, oldest first."""
        before = {n.id for n in self.notifications.list()}
        self.now += seconds
        await self.watch.current()
        return [n.title for n in reversed(self.notifications.list()) if n.id not in before]

    def disk(self, monkeypatch: pytest.MonkeyPatch, total: int, free: float) -> None:
        usage = SimpleNamespace(total=total, used=0, free=int(free))
        monkeypatch.setattr("palaia_hub.disk_space.shutil.disk_usage", lambda _path: usage)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    made = World(tmp_path)
    yield made
    made.notifications.close()


async def test_it_reads_the_server_and_the_add_ons(world: World) -> None:
    world.used = {"phone": 0.5, "browser": 0.95, "gone": 0.1}
    use = await world.watch.current()
    assert use.server is not None
    assert (use.server.total, use.server.available, use.server.low) == (8 * GB, 6 * GB, False)
    # The largest first; one palaia has no record of is left out.
    assert [(a.upstream_key, a.high) for a in use.addons or []] == [
        ("palaia-browser", True),
        ("palaia-phone", False),
    ]
    found = world.watch.of("palaia-phone")
    assert found is not None and found.used == GB // 2
    assert world.watch.of("palaia-x") is None


async def test_a_short_peak_is_no_warning(world: World) -> None:
    world.used = {"phone": 0.95}
    assert await world.after(0) == []
    assert await world.after(30) == []
    world.used = {"phone": 0.5}
    assert await world.after(30) == []
    world.used = {"phone": 0.95}
    assert await world.after(30) == []


async def test_an_add_on_near_its_limit_is_said_once(world: World) -> None:
    world.used = {"phone": 0.95}
    await world.after(0)
    assert await world.after(60) == ["Phone is almost out of memory"]
    note = world.notifications.list()[0]
    assert "973 of the 1024 MB" in note.body and note.link == "/add-ons"
    assert await world.after(60) == []
    # Over and back: said again, but not within six hours.
    world.used = {"phone": 0.5}
    await world.after(60)
    world.used = {"phone": 0.95}
    await world.after(60)
    assert await world.after(60) == []
    assert await world.after(6 * 3600) == ["Phone is almost out of memory"]


async def test_hovering_at_the_limit_is_one_warning(world: World) -> None:
    world.used = {"phone": 0.95}
    await world.after(0)
    await world.after(60)
    for _ in range(3):
        world.used = {"phone": 0.85}
        assert await world.after(4 * 3600) == []
        world.used = {"phone": 0.95}
        assert await world.after(60) == []
        assert await world.after(60) == []


async def test_running_out_is_said_at_once_and_shown_for_a_day(world: World) -> None:
    world.used = {"phone": 0.5}
    await world.after(0)
    world.out = ["phone"]
    assert await world.after(30) == ["Phone ran out of memory"]
    # Each reading asks for what happened since the one before.
    assert world.asked == [None, 1_000_000]
    world.out = ["phone"]
    assert await world.after(30) == []
    found = world.watch.of("palaia-phone")
    assert found is not None and found.ran_out_at == world.now
    await world.after(24 * 3600)
    found = world.watch.of("palaia-phone")
    assert found is not None and found.ran_out_at is None


async def test_with_another_limit_it_no_longer_counts_as_run_out(world: World) -> None:
    world.used = {"phone": 0.5}
    world.out = ["phone"]
    await world.after(0)
    world.limit = 2 * GB
    await world.after(30)
    found = world.watch.of("palaia-phone")
    assert found is not None and found.ran_out_at is None


async def test_a_full_server_is_said_with_the_largest_add_on(world: World) -> None:
    world.used = {"phone": 0.5, "browser": 0.7}
    world.available = GB // 2
    await world.after(0)
    assert await world.after(60) == ["The server has hardly any free memory"]
    assert "Browser uses the most: 717 MB" in world.notifications.list()[0].body


async def test_low_stays_until_there_is_clearly_more(world: World) -> None:
    async def low() -> bool:
        await world.after(30)
        use = await world.watch.current()
        assert use.server is not None
        return use.server.low

    bound = server_low_below(8 * GB)
    for share, expected in ((1.1, False), (0.9, True), (1.1, True), (1.6, False), (1.1, False)):
        world.available = int(bound * share)
        assert await low() is expected


async def test_without_a_supervisor_the_server_is_still_watched(world: World) -> None:
    world.supervisor = False
    world.available = GB // 2
    use = await world.watch.current()
    assert use.addons is None and use.server is not None and use.server.low
    assert await world.after(60) == ["The server has hardly any free memory"]


def test_low_is_a_tenth_within_bounds() -> None:
    assert server_low_below(1 * GB) == GB // 4
    assert server_low_below(4 * GB) == int(0.4 * GB)
    assert server_low_below(64 * GB) == GB


def test_meminfo_is_read_in_bytes(tmp_path: Path) -> None:
    file = tmp_path / "meminfo"
    file.write_text("MemTotal: 2000 kB\nMemFree: 5 kB\nMemAvailable: 1000 kB\n")
    assert read_meminfo(file) == (2000 * 1024, 1000 * 1024)
    file.write_text("MemTotal: 2000 kB\n")
    assert read_meminfo(file) is None
    assert read_meminfo(tmp_path / "none") is None


async def test_a_full_disk_is_said_once(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """#1397: before nothing can be saved, not after."""
    world.disk(monkeypatch, 40 * GB, 5 * GB)
    assert await world.after(0) == []
    world.disk(monkeypatch, 40 * GB, 3 * GB)
    await world.after(60)
    use = await world.watch.current()
    assert use.disk is not None
    assert (use.disk.total, use.disk.free, use.disk.low) == (40 * GB, 3 * GB, True)
    assert await world.after(60) == ["The server has hardly any free disk space"]
    assert "3072 MB of 40 GB are free" in world.notifications.list()[0].body
    assert await world.after(60) == []


def test_little_disk_space_is_a_tenth_within_bounds() -> None:
    assert low_below(4 * GB) == GB
    assert low_below(16 * GB) == 2 * GB
    assert low_below(40 * GB) == 4 * GB
    assert low_below(2000 * GB) == 10 * GB


def test_each_disk_is_read_once_and_a_missing_folder_is_left_out(tmp_path: Path) -> None:
    disks = read_disks([tmp_path / "gone", tmp_path, tmp_path])
    assert [disk.path for disk in disks] == [tmp_path]
    assert 0 < disks[0].free <= disks[0].total
