// The page: where Miguel is, the menu, what waits for him, which is what opens, the library
// and the video that is opened from either.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { PANEL_NAME } from '../shared/api.js';
import type { Api, Listen, Result, Warning } from './api.js';
import type { Missed } from './Deciding.js';
import { Icon } from './Icon.js';
import { Library, Loading } from './Library.js';
import { FailureNotice, LostContext, LostNotice, ProblemNotice, WarningNotice } from './Notices.js';
import { loadProjects, together, type Project, type Projects } from './projects.js';
import { useJobs } from './jobs.js';
import { useQueue, Waiting, waiting } from './Queue.js';
import { PROJECT_KEY, SECTION_KEY } from './session.js';
import { useChanges } from './useChanges.js';
import { useFetch, type Ask, type Problem } from './useFetch.js';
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

type Section = 'decide' | 'library';
const TITLES: Readonly<Record<Section, string>> = {
  decide: 'Por decidir',
  library: 'la biblioteca',
};
// How long a short notice stays (design, «Reglas que no se ven en el dibujo»).
const SAID_MS = 4000;

function Menu({
  section,
  go,
  count,
}: {
  section: Section;
  go: (section: Section) => void;
  /** What is waiting; null until it is known. */
  count: number | null;
}) {
  return (
    <nav className="nav" aria-label="Secciones">
      <div className="brand">{PANEL_NAME}</div>
      <button
        type="button"
        aria-current={section === 'decide' ? 'page' : undefined}
        onClick={() => go('decide')}
      >
        <Icon name="decide" />
        Por decidir
        {count !== null && count > 0 && <span className="num">{count}</span>}
      </button>
      <button
        type="button"
        aria-current={section === 'library' ? 'page' : undefined}
        onClick={() => go('library')}
      >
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

export function App({
  entering,
  api,
  listen,
}: {
  entering: Promise<boolean>;
  api: Api;
  /** Tells what changes outside the page; without it, nothing is told. */
  listen?: Listen;
}) {
  const [inside, setInside] = useState<boolean | null>(null);
  const [expired, setExpired] = useState(false);
  const [found, setFound] = useState<(Projects & { warnings: Warning[] }) | null>(null);
  const [chosen, setChosen] = useState(() => window.sessionStorage.getItem(PROJECT_KEY));
  const [section, setSection] = useState<Section>(() =>
    window.sessionStorage.getItem(SECTION_KEY) === 'library' ? 'library' : 'decide',
  );
  // The library is not read until it is looked at, and then it stays as it was left.
  const [visited, setVisited] = useState(section === 'library');
  const [said, setSaid] = useState<string | null>(null);
  // The order that failed when Miguel had already left its video.
  const [missed, setMissed] = useState<Missed | null>(null);
  // Where the focus goes when what was being retried is there: the notice is gone.
  const title = useRef<HTMLHeadingElement>(null);
  const toTitle = useCallback(() => title.current?.focus(), []);

  useEffect(() => {
    void entering.then(setInside);
  }, [entering]);

  const guarded = useCallback(
    async <Data,>(...asked: Parameters<Api>): Promise<Result<Data>> => {
      const result = await api<Data>(...asked);
      if (result.kind === 'expired') setExpired(true);
      return result;
    },
    [api],
  );
  const { opened, open, close } = useOpenVideo(toTitle);
  const expire = useCallback(() => setExpired(true), []);
  const live = inside === true && !expired;
  const [reread, setReread] = useState(0);
  const jobs = useJobs(live ? guarded : null, reread);
  const changes = useChanges(live && listen ? listen : null, expire, jobs.hear);
  // What was told while there was no stream was told to nobody.
  if (changes.every !== reread) setReread(changes.every);
  const queue = useQueue(live ? guarded : null, changes.of());

  // The projects and their accounts are read again with everything else, for each video that
  // is opened, and when something is waiting in a project that is not among them.
  const strange = (queue.items ?? [])
    .map((item) => item.project_id)
    .find((id) => found !== null && !found.projects.some((one) => one.id === id));
  const asked = [changes.every, opened?.video, strange].join(' ');
  const ask = useMemo<Ask<Projects> | null>(
    () =>
      inside
        ? (signal) => {
            // `asked` is in the question only to ask it again.
            void asked;
            return loadProjects(guarded, signal);
          }
        : null,
    [guarded, inside, asked],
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

  useEffect(() => {
    if (said === null) return undefined;
    const timer = setTimeout(() => setSaid(null), SAID_MS);
    return () => clearTimeout(timer);
  }, [said]);

  /** To a section, out of the video if there is one. `left` is what takes the focus there. */
  function go(to: Section) {
    window.sessionStorage.setItem(SECTION_KEY, to);
    setSection(to);
    if (to === 'library') setVisited(true);
    setSaid(null);
    setMissed(null);
    close(to !== section);
  }

  const projects = found?.projects ?? [];
  const current = projects.find((project) => project.id === chosen) ?? projects[0];
  const out = expired || inside === false;
  const watched = opened && projects.find((project) => project.id === opened.project);

  /** To what is still waiting; what has just been decided is not there any more. */
  function next() {
    window.sessionStorage.setItem(SECTION_KEY, 'decide');
    setSection('decide');
    close(true);
  }
  const count = queue.items?.length ?? null;
  const everywhere = section === 'decide';

  return (
    <LostContext value={changes.lost}>
      <div className={out ? 'shell fuera' : opened ? 'shell en-video' : 'shell'}>
        <Band
          projects={projects}
          current={
            out || (!opened && everywhere) ? undefined : opened ? (watched ?? undefined) : current
          }
        />
        <main>
          {out ? (
            <Expired />
          ) : (
            <>
              {(changes.lost || changes.blind) && (
                <div className="pad siempre">
                  {changes.lost ? (
                    <LostNotice retry={changes.retry} busy={changes.busy} />
                  ) : (
                    <WarningNotice
                      title="El panel no ve los cambios"
                      warnings={[
                        {
                          code: changes.blind ?? '',
                          message:
                            'mcc no contesta. Hasta que vuelva no se ve lo que cambie fuera del panel y no se puede decidir.',
                        },
                      ]}
                    />
                  )}
                </div>
              )}
              {(missed || (opened && problem)) && (
                <div className="pad siempre">
                  {missed && <FailureNotice title={missed.title} failures={[missed]} />}
                  {opened && problem && (
                    <ProblemNotice
                      problem={problem}
                      title="No se han podido leer los proyectos"
                      retry={retry}
                      busy={busy}
                    />
                  )}
                </div>
              )}
              {opened && inside && (
                <Video
                  key={`${opened.project}/${opened.video}`}
                  api={guarded}
                  project={opened.project}
                  owner={watched ?? undefined}
                  videoId={opened.video}
                  back={() => close()}
                  backTo={TITLES[section]}
                  changed={changes.of(opened.project, opened.video)}
                  unsure={changes.lost || changes.blind !== null}
                  ownerless={!watched && !busy}
                  ownerBusy={busy}
                  touch={() => changes.touch(opened.project, opened.video)}
                  say={setSaid}
                  missed={setMissed}
                  next={next}
                  jobs={jobs}
                />
              )}
              {everywhere && (
                <div className="pad" hidden={opened !== null}>
                  {(problem ?? queue.problem) && (
                    <ProblemNotice
                      problem={(problem ?? queue.problem) as Problem}
                      title="No se ha podido leer lo que tienes por decidir"
                      retry={() => {
                        if (problem) retry();
                        if (queue.problem) queue.retry();
                      }}
                      busy={problem ? busy : queue.busy}
                    />
                  )}
                  <h1 ref={title} tabIndex={-1}>
                    {found && queue.items
                      ? waiting(queue.items.length)
                      : problem || queue.problem
                        ? 'Por decidir'
                        : 'Cargando lo que tienes por decidir…'}
                  </h1>
                  {found && found.failures.length > 0 && (
                    <FailureNotice
                      title="No se han podido leer las cuentas"
                      failures={found.failures}
                      retry={retry}
                      busy={busy}
                    />
                  )}
                  <WarningNotice
                    title="Aviso al leer lo que tienes por decidir"
                    warnings={[...(found?.warnings ?? []), ...queue.warnings]}
                  />
                  {(!found || !queue.items) && !problem && !queue.problem && <Loading />}
                  {found && count === 0 && (
                    <>
                      <p>
                        Cuando el agente termine un vídeo o necesite una respuesta tuya, aparecerá
                        aquí.
                      </p>
                      <button type="button" className="b solo" onClick={() => go('library')}>
                        Ver la biblioteca
                      </button>
                    </>
                  )}
                  {found && queue.items && (
                    <Waiting
                      items={queue.items}
                      projects={projects}
                      open={(item, from) => {
                        setSaid(null);
                        setMissed(null);
                        open({ project: item.project_id, video: item.video_id }, from);
                      }}
                    />
                  )}
                </div>
              )}
              {/* It stays as it was left, with its filter and its pages, to come back to it. */}
              {visited && (
                <div className="pad" hidden={opened !== null || everywhere}>
                  {problem && <ProblemNotice problem={problem} retry={retry} busy={busy} />}
                  {current?.paused && <Paused project={current} />}
                  {!found && !problem ? (
                    <>
                      <h1>Cargando la biblioteca…</h1>
                      <Loading />
                    </>
                  ) : (
                    <h1 ref={section === 'library' ? title : undefined} tabIndex={-1}>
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
                          changed={changes.of(current.id)}
                          open={(video, from) => {
                            setSaid(null);
                            setMissed(null);
                            open({ project: current.id, video }, from);
                          }}
                        />
                      )}
                    </>
                  )}
                </div>
              )}
            </>
          )}
          <div className="toast" aria-live="polite">
            {said && <p>{said}</p>}
          </div>
        </main>
        {!out && <Menu section={section} go={go} count={count} />}
      </div>
    </LostContext>
  );
}
