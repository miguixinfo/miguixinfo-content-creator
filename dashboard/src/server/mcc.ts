// The only way the server reaches the store: it launches `mcc` (INV-11.20).
import { spawn, type ChildProcess } from 'node:child_process';

import { refusal, type Answer } from './errors.js';

export const TIMEOUT_MS = 30_000;
export const MAX_RUNNING = 4;
export const MAX_WAITING = 32;
const MAX_OUTPUT_BYTES = 8 * 1024 * 1024;
// The end of `stderr` that is kept for the diagnosis.
const MAX_ERROR_OUTPUT_BYTES = 8 * 1024;
// How long what `mcc` left behind may hold `stderr` open once it has ended.
const DRAIN_MS = 200;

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
  /** Ends every order, running or waiting: the panel is closing. */
  closing?: AbortSignal;
  /** Told of an order whose answer is not one of `mcc`, with the end of its `stderr`. */
  diagnose?: (code: string, exitCode: number | null, stderr: string) => void;
}

/** `gone` says that nobody waits for the answer any more. */
export type RunMcc = (args: readonly string[], gone?: AbortSignal) => Promise<Answer>;

export function createMccRunner(options: MccOptions): RunMcc {
  let running = 0;
  const waiting: (() => void)[] = [];

  /** Waits for a place. False if the order is given up before it gets one. */
  function turn(signal: AbortSignal): Promise<boolean> {
    return new Promise((resolve) => {
      const go = () => {
        signal.removeEventListener('abort', leave);
        resolve(true);
      };
      const leave = () => {
        waiting.splice(waiting.indexOf(go), 1);
        resolve(false);
      };
      waiting.push(go);
      signal.addEventListener('abort', leave, { once: true });
    });
  }

  return async (args, gone) => {
    const signal = AbortSignal.any([gone, options.closing].filter((one) => one !== undefined));
    if (signal.aborted) return refusal('CANCELLED');
    if (running < MAX_RUNNING) running += 1;
    else if (waiting.length >= MAX_WAITING) return refusal('PANEL_BUSY');
    else if (!(await turn(signal))) return refusal('CANCELLED');
    try {
      return signal.aborted ? refusal('CANCELLED') : await launch(options, args, signal);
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
  child.stderr?.destroy();
}

export interface Progress {
  stage: string;
  pct: number;
}

/** An order that takes long: no time limit, told of its progress and stopped with care. */
interface Long {
  heard: (progress: Progress) => void;
  graceMs: number;
}

/** How long a long order has to end by itself once it is told to. */
export const GRACE_MS = 10_000;

/** Runs a long order at once: who asks for it keeps the count (E10-REQ-03.20 to 03.24). */
export type RunLong = (
  args: readonly string[],
  gone: AbortSignal,
  heard: (progress: Progress) => void,
) => Promise<Answer>;

export function createLongRunner(options: MccOptions, graceMs = GRACE_MS): RunLong {
  return (args, gone, heard) => {
    const signal = AbortSignal.any([gone, options.closing].filter((one) => one !== undefined));
    if (signal.aborted) return Promise.resolve(refusal('CANCELLED'));
    return launch(options, args, signal, { heard, graceMs });
  };
}

/** The progress that a line of `stderr` says, if it is one. */
function progressOf(line: string): Progress | null {
  let said: unknown;
  try {
    said = JSON.parse(line);
  } catch {
    return null;
  }
  if (!isObject(said) || said.type !== 'progress') return null;
  const { stage, pct } = said;
  return typeof stage === 'string' && typeof pct === 'number' ? { stage, pct } : null;
}

type Failure = 'MCC_UNAVAILABLE' | 'MCC_TIMEOUT' | 'MCC_BAD_OUTPUT' | 'CANCELLED';

function launch(
  options: MccOptions,
  args: readonly string[],
  signal: AbortSignal,
  long?: Long,
): Promise<Answer> {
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
        stdio: ['ignore', 'pipe', 'pipe'],
      });
    } catch {
      resolve(refusal('MCC_UNAVAILABLE'));
      return;
    }
    const output: Buffer[] = [];
    let size = 0;
    let errors = Buffer.alloc(0);
    let cut = false;
    let failure: Failure | null = null;
    let drain: NodeJS.Timeout | undefined;
    let grace: NodeJS.Timeout | undefined;
    let line = '';
    const end = (why: Failure) => {
      failure = why;
      kill(child);
    };
    const timer = long
      ? undefined
      : setTimeout(() => end('MCC_TIMEOUT'), options.timeoutMs ?? TIMEOUT_MS);
    const cancel = () => {
      if (!long || child.pid === undefined) return end('CANCELLED');
      failure = 'CANCELLED';
      try {
        process.kill(-child.pid, 'SIGTERM');
      } catch {
        // It has just ended.
      }
      grace = setTimeout(() => kill(child), long.graceMs);
    };
    signal.addEventListener('abort', cancel, { once: true });
    child.stdout?.on('data', (chunk: Buffer) => {
      size += chunk.length;
      if (size > MAX_OUTPUT_BYTES) end('MCC_BAD_OUTPUT');
      else output.push(chunk);
    });
    child.stderr?.on('data', (chunk: Buffer) => {
      if (long) {
        const lines = (line + chunk.toString('utf8')).split('\n');
        // A line without an end is not kept for ever.
        line = (lines.pop() ?? '').slice(-MAX_ERROR_OUTPUT_BYTES);
        for (const progress of lines.map(progressOf)) if (progress) long.heard(progress);
      }
      errors = Buffer.concat([errors, chunk]);
      if (errors.length > MAX_ERROR_OUTPUT_BYTES) {
        errors = errors.subarray(-MAX_ERROR_OUTPUT_BYTES);
        cut = true;
      }
    });
    child.on('error', () => {
      failure = 'MCC_UNAVAILABLE';
    });
    child.on('exit', () => {
      drain = setTimeout(() => child.stderr?.destroy(), DRAIN_MS);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      clearTimeout(drain);
      clearTimeout(grace);
      // `mcc` has ended: what it started and did not listen is of no use to anyone.
      if (long && signal.aborted) kill(child);
      signal.removeEventListener('abort', cancel);
      const body = Buffer.concat(output).toString('utf8');
      // One that had already ended when it was told to stop says how it ended.
      if (long && failure === 'CANCELLED' && isEnvelope(body, code === 0)) failure = null;
      const given = failure ? refusal(failure) : answer(body, code);
      // A cut piece may start in the middle of a secret: that first word is left out.
      const text = errors.toString('utf8');
      const said = (cut ? text.replace(/^\S*/, '') : text).trim();
      const why = failure ?? (isEnvelope(body, code === 0) ? null : 'MCC_BAD_OUTPUT');
      if (why && why !== 'CANCELLED' && said) options.diagnose?.(why, code, said);
      resolve(given);
    });
  });
}

/** The envelope as `mcc` wrote it, with the HTTP status of its exit code. */
function answer(body: string, exitCode: number | null): Answer {
  const status = exitCode === null ? undefined : HTTP_OF_EXIT_CODE[exitCode];
  if (status === undefined || !isEnvelope(body, exitCode === 0)) {
    return refusal('MCC_BAD_OUTPUT', exitCode);
  }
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
