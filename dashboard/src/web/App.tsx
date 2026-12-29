// The page: where Miguel is, the menu, the library, which is what opens, and the video that
// is opened from it.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { PANEL_NAME } from '../shared/api.js';
import type { Api, Result, Warning } from './api.js';
import { Icon } from './Icon.js';
import { Library, Loading } from './Library.js';
import { FailureNotice, ProblemNotice, WarningNotice } from './Notices.js';
import { loadProjects, together, type Project, type Projects } from './projects.js';
import { PROJECT_KEY } from './session.js';
import { useFetch, type Ask } from './useFetch.js';
import { useOpenVideo } from './useOpenVideo.js';
import { Video } from './Video.js';

function Band({ projects, current }: { projects: Project[]; current: Project | undefined }) {
  const every = projects.some((project) => project.handles === null)
    ? null
    : [...new Set(projects.flatMap((project) => project.handles ?? []))];
  const mono = current ? current.letter : projects.length || null;
  return (
    <header className={`band ${current?.tone ?? 'pn'}`}>
      {mono !== null && (
        <span className="mono" aria-hidden="true">
          {mono}
        </span>
      )}
      <div className="donde">
        <strong>{current?.name ?? 'Todos los proyectos'}</strong>
        {(current || projects.length > 0) && (
          <span>{together(current ? current.handles : every)}</span>
        )}
      </div>
      {current?.paused && <span className="pausa">En pausa</span>}
    </header>
  );
}

function Menu({ library }: { library: () => void }) {
  return (
    <nav className="nav" aria-label="Secciones">
      <div className="brand">{PANEL_NAME}</div>
      <button type="button" disabled>
        <Icon name="decide" />
        Por decidir
        <small>No disponible aún</small>
      </button>
      <button type="button" aria-current="page" onClick={library}>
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

// The words of the design. Its button, «Reanudar el proyecto», changes things: not yet.
function Paused({ project }: { project: Project }) {
  const where = project.handles?.length
    ? `No se publica nada en ${together(project.handles)} hasta que lo reanudes. `
    : '';
  return (
    <div className="aviso ojo" role="status">
      <Icon name="warning" />
      <div>
        <h2>{project.name} está en pausa</h2>
        <p>{where}Puedes ver, recortar y aprobar vídeos.</p>
      </div>
    </div>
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
  const [chosen, setChosen] = useState(() => window.sessionStorage.getItem(PROJECT_KEY));
  // Where the focus goes when what was being retried is there: the notice is gone.
  const title = useRef<HTMLHeadingElement>(null);
  const toTitle = useCallback(() => title.current?.focus(), []);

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
  const recovered = useCallback(
    (data: Projects) => {
      if (data.failures.length === 0) toTitle();
    },
    [toTitle],
  );
  const { problem, busy, retry } = useFetch(ask, keep, recovered);

  const { opened, open, close } = useOpenVideo(toTitle);

  const projects = found?.projects ?? [];
  const current = projects.find((project) => project.id === chosen) ?? projects[0];
  const out = expired || inside === false;
  const watched = opened && projects.find((project) => project.id === opened.project);

  return (
    <div className={out ? 'shell fuera' : opened ? 'shell en-video' : 'shell'}>
      <Band
        projects={projects}
        current={out ? undefined : opened ? (watched ?? undefined) : current}
      />
      <main>
        {out ? (
          <Expired />
        ) : (
          <>
            {opened && inside && (
              <Video
                key={`${opened.project}/${opened.video}`}
                api={guarded}
                project={opened.project}
                videoId={opened.video}
                back={close}
              />
            )}
            {/* It stays as it was left, with its filter and its pages, to come back to it. */}
            <div className="pad" hidden={opened !== null}>
              {problem && <ProblemNotice problem={problem} retry={retry} busy={busy} />}
              {current?.paused && <Paused project={current} />}
              {!found && !problem ? (
                <>
                  <h1>Cargando la biblioteca…</h1>
                  <Loading />
                </>
              ) : (
                <h1 ref={title} tabIndex={-1}>
                  Biblioteca
                </h1>
              )}
              {found && (
                <>
                  {found.failures.length > 0 && (
                    <FailureNotice
                      title="No se han podido leer las cuentas"
                      failures={found.failures}
                      retry={retry}
                      busy={busy}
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
                        onClick={() => {
                          window.sessionStorage.setItem(PROJECT_KEY, project.id);
                          setChosen(project.id);
                        }}
                      >
                        {project.letter && (
                          <span className="tag" aria-hidden="true">
                            {project.letter}
                          </span>
                        )}
                        <span>
                          <strong>{project.name}</strong>
                          <span className="s">{together(project.handles)}</span>
                        </span>
                      </button>
                    ))}
                  </div>
                  {current && (
                    <Library
                      key={current.id}
                      api={guarded}
                      project={current.id}
                      recovered={toTitle}
                      open={(video, from) => open({ project: current.id, video }, from)}
                    />
                  )}
                </>
              )}
            </div>
          </>
        )}
      </main>
      {!out && <Menu library={close} />}
    </div>
  );
}
