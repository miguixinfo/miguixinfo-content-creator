// The screen of one video (design, «Vídeo»): the player, where it is, and its versions.
// Trimming, asking for a change and the checks come with later stories.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { Version, VideoDetail } from '../shared/api.js';
import type { Api, Warning } from './api.js';
import { Deciding, type Missed, type Settled } from './Deciding.js';
import { Icon } from './Icon.js';
import { Loading } from './Library.js';
import { ProblemNotice, WarningNotice } from './Notices.js';
import { Obstacles } from './Obstacles.js';
import type { Project } from './projects.js';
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

function Player({
  project,
  version,
  others,
  retried,
  retry,
  failed,
  loaded,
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
}) {
  const player = useRef<HTMLVideoElement>(null);
  const [instant, setInstant] = useState(0);
  // `format` only when the file does arrive and the browser still cannot play it.
  const [fault, setFault] = useState<'load' | 'format' | null>(null);
  const broken = fault !== null;
  const rate = rateOf(version.frame_rate);
  const read = () => setInstant(player.current?.currentTime ?? 0);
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
  const own = useRef(false);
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
        own.current = false;
        show(now);
      } else if (!deciding.current) {
        // With an order on its way, what it leaves is read when it ends.
        setIncoming(now);
      }
    },
    [show],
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

  const versions = held?.video.versions ?? [];
  const version = versions.find((one) => one.render_id === chosen) ?? versions[0];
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
      {!held && !problem && <Loading />}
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
      {held && version && owner && (
        <Deciding
          api={api}
          project={owner}
          video={held.video}
          version={version}
          blocked={unsure || incoming !== null || problem !== null}
          reading={busy || ownerBusy}
          broken={broken.has(version.render_id)}
          decidingRef={deciding}
          settled={settled}
          say={say}
          missed={missed}
          next={next}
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
