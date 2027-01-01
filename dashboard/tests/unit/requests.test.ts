// E10-REQ-10, 10.1, 10.2, 10.5 and the server part of 10.6.
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';

import { PANEL_ERRORS } from '../../src/server/errors.js';
import { DECISION_ROUTES, ROUTES } from '../../src/server/orders.js';
import { fakeMcc } from '../support/fake.js';
import { send, startPanel, type Panel, type Reply } from '../support/panel.js';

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

let launched = 0;
afterEach(() => {
  launched = mcc.calls().length;
});

/** Whether `mcc` has not run since the last test. */
const untouched = () => mcc.calls().length === launched;
const code = (reply: Reply) => (JSON.parse(reply.body) as { error: { code: string } }).error.code;

// Every route of the list, so that a new one is covered by itself.
const API = [
  ...ROUTES,
  ...DECISION_ROUTES,
  '/api/events',
  '/api/jobs',
  '/api/jobs/x/cancel',
  '/api/videos/:id/trim',
  '/api/unknown',
];
const VIDEO = `vid_${'1'.repeat(26)}`;

describe('the session', () => {
  it.each([
    ['none', {}],
    ['an empty one', { 'x-mcc-session': '' }],
    ['a made up one', { 'x-mcc-session': 'a'.repeat(43) }],
    ['a cookie', { cookie: 'x-mcc-session=' }],
  ])('refuses with 401 a request with %s', async (_, headers) => {
    for (const path of [...API, '/api/videos?project=uno']) {
      const reply = await panel.send(path, { headers });

      expect([reply.status, code(reply)]).toEqual([401, 'SESSION_EXPIRED']);
    }
    expect(untouched()).toBe(true);
  });

  it('is not given in a cookie', async () => {
    const reply = await panel.send('/api/projects', { headers: session });

    expect(reply.status).toBe(200);
    expect(reply.headers['set-cookie']).toBeUndefined();
  });
});

describe('Host', () => {
  it.each([
    ['evil.test'],
    ['127.0.0.1:PORT'],
    ['localhost:1'],
    ['localhost'],
    ['localhost.evil.test:PORT'],
    ['LOCALHOST:PORT'],
    ['[::1]:PORT'],
  ])('refuses %s with 403, session or not', async (given) => {
    const host = given.replace('PORT', String(panel.port));

    for (const path of ['/', ...API]) {
      const reply = await panel.send(path, { headers: { ...session, host } });

      expect([reply.status, code(reply)]).toEqual([403, 'FORBIDDEN_HOST']);
    }
    expect(untouched()).toBe(true);
  });
});

describe('Origin', () => {
  const others = ['http://evil.test', 'http://localhost:1', 'null', 'https://localhost:PORT'];

  it.each(others)('refuses a request that comes from %s', async (given) => {
    const origin = given.replace('PORT', String(panel.port));
    for (const method of ['GET', 'POST', 'OPTIONS']) {
      for (const path of [...API, '/api/session']) {
        const reply = await panel.send(path, { method, headers: { ...session, origin } });

        expect([reply.status, code(reply)]).toEqual([403, 'FORBIDDEN_ORIGIN']);
        expect(reply.headers['access-control-allow-origin']).toBeUndefined();
      }
    }
    expect(untouched()).toBe(true);
  });

  it.each(['POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'])(
    'refuses a %s without it, also to enter',
    async (method) => {
      for (const path of [...API, '/api/session']) {
        const reply = await panel.send(path, { method, headers: session });

        expect([reply.status, code(reply)]).toEqual([403, 'FORBIDDEN_ORIGIN']);
      }
      expect(untouched()).toBe(true);
    },
  );

  it('accepts the origin of the panel', async () => {
    const headers = { ...session, origin: panel.origin };

    expect((await panel.send('/api/projects', { headers })).status).toBe(200);
  });
});

describe('Sec-Fetch-Site', () => {
  it.each(['cross-site', 'same-site', 'none', ''])('refuses «%s» in /api', async (site) => {
    const headers = { ...session, 'sec-fetch-site': site };

    for (const path of [...API, '/api/session']) {
      const reply = await panel.send(path, { headers });

      expect([reply.status, code(reply)]).toEqual([403, 'FORBIDDEN_ORIGIN']);
    }
    expect(untouched()).toBe(true);
  });

  it('accepts the panel itself, and the page from anywhere', async () => {
    const own = { ...session, 'sec-fetch-site': 'same-origin' };

    expect((await panel.send('/api/projects', { headers: own })).status).toBe(200);
    expect((await panel.send('/', { headers: { 'sec-fetch-site': 'cross-site' } })).status).toBe(
      200,
    );
  });
});

describe('a service worker left on this port by another program', () => {
  it.each(['/sw.js', '/', '/api/anything?v=1', '/worker/../sw.js'])(
    'is told to leave, whatever it asks for: %s',
    async (path) => {
      const reply = await panel.send(path, { headers: { 'service-worker': 'script' } });

      expect(reply.status).toBe(200);
      expect(reply.headers['content-type']).toBe('text/javascript; charset=utf-8');
      expect(reply.headers['cache-control']).toBe('no-store');
      expect(reply.body).toContain("addEventListener('install'");
      expect(reply.body).toContain("addEventListener('activate'");
      expect(reply.body).toContain('self.registration.unregister()');
      expect(reply.body).not.toContain('fetch');
      expect(reply.headers['clear-site-data']).toBeUndefined();
      expect(untouched()).toBe(true);
    },
  );

  it('is not answered to another host', async () => {
    const headers = { 'service-worker': 'script', host: 'evil.test' };

    expect((await panel.send('/sw.js', { headers })).status).toBe(403);
  });
});

describe('only identifiers and known orders', () => {
  const videos = '/api/videos?project=uno';

  it.each([
    // Paths.
    '/api/videos?project=../uno',
    '/api/videos?project=%2e%2e%2funo',
    '/api/videos?project=/etc/passwd',
    '/api/videos?project=uno/dos',
    '/api/videos/../projects',
    '/api/./projects',
    '/./api/projects',
    '/api/projects/.',
    '/api/%70rojects',
    '/api//projects',
    '/../api/projects',
    'http://evil.test/api/projects',
    // Options in the place of identifiers.
    '/api/videos?project=--help',
    '/api/videos?project=-uno',
    `${videos}&cursor=--content-root`,
    `${videos}&limit=--help`,
    // Unknown orders, fields and values.
    '/api/unknown',
    '/api/videos/vid_1',
    '/api/projects/',
    '/api/projects?project=uno',
    '/api/videos',
    '/api/videos?project=',
    '/api/videos?project=Uno',
    `/api/videos?project=${'a'.repeat(65)}`,
    `${videos}&status=idea`,
    // One project and one account, by identifier.
    '/api/project',
    '/api/project?project=--help',
    '/api/project?project=../uno',
    '/api/project?project=uno&limit=1',
    '/api/account',
    '/api/account?account=',
    '/api/account?account=-uno',
    '/api/account?account=..%2Funo',
    '/api/account?account=Uno',
    `/api/account?account=${'a'.repeat(65)}`,
    '/api/account?account=uno&account=dos',
    '/api/account?project=uno',
    `${videos}&project=dos`,
    `${videos}&limit=0`,
    `${videos}&limit=501`,
    `${videos}&limit=1e2`,
    `${videos}&cursor=a%20b`,
    `${videos}&cursor=`,
    // What waits, of every project: it takes no other filter.
    '/api/queue?project=uno',
    '/api/queue?status=idea',
    '/api/queue?limit=501',
    // The changes.
    '/api/events?since=1',
    // What would stop a send.
    `/api/videos/${VIDEO}/preflight`,
    `/api/videos/${VIDEO}/preflight?project=uno`,
    `/api/videos/${VIDEO}/preflight?project=uno&account=--upload`,
    `/api/videos/${VIDEO}/preflight?project=uno&account=uno&upload=1`,
    '/api/videos/--upload/preflight?project=uno&account=uno',
    // A decision is not a question.
    `/api/videos/${VIDEO}/approve?project=uno`,
    `/api/videos/${VIDEO}/reject?project=uno`,
    `/api/videos/${VIDEO}/trim?project=uno`,
  ])('answers 400 to %s without launching mcc', async (path) => {
    const reply = await panel.send(path, { headers: session });

    expect([reply.status, code(reply)]).toEqual([400, 'BAD_REQUEST']);
    expect(untouched()).toBe(true);
  });

  // The HTTP adapter refuses it by itself, before the panel sees it: an empty answer.
  it('answers 400 to a backslash without launching mcc', async () => {
    const reply = await panel.send('/api\\projects', { headers: session });

    expect([reply.status, reply.body]).toEqual([400, '']);
    expect(untouched()).toBe(true);
  });

  it.each(['HEAD', 'POST', 'DELETE'])('does not run an order with %s', async (method) => {
    const headers = { ...session, origin: panel.origin };

    expect((await panel.send('/api/projects', { method, headers })).status).toBe(400);
    expect(untouched()).toBe(true);
  });

  it('asks for one project and one account', async () => {
    await panel.send('/api/project?project=uno', { headers: session });
    await panel.send('/api/account?account=cuenta-uno', { headers: session });

    const args = mcc.calls().flatMap((call) => (call.event === 'start' ? [call.args] : []));
    expect(args.slice(-2)).toEqual([
      ['project', 'show', 'uno'],
      ['account', 'show', 'cuenta-uno'],
    ]);
  });

  it('turns a good request into the arguments of the order, and no others', async () => {
    await panel.send(`${videos}&limit=500&cursor=YWJj_-0=`, { headers: session });
    await panel.send('/api/projects', { headers: session });

    const args = mcc.calls().flatMap((call) => (call.event === 'start' ? [call.args] : []));
    expect(args.slice(-2)).toEqual([
      ['video', 'list', '--project', 'uno', '--limit', '500', '--cursor', 'YWJj_-0='],
      ['project', 'list'],
    ]);
  });

  it.each([
    ['another field', '{"token": "x", "extra": 1}', 'application/json'],
    ['no token', '{}', 'application/json'],
    ['a token that is not text', '{"token": 1}', 'application/json'],
    ['something that is not JSON', 'token', 'application/json'],
    ['a bare value', 'null', 'application/json'],
    ['another type', '{"token": "x"}', 'text/plain'],
    ['too much', `{"token": "${'a'.repeat(2000)}"}`, 'application/json'],
  ])('refuses to enter with %s', async (_, body, type) => {
    const headers = { origin: panel.origin, 'content-type': type };

    const reply = await panel.send('/api/session', { method: 'POST', headers, body });

    expect([reply.status, code(reply)]).toEqual([400, 'BAD_REQUEST']);
  });
});

describe('a closed page', () => {
  it('serves the built page and its files, without a session', async () => {
    for (const [path, type] of [
      ['/', 'text/html; charset=utf-8'],
      ['/index.html', 'text/html; charset=utf-8'],
      ['/assets/app.js', 'text/javascript; charset=utf-8'],
    ] as const) {
      const reply = await panel.send(path);

      expect([reply.status, reply.headers['content-type']]).toEqual([200, type]);
    }
  });

  it.each(['/assets/other.map', '/assets/', '/etc/passwd', '/?t=1', '/favicon.ico'])(
    'does not serve %s',
    async (path) => {
      expect((await panel.send(path)).status).toBe(400);
    },
  );

  it('sends the headers in every answer, refusals included', async () => {
    const replies = [
      await panel.send('/'),
      await panel.send('/api/projects', { headers: session }),
      await panel.send('/api/projects'),
      await panel.send('/nothing'),
      await send(panel.port, '/', { headers: { host: 'evil.test' } }),
    ];

    for (const { headers } of replies) {
      const policy = String(headers['content-security-policy']);
      expect(policy).toContain("default-src 'none'");
      expect(policy).toContain("frame-ancestors 'none'");
      // Nothing from another server, nothing inline and no `eval`.
      expect(policy).not.toMatch(/https?:|\*|unsafe|data:|blob:/);
      expect(headers['x-content-type-options']).toBe('nosniff');
      expect(headers['referrer-policy']).toBe('no-referrer');
      expect(headers['x-frame-options']).toBe('DENY');
      expect(headers['cache-control']).toBe('no-store');
    }
  });

  it('has its own error codes, none of them of mcc', async () => {
    const { default: catalog } = await import('../../../schemas/error-codes.json', {
      with: { type: 'json' },
    });

    expect(Object.keys(PANEL_ERRORS).filter((name) => name in catalog.errors)).toEqual([]);
  });
});
