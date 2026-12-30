/**
 * SPEC-307's notification center: a 36 px bell with an unread count, backed
 * by `/api/notifications`. It polls for the count; the list loads when the
 * panel opens. The panel is positioned against the viewport, so it is never
 * clipped by the sidebar it sits in.
 */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";

import { Button } from "../components/Button";
import { ErrorState, InlineEmpty } from "../components/EmptyState";
import type { NotificationRecord } from "../lib/api/client";
import { api, ApiError } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { timeAgo } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { BellIcon } from "./icons";
import { shellMessages } from "./Shell.messages";

const POLL_INTERVAL_MS = 20_000;
const PANEL_GAP = 8;
const EDGE = 16;
const PANEL_WIDTH = 360;

export function NotificationBell() {
  const t = useMessages(shellMessages);
  const locale = useLocale();
  const navigate = useNavigate();
  const [available, setAvailable] = useState(true);
  const [unreadCount, setUnreadCount] = useState(0);
  const [open, setOpen] = useState(false);
  const [entries, setEntries] = useState<NotificationRecord[] | null>(null);
  // Issue 1376: a list that did not load is an error, never "no notifications".
  const [loadError, setLoadError] = useState<string | null>(null);
  const [position, setPosition] = useState<{ top: number; left: number }>({ top: 0, left: 0 });
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  function refreshUnreadCount() {
    api
      .unreadNotificationCount()
      .then((result) => {
        setUnreadCount(result.count);
        setAvailable(true);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) setAvailable(false);
      });
  }

  useEffect(() => {
    refreshUnreadCount();
    const interval = window.setInterval(refreshUnreadCount, POLL_INTERVAL_MS);
    return () => window.clearInterval(interval);
  }, []);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (panelRef.current?.contains(target) || buttonRef.current?.contains(target)) return;
      setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        buttonRef.current?.focus();
      }
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  function loadEntries() {
    setLoadError(null);
    api
      .listNotifications()
      .then(setEntries)
      .catch((err) => {
        setEntries(null);
        setLoadError(describeApiError(err));
      });
  }

  function toggleOpen() {
    const next = !open;
    if (next && buttonRef.current) {
      const rect = buttonRef.current.getBoundingClientRect();
      const width = Math.min(PANEL_WIDTH, window.innerWidth - 2 * EDGE);
      const left = Math.max(EDGE, Math.min(rect.left, window.innerWidth - width - EDGE));
      setPosition({ top: rect.bottom + PANEL_GAP, left });
    }
    setOpen(next);
    if (next) loadEntries();
  }

  // Issue 376: a refused write (a rotated sign-in cookie, a hub that went
  // away) used to be an unhandled rejection — the click did nothing.
  const [actionError, setActionError] = useState<string | null>(null);

  async function markRead(id: number) {
    setActionError(null);
    try {
      await api.markNotificationRead(id);
    } catch (err) {
      setActionError(describeApiError(err));
      return;
    }
    setEntries((prev) => prev?.map((n) => (n.id === id ? { ...n, read: true } : n)) ?? prev);
    refreshUnreadCount();
  }

  /** An entry about a page leads there; every one counts as read then. */
  function openEntry(entry: NotificationRecord) {
    void markRead(entry.id);
    if (!entry.link) return;
    setOpen(false);
    navigate(entry.link);
  }

  async function markAllRead() {
    setActionError(null);
    try {
      await api.markAllNotificationsRead();
    } catch (err) {
      setActionError(describeApiError(err));
      return;
    }
    setEntries((prev) => prev?.map((n) => ({ ...n, read: true })) ?? prev);
    setUnreadCount(0);
  }

  if (!available) return null;

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="iconbtn"
        onClick={toggleOpen}
        aria-expanded={open}
        aria-haspopup="dialog"
        title={t.notifications}
        aria-label={unreadCount > 0 ? t.notificationsUnread(unreadCount) : t.notifications}
      >
        <BellIcon className="icon" />
        {unreadCount > 0 ? (
          <span className="iconbtn__badge" aria-hidden="true">
            {unreadCount > 9 ? "9+" : unreadCount}
          </span>
        ) : null}
      </button>
      {open
        ? createPortal(
            <div
              ref={panelRef}
              className="popover"
              role="dialog"
              aria-label={t.notifications}
              style={{ top: position.top, left: position.left }}
            >
              <div className="popover__head">
                <span className="popover__title">{t.notifications}</span>
                {entries && entries.some((n) => !n.read) ? (
                  <Button variant="plain" size="sm" onClick={markAllRead}>
                    {t.markAllRead}
                  </Button>
                ) : null}
              </div>
              <div className="popover__body">
                {actionError ? (
                  <p className="field__error popover__note">
                    {actionError}
                  </p>
                ) : null}
                {loadError ? (
                  <div className="popover__note">
                    <ErrorState
                      title={t.notificationsFailed}
                      details={loadError}
                      onRetry={loadEntries}
                    />
                  </div>
                ) : entries === null ? (
                  <InlineEmpty>{t.loading}</InlineEmpty>
                ) : entries.length === 0 ? (
                  <InlineEmpty>{t.noNotifications}</InlineEmpty>
                ) : (
                  entries.map((entry) => (
                    <button
                      key={entry.id}
                      type="button"
                      className="listrow"
                      onClick={() => openEntry(entry)}
                      title={entry.read || entry.link ? undefined : t.markAsRead}
                    >
                      {entry.read ? null : <span className="dot dot--info" aria-label={t.unread} />}
                      <span className="listrow__main">
                        <span className="listrow__title">{entry.title}</span>
                        {entry.body ? <span className="listrow__desc">{entry.body}</span> : null}
                        <span className="listrow__meta" title={entry.created_at}>
                          {timeAgo(entry.created_at, undefined, locale)}
                        </span>
                      </span>
                    </button>
                  ))
                )}
              </div>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}
