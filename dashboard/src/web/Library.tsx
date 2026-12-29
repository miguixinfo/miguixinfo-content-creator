// The videos of one project, and only of that one: the page gives each project a library of
// its own, so that nothing of another stays (E10-REQ-01.3).
import { useCallback, useMemo, useState } from 'react';

import type { Page, VideoItem } from '../shared/api.js';
import type { Api, Warning } from './api.js';
import { ProblemNotice, WarningNotice } from './Notices.js';
import { useFetch, type Ask } from './useFetch.js';
import { facts, stateOf, STATES, type State } from './video.js';

interface Held {
  pages: number;
  items: VideoItem[];
  next: string | null;
  warnings: Warning[];
}

const NOTHING: Held = { pages: 0, items: [], next: null, warnings: [] };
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

function Card({ video }: { video: VideoItem }) {
  const state = STATES[stateOf(video)];
  return (
    <li className="caja fila">
      <span className="mini" aria-hidden="true" />
      <div className="datos">
        <h2 className="clamp">{video.title}</h2>
        <p className={`est ${state.style}`}>
          <i aria-hidden="true" />
          {state.word}
        </p>
        <p className="s">{facts(video)}</p>
      </div>
    </li>
  );
}

export function Library({ api, project }: { api: Api; project: string }) {
  const [held, setHeld] = useState(NOTHING);
  // Pages asked for so far. A filter asks for all: it has to see every video.
  const [wanted, setWanted] = useState(1);
  const [filter, setFilter] = useState<State | 'all'>('all');

  const more = held.pages === 0 || held.next !== null;
  const pending = more && held.pages < wanted;
  const ask = useMemo<Ask<Page<VideoItem>> | null>(() => {
    if (!pending) return null;
    const query = new URLSearchParams({ project });
    if (held.next !== null) query.set('cursor', held.next);
    return (signal) => api<Page<VideoItem>>(`/api/videos?${query}`, signal);
  }, [api, project, pending, held.next]);
  const keep = useCallback((page: Page<VideoItem>, warnings: Warning[]) => {
    setHeld((last) => ({
      pages: last.pages + 1,
      items: [...last.items, ...page.items],
      next: page.next_cursor,
      warnings: [...last.warnings, ...warnings],
    }));
  }, []);
  const { problem, retry } = useFetch(ask, keep);

  const counts = new Map<State, number>();
  for (const video of held.items) {
    counts.set(stateOf(video), (counts.get(stateOf(video)) ?? 0) + 1);
  }
  // Numbers only when they are those of the whole project.
  const complete = !more;
  const count = (total: number) => (complete ? ` (${total})` : '');
  const shown =
    filter === 'all' ? held.items : held.items.filter((video) => stateOf(video) === filter);
  const loading = pending && !problem;
  const waiting = loading && (held.pages === 0 || filter !== 'all');

  return (
    <>
      {problem && <ProblemNotice problem={problem} retry={retry} />}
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
        <ul className="rejilla" aria-label="Vídeos">
          {shown.map((video) => (
            <Card key={video.video_id} video={video} />
          ))}
        </ul>
      )}
      {filter === 'all' && held.pages > 0 && held.next !== null && (
        <button
          type="button"
          className="b mas"
          aria-disabled={loading}
          onClick={() => (problem ? retry() : setWanted(held.pages + 1))}
        >
          {loading ? 'Cargando…' : 'Cargar más'}
        </button>
      )}
    </>
  );
}
