// What stops a publication, in the words of Miguel, and who can solve it (E10-REQ-03.5). A
// code that is not here is shown with what `mcc` says of it.
type Who = 'tú' | 'el agente' | 'la red';

const IMPEDIMENTS: Readonly<Record<string, readonly [string, Who]>> = {
  store_paused: ['Todo está en pausa.', 'tú'],
  project_paused: ['El proyecto está en pausa.', 'tú'],
  project_archived: ['El proyecto está archivado.', 'tú'],
  project_unreadable: ['No se puede leer el proyecto.', 'el agente'],
  store_unidentified: ['El almacén no tiene identificador.', 'el agente'],
  history_unreadable: ['No se puede leer el historial.', 'el agente'],
  history_from_the_future: ['El historial tiene fechas del futuro.', 'el agente'],
  account_not_linked: ['La cuenta no es de este proyecto.', 'tú'],
  account_not_found: ['La cuenta no existe.', 'el agente'],
  account_unreadable: ['No se puede leer la cuenta.', 'el agente'],
  account_disabled: ['La cuenta está apagada.', 'tú'],
  credential_invalid: ['La red no acepta la clave de la cuenta.', 'tú'],
  timezone_invalid: ['La zona horaria de la cuenta no vale.', 'el agente'],
  platform_unsupported: ['Todavía no se puede publicar en esa red.', 'el agente'],
  video_unreadable: ['No se puede leer el vídeo.', 'el agente'],
  not_approved: ['El vídeo no está aprobado.', 'tú'],
  approval_missing: ['Falta tu aprobación.', 'tú'],
  approval_mismatch: ['Lo aprobado no es la última versión.', 'tú'],
  approval_revoked: ['La aprobación se retiró.', 'tú'],
  already_published: ['Ya se publicó.', 'el agente'],
  publication_unreadable: ['No se puede leer una publicación.', 'el agente'],
  render_missing: ['Falta el archivo del vídeo.', 'el agente'],
  render_outside: ['El archivo del vídeo no está en su sitio.', 'el agente'],
  render_unreadable: ['No se puede leer el archivo del vídeo.', 'el agente'],
  render_changed: ['El archivo del vídeo ha cambiado.', 'el agente'],
  quality_not_passed: ['No ha pasado el control de calidad.', 'el agente'],
  no_standing_authorization: ['Falta tu permiso para publicar en la cuenta.', 'tú'],
  authorization_revoked: ['El permiso para publicar se retiró.', 'tú'],
  authorization_superseded: ['Hay un permiso para publicar más nuevo.', 'tú'],
  state_changed: ['Algo ha cambiado mientras se comprobaba.', 'el agente'],
  publication_mismatch: ['La publicación es de otro vídeo o de otra cuenta.', 'el agente'],
  publication_sent: ['Ya se envió, o pudo enviarse.', 'el agente'],
  publication_text: ['El texto de la publicación no se puede usar.', 'el agente'],
  publication_render_not_approved: ['La publicación no lleva la versión aprobada.', 'el agente'],
  publication_file: ['No se puede usar el archivo de la publicación.', 'el agente'],
  duplicate_content: ['Ese vídeo ya está en otra publicación.', 'el agente'],
  source_required: ['Ese vídeo también va a otra cuenta: falta tu confirmación.', 'tú'],
  unidentified_publication: ['No consta qué archivo llevó otra publicación.', 'el agente'],
  duplicate_identity: ['Hay dos publicaciones con el mismo identificador.', 'el agente'],
  video_manifest_missing: ['Hay publicaciones de un vídeo que no está.', 'el agente'],
  not_scheduled: ['No tiene fecha.', 'el agente'],
  schedule_expired: ['Se pasó su hora.', 'el agente'],
};

// The limits of the network: what has to change is the publication or the video.
const RULES: Readonly<Record<string, string>> = {
  caption_empty: 'Le falta el texto.',
  caption_length: 'El texto es demasiado largo.',
  hashtags: 'Tiene demasiadas etiquetas.',
  duration: 'La red no admite esa duración.',
  aspect: 'La red no admite ese formato de imagen.',
  video_codec: 'La red no admite ese tipo de vídeo.',
  audio: 'Le falta el sonido.',
  size: 'El archivo es demasiado grande.',
  container: 'El archivo no se puede medir.',
  ai_label: 'Le falta la etiqueta de contenido de IA.',
};

export interface Obstacle {
  code: string;
  text: string;
  detail: string;
  /** Null when nobody knows: the code is not one of these. */
  who: Who | null;
}

export function impediment({ code, detail }: { code: string; detail: string }): Obstacle {
  const known = Object.hasOwn(IMPEDIMENTS, code) ? IMPEDIMENTS[code] : undefined;
  // What `mcc` says of a known one is for the agent: who, when and in which machine.
  return known
    ? { code, text: known[0], detail: '', who: known[1] }
    : { code, text: detail || 'mcc no dice más.', detail: '', who: null };
}

export function violation(given: { rule: string; limit: string; measured: string }): Obstacle {
  const known = Object.hasOwn(RULES, given.rule) ? RULES[given.rule] : undefined;
  return {
    code: given.rule,
    text: known ?? 'No cumple un límite de la red.',
    detail: `Límite: ${given.limit}. Tiene: ${given.measured}.`,
    who: 'el agente',
  };
}
