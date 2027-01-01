// «Por decidir»: what waits for Miguel, by project (E10-REQ-03.1).
import { useCallback, useMemo, useState } from 'react';

import type { Page, QueueItem } from '../shared/api.js';
import type { Api, Warning } from './api.js';
import { together, type Project } from './projects.js';
import { useFetch, type Ask, type Problem } from './useFetch.js';
import { length } from './video.js';

// What `mcc` gives at most.
const ALL_AT_ONCE = '500';

export interface Queue {
  /** Null until it has been read. */
  items: QueueItem[] | null;
  warnings: Warning[];
  problem: Problem | null;
  busy: boolean;
  retry: () => void;
}

/** What waits. `api` is null while there is no session; `changed`, another number to ask again. */
export function useQueue(api: Api | null, changed: number): Queue {
  const [held, setHeld] = useState<{ items: QueueItem[]; warnings: Warning[] } | null>(null);
  const ask = useMemo<Ask<QueueItem[]> | null>(() => {
    if (!api) return null;
    return async (signal) => {
      // `changed` is in the question only to ask it again.
      void changed;
      const items: QueueItem[] = [];
      const warnings: Warning[] = [];
      let cursor: string | null = null;
      do {
        const query = new URLSearchParams({ limit: ALL_AT_ONCE });
        if (cursor !== null) query.set('cursor', cursor);
        const result = await api<Page<QueueItem>>(`/api/queue?${query}`, signal);
        if (result.kind !== 'ok') return result;
        items.push(...result.data.items);
        warnings.push(...result.warnings);
        cursor = result.data.next_cursor;
      } while (cursor !== null);
      return { kind: 'ok', data: items, warnings };
    };
  }, [api, changed]);
  const keep = useCallback(
    (items: QueueItem[], warnings: Warning[]) => setHeld({ items, warnings }),
    [],
  );
  const { problem, busy, retry } = useFetch(ask, keep);
  return { items: held?.items ?? null, warnings: held?.warnings ?? [], problem, busy, retry };
}

/** The title of the screen. */
export function waiting(count: number): string {
  if (count === 0) return 'No hay nada por decidir';
  return count === 1 ? '1 vídeo espera tu decisión' : `${count} vídeos esperan tu decisión`;
}

/** What is waiting, each project with the band of its account. */
export function Waiting({
  items,
  projects,
  open,
}: {
  items: QueueItem[];
  projects: Project[];
  open: (item: QueueItem, from: HTMLElement) => void;
}) {
  const groups = new Map<string, QueueItem[]>(projects.map((project) => [project.id, []]));
  for (const item of items) {
    groups.set(item.project_id, [...(groups.get(item.project_id) ?? []), item]);
  }
  return (
    <div className="decidir">
      {[...groups]
        .filter(([, own]) => own.length > 0)
        .map(([id, own]) => {
          // One that has just been created is not in the list of projects yet.
          const project = projects.find((one) => one.id === id);
          return (
            <section
              key={id}
              className={`caja ${project?.tone ?? 'pn'}`}
              aria-label={project?.name ?? id}
            >
              <div className="band">
                {project?.letter && (
                  <span className="mono" aria-hidden="true">
                    {project.letter}
                  </span>
                )}
                <div className="donde">
                  <h2>{project?.name ?? id}</h2>
                  {project && <span>{together(project.handles)}</span>}
                </div>
                {project?.paused && <span className="pausa">En pausa</span>}
              </div>
              <ul>
                {own.map((item) => (
                  <li key={item.video_id} className="fila">
                    <div className="datos">
                      <h3 className="clamp">{item.title}</h3>
                      <p className="s">
                        {item.latest_render
                          ? `Versión ${item.latest_render.version} · ${length(item.latest_render.duration_s)}${
                              item.latest_render.kind === 'preview' ? ' · Prueba' : ''
                            }`
                          : 'Sin versión todavía'}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="b t"
                      aria-label={`Ver ${item.title}`}
                      onClick={(event) => open(item, event.currentTarget)}
                    >
                      Ver
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
    </div>
  );
}
