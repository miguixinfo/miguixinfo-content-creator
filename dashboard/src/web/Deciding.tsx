// The bar where Miguel approves or rejects, its questions and what came of them (design,
// «Vídeo»). The page decides nothing: it asks for an order of `mcc` and says how it ended.
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';

import type { Version, VideoDetail } from '../shared/api.js';
import type { Api, Failure } from './api.js';
import { Dialog } from './Dialog.js';
import { FailureNotice } from './Notices.js';
import { together, type Project } from './projects.js';
import { length, OF_STATUS, type State } from './video.js';

const ORDERS = { approve: 'mcc video approve', reject: 'mcc video reject' } as const;
type Decision = keyof typeof ORDERS;

const UNANSWERED: Failure = {
  code: 'CONNECTION_LOST',
  message: 'El panel no ha contestado: no se sabe si la decisión se ha guardado.',
  hint: 'Mira cómo está el vídeo antes de repetirla.',
  exitCode: null,
};

// Nobody knows whether the order was done: it is not said that it was not.
const UNKNOWN = new Set([UNANSWERED.code, 'DECISION_UNKNOWN']);
const titleOf = (decision: Decision, { code }: Failure) => {
  const what = decision === 'approve' ? 'aprobar' : 'rechazar';
  const done = decision === 'approve' ? 'aprobado' : 'rechazado';
  return UNKNOWN.has(code) ? `No se sabe si se ha ${done}` : `No se ha podido ${what}`;
};

/** The order that has ended well, for the agent. */
export const ended = (decision: Decision) => `${ORDERS[decision]}, código de salida 0`;

/** « para @uno y @dos», or nothing if its accounts are not known. */
const forWhom = (project: Project) =>
  project.handles?.length ? ` para ${together(project.handles)}` : '';
const where = (project: Project) =>
  project.handles?.length ? ` en ${together(project.handles)}` : '';

/** What takes the place of the buttons when there is nothing to decide. */
function note(state: State, video: VideoDetail, project: Project): [string, string] {
  const approved = video.versions.find((one) => one.approved);
  const which = approved ? `Versión ${approved.version}, huella ${approved.fingerprint}.` : '';
  const notes: Readonly<Record<State, [string, string]>> = {
    draft: ['Borrador', 'El agente aún no lo ha terminado.'],
    changing: ['El agente lo está cambiando', 'Cuando haya versión nueva, la verás aquí.'],
    review: ['En revisión', 'Todavía no hay ninguna versión final que aprobar.'],
    approved: [`Aprobado${forWhom(project)}`, which],
    rejected: ['Rechazado', video.rejection ? `Motivo: ${video.rejection}` : ''],
    archived: ['Archivado', 'Se conserva, pero no se va a publicar.'],
  };
  return notes[state];
}

/** An order that failed, with what it was about. */
export interface Missed {
  title: string;
  of: string;
  failure: Failure;
}

export interface Settled {
  decision: Decision;
  /** False when it failed or nobody knows: what there is has to be read again. */
  done: boolean;
}

export function Deciding({
  api,
  project,
  video,
  version,
  blocked,
  reading,
  broken,
  decidingRef,
  settled,
  say,
  missed,
  next,
  trimming,
  running,
}: {
  api: Api;
  project: Project;
  video: VideoDetail;
  /** The one on the screen: no other one can be approved. */
  version: Version;
  /** What is on the screen may not be what there is: nothing is decided. */
  blocked: boolean;
  /** It is being read again: nothing is decided until it is known, in a moment. */
  reading: boolean;
  /** The version on the screen could not be played: Miguel has not seen it. */
  broken: boolean;
  /** Whether an order is on its way. */
  decidingRef: RefObject<boolean>;
  settled: (settled: Settled) => void;
  /** A short notice that goes away by itself; empty, it takes the last one away. */
  say: (text: string) => void;
  /** Told of an order that failed once this is not on the screen. */
  missed: (missed: Missed) => void;
  /** To what is still waiting. */
  next: () => void;
  /** The button that trims, when it can be. */
  trimming: ReactNode;
  /** What is said, instead of the buttons, while a trim runs: nothing is decided. */
  running: ReactNode;
}) {
  const [asking, setAsking] = useState<Decision | 'approved' | null>(null);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState('');
  const [missing, setMissing] = useState(false);
  // With the state that it had: what is said of an order is not true once that changes.
  const [failed, setFailed] = useState<(Missed & { status: VideoDetail['status'] }) | null>(null);
  const gone = useRef(false);
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
    };
  }, []);

  const state = OF_STATUS[video.status];
  const final = video.versions.some((one) => one.latest_final);
  const open = state === 'review' && final;
  const why = !version.latest_final
    ? 'Solo se puede aprobar la última versión final.'
    : broken
      ? 'No se puede aprobar una versión que no has podido ver.'
      : null;
  // A change closes the question, for good: it was about something else.
  const closed = blocked
    ? asking === 'approve' || asking === 'reject'
    : asking === 'approve' && why;
  if (closed && !busy) setAsking(null);

  function start(decision: Decision) {
    if (reading) return;
    setFailed(null);
    setMissing(false);
    // What was said of the question before is not true of this one.
    say('');
    setAsking(decision);
  }

  async function decide(decision: Decision) {
    if (decidingRef.current || reading || blocked) return;
    if (decision === 'approve' && why) return;
    if (decision === 'reject' && reason.trim() === '') {
      setMissing(true);
      return;
    }
    decidingRef.current = true;
    setBusy(true);
    const path = `/api/videos/${encodeURIComponent(video.video_id)}/${decision}`;
    const body =
      decision === 'approve'
        ? { project: project.id, render: version.render_id }
        : { project: project.id, reason };
    // It is not given up when the page moves on: the order is already on its way.
    const result = await api(path, new AbortController().signal, body);
    decidingRef.current = false;
    const done = result.kind === 'ok';
    settled({ decision, done });
    const failure =
      result.kind === 'failed' ? result.failure : result.kind === 'offline' ? UNANSWERED : null;
    const miss = failure && {
      title: titleOf(decision, failure),
      of: `Orden: ${ORDERS[decision]}`,
      failure,
    };
    const rejected = `Rechazado. No se publicará${where(project)}. (${ended('reject')})`;
    if (gone.current) {
      // Miguel has left the video meanwhile: he is told wherever he is.
      if (miss) missed({ ...miss, of: `${miss.of}, de «${video.title}»` });
      if (done) say(decision === 'reject' ? rejected : `Aprobado${forWhom(project)}.`);
      return;
    }
    setBusy(false);
    setAsking(done && decision === 'approve' ? 'approved' : null);
    if (miss) setFailed({ ...miss, status: video.status });
    if (done && decision === 'reject') {
      say(rejected);
      next();
    }
  }

  function cancel() {
    if (busy) return;
    if (asking === 'approve') say('No se ha aprobado nada. El vídeo sigue en revisión.');
    setAsking(null);
  }

  const [title, text] = note(state, video, project);
  return (
    <>
      {failed && failed.status === video.status && (
        <FailureNotice title={failed.title} failures={[failed]} />
      )}
      <div className={`pie ${project.tone}`}>
        {running ? (
          running
        ) : open ? (
          <>
            {trimming}
            {why && (
              <p className="s" id="por-que-no">
                {why}
              </p>
            )}
            <button
              type="button"
              className="b r"
              disabled={blocked}
              aria-disabled={reading}
              onClick={() => start('reject')}
            >
              Rechazar
            </button>
            <button
              type="button"
              className="b c"
              aria-describedby={why ? 'por-que-no' : undefined}
              disabled={blocked || why !== null}
              aria-disabled={reading}
              onClick={() => start('approve')}
            >
              Aprobar la v{version.version}
            </button>
          </>
        ) : (
          <>
            <p>
              <strong>{title}</strong>
              <span className="s">{text}</span>
              {trimming && state === 'approved' && (
                <span className="s">Si lo recortas, tendrás que aprobarlo otra vez.</span>
              )}
            </p>
            {trimming}
          </>
        )}
      </div>
      {asking === 'approve' && (
        <Dialog label="Confirmar la aprobación" project={project} close={cancel}>
          <h1>¿Apruebas este vídeo{forWhom(project)}?</h1>
          <p>
            <strong className="clamp">{video.title}</strong>
          </p>
          <p>
            Versión {version.version} · {length(version.duration_s)}
          </p>
          <p>
            Huella del vídeo{' '}
            <strong className="m huella">{version.fingerprint ?? 'sin huella'}</strong>
          </p>
          <p>
            Con tu sí, esta versión y ninguna otra se podrá publicar{where(project)}. Aprobar no la
            publica ni le pone fecha.
          </p>
          <div className="acc">
            <button type="button" className="b" aria-disabled={busy} onClick={cancel}>
              Cancelar
            </button>
            <button
              type="button"
              className="b c"
              aria-disabled={busy || reading}
              onClick={() => void decide('approve')}
            >
              {busy ? 'Aprobando…' : `Aprobar${forWhom(project)}`}
            </button>
          </div>
        </Dialog>
      )}
      {asking === 'reject' && (
        <Dialog label="Rechazar" project={project} close={cancel}>
          <h1>¿Por qué lo rechazas?</h1>
          <p>El agente leerá el motivo para no repetirlo.</p>
          <div>
            <label htmlFor="motivo">Motivo</label>
            <textarea
              id="motivo"
              className="campo"
              rows={3}
              maxLength={2000}
              value={reason}
              readOnly={busy}
              aria-invalid={missing}
              aria-describedby={missing ? 'sin-motivo' : undefined}
              onChange={(event) => {
                setReason(event.target.value);
                setMissing(false);
              }}
            />
          </div>
          {missing && (
            <p role="alert" className="mal" id="sin-motivo">
              Escribe el motivo, aunque sea corto.
            </p>
          )}
          <div className="acc">
            <button type="button" className="b" aria-disabled={busy} onClick={cancel}>
              Cancelar
            </button>
            <button
              type="button"
              className="b r"
              aria-disabled={busy || reading}
              onClick={() => void decide('reject')}
            >
              {busy ? 'Rechazando…' : `Rechazar la v${version.version}`}
            </button>
          </div>
        </Dialog>
      )}
      {asking === 'approved' && (
        <Dialog label="Vídeo aprobado" project={project} close={() => setAsking(null)}>
          <h1>Aprobado{forWhom(project)}</h1>
          <p>
            Versión {version.version}, huella <strong className="m">{version.fingerprint}</strong>.
            Ya se puede publicar. Todavía no tiene fecha.
          </p>
          <p className="s">{ended('approve')}</p>
          <div className="acc">
            <button type="button" className="b t" onClick={next}>
              Seguir con lo pendiente
            </button>
          </div>
        </Dialog>
      )}
    </>
  );
}
