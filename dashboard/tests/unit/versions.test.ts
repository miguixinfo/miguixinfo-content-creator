// E10-REQ-02.7 and 02.8, on the server: one question of the page, the orders of `mcc` behind.
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { MAX_RUNNING } from '../../src/server/mcc.js';
import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel, type Panel } from '../support/panel.js';

const VIDEO = `vid_${'1'.repeat(26)}`;
const id = (n: number) => `rnd_${String(n).repeat(26)}`;
const render = (version: number, kind: 'preview' | 'final') => ({
  render_id: id(version),
  kind,
  version,
  path: `renders/v00${version}.mp4`,
  sha256: 'a'.repeat(64),
  duration_s: 10 + version,
});

const mcc = fakeMcc();
let panel: Panel;
let session: Record<string, string>;

beforeAll(async () => {
  panel = await startPanel({ mccCommand: mcc.command });
  session = await panel.enter();
});

afterAll(async () => {
  await panel.close();
  mcc.remove();
});

const shown = (renders: unknown[], approval: unknown = null) =>
  envelope(0, {
    video: { id: VIDEO, title: 'Saturno', kind: 'generated', status: 'review', renders, approval },
    path: '/store/projects/uno/videos/a',
  });
const facts = envelope(0, {
  created_at: '2026-12-24T10:00:00+00:00',
  frame_rate: '30000/1001',
  parent_render_id: `rnd_${'1'.repeat(26)}`,
  path: '/store/v001.mp4',
  sha256: 'a'.repeat(64),
});

const ask = async (path = `/api/videos/${VIDEO}?project=uno`) => {
  const reply = await panel.send(path, { headers: session });
  return { status: reply.status, body: JSON.parse(reply.body), text: reply.body };
};
const since = (before: number) =>
  mcc
    .calls()
    .slice(before)
    .filter((call) => call.event === 'start')
    .map((call) => call.args?.join(' '));

describe('a video and its versions', () => {
  it('says why it was rejected, only while it is, and the ends of each fingerprint', async () => {
    const decisions = [
      { decision: 'rejected', reason: 'Antes' },
      { decision: 'approved', source: 'x' },
      { decision: 'rejected', reason: 'Demasiado largo' },
    ];
    const video = {
      id: VIDEO,
      title: 'Saturno',
      approval: null,
      decisions,
      renders: [
        { ...render(2, 'final'), sha256: `a3f9${'0'.repeat(57)}c21` },
        { ...render(1, 'final'), sha256: 'not a fingerprint' },
      ],
    };
    mcc.plan({ stdout: envelope(0, { video: { ...video, status: 'rejected' } }) });
    const rejected = (await ask()).body.data;
    mcc.plan({ stdout: envelope(0, { video: { ...video, status: 'review' } }) });
    const reviewed = (await ask()).body.data;

    expect([rejected.rejection, reviewed.rejection]).toEqual(['Demasiado largo', null]);
    expect(rejected.versions.map((one: { fingerprint: string }) => one.fingerprint)).toEqual([
      'a3f9…c21',
      null,
    ]);
  });

  it('gives each version with its facts and both marks, the newest first', async () => {
    mcc.plan({
      stdout: shown([render(1, 'final'), render(2, 'final'), render(3, 'preview')], {
        render_id: id(1),
        sha256: 'a'.repeat(64),
      }),
      answers: { 'asset resolve': { stdout: facts } },
    });
    const before = mcc.calls().length;

    const { status, body, text } = await ask();

    expect(status).toBe(200);
    const version = (n: number, kind: string, approved: boolean, latest: boolean) => ({
      render_id: id(n),
      version: n,
      kind,
      duration_s: 10 + n,
      created_at: '2026-12-24T10:00:00+00:00',
      frame_rate: '30000/1001',
      approved,
      latest_final: latest,
      fingerprint: 'aaaa…aaa',
      parent_render_id: `rnd_${'1'.repeat(26)}`,
    });
    expect(body.data).toStrictEqual({
      video_id: VIDEO,
      title: 'Saturno',
      kind: 'generated',
      status: 'review',
      rejection: null,
      versions: [
        version(3, 'preview', false, false),
        version(2, 'final', false, true),
        version(1, 'final', true, false),
      ],
    });
    expect(text).not.toContain('/store');
    expect(text).not.toContain('a'.repeat(64));
    expect(since(before)[0]).toBe(`video show ${VIDEO} --project uno`);
    expect(since(before).slice(1).sort()).toEqual(
      [1, 2, 3].map((n) => `asset resolve ${id(n)} --project uno`),
    );
  });

  it('never has all the places of the launcher taken', async () => {
    const many = Array.from({ length: 9 }, (_, index) => render(index + 1, 'preview'));
    mcc.plan({ stdout: shown(many), answers: { 'asset resolve': { stdout: facts, waitMs: 100 } } });
    const before = mcc.calls().length;

    const { body } = await ask();

    expect(body.data.versions).toHaveLength(9);
    let running = 0;
    let most = 0;
    for (const call of mcc.calls().slice(before)) {
      running += call.event === 'start' ? 1 : -1;
      most = Math.max(most, running);
    }
    expect(most).toBeGreaterThan(1);
    expect(most).toBeLessThan(MAX_RUNNING);
  });

  it('gives a video without renders, and asks nothing else', async () => {
    mcc.plan({ stdout: shown([]) });
    const before = mcc.calls().length;

    const { body } = await ask();

    expect(body.data.versions).toEqual([]);
    expect(since(before)).toHaveLength(1);
  });

  it('keeps a version whose file mcc cannot use, with a warning without its path', async () => {
    const failed = JSON.parse(envelope(3)) as { error: { message: string; code: string } };
    failed.error = { ...failed.error, code: 'RENDER_UNREADABLE', message: '/store/secret' };
    mcc.plan({
      stdout: shown([render(1, 'final')]),
      answers: { 'asset resolve': { exit: 3, stdout: JSON.stringify(failed) } },
    });

    const { status, body, text } = await ask();

    expect(status).toBe(200);
    expect(body.data.versions).toMatchObject([{ version: 1, created_at: null, frame_rate: null }]);
    expect(body.warnings).toEqual([
      { code: 'RENDER_UNREADABLE', message: 'No se ha podido leer el archivo de la versión 1.' },
    ]);
    expect(text).not.toContain('/store');
  });

  it('fails whole when the panel cannot ask, instead of showing half', async () => {
    mcc.plan({
      stdout: shown([render(1, 'final')]),
      answers: { 'asset resolve': { stdout: 'Traceback' } },
    });

    const { status, body } = await ask();

    expect(status).toBe(502);
    expect(body.error.code).toBe('MCC_BAD_OUTPUT');
  });

  it('asks nothing about a render whose identifier is not one of mcc', async () => {
    const forged = ['--help', '--project=otro', '-x', `rnd_\0${'1'.repeat(25)}`];
    const renders = forged.map((render_id, index) => ({
      ...render(index + 1, 'preview'),
      render_id,
    }));
    mcc.plan({
      stdout: shown([...renders, render(5, 'final')]),
      answers: { 'asset resolve': { stdout: facts } },
    });
    const before = mcc.calls().length;

    const { status, body } = await ask();

    expect(status).toBe(200);
    expect(since(before).slice(1)).toEqual([`asset resolve ${id(5)} --project uno`]);
    expect(body.data.versions).toHaveLength(5);
    for (const one of body.data.versions.slice(1)) {
      expect(one).toMatchObject({ created_at: null, frame_rate: null });
    }
    expect(body.warnings).toEqual(
      [4, 3, 2, 1].map((n) => ({
        code: 'BAD_RENDER_ID',
        message: `No se ha podido leer el archivo de la versión ${n}.`,
      })),
    );
  });

  it('reads the files of the twenty newest versions only, and says so once', async () => {
    const many = Array.from({ length: 25 }, (_, index) => ({
      ...render(index + 1, 'preview'),
      render_id: `rnd_${String(index + 1).padStart(26, '0')}`,
    }));
    mcc.plan({ stdout: shown(many), answers: { 'asset resolve': { stdout: facts } } });
    const before = mcc.calls().length;

    const { body } = await ask();

    expect(since(before).slice(1).sort()).toEqual(
      many
        .slice(5)
        .map((one) => `asset resolve ${one.render_id} --project uno`)
        .sort(),
    );
    const dated = body.data.versions.map((one: { created_at: unknown }) => one.created_at !== null);
    expect(dated).toEqual([...Array<boolean>(20).fill(true), ...Array<boolean>(5).fill(false)]);
    expect(body.warnings).toEqual([
      {
        code: 'VERSIONS_NOT_READ',
        message:
          'Solo se lee el archivo de las 20 versiones más nuevas: las demás salen sin fecha ni cadencia.',
      },
    ]);
  });

  it('passes on the failure of video show, without asking anything else', async () => {
    mcc.plan({ exit: 4 });
    const before = mcc.calls().length;

    const { status, body } = await ask();

    expect([status, body.error.code, body.data]).toEqual([404, 'SOME_CODE', null]);
    expect(since(before)).toHaveLength(1);
  });

  it.each([
    `/api/videos/${VIDEO}`,
    `/api/videos/${VIDEO}?project=--help`,
    `/api/videos/${VIDEO}?project=uno&video=${VIDEO}`,
    '/api/videos/vid_1?project=uno',
    '/api/videos/--help?project=uno',
    '/api/videos/:id?project=uno',
    `/api/videos/${VIDEO}/approve?project=uno`,
  ])('answers 400 to %s without launching mcc', async (path) => {
    const before = mcc.calls().length;

    expect((await ask(path)).status).toBe(400);
    expect(mcc.calls().length).toBe(before);
  });
});
