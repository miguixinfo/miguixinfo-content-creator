// The built panel as `npm start` runs it, with its default `mcc` and page. Only the program
// that opens the browser is a fake one, found first in `PATH`.
import { execFileSync, spawn, type ChildProcess } from 'node:child_process';
import {
  chmodSync,
  cpSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { freePort, send } from '../support/panel.js';
import { alive } from '../support/processes.js';

const DASHBOARD = fileURLToPath(new URL('../../', import.meta.url));
const MCC = join(DASHBOARD, '../.venv/bin/mcc');
const OPENER = process.platform === 'darwin' ? 'open' : 'xdg-open';

let folder: string;
const started: ChildProcess[] = [];

beforeAll(() => {
  folder = mkdtempSync(join(tmpdir(), 'smoke-'));
  for (const name of ['home', 'store', 'bin']) mkdirSync(join(folder, name));
});

afterAll(() => {
  for (const child of started) child.kill('SIGKILL');
  rmSync(folder, { recursive: true, force: true });
});

const environment = () => ({
  HOME: join(folder, 'home'),
  MCC_CONTENT_ROOT: join(folder, 'store'),
  MCC_STATE_DIR: join(folder, 'state'),
});

/** `node dist/server/main.js` of `dashboard`, until it has asked for a browser. */
async function run(dashboard: string) {
  const work = mkdtempSync(join(folder, 'run-'));
  const temporary = join(work, 'tmp');
  mkdirSync(temporary);
  const seen = join(work, 'seen');
  const opener = join(folder, 'bin', OPENER);
  writeFileSync(opener, `#!/bin/sh\ncp "$1" "${seen}.part" && mv "${seen}.part" "${seen}"\n`);
  chmodSync(opener, 0o755);
  const port = await freePort();
  const child = spawn(process.execPath, ['dist/server/main.js'], {
    cwd: dashboard,
    env: {
      ...environment(),
      PATH: `${join(folder, 'bin')}:${process.env.PATH}`,
      TMPDIR: temporary,
      MCC_DASHBOARD_PORT: String(port),
    },
    stdio: ['ignore', 'inherit', 'inherit'],
  });
  started.push(child);
  const ended = new Promise<NodeJS.Signals | null>((done) =>
    child.on('exit', (_, signal) => done(signal)),
  );
  await expect.poll(() => existsSync(seen), { timeout: 20_000 }).toBe(true);
  const target = /location\.replace\((".*")\)/.exec(readFileSync(seen, 'utf8'))?.[1] ?? '""';
  const link = new URL(JSON.parse(target) as string);
  const origin = `http://localhost:${port}`;
  return {
    child,
    ended,
    port,
    entryFiles: () => readdirSync(temporary).filter((name) => name.startsWith('mcc-panel-')),
    async enter(): Promise<Record<string, string>> {
      const reply = await send(port, '/api/session', {
        method: 'POST',
        headers: { origin, 'content-type': 'application/json' },
        body: JSON.stringify({ token: link.hash.slice('#t='.length) }),
      });
      expect(reply.status).toBe(200);
      return { 'x-mcc-session': (JSON.parse(reply.body) as { secret: string }).secret };
    },
  };
}

describe('the built panel', () => {
  it('serves its page and asks the mcc of this repository', async () => {
    execFileSync(MCC, ['project', 'create', 'uno', '--kind', 'generated'], {
      env: environment(),
      stdio: 'ignore',
    });
    const panel = await run(DASHBOARD);
    expect(panel.entryFiles()).toHaveLength(1);
    const session = await panel.enter();
    expect(panel.entryFiles()).toEqual([]);

    const page = await send(panel.port, '/');
    expect(page.status).toBe(200);
    const script = /src="(\/assets\/[^"]+\.js)"/.exec(page.body)?.[1] ?? '/none';
    expect((await send(panel.port, script)).status).toBe(200);
    const projects = await send(panel.port, '/api/projects', { headers: session });
    expect(projects.status).toBe(200);
    expect(JSON.parse(projects.body)).toMatchObject({ data: { items: [{ project_id: 'uno' }] } });

    panel.child.kill('SIGINT');
    expect(await panel.ended).toBe('SIGINT');
  });

  describe('closing', () => {
    let copy: string;
    let pids: string;

    // A copy of the build in another repository, whose `mcc` never ends.
    beforeAll(() => {
      const repository = mkdtempSync(join(folder, 'repository-'));
      copy = join(repository, 'dashboard');
      pids = join(repository, 'pids');
      mkdirSync(join(repository, '.venv/bin'), { recursive: true });
      cpSync(join(DASHBOARD, 'dist'), join(copy, 'dist'), { recursive: true });
      cpSync(join(DASHBOARD, 'package.json'), join(copy, 'package.json'));
      symlinkSync(join(DASHBOARD, 'node_modules'), join(copy, 'node_modules'));
      const mcc = join(repository, '.venv/bin/mcc');
      writeFileSync(mcc, `#!/bin/sh\necho $$ >> "${pids}"\nexec sleep 60\n`);
      chmodSync(mcc, 0o755);
    });

    it.each(['SIGINT', 'SIGTERM', 'SIGHUP'] as const)(
      'on %s ends its mcc, removes the entry file and dies of the signal',
      async (signal) => {
        rmSync(pids, { force: true });
        const panel = await run(copy);
        const session = await panel.enter();
        const asked = send(panel.port, '/api/projects', { headers: session }).catch(() => null);
        const pid = () => (existsSync(pids) ? Number(readFileSync(pids, 'utf8')) : 0);
        await expect.poll(pid).toBeGreaterThan(0);

        panel.child.kill(signal);

        expect(await panel.ended).toBe(signal);
        await expect.poll(() => alive(pid())).toBe(false);
        await asked;
      },
    );

    it('before anybody enters leaves no entry file', async () => {
      const panel = await run(copy);
      expect(panel.entryFiles()).toHaveLength(1);

      panel.child.kill('SIGTERM');

      expect(await panel.ended).toBe('SIGTERM');
      expect(panel.entryFiles()).toEqual([]);
    });
  });
});
