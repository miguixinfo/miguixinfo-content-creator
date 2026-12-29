// The page: where Miguel is, the menu and the library, which is what opens.
import { useCallback, useEffect, useMemo, useState } from 'react';

import { PANEL_NAME } from '../shared/api.js';
import type { Api, Result, Warning } from './api.js';
import { Icon } from './Icon.js';
import { Library, Loading } from './Library.js';
import { FailureNotice, ProblemNotice, WarningNotice } from './Notices.js';
import { loadProjects, together, type Project, type Projects } from './projects.js';
import { useFetch, type Ask } from './useFetch.js';

function Band({ projects, current }: { projects: Project[]; current: Project | undefined }) {
  const every = [...new Set(projects.flatMap((project) => project.handles))];
  return (
    <header className={`band ${current?.tone ?? 'pn'}`}>
      {(current || projects.length > 0) && (
        <span className="mono" aria-hidden="true">
          {current?.letter ?? projects.length}
        </span>
      )}
      <div className="donde">
        <strong>{current?.name ?? 'Todos los proyectos'}</strong>
        {(current || projects.length > 0) && <span>{together(current?.handles ?? every)}</span>}
      </div>
      {current?.paused && <span className="pausa">En pausa</span>}
    </header>
  );
}

function Menu() {
  return (
    <nav className="nav" aria-label="Secciones">
      <div className="brand">{PANEL_NAME}</div>
      <button type="button" disabled>
        <Icon name="decide" />
        Por decidir
        <small>No disponible aún</small>
      </button>
      <button type="button" aria-current="page">
        <Icon name="library" />
        Biblioteca
      </button>
      <button type="button" disabled>
        <Icon name="chat" />
        Conversación
        <small>No disponible aún</small>
      </button>
    </nav>
  );
}

function Expired() {
  return (
    <div className="pad caducada">
      <h1>La sesión ha caducado</h1>
      <p>
        El panel cierra la sesión a las 12 horas para que nadie más pueda usarlo. No se ha perdido
        nada: tus recortes, cambios y aprobaciones están guardados.
      </p>
      <p>Para volver a entrar, abre otra vez el icono del panel en este ordenador.</p>
      <p className="s">
        Código para el agente: <span className="m">SESSION_EXPIRED</span>
      </p>
    </div>
  );
}

export function App({ entering, api }: { entering: Promise<boolean>; api: Api }) {
  const [inside, setInside] = useState<boolean | null>(null);
  const [expired, setExpired] = useState(false);
  const [found, setFound] = useState<(Projects & { warnings: Warning[] }) | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);

  useEffect(() => {
    void entering.then(setInside);
  }, [entering]);

  const guarded = useCallback(
    async <Data,>(path: string, signal: AbortSignal): Promise<Result<Data>> => {
      const result = await api<Data>(path, signal);
      if (result.kind === 'expired') setExpired(true);
      return result;
    },
    [api],
  );
  const ask = useMemo<Ask<Projects> | null>(
    () => (inside ? (signal) => loadProjects(guarded, signal) : null),
    [guarded, inside],
  );
  const keep = useCallback((data: Projects, warnings: Warning[]) => {
    setFound({ ...data, warnings });
  }, []);
  const { problem, retry } = useFetch(ask, keep);

  const projects = found?.projects ?? [];
  const current = projects.find((project) => project.id === chosen) ?? projects[0];
  const out = expired || inside === false;

  return (
    <div className={out ? 'shell fuera' : 'shell'}>
      <Band projects={projects} current={out ? undefined : current} />
      <main>
        {out ? (
          <Expired />
        ) : (
          <div className="pad">
            {problem && <ProblemNotice problem={problem} retry={retry} />}
            {!found && !problem ? (
              <>
                <h1>Cargando la biblioteca…</h1>
                <Loading />
              </>
            ) : (
              <h1>Biblioteca</h1>
            )}
            {found && (
              <>
                {found.failures[0] && (
                  <FailureNotice
                    title="No se han podido leer las cuentas"
                    failure={found.failures[0]}
                    retry={retry}
                  />
                )}
                <WarningNotice warnings={found.warnings} />
                {projects.length === 0 && <p>Todavía no hay ningún proyecto.</p>}
                <div role="group" aria-label="Proyecto" className="selector">
                  {projects.map((project) => (
                    <button
                      key={project.id}
                      type="button"
                      className={`ver ${project.tone}`}
                      aria-pressed={project === current}
                      onClick={() => setChosen(project.id)}
                    >
                      <span className="tag" aria-hidden="true">
                        {project.letter}
                      </span>
                      <span>
                        <strong>{project.name}</strong>
                        <span className="s">{together(project.handles)}</span>
                      </span>
                    </button>
                  ))}
                </div>
                {current && <Library key={current.id} api={guarded} project={current.id} />}
              </>
            )}
          </div>
        )}
      </main>
      {!out && <Menu />}
    </div>
  );
}
