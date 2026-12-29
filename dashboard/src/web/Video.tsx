// The screen of one video (design, «Vídeo»): the player, where it is, and its versions.
// Trimming, asking for a change, deciding and the checks come with later stories.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { Version, VideoDetail } from '../shared/api.js';
import type { Api, Warning } from './api.js';
import { Icon } from './Icon.js';
import { Loading } from './Library.js';
import { ProblemNotice, WarningNotice } from './Notices.js';
import { useFetch, type Ask } from './useFetch.js';
import { clock, frameOf, frameTime, length, rateOf, type Rate } from './video.js';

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

export function Video({
  api,
  project,
  videoId,
  back,
}: {
  api: Api;
  project: string;
  videoId: string;
  back: () => void;
}) {
  const [held, setHeld] = useState<{ video: VideoDetail; warnings: Warning[] } | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const ask = useMemo<Ask<VideoDetail>>(() => {
    const path = `/api/videos/${encodeURIComponent(videoId)}?${new URLSearchParams({ project })}`;
    return (signal) => api<VideoDetail>(path, signal);
  }, [api, project, videoId]);
  const keep = useCallback((video: VideoDetail, warnings: Warning[]) => {
    setHeld({ video, warnings });
    // The one being watched stays: a later answer does not change what is on the screen.
    setChosen((last) => last ?? video.versions[0]?.render_id ?? null);
  }, []);
  const title = useRef<HTMLHeadingElement>(null);
  const toTitle = useCallback(() => title.current?.focus(), []);
  const { problem, busy, retry, again } = useFetch(ask, keep, toTitle);
  useEffect(() => toTitle(), [toTitle]);

  const versions = held?.video.versions ?? [];
  const version = versions.find((one) => one.render_id === chosen) ?? versions[0];

  return (
    <div className="pad vid">
      <div className="cabecera">
        <button
          type="button"
          className="b atras"
          aria-label="Volver a la biblioteca"
          onClick={back}
        >
          <Icon name="back" />
        </button>
        <h1 ref={title} tabIndex={-1} className="clamp">
          {held?.video.title ?? (problem ? 'Vídeo' : 'Cargando el vídeo…')}
        </h1>
      </div>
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
            failed={again}
          />
          <Versions versions={versions} chosen={version} choose={setChosen} />
        </div>
      )}
    </div>
  );
}
