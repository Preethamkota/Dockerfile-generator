import { useCallback, useEffect, useState } from "react";

import { api } from "../lib/api.js";

const REFRESH_MS = 5000;

export function useProjects(limit = 12) {
  const [projects, setProjects] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      const data = await api.listProjects(limit);
      setProjects(data.projects);
      setError(null);
    } catch (caught) {
      setError(caught);
    }
  }, [limit]);

  useEffect(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  return { projects, error, reload: load };
}

export function useHealth() {
  const [health, setHealth] = useState(null);

  useEffect(() => {
    let cancelled = false;

    api
      .health()
      .then((data) => !cancelled && setHealth(data))
      .catch(() => !cancelled && setHealth({ status: "down" }));

    return () => {
      cancelled = true;
    };
  }, []);

  return health;
}
