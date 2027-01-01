// The trims that run behind the page (E10-REQ-03.20 to 03.24), with a fake `mcc` and with real
// processes where stopping them is what matters.
import {
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  utimesSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Answer } from '../../src/server/errors.js';
import { refusal } from '../../src/server/errors.js';
import { createJobs, type Jobs } from '../../src/server/jobs.js';
import { createLongRunner, mccEnvironment, type RunLong } from '../../src/server/mcc.js';
import type { Trim } from '../../src/server/orders.js';
import type { Envelope, Job } from '../../src/shared/api.js';
import { envelope, fakeMcc, type Plan } from '../support/fake.js';
import { alive } from '../support/processes.js';
import { startPanel, type Panel } from '../support/panel.js';

const VIDEO = (n: number) => `vid_${String(n).repeat(26)}`;
const RENDER = `rnd_${'1'.repeat(26)}`;
const trim = (n: number, more: Partial<Trim> = {}): Trim => ({
  project: 'uno',
  video: VIDEO(n),
  render: RENDER,
  in_s: '0.000',
  out_s: '8.000',
  ...more,
});
const made = (version: number): Answer => ({
  status: 200,
  exitCode: 0,
  body: envelope(0, { render: { version }, path: '/store/secret' }),
});
const failed = (message: string, hint = 'Pista'): Answer => {
  const body = JSON.parse(envelope(3)) as Envelope;
  return {
    status: 422,
    exitCode: 3,
    body: JSON.stringify({
      ...body,
      error: { ...body.error, code: 'QUALITY_FAILED', message, hint },
    }),
  };
};

let state: string;
beforeEach(() => {
  state = mkdtempSync(join(tmpdir(), 'jobs-'));
});
afterEach(() => rmSync(state, { recursive: true, force: true }));

const folder = () => join(state, 'dashboard/jobs');
const files = () =>
  readdirSync(folder()).map((name) => JSON.parse(readFileSync(join(folder(), name), 'utf8')));
const settings = (value: unknown = state) => ({ settings: { state_dir: { value } } });
const config = async (): Promise<Answer> => ({
  status: 200,
  exitCode: 0,
  body: envelope(0, settings()),
});

/** Jobs whose `mcc` ends when the test says. */
function world(port = 4180, runMcc = config) {
  const running: {
    args: readonly string[];
    gone: AbortSignal;
    heard: Parameters<RunLong>[2];
    end: (answer: Answer) => void;
  }[] = [];
  const told: Job[] = [];
  const runLong: RunLong = (args, gone, heard) =>
    new Promise((end) => {
      running.push({ args, gone, heard, end });
      gone.addEventListener('abort', () => end(refusal('CANCELLED')));
    });
  const jobs = createJobs({ port, runMcc, runLong, tell: (job) => told.push(job) });
  return { jobs, running, told };
}

async function ask(jobs: Jobs, asked: Trim): Promise<Job> {
  const job = await jobs.start(asked);
  if ('status' in job) throw new Error(job.body);
  return job;
}
const states = async (jobs: Jobs) => {
  const all = await jobs.list();
  if (!Array.isArray(all)) throw new Error('unavailable');
  return all.map((job) => job.state);
};

describe('a trim', () => {
  it('is answered at once, tells how it goes and says the version that it made', async () => {
    const { jobs, running, told } = world();

    const job = await ask(jobs, trim(1));

    expect(job).toMatchObject({ project_id: 'uno', video_id: VIDEO(1), pct: 0, made: null });
    expect(running[0]?.args).toEqual([
      ...['video', 'trim', VIDEO(1), '--project', 'uno', '--render', RENDER],
      ...['--in', '0.000', '--out', '8.000', '--actor', 'owner'],
    ]);
    running[0]?.heard({ stage: 'trim', pct: 40 });
    running[0]?.end(made(4));
    await vi.waitFor(async () => expect(await states(jobs)).toEqual(['done']));

    expect(told.map(({ state, pct }) => [state, pct])).toEqual([
      ['waiting', 0],
      ['running', 0],
      ['running', 40],
      ['done', 100],
    ]);
    expect(told.at(-1)).toMatchObject({ made: 4, exit_code: 0, failure: null });
    await vi.waitFor(() => expect(files()).toMatchObject([{ state: 'done', made: 4 }]));
    expect(JSON.stringify(files())).not.toContain('/store');
    const [name = ''] = readdirSync(folder());
    expect(statSync(join(folder(), name)).mode & 0o777).toBe(0o600);
  });

  it('runs with another one at most, and never with one of its video', async () => {
    const { jobs, running } = world();
    for (const asked of [trim(1), trim(1, { out_s: '7.000' }), trim(2), trim(3)]) {
      await ask(jobs, asked);
    }

    expect(running.map(({ args }) => args[2])).toEqual([VIDEO(1), VIDEO(2)]);
    running[1]?.end(made(2));
    await vi.waitFor(() => expect(running).toHaveLength(3));
    expect(running[2]?.args[2]).toBe(VIDEO(3));
    running[0]?.end(made(2));
    await vi.waitFor(() => expect(running).toHaveLength(4));
    expect(running[3]?.args).toContain('7.000');
  });

  it('asked twice is one, and after its end it is another', async () => {
    const { jobs, running } = world();
    const [one, other] = await Promise.all([ask(jobs, trim(1)), ask(jobs, trim(1))]);

    expect(other.job_id).toBe(one.job_id);
    running[0]?.end(made(2));
    await vi.waitFor(async () => expect(await states(jobs)).toEqual(['done']));
    expect((await ask(jobs, trim(1))).job_id).not.toBe(one.job_id);
  });

  it('is refused when too many wait', async () => {
    const { jobs } = world();
    for (let n = 0; n < 22; n += 1) await ask(jobs, trim(1, { out_s: `${n + 2}` }));

    const refused = await jobs.start(trim(1, { out_s: '99' }));

    expect('status' in refused && refused.status).toBe(503);
  });

  it.each([
    ['mide 720x1280 y no 1080x1920; va a 29/1', 'mide 720x1280 y no 1080x1920; va a 29/1'],
    ['No se ha podido leer «/home/x/store/a.mp4».', 'mcc no lo ha hecho.'],
    ['Falta C:\\store\\a.mp4', 'mcc no lo ha hecho.'],
    ['Falta file:///home/x/a.mp4', 'mcc no lo ha hecho.'],
    ['Falta /.secreto/a.mp4', 'mcc no lo ha hecho.'],
    ['Falta /ñandú/a.mp4', 'mcc no lo ha hecho.'],
    ['VIDEO_PROFILE: es Main', 'VIDEO_PROFILE: es Main'],
    ['El año/mes no vale', 'El año/mes no vale'],
  ])('that fails keeps why, without paths: %s', async (message, kept) => {
    const { jobs, running } = world();
    await ask(jobs, trim(1));
    running[0]?.end(failed(message, 'Mira /tmp/x'));
    await vi.waitFor(async () => expect(await states(jobs)).toEqual(['failed']));

    const [job] = (await jobs.list()) as Job[];
    expect(job).toMatchObject({
      exit_code: 3,
      made: null,
      failure: { code: 'QUALITY_FAILED', message: kept, hint: '' },
    });
  });
});

describe('cancelling', () => {
  it('stops the one that runs, and the next one takes its place', async () => {
    const { jobs, running } = world();
    const job = await ask(jobs, trim(1));
    await ask(jobs, trim(1, { out_s: '7.000' }));

    await jobs.cancel(job.job_id);

    await vi.waitFor(() => expect(running).toHaveLength(2));
    expect(running[0]?.gone.aborted).toBe(true);
    expect((await states(jobs)).sort()).toEqual(['cancelled', 'running']);
  });

  it('takes away one that waits, without running it', async () => {
    const { jobs, running } = world();
    await ask(jobs, trim(1));
    const waits = await ask(jobs, trim(1, { out_s: '7.000' }));

    expect(await jobs.cancel(waits.job_id)).toMatchObject({ state: 'cancelled' });
    running[0]?.end(made(2));
    await vi.waitFor(async () =>
      expect((await states(jobs)).sort()).toEqual(['cancelled', 'done']),
    );
    expect(running).toHaveLength(1);
  });

  it('leaves as it is one that has ended, and knows no other', async () => {
    const { jobs, running } = world();
    const job = await ask(jobs, trim(1));
    running[0]?.end(made(2));
    await vi.waitFor(async () => expect(await states(jobs)).toEqual(['done']));

    expect(await jobs.cancel(job.job_id)).toMatchObject({ state: 'done' });
    expect(await jobs.cancel('job_x')).toMatchObject({ status: 404 });
  });
});

describe('what is written', () => {
  it('is there after the panel, and what was running is interrupted and not repeated', async () => {
    const before = world();
    await ask(before.jobs, trim(1));
    await ask(before.jobs, trim(2));
    before.running[1]?.end(made(5));
    await vi.waitFor(() => expect(files().map((job) => job.state)).toContain('done'));
    await vi.waitFor(() => expect(files().map((job) => job.state)).toContain('running'));

    const after = world();
    const jobs = (await after.jobs.list()) as Job[];

    expect(jobs.map((job) => [job.video_id, job.state]).sort()).toEqual([
      [VIDEO(1), 'interrupted'],
      [VIDEO(2), 'done'],
    ]);
    expect(jobs.find((job) => job.state === 'interrupted')?.failure?.code).toBe('JOB_INTERRUPTED');
    expect(after.running).toEqual([]);
    expect(files().map((job) => job.state)).not.toContain('running');
  });

  it('is only that of its port, of 30 days, and what it wrote', async () => {
    const before = world();
    await ask(before.jobs, trim(1));
    await vi.waitFor(() => expect(files()).toMatchObject([{ state: 'running' }]));
    const [written] = files();
    const put = (digit: string, more: object) =>
      writeFileSync(
        join(folder(), `job_${digit.repeat(32)}.json`),
        JSON.stringify({ ...written, job_id: `job_${digit.repeat(32)}`, ...more }),
      );
    put('a', { created_at: new Date(Date.now() - 31 * 86_400_000).toISOString() });
    put('b', { state: 'strange' });
    put('c', { job_id: 'job_x' });
    put('d', { failure: { code: 1 } });
    writeFileSync(join(folder(), `job_${'e'.repeat(32)}.json`), '{');
    writeFileSync(join(folder(), 'notes.json'), '{}');

    expect(await states(world(4181).jobs)).toEqual([]);
    expect(readdirSync(folder())).toContain(`job_${'a'.repeat(32)}.json`);
    expect(await states(world().jobs)).toEqual(['interrupted']);
    expect(readdirSync(folder())).not.toContain(`job_${'a'.repeat(32)}.json`);
  });

  it('goes after 30 days, also that of a port that nobody uses and what was half written', async () => {
    await world().jobs.list();
    const old = new Date(Date.now() - 31 * 86_400_000);
    const names = [`job_${'a'.repeat(32)}.json`, `job_${'b'.repeat(32)}.json.part`, 'notes.json'];
    for (const name of names) {
      writeFileSync(join(folder(), name), JSON.stringify({ port: 4999 }));
      utimesSync(join(folder(), name), old, old);
    }
    const recent = `job_${'c'.repeat(32)}.json.part`;
    writeFileSync(join(folder(), recent), '{}');

    await world().jobs.list();

    expect(readdirSync(folder()).sort()).toEqual([recent, 'notes.json']);
  });

  it('cannot be kept without a folder: nothing runs, and it is asked again', async () => {
    let value: unknown = null;
    const runMcc = async () => ({ status: 200, exitCode: 0, body: envelope(0, settings(value)) });
    const { jobs, running } = world(4180, runMcc);

    for (const answer of [await jobs.start(trim(1)), await jobs.list(), await jobs.cancel('x')]) {
      expect(answer).toMatchObject({ status: 503 });
      expect(JSON.stringify(answer)).toContain('JOBS_UNAVAILABLE');
    }
    expect(running).toEqual([]);
    value = state;
    expect(await jobs.list()).toEqual([]);
  });
});

describe('a long order', () => {
  const plans: ReturnType<typeof fakeMcc>[] = [];
  afterEach(() => plans.splice(0).forEach((plan) => plan.remove()));
  const run = (plan: Plan, gone: AbortSignal, graceMs: number) => {
    const mcc = fakeMcc(plan);
    plans.push(mcc);
    const heard = vi.fn();
    const options = { command: mcc.command, env: mccEnvironment(process.env), cwd: tmpdir() };
    return { mcc, heard, answer: createLongRunner(options, graceMs)([], gone, heard) };
  };
  const progress = (pct: unknown) =>
    `${JSON.stringify({ type: 'progress', stage: 'trim', pct })}\n`;

  it('tells the progress of its stderr and nothing else', async () => {
    const stderr = `${progress(10)}not json\n{"type":"log"}\n${progress('x')}${progress(90)}`;
    const { heard, answer } = run({ stderr, waitMs: 50 }, new AbortController().signal, 1000);

    expect((await answer).status).toBe(200);
    expect(heard.mock.calls.map(([said]) => said.pct)).toEqual([10, 90]);
  });

  it('is stopped with what it started', async () => {
    const stop = new AbortController();
    const { mcc, answer } = run({ hang: true, child: true }, stop.signal, 5000);
    await vi.waitFor(() => expect(mcc.calls()).toHaveLength(2), 5000);
    const started = Date.now();
    stop.abort();

    expect((await answer).body).toContain('CANCELLED');
    expect(Date.now() - started).toBeLessThan(4000);
    const pid = mcc.calls()[1]?.pid ?? 0;
    await vi.waitFor(async () => expect(await alive(pid)).toBe(false));
  });

  it('leaves nothing behind when only what it started does not listen', async () => {
    const stop = new AbortController();
    const { mcc, answer } = run({ hang: true, stubborn: true }, stop.signal, 60_000);
    await vi.waitFor(() => expect(mcc.calls()).toHaveLength(2), 5000);
    stop.abort();

    expect((await answer).body).toContain('CANCELLED');
    const pid = mcc.calls()[1]?.pid ?? 0;
    await vi.waitFor(async () => expect(await alive(pid)).toBe(false));
  });

  it('that does not listen is ended after a while', async () => {
    const stop = new AbortController();
    const { mcc, answer } = run({ hang: true, deaf: true }, stop.signal, 200);
    await vi.waitFor(() => expect(mcc.calls()).toHaveLength(1), 5000);
    stop.abort();

    expect((await answer).body).toContain('CANCELLED');
  });

  it('that ends well in spite of it says what it did', async () => {
    const stop = new AbortController();
    const plan = { deaf: true, waitMs: 300, stdout: envelope(0, { render: { version: 4 } }) };
    const { mcc, answer } = run(plan, stop.signal, 5000);
    await vi.waitFor(() => expect(mcc.calls()).toHaveLength(1), 5000);
    stop.abort();

    expect(await answer).toMatchObject({ status: 200, exitCode: 0 });
  });
});

describe('the routes', () => {
  let panel: Panel;
  let mcc: ReturnType<typeof fakeMcc>;
  let headers: Record<string, string>;
  const path = `/api/videos/${VIDEO(1)}/trim`;
  const body = { project: 'uno', render: RENDER, in_s: '0.000', out_s: '8.000' };
  const post = (where: string, sent: unknown) =>
    panel.send(where, {
      method: 'POST',
      headers: { ...headers, origin: panel.origin, 'content-type': 'application/json' },
      body: JSON.stringify(sent),
    });

  beforeEach(async () => {
    mcc = fakeMcc({
      answers: {
        'config show': { stdout: envelope(0, settings()) },
        'video trim': { hang: true },
      },
    });
    panel = await startPanel({ mccCommand: mcc.command });
    headers = await panel.enter();
  });
  afterEach(async () => {
    await panel.close();
    mcc.remove();
  });
  const trims = () => mcc.calls().filter((call) => call.args?.[1] === 'trim');

  it('ask for a trim, list it and cancel it', async () => {
    const asked = await post(path, body);
    const { job } = (JSON.parse(asked.body) as { data: { job: Job } }).data;

    expect(asked.status).toBe(202);
    await vi.waitFor(() => expect(trims()).toHaveLength(1), 5000);
    const list = async () =>
      (JSON.parse((await panel.send('/api/jobs', { headers })).body) as { data: { items: Job[] } })
        .data.items;
    expect(await list()).toMatchObject([{ job_id: job.job_id, state: 'running' }]);
    expect((await post(`/api/jobs/${job.job_id}/cancel`, {})).status).toBe(200);
    await vi.waitFor(
      async () => expect(await list()).toMatchObject([{ state: 'cancelled' }]),
      5000,
    );
  });

  it.each([
    ['the same in and out', { ...body, in_s: '8.000' }],
    ['the out before the in', { ...body, in_s: '9' }],
    ['a sign', { ...body, in_s: '-1' }],
    ['no number', { ...body, out_s: 'NaN' }],
    ['a number that is not a text', { ...body, out_s: 8 }],
    ['a path', { ...body, project: '../uno' }],
    ['another render', { ...body, render: '--help' }],
    ['a field more', { ...body, actor: 'agent' }],
    ['a field less', { project: 'uno', render: RENDER, in_s: '0' }],
  ])('refuse %s without launching anything', async (_, sent) => {
    const reply = await post(path, sent);

    expect(reply.status).toBe(400);
    expect(trims()).toEqual([]);
  });

  it('refuse to cancel with anything in the body, and a job that is not there', async () => {
    expect((await post('/api/jobs/job_x/cancel', { a: 1 })).status).toBe(400);
    expect((await post('/api/jobs/job_x/cancel', {})).status).toBe(404);
    expect((await panel.send('/api/jobs?all=1', { headers })).status).toBe(400);
  });
});
