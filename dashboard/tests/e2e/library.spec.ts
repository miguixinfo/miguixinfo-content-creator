// The library in a real browser, against the built panel and the real `mcc`
// (E10-REQ-01 to 01.3, 01.5, 01.7, 01.9, 01.10, 10.6 and INV-13).
import { cpSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, type Server } from 'node:http';
import { type AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { AxeBuilder } from '@axe-core/playwright';
import { expect, test as base, type Page } from '@playwright/test';

import { freePort, runPanel, type Running } from './panel.js';
import {
  EXPECTED,
  fingerprints,
  FIRST,
  FIRST_NAME,
  HOSTILE,
  LINK,
  makeStore,
  SECOND,
  type Store,
} from './store.js';

// Where to leave pictures of the library, if anybody asks for them.
const SHOTS = process.env.MCC_E2E_SHOTS;
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1280, height: 800 };
const SIZES = [PHONE, DESKTOP];
const SCHEMES = ['light', 'dark'] as const;

interface Seen {
  requests: string[];
  problems: string[];
  policies: string[];
}

// Made once: the example store takes a few seconds.
let folder: string;
let store: Store;

base.beforeAll(() => {
  base.setTimeout(120_000);
  folder = mkdtempSync(join(tmpdir(), 'panel-e2e-'));
  store = makeStore(folder);
});

base.afterAll(() => rmSync(folder, { recursive: true, force: true }));

const test = base.extend<{ panel: Running; seen: Seen }>({
  panel: async ({ browserName }, use) => {
    expect(browserName).toBe('chromium');
    const panel = await runPanel(store, folder);
    await use(panel);
    await panel.stop();
  },
  // What the page asks for and complains of, in every test.
  seen: [
    async ({ page }, use) => {
      const seen: Seen = { requests: [], problems: [], policies: [] };
      page.on('request', (request) => seen.requests.push(request.url()));
      page.on('pageerror', (error) => seen.problems.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error') seen.problems.push(message.text());
      });
      page.on('response', (response) => {
        const policy = response.headers()['content-security-policy'];
        if (policy) seen.policies.push(policy);
      });
      await use(seen);
    },
    { auto: true },
  ],
});

const videos = (page: Page) => page.getByRole('list', { name: 'Vídeos' }).getByRole('listitem');
const library = (page: Page) =>
  page.getByRole('navigation').getByRole('button', { name: 'Biblioteca' }).click();
const project = (page: Page, name: string) =>
  page.getByRole('group', { name: 'Proyecto' }).getByRole('button', { name });

async function open(page: Page, panel: Running) {
  await page.goto(panel.link);
  await library(page);
  await expect(videos(page).first()).toBeVisible();
}

async function cardsOf(page: Page, id: keyof typeof EXPECTED) {
  const kind = id === FIRST ? 'Generado' : 'Material real';
  const expected = Object.entries(EXPECTED[id]);
  await expect(videos(page)).toHaveCount(expected.length);
  for (const [title, [state, version]] of expected) {
    const card = videos(page).filter({ has: page.getByRole('heading', { name: title }) });
    await expect(card).toHaveCount(1);
    // The five data: title, type, state, last version and its length.
    await expect(card.getByRole('heading')).toHaveText(title);
    await expect(card.locator('.est')).toHaveText(state);
    await expect(card.getByText(`${kind} · ${version}`, { exact: true })).toBeVisible();
  }
}

async function noSidewaysScroll(page: Page) {
  const [wide, seen] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ]);
  expect(wide).toBeLessThanOrEqual(seen ?? 0);
}

async function noSeriousFaults(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const grave = violations.filter(
    (found) => found.impact === 'serious' || found.impact === 'critical',
  );
  expect(grave.map((found) => `${found.id}: ${found.nodes[0]?.html}`)).toEqual([]);
}

test('shows one card per video, and only of the chosen project', async ({ page, panel }) => {
  const before = fingerprints(store.content);
  expect(Object.keys(before).length).toBeGreaterThan(10);
  await open(page, panel);
  const band = page.getByRole('banner');

  await expect(band).toHaveText(`A${FIRST_NAME}@ejemplo.uno`);
  await cardsOf(page, FIRST);

  await project(page, SECOND).click();
  await expect(band).toHaveText(`B${SECOND}@ejemplo.dosEn pausa`);
  await cardsOf(page, SECOND);
  for (const title of Object.keys(EXPECTED[FIRST])) {
    await expect(page.getByText(title)).toHaveCount(0);
  }

  await project(page, FIRST_NAME).click();
  await cardsOf(page, FIRST);
  await page.getByLabel('Estado').selectOption({ label: 'En revisión (1)' });
  await expect(videos(page)).toHaveCount(1);
  await page.reload();
  await cardsOf(page, FIRST);

  // INV-13: nothing of the store has changed in the whole visit.
  expect(fingerprints(store.content)).toEqual(before);
});

test('shows hostile titles as text, and loads nothing from elsewhere', async ({
  page,
  panel,
  seen,
}) => {
  await open(page, panel);
  await project(page, SECOND).click();

  await expect(page.getByRole('heading', { name: HOSTILE })).toBeVisible();
  await expect(page.getByRole('heading', { name: LINK })).toBeVisible();
  await expect(page.locator('img, a, iframe, [onerror]')).toHaveCount(0);
  expect(await page.title()).toBe('Panel');

  expect(seen.requests.length).toBeGreaterThan(5);
  expect(seen.requests.filter((url) => new URL(url).origin !== panel.origin)).toEqual([]);
  expect(seen.policies.length).toBeGreaterThan(0);
  for (const policy of seen.policies) {
    expect(policy).toContain("default-src 'none'");
    expect(policy).toContain("script-src 'self';");
    expect(policy).toContain("frame-ancestors 'none'");
    expect(policy).not.toContain('unsafe');
  }
  // A refusal of the policy would be an error of the console.
  expect(seen.problems).toEqual([]);
});

/** A copy of the store, to change it without touching the one of the other tests. */
function copyOf(store: Store, folder: string): Store {
  const content = join(folder, 'store');
  cpSync(store.content, content, { recursive: true });
  return {
    content,
    env: { ...store.env, MCC_CONTENT_ROOT: content, MCC_STATE_DIR: join(folder, 'state') },
  };
}

test('shows the others and the warning when a video cannot be read', async ({ page }) => {
  const broken = copyOf(store, join(folder, 'broken'));
  const videoFolder = join(broken.content, 'projects', FIRST, 'videos');
  const saturn = readdirSync(videoFolder).find((name) => name.endsWith('-saturno')) ?? '';
  writeFileSync(join(videoFolder, saturn, 'video.json'), '{');
  const panel = await runPanel(broken, join(folder, 'broken'));
  try {
    await open(page, panel);

    await expect(videos(page)).toHaveCount(Object.keys(EXPECTED[FIRST]).length - 1);
    const notice = page.getByRole('status').filter({ hasText: 'Aviso al leer la biblioteca' });
    await expect(notice).toContainText('video.json');
    await expect(notice).toContainText('MANIFEST_INVALID');
    await noSidewaysScroll(page);
    await noSeriousFaults(page);
  } finally {
    await panel.stop();
  }
});

test('shows the error of an order of mcc with its exit code', async ({ page }) => {
  const broken = copyOf(store, join(folder, 'failing'));
  writeFileSync(join(broken.content, 'projects', FIRST, 'project.yaml'), '{');
  const panel = await runPanel(broken, join(folder, 'failing'));
  try {
    await page.goto(panel.link);
    await library(page);

    const notice = page.getByRole('alert').first();
    await expect(notice).toContainText('Código para el agente: MANIFEST_INVALID');
    await expect(notice).toContainText(/Código de salida: [1-9]/);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Biblioteca');
    await noSeriousFaults(page);
  } finally {
    await panel.stop();
  }
});

test('says that the session has expired to a page without one', async ({ page, panel }) => {
  await page.goto(`${panel.origin}/`);

  await expect(page.getByRole('heading', { name: 'La sesión ha caducado' })).toBeVisible();
  await expect(page.getByRole('navigation')).toHaveCount(0);
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await noSidewaysScroll(page);
    await noSeriousFaults(page);
  }
});

for (const scheme of SCHEMES) {
  for (const size of SIZES) {
    test.describe(`at ${size.width} px, ${scheme}`, () => {
      test.use({ viewport: size, colorScheme: scheme, deviceScaleFactor: 2 });

      test('fits, has no serious fault and follows the design', async ({ page, panel }) => {
        await open(page, panel);
        await cardsOf(page, FIRST);
        if (SHOTS) {
          // In the dark ones, the paused project.
          if (scheme === 'dark') {
            await project(page, SECOND).click();
            await cardsOf(page, SECOND);
          }
          await page.screenshot({ path: join(SHOTS, `biblioteca-${size.width}-${scheme}.png`) });
          await project(page, FIRST_NAME).click();
          await cardsOf(page, FIRST);
        }

        const background = await page.evaluate(
          () => getComputedStyle(document.body).backgroundColor,
        );
        expect(background).toBe(scheme === 'light' ? 'rgb(241, 243, 242)' : 'rgb(16, 20, 18)');
        // The menu is below up to 900px, and on the left from there.
        const menu = await page.getByRole('navigation').boundingBox();
        if (size.width < 900) expect(menu?.width).toBe(size.width);
        else expect([menu?.x, menu?.width]).toEqual([0, 216]);
        await noSidewaysScroll(page);
        await noSeriousFaults(page);
        for (const control of await page.locator('button:enabled, select').all()) {
          const box = await control.boundingBox();
          expect(box?.height).toBeGreaterThanOrEqual(44);
        }

        await project(page, SECOND).click();
        await cardsOf(page, SECOND);
        await noSidewaysScroll(page);
        await noSeriousFaults(page);
      });

      test('is used with the keyboard alone, and shows the focus', async ({ page, panel }) => {
        await open(page, panel);
        const focused = () =>
          page.evaluate(() => {
            const element = document.activeElement as HTMLElement;
            const style = getComputedStyle(element);
            return {
              tag: element.tagName,
              text: element.textContent ?? '',
              outline: `${style.outlineStyle} ${style.outlineWidth}`,
            };
          });
        const tabTo = async (tag: string, text: string) => {
          for (let presses = 0; presses < 12; presses += 1) {
            await page.keyboard.press('Tab');
            const at = await focused();
            if (at.tag === tag && at.text.includes(text)) {
              expect(at.outline).toBe('solid 3px');
              return;
            }
          }
          throw new Error(`Tab does not reach ${tag} «${text}».`);
        };

        await tabTo('BUTTON', SECOND);
        await page.keyboard.press('Enter');
        await cardsOf(page, SECOND);
        await tabTo('SELECT', 'Todos');
        // The first letter of a state chooses it.
        await page.keyboard.press('B');
        await expect(videos(page)).toHaveCount(1);
        await page.keyboard.press('Shift+Tab');
        await page.keyboard.press('Shift+Tab');
        expect((await focused()).text).toContain(FIRST_NAME);
        await page.keyboard.press('Space');
        await cardsOf(page, FIRST);
      });
    });
  }
}

test('moves nothing for who asks for less movement', async ({ page, panel }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await open(page, panel);

  const moving = await page.evaluate(() =>
    [...document.querySelectorAll('*')].filter((element) => {
      const style = getComputedStyle(element);
      return style.animationName !== 'none' || style.transitionDuration !== '0s';
    }),
  );
  expect(moving).toEqual([]);
});

/** A server of another origin, as any page open in the same browser would be. */
async function otherOrigin(): Promise<Server> {
  const server = createServer((_, response) => {
    response.setHeader('content-type', 'text/html; charset=utf-8');
    response.end('<!doctype html><title>Otra</title>');
  });
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done));
  return server;
}

// Another site, and another port of the same one.
for (const host of ['127.0.0.1', 'localhost']) {
  test(`a page of ${host} in the same browser cannot read the panel`, async ({
    page,
    context,
    panel,
  }) => {
    await open(page, panel);
    const server = await otherOrigin();
    try {
      const attacker = await context.newPage();
      await attacker.goto(`http://${host}:${(server.address() as AddressInfo).port}/`);
      const answers: number[] = [];
      const blocked: string[] = [];
      attacker.on('response', (response) => {
        if (response.url().startsWith(`${panel.origin}/api`)) answers.push(response.status());
      });
      attacker.on('requestfailed', (request) => blocked.push(request.failure()?.errorText ?? ''));

      const read = await attacker.evaluate(async (origin) => {
        const attempt = async (init: RequestInit) => {
          try {
            const reply = await fetch(`${origin}/api/projects`, init);
            return `${reply.type} ${reply.status} «${await reply.text()}»`;
          } catch {
            return 'refused';
          }
        };
        const frame = document.createElement('iframe');
        frame.src = `${origin}/`;
        await new Promise((done) => {
          frame.onload = done;
          document.body.append(frame);
        });
        let framed: string;
        try {
          framed = frame.contentDocument?.body.textContent ?? 'closed';
        } catch {
          framed = 'closed';
        }
        return [
          await attempt({}),
          await attempt({ mode: 'no-cors' }),
          await attempt({ headers: { 'X-MCC-Session': 'guess' } }),
          await attempt({ credentials: 'include' }),
          framed,
        ];
      }, panel.origin);

      // Not even the empty answer of `no-cors`: the panel says its answers are of one origin.
      expect(read).toEqual(['refused', 'refused', 'refused', 'refused', 'closed']);
      // The panel did answer, and the browser kept its answer from the other page.
      expect(blocked).toContain('net::ERR_BLOCKED_BY_RESPONSE.NotSameOrigin');
      expect(answers.filter((status) => status < 400)).toEqual([]);
      // The panel is not inside the frame, not even out of sight.
      for (const frame of attacker.frames().slice(1)) {
        expect(await frame.locator('#root').count()).toBe(0);
      }
    } finally {
      server.closeAllConnections();
      server.close();
    }
  });
}

test('stays on the chosen project after a reload', async ({ page, panel }) => {
  await open(page, panel);
  await project(page, SECOND).click();
  await cardsOf(page, SECOND);

  await page.reload();

  await cardsOf(page, SECOND);
  await expect(project(page, SECOND)).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('heading', { name: `${SECOND} está en pausa` })).toBeVisible();
  await expect(page.getByRole('button', { name: /Reanudar/ })).toHaveCount(0);
  expect(page.url()).toBe(`${panel.origin}/`);
  await noSeriousFaults(page);
});

const FAILED = {
  status: 504,
  contentType: 'application/json',
  body: JSON.stringify({
    schema_version: 1,
    ok: false,
    command: 'panel',
    data: null,
    warnings: [],
    error: { code: 'MCC_TIMEOUT', message: 'No ha respondido.', hint: 'Espera.' },
    meta: {},
  }),
};

test('does not say that there are no accounts when they cannot be read', async ({
  page,
  panel,
}) => {
  await page.route('**/api/account?*', (route) => route.fulfill(FAILED));
  await open(page, panel);
  const band = page.getByRole('banner');

  await expect(band).toHaveText(`${FIRST_NAME}Cuentas sin leer`);
  await expect(band).toHaveClass('band pn');
  await expect(page.getByText('Sin cuentas')).toHaveCount(0);
  await expect(page.getByRole('alert')).toContainText('Cuenta cuenta-dos');
  await noSeriousFaults(page);

  await page.unroute('**/api/account?*');
  await page.getByRole('button', { name: 'Volver a intentar' }).click();

  await expect(band).toHaveText(`A${FIRST_NAME}@ejemplo.uno`);
  await expect(band).toHaveClass('band pa');
  await expect(project(page, SECOND)).toHaveClass('ver pb');
});

/** Tab until the focus is on a button with these words. */
async function tabToButton(page: Page, name: string) {
  const button = page.getByRole('button', { name });
  await expect(button).toBeVisible();
  // Each card has its own button, so there are many stops on the way.
  for (let presses = 0; presses < 90; presses += 1) {
    await page.keyboard.press('Tab');
    if (await button.evaluate((element) => element === document.activeElement)) return;
  }
  throw new Error(`Tab does not reach «${name}».`);
}

test('moves the focus to what a key has brought', async ({ page, panel }) => {
  // More videos than the example store has: the answers are made here.
  const items = Array.from({ length: 60 }, (_, index) => ({
    video_id: `vid_${index}`,
    title: `Vídeo ${index + 1}`,
    kind: 'generated',
    status: 'idea',
    latest_render: null,
  }));
  let failing = true;
  await page.route('**/api/videos?*', (route) => {
    if (failing) return route.fulfill(FAILED);
    const from = Number(new URL(route.request().url()).searchParams.get('cursor') ?? 0);
    const next = from + 50 < items.length ? String(from + 50) : null;
    const data = { items: items.slice(from, from + 50), next_cursor: next };
    return route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({ ok: true, data, warnings: [] }),
    });
  });
  await page.goto(panel.link);
  await library(page);
  await expect(page.getByRole('alert')).toBeVisible();
  failing = false;

  await tabToButton(page, 'Volver a intentar');
  await page.keyboard.press('Enter');

  const title = page.getByRole('heading', { level: 1 });
  await expect(title).toBeFocused();
  await expect(title).toHaveCSS('outline-style', 'solid');
  await expect(videos(page)).toHaveCount(50);

  await tabToButton(page, 'Cargar más');
  await page.keyboard.press('Enter');

  await expect(videos(page)).toHaveCount(60);
  await expect(videos(page).nth(50)).toBeFocused();
  await expect(videos(page).nth(50)).toHaveCSS('outline-style', 'solid');
});

test('fits in a phone at twice its text size', async ({ page, panel }) => {
  // 390 by 844 at 200 %.
  await page.setViewportSize({ width: 195, height: 422 });
  await open(page, panel);
  for (const name of [FIRST_NAME, SECOND]) {
    await project(page, name).click();
    await expect(videos(page).first()).toBeVisible();
    await noSidewaysScroll(page);

    // Nothing of the menu lies over the rest of it, nor spills out of its own button.
    const boxes = await page
      .getByRole('navigation')
      .getByRole('button')
      .evaluateAll((buttons) =>
        buttons.map((button) => {
          const { left, right, top, bottom } = button.getBoundingClientRect();
          const spills = button.scrollWidth > button.clientWidth;
          return { left, right, top, bottom, spills };
        }),
      );
    expect(boxes).toHaveLength(3);
    for (const [index, one] of boxes.entries()) {
      expect(one.spills).toBe(false);
      expect(one.left).toBeGreaterThanOrEqual(0);
      expect(one.right).toBeLessThanOrEqual(195);
      for (const other of boxes.slice(index + 1)) {
        const apart =
          one.right <= other.left ||
          other.right <= one.left ||
          one.bottom <= other.top ||
          other.bottom <= one.top;
        expect(apart).toBe(true);
      }
    }
    // Nor do the words of the page spill out of their boxes.
    const spilling = await page
      .locator('.band, .ver, .fila, .aviso, .filtro, .nav small')
      .evaluateAll((all) =>
        all.filter((one) => one.scrollWidth > one.clientWidth).map((one) => one.className),
      );
    expect(spilling).toEqual([]);
  }
});

test('starts on another port when the chosen one is taken', async () => {
  const taken = createServer();
  await new Promise<void>((done) => taken.listen(0, '127.0.0.1', done));
  const busy = (taken.address() as AddressInfo).port;
  const given: number[] = [];
  const pick = async () => {
    given.push(given.length === 0 ? busy : await freePort());
    return given.at(-1) ?? busy;
  };
  const panel = await runPanel(store, folder, pick);
  try {
    expect(given).toHaveLength(2);
    expect(panel.origin).toBe(`http://localhost:${given[1]}`);
  } finally {
    await panel.stop();
    taken.close();
  }
});
