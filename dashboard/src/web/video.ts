// The words of the panel for a video (design, «Estados de un vídeo»).
import type { VideoItem } from '../shared/api.js';

export type State = 'draft' | 'changing' | 'review' | 'approved' | 'rejected' | 'archived';

// «Programado» and «Publicado» are not here: no order of `mcc` says them yet.
export const STATES: Readonly<Record<State, { word: string; style: string }>> = {
  draft: { word: 'Borrador', style: 'gris' },
  changing: { word: 'Cambiándose', style: 'lleno' },
  review: { word: 'En revisión', style: 'rev lleno' },
  approved: { word: 'Aprobado', style: 'bien' },
  rejected: { word: 'Rechazado', style: 'mal' },
  archived: { word: 'Archivado', style: 'gris' },
};

export const OF_STATUS: Readonly<Record<VideoItem['status'], State>> = {
  idea: 'draft',
  script: 'draft',
  production: 'changing',
  render: 'changing',
  review: 'review',
  approved: 'approved',
  rejected: 'rejected',
  archived: 'archived',
};

export function stateOf(video: VideoItem): State {
  return OF_STATUS[video.status];
}

const KINDS: Readonly<Record<VideoItem['kind'], string>> = {
  generated: 'Generado',
  footage: 'Material real',
};

/** `0:24`. */
export function length(seconds: number): string {
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/** `frames` every `seconds`: a rate is a fraction, never a rounded number. */
export interface Rate {
  frames: number;
  seconds: number;
}

/** Of `30` or `30000/1001`; null if it is not written like that. */
export function rateOf(written: string | null): Rate | null {
  const parts = /^([1-9][0-9]*)(?:\/([1-9][0-9]*))?$/.exec(written ?? '');
  return parts ? { frames: Number(parts[1]), seconds: Number(parts[2] ?? '1') } : null;
}

// Just past the start of a frame: at the very start, rounding could show the one before.
const INTO_FRAME_S = 0.0001;
// A browser may give an instant a few microseconds short of the frame it is in.
const SHORT_BY_FRAMES = 0.001;

/** The frame that is seen at an instant, the first one being 0. */
export function frameOf(instant: number, { frames, seconds }: Rate): number {
  return Math.floor((instant * frames) / seconds + SHORT_BY_FRAMES);
}

/** Where to go to see that frame. */
export function frameTime(frame: number, { frames, seconds }: Rate): number {
  return (frame * seconds) / frames + INTO_FRAME_S;
}

/** `0:05,000`: cut, not rounded, so that a second is not said before it is reached. */
export function clock(instant: number): string {
  const all = Math.floor(instant * 1000 + 0.001);
  const [minutes, seconds] = [Math.floor(all / 60_000), Math.floor(all / 1000) % 60];
  return `${minutes}:${String(seconds).padStart(2, '0')},${String(all % 1000).padStart(3, '0')}`;
}

export function facts(video: VideoItem): string {
  const render = video.latest_render;
  const version = render
    ? `Versión ${render.version} · ${length(render.duration_s)}`
    : 'Sin versión todavía';
  return `${KINDS[video.kind]} · ${version}`;
}
