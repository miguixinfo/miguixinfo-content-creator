// Trimming in a real browser, with the built panel, the real `mcc` and the real ffmpeg
// (E10-REQ-03.20 to 03.24, 04 to 04.7, 04.11 and 05).
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import {
  chmodSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { AxeBuilder } from '@axe-core/playwright';
import { expect, test as base, type Page } from '@playwright/test';

import { runPanel, type Running } from './panel.js';
import { ROOT, type Store } from './store.js';

const SHOTS = process.env.MCC_E2E_SHOTS;
const MCC = join(ROOT, '.venv/bin/mcc');
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1280, height: 800 };
const PROJECT = 'proyecto-a';
const SECONDS = 10;
const BITS = 10;

interface Render {
  render_id: string;
  version: number;
  path: string;
  sha256: string;
  duration_s: number;
}
interface Made {
  id: string;
  title: string;
  home: string;
}

let folder: string;
let store: Store;
/** While it is there, an encoding stops at 40 % and goes no further. */
let hold: string;
const made: Record<string, Made> = {};
const of = (slug: string) => made[slug] as Made;

const mcc = <Data>(...args: string[]): Data => {
  const output = execFileSync(MCC, args, { env: store.env, encoding: 'utf8', cwd: folder });
  return (JSON.parse(output) as { data: Data }).data;
};
const read = (video: Made) =>
  JSON.parse(readFileSync(join(video.home, 'video.json'), 'utf8')) as Record<string, unknown> & {
    status: string;
    renders: Render[];
  };
const sha = (bytes: Buffer) => createHash('sha256').update(bytes).digest('hex');

/** The number that each frame of a file says, in stripes of one bit. */
function numbers(path: string): number[] {
  const raw = execFileSync('ffmpeg', [
    ...['-loglevel', 'error', '-i', path, '-vf', `scale=${BITS}:1:flags=area,format=gray`],
    ...['-f', 'rawvideo', '-'],
  ]);
  return Array.from({ length: raw.length / BITS }, (_, frame) =>
    Array.from({ length: BITS }, (_, bit) =>
      (raw[frame * BITS + bit] ?? 0) > 128 ? 1 << bit : 0,
    ).reduce((sum, bit) => sum + bit, 0),
  );
}

/** A video in review with its final version, as a render leaves it. The state is written by hand. */
function addVideo(slug: string, title: string, clip: Buffer) {
  const { video } = mcc<{ video: { id: string } }>(
    ...['video', 'create', slug, '--project', PROJECT, '--date', '20261224', '--title', title],
  );
  const home = join(store.content, 'projects', PROJECT, `videos/20261224-${slug}`);
  made[slug] = { id: video.id, title, home };
  mkdirSync(join(home, 'renders'), { recursive: true });
  writeFileSync(join(home, 'renders/v001.mp4'), clip);
  const render_id = `rnd_${String(Object.keys(made).length).padStart(26, '0')}`;
  const common = { render_id, version: 1, kind: 'final', sha256: sha(clip), duration_s: SECONDS };
  const sizes = { width: 1080, height: 1920 };
  const provenance = {
    ...common,
    ...sizes,
    schema_version: 1,
    project_id: PROJECT,
    video_id: video.id,
    parent_render_id: null,
    profile: 'vertical-1080p',
    created_at: '2026-12-24T09:30:00+00:00',
    fingerprint: '0'.repeat(64),
    engine: 'v1',
    pieces: ['noche'],
    aspect: '9:16',
    inputs: [],
    tools: {},
    settings: {},
    fps: 30,
    loudness_lufs: -14,
    size_bytes: clip.length,
    measures: {
      ...sizes,
      bytes: clip.length,
      video_streams: 1,
      audio_streams: 1,
      video_codec: 'h264',
      video_profile: 'High',
      pix_fmt: 'yuv420p',
      nominal_rate: '30/1',
      average_rate: '30/1',
      frames: SECONDS * 30,
      duration_s: SECONDS,
      container_duration_s: SECONDS,
      video_duration_s: SECONDS,
      audio_duration_s: SECONDS,
      audio_codec: 'aac',
      channels: 1,
      sample_rate: 48000,
      integrated_lufs: -14,
      true_peak_dbtp: -2,
    },
  };
  writeFileSync(join(home, 'renders/v001.json'), JSON.stringify(provenance));
  const manifest = join(home, 'video.json');
  const before = JSON.parse(readFileSync(manifest, 'utf8')) as object;
  const renders = [{ ...common, path: 'renders/v001.mp4' }];
  writeFileSync(manifest, JSON.stringify({ ...before, status: 'review', renders }));
}

base.beforeAll(() => {
  base.setTimeout(120_000);
  folder = mkdtempSync(join(tmpdir(), 'panel-trim-'));
  const content = join(folder, 'store');
  const bin = join(folder, 'bin');
  hold = join(folder, 'hold');
  const real = execFileSync('sh', ['-c', 'command -v ffmpeg'], { encoding: 'utf8' }).trim();
  mkdirSync(bin);
  writeFileSync(
    join(bin, 'ffmpeg'),
    `#!/bin/sh
case " $* " in *" -progress "*) if [ -e "${hold}" ]; then
  printf 'frame=96\\nprogress=continue\\n'; exec sleep 60
fi;; esac
exec "${real}" "$@"
`,
  );
  chmodSync(join(bin, 'ffmpeg'), 0o755);
  const env = {
    PATH: `${bin}:${process.env.PATH}`,
    HOME: join(folder, 'home'),
    MCC_CONTENT_ROOT: content,
    MCC_STATE_DIR: join(folder, 'state'),
    MCC_SCRATCH_DIR: join(folder, 'scratch'),
  };
  store = { env, content };
  mkdirSync(env.HOME, { recursive: true });
  mkdirSync(content);
  const drawn = join(folder, 'clip.mp4');
  const bit = `if(mod(floor(N/pow(2,floor(X*${BITS}/W))),2),235,16)`;
  execFileSync('ffmpeg', [
    ...['-loglevel', 'error', '-f', 'lavfi', '-i'],
    `color=c=gray:size=${BITS * 4}x16:rate=30,format=yuv420p,` +
      `geq=lum='${bit}':cb=128:cr=128,scale=1080:1920:flags=neighbor,setsar=1`,
    ...['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', String(SECONDS)],
    ...['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', drawn],
  ]);
  const clip = readFileSync(drawn);
  mcc('project', 'create', PROJECT, '--kind', 'generated');
  addVideo('saturno', 'Si Saturno cayera al mar, flotaría', clip);
  addVideo('venus', 'En Venus, un día dura más que un año', clip);
  addVideo('cometa', 'Qué hay dentro de un cometa', clip);
});

// The pictures are for a person.
base.use({ viewport: PHONE, deviceScaleFactor: 2 });
base.beforeEach(() => rmSync(hold, { force: true }));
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
const field = (page: Page, name: string) => page.getByRole('textbox', { name, exact: true });

async function watch(page: Page, panel: Running, video: Made) {
  await page.goto(panel.link);
  await button(page, `Ver ${video.title}`).click();
  await expect(field(page, 'Salida')).toHaveValue('0:10,000');
}

/** In both sizes: accessible, and nothing wider than the screen. Leaves a picture if asked. */
async function looked(page: Page, name: string) {
  for (const [size, at] of [
    ['telefono', PHONE],
    ['ordenador', DESKTOP],
  ] as const) {
    await page.setViewportSize(at);
    const wide = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(wide).toBeLessThanOrEqual(0);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map(({ id, nodes }) => [id, nodes.map(({ html }) => html)])).toEqual([]);
    if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}-${size}.png`) });
  }
}

test('leaves another version without its last two seconds', async ({ page, panel }) => {
  const video = of('saturno');
  const first = read(video).renders[0] as Render;
  const before = readFileSync(join(video.home, first.path));
  await watch(page, panel, video);
  await expect(button(page, 'Recortar')).toBeDisabled();
  await looked(page, 'entero');

  // With the keyboard, as it can be written.
  await field(page, 'Salida').fill('8.000');
  await field(page, 'Salida').press('Tab');
  await expect(field(page, 'Salida')).toHaveValue('0:08,000');
  await looked(page, 'tramo');
  const asked = page.waitForResponse((response) => response.url().endsWith('/trim'));
  const started = Date.now();
  await button(page, 'Recortar a 0:08').click();
  expect((await asked).status()).toBe(202);
  expect(Date.now() - started).toBeLessThan(1000);

  await expect(page.getByText('Versión 2 lista. La 1 se conserva.')).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByRole('button', { name: /^v2/ })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('button', { name: /^v2/ })).toContainText('Recorte de v1');
  await expect(button(page, 'Aprobar la v2')).toBeEnabled({ timeout: 10_000 });
  await expect(page.getByText('Este vídeo ha cambiado mientras lo mirabas')).toHaveCount(0);
  await looked(page, 'recortado');
  const now = read(video);
  const second = now.renders[1] as Render;
  expect([now.status, now.renders.length, second.duration_s]).toEqual(['review', 2, 8]);
  const frames = numbers(join(video.home, second.path));
  expect([frames[0], frames.at(-1), frames.length]).toEqual([0, 239, 240]);
  const provenance = JSON.parse(readFileSync(join(video.home, 'renders/v002.json'), 'utf8')) as {
    parent_render_id: string;
  };
  expect(provenance.parent_render_id).toBe(first.render_id);
  expect(readFileSync(join(video.home, first.path)).equals(before)).toBe(true);
  // What is kept of the job says nothing of where the store is.
  const jobs = join(folder, 'state/dashboard/jobs');
  const written = readdirSync(jobs).map((name) => readFileSync(join(jobs, name), 'utf8'));
  expect(written.join()).toContain('"state":"done"');
  expect(written.join()).not.toContain(folder);
});

test('marks with the instant of the player and repeats only that part', async ({ page, panel }) => {
  await watch(page, panel, of('venus'));
  const player = page.locator('video');
  await player.evaluate((video: HTMLVideoElement) => {
    video.muted = true;
    video.currentTime = 2.01;
  });
  await expect(page.getByTestId('instante')).toContainText('0:02,010');
  await button(page, 'Aquí, poner la entrada en el instante actual').click();
  await expect(field(page, 'Entrada')).toHaveValue('0:02,000');
  await field(page, 'Salida').fill('3,500');
  await page.getByRole('slider', { name: 'Mover la salida' }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(field(page, 'Salida')).toHaveValue('0:03,533');

  await button(page, 'Repetir tramo').click();

  // More than twice the length of the part: it has come back, and never gone out.
  const seen = await player.evaluate(async (video: HTMLVideoElement) => {
    const all: number[] = [];
    const until = performance.now() + 3600;
    while (performance.now() < until) {
      await new Promise((done) => requestAnimationFrame(done));
      all.push(video.currentTime);
    }
    return all;
  });
  expect(Math.min(...seen)).toBeGreaterThanOrEqual(1.99);
  expect(Math.max(...seen)).toBeLessThan(3.533 + 0.1);
  expect(seen.filter((at, index) => at < (seen[index - 1] ?? 0) - 1).length).toBeGreaterThan(0);

  await button(page, 'Repetir tramo').click();
  await field(page, 'Salida').fill('1');
  await expect(page.getByRole('alert')).toHaveText('La salida tiene que ir después de la entrada.');
  await expect(button(page, 'Recortar')).toBeDisabled();
  await looked(page, 'tramo-mal');
});

test('shows how it goes, also after a reload, and is cancelled without a trace', async ({
  page,
  panel,
}) => {
  const video = of('venus');
  const before = readFileSync(join(video.home, 'video.json'), 'utf8');
  writeFileSync(hold, '');
  await watch(page, panel, video);
  await field(page, 'Salida').fill('8');
  await button(page, 'Recortar a 0:08').click();

  await expect(page.getByText('36 %')).toBeVisible();
  await expect(page.getByText('Recortando el vídeo')).toBeVisible();
  await expect(page.getByText('Recortando el vídeo')).toBeFocused();
  await expect(page.getByRole('button', { name: /Aprobar|Rechazar/ })).toHaveCount(0);
  await looked(page, 'en-curso');
  await page.reload();
  await expect(page.getByText('36 %')).toBeVisible();
  // The rest of the panel goes on.
  await page.getByRole('button', { name: /Volver a/ }).click();
  await button(page, `Ver ${of('cometa').title}`).click();
  await expect(button(page, 'Aprobar la v1')).toBeEnabled();
  await page.getByRole('button', { name: /Volver a/ }).click();
  await button(page, `Ver ${video.title}`).click();

  await button(page, 'Cancelar el recorte').click();

  await expect(page.getByText('Recorte cancelado. No se ha creado ninguna versión.')).toBeVisible();
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused();
  await expect(button(page, 'Aprobar la v1')).toBeEnabled();
  expect(readFileSync(join(video.home, 'video.json'), 'utf8')).toBe(before);
  expect(readdirSync(join(video.home, 'renders')).sort()).toEqual(['v001.json', 'v001.mp4']);
});

test('that was cut with the panel says so and is not repeated by itself', async ({ page }) => {
  const video = of('cometa');
  writeFileSync(hold, '');
  const panel = await runPanel(store, folder);
  await watch(page, panel, video);
  await field(page, 'Salida').fill('8');
  await button(page, 'Recortar a 0:08').click();
  await expect(page.getByText('36 %')).toBeVisible();

  await panel.stop();
  rmSync(hold);
  const port = Number(new URL(panel.origin).port);
  const again = await runPanel(store, folder, async () => port);
  try {
    await page.goto('about:blank');
    await page.goto(again.link);
    const title = page.getByRole('heading', { level: 1, name: video.title });
    if (!(await title.isVisible())) await button(page, `Ver ${video.title}`).click();
    await expect(page.getByText('El recorte se quedó a medias')).toBeVisible();
    await looked(page, 'cortado');
    expect(read(video).renders).toHaveLength(1);

    await button(page, 'Recortar otra vez').click();

    await expect(page.getByText('Versión 2 lista. La 1 se conserva.')).toBeVisible({
      timeout: 30_000,
    });
  } finally {
    await again.stop();
  }
});
