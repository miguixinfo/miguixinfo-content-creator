// A panel started as `npm start` does, and requests exactly as the test writes them.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { request, type IncomingHttpHeaders, type Server } from 'node:http';
import { createServer, type AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { start, type StartOptions } from '../../src/server/panel.js';

export async function freePort(): Promise<number> {
  const server = createServer();
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done));
  const { port } = server.address() as AddressInfo;
  await new Promise((done) => server.close(done));
  return port;
}

export function webFolder(): string {
  const folder = mkdtempSync(join(tmpdir(), 'web-'));
  mkdirSync(join(folder, 'assets'));
  writeFileSync(join(folder, 'index.html'), '<!doctype html><title>Panel</title>');
  writeFileSync(join(folder, 'assets', 'app.js'), 'export {};');
  writeFileSync(join(folder, 'assets', 'other.map'), 'not served');
  return folder;
}

export interface Reply {
  status: number;
  headers: IncomingHttpHeaders;
  body: string;
}

export interface Sent {
  method?: string;
  headers?: Record<string, string>;
  body?: string;
}

export function send(port: number, path: string, sent: Sent = {}): Promise<Reply> {
  return new Promise((resolve, reject) => {
    const { method = 'GET', headers = {}, body } = sent;
    const options = {
      host: '127.0.0.1',
      port,
      path,
      method,
      headers: { host: `localhost:${port}`, ...headers },
      agent: false,
    };
    const outgoing = request(options, (response) => {
      let text = '';
      response.setEncoding('utf8');
      response.on('data', (chunk: string) => (text += chunk));
      response.on('end', () =>
        resolve({ status: response.statusCode ?? 0, headers: response.headers, body: text }),
      );
    });
    outgoing.on('error', reject);
    outgoing.end(body);
  });
}

export async function startPanel(options: Partial<StartOptions> = {}) {
  const port = await freePort();
  const said: string[] = [];
  const links: string[] = [];
  const web = webFolder();
  const result = await start({
    argv: [],
    say: (line) => said.push(line),
    complain: (line) => said.push(line),
    webFolder: web,
    ...options,
    open: async (url, spent) => {
      links.push(url);
      return options.open ? options.open(url, spent) : true;
    },
    env: { PATH: process.env.PATH, ...options.env, MCC_DASHBOARD_PORT: String(port) },
  });
  if (typeof result === 'number') {
    rmSync(web, { recursive: true, force: true });
    throw new Error(`not started: ${said.join('\n')}`);
  }
  const server: Server = result;
  const origin = `http://localhost:${port}`;
  const token = new URL(links[0] ?? origin).hash.slice('#t='.length);
  const exchange = (given = token) =>
    send(port, '/api/session', {
      method: 'POST',
      headers: { origin, 'content-type': 'application/json' },
      body: JSON.stringify({ token: given }),
    });
  return {
    port,
    server,
    origin,
    token,
    said,
    links,
    exchange,
    send: (path: string, sent?: Sent) => send(port, path, sent),
    /** The headers of a page that has entered. */
    async enter(): Promise<Record<string, string>> {
      const reply = await exchange();
      return { 'x-mcc-session': (JSON.parse(reply.body) as { secret: string }).secret };
    },
    async close() {
      server.closeAllConnections();
      await new Promise((done) => server.close(done));
      rmSync(web, { recursive: true, force: true });
    },
  };
}

export type Panel = Awaited<ReturnType<typeof startPanel>>;
