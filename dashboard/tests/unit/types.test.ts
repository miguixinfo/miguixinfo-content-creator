// The types come from `schemas/` (AD-8): `npm run types` writes them again.
import { readdirSync, readFileSync } from 'node:fs';

import { describe, expect, it } from 'vitest';

import { generate, outputFolder, prepare } from '../../scripts/generate-types.mjs';

describe('the generated types', () => {
  it('lose `oneOf` only in the envelope', () => {
    const schema = { type: 'object', oneOf: [] };

    expect(prepare('cli-envelope', schema)).toEqual({ type: 'object' });
    expect(prepare('video', schema)).toEqual(schema);
  });

  it('are up to date with the contracts', async () => {
    const expected = await generate();

    expect(readdirSync(outputFolder).sort()).toEqual(Object.keys(expected).sort());
    for (const [name, text] of Object.entries(expected)) {
      expect(readFileSync(new URL(name, outputFolder), 'utf8'), name).toBe(text);
    }
  });
});
