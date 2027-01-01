// The screen of one video (design, «Vídeo»): the player, where it is, and its versions.
// Asking for a change and the checks come with later stories.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { Job, Version, VideoDetail } from '../shared/api.js';
import type { Api, Failure, Warning } from './api.js';
import { Deciding, type Missed, type Settled } from './Deciding.js';
import { Icon } from './Icon.js';
import { Loading } from './Library.js';
import { active, type Jobs } from './jobs.js';
import { FailureNotice, ProblemNotice, WarningNotice } from './Notices.js';
import { Obstacles } from './Obstacles.js';
import type { Project } from './projects.js';
import { LastTrim, MarksOf, Running, TrimButton, Trims } from './Trimming.js';
import { partOf, wholeOf, type Marks } from './trim.js';
import { useFetch, type Ask } from './useFetch.js';
import {
  clock,
  frameOf,
  frameTime,
  length,
  OF_STATUS,
  rateOf,
  STATES,
  type Rate,
} from './video.js';

const KIND: Readonly<Record<Version['kind'], string>> = { preview: 'Prueba', final: 'Final' };
const DATE = new Intl.DateTimeFormat('es-ES', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
});

const dateOf = (created: string | null) =>
  created === null ? 'Sin fecha' : DATE.format(new Date(created));

/** The address of the media of a version: identifiers, never a path. */
const media = (project: string, render: string) =>
  `/media/${render}?${new URLSearchParams({ project })}`;

// `MediaError.MEDIA_ERR_NETWORK`: the browser had begun to read it.
const NETWORK_ERROR = 2;
// Just inside the first frame, so that rounding does not show the one before.
const INTO_PART_S = 0.0001;

function Player({
  project,
  version,
  others,
  retried,
  retry,
  failed,
  loaded,
  marks,
  mark,
  marking,
}: {
  project: string;
  version: Version;
  /** There are more versions to choose. */
  others: boolean;
  /** This player takes the place of one that failed. */
  retried: boolean;
  retry: () => void;
  /** Told when it cannot be played. */
  failed: () => void;
  /** Told when it can. */
  loaded: () => void;
  /** The part that would be kept; null when this version is not one to trim. */
  marks: Marks | null;
  mark: (marks: Marks) => void;
  /** They can be moved now. */
  marking: boolean;
}) {
  const player = useRef<HTMLVideoElement>(null);
  const [instant, setInstant] = useState(0);
  // `format` only when the file does arrive and the browser still cannot play it.
  const [fault, setFault] = useState<'load' | 'format' | null>(null);
  const broken = fault !== null;
  const rate = rateOf(version.frame_rate);
  const read = () => setInstant(player.current?.currentTime ?? 0);
  const [repeating, setRepeating] = useState(false);
  const part = marks && partOf(marks, version);
  const kept = part && part.kind !== 'wrong' ? part : null;
  const [from, to] = [kept?.from ?? 0, kept?.to ?? 0];
  const looping = repeating && kept !== null;
  // At the pace of the screen: `timeupdate` comes four times a second, which is too late.
  useEffect(() => {
    if (!looping) return undefined;
    let next = requestAnimationFrame(function look() {
      const video = player.current;
      if (video && !video.paused && (video.currentTime >= to || video.currentTime < from - 0.05)) {
        video.currentTime = from + INTO_PART_S;
      }
      next = requestAnimationFrame(look);
    });
    return () => cancelAnimationFrame(next);
  }, [looping, from, to]);

  function play() {
    const video = player.current;
    if (!video) return;
    video.currentTime = from + INTO_PART_S;
    // It may be refused, or cut by the next order: the player shows what it does.
    void Promise.resolve(video.play()).catch(() => {});
  }
  // The button that was pressed has gone with the player that failed.
  useEffect(() => {
    if (retried) player.current?.focus();
  }, [retried]);

  function fail(error: MediaError | null) {
    setFault('load');
    failed();
    if (error?.code === NETWORK_ERROR) return;
    // The element does not say what the panel answered: its headers are asked for.
    void fetch(media(project, version.render_id), { method: 'HEAD' }).then(
      (response) => {
        if (response.ok) setFault('format');
      },
      () => {},
    );
  }

  function step(by: number, { frames, seconds }: Rate) {
    const video = player.current;
    if (!video) return;
    video.pause();
    const rate = { frames, seconds };
    // The length of the file, once it is known; until then, the one of the manifest.
    const whole = Number.isFinite(video.duration) ? video.duration : version.duration_s;
    const last = Math.max(Math.ceil((whole * frames) / seconds - 0.001) - 1, 0);
    // At the very end the instant is past the last frame, which is the one that is seen.
    const now = Math.min(frameOf(video.currentTime, rate), last);
    const to = Math.min(Math.max(now + by, 0), last);
    video.currentTime = frameTime(to, rate);
    read();
  }

  return (
    <>
      {broken ? (
        <div className="player sin">
          <Icon name="warning" />
          <div role="status">
            {fault === 'format' ? (
              <p>No se puede reproducir la versión {version.version}.</p>
            ) : (
              <p>No se ha podido cargar la versión {version.version}.</p>
            )}
            {(fault === 'format' || others) && (
              <p className="s">
                {fault === 'format' && 'Este navegador no puede abrir su archivo. '}
                {others && 'Las demás versiones siguen aquí.'}
              </p>
            )}
          </div>
          <button type="button" className="b" onClick={retry}>
            Volver a intentar
          </button>
        </div>
      ) : (
        <video
          ref={player}
          className="player"
          src={media(project, version.render_id)}
          aria-label={`Versión ${version.version}`}
          controls
          // Where it already is in the order of the keyboard: said so that it can be focused.
          tabIndex={0}
          controlsList="nodownload"
          playsInline
          preload="metadata"
          onLoadedMetadata={loaded}
          onTimeUpdate={read}
          onSeeking={read}
          onSeeked={read}
          onEnded={() => {
            if (looping) play();
          }}
          onError={(event) => fail(event.currentTarget.error)}
        />
      )}
      <div className="lado">
        {!broken && (
          <p className="instante" data-testid="instante">
            {clock(instant)} <span className="s">de {length(version.duration_s)}</span>
          </p>
        )}
        <div className="pasos">
          <button
            type="button"
            className="b"
            aria-label="−1 fot., un fotograma atrás"
            aria-describedby={rate ? undefined : 'sin-cadencia'}
            disabled={broken || !rate}
            onClick={() => rate && step(-1, rate)}
          >
            −1 fot.
          </button>
          <button
            type="button"
            className="b"
            aria-label="+1 fot., un fotograma adelante"
            aria-describedby={rate ? undefined : 'sin-cadencia'}
            disabled={broken || !rate}
            onClick={() => rate && step(1, rate)}
          >
            +1 fot.
          </button>
        </div>
        {marks && (
          <button
            type="button"
            className="b"
            aria-pressed={looping}
            disabled={broken || !kept}
            onClick={() => {
              setRepeating(!looping);
              if (looping) player.current?.pause();
              else play();
            }}
          >
            Repetir tramo
          </button>
        )}
        {!rate && (
          <p className="s" id="sin-cadencia">
            Esta versión no guarda su cadencia: no se puede avanzar fotograma a fotograma.
          </p>
        )}
        <p>
          <strong>Versión {version.version}</strong>
          <span className="s">
            {KIND[version.kind]}
            {version.latest_final && ', la última'}
          </span>
        </p>
      </div>
      {marks && (
        <MarksOf
          version={version}
          marks={marks}
          set={mark}
          disabled={broken || !marking}
          instant={() => player.current?.currentTime ?? instant}
        />
      )}
    </>
  );
}

/** The player of one version, made anew each time it is tried again. */
function Attempts(props: Omit<Parameters<typeof Player>[0], 'retried' | 'retry'>) {
  const [tries, setTries] = useState(0);
  return (
    <Player key={tries} {...props} retried={tries > 0} retry={() => setTries((last) => last + 1)} />
  );
}

/** «Recorte de v3» (E10-REQ-04.11). */
function originOf({ parent_render_id: parent }: Version, versions: Version[]): string {
  const source = versions.find((version) => version.render_id === parent);
  return source ? `Recorte de v${source.version}` : 'Recorte';
}

function Versions({
  versions,
  chosen,
  choose,
}: {
  versions: Version[];
  chosen: Version;
  choose: (render: string) => void;
}) {
  return (
    <section className="vers" aria-labelledby="versiones">
      <h2 id="versiones">Versiones</h2>
      {versions.map((version) => (
        <button
          key={version.render_id}
          type="button"
          className="ver"
          aria-pressed={version === chosen}
          onClick={() => choose(version.render_id)}
        >
          <span>
            <strong>v{version.version}</strong> {length(version.duration_s)}
          </span>
          <span className="s">{KIND[version.kind]}</span>
          {version.parent_render_id && <span className="s">{originOf(version, versions)}</span>}
          <span className="s">{dateOf(version.created_at)}</span>
          {version.approved && <span className="marca bien">Aprobada</span>}
          {version.latest_final && <span className="marca">Última final</span>}
        </button>
      ))}
    </section>
  );
}

interface Shown {
  video: VideoDetail;
  warnings: Warning[];
}

const UNANSWERED: Failure = {
  code: 'CONNECTION_LOST',
  message: 'El panel no ha contestado: no se sabe si el recorte ha empezado.',
  hint: 'Mira los recortes de este vídeo antes de repetirlo.',
  exitCode: null,
};

const CANCELLED = 'Recorte cancelado.';

/** Whether what Miguel would decide about is the same. */
function sameToDecide(one: VideoDetail, other: VideoDetail): boolean {
  const facts = ({ status, versions }: VideoDetail) =>
    JSON.stringify([
      status,
      versions[0]?.render_id,
      versions.find((version) => version.latest_final)?.render_id,
      versions.find((version) => version.approved)?.render_id,
    ]);
  return facts(one) === facts(other);
}

/** It has changed while Miguel looked at it: he sees what is new before deciding (12.2). */
function Changed({ now, before, see }: { now: VideoDetail; before: VideoDetail; see: () => void }) {
  const newest = now.versions[0];
  const version = newest && newest.render_id !== before.versions[0]?.render_id ? newest : null;
  return (
    <div className="aviso ojo" role="status">
      <Icon name="warning" />
      <div>
        <h2>Este vídeo ha cambiado mientras lo mirabas</h2>
        {version ? (
          <p>Acaba de llegar la versión {version.version}. Mírala antes de decidir.</p>
        ) : (
          <p>Ahora está así: {STATES[OF_STATUS[now.status]].word}. Míralo antes de decidir.</p>
        )}
        <button type="button" className="b t" onClick={see}>
          {version ? `Ver la versión ${version.version}` : 'Ver cómo está'}
        </button>
      </div>
    </div>
  );
}

export function Video({
  api,
  project,
  owner,
  videoId,
  back,
  backTo,
  changed,
  unsure,
  ownerless,
  ownerBusy,
  touch,
  say,
  missed,
  next,
  jobs,
}: {
  api: Api;
  project: string;
  /** Undefined until the projects are read: nothing is decided without saying for whom. */
  owner: Project | undefined;
  videoId: string;
  back: () => void;
  /** Where `back` goes, as it is said. */
  backTo: string;
  /** Another number when the video has changed: it is read again. */
  changed: number;
  /** The panel does not answer, or does not see what changes. */
  unsure: boolean;
  /** It is known that there is no way to say for whom it is. */
  ownerless: boolean;
  /** Its accounts are being read again. */
  ownerBusy: boolean;
  /** Tells the rest of the page that the video has changed. */
  touch: () => void;
  say: (text: string) => void;
  missed: (missed: Missed) => void;
  /** To what is still waiting. */
  next: () => void;
  jobs: Jobs;
}) {
  const [held, setHeld] = useState<Shown | null>(null);
  // What there is now, when it is not what is on the screen.
  const [incoming, setIncoming] = useState<Shown | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  // The versions that could not be played, until they are.
  const [broken, setBroken] = useState<ReadonlySet<string>>(new Set());
  const shown = useRef<Shown | null>(null);
  const deciding = useRef(false);
  // The change that is coming is the one that Miguel has just made.
  const own = useRef<boolean | 'trim'>(false);
  // What the marks were moved to, and of which version: another one starts whole.
  const [moved, setMoved] = useState<(Marks & { render: string }) | null>(null);
  // A trim that could not be asked for, or of which nobody knows.
  const [refused, setRefused] = useState<Failure | null>(null);
  const [asking, setAsking] = useState(false);
  const mine = jobs.all.filter((job) => job.project_id === project && job.video_id === videoId);
  const working = mine.find(active) ?? null;
  const trimming = useRef(false);
  // One was cancelled, and what there is now has not been read: it may have left a version.
  const cancelled = useRef(false);
  const ask = useMemo<Ask<VideoDetail>>(() => {
    const path = `/api/videos/${encodeURIComponent(videoId)}?${new URLSearchParams({ project })}`;
    return (signal) => {
      // `changed` is in the question only to ask it again.
      void changed;
      return api<VideoDetail>(path, signal);
    };
  }, [api, project, videoId, changed]);
  const show = useCallback((now: Shown) => {
    shown.current = now;
    setHeld(now);
    setIncoming(null);
  }, []);
  const keep = useCallback(
    (video: VideoDetail, warnings: Warning[]) => {
      const now = { video, warnings };
      const before = shown.current;
      if (!before) {
        show(now);
        setChosen(video.versions[0]?.render_id ?? null);
      } else if (own.current || sameToDecide(before.video, video)) {
        // What Miguel has just had made is what he wants to see.
        if (own.current === 'trim') setChosen(video.versions[0]?.render_id ?? null);
        own.current = false;
        if (cancelled.current) say(`${CANCELLED} No se ha creado ninguna versión.`);
        show(now);
      } else if (!deciding.current && !trimming.current) {
        // With an order on its way, what it leaves is read when it ends.
        setIncoming(now);
      }
      if (!trimming.current) cancelled.current = false;
    },
    [show, say],
  );
  const title = useRef<HTMLHeadingElement>(null);
  const toTitle = useCallback(() => title.current?.focus(), []);
  const { problem, busy, retry, again } = useFetch(ask, keep, toTitle);
  useEffect(() => toTitle(), [toTitle]);
  const settled = useCallback(
    ({ done }: Settled) => {
      own.current = done;
      touch();
    },
    [touch],
  );

  // How the trims that were running here have ended. Read while they are, and once.
  const running = useRef(new Set<string>());
  const { all } = jobs;
  useEffect(() => {
    for (const job of all) {
      if (job.project_id !== project || job.video_id !== videoId) continue;
      if (active(job)) running.current.add(job.job_id);
      else if (running.current.delete(job.job_id)) {
        const source = shown.current?.video.versions.find(
          (version) => version.render_id === job.render_id,
        );
        own.current = job.state === 'done' ? 'trim' : false;
        if (job.state === 'done' && job.made !== null) {
          say(`Versión ${job.made} lista.${source ? ` La ${source.version} se conserva.` : ''}`);
        }
        cancelled.current = job.state === 'cancelled';
        if (cancelled.current) say(CANCELLED);
        // The button that had the focus is gone.
        if (document.activeElement === document.body) toTitle();
        // Whatever it was, what there is now is read: `mcc` may have finished in time.
        touch();
      }
    }
    trimming.current = running.current.size > 0;
  }, [all, project, videoId, say, touch, toTitle]);

  const versions = held?.video.versions ?? [];
  const version = versions.find((one) => one.render_id === chosen) ?? versions[0];
  const last = mine[0];
  const trimmable =
    held !== null &&
    version !== undefined &&
    version.latest_final &&
    held.video.kind === 'generated' &&
    (held.video.status === 'review' || held.video.status === 'approved');
  const marks =
    trimmable && version
      ? moved?.render === version.render_id
        ? { from: moved.from, to: moved.to }
        : wholeOf(version)
      : null;
  const stopped =
    unsure || incoming !== null || problem !== null || working !== null || asking || busy;

  async function trim(render: string, in_s: string, out_s: string) {
    if (stopped) return;
    setAsking(true);
    setRefused(null);
    // What was said of the one before is not true of this one.
    say('');
    const path = `/api/videos/${encodeURIComponent(videoId)}/trim`;
    const body = { project, render, in_s, out_s };
    // Not given up when the page moves on: it is asked for already.
    const result = await api<{ job: Job }>(path, new AbortController().signal, body);
    setAsking(false);
    if (result.kind === 'ok') jobs.hear(result.data.job);
    else if (result.kind === 'failed') setRefused(result.failure);
    else if (result.kind === 'offline') setRefused(UNANSWERED);
  }

  /** Whether it has been asked for. */
  async function cancel({ job_id }: Job): Promise<boolean> {
    const path = `/api/jobs/${job_id}/cancel`;
    const result = await api<{ job: Job }>(path, new AbortController().signal, {});
    if (result.kind === 'ok') jobs.hear(result.data.job);
    else if (result.kind === 'failed') setRefused(result.failure);
    return result.kind === 'ok';
  }

  const review = held && (held.video.status === 'review' || held.video.status === 'approved');

  return (
    <div className="pad vid">
      <div className="cabecera">
        <button type="button" className="b atras" aria-label={`Volver a ${backTo}`} onClick={back}>
          <Icon name="back" />
        </button>
        <h1 ref={title} tabIndex={-1} className="clamp">
          {held?.video.title ?? (problem ? 'Vídeo' : 'Cargando el vídeo…')}
        </h1>
      </div>
      {held && incoming && (
        <Changed
          now={incoming.video}
          before={held.video}
          see={() => {
            show(incoming);
            setChosen(incoming.video.versions[0]?.render_id ?? null);
            toTitle();
          }}
        />
      )}
      {problem && (
        <ProblemNotice
          problem={problem}
          title="No se ha podido leer el vídeo"
          retry={retry}
          busy={busy}
        />
      )}
      {held && <WarningNotice warnings={held.warnings} title="Aviso al leer el vídeo" />}
      {jobs.problem?.kind === 'failed' && (
        <WarningNotice
          warnings={[jobs.problem.failure]}
          title="No se han podido leer los recortes"
        />
      )}
      {!held && !problem && <Loading />}
      {refused && (
        <FailureNotice
          title={
            refused === UNANSWERED ? 'No se sabe si se ha recortado' : 'No se ha podido recortar'
          }
          failures={[{ of: 'Orden: mcc video trim', failure: refused }]}
        />
      )}
      {/* Only of the version that there still is: a newer one leaves it behind. */}
      {trimmable && last?.render_id === version?.render_id && last && version && (
        <LastTrim
          job={last}
          seen={jobs.seen.has(last.job_id)}
          version={version}
          disabled={stopped}
          again={() => void trim(last.render_id, last.in_s, last.out_s)}
        />
      )}
      {held && !version && (
        <div className="vacio">
          <h2>Este vídeo todavía no tiene ninguna versión.</h2>
          <p>Cuando el agente monte una, la verás aquí.</p>
        </div>
      )}
      {version && (
        <div className="visor">
          {/* A player of its own for each version: nothing of the one before stays. */}
          <Attempts
            key={version.render_id}
            project={project}
            version={version}
            others={versions.length > 1}
            failed={() => {
              setBroken((last) => new Set(last).add(version.render_id));
              again();
            }}
            marks={marks}
            mark={(now) => setMoved({ ...now, render: version.render_id })}
            marking={working === null && !asking}
            loaded={() =>
              setBroken((last) => new Set([...last].filter((one) => one !== version.render_id)))
            }
          />
          <Versions versions={versions} chosen={version} choose={setChosen} />
        </div>
      )}
      {review &&
        owner?.accounts.map((account, index) => (
          <Obstacles
            key={account}
            api={api}
            project={project}
            videoId={videoId}
            account={account}
            handle={owner.handles?.[index] ?? account}
            changed={changed}
          />
        ))}
      {held && <Trims jobs={mine} versions={versions} />}
      {held && version && owner && (
        <Deciding
          api={api}
          project={owner}
          video={held.video}
          version={version}
          blocked={unsure || incoming !== null || problem !== null || working !== null || asking}
          reading={busy || ownerBusy}
          broken={broken.has(version.render_id)}
          decidingRef={deciding}
          settled={settled}
          say={say}
          missed={missed}
          next={next}
          running={
            working && <Running key={working.job_id} job={working} cancel={() => cancel(working)} />
          }
          trimming={
            marks && (
              <TrimButton
                marks={marks}
                version={version}
                disabled={stopped || broken.has(version.render_id)}
                trim={() => {
                  const part = partOf(marks, version);
                  if (part.kind !== 'part') return;
                  void trim(version.render_id, part.from.toFixed(3), part.to.toFixed(3));
                }}
              />
            )
          }
        />
      )}
      {held && version && !owner && ownerless && (
        <div className="pie pn">
          <p>
            <strong>No se puede decidir</strong>
            <span className="s">No se sabe para qué cuenta es este vídeo.</span>
          </p>
        </div>
      )}
    </div>
  );
}
