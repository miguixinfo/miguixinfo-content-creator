// @vitest-environment jsdom
// The library against a panel made of answers: what each one puts in front of Miguel. The
// answers to a failing `mcc` are those of the real launcher with a fake `mcc`.
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { createMccRunner, type MccOptions } from '../../src/server/mcc.js';
import { refusal, type Answer } from '../../src/server/errors.js';
import { EXIT_CODE_HEADER, SESSION_HEADER, type VideoItem } from '../../src/shared/api.js';
import { createApi } from '../../src/web/api.js';
import { App } from '../../src/web/App.js';
import { together } from '../../src/web/projects.js';
import { STORAGE_KEY } from '../../src/web/session.js';
import { RETRY_MS } from '../../src/web/useFetch.js';
import { facts, length } from '../../src/web/video.js';
import { envelope, fakeMcc } from '../support/fake.js';

function video(number: number, more: Partial<VideoItem> = {}): VideoItem {
  return {
    video_id: `vid_${number}`,
    project_id: 'uno',
    title: `Vídeo ${number}`,
    kind: 'generated',
    status: 'idea',
    latest_render: null,
    accounts: [],
    ...more,
  };
}

function ok(data: unknown, warnings: { code: string; message: string }[] = []): Response {
  return Response.json({ ...JSON.parse(envelope(0, data)), warnings });
}

function answered(answer: Answer): Response {
  const headers = new Headers();
  if (answer.exitCode !== null) headers.set(EXIT_CODE_HEADER, String(answer.exitCode));
  return new Response(answer.body, { status: answer.status, headers });
}

interface Panel {
  /** The videos of each project. */
  videos?: Record<string, VideoItem[]>;
  accounts?: Record<string, string[]>;
  warnings?: { code: string; message: string }[];
  paused?: string[];
  /** Answers instead of the panel, if it gives one. */
  instead?: (url: URL) => Promise<Response | null> | Response | null;
}

const PAGE = 50;

function panel({
  videos = { uno: [] },
  accounts = {},
  warnings = [],
  paused = [],
  instead,
}: Panel) {
  const asked: string[] = [];
  const request = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    asked.push(`${url.pathname}${url.search}`);
    expect(new Headers(init?.headers).get(SESSION_HEADER)).toBe('secret');
    const other = await instead?.(url);
    if (other) return other;
    if (url.pathname === '/api/projects') {
      const items = Object.keys(videos).map((id) => ({
        project_id: id,
        name: id,
        kind: 'generated',
        status: paused.includes(id) ? 'paused' : 'active',
      }));
      return ok({ items, next_cursor: null });
    }
    const project = url.searchParams.get('project') ?? '';
    if (url.pathname === '/api/project') {
      return ok({ project: { accounts: accounts[project] ?? [] } });
    }
    if (url.pathname === '/api/account') {
      const id = url.searchParams.get('account') ?? '';
      return ok({ account: { handle: id.replace('cuenta-', 'ejemplo.') } });
    }
    const all = videos[project] ?? [];
    const from = Number(url.searchParams.get('cursor') ?? 0);
    const next = from + PAGE < all.length ? String(from + PAGE) : null;
    return ok({ items: all.slice(from, from + PAGE), next_cursor: next }, warnings);
  });
  return { request: request as unknown as typeof fetch, asked };
}

function open(given: Panel = {}) {
  const made = panel(given);
  const api = createApi(made.request, sessionStorage);
  render(<App entering={Promise.resolve(true)} api={api} />);
  return made;
}

const cards = () => within(screen.getByRole('list', { name: 'Vídeos' })).getAllByRole('listitem');
const filter = () => screen.getByLabelText<HTMLSelectElement>('Estado');
const options = () => [...filter().options].map((option) => option.textContent);

beforeEach(() => sessionStorage.setItem(STORAGE_KEY, 'secret'));
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.useRealTimers();
});

const STATUSES = [
  ['idea', 'Borrador'],
  ['script', 'Borrador'],
  ['production', 'Cambiándose'],
  ['render', 'Cambiándose'],
  ['review', 'En revisión'],
  ['approved', 'Aprobado'],
  ['rejected', 'Rechazado'],
  ['archived', 'Archivado'],
] as const;

describe('a video', () => {
  it.each(STATUSES)('in %s is «%s»', async (status, word) => {
    open({ videos: { uno: [video(1, { status })] } });

    const card = await screen.findByRole('listitem');
    expect(within(card).getByText(word)).toBeTruthy();
    expect(options()).toEqual(['Todos (1)', `${word} (1)`]);
  });

  it('shows its title, type, state, last version and length', async () => {
    const latest_render = {
      render_id: 'rnd',
      kind: 'final',
      version: 3,
      duration_s: 24.2,
    } as const;
    open({
      videos: {
        uno: [video(1, { status: 'review', latest_render }), video(2, { kind: 'footage' })],
      },
    });

    await screen.findByRole('list', { name: 'Vídeos' });
    const [first, second] = cards();
    expect(first?.textContent).toBe('Vídeo 1En revisiónGenerado · Versión 3 · 0:24');
    expect(second?.textContent).toBe('Vídeo 2BorradorMaterial real · Sin versión todavía');
    // There is no screen to open yet, so nothing of a card can be pressed.
    expect(within(first as HTMLElement).queryByRole('button')).toBeNull();
  });

  it('writes a length as minutes and seconds', () => {
    expect([length(0), length(9.4), length(61), length(600)]).toEqual([
      '0:00',
      '0:09',
      '1:01',
      '10:00',
    ]);
    expect(facts(video(1))).toBe('Generado · Sin versión todavía');
  });

  it('shows a hostile title as text, without markup or links', async () => {
    const hostile = '<img src=x onerror="window.pwned=1">';
    const link = 'Mira https://otra.example/x <a href="https://otra.example">aquí</a>';
    open({ videos: { uno: [video(1, { title: hostile }), video(2, { title: link })] } });

    expect(await screen.findByText(hostile)).toBeTruthy();
    expect(screen.getByText(link)).toBeTruthy();
    expect(document.querySelectorAll('img, a')).toHaveLength(0);
  });
});

describe('where Miguel is', () => {
  const two = {
    videos: { uno: [video(1)], dos: [video(2, { project_id: 'dos', title: 'Otro' })] },
    accounts: { uno: ['cuenta-uno'], dos: ['cuenta-dos', 'cuenta-uno'] },
    paused: ['dos'],
  };

  it('names the project and its accounts, and shows only its videos', async () => {
    open(two);
    await screen.findByText('Vídeo 1');
    const band = screen.getByRole('banner');

    expect(band.textContent).toBe('Auno@ejemplo.uno');
    // The colour goes with the account: the first one of the first project has the first.
    expect(band.className).toBe('band pa');

    fireEvent.click(screen.getByRole('button', { name: /dos/ }));

    expect(await screen.findByText('Otro')).toBeTruthy();
    expect(screen.queryByText('Vídeo 1')).toBeNull();
    expect(band.textContent).toBe('Bdos@ejemplo.dos y @ejemplo.unoEn pausa');
    expect(band.className).toBe('band pb');
    expect(screen.getByRole('button', { name: /dos/ }).getAttribute('aria-pressed')).toBe('true');
  });

  it('says that a project has no accounts', async () => {
    open();

    await screen.findByText('Este proyecto todavía no tiene vídeos');
    expect(screen.getByRole('banner').textContent).toBe('AunoSin cuentas');
    expect(screen.getByRole('banner').className).toBe('band pn');
  });

  it('joins several names', () => {
    expect(together(['@a', '@b', '@c'])).toBe('@a, @b y @c');
  });

  it('offers only the library in the menu', async () => {
    open();
    await screen.findByText('Este proyecto todavía no tiene vídeos');

    const buttons = within(screen.getByRole('navigation')).getAllByRole('button');
    expect(buttons.map((button) => [button.textContent, button.matches(':disabled')])).toEqual([
      ['Por decidirNo disponible aún', true],
      ['Biblioteca', false],
      ['ConversaciónNo disponible aún', true],
    ]);
  });
});

describe('the list', () => {
  const sixty = Array.from({ length: 60 }, (_, index) =>
    video(index + 1, { status: index < 55 ? 'idea' : 'review' }),
  );

  it('says that a project without videos has none', async () => {
    open();

    expect(await screen.findByText('Este proyecto todavía no tiene vídeos')).toBeTruthy();
    expect(screen.getByText(/Pídele uno al agente en la conversación/)).toBeTruthy();
    expect(screen.queryByLabelText('Estado')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Cargar más' })).toBeNull();
  });

  it('says that there is no project', async () => {
    open({ videos: {} });

    expect(await screen.findByText('Todavía no hay ningún proyecto.')).toBeTruthy();
  });

  it('shows 50 of 60 videos and loads the rest when asked', async () => {
    const { asked } = open({
      videos: { uno: sixty },
      warnings: [{ code: 'MANIFEST_INVALID', message: 'Un vídeo está roto.' }],
    });

    await screen.findByRole('list', { name: 'Vídeos' });
    expect(cards()).toHaveLength(50);
    // No numbers while some videos are still to come.
    expect(options()[0]).toBe('Todos');

    fireEvent.click(screen.getByRole('button', { name: 'Cargar más' }));

    expect(await screen.findByText('Vídeo 60')).toBeTruthy();
    expect(cards()).toHaveLength(60);
    expect(screen.queryByRole('button', { name: 'Cargar más' })).toBeNull();
    expect(options()).toEqual(['Todos (60)', 'Borrador (55)', 'En revisión (5)']);
    expect(asked.filter((path) => path.startsWith('/api/videos'))).toEqual([
      '/api/videos?project=uno',
      '/api/videos?project=uno&cursor=50',
    ]);
    // The same warning of two pages is said once.
    expect(screen.getAllByText('Un vídeo está roto.')).toHaveLength(1);
  });

  it('asks again for the next ones if they could not be read', async () => {
    let failing = true;
    open({
      videos: { uno: sixty },
      instead: (url) =>
        failing && url.searchParams.has('cursor') ? answered(refusal('MCC_TIMEOUT')) : null,
    });
    await screen.findByRole('list', { name: 'Vídeos' });
    fireEvent.click(screen.getByRole('button', { name: 'Cargar más' }));
    await screen.findByRole('alert');
    expect(cards()).toHaveLength(50);
    failing = false;

    fireEvent.click(screen.getByRole('button', { name: 'Cargar más' }));

    expect(await screen.findByText('Vídeo 60')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('filters every video of the project, also those not loaded yet', async () => {
    open({ videos: { uno: sixty } });
    await screen.findByRole('list', { name: 'Vídeos' });

    fireEvent.change(filter(), { target: { value: 'review' } });

    expect(await screen.findByText('Vídeo 60')).toBeTruthy();
    expect(cards()).toHaveLength(5);
    expect(screen.queryByRole('button', { name: 'Cargar más' })).toBeNull();

    fireEvent.change(filter(), { target: { value: 'all' } });
    expect(cards()).toHaveLength(60);
  });

  it('says that no video is in the state that is filtered', async () => {
    open({ videos: { uno: sixty } });
    await screen.findByRole('list', { name: 'Vídeos' });

    fireEvent.change(filter(), { target: { value: 'approved' } });

    expect(await screen.findByText('No hay vídeos en ese estado.')).toBeTruthy();
    expect(filter().value).toBe('approved');
    expect(options()).toContain('Aprobado (0)');
  });

  it('shows the warnings of mcc', async () => {
    open({
      videos: { uno: [video(1)] },
      warnings: [{ code: 'MANIFEST_INVALID', message: 'No se puede leer `video.json`.' }],
    });

    expect(await screen.findByText('No se puede leer `video.json`.')).toBeTruthy();
    expect(screen.getByText('MANIFEST_INVALID')).toBeTruthy();
    expect(cards()).toHaveLength(1);
  });
});

describe('when mcc fails', () => {
  const fakes: ReturnType<typeof fakeMcc>[] = [];
  afterEach(() => fakes.splice(0).forEach((fake) => fake.remove()));

  /** A panel whose `video list` is run by a fake `mcc`. */
  function failing(plan: Parameters<typeof fakeMcc>[0], options: Partial<MccOptions> = {}) {
    const fake = fakeMcc(plan);
    fakes.push(fake);
    const run = createMccRunner({ command: fake.command, env: {}, cwd: '/', ...options });
    const instead = async (url: URL) =>
      url.pathname === '/api/videos' ? answered(await run(['video', 'list'])) : null;
    return { fake, ...open({ instead }) };
  }

  const alert = () => screen.findByRole('alert', {}, { timeout: 10_000 });

  it.each([1, 2, 3, 4, 5, 6, 7, 8, 9])(
    'with exit code %i shows message, hint, code and exit code',
    async (exit) => {
      failing({ exit });

      const notice = await alert();
      expect(notice.textContent).toBe(
        'No se ha podido leer la bibliotecaMensajePistaCódigo para el agente: SOME_CODE' +
          `Código de salida: ${exit}Volver a intentar`,
      );
      expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Biblioteca');
    },
  );

  it.each([
    ['does not answer', { hang: true }, 'MCC_TIMEOUT', null],
    [
      'gives what is not JSON',
      { stdout: 'Traceback (most recent call last)' },
      'MCC_BAD_OUTPUT',
      '0',
    ],
  ] as const)('and %s, the page says so', async (_, plan, code, exit) => {
    failing(plan, { timeoutMs: 300 });

    const notice = await alert();
    expect(within(notice).getByText(code)).toBeTruthy();
    expect(within(notice).queryByText('Código de salida:', { exact: false }) === null).toBe(
      exit === null,
    );
    expect(document.body.textContent).not.toContain('Traceback');
  });

  it('asks again when told to, and the notice goes with the answer', async () => {
    const { fake } = failing({ exit: 7 });
    await alert();
    fake.plan({ stdout: envelope(0, { items: [video(1)], next_cursor: null }) });

    fireEvent.click(screen.getByRole('button', { name: 'Volver a intentar' }));

    expect(await screen.findByText('Vídeo 1', {}, { timeout: 10_000 })).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it.each([
    ['the list of projects', '/api/projects', 'No se ha podido leer la biblioteca'],
    ['the project', '/api/project', 'No se han podido leer las cuentas'],
    ['the account', '/api/account', 'No se han podido leer las cuentas'],
  ])('to read %s, the page says so', async (_, path, title) => {
    open({
      accounts: { uno: ['cuenta-uno'] },
      instead: (url) => (url.pathname === path ? answered(refusal('MCC_UNAVAILABLE')) : null),
    });

    const notice = await screen.findByRole('alert');
    expect(within(notice).getByRole('heading').textContent).toBe(title);
    expect(within(notice).getByText('MCC_UNAVAILABLE')).toBeTruthy();
  });
});

describe('when the panel fails', () => {
  it.each([
    ['is not JSON', () => new Response('<html>')],
    ['is not an envelope', () => Response.json({ hello: 'world' })],
    ['is null', () => Response.json(null)],
  ])('says so if the answer %s', async (_, reply) => {
    open({ instead: reply });

    expect((await screen.findByRole('alert')).textContent).toContain('PANEL_FAILED');
  });

  it('keeps trying while the panel does not answer', async () => {
    vi.useFakeTimers();
    let down = true;
    open({
      instead: () => (down ? Promise.reject(new TypeError('fetch failed')) : null),
    });
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByRole('alert').textContent).toContain('El panel no responde');
    expect(screen.getByText('CONNECTION_LOST')).toBeTruthy();

    // It stays in sight while it asks again.
    await act(() => vi.advanceTimersByTimeAsync(RETRY_MS));
    expect(screen.getByRole('alert')).toBeTruthy();
    down = false;
    await act(() => vi.advanceTimersByTimeAsync(RETRY_MS));

    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText('Este proyecto todavía no tiene vídeos')).toBeTruthy();
  });

  it('tries at once when asked', async () => {
    let down = true;
    open({ instead: () => (down ? Promise.reject(new TypeError('fetch failed')) : null) });
    await screen.findByRole('alert');
    down = false;

    fireEvent.click(screen.getByRole('button', { name: 'Probar ahora' }));

    expect(await screen.findByText('Este proyecto todavía no tiene vídeos')).toBeTruthy();
  });

  it.each(['/api/projects', '/api/project', '/api/videos'])(
    'shows that the session has expired if %s says so',
    async (path) => {
      open({
        instead: (url) => (url.pathname === path ? answered(refusal('SESSION_EXPIRED')) : null),
      });

      expect(await screen.findByText('La sesión ha caducado')).toBeTruthy();
      expect(screen.getByText(/abre otra vez el icono del panel/)).toBeTruthy();
      expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
      expect(screen.queryByRole('navigation')).toBeNull();
    },
  );

  it('shows that there is no session without asking anything', async () => {
    sessionStorage.clear();
    const { asked } = open();

    expect(await screen.findByText('La sesión ha caducado')).toBeTruthy();
    expect(asked).toEqual([]);
  });
});
