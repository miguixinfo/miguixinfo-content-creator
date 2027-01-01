// What bounds the launcher of `mcc`: its queue, its times, its sizes and what it says.
import { tmpdir } from 'node:os';

import { afterEach, describe, expect, it, vi } from 'vitest';

import { createApp } from '../../src/server/app.js';
import { createMccRunner, MAX_WAITING, mccEnvironment } from '../../src/server/mcc.js';
import { DECISION_ROUTES, ROUTES } from '../../src/server/orders.js';
import { redact } from '../../src/server/redact.js';
import { createSessions } from '../../src/server/session.js';
import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel } from '../support/panel.js';
import { alive } from '../support/processes.js';

const fakes: ReturnType<typeof fakeMcc>[] = [];
const fake = (...args: Parameters<typeof fakeMcc>) => {
  const made = fakeMcc(...args);
  fakes.push(made);
  return made;
};
afterEach(() => {
  vi.useRealTimers();
  fakes.splice(0).forEach((made) => made.remove());
});

const runner = (command: [string, ...string[]], timeoutMs?: number) =>
  createMccRunner({
    command,
    env: mccEnvironment(process.env),
    cwd: tmpdir(),
    ...(timeoutMs === undefined ? {} : { timeoutMs }),
  });

const error = (body: string) =>
  (JSON.parse(body) as { error: { code: string; retryable: boolean; details: unknown } }).error;
const starts = (mcc: ReturnType<typeof fakeMcc>) =>
  mcc.calls().filter((call) => call.event === 'start');

/** The most that were running at once. */
function most(mcc: ReturnType<typeof fakeMcc>, from = 0): number {
  let running = 0;
  let found = 0;
  for (const { event } of mcc.calls().slice(from)) {
    running += event === 'start' ? 1 : -1;
    found = Math.max(found, running);
  }
  return found;
}

describe('the queue', () => {
  it('keeps four at a time also in a second batch', async () => {
    const mcc = fake({ waitMs: 200 });
    const run = runner(mcc.command);
    const batch = (size: number) => Promise.all(Array.from({ length: size }, () => run([])));

    await batch(7);
    const before = mcc.calls().length;
    const answers = await batch(9);

    expect(answers.map((answer) => answer.status)).toEqual(Array(9).fill(200));
    expect(most(mcc, before)).toBe(4);
  });

  it('gives back the places of orders that timed out', async () => {
    const mcc = fake({ hang: true });
    const run = runner(mcc.command, 1000);

    const late = await Promise.all(Array.from({ length: 4 }, () => run([])));
    mcc.plan({});
    const next = await run([]);

    expect(late.map((answer) => answer.status)).toEqual([504, 504, 504, 504]);
    expect(next.status).toBe(200);
  });

  it('holds 32 at most and refuses the next one without launching it', async () => {
    const mcc = fake({ hang: true });
    const closing = new AbortController();
    const run = createMccRunner({
      command: mcc.command,
      env: mccEnvironment(process.env),
      cwd: tmpdir(),
      closing: closing.signal,
    });
    const held = Array.from({ length: 4 + 32 }, () => run([]));

    const answer = await run([]);

    expect(MAX_WAITING).toBe(32);
    expect(answer.status).toBe(503);
    expect(error(answer.body)).toMatchObject({ code: 'PANEL_BUSY', retryable: true });
    await expect.poll(() => starts(mcc).length).toBe(4);
    closing.abort();
    await Promise.all(held);
    expect(starts(mcc)).toHaveLength(4);
    expect((await run([])).status).toBe(499);
    expect(starts(mcc)).toHaveLength(4);
  });

  it('forgets an order whose request is gone, and ends the one that runs', async () => {
    const mcc = fake({ hang: true, child: true });
    const run = runner(mcc.command);
    const gone = Array.from({ length: 5 }, () => new AbortController());
    const asked = gone.map((one, index) => run([String(index)], one.signal));
    const children = () =>
      mcc.calls().flatMap((call) => (call.event === 'child' ? [call.pid ?? 0] : []));
    await expect.poll(() => children().length).toBe(4);

    // The fifth is waiting: it leaves the queue.
    gone[4]?.abort();
    expect((await asked[4])?.status).toBe(499);
    mcc.plan({});
    gone[0]?.abort();
    expect((await asked[0])?.status).toBe(499);
    expect((await run(['next'])).status).toBe(200);

    const ran = starts(mcc).map((call) => call.args?.[0]);
    expect(ran).not.toContain('4');
    const pid = children()[0] ?? 0;
    await expect
      .poll(async () => (await Promise.all(children().map(alive))).filter(Boolean).length)
      .toBe(3);
    expect(pid).toBeGreaterThan(0);
    gone.forEach((one) => one.abort());
    await Promise.all(asked);
  });

  it('is left by a request that the browser cuts', async () => {
    const mcc = fake({ hang: true, child: true });
    const panel = await startPanel({ mccCommand: mcc.command });
    const headers = { ...(await panel.enter()), host: `localhost:${panel.port}` };
    const { request } = await import('node:http');
    const outgoing = request({
      host: '127.0.0.1',
      port: panel.port,
      path: '/api/projects',
      headers,
      agent: false,
    });
    outgoing.on('error', () => {});
    outgoing.end();
    const child = () => mcc.calls().find((call) => call.event === 'child')?.pid;
    await expect.poll(child).toBeDefined();

    outgoing.destroy();

    await expect.poll(() => alive(child() ?? 0)).toBe(false);
    await panel.close();
  });
});

describe('the limits', () => {
  it('end an order at 30 seconds by default, not before', async () => {
    const mcc = fake({ hang: true });
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    let status = 0;
    const asked = runner(mcc.command)([]).then((answer) => (status = answer.status));
    const tick = () => new Promise((done) => setImmediate(done));

    await vi.advanceTimersByTimeAsync(29_999);
    for (let i = 0; i < 20; i += 1) await tick();
    expect(status).toBe(0);
    expect(vi.getTimerCount()).toBe(1);
    await vi.advanceTimersByTimeAsync(1);

    expect(await asked).toBe(504);
  });

  it('leave no timer behind', async () => {
    const mcc = fake();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    expect((await runner(mcc.command)([])).status).toBe(200);

    expect(vi.getTimerCount()).toBe(0);
  });

  it('refuse 9 MB, even of a good envelope', async () => {
    const stdout = envelope(0, { items: ['x'.repeat(9 * 1024 * 1024)] });

    const answer = await runner(fake({ stdout }).command)([]);

    expect(error(answer.body).code).toBe('MCC_BAD_OUTPUT');
  });

  it('pass on every variable that mcc needs, and no other', () => {
    const needed = [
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
    const others = ['MCC_DASHBOARD_PORT', 'SSH_AUTH_SOCK', 'BROWSER', 'USER', 'LD_PRELOAD'];
    const given = Object.fromEntries([...needed, ...others].map((name) => [name, `of ${name}`]));

    expect(mccEnvironment(given)).toEqual({
      LANG: 'C.UTF-8',
      PYTHONUTF8: '1',
      ...Object.fromEntries(needed.map((name) => [name, `of ${name}`])),
    });
  });

  it('keep the closed list of routes closed', () => {
    expect(ROUTES).toEqual([
      '/api/projects',
      '/api/project',
      '/api/account',
      '/api/videos',
      '/api/queue',
      '/api/videos/:id',
      '/api/videos/:id/preflight',
    ]);
    expect(DECISION_ROUTES).toEqual(['/api/videos/:id/approve', '/api/videos/:id/reject']);
  });

  it('allow a project of 64 characters', async () => {
    const mcc = fake();
    const panel = await startPanel({ mccCommand: mcc.command });

    const reply = await panel.send(`/api/videos?project=${'a'.repeat(64)}`, {
      headers: await panel.enter(),
    });
    await panel.close();

    expect(reply.status).toBe(200);
  });

  it('answer with an envelope when the panel itself fails', async () => {
    const sessions = createSessions();
    const secret = sessions.exchange(sessions.linkToken) ?? '';
    const app = createApp({
      port: 1,
      sessions,
      runMcc: () => Promise.reject(new Error('broken')),
      runLong: () => Promise.reject(new Error('broken')),
      page: new Map(),
    });

    const reply = await app.request(
      '/api/projects',
      { headers: { host: 'localhost:1', 'x-mcc-session': secret } },
      { incoming: { url: '/api/projects' } },
    );

    expect(reply.status).toBe(500);
    expect(error(await reply.text()).code).toBe('PANEL_FAILED');
  });
});

describe('the diagnosis (E10-REQ-01.8)', () => {
  // In two pieces: no literal of the tests looks like a credential.
  const KEY = 'sk-' + 'ant-api03-abcDEF123456';

  it('keeps the exit code of an answer that cannot be read', async () => {
    const mcc = fake({ exit: 3, stdout: 'Traceback' });
    const panel = await startPanel({ mccCommand: mcc.command });

    const reply = await panel.send('/api/projects', { headers: await panel.enter() });
    await panel.close();

    expect(reply.status).toBe(502);
    expect(reply.headers['x-mcc-exit-code']).toBe('3');
    expect(error(reply.body)).toMatchObject({ code: 'MCC_BAD_OUTPUT', details: { exit_code: 3 } });
  });

  it('writes a bounded and clean piece of stderr in the terminal, never in the answer', async () => {
    const mcc = fake({ exit: 1, stdout: 'Traceback' });
    const panel = await startPanel({ mccCommand: mcc.command });
    const session = await panel.enter();
    const secret = session['x-mcc-session'] ?? '';
    mcc.plan({
      exit: 1,
      stdout: 'Traceback',
      stderr: `${'first line\n'.repeat(2000)}key=${KEY} session ${secret}.\u001b[2J\nValueError: end\n`,
    });

    const reply = await panel.send('/api/projects', { headers: session });
    await panel.close();

    const written = panel.said.join('\n');
    expect(written).toContain('MCC_BAD_OUTPUT');
    expect(written).toContain('ValueError: end');
    expect(written).not.toContain(KEY);
    expect(written).not.toContain(secret);
    expect(written).not.toContain('\u001b');
    expect(Buffer.byteLength(panel.said.at(-1) ?? '')).toBeLessThan(2200);
    expect(reply.body).not.toContain('ValueError');
  });

  it('writes nothing of the stderr of an answer that is understood', async () => {
    const mcc = fake({ exit: 4, stderr: 'a note' });
    const panel = await startPanel({ mccCommand: mcc.command });

    await panel.send('/api/projects', { headers: await panel.enter() });
    await panel.close();

    expect(panel.said.join('\n')).not.toContain('a note');
  });

  it('does not wait for what keeps only stderr open', async () => {
    const mcc = fake({ straggler: true });
    const before = Date.now();

    const answer = await runner(mcc.command, 10_000)([]);

    expect(answer.status).toBe(200);
    expect(Date.now() - before).toBeLessThan(5000);
    const pid = mcc.calls().find((call) => call.event === 'child')?.pid ?? 0;
    process.kill(pid, 'SIGKILL');
  });

  it.each([
    ['a key with a known start', KEY],
    ['a GitHub token', 'ghp_' + 'a'.repeat(30)],
    ['an AWS key', 'AKIA' + 'ABCDEFGHIJKLMNOP'],
    ['a JWT', 'eyJhbGciOi.' + 'eyJzdWIiOi.c2lnbmF0'],
    ['a long random text', 'Zm9vYmFy'.repeat(5)],
  ])('hides %s', (_, value) => {
    expect(redact(`x ${value} y`, [])).toBe('x *** y');
  });

  it.each([
    ['password=' + 'hunter2', 'password=***'],
    ['API_KEY: ' + 'abc123', 'API_KEY: ***'],
    ['"client_secret": "' + 'abc123"', '"client_secret": "***"'],
    ['Authorization: Bearer ' + 'abc.def', 'Authorization: ***'],
    ['https://user:' + 'pass@example.com/x', 'https://***@example.com/x'],
  ])('hides the value of %s', (given, shown) => {
    expect(redact(given, [])).toBe(shown);
  });

  it('hides the secrets it is told, wherever they are', () => {
    expect(redact('abcSHORTdef', ['SHORT'])).toBe('abc***def');
    expect(redact('plain', [''])).toBe('plain');
  });
});
