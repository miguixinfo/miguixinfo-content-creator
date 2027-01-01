// The panel's own refusals and failures, with the shape of the envelope of `mcc`.
import { randomUUID } from 'node:crypto';

import type { Envelope } from '../shared/api.js';

export const PANEL_ERRORS = {
  FORBIDDEN_HOST: [403, 'La petición no es para este panel.', 'Entra por http://localhost.'],
  FORBIDDEN_ORIGIN: [403, 'La petición viene de otra página.', 'Usa la página del panel.'],
  SESSION_EXPIRED: [401, 'La sesión no vale.', 'Arranca el panel otra vez.'],
  LINK_REFUSED: [401, 'El enlace de entrada ya no vale.', 'Arranca el panel otra vez.'],
  BAD_REQUEST: [400, 'El panel no admite esa petición.', 'Recarga la página.'],
  MEDIA_NOT_FOUND: [404, 'El proyecto no tiene esa versión.', 'Recarga la página.'],
  MEDIA_REFUSED: [403, 'El panel no puede servir ese archivo.', 'Pide al agente que lo revise.'],
  MCC_UNAVAILABLE: [503, 'No se puede lanzar mcc.', 'Ejecuta `make hooks` en el repositorio.'],
  MCC_TIMEOUT: [504, 'mcc no ha respondido a tiempo.', 'Espera un momento y vuelve a intentarlo.'],
  MCC_BAD_OUTPUT: [502, 'mcc ha respondido algo que no se entiende.', 'Ejecuta `mcc doctor`.'],
  // A decision that was cut: it may be written already, so it is not one to repeat blindly.
  DECISION_UNKNOWN: [
    504,
    'No se sabe si la decisión se ha guardado.',
    'Mira cómo está el vídeo antes de repetirla.',
  ],
  PANEL_BUSY: [503, 'El panel tiene demasiadas órdenes en espera.', 'Espera un momento.'],
  PANEL_JOB_NOT_FOUND: [404, 'El panel no tiene ese trabajo.', 'Recarga la página.'],
  JOBS_UNAVAILABLE: [
    503,
    'El panel no puede guardar los trabajos en su carpeta de estado.',
    'Comprueba `MCC_STATE_DIR` con `mcc doctor`.',
  ],
  // What is left of a job whose panel was closed.
  JOB_INTERRUPTED: [
    500,
    'El panel se cerró antes de terminar.',
    'Mira las versiones del vídeo antes de repetirlo.',
  ],
  // Nobody reads it: the request it would answer is gone.
  CANCELLED: [499, 'La petición se ha cortado.', 'Recarga la página.'],
  PANEL_FAILED: [500, 'El panel ha fallado.', 'Arranca el panel otra vez.'],
} as const satisfies Record<string, readonly [number, string, string]>;

export type PanelErrorCode = keyof typeof PANEL_ERRORS;

export interface Answer {
  status: number;
  body: string;
  exitCode: number | null;
  /** Seconds after which it is worth asking again. */
  retryAfterS?: number;
}

const RETRYABLE: readonly PanelErrorCode[] = ['MCC_TIMEOUT', 'PANEL_BUSY'];

/** What the panel itself answers when all goes well, without an `mcc` behind. */
export function given(data: Record<string, unknown>, status = 200): Answer {
  const envelope: Envelope = {
    schema_version: 1,
    ok: true,
    command: 'panel',
    data,
    warnings: [],
    error: null,
    meta: meta(),
  };
  return { status, body: JSON.stringify(envelope), exitCode: null };
}

const meta = () => ({
  request_id: randomUUID().replaceAll('-', ''),
  executed: false,
  duration_ms: 0,
  version: 'panel',
});

/** `exitCode` is the one of the `mcc` whose answer is refused, if there is one. */
export function refusal(code: PanelErrorCode, exitCode: number | null = null): Answer {
  const [status, message, hint] = PANEL_ERRORS[code];
  const envelope: Envelope = {
    schema_version: 1,
    ok: false,
    command: 'panel',
    data: null,
    warnings: [],
    error: {
      code,
      message,
      hint,
      retryable: RETRYABLE.includes(code),
      details: exitCode === null ? {} : { exit_code: exitCode },
    },
    meta: meta(),
  };
  return { status, body: JSON.stringify(envelope), exitCode };
}
