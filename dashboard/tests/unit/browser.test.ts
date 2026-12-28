import { chmodSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, describe, expect, it } from 'vitest';

import { openBrowser } from '../../src/server/browser.js';

const folder = mkdtempSync(join(tmpdir(), 'opener-'));
afterEach(() => rmSync(folder, { recursive: true, force: true }));

describe('opening the browser', () => {
  it('passes the link as one argument, and no credentials', async () => {
    const opener = join(folder, 'xdg-open');
    writeFileSync(opener, `#!/bin/sh\necho "$# $1 [$MCC_SECRET_META]" > "${folder}/seen"\n`);
    chmodSync(opener, 0o755);
    const env = { PATH: `${folder}:${process.env.PATH}`, MCC_SECRET_META: 'value' };

    expect(await openBrowser('http://localhost:4180/#t=a;b', env, 'linux')).toBe(true);
    expect(readFileSync(join(folder, 'seen'), 'utf8')).toBe('1 http://localhost:4180/#t=a;b []\n');
  });

  it.each([
    ['there is no program', 'linux'],
    ['the system is unknown', 'aix'],
  ] as const)('says no if %s', async (_, platform) => {
    expect(await openBrowser('http://localhost', { PATH: '/nonexistent' }, platform)).toBe(false);
  });
});
