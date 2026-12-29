// The only place where the server opens a file of the store (INV-11.20): the render that
// `mcc asset resolve` gives, inside `renders/` and never through a link, to be read and
// nothing else (E10-REQ-02.3 to 02.5 and 02.11). Nothing here writes a path anywhere.
import { constants, promises, type BigIntStats } from 'node:fs';
import { join, relative, sep } from 'node:path';

import type { Envelope } from '../shared/api.js';
import { refusal, type Answer } from './errors.js';
import type { RunMcc } from './mcc.js';
import { rangeOf } from './range.js';

const PIECE_BYTES = 256 * 1024;
/** Bodies being sent at once: each one holds an open file while the browser takes it. */
const MAX_SENDING = 16;
const RETRY_AFTER_S = 1;

interface Found {
  /** The content root, as `mcc` says it. */
  root: string;
  /** The file of the render, as `mcc` says it. */
  path: string;
}

interface Opened {
  handle: promises.FileHandle;
  stat: BigIntStats;
}

export interface Asked {
  project: string;
  render: string;
  range: string | undefined;
  /** `HEAD`: the headers and no bytes. */
  head: boolean;
  gone: AbortSignal;
  /** Cuts the connection: what has been sent is not to be taken for the file. */
  cut: () => void;
}

/** A refusal, or the response with the bytes. */
export type Served = Answer | Response;

/** The same file, with the same content as far as the disk tells. */
const same = (one: BigIntStats, other: BigIntStats) =>
  one.dev === other.dev &&
  one.ino === other.ino &&
  one.size === other.size &&
  one.mtimeNs === other.mtimeNs &&
  // A change in place can put the date back; the time of the last change cannot be set.
  one.ctimeNs === other.ctimeNs;

/**
 * Whether `path` is, with no link below the root, a `.mp4` of the `renders/` folder of a
 * video of the project.
 */
async function inRenders({ root, path }: Found, project: string): Promise<boolean> {
  const realRoot = await promises.realpath(root);
  const parts = relative(realRoot, await promises.realpath(path)).split(sep);
  const [projects, owner, videos, , renders] = parts;
  return (
    parts.length >= 6 &&
    projects === 'projects' &&
    owner === project &&
    videos === 'videos' &&
    renders === 'renders' &&
    path.endsWith('.mp4') &&
    // The path that was given is the real one: nothing below the root is a link.
    (path === join(root, ...parts) || path === join(realRoot, ...parts))
  );
}

/** The file, opened once and without following a link; null if it cannot be served. */
async function openRender(found: Found, project: string): Promise<Opened | null> {
  let handle: promises.FileHandle | undefined;
  try {
    if (!(await inRenders(found, project))) return null;
    // Without waiting, so that a pipe with that name does not hold the request.
    const flags = constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK;
    handle = await promises.open(found.path, flags);
    const stat = await handle.stat({ bigint: true });
    // What is open is what has just been checked.
    const there = await promises.lstat(found.path, { bigint: true });
    if (stat.isFile() && same(stat, there) && (await inRenders(found, project))) {
      return { handle, stat };
    }
  } catch {
    // It is not there, or cannot be opened: the reason would name it.
  }
  await handle?.close();
  return null;
}

/**
 * The bytes from `start` to `end`, read piece by piece from the open file. Before a piece
 * goes out, the file has to be still the one that was opened, both behind the descriptor
 * and under its name; if not, the connection is cut.
 */
function bytes(
  { handle, stat }: Opened,
  path: string,
  { start, end }: { start: number; end: number },
  cut: () => void,
  ended: () => void,
): ReadableStream<Uint8Array> {
  let at = start;
  let open = true;
  // Once only: the stream may be cancelled while its last piece is on its way.
  const close = async () => {
    if (!open) return;
    open = false;
    ended();
    await handle.close().catch(() => {});
  };
  return new ReadableStream({
    async pull(controller) {
      const piece = Buffer.allocUnsafe(Math.min(PIECE_BYTES, end + 1 - at));
      // Nothing read is as bad as a change: the file is shorter than it was.
      let read: number;
      try {
        const { bytesRead } = await handle.read(piece, 0, piece.length, at);
        const open = await handle.stat({ bigint: true });
        const named = await promises.lstat(path, { bigint: true });
        read = same(stat, open) && same(stat, named) ? bytesRead : 0;
      } catch {
        read = 0;
      }
      if (read === 0) {
        cut();
        await close();
        controller.close();
        return;
      }
      at += read;
      controller.enqueue(piece.subarray(0, read));
      if (at > end) {
        await close();
        controller.close();
      }
    },
    cancel: close,
  });
}

export function createMedia(runMcc: RunMcc) {
  // What `mcc` said of each render, and the file it was then.
  const known = new Map<string, Found & { stat: BigIntStats }>();
  let sending = 0;

  async function ask(args: string[], gone: AbortSignal): Promise<{ data: unknown } | Answer> {
    const answer = await runMcc(args, gone);
    const envelope = JSON.parse(answer.body) as Envelope;
    if (envelope.ok) return { data: envelope.data };
    // The panel's own refusals name no file; those of `mcc` may, so none goes out.
    if (envelope.command === 'panel') return answer;
    return refusal(answer.exitCode === 4 ? 'MEDIA_NOT_FOUND' : 'MEDIA_REFUSED');
  }

  async function resolve({ project, render, gone }: Asked): Promise<Found | Answer> {
    const config = await ask(['config', 'show'], gone);
    if ('status' in config) return config;
    const asset = await ask(['asset', 'resolve', render, '--project', project], gone);
    if ('status' in asset) return asset;
    const { settings } = config.data as { settings?: { content_root?: { value?: unknown } } };
    const { render_id: id, path } = asset.data as { render_id?: unknown; path?: unknown };
    const root = settings?.content_root?.value;
    if (id !== render) return refusal('MEDIA_NOT_FOUND');
    if (typeof root !== 'string' || typeof path !== 'string') return refusal('MEDIA_REFUSED');
    return { root, path };
  }

  /** The render, opened: with what is remembered of it, or else asking `mcc` again. */
  async function find(asked: Asked): Promise<(Opened & { path: string }) | Answer> {
    const key = `${asked.project}/${asked.render}`;
    const before = known.get(key);
    if (before) {
      const opened = await openRender(before, asked.project);
      if (opened && same(opened.stat, before.stat)) return { ...opened, path: before.path };
      await opened?.handle.close();
      known.delete(key);
    }
    const found = await resolve(asked);
    if ('status' in found) return found;
    const opened = await openRender(found, asked.project);
    if (!opened) return refusal('MEDIA_REFUSED');
    known.set(key, { ...found, stat: opened.stat });
    return { ...opened, path: found.path };
  }

  return async (asked: Asked): Promise<Served> => {
    const found = await find(asked);
    if ('body' in found) return found;
    // Checked and taken with nothing awaited in between: no other request slips in. `HEAD`
    // is told too, so that it says what a `GET` would get.
    if (sending >= MAX_SENDING) {
      await found.handle.close();
      return { ...refusal('PANEL_BUSY'), retryAfterS: RETRY_AFTER_S };
    }
    const size = Number(found.stat.size);
    const range = rangeOf(asked.range, size);
    const headers: Record<string, string> = {
      'Content-Type': 'video/mp4',
      'Accept-Ranges': 'bytes',
    };
    let status = 200;
    let span = { start: 0, end: size - 1 };
    if (range === 'none') {
      status = 416;
      span = { start: 0, end: -1 };
      headers['Content-Range'] = `bytes */${size}`;
    } else if (range !== 'all') {
      status = 206;
      span = range;
      headers['Content-Range'] = `bytes ${range.start}-${range.end}/${size}`;
    }
    const length = span.end + 1 - span.start;
    headers['Content-Length'] = String(length);
    if (asked.head || length === 0) {
      await found.handle.close();
      return new Response(null, { status, headers });
    }
    sending += 1;
    const body = bytes(found, found.path, span, asked.cut, () => (sending -= 1));
    return new Response(body, { status, headers });
  };
}
