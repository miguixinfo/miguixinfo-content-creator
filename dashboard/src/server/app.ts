// Every request goes through here, in this order: headers of a closed page, `Host`,
// request target, `Origin`, session and, only then, the closed list of orders.
import type { HttpBindings } from '@hono/node-server';
import { Hono } from 'hono';
import { bodyLimit } from 'hono/body-limit';

import { EXIT_CODE_HEADER, SESSION_HEADER, type SessionGrant } from '../shared/api.js';
import { refusal, type Answer } from './errors.js';
import type { RunMcc } from './mcc.js';
import { orderFor } from './orders.js';
import type { Sessions } from './session.js';
import type { Asset } from './static.js';

const CONTENT_SECURITY_POLICY = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self'",
  "font-src 'self'",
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
// Dots that climb, encodings, backslashes and empty segments: no route of the panel has them.
const SUSPICIOUS_PATH = /\.\.|%|\\|\/\//;

export interface PanelOptions {
  /** The port it listens on: it is part of the only accepted `Host` and `Origin`. */
  port: number;
  sessions: Sessions;
  runMcc: RunMcc;
  page: ReadonlyMap<string, Asset>;
}

function send(answer: Answer): Response {
  const headers = new Headers({ 'Content-Type': 'application/json; charset=utf-8' });
  if (answer.exitCode !== null) headers.set(EXIT_CODE_HEADER, String(answer.exitCode));
  return new Response(answer.body, { status: answer.status, headers });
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

export function createApp({ port, sessions, runMcc, page }: PanelOptions) {
  const host = `localhost:${port}`;
  const origin = `http://${host}`;
  const app = new Hono<{ Bindings: HttpBindings }>();

  app.use(async (c, next) => {
    await next();
    for (const [name, value] of Object.entries(HEADERS)) c.res.headers.set(name, value);
  });

  app.use(async (c, next) => {
    if (c.req.header('host') !== host) return send(refusal('FORBIDDEN_HOST'));
    // The target as it was sent: routing sees it already normalised.
    const target = c.env.incoming.url ?? '';
    const path = target.split('?', 1)[0] ?? '';
    if (!path.startsWith('/') || SUSPICIOUS_PATH.test(path)) return send(refusal('BAD_REQUEST'));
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
      return c.json({ secret } satisfies SessionGrant);
    },
  );

  app.all('/api/*', async (c) => {
    if (!sessions.accepts(c.req.header(SESSION_HEADER) ?? '')) {
      return send(refusal('SESSION_EXPIRED'));
    }
    const url = new URL(c.req.url);
    const args = c.req.raw.method === 'GET' ? orderFor(url.pathname, url.searchParams) : null;
    return send(args ? await runMcc(args) : refusal('BAD_REQUEST'));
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
