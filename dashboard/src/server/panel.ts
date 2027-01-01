// Starts the panel: it listens only on 127.0.0.1 and has no option to do otherwise
// (E10-REQ-09 and 09.1).
import type { Server } from 'node:http';
import { connect } from 'node:net';
import { homedir } from 'node:os';
import { fileURLToPath } from 'node:url';

import { createAdaptorServer } from '@hono/node-server';

import { LINK_PARAMETER } from '../shared/api.js';
import { createApp } from './app.js';
import { createLongRunner, createMccRunner, mccEnvironment, type MccOptions } from './mcc.js';
import { redact } from './redact.js';
import { createSessions } from './session.js';
import { loadPage } from './static.js';

const ADDRESS = '127.0.0.1';
const DEFAULT_PORT = 4180;
const PORT_VARIABLE = 'MCC_DASHBOARD_PORT';
const CLOSING_SIGNALS = ['SIGINT', 'SIGTERM', 'SIGHUP'] as const;
const IPV6_WAIT_MS = 1000;
// How much of the `stderr` of `mcc` is written.
const DIAGNOSIS_BYTES = 2048;

export const USAGE = `Uso: npm start

Arranca el panel en este ordenador y abre el navegador con un enlace que vale una vez y
durante 60 segundos.

  --help              Muestra esta ayuda.
  ${PORT_VARIABLE}  Puerto (por omisión, ${DEFAULT_PORT}).`;

/** What closing needs of `process`. */
export interface Signals {
  readonly pid: number;
  once(signal: NodeJS.Signals, handler: (signal: NodeJS.Signals) => void): unknown;
  off(signal: NodeJS.Signals, handler: (signal: NodeJS.Signals) => void): unknown;
  kill(pid: number, signal: NodeJS.Signals): unknown;
}

export interface StartOptions {
  argv: readonly string[];
  env: NodeJS.ProcessEnv;
  say: (line: string) => void;
  complain: (line: string) => void;
  /** `spent` says that the link is of no use any more. */
  open: (url: string, spent: AbortSignal) => Promise<boolean>;
  /** The process whose signals close the panel. */
  signals?: Signals;
  connect?: typeof connect;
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

/**
 * Whether something answers on `[::1]`, the other address of `localhost`: the browser could
 * go there instead of here. A machine without IPv6 gives an error, and nothing answers.
 */
function answersOnIpv6(port: number, open: typeof connect): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = open({ host: '::1', port });
    const end = (answered: boolean) => {
      socket.destroy();
      resolve(answered);
    };
    socket.setTimeout(IPV6_WAIT_MS, () => end(true));
    socket.once('connect', () => end(true));
    socket.once('error', () => end(false));
  });
}

/**
 * On a signal, `stop` and then the signal again, to end as it asks. `mcc` runs in groups of
 * its own, which Ctrl+C does not reach.
 */
function closeOnSignals(server: Server, signals: Signals, stop: () => void): void {
  const unlisten = () => CLOSING_SIGNALS.forEach((name) => signals.off(name, end));
  const end = (signal: NodeJS.Signals) => {
    unlisten();
    stop();
    server.close();
    server.closeAllConnections();
    signals.kill(signals.pid, signal);
  };
  CLOSING_SIGNALS.forEach((name) => signals.once(name, end));
  server.once('close', unlisten);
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
  const busy = `El puerto ${port} está ocupado: el panel no arranca. Ciérralo o usa ${PORT_VARIABLE}.`;
  if (await answersOnIpv6(port, options.connect ?? connect)) {
    complain(busy);
    return 1;
  }
  const sessions = createSessions();
  const closing = new AbortController();
  const spent = new AbortController();
  const launching: MccOptions = {
    command: options.mccCommand ?? [MCC],
    env: mccEnvironment(env),
    cwd: homedir(),
    closing: closing.signal,
    // Cleaned before it is cut, so that no half of a secret is left.
    diagnose: (code, exitCode, stderr) => {
      const clean = Buffer.from(redact(stderr, sessions.secrets())).subarray(-DIAGNOSIS_BYTES);
      const exit = exitCode === null ? '' : `, salida ${exitCode}`;
      complain(`${code}${exit}. Lo último que ha escrito mcc:\n${clean}`);
    },
  };
  const app = createApp({
    port,
    sessions,
    runMcc: createMccRunner(launching),
    runLong: createLongRunner(launching),
    page,
    entered: () => spent.abort(),
  });
  const server = createAdaptorServer({ fetch: app.fetch }) as Server;
  try {
    await listen(server, port);
  } catch (error) {
    const taken = (error as NodeJS.ErrnoException).code === 'EADDRINUSE';
    complain(taken ? busy : `El panel no puede escuchar en el puerto ${port}.`);
    return 1;
  }
  const stop = () => {
    closing.abort();
    spent.abort();
  };
  server.once('close', stop);
  if (options.signals) closeOnSignals(server, options.signals, stop);
  const home = `http://localhost:${port}/`;
  say(`Panel en ${home} (solo en este ordenador). Ctrl+C lo cierra.`);
  const link = `${home}#${LINK_PARAMETER}=${sessions.linkToken}`;
  // The link is only written when there is no other way in.
  if (!(await options.open(link, spent.signal)) && !spent.signal.aborted) {
    say(`No se ha podido abrir el navegador. Abre en 60 segundos, una sola vez:\n${link}`);
  }
  return server;
}
