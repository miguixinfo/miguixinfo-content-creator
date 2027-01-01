// @vitest-environment jsdom
// «Por decidir», approving and rejecting, against a panel made of answers (E10-REQ-03.1 to
// 03.7 and 12 to 12.3). With a real browser and `mcc`, in `tests/e2e/deciding.spec.ts`.
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type {
  PanelEvent,
  Preflight,
  QueueItem,
  Version,
  VideoDetail,
} from '../../src/shared/api.js';
import { createApi, createListen, SILENCE_MS, type Listen } from '../../src/web/api.js';
import { App } from '../../src/web/App.js';
import { impediment, violation } from '../../src/web/obstacles.js';
import { STORAGE_KEY } from '../../src/web/session.js';
import { RETRY_MS } from '../../src/web/useFetch.js';
import { envelope } from '../support/fake.js';

const ID = (n: number) => `vid_${String(n).repeat(26)}`;
const RENDER = (n: number) => `rnd_${String(n).repeat(26)}`;

const version = (number: number, more: Partial<Version> = {}): Version => ({
  render_id: RENDER(number),
  version: number,
  kind: 'final',
  duration_s: 24,
  created_at: null,
  frame_rate: null,
  approved: false,
  latest_final: true,
  parent_render_id: null,
  fingerprint: `a3f9…c2${number}`,
  ...more,
});
const detail = (more: Partial<VideoDetail> = {}): VideoDetail => ({
  video_id: ID(1),
  title: 'Saturno',
  kind: 'generated',
  status: 'review',
  rejection: null,
  versions: [version(3), version(2, { latest_final: false })],
  ...more,
});
const waits = (n: number, project_id: string, title: string): QueueItem => ({
  project_id,
  video_id: ID(n),
  title,
  latest_render: { kind: 'final', version: n, duration_s: 24 },
});
const ok = (data: unknown) => Response.json(JSON.parse(envelope(0, data)));
const fails = (status: number, exit: number, error: object, data: unknown = null) =>
  Response.json(
    { ...JSON.parse(envelope(exit)), data, error: { message: 'Mensaje', hint: 'Pista', ...error } },
    { status, headers: { 'X-MCC-Exit-Code': String(exit) } },
  );

/** What the panel holds; a test changes it as `mcc` would. */
interface World {
  queue: QueueItem[];
  video: VideoDetail;
  preflight: Preflight;
  /** Answers a decision. */
  decide: (path: string, body: Record<string, string>) => Promise<Response> | Response;
}

function open(given: Partial<World> = {}) {
  const world: World = {
    queue: [waits(1, 'uno', 'Saturno'), waits(2, 'dos', 'Costa')],
    video: detail(),
    preflight: {
      ready: false,
      impediments: [{ code: 'publication_not_found', detail: '' }],
      violations: [],
      publication: null,
    },
    decide: () => ok({ changed: true }),
    ...given,
  };
  const decisions: { path: string; body: Record<string, string> }[] = [];
  const request = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    if (init?.method === 'POST') {
      const body = JSON.parse(String(init.body)) as Record<string, string>;
      decisions.push({ path: url.pathname, body });
      return world.decide(url.pathname, body);
    }
    if (url.pathname === '/api/projects') {
      const items = ['uno', 'dos'].map((id) => ({ project_id: id, name: id, status: 'active' }));
      return ok({ items, next_cursor: null });
    }
    if (url.pathname === '/api/project') {
      return ok({ project: { accounts: [`cuenta-${url.searchParams.get('project')}`] } });
    }
    if (url.pathname === '/api/account') {
      const handle = (url.searchParams.get('account') ?? '').replace('cuenta-', 'ejemplo.');
      return ok({ account: { handle } });
    }
    if (url.pathname === '/api/jobs') return ok({ items: [] });
    if (url.pathname === '/api/queue') return ok({ items: world.queue, next_cursor: null });
    if (url.pathname.endsWith('/preflight')) {
      const { preflight } = world;
      return preflight.ready ? ok(preflight) : fails(409, 5, { code: 'X' }, preflight);
    }
    return ok(world.video);
  });
  // The stream: the test says what it tells and when it ends.
  const streams: { tell: (event: PanelEvent) => void; end: (how: 'lost' | 'expired') => void }[] =
    [];
  const listen: Listen = ({ tell }) =>
    new Promise((end) => {
      streams.push({ tell, end });
    });
  const api = createApi(request as unknown as typeof fetch, sessionStorage);
  render(<App entering={Promise.resolve(true)} api={api} listen={listen} />);
  return {
    world,
    decisions,
    request,
    streams,
    tell: (event: PanelEvent) => act(async () => streams.at(-1)?.tell(event)),
  };
}

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name });
const title = () => screen.getByRole('heading', { level: 1 }).textContent;
const CHANGED: PanelEvent = { type: 'changed', videos: [{ project_id: 'uno', video_id: ID(1) }] };

async function watch(given?: Partial<World>) {
  const made = open(given);
  fireEvent.click(await screen.findByRole('button', { name: 'Ver Saturno' }));
  await screen.findByText(/Aprobar la v3|Rechazado|Aprobado para|En revisión|Borrador/);
  return made;
}

beforeEach(() => {
  sessionStorage.setItem(STORAGE_KEY, 'secret');
  window.history.replaceState(null, '');
  vi.stubGlobal('fetch', async () => new Response(null));
  // jsdom has the element but not what opens it.
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.open = true;
  };
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('what waits', () => {
  it('is what opens, by project, with its account and its number in the menu', async () => {
    open();

    expect(await screen.findByText('2 vídeos esperan tu decisión')).toBeTruthy();
    const group = screen.getByRole('region', { name: 'dos' });
    expect(group.textContent).toContain('@ejemplo.dos');
    expect(within(group).getByRole('heading', { level: 3 }).textContent).toBe('Costa');
    expect(group.textContent).toContain('Versión 2 · 0:24');
    expect(group.textContent).not.toContain('Saturno');
    expect(within(screen.getByRole('navigation')).getByText('2')).toBeTruthy();
  });

  it('says when it is a preview, when there is one, and when there is none', async () => {
    const one = waits(1, 'uno', 'Saturno');
    const { world, tell } = open({
      queue: [{ ...one, latest_render: { kind: 'preview', version: 4, duration_s: 9 } }],
    });
    expect(await screen.findByText('1 vídeo espera tu decisión')).toBeTruthy();
    expect(screen.getByText('Versión 4 · 0:09 · Prueba')).toBeTruthy();

    world.queue = [];
    await tell(CHANGED);

    expect(await screen.findByText('No hay nada por decidir')).toBeTruthy();
    fireEvent.click(button('Ver la biblioteca'));
    expect(title()).toBe('Biblioteca');
  });

  it('keeps one of a project that is not in the list', async () => {
    open({ queue: [waits(1, 'nuevo', 'Saturno')] });

    expect((await screen.findByRole('region', { name: 'nuevo' })).textContent).toContain('Saturno');
  });
});

describe('approving', () => {
  it('says what is approved, and approves the version on the screen once', async () => {
    let answer: (response: Response) => void = () => {};
    const { decisions, world } = await watch({
      decide: () => new Promise((done) => (answer = done)),
    });
    fireEvent.click(button('Aprobar la v3'));

    const question = screen.getByRole('dialog', { name: 'Confirmar la aprobación' });
    for (const text of ['uno', '@ejemplo.uno', 'Saturno', 'Versión 3 · 0:24', 'a3f9…c23']) {
      expect(question.textContent).toContain(text);
    }
    const yes = button('Aprobar para @ejemplo.uno');
    fireEvent.click(yes);
    fireEvent.click(yes);
    fireEvent.click(button('Cancelar'));
    world.video = detail({
      status: 'approved',
      versions: [version(3, { approved: true }), version(2, { latest_final: false })],
    });
    await act(async () => answer(ok({ changed: true })));

    expect(decisions).toEqual([
      { path: `/api/videos/${ID(1)}/approve`, body: { project: 'uno', render: RENDER(3) } },
    ]);
    const told = await screen.findByRole('dialog', { name: 'Vídeo aprobado' });
    expect(told.textContent).toContain('mcc video approve, código de salida 0');
    expect(await screen.findByText('Versión 3, huella a3f9…c23.')).toBeTruthy();
    expect(screen.queryByText(/ha cambiado mientras/)).toBeNull();
    expect(screen.queryByText(/No se ha aprobado nada/)).toBeNull();
  });

  it('does nothing when it is cancelled', async () => {
    const { decisions } = await watch();
    fireEvent.click(button('Aprobar la v3'));
    fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByText('No se ha aprobado nada. El vídeo sigue en revisión.')).toBeTruthy();
    expect(decisions).toEqual([]);

    fireEvent.click(button('Aprobar la v3'));
    expect(screen.queryByText(/No se ha aprobado nada/)).toBeNull();
  });

  it('is only for the last final version', async () => {
    const { decisions } = await watch();
    fireEvent.click(within(screen.getByRole('region', { name: 'Versiones' })).getByText('v2'));

    expect(button('Aprobar la v2').disabled).toBe(true);
    expect(screen.getByText('Solo se puede aprobar la última versión final.')).toBeTruthy();
    expect(decisions).toEqual([]);
  });

  it('shows the order that failed, its exit code and its message', async () => {
    await watch({
      decide: () => fails(409, 5, { code: 'RENDER_SUPERSEDED', message: 'No es el vigente.' }),
    });
    fireEvent.click(button('Aprobar la v3'));
    fireEvent.click(button('Aprobar para @ejemplo.uno'));

    const notice = await screen.findByRole('alert');
    for (const text of [
      'No se ha podido aprobar',
      'Orden: mcc video approve',
      'No es el vigente.',
      'RENDER_SUPERSEDED',
      'Código de salida: 5',
    ]) {
      expect(notice.textContent).toContain(text);
    }
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('does not say that it failed when nobody knows', async () => {
    const { world, tell } = await watch({
      decide: () => {
        throw new TypeError('network');
      },
    });
    fireEvent.click(button('Aprobar la v3'));
    fireEvent.click(button('Aprobar para @ejemplo.uno'));

    const notice = await screen.findByRole('alert');
    expect(within(notice).getByRole('heading').textContent).toBe('No se sabe si se ha aprobado');
    expect(screen.queryByText(/No se ha podido aprobar/)).toBeNull();

    // It was saved: once that is seen, nothing else is said of the order.
    world.video = detail({ status: 'approved', versions: [version(3, { approved: true })] });
    await tell(CHANGED);
    fireEvent.click(await screen.findByRole('button', { name: 'Ver cómo está' }));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText('Aprobado para @ejemplo.uno')).toBeTruthy();
  });
});

describe('approving what is not seen', () => {
  it('is not done with a version that does not play, until it does', async () => {
    await watch();
    const player = () => document.querySelector('video') as HTMLVideoElement;
    fireEvent.error(player());

    expect(button('Aprobar la v3').disabled).toBe(true);
    expect(screen.getByText('No se puede aprobar una versión que no has podido ver.')).toBeTruthy();
    expect(button('Rechazar').disabled).toBe(false);

    fireEvent.click(await screen.findByRole('button', { name: 'Volver a intentar' }));
    fireEvent.loadedMetadata(player());
    expect(button('Aprobar la v3').disabled).toBe(false);
  });

  it('closes the question when the file fails after it', async () => {
    const { decisions } = await watch();
    fireEvent.click(button('Aprobar la v3'));
    fireEvent.error(document.querySelector('video') as HTMLVideoElement);

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(decisions).toEqual([]);

    // That another one plays says nothing of this one.
    const versions = within(screen.getByRole('region', { name: 'Versiones' }));
    fireEvent.click(versions.getByText('v2'));
    fireEvent.loadedMetadata(document.querySelector('video') as HTMLVideoElement);
    fireEvent.click(versions.getByText('v3'));
    expect(button('Aprobar la v3').disabled).toBe(true);
  });

  it('waits while the accounts are being read again', async () => {
    const { request, tell } = await watch();
    const answer = request.getMockImplementation();
    request.mockImplementation((input, init) =>
      String(input).startsWith('/api/projects')
        ? new Promise(() => {})
        : (answer?.(input, init) as Promise<Response>),
    );
    await tell({ type: 'ready' });

    expect(button('Aprobar la v3').getAttribute('aria-disabled')).toBe('true');
  });

  it('waits while the video is being read again', async () => {
    const { request, tell, decisions } = await watch();
    fireEvent.click(button('Rechazar'));
    fireEvent.change(screen.getByLabelText('Motivo'), { target: { value: 'Largo' } });
    request.mockImplementation(() => new Promise(() => {}));
    await tell(CHANGED);
    fireEvent.click(button('Rechazar la v3'));

    expect(button('Rechazar la v3').getAttribute('aria-disabled')).toBe('true');
    expect(decisions).toEqual([]);
  });

  it('is not done when the panel does not see the changes', async () => {
    const { tell } = await watch();
    await tell({ type: 'blind', code: 'WRITE_LOCKED' });

    expect([button('Aprobar la v3').disabled, button('Rechazar').disabled]).toEqual([true, true]);
  });

  it('says why there is nothing to press when its project is not known', async () => {
    open({ queue: [waits(1, 'nuevo', 'Saturno')] });
    fireEvent.click(await screen.findByRole('button', { name: 'Ver Saturno' }));

    expect(await screen.findByText('No se sabe para qué cuenta es este vídeo.')).toBeTruthy();
  });
});

describe('leaving during an order', () => {
  it.each([
    [() => fails(409, 5, { code: 'RENDER_SUPERSEDED' }), 'Orden: mcc video approve, de «Saturno»'],
    [() => ok({ changed: true }), 'Aprobado para @ejemplo.uno.'],
  ])('still says how it ended', async (answer, text) => {
    let end: () => void = () => {};
    await watch({ decide: () => new Promise((done) => (end = () => done(answer()))) });
    fireEvent.click(button('Aprobar la v3'));
    fireEvent.click(button('Aprobar para @ejemplo.uno'));
    await act(async () => {
      window.history.replaceState(null, '');
      window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
    });
    expect(screen.queryByRole('dialog')).toBeNull();
    await act(async () => end());

    expect(screen.getByText(text)).toBeTruthy();
  });
});

describe('rejecting', () => {
  it('asks for a reason, and returns to what waits', async () => {
    const { decisions, world } = await watch();
    fireEvent.click(button('Rechazar'));
    fireEvent.click(button('Rechazar la v3'));
    expect(screen.getByText('Escribe el motivo, aunque sea corto.')).toBeTruthy();
    expect(decisions).toEqual([]);

    fireEvent.change(screen.getByLabelText('Motivo'), { target: { value: 'Muy largo' } });
    world.queue = [waits(2, 'dos', 'Costa')];
    world.video = detail({ status: 'rejected', rejection: 'Muy largo' });
    fireEvent.click(button('Rechazar la v3'));

    expect(await screen.findByText('1 vídeo espera tu decisión')).toBeTruthy();
    expect(
      screen.getByText(/^Rechazado\. No se publicará en @ejemplo\.uno\./).textContent,
    ).toContain('mcc video reject, código de salida 0');
    expect(decisions).toEqual([
      { path: `/api/videos/${ID(1)}/reject`, body: { project: 'uno', reason: 'Muy largo' } },
    ]);
  });

  it('keeps what was written when the order fails', async () => {
    await watch({ decide: () => fails(400, 2, { code: 'USAGE_ERROR' }) });
    fireEvent.click(button('Rechazar'));
    fireEvent.change(screen.getByLabelText('Motivo'), { target: { value: 'Con una clave' } });
    fireEvent.click(button('Rechazar la v3'));
    await screen.findByText('No se ha podido rechazar');
    // What there is is read again before another order.
    await vi.waitFor(() => expect(button('Rechazar').getAttribute('aria-disabled')).toBe('false'));
    fireEvent.click(button('Rechazar'));

    expect(screen.getByLabelText<HTMLTextAreaElement>('Motivo').value).toBe('Con una clave');
  });
});

describe('a video that is not in review', () => {
  it.each([
    [detail({ status: 'rejected', rejection: 'Sin hilo' }), 'Motivo: Sin hilo'],
    [detail({ status: 'idea' }), 'El agente aún no lo ha terminado.'],
    [
      detail({ versions: [version(3, { kind: 'preview', latest_final: false })] }),
      'Todavía no hay ninguna versión final que aprobar.',
    ],
  ])('has a note in the place of the buttons', async (video, text) => {
    await watch({ video });

    expect(screen.getByText(text)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Aprobar|Rechazar/ })).toBeNull();
  });
});

describe('a change made outside', () => {
  it('stops the decision until Miguel sees the new version', async () => {
    const { world, tell, decisions } = await watch();
    fireEvent.click(button('Aprobar la v3'));
    world.video = detail({
      versions: [version(4), version(3, { latest_final: false })],
    });
    await tell(CHANGED);

    expect(await screen.findByText('Este vídeo ha cambiado mientras lo mirabas')).toBeTruthy();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect([button('Aprobar la v3').disabled, button('Rechazar').disabled]).toEqual([true, true]);

    fireEvent.click(button('Ver la versión 4'));

    expect(button('Aprobar la v4').disabled).toBe(false);
    // It does not come back by itself, now about a version that he has not seen.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText(/ha cambiado mientras/)).toBeNull();
    expect(decisions).toEqual([]);
  });

  it('of state alone is said too', async () => {
    const { world, tell } = await watch();
    world.video = detail({ status: 'rejected', rejection: 'x' });
    await tell(CHANGED);

    expect(await screen.findByText(/Ahora está así: Rechazado\./)).toBeTruthy();
    fireEvent.click(button('Ver cómo está'));
    expect(screen.getByText('Motivo: x')).toBeTruthy();
  });

  it('that does not touch what is decided goes in without a word', async () => {
    const { world, tell } = await watch();
    world.video = detail({ title: 'Saturno flota' });
    await tell(CHANGED);

    expect(await screen.findByRole('heading', { level: 1, name: 'Saturno flota' })).toBeTruthy();
    expect(button('Aprobar la v3').disabled).toBe(false);
  });

  it('of another video asks nothing of this one', async () => {
    const { request, tell } = await watch();
    const shown = () =>
      request.mock.calls.filter(([path]) => String(path).startsWith(`/api/videos/${ID(1)}?`));
    const before = shown().length;
    await tell({ type: 'changed', videos: [{ project_id: 'dos', video_id: ID(2) }] });

    expect(shown()).toHaveLength(before);
  });
});

describe('the connection', () => {
  it('that is lost is said, stops deciding and catches up when it returns', async () => {
    const { streams, world } = await watch();
    vi.useFakeTimers();
    await act(async () => streams.at(-1)?.end('lost'));

    expect(screen.getByText('El panel no responde')).toBeTruthy();
    expect(button('Aprobar la v3').disabled).toBe(true);

    world.video = detail({ title: 'Saturno flota' });
    await act(async () => vi.advanceTimersByTimeAsync(RETRY_MS));
    expect(streams).toHaveLength(2);
    // It answers, but it has not looked yet.
    expect(button('Aprobar la v3').disabled).toBe(true);
    await act(async () => streams.at(-1)?.tell({ type: 'ready' }));

    expect(screen.queryByText('El panel no responde')).toBeNull();
    expect(title()).toBe('Saturno flota');
    expect(button('Aprobar la v3').disabled).toBe(false);
  });

  it('says that mcc does not see the changes, until it does', async () => {
    const { tell } = open();
    await screen.findByText('2 vídeos esperan tu decisión');
    await tell({ type: 'blind', code: 'WRITE_LOCKED' });
    expect(screen.getByText('El panel no ve los cambios')).toBeTruthy();
    expect(screen.getByText('WRITE_LOCKED')).toBeTruthy();

    await tell({ type: 'ready' });
    expect(screen.queryByText('El panel no ve los cambios')).toBeNull();
  });

  it('ends with the session', async () => {
    const { streams } = open();
    await screen.findByText('2 vídeos esperan tu decisión');
    await act(async () => streams.at(-1)?.end('expired'));

    expect(screen.getByText('La sesión ha caducado')).toBeTruthy();
  });
});

describe('what is left to publish', () => {
  it('is every impediment, each with who can solve it', async () => {
    await watch({
      preflight: {
        ready: false,
        impediments: [
          { code: 'account_disabled', detail: 'de owner en pc' },
          { code: 'not_scheduled', detail: 'está en draft' },
          { code: 'not_scheduled', detail: 'otra vez' },
          { code: 'something_new', detail: 'algo que mcc dice' },
          { code: 'new_one', detail: '' },
          { code: 'new_two', detail: '' },
        ],
        violations: [{ rule: 'duration', limit: 'de 3 a 90 s', measured: '95 s' }],
        publication: { status: 'draft', scheduled_at: null },
      },
    });

    const section = await screen.findByRole('region', {
      name: 'Lo que falta para publicar en @ejemplo.uno',
    });
    expect(
      within(section)
        .getAllByRole('listitem')
        .map((one) => one.textContent),
    ).toEqual([
      'La cuenta está apagada. Lo resuelve: tú',
      'No tiene fecha. Lo resuelve: el agente',
      'algo que mcc dice Código para el agente: something_new',
      'mcc no dice más. Código para el agente: new_one',
      'mcc no dice más. Código para el agente: new_two',
      'La red no admite esa duración. Límite: de 3 a 90 s. Tiene: 95 s.Lo resuelve: el agente',
    ]);
  });

  it('is nothing without a publication', async () => {
    await watch();

    expect(screen.queryByText(/Lo que falta para publicar/)).toBeNull();
  });

  it('takes no code for one of the page by its name alone', () => {
    expect(impediment({ code: 'constructor', detail: '' }).who).toBeNull();
    expect(violation({ rule: 'toString', limit: '1', measured: '2' }).text).toBe(
      'No cumple un límite de la red.',
    );
  });
});

describe('the stream', () => {
  const heard = () => ({ signal: new AbortController().signal, tell: vi.fn() });

  it('is read as it comes, cut anywhere', async () => {
    const pieces = [
      ':\n\nda',
      'ta: {"type":"rea',
      'dy"}\n',
      '\n:\n\ndata: {"type":"blind","code":"ñ"}\n\n',
    ];
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        pieces.forEach((piece) => controller.enqueue(new TextEncoder().encode(piece)));
        controller.close();
      },
    });
    const page = heard();

    const end = await createListen(async () => new Response(body), sessionStorage)(page);

    expect(end).toBe('lost');
    expect(page.tell.mock.calls).toEqual([[{ type: 'ready' }], [{ type: 'blind', code: 'ñ' }]]);
  });

  it('that says nothing for too long is lost', async () => {
    vi.useFakeTimers();
    const silent = vi.fn(
      (_: unknown, init?: RequestInit) =>
        new Promise<Response>((_done, fail) =>
          init?.signal?.addEventListener('abort', () => fail(new Error('aborted'))),
        ),
    );
    const end = createListen(silent as unknown as typeof fetch, sessionStorage)(heard());
    await vi.advanceTimersByTimeAsync(SILENCE_MS);

    expect(await end).toBe('lost');
  });

  it('ends with the session', async () => {
    const refused = async () => new Response('{}', { status: 401 });

    expect(await createListen(refused, sessionStorage)(heard())).toBe('expired');
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
    expect(await createListen(refused, sessionStorage)(heard())).toBe('expired');
  });
});

// Every code that `mcc` can give has its words here.
describe('the table of impediments', () => {
  it('knows the ones of mcc', async () => {
    const { readFileSync } = await import('node:fs');
    const { dirname, join } = await import('node:path');
    const { fileURLToPath } = await import('node:url');
    const root = join(dirname(fileURLToPath(import.meta.url)), '../../../src/mcc');
    const read = (path: string) => readFileSync(join(root, path), 'utf8');
    const permission = read('workspace/domain/send_permission.py');
    const members = permission.slice(
      permission.indexOf('(StrEnum)'),
      permission.indexOf('@dataclass'),
    );
    const codes = [
      ...members.matchAll(/^ {4}[A-Z_]+ = "([a-z_]+)"$/gm),
      ...read('publishing/application/preflight.py').matchAll(
        /^_?[A-Z]+(?:_[A-Z]+)*(?:: Final)? = "([a-z_]+)"$/gm,
      ),
    ].map(([, code]) => code ?? '');

    expect(codes.length).toBeGreaterThan(35);
    const unknown = codes.filter((code) => impediment({ code, detail: '' }).who === null);
    // Without a publication the section is not there.
    expect(unknown).toEqual(['publication_not_found']);
  });
});
