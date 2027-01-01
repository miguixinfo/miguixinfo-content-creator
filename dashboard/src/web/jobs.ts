// What the page knows of the trims that run behind it (E10-REQ-03.21 and 03.22).
import { useCallback, useMemo, useState } from 'react';

import type { Job } from '../shared/api.js';
import type { Api } from './api.js';
import { useFetch, type Ask, type Problem } from './useFetch.js';

export const active = ({ state }: Job) => state === 'waiting' || state === 'running';

/** The later of two things said of the same job: an answer may come after what it is older than. */
function later(one: Job | undefined, other: Job): Job {
  if (!one) return other;
  const order = (job: Job) => (active(job) ? (job.state === 'running' ? 1 : 0) : 2);
  if (order(one) !== order(other)) return order(one) > order(other) ? one : other;
  return one.pct > other.pct ? one : other;
}

export interface Jobs {
  /** The newest first. */
  all: Job[];
  /** Those that this page has seen running. */
  seen: ReadonlySet<string>;
  problem: Problem | null;
  hear: (job: Job) => void;
}

/** `every` is another number when they have to be read again; `api` is null without a session. */
export function useJobs(api: Api | null, every: number): Jobs {
  const [known, setKnown] = useState<ReadonlyMap<string, Job>>(new Map());
  const [seen, setSeen] = useState<ReadonlySet<string>>(new Set());
  const keep = useCallback((jobs: readonly Job[]) => {
    const going = jobs.filter(active).map((job) => job.job_id);
    if (going.length > 0) setSeen((last) => new Set([...last, ...going]));
    setKnown((last) => {
      const now = new Map(last);
      for (const job of jobs) now.set(job.job_id, later(last.get(job.job_id), job));
      return now;
    });
  }, []);
  const ask = useMemo<Ask<{ items: Job[] }> | null>(
    () =>
      api
        ? (signal) => {
            // `every` is in the question only to ask it again.
            void every;
            return api<{ items: Job[] }>('/api/jobs', signal);
          }
        : null,
    [api, every],
  );
  const { problem } = useFetch(
    ask,
    useCallback((data: { items: Job[] }) => keep(data.items), [keep]),
  );
  const all = useMemo(
    () =>
      [...known.values()].sort(
        (one, other) => Date.parse(other.created_at) - Date.parse(one.created_at),
      ),
    [known],
  );
  const hear = useCallback((job: Job) => keep([job]), [keep]);
  return { all, seen, problem, hear };
}
