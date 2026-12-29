// Writes `src/shared/generated/` from the contracts in `schemas/` (AD-8). `npm run types`.
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

import { compile } from 'json-schema-to-typescript';

// Only the contracts that the panel reads.
export const SCHEMAS = ['cli-envelope', 'project', 'video'];

const schemaFolder = new URL('../../schemas/', import.meta.url);
export const outputFolder = new URL('../src/shared/generated/', import.meta.url);

/** The schema as it is compiled. */
export function prepare(name, schema) {
  // In the envelope, `oneOf` only ties `ok` to `error`; with it the fields would be lost.
  // In any other schema it says what a field may be, and stays.
  if (name !== 'cli-envelope') return schema;
  const rest = { ...schema };
  delete rest.oneOf;
  return rest;
}

/** The text of each generated file, by its name. */
export async function generate() {
  const files = {};
  for (const name of SCHEMAS) {
    const source = await readFile(new URL(`${name}.schema.json`, schemaFolder), 'utf8');
    const schema = prepare(name, JSON.parse(source));
    files[`${name}.ts`] = await compile(schema, name, {
      bannerComment: `// Generated from schemas/${name}.schema.json by \`npm run types\`. Do not edit.`,
      style: { singleQuote: true, printWidth: 100 },
    });
  }
  return files;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  for (const [name, text] of Object.entries(await generate())) {
    await writeFile(new URL(name, outputFolder), text);
  }
}
