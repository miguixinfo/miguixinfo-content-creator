// Every test runs with a temporary folder of its own, and has to leave it empty.
import { mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export default function setup() {
  const before = process.env.TMPDIR;
  const folder = mkdtempSync(join(tmpdir(), 'panel-tests-'));
  process.env.TMPDIR = folder;
  return () => {
    // Tools keep their own caches there; the folders of the tests and of the panel do not.
    const left = readdirSync(folder).filter((name) =>
      /^(fake-mcc|web|opener|panel-store|mcc-panel|smoke)-/.test(name),
    );
    rmSync(folder, { recursive: true, force: true });
    if (before === undefined) delete process.env.TMPDIR;
    else process.env.TMPDIR = before;
    if (left.length > 0) {
      process.exitCode = 1;
      throw new Error(`The tests left folders behind: ${left.join(', ')}`);
    }
  };
}
