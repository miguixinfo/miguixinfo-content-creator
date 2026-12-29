// The page uses the tokens of the approved design, copied: this fails if they part.
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

const read = (path: string) => readFileSync(fileURLToPath(new URL(path, import.meta.url)), 'utf8');
const WEB = fileURLToPath(new URL('../../src/web/', import.meta.url));

describe('the tokens', () => {
  it('are those of the design', () => {
    expect(read('../../src/web/tokens.css')).toBe(
      read('../../../docs/design/dashboard/tokens.css'),
    );
  });

  it('are the only colours of the page', () => {
    const colours = /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i;
    expect(read('../../src/web/app.css')).not.toMatch(colours);
    expect(read('../../src/web/app.css')).toContain("@import './tokens.css';");
  });
});

describe('the page', () => {
  it('never turns text into HTML, nor styles itself in line', () => {
    const files = readdirSync(WEB, { recursive: true, withFileTypes: true }).filter((entry) =>
      entry.isFile(),
    );
    expect(files.length).toBeGreaterThan(5);
    for (const { parentPath, name } of files) {
      expect(readFileSync(join(parentPath, name), 'utf8'), name).not.toMatch(
        /dangerouslySetInnerHTML|innerHTML|outerHTML|insertAdjacentHTML|document\.write| style=\{/,
      );
    }
  });
});
