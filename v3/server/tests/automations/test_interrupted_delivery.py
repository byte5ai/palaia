"""rc24 review, M1 and M10: the hub stops after an automation's action went
through and before its outbox noted that. The outbox sends the delivery again
after the restart, and whatever palaia itself receives takes it once: also
when the message was read, the notification trimmed, the stash entry consumed
or the capture filed in between, and however long the hub was off."""

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.automations.dispatcher import AutomationDispatcher
from palaia_hub.automations.models import (
    Action,
    MemoryWriteAction,
    MessengerAction,
    NotificationAction,
    StashSetAction,
)
from palaia_hub.automations.outbox import AutomationOutbox
from palaia_hub.automations.store import AutomationStore
from palaia_hub.directory.service import DirectoryService
from palaia_hub.directory.store import DirectoryStore
from palaia_hub.events.schema import Envelope
from palaia_hub.messenger.service import MessengerService
from palaia_hub.messenger.store import MessengerStore
from palaia_hub.notifications.store import NotificationStore
from palaia_hub.stash.service import StashService
from palaia_hub.stash.store import StashStore
from palaia_hub.vault import EventBus, VaultRegistry

pytestmark = pytest.mark.anyio

DAY = 24 * 3600.0


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


class Hub:
    """The automations and their receivers on files, so it can stop and start."""

    def __init__(self, home: Path, **receivers: Any) -> None:
        self.home = home
        self.receivers = receivers
        self.rules = AutomationStore(home / "automations")
        self.outbox = AutomationOutbox(home / "outbox.sqlite3")

    def _dispatcher(self) -> AutomationDispatcher:
        return AutomationDispatcher(self.rules, self.outbox, **self.receivers)

    async def stopped_after(self, action: Action) -> None:
        """Queue one event for ``action``; the hub stops right after it acted."""
        self.rules.create(name="rule", trigger_event="inbox.captured", action=action)
        dispatcher = self._dispatcher()
        dispatcher.on_event(Envelope(event="inbox.captured", data={"t": "Hi"}, origin="test"))

        def stop(row_id: int) -> None:
            raise asyncio.CancelledError

        self.outbox.mark_delivered = stop  # type: ignore[method-assign]
        with pytest.raises(asyncio.CancelledError):
            await dispatcher.deliver_due()
        self.outbox.close()

    async def restarted(self) -> None:
        """Start again and let the worker finish what is pending."""
        self.outbox = AutomationOutbox(self.home / "outbox.sqlite3")
        await self.work_until(lambda: self.outbox.count_pending() == 0)
        assert [row.status for row in self.outbox.all_rows()] == ["delivered"]

    async def work_until(self, done: Callable[[], bool]) -> None:
        worker = asyncio.create_task(self._dispatcher().run_forever(poll_seconds=0.01))
        try:
            for _ in range(500):
                if done():
                    return
                await asyncio.sleep(0.01)
            raise AssertionError(f"never settled: {self.outbox.all_rows()}")
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker


class Mail:
    """A real messenger with real recipients."""

    def __init__(self, home: Path) -> None:
        self.clock = Clock()
        self.directory = DirectoryService(DirectoryStore(home / "directory.db", clock=self.clock))
        self.store = MessengerStore(home / "messenger.db", clock=self.clock)
        self.sent: list[str] = []
        self.service = MessengerService(
            self.store,
            self.directory,
            publish=lambda name, data: (
                self.sent.append(data["id"]) if name == "message.sent" else None
            ),
        )


async def test_an_interrupted_message_is_delivered_once(tmp_path: Path) -> None:
    mail = Mail(tmp_path)
    ada = await mail.directory.register(scope="ops")
    hub = Hub(tmp_path, messenger=mail.service)
    await hub.stopped_after(MessengerAction(to=ada.session.handle))
    await hub.restarted()
    checked = await mail.service.check(ada.session.handle, ada.session_secret)
    assert len(checked.envelopes) == 1
    assert len(mail.sent) == 1


async def test_a_message_read_and_expired_since_is_not_sent_again(tmp_path: Path) -> None:
    """The receipt holds after the message itself is gone, and after its
    recipient is: the delivery log still says delivered, not failed."""
    mail = Mail(tmp_path)
    ada = await mail.directory.register(scope="ops")
    hub = Hub(tmp_path, messenger=mail.service)
    await hub.stopped_after(MessengerAction(to=ada.session.handle))
    checked = await mail.service.check(ada.session.handle, ada.session_secret)
    await mail.service.ack(ada.session.handle, ada.session_secret, checked.envelopes[0].id)
    mail.clock.now += 40 * DAY
    await hub.restarted()
    assert len(mail.sent) == 1
    assert mail.store.flows()[0] == []


async def test_an_interrupted_broadcast_reaches_everybody_once(tmp_path: Path) -> None:
    """All copies or none: also nobody who joined since gets one."""
    mail = Mail(tmp_path)
    for scope in ("ada", "bob"):
        await mail.directory.register(scope=scope)
    hub = Hub(tmp_path, messenger=mail.service)
    await hub.stopped_after(MessengerAction(to="*", message_type="broadcast"))
    await mail.directory.register(scope="late")
    await hub.restarted()
    assert len(mail.store.flows()[0]) == 2


async def test_a_message_that_was_not_stored_leaves_no_receipt(tmp_path: Path) -> None:
    """The receipt and the envelopes are one transaction: a write that fails
    leaves neither, so the next attempt delivers."""
    mail = Mail(tmp_path)
    ada = await mail.directory.register(scope="ops")
    hub = Hub(tmp_path, messenger=mail.service)
    hub.rules.create(
        name="rule",
        trigger_event="inbox.captured",
        action=MessengerAction(to=ada.session.handle),
    )
    with contextlib.closing(sqlite3.connect(tmp_path / "messenger.db")) as other:
        other.execute(
            "CREATE TRIGGER full BEFORE INSERT ON messenger_envelopes "
            "BEGIN SELECT RAISE(ABORT, 'disk full'); END"
        )
        other.commit()
        dispatcher = hub._dispatcher()
        dispatcher.on_event(Envelope(event="inbox.captured", data={}, origin="test"))
        await dispatcher.deliver_due()
        other.execute("DROP TRIGGER full")
        other.commit()
    [row] = hub.outbox.all_rows()
    assert row.status == "pending" and row.attempts == 1
    # Another write commits on the same connection in between.
    await mail.service.send_as_owner(
        message_type="inform", to=ada.session.handle, subject="another"
    )
    hub.outbox._conn.execute("UPDATE deliveries SET next_attempt_at = 0")
    await hub.work_until(lambda: hub.outbox.count_pending() == 0)
    checked = await mail.service.check(ada.session.handle, ada.session_secret)
    assert len(checked.envelopes) == 2


async def test_an_interrupted_notification_is_posted_once(tmp_path: Path) -> None:
    notifications = NotificationStore(tmp_path / "notifications.sqlite3")
    hub = Hub(tmp_path, notification_store=notifications)
    await hub.stopped_after(NotificationAction(title_template="{{data.t}}"))
    notifications.mark_all_read()
    await hub.restarted()
    assert [(n.title, n.read) for n in notifications.list()] == [("Hi", True)]


async def test_an_interrupted_stash_write_does_not_undo_what_came_after(tmp_path: Path) -> None:
    """An agent took the entry and deleted it: it must not come back."""
    events: list[str] = []
    store = StashStore(tmp_path / "stash.db")
    stash = StashService(store, publish=lambda name, data: events.append(name))
    hub = Hub(tmp_path, stash_service=stash)
    await hub.stopped_after(StashSetAction(namespace="q", key_template="job", value_template="1"))
    assert (await stash.get("q", "job")).found
    await stash.delete("q", "job")
    await hub.restarted()
    assert not (await stash.get("q", "job")).found
    assert events.count("stash.set") == 1


@pytest.mark.parametrize("committed", [True, False])
async def test_an_interrupted_capture_filed_since_is_not_captured_again(
    tmp_path: Path, committed: bool
) -> None:
    """The inbox recognises an identical capture only while it is there; the
    curator files it and deletes it. Also when the stop came between writing
    the note and committing it."""
    registry = VaultRegistry(tmp_path / "home", bus=EventBus())
    engine = await registry.create("work", tmp_path / "vaults/work")
    hub = Hub(tmp_path, vault_registry=registry)
    if not committed:
        engine.git.commit_paths = lambda *a, **k: None  # type: ignore[method-assign]
    await hub.stopped_after(
        MemoryWriteAction(
            vault="work",
            what_it_concerns_template="{{data.t}}",
            why_keep_template="kept",
            content_template="text",
        )
    )
    if not committed:
        del engine.git.commit_paths  # type: ignore[method-assign]
    [capture] = [path for path in engine.catalog if path.startswith("inbox/")]
    if committed:
        await engine.delete_note(capture)
    else:
        # Edited, so its content no longer matches the delivery's.
        note = await engine.read_note(capture)
        await engine.edit_note(capture, body="edited", expected_checksum=note.checksum)
    await hub.restarted()
    left = [path for path in engine.catalog if path.startswith("inbox/")]
    assert left == ([] if committed else [capture])


async def test_receipts_go_only_once_their_delivery_cannot_be_sent_again(tmp_path: Path) -> None:
    """M10: age alone does not end a receipt. The outbox keeps an open row
    however long the hub is off; the resolved ones' receipts are cleaned up."""
    notifications = NotificationStore(tmp_path / "notifications.sqlite3")
    hub = Hub(tmp_path, notification_store=notifications)
    await hub.stopped_after(NotificationAction(title_template="{{data.t}}"))
    notifications._conn.execute("UPDATE taken_deliveries SET at = 0")
    notifications._conn.commit()

    def receipts() -> int:
        (count,) = notifications._conn.execute("SELECT COUNT(*) FROM taken_deliveries").fetchone()
        return int(count)

    await hub.restarted()
    assert len(notifications.list()) == 1
    assert receipts() == 1
    # The next start cleans up: nothing can send this delivery any more.
    await hub.work_until(lambda: receipts() == 0)
