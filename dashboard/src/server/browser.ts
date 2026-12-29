// Opens the entry link in the browser of the user. The link is never an argument of a
// program, which every user of the machine can read in `ps`: it is written in a private
// local page that goes to it, and that page is what the browser is given.
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { LINK_LIFE_MS } from './session.js';

// What a program that opens a browser needs of the environment.
const PASSED_ON = [
  'PATH',
  'HOME',
  'BROWSER',
  'DISPLAY',
  'WAYLAND_DISPLAY',
  'XAUTHORITY',
  'XDG_RUNTIME_DIR',
  'XDG_CURRENT_DESKTOP',
  'DBUS_SESSION_BUS_ADDRESS',
];

const OPENERS: Partial<Record<NodeJS.Platform, string>> = { darwin: 'open', linux: 'xdg-open' };

// How long a failure of the opener is waited for. Without a desktop some never end.
const OPENER_GRACE_MS = 3000;

export interface OpenOptions {
  platform?: NodeJS.Platform;
  graceMs?: number;
}

interface EntryFile {
  path: string;
  remove: () => void;
}

/** It lasts until `spent` or until the link is too old, whatever comes first. */
function writeEntryFile(url: string, spent: AbortSignal): EntryFile {
  const folder = mkdtempSync(join(tmpdir(), 'mcc-panel-'));
  const path = join(folder, 'entrar.html');
  // `<` is escaped so that nothing of the link can close the script.
  const target = JSON.stringify(url).replaceAll('<', '\\u003c');
  const timer = setTimeout(() => remove(), LINK_LIFE_MS);
  timer.unref();
  const remove = () => {
    clearTimeout(timer);
    spent.removeEventListener('abort', remove);
    rmSync(folder, { recursive: true, force: true });
  };
  spent.addEventListener('abort', remove, { once: true });
  try {
    writeFileSync(
      path,
      `<!doctype html>\n<meta charset="utf-8">\n<script>location.replace(${target})</script>\n`,
      { mode: 0o600, flag: 'wx' },
    );
  } catch (error) {
    remove();
    throw error;
  }
  return { path, remove };
}

/** Whether the system took the link. */
export function openBrowser(
  url: string,
  env: NodeJS.ProcessEnv,
  spent: AbortSignal,
  { platform = process.platform, graceMs = OPENER_GRACE_MS }: OpenOptions = {},
): Promise<boolean> {
  const opener = OPENERS[platform];
  if (!opener || spent.aborted) return Promise.resolve(false);
  const kept = Object.fromEntries(
    PASSED_ON.flatMap((name) => (env[name] === undefined ? [] : [[name, env[name]]])),
  );
  let file: EntryFile;
  try {
    file = writeEntryFile(url, spent);
  } catch {
    // The panel then writes the link in its terminal.
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    const child = spawn(opener, [file.path], { env: kept, shell: false, stdio: 'ignore' });
    const grace = setTimeout(() => resolve(true), graceMs);
    const end = (opened: boolean) => {
      clearTimeout(grace);
      if (!opened) file.remove();
      resolve(opened);
    };
    child.on('error', () => end(false));
    child.on('exit', (code) => end(code === 0));
    child.unref();
  });
}
