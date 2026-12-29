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

const OF_STATUS: Readonly<Record<VideoItem['status'], State>> = {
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

export function facts(video: VideoItem): string {
  const render = video.latest_render;
  const version = render
    ? `Versión ${render.version} · ${length(render.duration_s)}`
    : 'Sin versión todavía';
  return `${KINDS[video.kind]} · ${version}`;
}
