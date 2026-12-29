// The entry link reaches the browser through a private local file: a program's arguments
// are seen by every user of the machine in `ps`.
import {
  chmodSync,
  existsSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openBrowser } from '../../src/server/browser.js';

// In two pieces: no literal of the tests looks like a credential.
const TOKEN = 'entry-' + 'token-value';
const LINK = `http://localhost:4180/#t=${TOKEN}`;

let folder: string;
let spent: AbortController;

beforeEach(() => {
  folder = mkdtempSync(join(tmpdir(), 'opener-'));
  spent = new AbortController();
});

afterEach(() => {
  spent.abort();
  vi.useRealTimers();
  vi.unstubAllEnvs();
  rmSync(folder, { recursive: true, force: true });
});

/** A fake `xdg-open` that writes down what it was given, and then does `then`. */
function opener(then = '') {
  writeFileSync(
    join(folder, 'xdg-open'),
    `#!/bin/sh\necho "$# [$MCC_SECRET_META] $*" > "${folder}/seen"\n${then}\n`,
  );
  chmodSync(join(folder, 'xdg-open'), 0o755);
  return { PATH: `${folder}:${process.env.PATH}`, MCC_SECRET_META: 'value' };
}

const seen = () => readFileSync(join(folder, 'seen'), 'utf8').trim();
const given = () => seen().split(' ').slice(2).join(' ');

describe('opening the browser', () => {
  it('passes a private local file, never the link, and no credentials', async () => {
    const env = opener();

    expect(await openBrowser(LINK, env, spent.signal, { platform: 'linux' })).toBe(true);

    expect(seen()).toMatch(/^1 \[\] \//);
    expect(seen()).not.toContain(TOKEN);
    expect(seen()).not.toContain('localhost');
    const page = given();
    expect(page.endsWith('.html')).toBe(true);
    expect(statSync(page).mode & 0o777).toBe(0o600);
    expect(statSync(dirname(page)).mode & 0o777).toBe(0o700);
    const html = readFileSync(page, 'utf8');
    expect(html).toContain(`location.replace(${JSON.stringify(LINK)})`);
  });

  it('cannot be made to run anything else by the link', async () => {
    const env = opener();

    await openBrowser('http://x/#t=</script><script>"', env, spent.signal, { platform: 'linux' });

    expect(readFileSync(given(), 'utf8').match(/<\/script>/g)).toHaveLength(1);
  });

  it('removes the file when the link is spent', async () => {
    await openBrowser(LINK, opener(), spent.signal, { platform: 'linux' });
    const page = given();

    spent.abort();

    expect(existsSync(dirname(page))).toBe(false);
  });

  it('removes the file after 60 seconds', async () => {
    const env = opener();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    await openBrowser(LINK, env, spent.signal, { platform: 'linux' });
    const page = given();

    vi.advanceTimersByTime(59_999);
    expect(existsSync(page)).toBe(true);
    vi.advanceTimersByTime(1);
    expect(existsSync(dirname(page))).toBe(false);
  });

  it('does not wait for a program that stays, as some do without a desktop', async () => {
    const env = opener('exec sleep 3');
    const before = Date.now();

    const opened = await openBrowser(LINK, env, spent.signal, { platform: 'linux', graceMs: 300 });

    expect(opened).toBe(true);
    expect(Date.now() - before).toBeLessThan(2000);
  });

  it('says no, and leaves no file, if the program fails', async () => {
    const env = opener('exit 3');

    expect(await openBrowser(LINK, env, spent.signal, { platform: 'linux' })).toBe(false);
    expect(existsSync(dirname(given()))).toBe(false);
  });

  it.each([
    ['there is no program', 'linux'],
    ['the system is unknown', 'aix'],
  ] as const)('says no if %s', async (_, platform) => {
    const env = { PATH: '/nonexistent' };

    expect(await openBrowser(LINK, env, spent.signal, { platform })).toBe(false);
  });

  it('says no, without failing, if the file cannot be written', async () => {
    const env = opener();
    vi.stubEnv('TMPDIR', join(folder, 'missing'));

    const opened = await openBrowser(LINK, env, spent.signal, { platform: 'linux' });
    vi.unstubAllEnvs();

    expect(opened).toBe(false);
    expect(existsSync(join(folder, 'seen'))).toBe(false);
  });

  it('writes nothing if the panel is already closing', async () => {
    const env = opener();
    spent.abort();

    expect(await openBrowser(LINK, env, spent.signal, { platform: 'linux' })).toBe(false);
    expect(existsSync(join(folder, 'seen'))).toBe(false);
  });
});
