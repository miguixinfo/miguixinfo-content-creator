// «Por decidir» in a real browser, against the built panel and the real `mcc`: approving,
// rejecting and what changes meanwhile (E10-REQ-03.1 to 03.7, 12 to 12.3 and INV-13).
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { AxeBuilder } from '@axe-core/playwright';
import { expect, test as base, type Page } from '@playwright/test';

import { runPanel, type Running } from './panel.js';
import { fingerprints, ROOT, type Store } from './store.js';

const SHOTS = process.env.MCC_E2E_SHOTS;
const MCC = join(ROOT, '.venv/bin/mcc');
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1280, height: 800 };
const ONE = 'proyecto-a';
const TWO = 'proyecto-b';

interface Made {
  id: string;
  title: string;
  project: string;
  manifest: string;
}

let folder: string;
let store: Store;
let clip: Buffer;
let digit = 0;
const made: Record<string, Made> = {};

const mcc = <Data>(...args: string[]): Data => {
  const output = execFileSync(MCC, args, { env: store.env, encoding: 'utf8', cwd: folder });
  return (JSON.parse(output) as { data: Data }).data;
};
const read = (video: Made) =>
  JSON.parse(readFileSync(video.manifest, 'utf8')) as Record<string, unknown> & {
    renders: { render_id: string; version: number }[];
  };

/** Another final version, as a render would leave it. The state is written by hand. */
function addRender(video: Made): string {
  const before = read(video);
  const version = before.renders.length + 1;
  digit += 1;
  const render_id = `rnd_${String(digit).padStart(26, '0')}`;
  const path = `renders/v00${version}.mp4`;
  // A few bytes after the end: no two versions are the same file.
  const bytes = Buffer.concat([clip, Buffer.from(render_id)]);
  writeFileSync(join(video.manifest, '..', path), bytes);
  const sha256 = createHash('sha256').update(bytes).digest('hex');
  const render = { render_id, version, kind: 'final', path, sha256, duration_s: 2 };
  const revision = Number(before['revision']) + 1;
  const now = { ...before, status: 'review', revision, renders: [...before.renders, render] };
  writeFileSync(video.manifest, JSON.stringify(now));
  return render_id;
}

function addVideo(project: string, slug: string, title: string) {
  const { video } = mcc<{ video: { id: string } }>(
    ...['video', 'create', slug, '--project', project, '--date', '20261224', '--title', title],
  );
  const home = join(store.content, 'projects', project, `videos/20261224-${slug}`);
  mkdirSync(join(home, 'renders'), { recursive: true });
  made[slug] = { id: video.id, title, project, manifest: join(home, 'video.json') };
  addRender(made[slug]);
}

const of = (slug: string) => made[slug] as Made;

base.beforeAll(() => {
  base.setTimeout(120_000);
  folder = mkdtempSync(join(tmpdir(), 'panel-e2e-'));
  const content = join(folder, 'store');
  const env = {
    PATH: process.env.PATH,
    HOME: join(folder, 'home'),
    MCC_CONTENT_ROOT: content,
    MCC_STATE_DIR: join(folder, 'state'),
  };
  store = { env, content };
  mkdirSync(env.HOME, { recursive: true });
  mkdirSync(content);
  const drawn = join(folder, 'clip.mp4');
  execFileSync('ffmpeg', [
    ...['-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=270x480:rate=30', '-t', '2'],
    ...['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', drawn],
  ]);
  clip = readFileSync(drawn);
  for (const [project, account] of [
    [ONE, 'uno'],
    [TWO, 'dos'],
  ] as const) {
    mcc('project', 'create', project, '--kind', 'generated');
    mcc(
      ...['account', 'create', `cuenta-${account}`, '--platform', 'instagram'],
      ...['--handle', `ejemplo.${account}`, '--timezone', 'Europe/Madrid'],
      ...['--credential-ref', 'EXAMPLE_REF'],
    );
    mcc('project', 'add-account', project, `cuenta-${account}`, '--actor', 'owner');
  }
  addVideo(ONE, 'saturno', 'Si Saturno cayera al mar, flotaría');
  addVideo(ONE, 'venus', 'En Venus, un día dura más que un año');
  addVideo(ONE, 'cometa', 'Qué hay dentro de un cometa');
  addVideo(TWO, 'costa', 'La costa en un minuto');
  addVideo(TWO, 'mirador', 'Tres miradores sin gente');
});

base.afterAll(() => rmSync(folder, { recursive: true, force: true }));

const test = base.extend<{ panel: Running; problems: string[] }>({
  panel: async ({ browserName }, use) => {
    expect(browserName).toBe('chromium');
    const panel = await runPanel(store, folder);
    await use(panel);
    await panel.stop();
  },
  problems: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on('pageerror', (error) => problems.push(error.message));
      await use(problems);
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const title = (page: Page) => page.getByRole('heading', { level: 1 });

async function watch(page: Page, panel: Running, video: Made) {
  await page.goto(panel.link);
  await button(page, `Ver ${video.title}`).click();
  await expect(title(page)).toHaveText(video.title);
}

async function fits(page: Page) {
  for (const size of [DESKTOP, PHONE]) {
    await page.setViewportSize(size);
    const [wide, seen] = await page.evaluate(() => [
      document.documentElement.scrollWidth,
      document.documentElement.clientWidth,
    ]);
    expect(wide).toBeLessThanOrEqual(seen ?? 0);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map((found) => `${found.id}: ${found.nodes[0]?.html}`)).toEqual([]);
  }
}

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  for (const [size, suffix] of [
    [PHONE, 'movil'],
    [DESKTOP, 'ordenador'],
  ] as const) {
    await page.setViewportSize(size);
    await page.screenshot({ path: join(SHOTS, `${name}-${suffix}.png`) });
  }
}

test.use({ viewport: PHONE, deviceScaleFactor: 2 });

test('opens with what waits of the two projects', async ({ page, panel }) => {
  await page.goto(panel.link);

  await expect(title(page)).toHaveText('5 vídeos esperan tu decisión');
  const first = page.getByRole('region', { name: ONE });
  await expect(first).toContainText('@ejemplo.uno');
  await expect(first.getByRole('listitem')).toHaveCount(3);
  const second = page.getByRole('region', { name: TWO });
  await expect(second).toContainText('@ejemplo.dos');
  await expect(second.getByRole('listitem')).toHaveCount(2);
  await expect(page.getByRole('navigation').locator('.num')).toHaveText('5');
  await fits(page);
  await shot(page, 'por-decidir');
});

test('approves the version on the screen, and only it', async ({ page, panel }) => {
  const video = of('saturno');
  const [render] = read(video).renders;
  const other = fingerprints(join(store.content, 'projects', TWO));
  await watch(page, panel, video);
  await fits(page);
  await shot(page, 'video');
  await button(page, 'Aprobar la v1').click();

  const question = page.getByRole('dialog', { name: 'Confirmar la aprobación' });
  await expect(question).toContainText(`${ONE}@ejemplo.uno`);
  await expect(question).toContainText(video.title);
  await expect(question).toContainText('Versión 1 · 0:02');
  await expect(question.locator('.huella')).toHaveText(/^[0-9a-f]{4}…[0-9a-f]{3,4}$/);
  await fits(page);
  await shot(page, 'aprobar');
  // Nothing is approved without the second yes, and the focus returns to its button.
  await page.keyboard.press('Escape');
  await expect(question).toHaveCount(0);
  await expect(button(page, 'Aprobar la v1')).toBeFocused();
  expect(read(video)['status']).toBe('review');

  await page.keyboard.press('Enter');
  await button(page, 'Aprobar para @ejemplo.uno').click();

  await expect(page.getByRole('dialog', { name: 'Vídeo aprobado' })).toContainText(
    'mcc video approve, código de salida 0',
  );
  await fits(page);
  await shot(page, 'aprobado');
  expect(read(video)).toMatchObject({
    status: 'approved',
    approval: { render_id: render?.render_id },
  });
  expect(fingerprints(join(store.content, 'projects', TWO))).toEqual(other);

  await button(page, 'Seguir con lo pendiente').click();
  await expect(title(page)).toHaveText('4 vídeos esperan tu decisión');
  await expect(button(page, `Ver ${video.title}`)).toHaveCount(0);
});

test('rejects with its reason, and not without it', async ({ page, panel }) => {
  const video = of('costa');
  await watch(page, panel, video);
  await button(page, 'Rechazar').click();
  await button(page, 'Rechazar la v1').click();
  await expect(page.getByText('Escribe el motivo, aunque sea corto.')).toBeVisible();
  await fits(page);
  await shot(page, 'rechazar');
  expect(read(video)['status']).toBe('review');

  await page.getByLabel('Motivo').fill('La voz no se entiende.');
  await button(page, 'Rechazar la v1').click();

  await expect(page.getByText('Rechazado. No se publicará en @ejemplo.dos.')).toBeVisible();
  await expect(title(page)).toHaveText('3 vídeos esperan tu decisión');
  expect(read(video)['status']).toBe('rejected');
  expect(JSON.stringify(read(video))).toContain('La voz no se entiende.');
});

test('sees in 10 seconds what is rejected outside', async ({ page, panel }) => {
  const video = of('mirador');
  await page.goto(panel.link);
  await expect(button(page, `Ver ${video.title}`)).toBeVisible();
  // The stream is open once the panel has looked for the first time.
  await page.waitForTimeout(1500);

  mcc('video', 'reject', video.id, '--project', TWO, '--reason', 'Repetido');

  await expect(button(page, `Ver ${video.title}`)).toHaveCount(0, { timeout: 10_000 });
  await expect(title(page)).toHaveText('2 vídeos esperan tu decisión');
});

test('a version that arrives closes the question, and nothing is approved', async ({
  page,
  panel,
}) => {
  const video = of('venus');
  await watch(page, panel, video);
  await button(page, 'Aprobar la v1').click();
  await expect(page.getByRole('dialog')).toBeVisible();

  addRender(video);

  await expect(page.getByText('Este vídeo ha cambiado mientras lo mirabas')).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(button(page, 'Aprobar la v1')).toBeDisabled();
  await fits(page);
  await shot(page, 'ha-cambiado');
  await button(page, 'Ver la versión 2').click();
  await expect(title(page)).toBeFocused();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(button(page, 'Aprobar la v2')).toBeEnabled();
  expect(read(video)).toMatchObject({ status: 'review', approval: null });
});

test('without the panel nothing is decided, and it says so', async ({ page }) => {
  const panel = await runPanel(store, folder);
  await watch(page, panel, of('cometa'));
  await expect(button(page, 'Aprobar la v1')).toBeEnabled();

  await panel.stop();

  await expect(page.getByText('El panel no responde')).toBeVisible();
  await expect(button(page, 'Aprobar la v1')).toBeDisabled();
  await expect(button(page, 'Rechazar')).toBeDisabled();
  await fits(page);
  await shot(page, 'sin-conexion');

  // Another panel does not know the session of the one before.
  const port = Number(new URL(panel.origin).port);
  const again = await runPanel(store, folder, async () => port);
  try {
    await expect(page.getByRole('heading', { name: 'La sesión ha caducado' })).toBeVisible({
      timeout: 20_000,
    });
  } finally {
    await again.stop();
  }
});
