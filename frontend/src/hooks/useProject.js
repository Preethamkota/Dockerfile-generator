import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "../lib/api.js";
import { FINAL_STATUSES } from "../lib/pipeline.js";

const POLL_MS = 1500;

/**
 * Live state of one project: status is polled while the pipeline runs;
 * history is refreshed when a build attempt finishes; the result is
 * loaded once the execution ends.
 */
export function useProject(id) {
  const [status, setStatus] = useState(null);
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState(null);
  const [error, setError] = useState(null);
  const [tick, setTick] = useState(0);
  const attemptsSeen = useRef(-1);

  const refresh = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    setStatus(null);
    setResult(null);
    setHistory(null);
    setError(null);
    attemptsSeen.current = -1;
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    let timer;

    async function poll() {
      try {
        const next = await api.status(id);
        if (cancelled) return;

        setStatus(next);
        setError(null);

        const finished = FINAL_STATUSES.has(next.status);

        if (next.attempts_used !== attemptsSeen.current || finished) {
          attemptsSeen.current = next.attempts_used;
          if (next.thread_id) {
            const nextHistory = await api.history(id);
            if (!cancelled) setHistory(nextHistory);
          }
        }

        if (finished) {
          const nextResult = await api.result(id);
          if (!cancelled) setResult(nextResult);
          return;
        }

        if (next.status === "running") timer = setTimeout(poll, POLL_MS);
      } catch (caught) {
        if (cancelled) return;
        setError(caught);
        if (caught.status !== 404) timer = setTimeout(poll, POLL_MS * 2);
      }
    }

    poll();

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id, tick]);

  return { status, result, history, error, refresh };
}
