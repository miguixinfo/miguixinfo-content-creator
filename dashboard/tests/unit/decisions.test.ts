// Approving and rejecting, on the server: the order of `mcc`, once, and nothing else
// (E10-REQ-03, 03.3, 03.4, 03.6, 03.7 and INV-6.15).
import { request } from 'node:http';

import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel, type Panel } from '../support/panel.js';

const VIDEO = `vid_${'1'.repeat(26)}`;
const RENDER = `rnd_${'2'.repeat(26)}`;
const APPROVE = `/api/videos/${VIDEO}/approve`;
const REJECT = `/api/videos/${VIDEO}/reject`;

let mcc: ReturnType<typeof fakeMcc>;
let panel: Panel;
let headers: Record<string, string>;

beforeEach(async () => {
  mcc = fakeMcc({ stdout: envelope(0, { changed: true }) });
  panel = await startPanel({ mccCommand: mcc.command });
  headers = {
    ...(await panel.enter()),
    origin: panel.origin,
    'content-type': 'application/json',
  };
});
afterEach(async () => {
  await panel.close();
  mcc.remove();
});

const post = (path: string, body: unknown, more: Record<string, string> = {}) =>
  panel.send(path, {
    method: 'POST',
    headers: { ...headers, ...more },
    body: typeof body === 'string' ? body : JSON.stringify(body),
  });
const launched = () =>
  mcc.calls().flatMap((call) => (call.event === 'start' ? [call.args ?? []] : []));

describe('a decision', () => {
  it('is the order of Miguel with the render that is on the screen', async () => {
    const reply = await post(APPROVE, { project: 'uno', render: RENDER });

    expect([reply.status, reply.headers['x-mcc-exit-code']]).toEqual([200, '0']);
    expect(launched()).toEqual([
      [
        ...['video', 'approve', VIDEO, '--project', 'uno', '--render', RENDER],
        ...['--by', 'owner', '--source', 'panel', '--actor', 'owner'],
      ],
    ]);
  });

  it('carries the reason of a rejection in one piece, whatever it looks like', async () => {
    await post(REJECT, { project: 'uno', reason: ' --actor agent; $(id)\nDos líneas ' });

    expect(launched()).toEqual([
      [
        ...['video', 'reject', VIDEO, '--project', 'uno'],
        ...['--reason=--actor agent; $(id)\nDos líneas', '--actor', 'owner'],
      ],
    ]);
  });

  it.each([
    [APPROVE, {}],
    [APPROVE, { project: 'uno' }],
    [APPROVE, { project: 'uno', render: '--help' }],
    [APPROVE, { project: '../uno', render: RENDER }],
    [APPROVE, { project: 'uno', render: RENDER, source: 'x' }],
    [APPROVE, { project: 'uno', render: [RENDER] }],
    [APPROVE, { project: 'uno', render: RENDER, video: VIDEO }],
    [APPROVE, 'null'],
    [APPROVE, 'nothing'],
    [REJECT, { project: 'uno' }],
    [REJECT, { project: 'uno', reason: '' }],
    [REJECT, { project: 'uno', reason: ' \n ' }],
    [REJECT, { project: 'uno', reason: 'a\u0000b' }],
    [REJECT, { project: 'uno', reason: 'a'.repeat(2001) }],
    [REJECT, { project: 'uno', reason: 'a'.repeat(20_000) }],
    [`${APPROVE}?project=uno`, { project: 'uno', render: RENDER }],
    ['/api/videos/--help/approve', { project: 'uno', render: RENDER }],
    [`/api/videos/${VIDEO}/publish`, { project: 'uno' }],
    [`/api/videos/${VIDEO}`, { project: 'uno' }],
  ])('of %s with %j is refused without launching mcc', async (path, body) => {
    const reply = await post(path, body);

    expect(reply.status).toBe(400);
    expect(reply.body).toContain('BAD_REQUEST');
    expect(launched()).toEqual([]);
  });

  it('needs JSON, a session and the page of the panel', async () => {
    const body = { project: 'uno', render: RENDER };

    expect((await post(APPROVE, body, { 'content-type': 'text/plain' })).status).toBe(400);
    expect((await post(APPROVE, body, { 'x-mcc-session': 'another' })).status).toBe(401);
    expect((await post(APPROVE, body, { origin: 'http://evil.test' })).status).toBe(403);
    expect(launched()).toEqual([]);
  });

  it('asked twice at once is carried out once, and both get its answer', async () => {
    mcc.plan({ waitMs: 300, stdout: envelope(0, { changed: true }) });
    const body = { project: 'uno', render: RENDER };

    const [one, other] = await Promise.all([post(APPROVE, body), post(APPROVE, body)]);

    expect(launched()).toHaveLength(1);
    expect([one.status, other.status]).toEqual([200, 200]);
    expect(one.body).toBe(other.body);
  });

  it('is carried out again when the one before has ended', async () => {
    mcc.plan({ exit: 5 });
    const failed = await post(APPROVE, { project: 'uno', render: RENDER });
    await post(APPROVE, { project: 'uno', render: RENDER });

    expect([failed.status, failed.headers['x-mcc-exit-code']]).toEqual([409, '5']);
    expect(launched()).toHaveLength(2);
  });

  it('whose answer is not understood may have been written: it is not said to have failed', async () => {
    mcc.plan({ stdout: 'half an ans' });
    const reply = await post(APPROVE, { project: 'uno', render: RENDER });

    expect(reply.status).toBe(504);
    expect(reply.body).toContain('DECISION_UNKNOWN');
  });

  it('goes on to its end when the page is closed', async () => {
    mcc.plan({ waitMs: 500, stdout: envelope(0, { changed: true }) });
    const outgoing = request({
      host: '127.0.0.1',
      port: panel.port,
      path: APPROVE,
      method: 'POST',
      headers: { ...headers, host: `localhost:${panel.port}` },
    });
    outgoing.on('error', () => {});
    outgoing.end(JSON.stringify({ project: 'uno', render: RENDER }));
    await expect.poll(() => launched().length).toBe(1);
    outgoing.destroy();

    await expect.poll(() => mcc.calls().filter((call) => call.event === 'end').length).toBe(1);
  });
});
