// @vitest-environment jsdom
// The screen of one video (E10-REQ-02.7 to 02.10) against a panel made of answers. What a
// real browser does with the file is in `tests/e2e`.
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { refusal } from '../../src/server/errors.js';
import type { Version, VideoDetail } from '../../src/shared/api.js';
import { createApi } from '../../src/web/api.js';
import { App } from '../../src/web/App.js';
import { SECTION_KEY, STORAGE_KEY } from '../../src/web/session.js';
import { clock, frameOf, frameTime, rateOf } from '../../src/web/video.js';
import { envelope } from '../support/fake.js';

const VIDEO = `vid_${'1'.repeat(26)}`;

function version(number: number, more: Partial<Version> = {}): Version {
  return {
    render_id: `rnd_${String(number).repeat(26)}`,
    version: number,
    kind: 'final',
    duration_s: 24,
    created_at: '2026-12-24T10:00:00+00:00',
    frame_rate: '30',
    approved: false,
    latest_final: false,
    parent_render_id: null,
    fingerprint: 'a3f9…c21',
    ...more,
  };
}

const THREE = [
  version(3, { kind: 'preview', duration_s: 26 }),
  version(2, { latest_final: true }),
  version(1, { approved: true, frame_rate: null, created_at: null }),
];

interface Given {
  versions?: Version[];
  /** Answers to `/api/videos/…` instead, while it gives one. */
  detail?: () => Response | null;
}

function ok(data: unknown, warnings: unknown[] = []): Response {
  return Response.json({ ...JSON.parse(envelope(0, data)), warnings });
}

function open({ versions = THREE, detail }: Given = {}) {
  const asked: string[] = [];
  const request = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), 'http://localhost');
    asked.push(`${url.pathname}${url.search}`);
    if (url.pathname === '/api/projects') {
      return ok({
        items: [{ project_id: 'uno', name: 'uno', status: 'active' }],
        next_cursor: null,
      });
    }
    if (url.pathname === '/api/jobs') return ok({ items: [] });
    if (url.pathname === '/api/queue') return ok({ items: [], next_cursor: null });
    if (url.pathname === '/api/project') return ok({ project: { accounts: [] } });
    if (url.pathname === '/api/videos') {
      const item = { video_id: VIDEO, title: 'Saturno', kind: 'generated', status: 'review' };
      return ok({ items: [{ ...item, latest_render: null }], next_cursor: null });
    }
    const data: VideoDetail = {
      video_id: VIDEO,
      title: 'Saturno',
      kind: 'generated',
      status: 'review',
      rejection: null,
      versions,
    };
    return detail?.() ?? ok(data);
  });
  const api = createApi(request as unknown as typeof fetch, sessionStorage);
  render(<App entering={Promise.resolve(true)} api={api} />);
  return { asked };
}

async function enter(given?: Given) {
  const made = open(given);
  fireEvent.click(await screen.findByRole('button', { name: 'Abrir Saturno' }));
  await screen.findByRole('heading', { level: 1, name: 'Saturno' });
  return made;
}

const player = () => document.querySelector('video') as HTMLVideoElement;
const rows = () => within(screen.getByRole('region', { name: 'Versiones' })).getAllByRole('button');
const back = () => screen.getByRole('button', { name: 'Volver a la biblioteca' });
const forward = () =>
  screen.getByRole<HTMLButtonElement>('button', { name: /un fotograma adelante/ });
const backward = () =>
  screen.getByRole<HTMLButtonElement>('button', { name: /un fotograma atrás/ });

let media: ReturnType<typeof vi.fn<typeof fetch>>;

beforeEach(() => {
  sessionStorage.setItem(STORAGE_KEY, 'secret');
  sessionStorage.setItem(SECTION_KEY, 'library');
  window.history.replaceState(null, '');
  // jsdom has no media: it only says that it has not.
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
  // What the panel says of the file of a version, when it is asked for its headers.
  media = vi.fn(async () => new Response(null, { status: 200 }));
  vi.stubGlobal('fetch', media);
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('opening a video', () => {
  it('plays the last version from /media, without a path', async () => {
    const { asked } = await enter();

    expect(asked).toContain(`/api/videos/${VIDEO}?project=uno`);
    expect(player().getAttribute('src')).toBe(`/media/${THREE[0]?.render_id}?project=uno`);
    expect(player().getAttribute('preload')).toBe('metadata');
    expect(player().controls).toBe(true);
    expect(player().getAttribute('controlslist')).toBe('nodownload');
    expect(screen.getByRole('heading', { level: 1 })).toBe(document.activeElement);
    expect(screen.getByRole('banner').textContent).toBe('AunoSin cuentas');
    expect(screen.getByRole('navigation').closest('.shell')?.className).toContain('en-video');
  });

  it('lists each version with its number, kind, length, date and marks', async () => {
    await enter();

    const [third, second, first] = rows();
    expect(third?.textContent).toContain('v3 0:26Prueba');
    expect(third?.textContent).toContain('2026');
    expect(third?.getAttribute('aria-pressed')).toBe('true');
    expect(second?.textContent).toContain('v2 0:24Final');
    expect(second?.textContent).toContain('Última final');
    expect(second?.textContent).not.toContain('Aprobada');
    expect(first?.textContent).toContain('Aprobada');
    expect(first?.textContent).not.toContain('Última final');
    expect(first?.textContent).toContain('Sin fecha');
    expect(rows()).toHaveLength(3);
  });

  it('changes of version', async () => {
    await enter();
    const before = player();

    fireEvent.click(rows()[1] as HTMLElement);

    expect(player()).not.toBe(before);
    expect(player().getAttribute('src')).toBe(`/media/${THREE[1]?.render_id}?project=uno`);
    expect(screen.getByText('Versión 2').parentElement?.textContent).toBe(
      'Versión 2Final, la última',
    );
    expect(rows()[1]?.getAttribute('aria-pressed')).toBe('true');
  });

  it('shows the second with three decimals, and moves one frame', async () => {
    await enter({ versions: [version(1, { frame_rate: '30000/1001', duration_s: 10 })] });
    const second = () => screen.getByTestId('instante').textContent;
    expect(second()).toBe('0:00,000 de 0:10');

    for (let presses = 0; presses < 10; presses += 1) fireEvent.click(forward());
    fireEvent.seeked(player());

    expect(player().currentTime).toBeCloseTo((10 * 1001) / 30000 + 0.0001, 9);
    expect(second()).toBe('0:00,333 de 0:10');
    fireEvent.click(backward());
    fireEvent.seeked(player());
    expect(second()).toBe('0:00,300 de 0:10');

    player().currentTime = 65.4321;
    fireEvent.timeUpdate(player());
    expect(second()).toBe('1:05,432 de 0:10');
    // Never past the last frame, nor before the first.
    fireEvent.click(forward());
    expect(player().currentTime).toBeLessThan(10);
    player().currentTime = 0;
    fireEvent.click(backward());
    expect(player().currentTime).toBeCloseTo(0.0001, 9);
  });

  it('cannot move frame by frame without the rate of the version, and says why', async () => {
    await enter({ versions: [version(1, { frame_rate: null })] });

    expect([forward().disabled, backward().disabled]).toEqual([true, true]);
    expect(screen.getByText(/no guarda su cadencia/)).toBeTruthy();
  });

  it('says that the browser cannot play a version, and keeps the rest', async () => {
    const { asked } = await enter();
    const questions = () => asked.filter((path) => path.startsWith('/api/videos/')).length;

    fireEvent.error(player());

    const status = screen.getByRole('status');
    await vi.waitFor(() =>
      expect(status.textContent).toContain('No se puede reproducir la versión 3.'),
    );
    expect(status.textContent).toContain('Este navegador no puede abrir su archivo.');
    expect(status.textContent).toContain('Las demás versiones siguen aquí.');
    expect(media).toHaveBeenCalledWith(`/media/${THREE[0]?.render_id}?project=uno`, {
      method: 'HEAD',
    });
    expect(document.querySelector('video')).toBeNull();
    expect([forward().disabled, backward().disabled]).toEqual([true, true]);
    expect(rows()).toHaveLength(3);
    // It asks once more: a session that has ended is one of the reasons.
    await vi.waitFor(() => expect(questions()).toBe(2));
    fireEvent.click(rows()[1] as HTMLElement);
    expect(player()).not.toBeNull();
    fireEvent.click(back());
    expect(await screen.findByRole('button', { name: 'Abrir Saturno' })).toBeTruthy();
  });

  it.each([
    ['refuses it', async () => new Response(null, { status: 403 })],
    ['is busy', async () => new Response(null, { status: 503 })],
    ['does not answer', () => Promise.reject(new TypeError('offline'))],
  ])('does not blame the browser when the panel %s', async (_, answer) => {
    media.mockImplementation(answer);
    await enter({ versions: [version(1)] });

    fireEvent.error(player());

    await vi.waitFor(() => expect(media).toHaveBeenCalled());
    const status = screen.getByRole('status');
    expect(status.textContent).toContain('No se ha podido cargar la versión 1.');
    expect(status.textContent).not.toContain('navegador');
    // There is no other version to speak of.
    expect(status.textContent).not.toContain('Las demás');
  });

  it('does not blame the browser when the network fails while it reads', async () => {
    await enter({ versions: [version(1)] });
    Object.defineProperty(player(), 'error', { value: { code: 2 } });

    fireEvent.error(player());
    await Promise.resolve();

    expect(screen.getByRole('status').textContent).toBe('No se ha podido cargar la versión 1.');
    expect(media).not.toHaveBeenCalled();
  });

  it('tries again with a new player, which may work', async () => {
    media.mockResolvedValue(new Response(null, { status: 503 }));
    await enter();
    const before = player();
    fireEvent.error(before);

    fireEvent.click(screen.getByRole('button', { name: 'Volver a intentar' }));

    expect(player()).not.toBe(before);
    expect(player().getAttribute('src')).toBe(`/media/${THREE[0]?.render_id}?project=uno`);
    expect(document.activeElement).toBe(player());
    expect(screen.queryByRole('status')).toBeNull();
    expect(screen.getByTestId('instante')).toBeTruthy();
    expect([forward().disabled, backward().disabled]).toEqual([false, false]);
    // Another version does not take the focus from its button.
    const second = rows()[1] as HTMLElement;
    second.focus();
    fireEvent.click(second);
    expect(document.activeElement).toBe(second);
  });

  it('keeps the version that is being watched when the video is asked again', async () => {
    let versions = THREE;
    await enter({
      detail: () => ok({ video_id: VIDEO, title: 'Saturno', status: 'review', versions }),
    });
    fireEvent.click(rows()[1] as HTMLElement);
    versions = [version(4), ...THREE];

    fireEvent.error(player());

    // What has arrived is told, not put under what he is watching (E10-REQ-03.12.2).
    const see = await screen.findByRole('button', { name: 'Ver la versión 4' });
    expect(rows()).toHaveLength(3);
    expect(rows()[1]?.getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(see);
    expect(rows()).toHaveLength(4);
    expect(rows()[0]?.getAttribute('aria-pressed')).toBe('true');
  });

  it('pauses to move one frame', async () => {
    await enter();
    const pause = vi.mocked(HTMLMediaElement.prototype.pause);
    pause.mockClear();

    fireEvent.click(forward());
    fireEvent.click(backward());

    expect(pause).toHaveBeenCalledTimes(2);
  });

  it('goes one frame back from the end of the video', async () => {
    await enter({ versions: [version(1, { duration_s: 4 })] });
    player().currentTime = 4;

    fireEvent.click(backward());

    expect(player().currentTime).toBeCloseTo(118 / 30 + 0.0001, 9);
  });

  it('says that a video has no version, and keeps the rest', async () => {
    await enter({ versions: [] });

    expect(screen.getByText('Este vídeo todavía no tiene ninguna versión.')).toBeTruthy();
    expect(document.querySelector('video')).toBeNull();
    expect(screen.queryByRole('button', { name: /fotograma/ })).toBeNull();
    fireEvent.click(back());
    expect(await screen.findByRole('button', { name: 'Abrir Saturno' })).toBeTruthy();
  });

  it('goes back to the library as it was, with the focus on the card', async () => {
    const { asked } = await enter();
    const listed = () => asked.filter((path) => path.startsWith('/api/videos?')).length;
    expect(screen.queryByRole('list', { name: 'Vídeos' })).toBeNull();

    fireEvent.click(back());

    const card = await screen.findByRole('button', { name: 'Abrir Saturno' });
    await vi.waitFor(() => expect(document.activeElement).toBe(card));
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Biblioteca');
    expect(document.querySelector('video')).toBeNull();
    expect(listed()).toBe(1);
  });

  it('goes back with the button of the menu and with the one of the browser', async () => {
    await enter();
    fireEvent.click(
      within(screen.getByRole('navigation')).getByRole('button', { name: 'Biblioteca' }),
    );
    await screen.findByRole('list', { name: 'Vídeos' });

    window.history.forward();

    expect(await screen.findByRole('heading', { level: 1, name: 'Saturno' })).toBeTruthy();
    window.history.back();
    expect(await screen.findByRole('list', { name: 'Vídeos' })).toBeTruthy();
  });

  it('stays on the video after a reload', async () => {
    window.history.replaceState({ video: { project: 'uno', video: VIDEO } }, '');

    open();

    expect(await screen.findByRole('heading', { level: 1, name: 'Saturno' })).toBeTruthy();
    fireEvent.click(back());
    expect(await screen.findByRole('list', { name: 'Vídeos' })).toBeTruthy();
  });

  it('says that it cannot be read, and tries again', async () => {
    let failing = true;
    open({
      detail: () => {
        if (!failing) return null;
        const answer = refusal('MCC_TIMEOUT');
        return new Response(answer.body, { status: answer.status });
      },
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir Saturno' }));
    const notice = await screen.findByRole('alert');
    expect(notice.textContent).toContain('No se ha podido leer el vídeo');
    expect(back()).toBeTruthy();
    failing = false;

    fireEvent.click(screen.getByRole('button', { name: 'Volver a intentar' }));

    expect(await screen.findByRole('heading', { level: 1, name: 'Saturno' })).toBeTruthy();
  });

  it('shows that the session has expired', async () => {
    open({
      detail: () => {
        const answer = refusal('SESSION_EXPIRED');
        return new Response(answer.body, { status: answer.status });
      },
    });

    fireEvent.click(await screen.findByRole('button', { name: 'Abrir Saturno' }));

    expect(await screen.findByText('La sesión ha caducado')).toBeTruthy();
  });
});

describe('the rate and the instants', () => {
  it('reads a rate written exactly, and nothing else', () => {
    expect(rateOf('30')).toEqual({ frames: 30, seconds: 1 });
    expect(rateOf('30000/1001')).toEqual({ frames: 30000, seconds: 1001 });
    for (const bad of [null, '', '29.97', '0', '30/0', 'a/b', '30/']) {
      expect(rateOf(bad)).toBeNull();
    }
  });

  it.each(['30', '30000/1001', '24000/1001', '240', '1'])(
    'finds again each frame at %s',
    (written) => {
      const rate = rateOf(written) ?? { frames: 0, seconds: 0 };
      for (let frame = 0; frame < 2000; frame += 1) {
        expect(frameOf(frameTime(frame, rate), rate)).toBe(frame);
      }
    },
  );

  it('takes a moment half way through a frame for that frame', () => {
    expect(frameOf(3.92, { frames: 30, seconds: 1 })).toBe(117);
  });

  it('writes an instant with three decimals', () => {
    expect([clock(0), clock(5), clock(59.9999), clock(65.4321), clock(600.001)]).toEqual([
      '0:00,000',
      '0:05,000',
      '0:59,999',
      '1:05,432',
      '10:00,001',
    ]);
  });
});
