// How the page asks the panel. Every answer is one of four things; nothing is thrown. An
// order that fails may give `data` too.
import { EXIT_CODE_HEADER, SESSION_HEADER, type Envelope, type PanelEvent } from '../shared/api.js';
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
  | { kind: 'failed'; failure: Failure; data?: unknown }
  | { kind: 'expired' }
  | { kind: 'offline' };

/** With a `body`, it asks for a change; without it, it only reads. */
export type Api = <Data>(
  path: string,
  signal: AbortSignal,
  body?: Readonly<Record<string, string>>,
) => Promise<Result<Data>>;

/** Reads what the panel tells until it ends, and says how: nothing is thrown. */
export type Listen = (heard: {
  signal: AbortSignal;
  tell: (event: PanelEvent) => void;
}) => Promise<'expired' | 'lost'>;

/** Without a byte for this long the panel is not there: it writes every 5 seconds. */
export const SILENCE_MS = 20_000;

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
  return async <Data>(
    path: string,
    signal: AbortSignal,
    sent?: Readonly<Record<string, string>>,
  ): Promise<Result<Data>> => {
    const secret = storage.getItem(STORAGE_KEY);
    if (secret === null) return { kind: 'expired' };
    let response: Response;
    let text: string;
    try {
      response = await request(
        path,
        sent
          ? {
              method: 'POST',
              headers: { [SESSION_HEADER]: secret, 'Content-Type': 'application/json' },
              body: JSON.stringify(sent),
              signal,
            }
          : { headers: { [SESSION_HEADER]: secret }, signal },
      );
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
    const failure = { code, message, hint, exitCode };
    return body.data ? { kind: 'failed', failure, data: body.data } : { kind: 'failed', failure };
  };
}

export function createListen(
  request: typeof fetch,
  storage: Pick<Storage, 'getItem' | 'removeItem'>,
): Listen {
  return async ({ signal, tell }) => {
    const secret = storage.getItem(STORAGE_KEY);
    if (secret === null) return 'expired';
    const silence = new AbortController();
    let timer = setTimeout(() => silence.abort(), SILENCE_MS);
    try {
      // Not an `EventSource`: it cannot send the header of the session.
      const response = await request('/api/events', {
        headers: { [SESSION_HEADER]: secret },
        signal: AbortSignal.any([signal, silence.signal]),
      });
      if (response.status === 401) {
        storage.removeItem(STORAGE_KEY);
        return 'expired';
      }
      if (!response.ok || !response.body) return 'lost';
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let text = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done) return 'lost';
        clearTimeout(timer);
        timer = setTimeout(() => silence.abort(), SILENCE_MS);
        text += decoder.decode(value, { stream: true });
        const blocks = text.split('\n\n');
        text = blocks.pop() ?? '';
        for (const block of blocks) {
          if (block.startsWith('data: ')) tell(JSON.parse(block.slice(6)) as PanelEvent);
        }
      }
    } catch {
      return 'lost';
    } finally {
      clearTimeout(timer);
    }
  };
}
