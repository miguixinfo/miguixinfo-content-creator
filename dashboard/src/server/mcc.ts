// The only way the server reaches the store: it launches `mcc` (INV-11.20).
import { spawn, type ChildProcess } from 'node:child_process';

import { refusal, type Answer } from './errors.js';

export const TIMEOUT_MS = 30_000;
export const MAX_RUNNING = 4;
const MAX_OUTPUT_BYTES = 8 * 1024 * 1024;

// What `mcc` needs to find its store and its folders. Nothing else is passed on: no
// credentials, and nothing of the session.
const PASSED_ON = [
  'PATH',
  'HOME',
  'TMPDIR',
  'TZ',
  'XDG_STATE_HOME',
  'XDG_CACHE_HOME',
  'MCC_CONTENT_ROOT',
  'MCC_HOST_ROLE',
  'MCC_HOST_ID',
  'MCC_CREDENTIALS_MODE',
  'MCC_STATE_DIR',
  'MCC_CACHE_DIR',
  'MCC_SCRATCH_DIR',
  'MCC_CHROME_PATH',
];

const HTTP_OF_EXIT_CODE: Readonly<Record<number, number>> = {
  0: 200,
  1: 500,
  2: 400,
  3: 422,
  4: 404,
  5: 409,
  6: 403,
  7: 503,
  8: 502,
  9: 502,
};

export function mccEnvironment(env: NodeJS.ProcessEnv): Record<string, string> {
  const kept: Record<string, string> = { LANG: 'C.UTF-8', PYTHONUTF8: '1' };
  for (const name of PASSED_ON) {
    const value = env[name];
    if (value !== undefined) kept[name] = value;
  }
  return kept;
}

export interface MccOptions {
  /** The program and its first arguments. */
  command: readonly [string, ...string[]];
  env: Readonly<Record<string, string>>;
  cwd: string;
  timeoutMs?: number;
}

export type RunMcc = (args: readonly string[]) => Promise<Answer>;

export function createMccRunner(options: MccOptions): RunMcc {
  let running = 0;
  const waiting: (() => void)[] = [];

  return async (args) => {
    if (running >= MAX_RUNNING) await new Promise<void>((go) => waiting.push(go));
    else running += 1;
    try {
      return await launch(options, args);
    } finally {
      // The place passes to the next in line, if any.
      const next = waiting.shift();
      if (next) next();
      else running -= 1;
    }
  };
}

/** The process and whatever it started. */
function kill(child: ChildProcess): void {
  if (child.pid !== undefined) {
    try {
      process.kill(-child.pid, 'SIGKILL');
    } catch {
      // It has just ended.
    }
  }
  child.stdout?.destroy();
}

function launch(options: MccOptions, args: readonly string[]): Promise<Answer> {
  const [program, ...first] = options.command;
  return new Promise((resolve) => {
    let child: ChildProcess;
    try {
      child = spawn(program, [...first, ...args], {
        cwd: options.cwd,
        env: { ...options.env },
        shell: false,
        // Its own group, so that a time out also ends what it started.
        detached: true,
        stdio: ['ignore', 'pipe', 'ignore'],
      });
    } catch {
      resolve(refusal('MCC_UNAVAILABLE'));
      return;
    }
    const output: Buffer[] = [];
    let size = 0;
    let failure: 'MCC_UNAVAILABLE' | 'MCC_TIMEOUT' | 'MCC_BAD_OUTPUT' | null = null;
    const timer = setTimeout(() => {
      failure = 'MCC_TIMEOUT';
      kill(child);
    }, options.timeoutMs ?? TIMEOUT_MS);
    child.stdout?.on('data', (chunk: Buffer) => {
      size += chunk.length;
      if (size > MAX_OUTPUT_BYTES) {
        failure = 'MCC_BAD_OUTPUT';
        kill(child);
      } else output.push(chunk);
    });
    child.on('error', () => {
      failure = 'MCC_UNAVAILABLE';
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      resolve(failure ? refusal(failure) : answer(Buffer.concat(output).toString('utf8'), code));
    });
  });
}

/** The envelope as `mcc` wrote it, with the HTTP status of its exit code. */
function answer(body: string, exitCode: number | null): Answer {
  const status = exitCode === null ? undefined : HTTP_OF_EXIT_CODE[exitCode];
  if (status === undefined || !isEnvelope(body, exitCode === 0)) return refusal('MCC_BAD_OUTPUT');
  return { status, body, exitCode };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isEnvelope(body: string, succeeded: boolean): boolean {
  let document: unknown;
  try {
    document = JSON.parse(body);
  } catch {
    return false;
  }
  if (!isObject(document)) return false;
  const { schema_version: version, ok, data, warnings, error, meta } = document;
  if (version !== 1 || ok !== succeeded || !Array.isArray(warnings) || !isObject(meta)) {
    return false;
  }
  if (succeeded) return error === null && isObject(data);
  return (
    isObject(error) &&
    [error.code, error.message, error.hint].every((text) => typeof text === 'string')
  );
}
