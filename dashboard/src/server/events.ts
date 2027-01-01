// What tells the pages that something has changed outside them (E10-REQ-12). While a page is
// open, `mcc video list` is asked every 5 seconds and the revisions are compared: no file is
// watched, and without pages nothing is asked.
import type { Envelope, PanelEvent } from '../shared/api.js';
import type { RunMcc } from './mcc.js';

export const LOOK_MS = 5000;
// However long `mcc` takes, it rests a little between two questions.
const REST_MS = 1000;
/** What a page gets when there is nothing to say, to know that the panel is there. */
export const BEAT_MS = 5000;
const MAX_PAGES = 16;
const ALL_AT_ONCE = '500';

interface Seen {
  project_id: string;
  video_id: string;
  revision: number;
}

interface Listed {
  items: Seen[];
  next_cursor: string | null;
}

/** Every video by its project and identifier, or the code of what has stopped the question. */
async function look(runMcc: RunMcc, gone: AbortSignal): Promise<Map<string, Seen> | string> {
  const found = new Map<string, Seen>();
  let cursor: string | null = null;
  do {
    const more: string[] = cursor === null ? [] : ['--cursor', cursor];
    const answer = await runMcc(['video', 'list', '--limit', ALL_AT_ONCE, ...more], gone);
    const envelope = JSON.parse(answer.body) as Envelope;
    if (!envelope.ok) return envelope.error?.code ?? 'PANEL_FAILED';
    const listed = envelope.data as unknown as Listed;
    for (const { project_id, video_id, revision } of listed.items) {
      found.set(`${project_id}/${video_id}`, { project_id, video_id, revision });
    }
    cursor = listed.next_cursor;
  } while (cursor !== null);
  return found;
}

/** The videos that are new, are gone or have another revision. */
function differences(before: Map<string, Seen>, now: Map<string, Seen>) {
  const changed = [...now].filter(([key, one]) => before.get(key)?.revision !== one.revision);
  const gone = [...before].filter(([key]) => !now.has(key));
  return [...changed, ...gone].map(([, { project_id, video_id }]) => ({ project_id, video_id }));
}

type Tell = (event: PanelEvent) => void;

/** `open` gives the stream of a page, or null if there are too many. */
export interface Events {
  open: (alive: () => boolean, gone: AbortSignal) => Response | null;
  /** To every page, at once. */
  tell: (event: PanelEvent) => void;
}

export function createEvents(runMcc: RunMcc): Events {
  const pages = new Set<Tell>();
  // What the pages know: null until the first answer, and after one that failed.
  let known: Map<string, Seen> | null = null;
  let blind: string | null = null;
  // Of the watch that is going on: it ends with the last page.
  let watching: AbortController | null = null;

  const tell: Tell = (event) => pages.forEach((page) => page(event));

  async function watch(signal: AbortSignal) {
    while (!signal.aborted) {
      const started = Date.now();
      const found = await look(runMcc, signal).catch(() => 'PANEL_FAILED');
      if (signal.aborted) return;
      if (typeof found === 'string') {
        known = null;
        if (blind !== found) tell({ type: 'blind', code: found });
        blind = found;
      } else {
        const videos = known && differences(known, found);
        known = found;
        blind = null;
        if (videos === null) tell({ type: 'ready' });
        else if (videos.length > 0) tell({ type: 'changed', videos });
      }
      const rest = Math.max(LOOK_MS - (Date.now() - started), REST_MS);
      await new Promise<void>((done) => {
        const end = () => {
          clearTimeout(timer);
          signal.removeEventListener('abort', end);
          done();
        };
        const timer = setTimeout(end, rest);
        signal.addEventListener('abort', end, { once: true });
      });
    }
  }

  function enter(page: Tell) {
    pages.add(page);
    if (known) page({ type: 'ready' });
    else if (blind !== null) page({ type: 'blind', code: blind });
    if (watching) return;
    watching = new AbortController();
    void watch(watching.signal);
  }

  function leave(page: Tell) {
    pages.delete(page);
    if (pages.size > 0) return;
    watching?.abort();
    watching = null;
    known = null;
    blind = null;
  }

  const open: Events['open'] = (alive, gone) => {
    if (pages.size >= MAX_PAGES) return null;
    const encoder = new TextEncoder();
    let end = () => {};
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        const write = (text: string) => controller.enqueue(encoder.encode(text));
        const page: Tell = (event) => write(`data: ${JSON.stringify(event)}\n\n`);
        const beat = setInterval(() => {
          if (alive()) return write(':\n\n');
          // The session is over: the page asks again and is told so.
          end();
          controller.close();
        }, BEAT_MS);
        end = () => {
          clearInterval(beat);
          gone.removeEventListener('abort', end);
          leave(page);
        };
        gone.addEventListener('abort', end, { once: true });
        write(':\n\n');
        enter(page);
      },
      cancel: () => end(),
    });
    return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } });
  };
  return { open, tell };
}
