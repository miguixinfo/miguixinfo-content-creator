// Starts the panel: it listens only on 127.0.0.1 and has no option to do otherwise
// (E10-REQ-09 and 09.1).
import type { Server } from 'node:http';
import { homedir } from 'node:os';
import { fileURLToPath } from 'node:url';

import { createAdaptorServer } from '@hono/node-server';

import { LINK_PARAMETER } from '../shared/api.js';
import { createApp } from './app.js';
import { createMccRunner, mccEnvironment } from './mcc.js';
import { createSessions } from './session.js';
import { loadPage } from './static.js';

const ADDRESS = '127.0.0.1';
const DEFAULT_PORT = 4180;
const PORT_VARIABLE = 'MCC_DASHBOARD_PORT';

export const USAGE = `Uso: npm start

Arranca el panel en este ordenador y abre el navegador con un enlace que vale una vez y
durante 60 segundos.

  --help              Muestra esta ayuda.
  ${PORT_VARIABLE}  Puerto (por omisión, ${DEFAULT_PORT}).`;

export interface StartOptions {
  argv: readonly string[];
  env: NodeJS.ProcessEnv;
  say: (line: string) => void;
  complain: (line: string) => void;
  open: (url: string) => Promise<boolean>;
  webFolder?: string;
  mccCommand?: readonly [string, ...string[]];
}

// The `mcc` of this repository, not whichever one is first in `PATH`.
const MCC = fileURLToPath(new URL('../../../.venv/bin/mcc', import.meta.url));
const WEB = fileURLToPath(new URL('../web/', import.meta.url));

function portOf(env: NodeJS.ProcessEnv): number | null {
  const given = env[PORT_VARIABLE];
  if (!given) return DEFAULT_PORT;
  const port = Number(given);
  return /^[1-9][0-9]*$/.test(given) && port <= 65_535 ? port : null;
}

function listen(server: Server, port: number): Promise<void> {
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, ADDRESS, () => {
      server.off('error', reject);
      resolve();
    });
  });
}

/** The server that is listening, or the exit code of a panel that has not started. */
export async function start(options: StartOptions): Promise<Server | number> {
  const { argv, env, say, complain } = options;
  if (argv.length === 1 && argv[0] === '--help') {
    say(USAGE);
    return 0;
  }
  if (argv.length > 0) {
    complain(`El panel no admite argumentos.\n\n${USAGE}`);
    return 2;
  }
  const port = portOf(env);
  if (port === null) {
    complain(`${PORT_VARIABLE} tiene que ser un número de puerto.`);
    return 3;
  }
  const page = loadPage(options.webFolder ?? WEB);
  if (page === null) {
    complain('Falta la web compilada: ejecuta `npm run build` en dashboard/.');
    return 3;
  }
  const sessions = createSessions();
  const runMcc = createMccRunner({
    command: options.mccCommand ?? [MCC],
    env: mccEnvironment(env),
    cwd: homedir(),
  });
  const app = createApp({ port, sessions, runMcc, page });
  const server = createAdaptorServer({ fetch: app.fetch }) as Server;
  try {
    await listen(server, port);
  } catch (error) {
    const busy = (error as NodeJS.ErrnoException).code === 'EADDRINUSE';
    complain(
      busy
        ? `El puerto ${port} está ocupado: el panel no arranca. Ciérralo o usa ${PORT_VARIABLE}.`
        : `El panel no puede escuchar en el puerto ${port}.`,
    );
    return 1;
  }
  const home = `http://localhost:${port}/`;
  say(`Panel en ${home} (solo en este ordenador). Ctrl+C lo cierra.`);
  const link = `${home}#${LINK_PARAMETER}=${sessions.linkToken}`;
  // The link is only written when there is no other way in.
  if (!(await options.open(link))) {
    say(`No se ha podido abrir el navegador. Abre en 60 segundos, una sola vez:\n${link}`);
  }
  return server;
}
