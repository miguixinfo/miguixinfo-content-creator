// INV-11.20: the server reaches the store only through `mcc`. No module of it reads files,
// except the ones listed here.
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const SOURCE = fileURLToPath(new URL('../../src/', import.meta.url));
// Takes the built page from the folder of the build; it knows nothing of the store.
const READS_FILES = ['server/static.ts'];
// Modules that reach the file system or a database.
const FILE_MODULES = /^(node:)?(fs|fs\/promises|sqlite|module)$|sqlite/;

/** What a module imports, in any of the ways there are. */
function imports(code: string): string[] {
  const source = ts.createSourceFile('module.ts', code, ts.ScriptTarget.Latest, true);
  const found: string[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
      const from = node.moduleSpecifier;
      if (from && ts.isStringLiteral(from)) found.push(from.text);
    } else if (ts.isCallExpression(node)) {
      const called = node.expression.getText(source);
      if (/^(import|require)$|getBuiltinModule$|\.binding$/.test(called)) {
        const [name] = node.arguments;
        // A name made at run time cannot be checked, so it counts as forbidden.
        found.push(name && ts.isStringLiteral(name) ? name.text : 'node:fs');
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

const modules = readdirSync(SOURCE, { recursive: true, withFileTypes: true })
  .filter((entry) => entry.isFile() && /\.[cm]?[jt]sx?$/.test(entry.name))
  .map((entry) => relative(SOURCE, join(entry.parentPath, entry.name)));

const readers = (read: (module: string) => string) =>
  modules.filter((module) => imports(read(module)).some((name) => FILE_MODULES.test(name)));

describe('the server', () => {
  it('has no module that reads files, but the listed ones', () => {
    expect(modules).toContain('server/app.ts');
    expect(readers((module) => readFileSync(join(SOURCE, module), 'utf8'))).toEqual(READS_FILES);
  });

  it.each([
    "import { readFile } from 'node:fs/promises';",
    "export * from 'fs';",
    "const fs = await import('node:fs');",
    "const fs = require('fs');",
    "const fs = process.getBuiltinModule('node:fs');",
    'const fs = await import(name);',
    "import { DatabaseSync } from 'node:sqlite';",
  ])('would see %s', (code) => {
    expect(imports(code).some((name) => FILE_MODULES.test(name))).toBe(true);
  });
});
