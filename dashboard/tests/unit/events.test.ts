// What the pages are told of the changes made outside them (E10-REQ-12, 12.1 and 12.3).
import { request } from 'node:http';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Answer } from '../../src/server/errors.js';
import { createEvents, BEAT_MS, LOOK_MS } from '../../src/server/events.js';
import type { PanelEvent } from '../../src/shared/api.js';
import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel } from '../support/panel.js';

const item = (video_id: string, revision: number, project_id = 'uno') => ({
  project_id,
  video_id,
  revision,
  title: 'not sent',
});
const listed = (...items: object[]): Answer => ({
  status: 200,
  body: envelope(0, { items, next_cursor: null }),
  exitCode: 0,
});
const failed: Answer = { status: 503, body: envelope(7), exitCode: 7 };

/** A page that reads its stream to the end. */
function reader(response: Response | null) {
  const events: PanelEvent[] = [];
  let beats = 0;
  let ended = false;
  const stream = (response as Response).body as ReadableStream<Uint8Array>;
  const reading = stream.getReader();
  void (async () => {
    for (;;) {
      const { done, value } = await reading.read();
      if (done) break;
      for (const block of new TextDecoder().decode(value).split('\n\n').filter(Boolean)) {
        if (block.startsWith('data: ')) events.push(JSON.parse(block.slice(6)) as PanelEvent);
        else beats += 1;
      }
    }
    ended = true;
  })();
  return {
    events,
    beats: () => beats,
    ended: () => ended,
    leave: () => reading.cancel(),
  };
}

describe('the changes', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const never = () => new AbortController().signal;
  const forever = () => true;

  it('are only what is new, different or gone since the last look', async () => {
    let now = listed(item('vid_a', 1), item('vid_b', 1), item('vid_a', 7, 'dos'));
    const run = vi.fn(async () => now);
    const page = reader(createEvents(run).open(forever, never()));
    await vi.advanceTimersByTimeAsync(0);
    expect(page.events).toEqual([{ type: 'ready' }]);

    await vi.advanceTimersByTimeAsync(LOOK_MS);
    expect(page.events).toHaveLength(1);

    now = listed(item('vid_a', 2), item('vid_c', 1), item('vid_a', 7, 'dos'));
    await vi.advanceTimersByTimeAsync(LOOK_MS);

    expect(page.events.slice(1)).toEqual([
      {
        type: 'changed',
        videos: ['vid_a', 'vid_c', 'vid_b'].map((video_id) => ({ project_id: 'uno', video_id })),
      },
    ]);
    expect(run.mock.calls[0]).toEqual([
      ['video', 'list', '--limit', '500'],
      expect.any(AbortSignal),
    ]);
  });

  it('are looked for in every page of the list', async () => {
    const run = vi.fn(async (args: readonly string[]) => {
      const last = args.includes('--cursor');
      const data = last
        ? { items: [item('vid_b', 1)], next_cursor: null }
        : { items: [item('vid_a', 1)], next_cursor: 'YWJj' };
      return { status: 200, body: envelope(0, data), exitCode: 0 };
    });
    reader(createEvents(run).open(forever, never()));
    await vi.advanceTimersByTimeAsync(0);

    expect(run.mock.calls.map(([args]) => args.slice(4))).toEqual([[], ['--cursor', 'YWJj']]);
  });

  it('say once that mcc does not answer, and that it does again', async () => {
    let now = listed(item('vid_a', 1));
    const page = reader(createEvents(async () => now).open(forever, never()));
    await vi.advanceTimersByTimeAsync(0);
    now = failed;
    await vi.advanceTimersByTimeAsync(2 * LOOK_MS);
    now = listed(item('vid_a', 2));
    await vi.advanceTimersByTimeAsync(LOOK_MS);

    expect(page.events).toEqual([
      { type: 'ready' },
      { type: 'blind', code: 'SOME_CODE' },
      { type: 'ready' },
    ]);
  });

  it('are asked once for all the pages, and not at all without any', async () => {
    const run = vi.fn(async () => listed());
    const events = createEvents(run).open;
    const gone = new AbortController();
    const one = reader(events(forever, never()));
    await vi.advanceTimersByTimeAsync(0);
    const two = reader(events(forever, gone.signal));
    await vi.advanceTimersByTimeAsync(LOOK_MS);

    expect(run).toHaveBeenCalledTimes(2);
    expect(two.events).toEqual([{ type: 'ready' }]);

    gone.abort();
    await one.leave();
    await vi.advanceTimersByTimeAsync(10 * LOOK_MS);

    expect(run).toHaveBeenCalledTimes(2);
    expect(vi.getTimerCount()).toBe(0);

    const three = reader(events(forever, never()));
    await vi.advanceTimersByTimeAsync(0);
    expect([run.mock.calls.length, three.events]).toEqual([3, [{ type: 'ready' }]]);
  });

  it('end with the session, and until then there is always something to read', async () => {
    let alive = true;
    const page = reader(createEvents(async () => listed()).open(() => alive, never()));
    await vi.advanceTimersByTimeAsync(3 * BEAT_MS);
    expect([page.beats(), page.ended()]).toEqual([4, false]);

    alive = false;
    await vi.advanceTimersByTimeAsync(BEAT_MS);

    expect(page.ended()).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('are told to 16 pages at most', async () => {
    const events = createEvents(async () => listed()).open;
    const open = () => events(forever, never());

    expect(Array.from({ length: 16 }, open)).not.toContain(null);
    expect(open()).toBeNull();
  });
});

describe('GET /api/events', () => {
  it('is a stream that arrives as it is written and stops asking when it is closed', async () => {
    const mcc = fakeMcc({ stdout: envelope(0, { items: [item('vid_a', 1)], next_cursor: null }) });
    const panel = await startPanel({ mccCommand: mcc.command });
    try {
      const headers = { ...(await panel.enter()), host: `localhost:${panel.port}` };
      const options = { host: '127.0.0.1', port: panel.port, path: '/api/events', headers };
      let text = '';
      const outgoing = request(options, (response) => {
        expect(response.headers['content-type']).toBe('text/event-stream');
        expect(response.headers['cache-control']).toBe('no-store');
        response.on('data', (chunk: Buffer) => (text += chunk.toString('utf8')));
        response.on('error', () => {});
      });
      outgoing.on('error', () => {});
      outgoing.end();

      await expect.poll(() => text, { timeout: 5000 }).toContain('data: {"type":"ready"}\n\n');
      outgoing.destroy();
      const asked = mcc.calls().length;
      await new Promise((done) => setTimeout(done, LOOK_MS + 500));

      expect(mcc.calls()).toHaveLength(asked);
    } finally {
      await panel.close();
      mcc.remove();
    }
  }, 20_000);
});
