/**
 * After an update the open tab still runs the old dashboard against the new
 * hub, and what the two expect of each other may differ: a sign-in to an
 * outside service started that way never finished. So the shell asks for the
 * hub's version whenever the live connection opens (again), says when it is
 * another one, and loads the new dashboard with the next change of page.
 */
import { useEffect, useRef, useState } from "react";

import { __version__ } from "../version";
import { api } from "./api/client";
import type { ConnectionState } from "./events";

const RELOADED_KEY = "palaia.reloaded_for_version";

/** The version the hub runs when it is not this dashboard's, else `null`. */
export function useOtherHubVersion(connection: ConnectionState): string | null {
  const [other, setOther] = useState<string | null>(null);
  useEffect(() => {
    if (connection !== "open") return;
    let cancelled = false;
    api
      .info()
      .then((info) => {
        if (cancelled) return;
        const version = typeof info.version === "string" ? info.version : __version__;
        setOther(version !== __version__ ? version : null);
      })
      .catch(() => {
        // No answer says nothing about the version; the next connection asks.
      });
    return () => {
      cancelled = true;
    };
  }, [connection]);
  return other;
}

/** Load the new dashboard when the page changes: nothing typed is lost that
 * the change of page would have kept. Once per version, so a cached old
 * dashboard cannot make every click a reload. */
export function useReloadOnNavigation(
  otherVersion: string | null,
  pathname: string,
  reload: () => void = () => window.location.reload(),
): void {
  const shown = useRef(pathname);
  useEffect(() => {
    if (shown.current === pathname) return;
    shown.current = pathname;
    if (otherVersion === null) return;
    try {
      if (window.sessionStorage.getItem(RELOADED_KEY) === otherVersion) return;
      window.sessionStorage.setItem(RELOADED_KEY, otherVersion);
    } catch {
      return; // Nothing to remember it in: the banner's button is the way.
    }
    reload();
  }, [otherVersion, pathname, reload]);
}
