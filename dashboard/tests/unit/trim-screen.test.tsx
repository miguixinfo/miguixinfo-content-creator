// @vitest-environment jsdom
// Trimming in the screen of a video (E10-REQ-03.20 to 03.24, 04 to 04.2, 04.11 and 05), against a
// panel made of answers. With a real browser and `mcc`, in `tests/e2e/trim.spec.ts`.
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Job, PanelEvent, Version, VideoDetail } from '../../src/shared/api.js';
import { createApi, type Listen } from '../../src/web/api.js';
import { App } from '../../src/web/App.js';
import { SECTION_KEY, STORAGE_KEY } from '../../src/web/session.js';
import { markAt, partOf, seconds } from '../../src/web/trim.js';
import { envelope } from '../support/fake.js';

const VIDEO = `vid_${'1'.repeat(26)}`;
const RENDER = (n: number) => `rnd_${String(n).repeat(26)}`;
const version = (number: number, more: Partial<Version> = {}): Version => ({
  render_id: RENDER(number),
  version: number,
  kind: 'final',
  duration_s: 24,
  created_at: null,
  frame_rate: '30',
  approved: false,
  latest_final: true,
  parent_render_id: null,
  fingerprint: 'a3f9…c21',
  ...more,
});
const detail = (more: Partial<VideoDetail> = {}): VideoDetail => ({
  video_id: VIDEO,
  title: 'Saturno',
  kind: 'generated',
  status: 'review',
  rejection: null,
  versions: [version(3), version(2, { latest_final: false })],
  ...more,
});
const trimmed = () =>
  detail({
    versions: [
      version(4, { duration_s: 22, parent_render_id: RENDER(3) }),
      version(3, { latest_final: false }),
      version(2, { latest_final: false }),
    ],
  });
const job = (more: Partial<Job> = {}): Job => ({
  job_id: `job_${'a'.repeat(32)}`,
  project_id: 'uno',
  video_id: VIDEO,
  render_id: RENDER(3),
  in_s: '0.000',
  out_s: '22.000',
  state: 'running',
  stage: null,
  pct: 0,
  created_at: '2027-01-01T10:00:00.000Z',
  ended_at: null,
  made: null,
  failure: null,
  exit_code: null,
  ...more,
});
const ok = (data: unknown) => Response.json(JSON.parse(envelope(0, data)));

interface World {
  video: VideoDetail;
  jobs: Job[];
  post: (path: string) => Response | Promise<Response>;
}

async function watch(given: Partial<World> = {}) {
  const world: World = { video: detail(), jobs: [], post: () => ok({ job: job() }), ...given };
  const posts: { path: string; body: unknown }[] = [];
  const request = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    if (init?.method === 'POST') {
      posts.push({ path: url.pathname, body: JSON.parse(String(init.body)) });
      return world.post(url.pathname);
    }
    if (url.pathname === '/api/projects') {
      const items = [{ project_id: 'uno', name: 'uno', status: 'active' }];
      return ok({ items, next_cursor: null });
    }
    if (url.pathname === '/api/project') return ok({ project: { accounts: [] } });
    if (url.pathname === '/api/queue') return ok({ items: [], next_cursor: null });
    if (url.pathname === '/api/jobs') return ok({ items: world.jobs });
    if (url.pathname === '/api/videos') {
      const item = { video_id: VIDEO, title: 'Saturno', kind: 'generated', status: 'review' };
      return ok({ items: [{ ...item, latest_render: null }], next_cursor: null });
    }
    return ok(world.video);
  });
  let hear: (event: PanelEvent) => void = () => {};
  const listen: Listen = ({ tell }) => {
    hear = tell;
    return new Promise(() => {});
  };
  const api = createApi(request as unknown as typeof fetch, sessionStorage);
  render(<App entering={Promise.resolve(true)} api={api} listen={listen} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Abrir Saturno' }));
  await screen.findByRole('region', { name: 'Versiones' });
  // The project is read too: until then nothing is decided.
  await vi.waitFor(() => expect(document.querySelector('.pie')).not.toBeNull());
  return { world, posts, tell: (event: PanelEvent) => act(async () => hear(event)) };
}

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name });
const field = (name: string) => screen.getByRole<HTMLInputElement>('textbox', { name });
const write = (name: string, value: string) => {
  fireEvent.change(field(name), { target: { value } });
  fireEvent.blur(field(name));
};
const player = () => document.querySelector('video') as HTMLVideoElement;
const bar = () => within(document.querySelector('.pie') as HTMLElement);

beforeEach(() => {
  sessionStorage.setItem(STORAGE_KEY, 'secret');
  sessionStorage.setItem(SECTION_KEY, 'library');
  window.history.replaceState(null, '');
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(async () => {});
  vi.stubGlobal('fetch', async () => new Response(null));
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('an instant', () => {
  it.each([
    ['0:05,000', 5],
    ['3.500', 3.5],
    ['3,5', 3.5],
    [' 1:02 ', 62],
    ['75', 75],
    ['0:0,040', 0.04],
    ['', null],
    ['-1', null],
    ['1:75', null],
    ['NaN', null],
    ['1e3', null],
    ['5.1234', null],
  ])('written %j is %j', (written, instant) => {
    expect(seconds(written)).toBe(instant);
  });

  it('taken from the player is the start of the frame that is seen', () => {
    expect(markAt(3.52, { frames: 30, seconds: 1 })).toBe('0:03,500');
    expect(markAt(1.02, { frames: 30000, seconds: 1001 })).toBe('0:01,001');
    expect(markAt(3.5204, null)).toBe('0:03,520');
  });

  it.each(['30', '30000/1001', null])('at the end leaves the whole video, at %s', (rate) => {
    const one = version(1, { frame_rate: rate, duration_s: 4.004 });

    expect(partOf({ from: '0:00,000', to: '0:04,004' }, one).kind).toBe('whole');
    expect(partOf({ from: '0:00,000', to: '0:03,900' }, one).kind).toBe('part');
  });
});

describe('the marks', () => {
  it('start at the whole video, with nothing to trim', async () => {
    await watch();

    expect([field('Entrada').value, field('Salida').value]).toEqual(['0:00,000', '0:24,000']);
    expect(button('Recortar').disabled).toBe(true);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('can be written, taken from the player and moved', async () => {
    await watch();

    write('Entrada', '3.500');
    expect(field('Entrada').value).toBe('0:03,500');
    player().currentTime = 22.01;
    fireEvent.click(button('Aquí, poner la salida en el instante actual'));
    expect(field('Salida').value).toBe('0:22,000');
    expect(button('Recortar a 0:19').disabled).toBe(false);
    fireEvent.change(screen.getByRole('slider', { name: 'Mover la entrada' }), {
      target: { value: '2' },
    });
    expect(field('Entrada').value).toBe('0:02,000');
    expect(button('Recortar a 0:20').disabled).toBe(false);
  });

  it.each([
    ['0:16,000', '0:08,000', 'La salida tiene que ir después de la entrada.'],
    ['0:08,000', '0:08,000', 'La salida tiene que ir después de la entrada.'],
    ['0:00,000', '0:25,000', 'La salida está fuera del vídeo. Dura 0:24.'],
    ['0:01,000', '0:01,500', 'El tramo tiene que durar al menos 1 segundo.'],
    ['dos', '0:08,000', 'Escribe la entrada y la salida así: 0:05,000.'],
  ])('from %s to %s are refused here: mcc is not asked', async (from, to, why) => {
    const { posts } = await watch();
    write('Entrada', from);
    write('Salida', to);

    expect(screen.getByRole('alert').textContent).toBe(why);
    expect(field('Salida').getAttribute('aria-describedby')).toBe('tramo-mal');
    expect(button('Recortar').disabled).toBe(true);
    expect(button('Repetir tramo').disabled).toBe(true);
    fireEvent.click(button('Recortar'));
    expect(posts).toEqual([]);
  });

  it('repeat only that part', async () => {
    await watch();
    write('Entrada', '2');
    write('Salida', '5');
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play');
    Object.defineProperty(player(), 'paused', { value: false });

    fireEvent.click(button('Repetir tramo'));

    expect(button('Repetir tramo').getAttribute('aria-pressed')).toBe('true');
    expect(play).toHaveBeenCalled();
    expect(player().currentTime).toBeCloseTo(2, 2);
    player().currentTime = 5.01;
    await vi.waitFor(() => expect(player().currentTime).toBeCloseTo(2, 2));
    fireEvent.click(button('Repetir tramo'));
    player().currentTime = 7;
    await new Promise((done) => setTimeout(done, 60));
    expect(player().currentTime).toBe(7);
  });

  it.each([
    ['real footage', detail({ kind: 'footage' })],
    ['a video being changed', detail({ status: 'production' })],
    ['an archived one', detail({ status: 'archived' })],
  ])('are not there for %s', async (_, video) => {
    await watch({ video });

    expect(screen.queryByRole('region', { name: 'Recortar' })).toBeNull();
    expect(screen.queryByRole('button', { name: /^Recortar/ })).toBeNull();
  });

  it('are not there for an earlier version', async () => {
    await watch();

    fireEvent.click(button(/^v2/));

    expect(screen.queryByRole('region', { name: 'Recortar' })).toBeNull();
  });

  it('of an approved video say that the approval will be lost', async () => {
    await watch({
      video: detail({ status: 'approved', versions: [version(3, { approved: true })] }),
    });

    write('Salida', '22');

    expect(bar().getByText('Si lo recortas, tendrás que aprobarlo otra vez.')).toBeTruthy();
    expect(button('Recortar a 0:22').disabled).toBe(false);
  });
});

describe('a trim', () => {
  async function started(given?: Partial<World>) {
    const made = await watch(given);
    write('Salida', '22');
    button('Recortar a 0:22').focus();
    await act(async () => fireEvent.click(button('Recortar a 0:22')));
    return made;
  }

  it('asks with identifiers and two numbers, and says how it goes', async () => {
    const { posts, tell } = await started();

    expect(posts).toEqual([
      {
        path: `/api/videos/${VIDEO}/trim`,
        body: { project: 'uno', render: RENDER(3), in_s: '0.000', out_s: '22.000' },
      },
    ]);
    await tell({ type: 'job', job: job({ stage: 'trim', pct: 62 }) });
    expect(bar().getByRole('status').textContent).toBe('Recortando el vídeo');
    expect(bar().getByText('62 %')).toBeTruthy();
    expect(bar().getByRole<HTMLProgressElement>('progressbar').value).toBe(62);
    // Meanwhile nothing is decided nor moved, and the rest can be used.
    expect(screen.queryByRole('button', { name: /Aprobar|Rechazar/ })).toBeNull();
    expect(field('Salida').disabled).toBe(true);
    expect(button(/^v2/).disabled).toBe(false);
    await tell({ type: 'job', job: job({ stage: 'trim', pct: 90 }) });
    expect(bar().getByRole('status').textContent).toBe('Comprobando la calidad');
    // What comes late does not take it back.
    await tell({ type: 'job', job: job({ stage: 'trim', pct: 40 }) });
    expect(bar().getByText('90 %')).toBeTruthy();
  });

  it('that ends shows the new version and says that the one before is kept', async () => {
    const { world, tell } = await started();
    world.video = trimmed();
    // The change may be told before the end of the job: nothing is asked of Miguel.
    await tell({ type: 'changed', videos: [{ project_id: 'uno', video_id: VIDEO }] });
    expect(screen.queryByText('Este vídeo ha cambiado mientras lo mirabas')).toBeNull();

    await tell({ type: 'job', job: job({ state: 'done', pct: 100, made: 4, exit_code: 0 }) });

    expect(await screen.findByText('Versión 4 lista. La 3 se conserva.')).toBeTruthy();
    await vi.waitFor(() => expect(button(/^v4/).getAttribute('aria-pressed')).toBe('true'));
    expect(button(/^v4/).textContent).toContain('Recorte de v3');
    expect(button('Aprobar la v4').disabled).toBe(false);
    expect(field('Salida').value).toBe('0:22,000');
    expect(screen.queryByText('Este vídeo ha cambiado mientras lo mirabas')).toBeNull();
    const list = screen.getByRole('region', { name: 'Recortes' });
    expect(list.textContent).toContain('Versión 4 De la 3, de 0:00,000 a 0:22,000.');
  });

  it('is cancelled', async () => {
    const { posts, tell } = await started({ post: () => ok({ job: job() }) });

    // The button that was pressed is gone; a second press does not cancel.
    expect(document.activeElement).toBe(bar().getByRole('status'));
    await act(async () => fireEvent.click(button('Cancelar el recorte')));
    // Until it has stopped.
    await tell({ type: 'job', job: job({ pct: 30 }) });
    expect(button('Cancelando…').getAttribute('aria-disabled')).toBe('true');
    expect(posts[1]).toEqual({ path: `/api/jobs/${job().job_id}/cancel`, body: {} });
    await tell({ type: 'job', job: job({ state: 'cancelled' }) });

    const said = 'Recorte cancelado. No se ha creado ninguna versión.';
    expect(await screen.findByText(said)).toBeTruthy();
    expect(button('Aprobar la v3').disabled).toBe(false);
    expect(field('Salida').value).toBe('0:22,000');
    expect(document.activeElement).toBe(screen.getByRole('heading', { level: 1 }));
  });

  it('cancelled when its version was already there does not say that there is none', async () => {
    const { world, tell } = await started();
    await act(async () => fireEvent.click(button('Cancelar el recorte')));
    world.video = trimmed();
    await tell({ type: 'job', job: job({ state: 'cancelled' }) });

    expect(await screen.findByText(/Acaba de llegar la versión 4/)).toBeTruthy();
    expect(screen.getByText('Recorte cancelado.')).toBeTruthy();
    expect(screen.queryByText(/No se ha creado ninguna versión/)).toBeNull();
  });

  it('that could not be cancelled can be cancelled again', async () => {
    let first = true;
    await started({
      post: () => {
        if (first) {
          first = false;
          return ok({ job: job() });
        }
        throw new TypeError('fetch failed');
      },
    });

    await act(async () => fireEvent.click(button('Cancelar el recorte')));

    expect(button('Cancelar el recorte').getAttribute('aria-disabled')).toBe('false');
  });

  it('that fails says why', async () => {
    const { tell } = await started();
    const failure = { code: 'QUALITY_FAILED', message: 'No pasa el control.', hint: 'Otro tramo.' };

    await tell({ type: 'job', job: job({ state: 'failed', failure, exit_code: 3 }) });

    const notice = screen.getByRole('alert');
    expect(notice.textContent).toContain('No se ha podido recortar');
    expect(notice.textContent).toContain('No pasa el control.');
    expect(notice.textContent).toContain('QUALITY_FAILED');
    expect(button('Recortar a 0:22').disabled).toBe(false);
  });

  it('that could not be asked for says so, and when nobody knows', async () => {
    let answer = (): Response | Promise<Response> =>
      Response.json(
        {
          ...JSON.parse(envelope(1)),
          error: { code: 'PANEL_BUSY', message: 'Ocupado', hint: 'Espera' },
        },
        { status: 503 },
      );
    await started({ post: () => answer() });
    expect(screen.getByRole('alert').textContent).toContain('No se ha podido recortar');

    answer = () => Promise.reject(new TypeError('fetch failed'));
    await act(async () => fireEvent.click(button('Recortar a 0:22')));

    expect(screen.getByRole('alert').textContent).toContain('No se sabe si se ha recortado');
  });
});

describe('coming back', () => {
  it('finds the one that runs', async () => {
    await watch({ jobs: [job({ pct: 30 })] });

    expect(await screen.findByText('Recortando el vídeo')).toBeTruthy();
    expect(bar().getByText('30 %')).toBeTruthy();
  });

  it('finds the one that was cut, and does not repeat it by itself', async () => {
    const failure = { code: 'JOB_INTERRUPTED', message: 'x', hint: 'y' };
    const { posts } = await watch({
      jobs: [job({ state: 'interrupted', in_s: '1.000', failure })],
    });

    expect(await screen.findByText('El recorte se quedó a medias')).toBeTruthy();
    expect(screen.getByText(/No se ha creado ninguna versión y la 3 sigue igual/)).toBeTruthy();
    expect(posts).toEqual([]);
    await act(async () => fireEvent.click(button('Recortar otra vez')));
    expect(posts[0]?.body).toEqual({
      ...{ project: 'uno', render: RENDER(3) },
      ...{ in_s: '1.000', out_s: '22.000' },
    });
  });

  it('tells an old failure only in the list', async () => {
    const failure = { code: 'QUALITY_FAILED', message: 'No pasa el control.', hint: '' };
    await watch({ jobs: [job({ state: 'failed', failure })] });

    const list = await screen.findByRole('region', { name: 'Recortes' });
    expect(list.textContent).toContain('No pasa el control.');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('does not say that it was cut when it did leave a version', async () => {
    await watch({ video: trimmed(), jobs: [job({ state: 'interrupted' })] });

    expect(await screen.findByRole('region', { name: 'Recortes' })).toBeTruthy();
    expect(screen.queryByText('El recorte se quedó a medias')).toBeNull();
  });

  it('shows only those of this video', async () => {
    await watch({ jobs: [job({ video_id: `vid_${'2'.repeat(26)}`, pct: 30 })] });

    expect(screen.queryByText('Recortando el vídeo')).toBeNull();
    expect(screen.queryByRole('region', { name: 'Recortes' })).toBeNull();
  });
});
