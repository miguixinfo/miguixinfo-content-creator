// Closing the panel: the `mcc` it launched is in a group of its own, so Ctrl+C does not
// reach it by itself.
import { EventEmitter } from 'node:events';

import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { fakeMcc } from '../support/fake.js';
import { alive } from '../support/processes.js';
import { startPanel } from '../support/panel.js';

let mcc: ReturnType<typeof fakeMcc>;
beforeEach(() => (mcc = fakeMcc({ hang: true, child: true })));
afterEach(() => mcc.remove());

class FakeProcess extends EventEmitter {
  readonly pid = 4321;
  readonly killed: [number, string][] = [];
  kill(pid: number, signal: string) {
    this.killed.push([pid, signal]);
    return true;
  }
}

describe.each(['SIGINT', 'SIGTERM', 'SIGHUP'] as const)('on %s', (signal) => {
  it('the panel ends what it launched and then itself', async () => {
    const target = new FakeProcess();
    let spent: AbortSignal | undefined;
    const panel = await startPanel({
      mccCommand: mcc.command,
      signals: target,
      open: async (_, given) => {
        spent = given;
        return true;
      },
    });
    const session = await panel.enter();
    const asked = Array.from({ length: 6 }, () =>
      panel.send('/api/projects', { headers: session }).catch(() => null),
    );
    await expect.poll(() => mcc.calls().filter((call) => call.event === 'child').length).toBe(4);
    const pids = mcc.calls().flatMap((call) => (call.event === 'child' ? [call.pid ?? 0] : []));
    const launched = mcc.calls().length;

    target.emit(signal, signal);
    await Promise.all(asked);

    for (const pid of pids) await expect.poll(() => alive(pid)).toBe(false);
    // What was waiting is not launched.
    expect(mcc.calls()).toHaveLength(launched);
    expect(spent?.aborted).toBe(true);
    expect(panel.server.listening).toBe(false);
    expect(target.killed).toEqual([[4321, signal]]);
    for (const name of ['SIGINT', 'SIGTERM', 'SIGHUP']) expect(target.listenerCount(name)).toBe(0);
    await panel.close();
  });
});

describe('the entry file', () => {
  it('is discarded once the link has been exchanged', async () => {
    let spent: AbortSignal | undefined;
    const panel = await startPanel({
      open: async (_, given) => {
        spent = given;
        return true;
      },
    });

    await panel.exchange('wrong');
    expect(spent?.aborted).toBe(false);
    await panel.exchange();
    expect(spent?.aborted).toBe(true);
    await panel.close();
  });

  it('is discarded when the panel closes', async () => {
    let spent: AbortSignal | undefined;
    const panel = await startPanel({
      open: async (_, given) => {
        spent = given;
        return true;
      },
    });

    await panel.close();

    expect(spent?.aborted).toBe(true);
  });
});
