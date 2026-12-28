// The built page. It is the only module of the server that reads files (INV-11.20): it
// takes them from the folder of the build, once, when the panel starts.
import { readdirSync, readFileSync } from 'node:fs';
import { extname, join, relative, sep } from 'node:path';

export interface Asset {
  type: string;
  body: Uint8Array<ArrayBuffer>;
}

const TYPES: Readonly<Record<string, string>> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2',
};

/**
 * What can be asked for, by its path. A request only looks a path up here, so it cannot
 * name a file. Null if the page is not built.
 */
export function loadPage(folder: string): ReadonlyMap<string, Asset> | null {
  const assets = new Map<string, Asset>();
  let entries;
  try {
    entries = readdirSync(folder, { recursive: true, withFileTypes: true });
  } catch {
    return null;
  }
  for (const entry of entries) {
    const type = TYPES[extname(entry.name)];
    // A link is not a file here, so it is not followed.
    if (!entry.isFile() || !type) continue;
    const path = join(entry.parentPath, entry.name);
    const route = `/${relative(folder, path).split(sep).join('/')}`;
    assets.set(route, { type, body: new Uint8Array(readFileSync(path)) });
  }
  const index = assets.get('/index.html');
  if (!index) return null;
  assets.set('/', index);
  return assets;
}
