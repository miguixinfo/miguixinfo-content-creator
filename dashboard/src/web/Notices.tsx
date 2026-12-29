// What the page says when something goes wrong. Everything of `mcc` is shown as text.
import type { Failure, Warning } from './api.js';
import { Icon } from './Icon.js';
import type { Problem } from './useFetch.js';

export function FailureNotice({
  title,
  failure,
  retry,
}: {
  title: string;
  failure: Failure;
  retry?: () => void;
}) {
  return (
    <div className="aviso mal" role="alert">
      <Icon name="warning" />
      <div>
        <h2>{title}</h2>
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
        {retry && (
          <button type="button" className="b t" onClick={retry}>
            Volver a intentar
          </button>
        )}
      </div>
    </div>
  );
}

export function ProblemNotice({ problem, retry }: { problem: Problem; retry: () => void }) {
  if (problem.kind === 'failed') {
    return (
      <FailureNotice
        title="No se ha podido leer la biblioteca"
        failure={problem.failure}
        retry={retry}
      />
    );
  }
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
        <button type="button" className="b t" onClick={retry}>
          Probar ahora
        </button>
      </div>
    </div>
  );
}

export function WarningNotice({ warnings }: { warnings: Warning[] }) {
  // The same warning comes with every page.
  const unique = new Map(warnings.map((one) => [`${one.code} ${one.message}`, one]));
  if (unique.size === 0) return null;
  return (
    <div className="aviso ojo" role="status">
      <Icon name="warning" />
      <div>
        <h2>Aviso al leer la biblioteca</h2>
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
