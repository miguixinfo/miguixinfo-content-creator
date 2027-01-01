// The screen of a video in a real browser, against the built panel and the real `mcc`
// (E10-REQ-02 to 02.11 and INV-13).
import { mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { AxeBuilder } from '@axe-core/playwright';
import { expect, test as base, type Page } from '@playwright/test';

import { runPanel, type Running } from './panel.js';
import { fingerprints, ROOT } from './store.js';
import { BITS, BLOCK, makeVideoStore, PROJECT, TITLES, type VideoStore } from './video-store.js';

const SHOTS = process.env.MCC_E2E_SHOTS;
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1280, height: 800 };

let folder: string;
let store: VideoStore;
let before: Record<string, string>;

base.beforeAll(() => {
  base.setTimeout(240_000);
  folder = mkdtempSync(join(tmpdir(), 'panel-e2e-'));
  store = makeVideoStore(folder);
  before = fingerprints(store.content);
});

base.afterAll(() => {
  // INV-13 and the rule of this story: it only reads. Nothing of the store has changed.
  expect(fingerprints(store.content)).toEqual(before);
  rmSync(folder, { recursive: true, force: true });
});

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

async function enter(page: Page, panel: Running) {
  await page.goto(panel.link);
  await page.getByRole('navigation').getByRole('button', { name: 'Biblioteca' }).click();
  await expect(page.getByRole('list', { name: 'Vídeos' })).toBeVisible();
  await page
    .getByRole('group', { name: 'Proyecto' })
    .getByRole('button', { name: PROJECT })
    .click();
}

async function open(page: Page, title: string) {
  await page.getByRole('button', { name: `Abrir ${title}`, exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);
}

const player = (page: Page) => page.locator('video');
const instant = (page: Page) => page.getByTestId('instante');
const versions = (page: Page) =>
  page.getByRole('region', { name: 'Versiones' }).getByRole('button');

/** Waits until the player has a frame to show and is not looking for another. */
async function settled(page: Page) {
  await expect
    .poll(() =>
      player(page).evaluate((video: HTMLVideoElement) => !video.seeking && video.readyState >= 2),
    )
    .toBe(true);
}

/** The number drawn in the frame that the player shows, read from its pixels. */
async function drawnFrame(page: Page): Promise<number> {
  await settled(page);
  return player(page).evaluate(
    (video: HTMLVideoElement, [bits, block]) => {
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      const context = canvas.getContext('2d') as CanvasRenderingContext2D;
      context.drawImage(video, 0, 0);
      let frame = 0;
      for (let bit = 0; bit < (bits ?? 0); bit += 1) {
        const x = bit * (block ?? 0) + (block ?? 0) / 2;
        if ((context.getImageData(x, 16, 1, 1).data[0] ?? 0) > 128) frame += 2 ** bit;
      }
      return frame;
    },
    [BITS, BLOCK],
  );
}

async function noSidewaysScroll(page: Page) {
  const [wide, seen] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ]);
  expect(wide).toBeLessThanOrEqual(seen ?? 0);
}

async function noFaults(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((found) => `${found.id}: ${found.nodes[0]?.html}`)).toEqual([]);
}

test('lists three versions with the approved one and the last final one', async ({
  page,
  panel,
}) => {
  await enter(page, panel);
  await open(page, TITLES.versions);

  await expect(versions(page)).toHaveCount(3);
  await expect(versions(page).nth(0)).toContainText('v3 0:25');
  await expect(versions(page).nth(0)).toContainText('Prueba');
  await expect(versions(page).nth(0)).toContainText('23 dic 2026');
  await expect(versions(page).nth(1)).toContainText('v2 0:24');
  await expect(versions(page).nth(1)).toContainText('Final');
  await expect(versions(page).nth(2)).toContainText('v1 0:26');
  for (const [mark, row] of [
    ['Aprobada', 1],
    ['Última final', 1],
  ] as const) {
    await expect(versions(page).filter({ hasText: mark })).toHaveCount(1);
    await expect(versions(page).nth(row)).toContainText(mark);
  }
  // The last one is the one that plays; another one, when it is chosen.
  const [, secondRender, third] = store.renders[TITLES.versions] ?? [];
  await expect(player(page)).toHaveAttribute('src', `/media/${third}?project=${PROJECT}`);
  await settled(page);
  await versions(page).nth(1).click();
  await expect(player(page)).toHaveAttribute('src', `/media/${secondRender}?project=${PROJECT}`);
  await settled(page);
  expect(await player(page).evaluate((video: HTMLVideoElement) => video.duration)).toBeCloseTo(
    24,
    1,
  );
});

for (const [title, rate] of [
  [TITLES.frames30, 30],
  [TITLES.framesNtsc, 30000 / 1001],
] as const) {
  test(`draws the expected frame after each step: ${title}`, async ({ page, panel }) => {
    await enter(page, panel);
    await open(page, title);
    await settled(page);
    expect(await drawnFrame(page)).toBe(0);
    const forward = page.getByRole('button', { name: 'Un fotograma adelante' });

    for (let frame = 1; frame <= 10; frame += 1) {
      await forward.click();
      await expect.poll(() => drawnFrame(page)).toBe(frame);
    }
    const shown = Math.floor((10 / rate + 0.0001) * 1000);
    await expect(instant(page)).toContainText(`0:00,${String(shown).padStart(3, '0')}`);
    await page.getByRole('button', { name: 'Un fotograma atrás' }).click();
    await expect.poll(() => drawnFrame(page)).toBe(9);

    // Far from the start too, where a rounded rate would be one frame off.
    await player(page).evaluate(
      (video: HTMLVideoElement, to) => (video.currentTime = to),
      99 / rate + 0.0001,
    );
    await expect.poll(() => drawnFrame(page)).toBe(99);
    await forward.click();
    await expect.poll(() => drawnFrame(page)).toBe(100);
  });
}

test('goes one frame back from the last one and from the end', async ({ page, panel }) => {
  await enter(page, panel);
  await open(page, TITLES.frames30);
  await settled(page);
  const forward = page.getByRole('button', { name: 'Un fotograma adelante' });
  const backward = page.getByRole('button', { name: 'Un fotograma atrás' });
  const to = (seconds: number) =>
    player(page).evaluate((video: HTMLVideoElement, at) => (video.currentTime = at), seconds);

  // 4 s at 30 frames: the last one is 119.
  await to(117 / 30 + 0.0001);
  for (const frame of [118, 119, 119]) {
    await forward.click();
    await expect.poll(() => drawnFrame(page)).toBe(frame);
  }
  await backward.click();
  await expect.poll(() => drawnFrame(page)).toBe(118);

  await to(4);
  await expect.poll(() => drawnFrame(page)).toBe(119);
  await backward.click();
  await expect.poll(() => drawnFrame(page)).toBe(118);
});

test('tries again a version that could not be loaded', async ({ page, panel }) => {
  await enter(page, panel);
  let failing = true;
  await page.route('**/media/**', (route) =>
    failing ? route.fulfill({ status: 503 }) : route.continue(),
  );
  await open(page, TITLES.frames30);

  await expect(page.getByRole('status')).toContainText('No se ha podido cargar la versión 1.');
  await expect(page.getByRole('status')).not.toContainText('navegador');
  await noFaults(page);
  failing = false;
  await page.getByRole('button', { name: 'Volver a intentar' }).click();

  await settled(page);
  await expect(page.getByRole('status')).toHaveCount(0);
});

test('jumps to second 55 of 60 without reading the whole file', async ({ page, panel }) => {
  const size = statSync(store.longFile).size;
  expect(size).toBeGreaterThan(20 * 1024 * 1024);
  // What the browser says it has received of `/media`.
  const devtools = await page.context().newCDPSession(page);
  await devtools.send('Network.enable');
  const media = new Set<string>();
  const ranges: string[] = [];
  let received = 0;
  devtools.on('Network.requestWillBeSent', ({ requestId, request }) => {
    if (new URL(request.url).pathname.startsWith('/media/')) media.add(requestId);
  });
  devtools.on('Network.dataReceived', ({ requestId, dataLength }) => {
    if (media.has(requestId)) received += dataLength;
  });
  page.on('response', (response) => {
    if (!new URL(response.url()).pathname.startsWith('/media/')) return;
    ranges.push(response.headers()['content-range'] ?? '');
    expect(response.headers()['cache-control']).toBe('no-store');
    expect(response.headers()['content-type']).toBe('video/mp4');
  });
  await enter(page, panel);
  await open(page, TITLES.long);
  await settled(page);

  await player(page).evaluate((video: HTMLVideoElement) => (video.currentTime = 55));

  await expect.poll(() => drawnFrame(page)).toBe(55 * 30);
  await expect(instant(page)).toContainText('0:55,000');
  // And it plays from there.
  await player(page).evaluate((video: HTMLVideoElement) => {
    video.muted = true;
    return video.play();
  });
  await expect
    .poll(() => player(page).evaluate((video: HTMLVideoElement) => video.currentTime))
    .toBeGreaterThan(55.5);
  expect(received).toBeGreaterThan(0);
  expect(received).toBeLessThan(size / 2);
  // It asked for a part near the end of the file.
  const starts = ranges.map((range) => Number(/^bytes (\d+)-/.exec(range)?.[1] ?? 0));
  expect(Math.max(...starts)).toBeGreaterThan(size * 0.8);
});

test('says that a file that is not a video cannot be played, and goes on', async ({
  page,
  panel,
}) => {
  await enter(page, panel);
  await open(page, TITLES.broken);

  await expect(page.getByRole('status')).toContainText('No se puede reproducir la versión 1.');
  await expect(page.getByRole('status')).not.toContainText('Las demás');
  await expect(player(page)).toHaveCount(0);
  await expect(versions(page)).toHaveCount(1);
  await noFaults(page);
  await page.getByRole('button', { name: 'Volver a la biblioteca' }).click();
  await open(page, TITLES.frames30);
  await settled(page);
});

test('says that a video without renders has none', async ({ page, panel }) => {
  await enter(page, panel);
  await open(page, TITLES.empty);

  await expect(page.getByText('Este vídeo todavía no tiene ninguna versión.')).toBeVisible();
  await expect(player(page)).toHaveCount(0);
  await noSidewaysScroll(page);
  await noFaults(page);
  await page.getByRole('button', { name: 'Volver a la biblioteca' }).click();
  await expect(page.getByRole('list', { name: 'Vídeos' })).toBeVisible();
});

/** The files of a folder that are media, by name or by how they start. */
function mediaIn(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    if (entry.name === 'node_modules') return [];
    if (entry.isDirectory()) return mediaIn(path);
    if (/\.(mp4|m4v|mov|webm|mkv|m4a|mp3|wav)$/i.test(entry.name)) return [path];
    if (!entry.isFile()) return [];
    return readFileSync(path).subarray(4, 8).toString('latin1') === 'ftyp' ? [path] : [];
  });
}

test('keeps no copy of what it has shown', async ({ page, panel }) => {
  const requested: string[] = [];
  page.on('request', (request) => requested.push(request.url()));
  await enter(page, panel);
  for (const title of [TITLES.versions, TITLES.frames30]) {
    await open(page, title);
    await settled(page);
    await page.getByRole('button', { name: 'Volver a la biblioteca' }).click();
  }

  const answers = await page.evaluate(async () => ({
    workers: (await navigator.serviceWorker.getRegistrations()).length,
    caches: (await caches.keys()).length,
  }));
  expect(answers).toEqual({ workers: 0, caches: 0 });
  expect(requested.filter((url) => url.startsWith('blob:') || url.startsWith('data:'))).toEqual([]);
  expect(requested.filter((url) => url.includes('/media/')).length).toBeGreaterThan(0);
  expect(mediaIn(join(ROOT, 'dashboard'))).toEqual([]);

  // The cookie that the player sends opens nothing of `/api`, and a script cannot read it.
  const [cookie] = await page.context().cookies(`${panel.origin}/media/x`);
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: 'Strict', path: '/media' });
  expect(await page.evaluate(() => document.cookie)).toBe('');
});

test('returns to the library with the back button, and stays after a reload', async ({
  page,
  panel,
}) => {
  await enter(page, panel);
  await open(page, TITLES.versions);

  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(TITLES.versions);
  await settled(page);
  await page.goBack();

  await expect(page.getByRole('list', { name: 'Vídeos' })).toBeVisible();
  await expect(
    page.getByRole('group', { name: 'Proyecto' }).getByRole('button', { name: PROJECT }),
  ).toHaveAttribute('aria-pressed', 'true');
});

for (const scheme of ['light', 'dark'] as const) {
  for (const size of [PHONE, DESKTOP]) {
    test.describe(`at ${size.width} px, ${scheme}`, () => {
      test.use({ viewport: size, colorScheme: scheme, deviceScaleFactor: 2 });

      test('fits, has no fault and is used with the keyboard', async ({ page, panel }) => {
        await enter(page, panel);
        const opener = page.getByRole('button', { name: `Abrir ${TITLES.versions}` });
        await opener.focus();
        await page.keyboard.press('Enter');

        await expect(page.getByRole('heading', { level: 1 })).toBeFocused();
        await settled(page);
        await player(page).evaluate((video: HTMLVideoElement) => (video.currentTime = 5));
        await settled(page);
        await expect(instant(page)).toContainText('0:05,000 de 0:25');
        await versions(page).nth(1).click();
        await settled(page);
        await player(page).evaluate((video: HTMLVideoElement) => (video.currentTime = 5));
        await expect(instant(page)).toContainText('0:05,000 de 0:24');
        await settled(page);
        if (SHOTS) {
          // The sign of loading of the browser stays a moment after the frame is there.
          await page.waitForTimeout(1500);
          await page.screenshot({
            path: join(SHOTS, `video-${size.width}-${scheme}.png`),
            fullPage: true,
          });
        }

        // Below 900px the menu is not in this screen.
        const menu = page.getByRole('navigation');
        if (size.width < 900) await expect(menu).toBeHidden();
        else await expect(menu).toBeVisible();
        await noSidewaysScroll(page);
        await noFaults(page);
        for (const control of await page.locator('button:visible:enabled').all()) {
          const box = await control.boundingBox();
          expect(box?.height).toBeGreaterThanOrEqual(44);
          expect(box?.width).toBeGreaterThanOrEqual(44);
        }

        const back = page.getByRole('button', { name: 'Volver a la biblioteca' });
        await back.focus();
        await page.keyboard.press('Shift+Tab');
        await page.keyboard.press('Tab');
        await expect(back).toBeFocused();
        await expect(back).toHaveCSS('outline-style', 'solid');
        await page.keyboard.press('Enter');
        await expect(opener).toBeFocused();
      });
    });
  }
}

/** The parts of the screen of a video whose text does not fit inside them. */
const spilling = (page: Page) =>
  page
    .locator('.vid .ver, .lado, .pasos .b, .cabecera')
    .evaluateAll((all) =>
      all.filter((one) => one.scrollWidth > one.clientWidth).map((one) => one.className),
    );

// Narrow computers and upright tablets, where the player, its side and the versions compete.
for (const size of [
  { width: 900, height: 700 },
  { width: 960, height: 1000 },
  { width: 1024, height: 1366 },
]) {
  test(`fits at ${size.width}×${size.height}`, async ({ page, panel }) => {
    await page.setViewportSize(size);
    await enter(page, panel);
    await open(page, TITLES.versions);
    await settled(page);

    if (SHOTS && size.width === 960) {
      await page.waitForTimeout(1500);
      await page.screenshot({ path: join(SHOTS, `video-960-light.png`), fullPage: true });
    }
    await noSidewaysScroll(page);
    expect(await spilling(page)).toEqual([]);
    const column = await page.getByRole('region', { name: 'Versiones' }).boundingBox();
    expect(column?.width).toBeGreaterThanOrEqual(159.5);
  });
}

test('fits in a phone at twice its text size', async ({ page, panel }) => {
  await page.setViewportSize({ width: 195, height: 422 });
  await enter(page, panel);
  await open(page, TITLES.versions);
  await settled(page);

  await noSidewaysScroll(page);
  expect(await spilling(page)).toEqual([]);
});
