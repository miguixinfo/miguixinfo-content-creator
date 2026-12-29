// The built panel, started as `npm start` does. Only the program that opens the browser is
// a fake one, found first in `PATH`: it keeps the entry link for the test.
import { spawn } from 'node:child_process';
import { chmodSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { createServer, type AddressInfo } from 'node:net';
import { join } from 'node:path';

import { ROOT, type Store } from './store.js';

const MAIN = join(ROOT, 'dashboard/dist/server/main.js');
const OPENER = process.platform === 'darwin' ? 'open' : 'xdg-open';

export async function freePort(): Promise<number> {
  const server = createServer();
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done));
  const { port } = server.address() as AddressInfo;
  await new Promise((done) => server.close(done));
  return port;
}

export interface Running {
  origin: string;
  /** Opens a session: once, and in the next 60 seconds. */
  link: string;
  stop: () => Promise<void>;
}

// What the panel says when another program has taken the port between its choice and its use.
const BUSY = 'está ocupado';
const ATTEMPTS = 5;

/** A panel on a port that `pick` gives, or on the next one if that one is taken. */
export async function runPanel(store: Store, folder: string, pick = freePort): Promise<Running> {
  for (let attempt = 1; ; attempt += 1) {
    const running = await launch(store, folder, await pick());
    if (running !== 'busy') return running;
    if (attempt === ATTEMPTS) throw new Error('No free port for the panel.');
  }
}

async function launch(store: Store, folder: string, port: number): Promise<Running | 'busy'> {
  // A folder of its own: the port may repeat one of an earlier panel of the same test run.
  const bin = mkdtempSync(join(folder, 'bin-'));
  const temporary = mkdtempSync(join(folder, 'tmp-'));
  const seen = join(bin, 'seen.html');
  writeFileSync(join(bin, OPENER), `#!/bin/sh\ncat "$1" > "${seen}"\n`);
  chmodSync(join(bin, OPENER), 0o755);
  const child = spawn(process.execPath, [MAIN], {
    env: {
      ...store.env,
      PATH: `${bin}:${store.env.PATH}`,
      TMPDIR: temporary,
      MCC_DASHBOARD_PORT: String(port),
    },
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  let said = '';
  child.stderr.on('data', (chunk: Buffer) => {
    said += chunk.toString('utf8');
    process.stderr.write(chunk);
  });
  const ended = new Promise((done) => child.once('close', done));
  const stop = async () => {
    child.kill('SIGTERM');
    await ended;
  };
  const target = () =>
    existsSync(seen) ? /location\.replace\((".*")\)/.exec(readFileSync(seen, 'utf8'))?.[1] : null;
  for (let tries = 0; !target(); tries += 1) {
    if (tries === 200 || child.exitCode !== null) {
      await stop();
      if (said.includes(BUSY)) return 'busy';
      throw new Error('The panel has not given its link.');
    }
    await new Promise((done) => setTimeout(done, 100));
  }
  return { origin: `http://localhost:${port}`, link: JSON.parse(target() ?? '""') as string, stop };
}
