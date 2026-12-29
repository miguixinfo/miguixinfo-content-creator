// E10-REQ-10.4: the session secret is in no output, address or environment.
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeMcc } from '../support/fake.js';
import { startPanel, type Reply } from '../support/panel.js';

afterEach(() => vi.restoreAllMocks());

describe('a whole session with errors in it', () => {
  it('never writes the secret nor hands it to mcc', async () => {
    const written: string[] = [];
    const keep = (...parts: unknown[]) => {
      written.push(parts.map(String).join(' '));
      return true;
    };
    for (const stream of [process.stdout, process.stderr]) {
      vi.spyOn(stream, 'write').mockImplementation(keep);
    }
    for (const method of ['log', 'info', 'warn', 'error', 'debug'] as const) {
      vi.spyOn(console, method).mockImplementation(keep);
    }
    const mcc = fakeMcc();
    const panel = await startPanel({ mccCommand: mcc.command });
    const session = await panel.enter();
    const secret = session['x-mcc-session'] ?? '';
    const replies: Reply[] = [];
    const ask = async (path: string, headers: Record<string, string> = session) =>
      replies.push(await panel.send(path, { headers }));

    await ask('/api/projects');
    mcc.plan({ exit: 1 });
    await ask('/api/videos?project=uno');
    mcc.plan({ stdout: 'Traceback' });
    await ask('/api/videos?project=uno');
    await ask(`/api/videos?project=uno&cursor=${secret}&extra=1`);
    await ask(`/api/unknown/${secret}`);
    await ask('/api/projects', { ...session, origin: 'http://evil.test' });
    await ask('/api/projects', { ...session, host: 'evil.test' });
    replies.push(await panel.exchange());
    await panel.close();
    const calls = mcc.calls();
    mcc.remove();
    vi.restoreAllMocks();

    expect(secret).toHaveLength(43);
    expect(replies.length).toBeGreaterThan(7);
    expect(calls.filter((call) => call.event === 'start').length).toBe(3);
    const seen = [...written, ...panel.said, ...panel.links, JSON.stringify(replies)];
    expect(seen.join('\n')).not.toContain(secret);
    expect(JSON.stringify(calls)).not.toContain(secret);
    expect(JSON.stringify(process.env)).not.toContain(secret);
  });
});
