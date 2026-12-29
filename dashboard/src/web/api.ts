// How the page asks the panel. Every answer is one of four things; nothing is thrown.
import { EXIT_CODE_HEADER, SESSION_HEADER, type Envelope } from '../shared/api.js';
import { STORAGE_KEY } from './session.js';

export interface Failure {
  code: string;
  message: string;
  hint: string;
  /** Null when no `mcc` ended behind the answer. */
  exitCode: string | null;
}

export interface Warning {
  code: string;
  message: string;
}

export type Result<Data> =
  | { kind: 'ok'; data: Data; warnings: Warning[] }
  | { kind: 'failed'; failure: Failure }
  | { kind: 'expired' }
  | { kind: 'offline' };

export type Api = <Data>(path: string, signal: AbortSignal) => Promise<Result<Data>>;

const NOT_UNDERSTOOD: Failure = {
  code: 'PANEL_FAILED',
  message: 'El panel ha respondido algo que no se entiende.',
  hint: 'Recarga la página.',
  exitCode: null,
};

function isEnvelope(body: unknown): body is Envelope {
  if (typeof body !== 'object' || body === null) return false;
  const { ok, data, error, warnings } = body as Partial<Envelope>;
  if (!Array.isArray(warnings)) return false;
  if (ok === true) return typeof data === 'object' && data !== null;
  return ok === false && typeof error === 'object' && error !== null;
}

export function createApi(
  request: typeof fetch,
  storage: Pick<Storage, 'getItem' | 'removeItem'>,
): Api {
  return async <Data>(path: string, signal: AbortSignal): Promise<Result<Data>> => {
    const secret = storage.getItem(STORAGE_KEY);
    if (secret === null) return { kind: 'expired' };
    let response: Response;
    let text: string;
    try {
      response = await request(path, { headers: { [SESSION_HEADER]: secret }, signal });
      text = await response.text();
    } catch {
      return { kind: 'offline' };
    }
    let body: unknown;
    try {
      body = JSON.parse(text);
    } catch {
      return { kind: 'failed', failure: NOT_UNDERSTOOD };
    }
    if (!isEnvelope(body)) return { kind: 'failed', failure: NOT_UNDERSTOOD };
    if (body.ok) return { kind: 'ok', data: body.data as Data, warnings: body.warnings };
    if (response.status === 401) {
      storage.removeItem(STORAGE_KEY);
      return { kind: 'expired' };
    }
    const { code, message, hint } = body.error ?? NOT_UNDERSTOOD;
    const exitCode = response.headers.get(EXIT_CODE_HEADER);
    return { kind: 'failed', failure: { code, message, hint, exitCode } };
  };
}
