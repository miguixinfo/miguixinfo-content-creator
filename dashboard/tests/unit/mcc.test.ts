// The launcher of `mcc` (E10-REQ-01.8) and what it passes on.
import { tmpdir } from 'node:os';

import { afterEach, describe, expect, it, vi } from 'vitest';

import { createMccRunner, mccEnvironment, TIMEOUT_MS } from '../../src/server/mcc.js';
import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel } from '../support/panel.js';

const fakes: ReturnType<typeof fakeMcc>[] = [];
const fake = (...args: Parameters<typeof fakeMcc>) => {
  const made = fakeMcc(...args);
  fakes.push(made);
  return made;
};
afterEach(() => fakes.splice(0).forEach((made) => made.remove()));

const runner = (command: [string, ...string[]], timeoutMs?: number) =>
  createMccRunner({
    command,
    env: mccEnvironment(process.env),
    cwd: tmpdir(),
    ...(timeoutMs === undefined ? {} : { timeoutMs }),
  });

const error = (body: string) => (JSON.parse(body) as { error: Record<string, string> }).error;

describe('the answer', () => {
  it.each([
    [0, 200],
    [1, 500],
    [2, 400],
    [3, 422],
    [4, 404],
    [5, 409],
    [6, 403],
    [7, 503],
    [8, 502],
    [9, 502],
  ])('to the exit code %i is %i, with the envelope of mcc', async (exit, status) => {
    const mcc = fake({ exit });
    const panel = await startPanel({ mccCommand: mcc.command });

    const reply = await panel.send('/api/projects', { headers: await panel.enter() });
    await panel.close();

    expect(reply.status).toBe(status);
    expect(reply.body).toBe(envelope(exit));
    expect(reply.headers['x-mcc-exit-code']).toBe(String(exit));
  });

  it.each([
    ['is not JSON', { stdout: 'Traceback (most recent call last)' }],
    ['is empty', { stdout: '' }],
    ['is not an envelope', { stdout: '{"items": []}' }],
    ['is a list', { stdout: '[]' }],
    ['says ok with a failure', { exit: 4, stdout: envelope(0) }],
    ['says failure with exit code 0', { exit: 0, stdout: envelope(4) }],
    ['has an unknown exit code', { exit: 77, stdout: envelope(77) }],
    ['is far too long', { stdout: 'x'.repeat(9 * 1024 * 1024) }],
  ])('is an error of the panel if the output %s', async (_, plan) => {
    const answer = await runner(fake(plan).command)([]);

    expect(answer).toMatchObject({ status: 502, exitCode: null });
    expect(error(answer.body)).toMatchObject({ code: 'MCC_BAD_OUTPUT' });
    expect(error(answer.body).message).toBeTruthy();
    expect(error(answer.body).hint).toBeTruthy();
  });

  it('is an error of the panel if mcc is not there', async () => {
    const answer = await runner(['/nonexistent/mcc'])([]);

    expect(answer.status).toBe(503);
    expect(error(answer.body)).toMatchObject({ code: 'MCC_UNAVAILABLE' });
  });

  it('is an error of the panel if the program cannot even be tried', async () => {
    const answer = await runner(['bad\0name'])([]);

    expect(error(answer.body)).toMatchObject({ code: 'MCC_UNAVAILABLE' });
  });

  it('is an error after the time limit, and nothing is left running', async () => {
    const mcc = fake({ hang: true, child: true });

    const answer = await runner(mcc.command, 1500)([]);

    expect(TIMEOUT_MS).toBe(30_000);
    expect(answer.status).toBe(504);
    expect(error(answer.body)).toMatchObject({ code: 'MCC_TIMEOUT' });
    const pid = mcc.calls().find((call) => call.event === 'child')?.pid;
    expect(pid).toBeDefined();
    await expect.poll(() => alive(pid ?? 0)).toBe(false);
  });
});

/** A process that has ended may stay as a zombie until its parent is gone. */
async function alive(pid: number): Promise<boolean> {
  const { readFile } = await import('node:fs/promises');
  try {
    process.kill(pid, 0);
  } catch {
    return false;
  }
  if (process.platform !== 'linux') return true;
  const state = await readFile(`/proc/${pid}/stat`, 'utf8').catch(() => ') Z');
  return !state.includes(') Z');
}

describe('the process', () => {
  it('gets its arguments as they are, without a shell', async () => {
    const mcc = fake();
    const args = ['a b', '; false', '$HOME', '*', '--x=`id`'];

    await runner(mcc.command)(args);

    expect(mcc.calls()[0]?.args).toEqual(args);
  });

  it('gets only what mcc needs of the environment', () => {
    const passed = mccEnvironment({
      PATH: '/bin',
      HOME: '/home/x',
      MCC_CONTENT_ROOT: '/store',
      MCC_SECRET_META: 'secret',
      ANTHROPIC_API_KEY: 'key',
      NODE_OPTIONS: '--inspect',
      PYTHONPATH: '/elsewhere',
      SSH_AUTH_SOCK: '/socket',
    });

    expect(passed).toEqual({
      LANG: 'C.UTF-8',
      PYTHONUTF8: '1',
      PATH: '/bin',
      HOME: '/home/x',
      MCC_CONTENT_ROOT: '/store',
    });
  });

  it('is launched by the panel with that environment and no other', async () => {
    vi.stubEnv('MCC_SECRET_OWN', 'of the process of the panel');
    const mcc = fake();
    const panel = await startPanel({
      mccCommand: mcc.command,
      env: { MCC_SECRET_META: 'value', MCC_CONTENT_ROOT: '/store' },
    });

    await panel.send('/api/projects', { headers: await panel.enter() });
    await panel.close();
    vi.unstubAllEnvs();

    const env = mcc.calls()[0]?.env ?? {};
    expect(env.MCC_CONTENT_ROOT).toBe('/store');
    expect(Object.keys(env).filter((name) => name.startsWith('MCC_SECRET_'))).toEqual([]);
  });

  it('runs four at a time at most, and all of them in the end', async () => {
    const mcc = fake({ waitMs: 300 });
    const run = runner(mcc.command);

    const answers = await Promise.all(Array.from({ length: 11 }, () => run([])));

    expect(answers.map((answer) => answer.status)).toEqual(Array(11).fill(200));
    let running = 0;
    let most = 0;
    for (const { event } of mcc.calls()) {
      running += event === 'start' ? 1 : -1;
      most = Math.max(most, running);
    }
    expect(most).toBe(4);
  });
});
