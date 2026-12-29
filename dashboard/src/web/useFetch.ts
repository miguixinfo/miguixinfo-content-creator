// One question at a time to the panel, with what the page does when it cannot be answered.
import { useCallback, useEffect, useState } from 'react';

import type { Failure, Result, Warning } from './api.js';

export const RETRY_MS = 5000;

export type Problem = { kind: 'failed'; failure: Failure } | { kind: 'offline' };

export type Ask<Data> = (signal: AbortSignal) => Promise<Result<Data>>;

/**
 * Asks whenever `ask` changes; null is nothing to ask. A problem stays in sight while the
 * question is repeated, and only an answer takes it away. `ask` and `keep` must be stable.
 */
export function useFetch<Data>(
  ask: Ask<Data> | null,
  keep: (data: Data, warnings: Warning[]) => void,
): { problem: Problem | null; retry: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [problem, setProblem] = useState<Problem | null>(null);
  const retry = useCallback(() => setAttempt((last) => last + 1), []);

  useEffect(() => {
    if (!ask) return undefined;
    const gone = new AbortController();
    void ask(gone.signal).then((result) => {
      if (gone.signal.aborted || result.kind === 'expired') return;
      if (result.kind === 'ok') {
        setProblem(null);
        keep(result.data, result.warnings);
      } else setProblem(result);
    });
    return () => gone.abort();
  }, [ask, keep, attempt]);

  // The panel may be closed or the computer asleep: it is asked again by itself.
  useEffect(() => {
    if (problem?.kind !== 'offline') return undefined;
    const timer = setTimeout(retry, RETRY_MS);
    return () => clearTimeout(timer);
  }, [problem, retry]);

  return { problem, retry };
}
