// E10-REQ-10.3: the entry link works once and for 60 seconds, with a fake clock.
import { describe, expect, it } from 'vitest';

import { createSessions } from '../../src/server/session.js';
import { startPanel } from '../support/panel.js';

function clock() {
  let now = 1_000_000;
  return { now: () => now, pass: (seconds: number) => (now += seconds * 1000) };
}

describe('the entry link', () => {
  it('works once', () => {
    const sessions = createSessions(clock().now);

    const secret = sessions.exchange(sessions.linkToken);

    expect(secret).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(secret).not.toBe(sessions.linkToken);
    expect(sessions.exchange(sessions.linkToken)).toBeNull();
    expect(sessions.accepts(secret ?? '')).toBe(true);
  });

  it.each([
    [59, true],
    [60, false],
    [61, false],
    [-1, false],
  ])('used after %i seconds, works: %s', (seconds, works) => {
    const time = clock();
    const sessions = createSessions(time.now);
    time.pass(seconds);

    expect(sessions.exchange(sessions.linkToken) !== null).toBe(works);
  });

  it('is not spent by a wrong token', () => {
    const sessions = createSessions(clock().now);

    expect(sessions.exchange('wrong')).toBeNull();
    expect(sessions.exchange(sessions.linkToken)).not.toBeNull();
  });

  it('is not the session, and nothing is before entering', () => {
    const sessions = createSessions(clock().now);

    expect(sessions.accepts(sessions.linkToken)).toBe(false);
    expect(sessions.accepts('')).toBe(false);
  });

  it('gives a secret of its own to each process', () => {
    const [one, two] = [createSessions(), createSessions()];
    const secret = one.exchange(one.linkToken) ?? '';

    expect(one.linkToken).not.toBe(two.linkToken);
    expect(two.accepts(secret)).toBe(false);
  });

  it('ends the session at 12 hours', () => {
    const time = clock();
    const sessions = createSessions(time.now);
    const secret = sessions.exchange(sessions.linkToken) ?? '';

    time.pass(12 * 3600 - 1);
    expect(sessions.accepts(secret)).toBe(true);
    time.pass(1);
    expect(sessions.accepts(secret)).toBe(false);
  });

  it('has a second secret, for media, with the same end', () => {
    const time = clock();
    const sessions = createSessions(time.now);
    expect(sessions.mediaSecret()).toBeNull();
    expect(sessions.acceptsMedia('')).toBe(false);
    const secret = sessions.exchange(sessions.linkToken) ?? '';
    const media = sessions.mediaSecret() ?? '';

    expect(media).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(media).not.toBe(secret);
    expect(sessions.secrets()).toContain(media);
    expect([sessions.acceptsMedia(media), sessions.accepts(media)]).toEqual([true, false]);
    expect(sessions.acceptsMedia(secret)).toBe(false);
    time.pass(12 * 3600);
    expect(sessions.acceptsMedia(media)).toBe(false);
  });

  it('is refused by the panel the second time', async () => {
    const panel = await startPanel();

    const [first, second] = [await panel.exchange(), await panel.exchange()];
    await panel.close();

    expect(first.status).toBe(200);
    expect(second.status).toBe(401);
    expect(JSON.parse(second.body)).toMatchObject({ error: { code: 'LINK_REFUSED' } });
  });
});
