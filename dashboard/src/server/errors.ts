// The panel's own refusals and failures, with the shape of the envelope of `mcc`.
import { randomUUID } from 'node:crypto';

import type { Envelope } from '../shared/api.js';

export const PANEL_ERRORS = {
  FORBIDDEN_HOST: [403, 'La petición no es para este panel.', 'Entra por http://localhost.'],
  FORBIDDEN_ORIGIN: [403, 'La petición viene de otra página.', 'Usa la página del panel.'],
  SESSION_EXPIRED: [401, 'La sesión no vale.', 'Arranca el panel otra vez.'],
  LINK_REFUSED: [401, 'El enlace de entrada ya no vale.', 'Arranca el panel otra vez.'],
  BAD_REQUEST: [400, 'El panel no admite esa petición.', 'Recarga la página.'],
  MCC_UNAVAILABLE: [503, 'No se puede lanzar mcc.', 'Ejecuta `make hooks` en el repositorio.'],
  MCC_TIMEOUT: [504, 'mcc no ha respondido a tiempo.', 'Espera un momento y vuelve a intentarlo.'],
  MCC_BAD_OUTPUT: [502, 'mcc ha respondido algo que no se entiende.', 'Ejecuta `mcc doctor`.'],
  PANEL_FAILED: [500, 'El panel ha fallado.', 'Arranca el panel otra vez.'],
} as const satisfies Record<string, readonly [number, string, string]>;

export type PanelErrorCode = keyof typeof PANEL_ERRORS;

export interface Answer {
  status: number;
  body: string;
  exitCode: number | null;
}

export function refusal(code: PanelErrorCode): Answer {
  const [status, message, hint] = PANEL_ERRORS[code];
  const envelope: Envelope = {
    schema_version: 1,
    ok: false,
    command: 'panel',
    data: null,
    warnings: [],
    error: { code, message, hint, retryable: code === 'MCC_TIMEOUT', details: {} },
    meta: {
      request_id: randomUUID().replaceAll('-', ''),
      executed: false,
      duration_ms: 0,
      version: 'panel',
    },
  };
  return { status, body: JSON.stringify(envelope), exitCode: null };
}
