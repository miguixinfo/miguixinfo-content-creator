// E10-REQ-02.1 to 02.6 and 02.11: the only place where the server opens a file of the store.
// The bytes served here are not a video: what a browser does with one is in `tests/e2e`.
import { execFileSync } from 'node:child_process';
import {
  constants,
  mkdirSync,
  mkdtempSync,
  promises,
  readdirSync,
  renameSync,
  rmSync,
  symlinkSync,
  truncateSync,
  utimesSync,
  writeFileSync,
} from 'node:fs';
import { request, type ClientRequest, type IncomingHttpHeaders } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel, type Panel } from '../support/panel.js';

const RENDER = `rnd_${'1'.repeat(26)}`;
const OTHER = `rnd_${'2'.repeat(26)}`;
const SIZE = 1000;
/** Bytes that say where they are. */
const CONTENT = Buffer.from(Array.from({ length: SIZE }, (_, at) => at % 251));

const mcc = fakeMcc();
let folder: string;
let root: string;
let renders: string;
let file: string;
let panel: Panel;
let cookie: string;
let api: Record<string, string>;

beforeAll(async () => {
  folder = mkdtempSync(join(tmpdir(), 'panel-store-'));
  root = join(folder, 'store');
  renders = join(root, 'projects/uno/videos/20261224-a/renders');
  file = join(renders, 'v001.mp4');
  mkdirSync(renders, { recursive: true });
  panel = await startPanel({ mccCommand: mcc.command });
  const entered = await panel.exchange();
  api = { 'x-mcc-session': (JSON.parse(entered.body) as { secret: string }).secret };
  cookie = String(entered.headers['set-cookie']?.[0]).split(';')[0] ?? '';
});

afterAll(async () => {
  await panel.close();
  mcc.remove();
  rmSync(folder, { recursive: true, force: true });
});

afterEach(() => vi.restoreAllMocks());

/** What `mcc` says from now on: where the store is and where the render is. */
function resolves(path: string, render = RENDER) {
  mcc.plan({
    answers: {
      'config show': {
        stdout: envelope(0, { settings: { content_root: { value: root, source: 'env' } } }),
      },
      'asset resolve': { stdout: envelope(0, { render_id: render, path }) },
    },
  });
}

/** `mcc` refuses the render: nothing of it says where a file is. */
function refuses(exit: number) {
  mcc.plan({
    answers: {
      'config show': {
        stdout: envelope(0, { settings: { content_root: { value: root } } }),
      },
      'asset resolve': { exit, stdout: envelope(exit) },
    },
  });
}

/** A render with the file as `mcc` leaves it, and the panel without a memory of it. */
function fresh(content: Buffer = CONTENT) {
  rmSync(file, { force: true });
  writeFileSync(`${file}.new`, content);
  renameSync(`${file}.new`, file);
  resolves(file);
}

interface Got {
  status: number;
  headers: IncomingHttpHeaders;
  body: Buffer;
}

const address = (render = RENDER, project = 'uno') => `/media/${render}?project=${project}`;

function get(path: string, headers: Record<string, string> = {}, method = 'GET'): Promise<Got> {
  return new Promise((done, fail) => {
    const outgoing = request(
      {
        host: '127.0.0.1',
        port: panel.port,
        path,
        method,
        headers: { host: `localhost:${panel.port}`, cookie, ...headers },
        agent: false,
      },
      (response) => {
        const chunks: Buffer[] = [];
        response.on('data', (chunk: Buffer) => chunks.push(chunk));
        response.on('error', fail);
        response.on('end', () =>
          done({
            status: response.statusCode ?? 0,
            headers: response.headers,
            body: Buffer.concat(chunks),
          }),
        );
      },
    );
    outgoing.on('error', fail);
    outgoing.end();
  });
}

const delay = (ms: number) => new Promise((done) => setTimeout(done, ms));
const orders = () => mcc.calls().filter((call) => call.event === 'start');
const code = (reply: Got) =>
  (JSON.parse(reply.body.toString('utf8')) as { error: { code: string } }).error.code;

describe('the cookie that reads media', () => {
  it('comes with the session, apart from its secret, and only for /media', async () => {
    const other = await startPanel({ mccCommand: mcc.command });
    try {
      const entered = await other.exchange();
      const { secret } = JSON.parse(entered.body) as { secret: string };
      const given = entered.headers['set-cookie'] ?? [];

      expect(given).toHaveLength(1);
      const [pair, ...attributes] = String(given[0]).split('; ');
      const [name, value] = String(pair).split('=');
      expect(name).toBe(`mcc-media-${other.port}`);
      expect(value).toHaveLength(43);
      expect(value).not.toBe(secret);
      expect(attributes.sort()).toEqual(
        ['HttpOnly', 'Max-Age=43200', 'Path=/media', 'SameSite=Strict'].sort(),
      );
      expect(entered.body).not.toContain(value);
      // It is not the session: no route of `/api` takes it, in the cookie or as the header.
      for (const headers of [{ cookie: String(pair) }, { 'x-mcc-session': String(value) }]) {
        for (const path of ['/api/projects', `/api/videos/vid_${'1'.repeat(26)}?project=uno`]) {
          expect((await other.send(path, { headers })).status).toBe(401);
        }
      }
    } finally {
      await other.close();
    }
  });

  it('answers 401 without it, with one made up and with that of another session', async () => {
    fresh();
    const other = await startPanel({ mccCommand: mcc.command });
    const theirs = String((await other.exchange()).headers['set-cookie']?.[0]).split(';')[0];
    await other.close();
    const name = `mcc-media-${panel.port}`;
    const before = orders().length;

    for (const given of [
      '',
      `${name}=`,
      `${name}=${'a'.repeat(43)}`,
      `${name}=${String(theirs).split('=')[1]}`,
      `${name}=${api['x-mcc-session']}`,
      `other=${cookie.split('=')[1]}`,
    ]) {
      const reply = await get(address(), { cookie: given });

      expect([reply.status, code(reply)]).toEqual([401, 'SESSION_EXPIRED']);
    }
    // Nor does the header of the session stand in for it.
    expect((await get(address(), { cookie: '', ...api })).status).toBe(401);
    expect(orders().length).toBe(before);
  });

  it('is found among other cookies, also some with its name', async () => {
    fresh();
    const name = `mcc-media-${panel.port}`;

    const reply = await get(address(), { cookie: `a=1; ${name}=planted; ${cookie}; b=2` });

    expect(reply.status).toBe(200);
  });

  it('refuses another host and another site, cookie or not', async () => {
    fresh();
    const before = orders().length;

    expect((await get(address(), { host: 'evil.test' })).status).toBe(403);
    expect((await get(address(), { origin: 'http://evil.test' })).status).toBe(403);
    for (const site of ['cross-site', 'same-site', 'none', '']) {
      const reply = await get(address(), { 'sec-fetch-site': site });

      expect([reply.status, code(reply)]).toEqual([403, 'FORBIDDEN_ORIGIN']);
    }
    expect(orders().length).toBe(before);
    expect((await get(address(), { 'sec-fetch-site': 'same-origin' })).status).toBe(200);
    expect((await get(address())).status).toBe(200);
  });
});

describe('ranges', () => {
  const HEADERS = {
    'content-type': 'video/mp4',
    'accept-ranges': 'bytes',
    'cache-control': 'no-store',
    'x-content-type-options': 'nosniff',
    'cross-origin-resource-policy': 'same-origin',
  };

  it.each([
    ['bytes=0-99', 0, 99],
    ['bytes=500-', 500, 999],
    ['bytes=-100', 900, 999],
    ['bytes=0-0', 0, 0],
    ['bytes=999-999', 999, 999],
    ['bytes=990-5000', 990, 999],
    ['bytes=-5000', 0, 999],
  ])('answers 206 to «%s» with those bytes', async (range, from, to) => {
    fresh();

    const reply = await get(address(), { range });

    expect(reply.status).toBe(206);
    expect(reply.headers).toMatchObject({
      ...HEADERS,
      'content-range': `bytes ${from}-${to}/${SIZE}`,
      'content-length': String(to - from + 1),
    });
    expect(reply.body.equals(CONTENT.subarray(from, to + 1))).toBe(true);
  });

  it.each([
    'bytes=1000-',
    'bytes=1000-2000',
    'bytes=99999999999999999999-',
    'bytes=-0',
    'bytes=0-1,5-9',
    'bytes=0-1, -5',
  ])('answers 416 to «%s», with the size and no bytes', async (range) => {
    fresh();

    const reply = await get(address(), { range });

    expect(reply.status).toBe(416);
    expect(reply.headers['content-range']).toBe(`bytes */${SIZE}`);
    expect(reply.body).toHaveLength(0);
  });

  it.each(['bytes=abc', 'bytes=5-2', 'bytes=-', 'items=0-1', 'bytes 0-1', 'bytes=1-2-3', 'x,y'])(
    'answers the whole file to «%s», which is badly written',
    async (range) => {
      fresh();

      const reply = await get(address(), { range });

      expect(reply.status).toBe(200);
      expect(reply.headers['content-range']).toBeUndefined();
      expect(reply.body.equals(CONTENT)).toBe(true);
    },
  );

  it('answers the whole file without a range', async () => {
    fresh();

    const reply = await get(address());

    expect(reply.status).toBe(200);
    expect(reply.headers).toMatchObject({ ...HEADERS, 'content-length': String(SIZE) });
    expect(reply.body.equals(CONTENT)).toBe(true);
  });

  it('answers HEAD with the headers and no bytes', async () => {
    fresh();

    const reply = await get(address(), {}, 'HEAD');

    expect([reply.status, reply.body.length]).toEqual([200, 0]);
    expect(reply.headers).toMatchObject({ ...HEADERS, 'content-length': String(SIZE) });
  });

  it.each(['POST', 'PUT', 'DELETE', 'OPTIONS'])('refuses %s', async (method) => {
    fresh();

    expect((await get(address(), {}, method)).status).toBe(403);
    expect((await get(address(), { origin: panel.origin }, method)).status).toBe(400);
  });

  it('serves a file that is larger than a piece, and an empty one', async () => {
    const large = Buffer.alloc(3 * 1024 * 1024, 7);
    large[large.length - 1] = 9;
    fresh(large);
    expect((await get(address())).body.equals(large)).toBe(true);

    fresh(Buffer.alloc(0));
    const empty = await get(address());
    expect([empty.status, empty.headers['content-length']]).toEqual([200, '0']);
    expect((await get(address(), { range: 'bytes=0-' })).status).toBe(416);
  });
});

describe('only a render of the project that is asked for', () => {
  it.each([
    `/media/${RENDER}`,
    `/media/${RENDER}?project=`,
    `/media/${RENDER}?project=Uno`,
    `/media/${RENDER}?project=--help`,
    `/media/${RENDER}?project=uno&project=dos`,
    `/media/${RENDER}?project=uno&path=x`,
    '/media/rnd_1?project=uno',
    `/media/rnd_${'I'.repeat(26)}?project=uno`,
    `/media/--help?project=uno`,
    `/media/${RENDER}/v001.mp4?project=uno`,
    '/media/?project=uno',
    '/media?project=uno',
    '/media/..%2F..%2Fproject.yaml?project=uno',
  ])('answers 400 to %s without launching mcc', async (path) => {
    fresh();
    const before = orders().length;

    const reply = await get(path);

    expect([reply.status, code(reply)]).toEqual([400, 'BAD_REQUEST']);
    expect(orders().length).toBe(before);
  });

  it('asks mcc for the store and for the render of that project', async () => {
    fresh();
    const before = orders().length;

    await get(address(RENDER, 'uno'));

    const args = orders()
      .slice(before)
      .map((call) => call.args);
    expect(args).toContainEqual(['config', 'show']);
    expect(args).toContainEqual(['asset', 'resolve', RENDER, '--project', 'uno']);
    expect(args).toHaveLength(2);
  });

  it('answers 404 and no byte for a render that the project does not have', async () => {
    fresh();
    await get(address());
    refuses(4);

    // Another project, although the panel remembers this render of the first one.
    for (const path of [address(RENDER, 'dos'), address(OTHER)]) {
      const reply = await get(path);

      expect([reply.status, code(reply)]).toEqual([404, 'MEDIA_NOT_FOUND']);
      expect(reply.body.includes(CONTENT.subarray(0, 8))).toBe(false);
      expect(reply.body.toString('utf8')).not.toContain(folder);
    }
  });

  it('answers 404 if mcc answers for another render', async () => {
    fresh();
    resolves(file, OTHER);

    // A file that would be served, had `mcc` answered for what was asked.
    expect((await get(address(`rnd_${'3'.repeat(26)}`))).status).toBe(404);
  });

  it.each([1, 3, 6])('says nothing of an order of mcc that ends with %i', async (exit) => {
    refuses(exit);

    const reply = await get(address(`rnd_${'4'.repeat(26)}`));

    expect([reply.status, code(reply)]).toEqual([403, 'MEDIA_REFUSED']);
  });

  it.each([
    ['the manifest of the project', 'projects/uno/project.yaml'],
    ['an original', 'projects/uno/library/raw/a.mp4'],
    ['a render of another project', 'projects/dos/videos/20261224-b/renders/v001.mp4'],
    ['a file beside the renders', 'projects/uno/videos/20261224-a/v001.mp4'],
    ['a file of renders that is not a video', 'projects/uno/videos/20261224-a/renders/v001.json'],
    ['a video in another folder of the video', 'projects/uno/videos/20261224-a/otros/v001.mp4'],
    ['renders outside `videos/`', 'projects/uno/otra/20261224-a/renders/v.mp4'],
    ['renders outside `projects/`', 'otra/uno/videos/20261224-a/renders/v.mp4'],
  ])('refuses %s, even if mcc gives it', async (_, relative) => {
    const path = join(root, relative);
    mkdirSync(join(path, '..'), { recursive: true });
    writeFileSync(path, 'private');
    const render = `rnd_${'5'.repeat(26)}`;
    resolves(path, render);

    const reply = await get(address(render));

    expect([reply.status, code(reply)]).toEqual([403, 'MEDIA_REFUSED']);
    expect(reply.body.toString('utf8')).not.toContain('private');
    expect(reply.body.toString('utf8')).not.toContain(folder);
  });

  it('refuses a file outside the store, a link, a linked folder and a folder', async () => {
    fresh();
    const outside = join(folder, 'outside.mp4');
    writeFileSync(outside, 'private');
    const link = join(renders, 'link.mp4');
    symlinkSync(file, link);
    const out = join(renders, 'out.mp4');
    symlinkSync(outside, out);
    const folderNamed = join(renders, 'folder.mp4');
    mkdirSync(folderNamed);
    const linked = join(root, 'projects/uno/videos/20261224-linked');
    symlinkSync(join(renders, '..'), linked);
    const missing = join(renders, 'missing.mp4');
    try {
      for (const path of [
        outside,
        link,
        out,
        folderNamed,
        renders,
        join(linked, 'renders/v001.mp4'),
        missing,
        'projects/uno/videos/20261224-a/renders/v001.mp4',
      ]) {
        const render = `rnd_${'6'.repeat(26)}`;
        resolves(path, render);

        const reply = await get(address(render));

        expect([reply.status, code(reply)], path).toEqual([403, 'MEDIA_REFUSED']);
        expect(reply.body.toString('utf8')).not.toContain(folder);
      }
    } finally {
      for (const made of [link, out, linked]) rmSync(made);
      rmSync(folderNamed, { recursive: true });
    }
  });

  it('writes no path of the disk, whatever it refuses', async () => {
    const written: string[] = [];
    for (const stream of [process.stdout, process.stderr]) {
      vi.spyOn(stream, 'write').mockImplementation((chunk) => {
        written.push(String(chunk));
        return true;
      });
    }
    fresh();
    await get(address());
    resolves(join(folder, 'nowhere.mp4'), `rnd_${'8'.repeat(26)}`);
    await get(address(`rnd_${'8'.repeat(26)}`));

    expect([...written, ...panel.said].join('\n')).not.toContain(folder);
  });
});

describe('what it remembers of a render', () => {
  it('asks once, and again when the file is another', async () => {
    const render = `rnd_${'9'.repeat(26)}`;
    fresh();
    resolves(file, render);
    await get(address(render));
    const asked = orders().length;

    await get(address(render), { range: 'bytes=0-9' });
    await get(address(render), { range: 'bytes=10-19' });
    expect(orders().length).toBe(asked);

    // The same name and size, another file.
    const next = Buffer.alloc(SIZE, 5);
    writeFileSync(`${file}.new`, next);
    renameSync(`${file}.new`, file);
    expect((await get(address(render))).body.equals(next)).toBe(true);
    expect(orders().length).toBe(asked + 2);

    // The same file, written again with another date.
    utimesSync(file, new Date(0), new Date(0));
    await get(address(render));
    expect(orders().length).toBe(asked + 4);

    truncateSync(file, 10);
    expect((await get(address(render))).body).toHaveLength(10);
    expect(orders().length).toBe(asked + 6);

    // Written in place, with the size and the date it had: only the change time tells.
    utimesSync(file, new Date(0), new Date(0));
    await get(address(render));
    await delay(50);
    writeFileSync(file, Buffer.alloc(10, 3), { flag: 'r+' });
    utimesSync(file, new Date(0), new Date(0));
    expect((await get(address(render))).body.equals(Buffer.alloc(10, 3))).toBe(true);
    expect(orders().length).toBe(asked + 10);
    // Nothing was copied beside it.
    expect(readdirSync(renders).filter((name) => name.endsWith('.new'))).toEqual([]);
  });

  it('forgets a render that is not there any more', async () => {
    const render = `rnd_${'A'.repeat(26)}`;
    fresh();
    resolves(file, render);
    await get(address(render));
    rmSync(file);
    refuses(4);

    expect((await get(address(render))).status).toBe(404);
  });
});

/**
 * Asks for the whole file and stops reading after the first bytes; then `change` is done and
 * the rest is read. The file is far larger than what fits on the way.
 */
function changedHalfWay(change: () => void) {
  return new Promise<{ whole: boolean; declared: number; body: Buffer }>((done, fail) => {
    const outgoing = request(
      {
        host: '127.0.0.1',
        port: panel.port,
        path: address(),
        headers: { host: `localhost:${panel.port}`, cookie },
        agent: false,
      },
      (response) => {
        const chunks: Buffer[] = [];
        const end = () =>
          done({
            whole: response.complete,
            declared: Number(response.headers['content-length']),
            body: Buffer.concat(chunks),
          });
        response.on('error', () => {});
        response.on('close', end);
        response.once('data', (first: Buffer) => {
          chunks.push(first);
          response.pause();
          // Long enough for the server to fill what is on the way and stop.
          setTimeout(() => {
            change();
            response.on('data', (chunk: Buffer) => chunks.push(chunk));
            response.resume();
          }, 300);
        });
      },
    );
    outgoing.on('error', fail);
    outgoing.end();
  });
}

describe('a file that changes while it is served', () => {
  const LARGE = 64 * 1024 * 1024;

  it('is cut off when it is written over and its date is put back', async () => {
    fresh(Buffer.alloc(LARGE, 'A'));
    utimesSync(file, new Date(0), new Date(0));

    const got = await changedHalfWay(() => {
      writeFileSync(file, Buffer.alloc(LARGE, 'B'), { flag: 'r+' });
      utimesSync(file, new Date(0), new Date(0));
    });

    expect(got.whole).toBe(false);
    expect(got.body.length).toBeLessThan(LARGE);
    expect(got.body.includes('B')).toBe(false);
  }, 30_000);

  it.each([
    [
      'replaced by another',
      () => {
        writeFileSync(`${file}.new`, Buffer.alloc(LARGE, 'B'));
        renameSync(`${file}.new`, file);
      },
    ],
    ['cut short', () => truncateSync(file, 100)],
    ['written over', () => writeFileSync(file, Buffer.alloc(LARGE, 'B'), { flag: 'r+' })],
    ['removed', () => rmSync(file)],
  ])(
    'is cut off when it is %s, and no byte of another file goes out',
    async (_, change) => {
      fresh(Buffer.alloc(LARGE, 'A'));

      const got = await changedHalfWay(change);

      expect(got.declared).toBe(LARGE);
      expect(got.whole).toBe(false);
      expect(got.body.length).toBeGreaterThan(0);
      expect(got.body.length).toBeLessThan(LARGE);
      expect(got.body.includes('B')).toBe(false);
    },
    30_000,
  );
});

const open = promises.open;

/** Every file that the panel opens from now on. `after` is done once one is open. */
function watchOpen(after: () => void = () => {}) {
  const handles: promises.FileHandle[] = [];
  const flags: number[] = [];
  vi.spyOn(promises, 'open').mockImplementation(async (path, given, mode) => {
    const handle = await open(path, given, mode);
    handles.push(handle);
    flags.push(Number(given));
    after();
    return handle;
  });
  return { handles, flags };
}

/** A closed handle has no descriptor. */
const allClosed = (handles: promises.FileHandle[]) =>
  vi.waitFor(() => expect(handles.map((handle) => handle.fd)).toEqual(handles.map(() => -1)));

describe('what changes while it is being opened', () => {
  it('does not follow a link put there after the path was checked', async () => {
    fresh();
    const outside = join(folder, 'other.mp4');
    writeFileSync(outside, 'private');
    const failures: unknown[] = [];
    vi.spyOn(promises, 'open').mockImplementationOnce(async (path, given, mode) => {
      rmSync(file);
      symlinkSync(outside, file);
      try {
        return await open(path, given, mode);
      } catch (error) {
        failures.push((error as NodeJS.ErrnoException).code);
        throw error;
      }
    });

    const render = `rnd_${'B'.repeat(26)}`;
    resolves(file, render);
    const reply = await get(address(render));

    expect([reply.status, code(reply)]).toEqual([403, 'MEDIA_REFUSED']);
    expect(failures).toEqual(['ELOOP']);
    expect(reply.body.toString('utf8')).not.toContain('private');
    rmSync(file);
  });

  it.each([
    [
      'the file',
      () => {
        writeFileSync(`${file}.new`, 'private');
        renameSync(`${file}.new`, file);
      },
      () => {},
    ],
    [
      'its folder',
      () => {
        renameSync(renders, `${renders}-moved`);
        symlinkSync(`${renders}-moved`, renders);
      },
      () => {
        rmSync(renders);
        renameSync(`${renders}-moved`, renders);
      },
    ],
  ])('refuses when %s changes right after it is opened, and closes', async (_, change, undo) => {
    fresh();
    // One that the panel does not remember, which it would open a first time.
    const render = `rnd_${(_ === 'the file' ? 'E' : 'F').repeat(26)}`;
    resolves(file, render);
    const { handles } = watchOpen(change);

    try {
      const reply = await get(address(render));

      expect([reply.status, code(reply)]).toEqual([403, 'MEDIA_REFUSED']);
      expect(handles).toHaveLength(1);
      await allClosed(handles);
    } finally {
      undo();
    }
  });

  it('does not wait at a pipe', async () => {
    const pipe = join(renders, 'p.mp4');
    execFileSync('mkfifo', [pipe]);
    const render = `rnd_${'C'.repeat(26)}`;
    resolves(pipe, render);
    const { handles, flags } = watchOpen();

    try {
      const reply = await get(address(render));

      expect([reply.status, code(reply)]).toEqual([403, 'MEDIA_REFUSED']);
      expect((flags[0] ?? 0) & constants.O_NOFOLLOW).toBe(constants.O_NOFOLLOW);
      await allClosed(handles);
    } finally {
      rmSync(pipe);
    }
  }, 5_000);
});

/** A request for the whole file that reads nothing of it until it is told. */
function held(): Promise<{
  status: number;
  headers: IncomingHttpHeaders;
  outgoing: ClientRequest;
}> {
  return new Promise((done, fail) => {
    const outgoing = request(
      {
        host: '127.0.0.1',
        port: panel.port,
        path: address(),
        headers: { host: `localhost:${panel.port}`, cookie },
        agent: false,
      },
      (response) => {
        response.pause();
        response.on('error', () => {});
        done({ status: response.statusCode ?? 0, headers: response.headers, outgoing });
      },
    );
    outgoing.on('error', fail);
    outgoing.end();
  });
}

describe('the files that are open', () => {
  const LARGE = 32 * 1024 * 1024;

  it('are closed when the answer ends, has no bytes or is refused', async () => {
    fresh();
    const { handles } = watchOpen();

    await get(address());
    await get(address(), { range: 'bytes=0-9' });
    await get(address(), {}, 'HEAD');
    await get(address(), { range: 'bytes=5000-' });
    const named = join(renders, 'd.mp4');
    mkdirSync(named);
    resolves(named, `rnd_${'D'.repeat(26)}`);
    expect((await get(address(`rnd_${'D'.repeat(26)}`))).status).toBe(403);
    rmSync(named, { recursive: true });

    expect(handles.length).toBeGreaterThanOrEqual(5);
    await allClosed(handles);
  });

  it('are closed when the client goes away', async () => {
    fresh(Buffer.alloc(LARGE, 'A'));
    const { handles } = watchOpen();

    const one = await held();
    expect(handles.some((handle) => handle.fd >= 0)).toBe(true);
    one.outgoing.destroy();

    await allClosed(handles);
  });

  it('are closed when the file changes half way', async () => {
    fresh(Buffer.alloc(LARGE, 'A'));
    const { handles } = watchOpen();

    await changedHalfWay(() => truncateSync(file, 100));

    await allClosed(handles);
  }, 30_000);

  it('are sixteen at most at a time: the next one is told to wait', async () => {
    fresh(Buffer.alloc(LARGE, 'A'));
    const { handles } = watchOpen();
    const going = await Promise.all(Array.from({ length: 16 }, held));
    try {
      expect(going.map((one) => one.status)).toEqual(Array(16).fill(200));

      for (const method of ['GET', 'HEAD']) {
        const reply = await get(address(), {}, method);

        expect([reply.status, reply.headers['retry-after']]).toEqual([503, '1']);
        if (method === 'GET') expect(code(reply)).toBe('PANEL_BUSY');
      }

      // A place is free again as soon as one of them goes.
      going[0]?.outgoing.destroy();
      await vi.waitFor(async () =>
        expect((await get(address(), { range: 'bytes=0-9' })).status).toBe(206),
      );
    } finally {
      for (const one of going) one.outgoing.destroy();
    }
    await allClosed(handles);
    // And all of them, after the rest have gone or have ended.
    const more = await Promise.all(Array.from({ length: 16 }, held));
    expect(more.map((one) => one.status)).toEqual(Array(16).fill(200));
    for (const one of more) one.outgoing.destroy();
    await allClosed(handles);
  }, 30_000);
});
