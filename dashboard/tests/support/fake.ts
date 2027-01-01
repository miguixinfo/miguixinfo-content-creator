import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export interface Plan {
  exit?: number;
  stdout?: string;
  hang?: boolean;
  child?: boolean;
  waitMs?: number;
  stderr?: string;
  /** A child that outlives `mcc` holding only stderr. */
  straggler?: boolean;
  /** A child that does not end when it is asked to, and holds no output. */
  stubborn?: boolean;
  /** It does not end when it is asked to. */
  deaf?: boolean;
  /** Other answers for some orders, by their first two words: `asset resolve`. */
  answers?: Record<string, Omit<Plan, 'answers'>>;
}

export interface Call {
  event: 'start' | 'end' | 'child';
  args?: string[];
  env?: Record<string, string>;
  pid?: number;
}

// Not `new URL`: in a test with a page, that one is the page's.
const SCRIPT = join(dirname(fileURLToPath(import.meta.url)), 'fake-mcc.mjs');

export function envelope(exit = 0, data: unknown = { items: [], next_cursor: null }): string {
  return JSON.stringify({
    schema_version: 1,
    ok: exit === 0,
    command: 'video list',
    data: exit === 0 ? data : null,
    warnings: [],
    error:
      exit === 0
        ? null
        : { code: 'SOME_CODE', message: 'Mensaje', hint: 'Pista', retryable: false, details: {} },
    meta: { request_id: '1', executed: false, duration_ms: 1, version: '0' },
  });
}

export function fakeMcc(first: Plan = {}) {
  const folder = mkdtempSync(join(tmpdir(), 'fake-mcc-'));
  const plan = (next: Plan) =>
    writeFileSync(
      join(folder, 'plan.json'),
      JSON.stringify({ exit: 0, stdout: envelope(next.exit), ...next }),
    );
  plan(first);
  return {
    command: [process.execPath, SCRIPT, folder] as [string, ...string[]],
    plan,
    calls(): Call[] {
      try {
        const text = readFileSync(join(folder, 'calls.jsonl'), 'utf8');
        return text
          .trim()
          .split('\n')
          .map((line) => JSON.parse(line) as Call);
      } catch {
        return [];
      }
    },
    remove: () => rmSync(folder, { recursive: true, force: true }),
  };
}
