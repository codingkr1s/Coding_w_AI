import { useCallback, useEffect, useRef, useState } from "react";

/** Loads data from the API and reloads it whenever `tick` changes (the project stream bumps it on every artefact event). */
export function useRemote<T>(load: () => Promise<T>, tick: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const loadRef = useRef(load);
  loadRef.current = load;

  const reload = useCallback(async () => {
    try {
      setData(await loadRef.current());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload, tick]);

  return { data, error, loading, reload };
}
