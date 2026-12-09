import { useCallback, useEffect, useState } from "react";

import type { AiToolsView } from "../../lib/api/client";
import { api } from "../../lib/api/client";

/** How often the list is read again while a tool's restriction check runs. */
export const CHECKING_POLL_MS = 4_000;

/**
 * The AI tools on the palaia server, as the hub's helper reports them
 * (SPEC-701). `view` is `undefined` while the first answer is on its way
 * and `null` when there was none. While any tool is being checked, the
 * list is read again every few seconds until the check has a verdict.
 */
export function useAiTools() {
  const [view, setView] = useState<AiToolsView | null | undefined>(undefined);
  const [error, setError] = useState<unknown>(null);
  const [checking, setChecking] = useState(false);

  const reload = useCallback(async (): Promise<AiToolsView | null> => {
    try {
      const next = await api.aiTools();
      setView(next);
      setError(null);
      return next;
    } catch (err) {
      setError(err);
      setView((current) => (current === undefined ? null : current));
      return null;
    }
  }, []);

  /** "Check again": detect anew, past the helper's cache. */
  const checkAgain = useCallback(async () => {
    setChecking(true);
    try {
      setView(await api.refreshAiTools());
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .aiTools()
      .then((first) => {
        if (!cancelled) setView(first);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err);
        setView(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const pending = view?.tools.some((tool) => tool.state === "checking") ?? false;
  useEffect(() => {
    if (!pending) return;
    const id = window.setInterval(() => void reload(), CHECKING_POLL_MS);
    return () => window.clearInterval(id);
  }, [pending, reload]);

  return { view, error, reload, checkAgain, checking };
}

export type AiToolsState = ReturnType<typeof useAiTools>;
