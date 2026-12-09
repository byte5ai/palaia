import { useCallback, useEffect, useState } from "react";

import type { ModelView } from "../../lib/api/client";
import { api } from "../../lib/api/client";

/** `/api/model`: `undefined` while loading, the error when it failed. */
export function useModel() {
  const [model, setModel] = useState<ModelView | undefined>(undefined);
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(async () => {
    setError(null);
    try {
      setModel(await api.model());
    } catch (err) {
      setError(err);
    }
  }, []);
  useEffect(() => {
    let cancelled = false;
    api
      .model()
      .then((first) => {
        if (!cancelled) setModel(first);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return { model, setModel, error, load };
}
