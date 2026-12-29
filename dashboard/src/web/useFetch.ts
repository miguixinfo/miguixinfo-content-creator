// One question at a time to the panel, with what the page does when it cannot be answered.
import { useCallback, useEffect, useRef, useState } from 'react';

import type { Failure, Result, Warning } from './api.js';

export const RETRY_MS = 5000;

export type Problem = { kind: 'failed'; failure: Failure } | { kind: 'offline' };

export type Ask<Data> = (signal: AbortSignal) => Promise<Result<Data>>;

/**
 * Asks whenever `ask` changes; null is nothing to ask. A problem stays in sight while the
 * question is repeated, and only an answer takes it away. `busy` says that a question is on
 * its way. `retry` is Miguel asking again, and `recovered` is told of the answer to that;
 * `again` asks without telling. `ask`, `keep` and `recovered` must be stable.
 */
export function useFetch<Data>(
  ask: Ask<Data> | null,
  keep: (data: Data, warnings: Warning[]) => void,
  recovered?: (data: Data) => void,
): { problem: Problem | null; busy: boolean; retry: () => void; again: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [answered, setAnswered] = useState<{ ask: Ask<Data>; attempt: number } | null>(null);
  const byHand = useRef(false);
  const again = useCallback(() => setAttempt((last) => last + 1), []);
  const retry = useCallback(() => {
    byHand.current = true;
    again();
  }, [again]);
  const busy = ask !== null && (answered?.ask !== ask || answered.attempt !== attempt);

  useEffect(() => {
    if (!ask) return undefined;
    const gone = new AbortController();
    void ask(gone.signal).then((result) => {
      if (gone.signal.aborted || result.kind === 'expired') return;
      const asked = byHand.current;
      byHand.current = false;
      setAnswered({ ask, attempt });
      if (result.kind === 'ok') {
        setProblem(null);
        keep(result.data, result.warnings);
        if (asked) recovered?.(result.data);
      } else setProblem(result);
    });
    return () => gone.abort();
  }, [ask, keep, recovered, attempt]);

  // The panel may be closed or the computer asleep: it is asked again by itself.
  useEffect(() => {
    if (problem?.kind !== 'offline' || busy) return undefined;
    const timer = setTimeout(again, RETRY_MS);
    return () => clearTimeout(timer);
  }, [problem, busy, again]);

  return { problem, busy, retry, again };
}
