// What has changed outside the page (E10-REQ-12): the stream of the panel, kept open, and
// whether the panel is there at all (E10-REQ-12.3).
import { useCallback, useEffect, useState } from 'react';

import type { Job, PanelEvent } from '../shared/api.js';
import type { Listen } from './api.js';
import { RETRY_MS } from './useFetch.js';

interface Seen {
  /** Grows with every change. */
  count: number;
  /** The count when everything had to be read again. */
  all: number;
  /** The count of the last change of each project, and of each video by project and video. */
  of: Readonly<Record<string, number>>;
}

const keyOf = (project: string, video?: string) =>
  video === undefined ? project : `${project}/${video}`;

function after(seen: Seen, event: Exclude<PanelEvent, { type: 'job' }>): Seen {
  const count = seen.count + 1;
  if (event.type === 'ready') return { ...seen, count, all: count };
  if (event.type === 'blind') return seen;
  const of = { ...seen.of };
  for (const { project_id, video_id } of event.videos) {
    of[keyOf(project_id)] = count;
    of[keyOf(project_id, video_id)] = count;
  }
  return { ...seen, count, of };
}

export interface Changes {
  /** The panel does not answer: nothing can be decided. */
  lost: boolean;
  busy: boolean;
  retry: () => void;
  /** Why `mcc` cannot say what changes, if it cannot. */
  blind: string | null;
  /** A number that is another one once something of it has changed; of everything without one. */
  of: (project?: string, video?: string) => number;
  /** Another number when everything has to be read again. */
  every: number;
  /** The page itself has changed a video: it does not wait to be told. */
  touch: (project: string, video: string) => void;
}

/** `listen` is null while there is no session; `expired` and `heard` must be stable. */
export function useChanges(
  listen: Listen | null,
  expired: () => void,
  heard: (job: Job) => void,
): Changes {
  const [seen, setSeen] = useState<Seen>({ count: 0, all: 0, of: {} });
  const [blind, setBlind] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // The attempt that ended without an answer, if none has worked since.
  const [failed, setFailed] = useState<number | null>(null);
  const retry = useCallback(() => setAttempt((last) => last + 1), []);

  useEffect(() => {
    if (!listen) return undefined;
    const gone = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tell = (event: PanelEvent) => {
      if (event.type === 'job') {
        heard(event.job);
        return;
      }
      // Not before: until it has looked, the panel does not know what it has missed.
      setFailed(null);
      setSeen((last) => after(last, event));
      setBlind(event.type === 'blind' ? event.code : null);
    };
    void listen({ signal: gone.signal, tell }).then((end) => {
      if (gone.signal.aborted) return;
      if (end === 'expired') {
        expired();
        return;
      }
      setFailed(attempt);
      timer = setTimeout(retry, RETRY_MS);
    });
    return () => {
      clearTimeout(timer);
      gone.abort();
    };
  }, [listen, attempt, retry, expired, heard]);

  const touch = useCallback((project_id: string, video_id: string) => {
    setSeen((last) => after(last, { type: 'changed', videos: [{ project_id, video_id }] }));
  }, []);
  const of = useCallback(
    (project?: string, video?: string) =>
      project === undefined ? seen.count : Math.max(seen.all, seen.of[keyOf(project, video)] ?? 0),
    [seen],
  );
  return {
    lost: failed !== null,
    busy: failed !== null && failed !== attempt,
    retry,
    blind,
    every: seen.all,
    of,
    touch,
  };
}
