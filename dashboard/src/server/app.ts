// Every request goes through here, in this order: headers of a closed page, `Host`,
// request target, `Origin`, session and, only then, the closed list of orders. `/media` has
// a permission of its own, which a `<video>` can send.
import type { HttpBindings } from '@hono/node-server';
import { Hono } from 'hono';
import { bodyLimit } from 'hono/body-limit';

import {
  EXIT_CODE_HEADER,
  SESSION_HEADER,
  type Envelope,
  type SessionGrant,
} from '../shared/api.js';
import { given, refusal, type Answer } from './errors.js';
import { createJobs } from './jobs.js';
import type { RunLong, RunMcc } from './mcc.js';
import { createEvents } from './events.js';
import { createMedia } from './media.js';
import {
  decisionFor,
  isProjectId,
  isRenderId,
  isTrimPath,
  isVideoPath,
  orderFor,
  trimFor,
  trimmed,
} from './orders.js';
import { SESSION_LIFE_MS, type Sessions } from './session.js';
import type { Asset } from './static.js';
import { withVersions } from './versions.js';

const CONTENT_SECURITY_POLICY = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self'",
  "font-src 'self'",
  "media-src 'self'",
  "connect-src 'self'",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'none'",
].join('; ');

const HEADERS: Readonly<Record<string, string>> = {
  'Content-Security-Policy': CONTENT_SECURITY_POLICY,
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'X-Frame-Options': 'DENY',
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Cross-Origin-Resource-Policy': 'same-origin',
  'Cache-Control': 'no-store',
};

const MAX_BODY_BYTES = 1024;
// Room for the longest reason, whatever its letters.
const MAX_DECISION_BYTES = 16 * 1024;
// What a service worker that another program left registered on this port gets when the
// browser looks for its new version: it unregisters itself and answers no request.
const LEAVING_WORKER = `self.addEventListener('install', () => {
  self.skipWaiting();
});
self.addEventListener('activate', (event) => {
  event.waitUntil(self.registration.unregister());
});
`;
// Dots that climb or stay, encodings, backslashes and empty segments: no route of the panel
// has them.
const SUSPICIOUS_PATH = /\.\.|%|\\|\/\/|\/\.(\/|$)/;

export interface PanelOptions {
  /** The port it listens on: it is part of the only accepted `Host` and `Origin`. */
  port: number;
  sessions: Sessions;
  runMcc: RunMcc;
  /** For what takes long; the orders behind a page use `runMcc`. */
  runLong: RunLong;
  page: ReadonlyMap<string, Asset>;
  /** The link has been exchanged: what still holds it can go. */
  entered?: () => void;
}

/** Whether the cookie of that name is there with a value that is accepted. */
function carries(header: string, name: string, accepts: (value: string) => boolean): boolean {
  // Another program of this computer may have planted one with the same name: any will do.
  return header.split(';').some((pair) => {
    const [key, value] = pair.trim().split('=', 2);
    return key === name && accepts(value ?? '');
  });
}

function send(answer: Answer): Response {
  const headers = new Headers({ 'Content-Type': 'application/json; charset=utf-8' });
  if (answer.exitCode !== null) headers.set(EXIT_CODE_HEADER, String(answer.exitCode));
  if (answer.retryAfterS !== undefined) headers.set('Retry-After', String(answer.retryAfterS));
  return new Response(answer.body, { status: answer.status, headers });
}

/** A decision whose end is not known is not one that has failed. */
function settled(answer: Answer): Answer {
  const { command, error } = JSON.parse(answer.body) as Envelope;
  const unknown = error?.code === 'MCC_TIMEOUT' || error?.code === 'MCC_BAD_OUTPUT';
  return command === 'panel' && unknown ? refusal('DECISION_UNKNOWN', answer.exitCode) : answer;
}

/** The token, only if the body is exactly `{"token": "..."}`. */
function tokenOf(body: string): string | null {
  let document: unknown;
  try {
    document = JSON.parse(body);
  } catch {
    return null;
  }
  if (typeof document !== 'object' || document === null) return null;
  const [first, ...others] = Object.entries(document);
  if (first?.[0] !== 'token' || others.length > 0) return null;
  return typeof first[1] === 'string' ? first[1] : null;
}

export function createApp({ port, sessions, runMcc, runLong, page, entered }: PanelOptions) {
  const host = `localhost:${port}`;
  const origin = `http://${host}`;
  // Cookies do not tell ports apart: each panel has a name of its own.
  const mediaCookie = `mcc-media-${port}`;
  const media = createMedia(runMcc);
  const events = createEvents(runMcc);
  const jobs = createJobs({
    port,
    runMcc,
    runLong,
    tell: (job) => events.tell({ type: 'job', job }),
  });
  // The decisions that are being carried out, by their arguments (E10-REQ-03.7).
  const deciding = new Map<string, Promise<Answer>>();
  const app = new Hono<{ Bindings: HttpBindings }>();

  app.use(async (c, next) => {
    await next();
    for (const [name, value] of Object.entries(HEADERS)) c.res.headers.set(name, value);
  });

  app.use(async (c, next) => {
    if (c.req.header('host') !== host) return send(refusal('FORBIDDEN_HOST'));
    if (c.req.header('service-worker') === 'script') {
      const type = 'text/javascript; charset=utf-8';
      return new Response(LEAVING_WORKER, { headers: { 'Content-Type': type } });
    }
    // The target as it was sent: routing sees it already normalised.
    const target = c.env.incoming.url ?? '';
    const path = target.split('?', 1)[0] ?? '';
    if (!path.startsWith('/') || SUSPICIOUS_PATH.test(path)) return send(refusal('BAD_REQUEST'));
    // The browser says where a request comes from: only the panel itself asks of `/api`.
    const site = c.req.header('sec-fetch-site');
    if (path.startsWith('/api') && site !== undefined && site !== 'same-origin') {
      return send(refusal('FORBIDDEN_ORIGIN'));
    }
    const from = c.req.header('origin');
    const reads = c.req.raw.method === 'GET' || c.req.raw.method === 'HEAD';
    if (from === undefined ? !reads : from !== origin) return send(refusal('FORBIDDEN_ORIGIN'));
    return next();
  });

  app.post(
    '/api/session',
    bodyLimit({ maxSize: MAX_BODY_BYTES, onError: () => send(refusal('BAD_REQUEST')) }),
    async (c) => {
      const token = c.req.header('content-type') === 'application/json' && !c.req.url.includes('?');
      const given = token ? tokenOf(await c.req.text()) : null;
      if (given === null) return send(refusal('BAD_REQUEST'));
      const secret = sessions.exchange(given);
      if (secret === null) return send(refusal('LINK_REFUSED'));
      entered?.();
      // Read only, and never sent to `/api`: what an element of the page can show.
      c.header(
        'Set-Cookie',
        `${mediaCookie}=${sessions.mediaSecret()}; Path=/media; ` +
          `Max-Age=${SESSION_LIFE_MS / 1000}; HttpOnly; SameSite=Strict`,
      );
      return c.json({ secret } satisfies SessionGrant);
    },
  );

  app.use('/api/*', async (c, next) => {
    if (sessions.accepts(c.req.header(SESSION_HEADER) ?? '')) return next();
    return send(refusal('SESSION_EXPIRED'));
  });

  app.get('/api/events', (c) => {
    if (c.req.raw.method !== 'GET' || c.req.url.includes('?')) return send(refusal('BAD_REQUEST'));
    const secret = c.req.header(SESSION_HEADER) ?? '';
    const stream = events.open(() => sessions.accepts(secret), c.req.raw.signal);
    return stream ?? send(refusal('PANEL_BUSY'));
  });

  app.get('/api/jobs', async (c) => {
    if (c.req.raw.method !== 'GET' || c.req.url.includes('?')) return send(refusal('BAD_REQUEST'));
    const items = await jobs.list();
    return send(Array.isArray(items) ? given({ items }) : items);
  });

  app.post(
    '/api/jobs/:id/cancel',
    bodyLimit({ maxSize: MAX_BODY_BYTES, onError: () => send(refusal('BAD_REQUEST')) }),
    async (c) => {
      const plain = c.req.header('content-type') === 'application/json' && !c.req.url.includes('?');
      if (!plain || (await c.req.text()) !== '{}') return send(refusal('BAD_REQUEST'));
      const job = await jobs.cancel(c.req.param('id'));
      return send('status' in job ? job : given({ job }));
    },
  );

  app.post(
    '/api/videos/*',
    bodyLimit({ maxSize: MAX_DECISION_BYTES, onError: () => send(refusal('BAD_REQUEST')) }),
    async (c) => {
      const { pathname, search } = new URL(c.req.url);
      const plain = c.req.header('content-type') === 'application/json' && search === '';
      if (plain && isTrimPath(pathname)) {
        const trim = trimFor(pathname, await c.req.text());
        if (!trim) return send(refusal('BAD_REQUEST'));
        // Answered as soon as it is written down: the trim runs behind.
        const job = await jobs.start(trim);
        return send('status' in job ? job : given({ job }, 202));
      }
      const args = plain ? decisionFor(pathname, await c.req.text()) : null;
      if (!args) return send(refusal('BAD_REQUEST'));
      const key = JSON.stringify(args);
      let answer = deciding.get(key);
      if (!answer) {
        // Without the signal of the request: closing the page does not stop it halfway.
        answer = runMcc(args)
          .then(settled)
          .finally(() => deciding.delete(key));
        deciding.set(key, answer);
      }
      const ended = await answer;
      return send({ ...ended, body: trimmed(pathname, ended.body) });
    },
  );

  app.all('/api/*', async (c) => {
    const url = new URL(c.req.url);
    const args = c.req.raw.method === 'GET' ? orderFor(url.pathname, url.searchParams) : null;
    if (!args) return send(refusal('BAD_REQUEST'));
    const { signal } = c.req.raw;
    let answer = await runMcc(args, signal);
    if (isVideoPath(url.pathname)) {
      const project = url.searchParams.get('project') ?? '';
      answer = await withVersions(answer, project, runMcc, signal);
    }
    return send({ ...answer, body: trimmed(url.pathname, answer.body) });
  });

  app.all('/media/:render', async (c) => {
    // Absent in some requests of a player; then the cookie alone says who asks.
    const site = c.req.header('sec-fetch-site');
    if (site !== undefined && site !== 'same-origin') return send(refusal('FORBIDDEN_ORIGIN'));
    const cookies = c.req.header('cookie') ?? '';
    if (!carries(cookies, mediaCookie, (value) => sessions.acceptsMedia(value))) {
      return send(refusal('SESSION_EXPIRED'));
    }
    const { method, signal } = c.req.raw;
    const [first, ...others] = new URL(c.req.url).searchParams;
    const render = c.req.param('render');
    if (
      (method !== 'GET' && method !== 'HEAD') ||
      first?.[0] !== 'project' ||
      others.length > 0 ||
      !isProjectId(first[1]) ||
      !isRenderId(render)
    ) {
      return send(refusal('BAD_REQUEST'));
    }
    const served = await media({
      project: first[1],
      render,
      range: c.req.header('range'),
      head: method === 'HEAD',
      gone: signal,
      cut: () => c.env.outgoing.destroy(),
    });
    return served instanceof Response ? served : send(served);
  });

  app.all('*', (c) => {
    const asked = c.env.incoming.url ?? '';
    const asset = c.req.raw.method === 'GET' ? page.get(asked) : undefined;
    if (!asset) return send(refusal('BAD_REQUEST'));
    return new Response(asset.body, { headers: { 'Content-Type': asset.type } });
  });

  // Nothing of the request or of the error is written: either could hold the secret.
  app.onError(() => send(refusal('PANEL_FAILED')));
  return app;
}
