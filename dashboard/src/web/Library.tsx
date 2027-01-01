// The videos of one project, and only of that one: the page gives each project a library of
// its own, so that nothing of another stays (E10-REQ-01.3).
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { Page, VideoItem } from '../shared/api.js';
import type { Api, Warning } from './api.js';
import { ProblemNotice, WarningNotice } from './Notices.js';
import { useFetch, type Ask } from './useFetch.js';
import { facts, stateOf, STATES, type State } from './video.js';

interface Held {
  pages: number;
  /** What `changed` was when it began to be read. */
  since: number;
  items: VideoItem[];
  next: string | null;
  warnings: Warning[];
}

const NOTHING: Held = { pages: 0, since: 0, items: [], next: null, warnings: [] };
const EVERY_STATE = Object.keys(STATES) as State[];

export function Loading() {
  return (
    <div className="hueco" aria-busy="true">
      <div />
      <div />
      <div />
    </div>
  );
}

/** Opens a video; `from` is what was pressed, where the focus returns to. */
type Open = (videoId: string, from: HTMLElement) => void;

function Card({ video, open }: { video: VideoItem; open: Open }) {
  const state = STATES[stateOf(video)];
  return (
    <li className="caja fila" tabIndex={-1}>
      <span className="mini" aria-hidden="true" />
      <div className="datos">
        <h2 className="clamp">{video.title}</h2>
        <p className={`est ${state.style}`}>
          <i aria-hidden="true" />
          {state.word}
        </p>
        <p className="s">{facts(video)}</p>
      </div>
      <button
        type="button"
        className="b"
        aria-label={`Abrir ${video.title}`}
        onClick={(event) => open(video.video_id, event.currentTarget)}
      >
        Abrir
      </button>
    </li>
  );
}

// What `mcc` gives at most: a filter needs every video, in as few orders as it can.
const ALL_AT_ONCE = 500;
const PAGE = 50;

interface Read {
  page: Page<VideoItem>;
  since: number;
  /** It takes the place of what there was. */
  afresh: boolean;
}

export function Library({
  api,
  project,
  recovered,
  open,
  changed = 0,
}: {
  api: Api;
  project: string;
  open: Open;
  /** Told when a retry asked by hand has worked. */
  recovered: () => void;
  /** Another number when a video of the project has changed: the list is read again. */
  changed?: number;
}) {
  const [held, setHeld] = useState(NOTHING);
  // Pages asked for so far. A filter asks for all: it has to see every video.
  const [wanted, setWanted] = useState(1);
  const [filter, setFilter] = useState<State | 'all'>('all');

  const more = held.pages === 0 || held.next !== null;
  const pending = more && held.pages < wanted;
  const every = wanted === Number.POSITIVE_INFINITY;
  // What is on the screen is old: it stays there until what takes its place has come.
  const old = held.pages > 0 && held.since !== changed;
  const shownNow = held.items.length;
  const ask = useMemo<Ask<Read> | null>(() => {
    if (!pending && !old) return null;
    const query = new URLSearchParams({ project });
    if (old) query.set('limit', String(Math.min(Math.max(shownNow, PAGE), ALL_AT_ONCE)));
    else if (every) query.set('limit', String(ALL_AT_ONCE));
    if (!old && held.next !== null) query.set('cursor', held.next);
    return async (signal) => {
      const result = await api<Page<VideoItem>>(`/api/videos?${query}`, signal);
      return result.kind === 'ok'
        ? { ...result, data: { page: result.data, since: changed, afresh: old } }
        : result;
    };
  }, [api, project, pending, every, held.next, old, shownNow, changed]);
  const keep = useCallback(({ page, since, afresh }: Read, warnings: Warning[]) => {
    setHeld((last) =>
      afresh
        ? { pages: last.pages, since, items: page.items, next: page.next_cursor, warnings }
        : {
            pages: last.pages + 1,
            // A page that came later does not make the ones before it newer.
            since: last.pages === 0 ? since : last.since,
            items: [...last.items, ...page.items],
            next: page.next_cursor,
            warnings: [...last.warnings, ...warnings],
          },
    );
  }, []);
  const { problem, busy, retry, again } = useFetch(ask, keep, recovered);

  // «Cargar más» leaves the focus on the first card that it brings.
  const list = useRef<HTMLUListElement>(null);
  const from = useRef<number | null>(null);
  useEffect(() => {
    if (from.current === null || held.items.length <= from.current) return;
    (list.current?.children[from.current] as HTMLElement | undefined)?.focus();
    from.current = null;
  }, [held.items.length]);

  const counts = new Map<State, number>();
  for (const video of held.items) {
    counts.set(stateOf(video), (counts.get(stateOf(video)) ?? 0) + 1);
  }
  // Numbers only when they are those of the whole project.
  const complete = !more;
  const count = (total: number) => (complete ? ` (${total})` : '');
  const shown =
    filter === 'all' ? held.items : held.items.filter((video) => stateOf(video) === filter);
  const waiting = pending && !problem && (held.pages === 0 || filter !== 'all');

  return (
    <>
      {problem && (
        <ProblemNotice
          problem={problem}
          busy={busy}
          retry={() => {
            from.current = null;
            retry();
          }}
        />
      )}
      <WarningNotice warnings={held.warnings} />
      {complete && held.items.length === 0 && (
        <div className="vacio">
          <h2>Este proyecto todavía no tiene vídeos</h2>
          <p>
            Pídele uno al agente en la conversación. Cuando empiece, lo verás aquí como borrador.
          </p>
        </div>
      )}
      {held.items.length > 0 && (
        <div className="filtro">
          <label htmlFor="estado">Estado</label>
          <select
            id="estado"
            className="campo"
            value={filter}
            onChange={(event) => {
              const chosen = event.target.value as State | 'all';
              setFilter(chosen);
              from.current = null;
              if (chosen !== 'all') setWanted(Number.POSITIVE_INFINITY);
            }}
          >
            <option value="all">Todos{count(held.items.length)}</option>
            {EVERY_STATE.filter((state) => !complete || counts.has(state) || state === filter).map(
              (state) => (
                <option key={state} value={state}>
                  {STATES[state].word}
                  {count(counts.get(state) ?? 0)}
                </option>
              ),
            )}
          </select>
        </div>
      )}
      {waiting && <p role="status">Cargando la biblioteca…</p>}
      {waiting && held.pages === 0 && <Loading />}
      {!waiting && complete && filter !== 'all' && shown.length === 0 && (
        <p>No hay vídeos en ese estado.</p>
      )}
      {shown.length > 0 && (
        <ul className="rejilla" aria-label="Vídeos" ref={list}>
          {shown.map((video) => (
            <Card key={video.video_id} video={video} open={open} />
          ))}
        </ul>
      )}
      {filter === 'all' && held.pages > 0 && held.next !== null && (
        <button
          type="button"
          className="b mas"
          aria-disabled={busy}
          onClick={() => {
            if (busy) return;
            from.current = held.items.length;
            if (problem) again();
            else setWanted(held.pages + 1);
          }}
        >
          {busy ? 'Cargando…' : 'Cargar más'}
        </button>
      )}
    </>
  );
}
