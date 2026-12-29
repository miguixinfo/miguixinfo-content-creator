// E10-REQ-09 and 09.1: only this machine, and no option to say otherwise.
import { existsSync, readFileSync, rmSync } from 'node:fs';
import { connect, createServer, Socket } from 'node:net';
import { networkInterfaces } from 'node:os';

import { afterEach, describe, expect, it } from 'vitest';

import { start, USAGE, type StartOptions } from '../../src/server/panel.js';
import { freePort, startPanel, webFolder, type Panel } from '../support/panel.js';

let panel: Panel | undefined;

afterEach(async () => {
  await panel?.close();
  panel = undefined;
});

function reaches(host: string, port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = connect({ host, port, timeout: 2000 });
    const end = (answer: boolean) => {
      socket.destroy();
      resolve(answer);
    };
    socket.on('connect', () => end(true));
    socket.on('error', () => end(false));
    socket.on('timeout', () => end(false));
  });
}

async function run(
  argv: string[],
  env: NodeJS.ProcessEnv,
  web = webFolder(),
  options: Partial<StartOptions> = {},
) {
  const said: string[] = [];
  const complained: string[] = [];
  const result = await start({
    argv,
    env,
    webFolder: web,
    say: (line) => said.push(line),
    complain: (line) => complained.push(line),
    open: async () => true,
    ...options,
  });
  if (web !== '/nonexistent') rmSync(web, { recursive: true, force: true });
  return { result, said: said.join('\n'), complained: complained.join('\n') };
}

describe('the address', () => {
  it('is 127.0.0.1, whatever the environment asks for', async () => {
    panel = await startPanel({ env: { HOST: '0.0.0.0', MCC_DASHBOARD_HOST: '0.0.0.0' } });

    expect(panel.server.address()).toMatchObject({ address: '127.0.0.1', port: panel.port });
    expect(await reaches('127.0.0.1', panel.port)).toBe(true);
    expect(await reaches('::1', panel.port)).toBe(false);
    const others = Object.values(networkInterfaces())
      .flatMap((addresses) => addresses ?? [])
      .filter((address) => address.family === 'IPv4' && !address.internal);
    for (const { address } of others) expect(await reaches(address, panel.port)).toBe(false);
  });

  it.runIf(process.platform === 'linux')('is the only one among the open ports', async () => {
    panel = await startPanel();
    const hex = panel.port.toString(16).toUpperCase().padStart(4, '0');
    const listening = ['/proc/net/tcp', '/proc/net/tcp6']
      .filter((file) => existsSync(file))
      .flatMap((file) => readFileSync(file, 'utf8').split('\n').slice(1))
      .map((line) => line.trim().split(/\s+/))
      // State 0A is LISTEN.
      .filter((fields) => fields[1]?.endsWith(`:${hex}`) && fields[3] === '0A')
      .map((fields) => fields[1]);

    expect(listening).toEqual([`0100007F:${hex}`]);
  });

  it('has no option: the help names only the port, and no argument is accepted', async () => {
    const help = await run(['--help'], {});

    expect(help.result).toBe(0);
    expect(help.said).toBe(USAGE);
    expect(USAGE.match(/--[a-z-]+/g)).toEqual(['--help']);
    expect(USAGE.match(/MCC_[A-Z_]+/g)).toEqual(['MCC_DASHBOARD_PORT']);
    for (const argv of [['--host', '0.0.0.0'], ['--host=0.0.0.0'], ['0.0.0.0']]) {
      expect((await run(argv, {})).result).toBe(2);
    }
  });
});

describe('starting', () => {
  it('uses port 4180 unless told otherwise', async () => {
    // It may be busy on this machine: then it says so, naming it.
    const { result, said, complained } = await run([], {});
    if (typeof result !== 'number') result.close();

    expect(said + complained).toContain('4180');
  });

  it('does not start on a busy port, and says so', async () => {
    panel = await startPanel();

    const { result, complained } = await run([], { MCC_DASHBOARD_PORT: String(panel.port) });

    expect(result).toBe(1);
    expect(complained).toContain(`El puerto ${panel.port} está ocupado`);
  });

  it.each(['0', 'abc', '70000', '80.5', ' 80'])('refuses the port «%s»', async (given) => {
    expect((await run([], { MCC_DASHBOARD_PORT: given })).result).toBe(3);
  });

  it('says when it cannot listen for another reason', async () => {
    // Root may take any port.
    if (process.getuid?.() === 0) return;
    const { result, complained } = await run([], { MCC_DASHBOARD_PORT: '1' });

    expect(result).toBe(1);
    expect(complained).toContain('no puede escuchar');
  });

  it('does not start without the built page', async () => {
    const port = String(await freePort());

    const { result, complained } = await run([], { MCC_DASHBOARD_PORT: port }, '/nonexistent');

    expect(result).toBe(3);
    expect(complained).toContain('npm run build');
  });

  it('writes the link only if the browser cannot be opened', async () => {
    panel = await startPanel();
    expect(panel.links).toEqual([`${panel.origin}/#t=${panel.token}`]);
    expect(panel.said.join('\n')).not.toContain(panel.token);
    await panel.close();

    const links: string[] = [];
    panel = await startPanel({
      open: async (url) => {
        links.push(url);
        return false;
      },
    });

    expect(panel.said.join('\n')).toContain(links[0]);
  });
});

/** A connection to `[::1]` that ends as told, whatever this machine has. */
function answering(event: 'connect' | 'error', code = '') {
  return (() => {
    const socket = new Socket();
    const error = Object.assign(new Error(code), { code });
    queueMicrotask(() => socket.emit(event, ...(event === 'error' ? [error] : [])));
    return socket;
  }) as unknown as typeof connect;
}

const ipv6 = Object.values(networkInterfaces())
  .flatMap((addresses) => addresses ?? [])
  .some((address) => address.address === '::1');

describe('the other address of localhost', () => {
  it('stops the panel if somebody answers there', async () => {
    const port = String(await freePort());

    const { result, complained } = await run([], { MCC_DASHBOARD_PORT: port }, webFolder(), {
      connect: answering('connect'),
    });

    expect(result).toBe(1);
    expect(complained).toContain(`El puerto ${port} está ocupado`);
  });

  it.each(['ECONNREFUSED', 'EAFNOSUPPORT', 'EADDRNOTAVAIL'])(
    'does not stop it with %s',
    async (code) => {
      const port = String(await freePort());

      const { result } = await run([], { MCC_DASHBOARD_PORT: port }, webFolder(), {
        connect: answering('error', code),
      });

      expect(typeof result).not.toBe('number');
      if (typeof result !== 'number') result.close();
    },
  );

  it.runIf(ipv6)('is looked at for real', async () => {
    const other = createServer();
    await new Promise<void>((done) => other.listen({ host: '::1', port: 0 }, done));
    const { port } = other.address() as { port: number };

    const { result, complained } = await run([], { MCC_DASHBOARD_PORT: String(port) });
    other.close();

    expect(result).toBe(1);
    expect(complained).toContain('está ocupado');
  });
});
