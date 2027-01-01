// What is left to publish a video through one account, if it has a publication there.
import { useCallback, useMemo, useState } from 'react';

import type { Preflight } from '../shared/api.js';
import type { Api } from './api.js';
import { ProblemNotice } from './Notices.js';
import { impediment, violation } from './obstacles.js';
import { useFetch, type Ask } from './useFetch.js';

const WHEN = new Intl.DateTimeFormat('es-ES', { dateStyle: 'long', timeStyle: 'short' });
const NO_PUBLICATION = 'publication_not_found';

const isPreflight = (data: unknown): data is Preflight =>
  Array.isArray((data as Partial<Preflight> | null)?.impediments) &&
  Array.isArray((data as Partial<Preflight>).violations);

export function Obstacles({
  api,
  project,
  videoId,
  account,
  handle,
  changed,
}: {
  api: Api;
  project: string;
  videoId: string;
  account: string;
  handle: string;
  /** Another number when it has to be asked again. */
  changed: number;
}) {
  const [found, setFound] = useState<Preflight | null>(null);
  const ask = useMemo<Ask<Preflight>>(() => {
    const query = new URLSearchParams({ project, account });
    const path = `/api/videos/${encodeURIComponent(videoId)}/preflight?${query}`;
    return async (signal) => {
      // `changed` is in the question only to ask it again.
      void changed;
      const result = await api<Preflight>(path, signal);
      // Something that stops it is the exit code of an error, and is the answer here.
      return result.kind === 'failed' && isPreflight(result.data)
        ? { kind: 'ok', data: result.data, warnings: [] }
        : result;
    };
  }, [api, project, videoId, account, changed]);
  const { problem, busy, retry } = useFetch(
    ask,
    useCallback((data: Preflight) => setFound(data), []),
  );

  if (problem) {
    return (
      <ProblemNotice
        problem={problem}
        title={`No se ha podido mirar la publicación en ${handle}`}
        retry={retry}
        busy={busy}
      />
    );
  }
  if (!found || found.impediments.some((one) => one.code === NO_PUBLICATION)) return null;
  // `mcc` may find the same by two ways: what reads the same is said once.
  const told = [...found.impediments.map(impediment), ...found.violations.map(violation)];
  const all = [
    ...new Map(
      told.map((one) => [`${one.who ? '' : one.code} ${one.text} ${one.detail}`, one]),
    ).values(),
  ];
  const at = found.publication?.scheduled_at;
  const id = `falta-${account}`;
  return (
    <section className="falta" aria-labelledby={id}>
      <h2 id={id}>Lo que falta para publicar en {handle}</h2>
      {at && found.publication?.status === 'scheduled' && (
        <p>Programado para el {WHEN.format(new Date(at))}.</p>
      )}
      {all.length === 0 && <p>Nada impide publicarlo.</p>}
      <ul>
        {all.map(({ code, text, detail, who }, index) => (
          <li key={`${code}-${index}`}>
            <p>
              {text} {detail && <span className="s">{detail}</span>}
            </p>
            <p className="s">
              {who ? (
                <>
                  Lo resuelve: <strong>{who}</strong>
                </>
              ) : (
                <>
                  Código para el agente: <span className="m">{code}</span>
                </>
              )}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}
