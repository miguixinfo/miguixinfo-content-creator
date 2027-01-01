// What the page says when something goes wrong. Everything of `mcc` is shown as text.
import { createContext, Fragment, useContext } from 'react';

import type { Failure, Warning } from './api.js';
import { Icon } from './Icon.js';
import type { Problem } from './useFetch.js';

/** Whether the page already says, above everything, that the panel does not answer. */
export const LostContext = createContext(false);

interface Retry {
  retry: () => void;
  /** A question is on its way: the button says so and asks nothing more. */
  busy: boolean;
}

function RetryButton({ retry, busy, label }: Retry & { label: string }) {
  return (
    <button
      type="button"
      className="b t"
      aria-disabled={busy}
      onClick={() => {
        if (!busy) retry();
      }}
    >
      {busy ? 'Cargando…' : label}
    </button>
  );
}

/** One notice for all that failed, each with what it was about, and one button. */
export function FailureNotice({
  title,
  failures,
  retry,
  busy = false,
}: Partial<Retry> & { title: string; failures: { of?: string; failure: Failure }[] }) {
  return (
    <div className="aviso mal" role="alert">
      <Icon name="warning" />
      <div>
        <h2>{title}</h2>
        {failures.map(({ of, failure }, index) => (
          <Fragment key={of ?? index}>
            {of && (
              <p>
                <strong>{of}</strong>
              </p>
            )}
            <p>{failure.message}</p>
            <p>{failure.hint}</p>
            <p className="s">
              Código para el agente: <span className="m">{failure.code}</span>
            </p>
            {failure.exitCode !== null && (
              <p className="s">
                Código de salida: <span className="m">{failure.exitCode}</span>
              </p>
            )}
          </Fragment>
        ))}
        {retry && <RetryButton retry={retry} busy={busy} label="Volver a intentar" />}
      </div>
    </div>
  );
}

export function ProblemNotice({
  problem,
  title = 'No se ha podido leer la biblioteca',
  ...again
}: Retry & { problem: Problem; title?: string }) {
  const said = useContext(LostContext);
  if (problem.kind === 'failed') {
    return <FailureNotice title={title} failures={[{ failure: problem.failure }]} {...again} />;
  }
  return said ? null : <LostNotice {...again} />;
}

export function LostNotice(again: Retry) {
  return (
    <div className="aviso mal" role="alert">
      <Icon name="warning" />
      <div>
        <h2>El panel no responde</h2>
        <p>
          Puede que se haya cerrado o que el ordenador esté dormido. Lo vuelvo a intentar cada pocos
          segundos. Mientras tanto no se puede decidir.
        </p>
        <p className="s">
          Código para el agente: <span className="m">CONNECTION_LOST</span>
        </p>
        <RetryButton {...again} label="Probar ahora" />
      </div>
    </div>
  );
}

export function WarningNotice({
  warnings,
  title = 'Aviso al leer la biblioteca',
}: {
  warnings: Warning[];
  title?: string;
}) {
  // The same warning comes with every page.
  const unique = new Map(warnings.map((one) => [`${one.code} ${one.message}`, one]));
  if (unique.size === 0) return null;
  return (
    <div className="aviso ojo" role="status">
      <Icon name="warning" />
      <div>
        <h2>{title}</h2>
        <ul>
          {[...unique].map(([key, warning]) => (
            <li key={key}>
              <p>{warning.message}</p>
              <p className="s">
                Código para el agente: <span className="m">{warning.code}</span>
              </p>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
