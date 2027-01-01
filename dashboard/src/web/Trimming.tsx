// Trimming (design, «Vídeo»): the marks of the part that is kept, the trim while it runs and
// what came of the ones before. The page asks for it; `mcc video trim` does it.
import { useEffect, useRef, useState } from 'react';

import type { Job, Version } from '../shared/api.js';
import { FailureNotice } from './Notices.js';
import { Icon } from './Icon.js';
import { active } from './jobs.js';
import { markAt, partOf, seconds, type Marks } from './trim.js';
import { clock, length, rateOf } from './video.js';

// From here on `mcc` has the picture and looks at what has come out.
const CHECKING_PCT = 90;
const STEP_S = 0.04;

/** One of the two marks: its field and the button that takes it from the player. */
function Field({
  id,
  name,
  value,
  wrong,
  disabled,
  set,
  here,
}: {
  id: string;
  name: 'entrada' | 'salida';
  value: string;
  wrong: boolean;
  disabled: boolean;
  set: (value: string) => void;
  here: () => void;
}) {
  return (
    <div>
      <label htmlFor={id} className="s">
        {name === 'entrada' ? 'Entrada' : 'Salida'}
      </label>
      <div className="marca-en">
        <input
          id={id}
          className="campo"
          inputMode="decimal"
          autoComplete="off"
          value={value}
          disabled={disabled}
          aria-invalid={wrong}
          aria-describedby={wrong ? 'tramo-mal' : undefined}
          onChange={(event) => set(event.target.value)}
          onBlur={() => {
            const instant = seconds(value);
            if (instant !== null) set(clock(instant));
          }}
        />
        <button
          type="button"
          className="b"
          aria-label={`Aquí, poner la ${name} en el instante actual`}
          disabled={disabled}
          onClick={here}
        >
          Aquí
        </button>
      </div>
    </div>
  );
}

export function MarksOf({
  version,
  marks,
  set,
  disabled,
  instant,
}: {
  version: Version;
  marks: Marks;
  set: (marks: Marks) => void;
  disabled: boolean;
  /** Where the player is. */
  instant: () => number;
}) {
  const part = partOf(marks, version);
  const wrong = part.kind === 'wrong';
  const rate = rateOf(version.frame_rate);
  const whole = version.duration_s;
  const place = (written: string, otherwise: number) =>
    Math.min(seconds(written) ?? otherwise, whole);
  const [from, to] = [place(marks.from, 0), place(marks.to, whole)];
  const slide = (name: 'from' | 'to', label: string, value: number) => (
    <input
      type="range"
      className="rg"
      min={0}
      max={whole}
      step={rate ? rate.seconds / rate.frames : STEP_S}
      value={value}
      disabled={disabled}
      aria-label={label}
      aria-valuetext={clock(value)}
      onChange={(event) => {
        const moved = Number(event.target.value);
        set({ ...marks, [name]: markAt(Math.min(moved, whole), rate) });
      }}
    />
  );
  return (
    <section className="marc" aria-label="Recortar">
      <div className="tira">
        <svg className="carril" aria-hidden="true" width="100%" height="4">
          {to > from && (
            <rect
              x={`${(100 * from) / whole}%`}
              width={`${(100 * (to - from)) / whole}%`}
              height="4"
            />
          )}
        </svg>
        {slide('from', 'Mover la entrada', from)}
        {slide('to', 'Mover la salida', to)}
      </div>
      <div className="marcas">
        <Field
          id="entrada"
          name="entrada"
          value={marks.from}
          wrong={wrong}
          disabled={disabled}
          set={(value) => set({ ...marks, from: value })}
          here={() => set({ ...marks, from: markAt(instant(), rate) })}
        />
        <Field
          id="salida"
          name="salida"
          value={marks.to}
          wrong={wrong}
          disabled={disabled}
          set={(value) => set({ ...marks, to: value })}
          here={() => set({ ...marks, to: markAt(instant(), rate) })}
        />
      </div>
      {wrong && (
        <p role="alert" className="mal" id="tramo-mal">
          {part.why}
        </p>
      )}
    </section>
  );
}

/** What takes the place of the buttons of deciding while it runs. */
export function Running({ job, cancel }: { job: Job; cancel: () => Promise<boolean> }) {
  const [stopping, setStopping] = useState(false);
  const status = useRef<HTMLElement>(null);
  useEffect(() => {
    // The button that asked for it is gone, and the focus with it. Not to the one that cancels:
    // a second press would undo the first.
    if (document.activeElement === document.body) status.current?.focus();
  }, []);
  const waits = job.state === 'waiting';
  const words = waits
    ? 'El recorte espera su turno'
    : job.pct >= CHECKING_PCT
      ? 'Comprobando la calidad'
      : 'Recortando el vídeo';
  return (
    <div className="marcha">
      <div>
        <strong ref={status} tabIndex={-1} role="status">
          {words}
        </strong>
        {!waits && <span>{job.pct} %</span>}
      </div>
      <progress max={100} value={job.pct} aria-label="Avance del recorte" />
      <button
        type="button"
        className="b"
        aria-disabled={stopping}
        onClick={() => {
          if (stopping) return;
          setStopping(true);
          // It stays so until the job says how it ended, unless it could not be asked.
          void cancel().then((asked) => setStopping(asked));
        }}
      >
        {stopping ? 'Cancelando…' : 'Cancelar el recorte'}
      </button>
    </div>
  );
}

/** What came of the last trim, while nothing newer has taken its place. */
export function LastTrim({
  job,
  seen,
  version,
  again,
  disabled,
}: {
  job: Job;
  /** Whether it ran with this page open: an old failure is told only in the list. */
  seen: boolean;
  version: Version;
  again: () => void;
  disabled: boolean;
}) {
  if (job.state === 'failed' && job.failure) {
    if (!seen) return null;
    const failure = {
      ...job.failure,
      exitCode: job.exit_code === null ? null : String(job.exit_code),
    };
    return (
      <FailureNotice
        title="No se ha podido recortar"
        failures={[{ of: 'Orden: mcc video trim', failure }]}
      />
    );
  }
  if (job.state !== 'interrupted') return null;
  return (
    <div className="aviso ojo" role="status">
      <Icon name="warning" />
      <div>
        <h2>El recorte se quedó a medias</h2>
        <p>
          El panel se cerró antes de terminar. No se ha creado ninguna versión y la{' '}
          {version.version} sigue igual. No lo repito solo.
        </p>
        <p className="s">
          Código para el agente: <span className="m">JOB_INTERRUPTED</span>
        </p>
        <button type="button" className="b t" disabled={disabled} onClick={again}>
          Recortar otra vez
        </button>
      </div>
    </div>
  );
}

const WHEN = new Intl.DateTimeFormat('es-ES', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
});

function outcome(job: Job): string {
  if (active(job)) return job.state === 'waiting' ? 'Espera su turno' : 'En marcha';
  if (job.state === 'done') return job.made === null ? 'Hecho' : `Versión ${job.made}`;
  return { failed: 'No se pudo', cancelled: 'Cancelado', interrupted: 'A medias' }[
    job.state as 'failed' | 'cancelled' | 'interrupted'
  ];
}

/** Every trim of this video that the panel remembers (E10-REQ-03.22). */
export function Trims({ jobs, versions }: { jobs: Job[]; versions: Version[] }) {
  if (jobs.length === 0) return null;
  const numberOf = (job: Job) =>
    versions.find((version) => version.render_id === job.render_id)?.version;
  return (
    <section className="falta" aria-labelledby="recortes">
      <h2 id="recortes">Recortes</h2>
      <ul>
        {jobs.map((job) => {
          const source = numberOf(job);
          return (
            <li key={job.job_id}>
              <strong>{outcome(job)}</strong>{' '}
              <span className="s">
                {source === undefined ? '' : `De la ${source}, `}de {clock(Number(job.in_s))} a{' '}
                {clock(Number(job.out_s))}. {WHEN.format(new Date(job.created_at))}
                {job.state === 'failed' && job.failure && `. ${job.failure.message}`}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** «Recortar a 0:22», as long as what it says can be done. */
export function TrimButton({
  marks,
  version,
  disabled,
  trim,
}: {
  marks: Marks;
  version: Version;
  disabled: boolean;
  trim: () => void;
}) {
  const part = partOf(marks, version);
  const ready = part.kind === 'part';
  return (
    <button type="button" className="b" disabled={disabled || !ready} onClick={trim}>
      {ready ? `Recortar a ${length(part.to - part.from)}` : 'Recortar'}
    </button>
  );
}
