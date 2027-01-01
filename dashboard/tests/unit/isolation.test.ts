// INV-11.20: the server reaches the store only through `mcc`. What its modules may import is
// a closed list: whatever is not on it is refused, known way to read a file or not.
import { readdirSync, readFileSync } from 'node:fs';
import { join, posix, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const SOURCE = fileURLToPath(new URL('../../src/', import.meta.url));

// What any module of the server, or shared with it, may import besides its neighbours.
const ALLOWED = new Set([
  'hono',
  'hono/body-limit',
  '@hono/node-server',
  'node:crypto',
  'node:http',
  'node:net',
  'node:os',
  'node:url',
  'node:path',
]);
// And what only some may, each for its reason.
const ONLY: Readonly<Record<string, readonly string[]>> = {
  // `static.ts` takes the built page from the folder of the build. `browser.ts` writes and
  // removes the private file of the entry link. Neither is state of the store.
  // `media.ts` opens, only to read, the render that `mcc asset resolve` gives: a video is
  // served by ranges, which no order of `mcc` can do (E10-REQ-02.1).
  // `jobs.ts` keeps the trims that were asked for in the state folder of `mcc`, outside the
  // store: deleting them loses nothing (E10-REQ-03.22).
  'node:fs': ['server/static.ts', 'server/browser.ts', 'server/media.ts', 'server/jobs.ts'],
  // To launch `mcc` and the browser.
  'node:child_process': ['server/mcc.ts', 'server/browser.ts'],
};
// Ways to reach a module that no import shows.
const FORBIDDEN_NAMES = new Set(['getBuiltinModule', 'loadEnvFile', 'mainModule', 'dlopen']);

/** What a module uses that it may not. */
function violations(module: string, code: string): string[] {
  const source = ts.createSourceFile('module.ts', code, ts.ScriptTarget.Latest, true);
  const found: string[] = [];
  const check = (node: ts.Node | undefined) => {
    // A name made at run time cannot be checked.
    if (!node || !ts.isStringLiteralLike(node)) return found.push('(computed import)');
    const name = node.text;
    if (name.startsWith('.')) {
      const target = posix.join(posix.dirname(module), name);
      if (!/^(server|shared)\//.test(target)) found.push(name);
    } else if (!ALLOWED.has(name) && !ONLY[name]?.includes(module)) found.push(name);
  };
  const visit = (node: ts.Node) => {
    if (ts.isImportDeclaration(node)) check(node.moduleSpecifier);
    else if (ts.isExportDeclaration(node) && node.moduleSpecifier) check(node.moduleSpecifier);
    else if (ts.isExternalModuleReference(node)) check(node.expression);
    else if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword) {
      check(node.arguments[0]);
    } else if (ts.isIdentifier(node) || ts.isStringLiteralLike(node)) {
      if (FORBIDDEN_NAMES.has(node.text)) found.push(node.text);
      if (ts.isIdentifier(node) && node.text === 'require') found.push('require');
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

const modules = readdirSync(SOURCE, { recursive: true, withFileTypes: true })
  .filter((entry) => entry.isFile() && /\.[cm]?[jt]sx?$/.test(entry.name))
  .map((entry) => relative(SOURCE, join(entry.parentPath, entry.name)).split(sep).join('/'))
  .filter((module) => /^(server|shared)\//.test(module));

describe('the server', () => {
  it('imports nothing outside the closed list', () => {
    expect(modules).toContain('server/app.ts');
    const found = modules.flatMap((module) =>
      violations(module, readFileSync(join(SOURCE, module), 'utf8')).map((v) => `${module}: ${v}`),
    );

    expect(found).toEqual([]);
  });

  it.each([
    "import { serveStatic } from '@hono/node-server/serve-static';",
    "import { spawn } from 'node:child_process';",
    "import fs = require('node:fs');",
    "const fs = process['getBuiltinModule']('node:fs');",
    "const fs = process.getBuiltinModule('node:fs');",
    "import { Worker } from 'node:worker_threads';",
    "import fs from 'fs-extra';",
    "import { readFile } from 'node:fs/promises';",
    "export * from 'fs';",
    "const fs = await import('node:fs');",
    'const fs = await import(name);',
    "const fs = require('fs');",
    'const load = require;',
    "import { DatabaseSync } from 'node:sqlite';",
    "process.loadEnvFile('x');",
    "import x from '../web/session.js';",
    "import x from '../../node_modules/fs-extra/index.js';",
    "import { serveStatic } from 'hono/serve-static';",
  ])('would see %s', (code) => {
    expect(violations('server/app.ts', code)).not.toEqual([]);
  });

  it.each([
    ['server/static.ts', "import { readFileSync } from 'node:fs';"],
    ['server/mcc.ts', "import { spawn } from 'node:child_process';"],
    ['server/app.ts', "import { errors } from './errors.js';"],
  ])('lets %s do its work', (module, code) => {
    expect(violations(module, code)).toEqual([]);
  });
});
