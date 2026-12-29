// One one-use link per process and one secret per link (E10-REQ-10.3).
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';

export const LINK_LIFE_MS = 60_000;
export const SESSION_LIFE_MS = 12 * 60 * 60 * 1000;

export interface Sessions {
  /** The token of the entry link. */
  readonly linkToken: string;
  /** The session secret, or null if the link is wrong, used or too old. */
  exchange(token: string): string | null;
  accepts(secret: string): boolean;
  /**
   * The second secret of the session, or null before entering. It is what a `<video>` can
   * send, in a cookie: it only reads media and is not accepted anywhere else.
   */
  mediaSecret(): string | null;
  acceptsMedia(secret: string): boolean;
  /** What must never be written. */
  secrets(): string[];
}

/** In constant time, whatever the lengths. */
function same(a: string, b: string): boolean {
  const digest = (text: string) => createHash('sha256').update(text).digest();
  return timingSafeEqual(digest(a), digest(b));
}

const random = () => randomBytes(32).toString('base64url');

export function createSessions(now: () => number = Date.now): Sessions {
  const linkToken = random();
  const born = now();
  let used = false;
  let session: { secret: string; media: string; since: number } | null = null;

  // A clock that goes back does not make anything younger than new.
  const alive = (since: number, life: number) => {
    const age = now() - since;
    return age >= 0 && age < life;
  };

  return {
    linkToken,
    secrets: () => (session ? [linkToken, session.secret, session.media] : [linkToken]),
    exchange(token) {
      if (!same(token, linkToken) || used || !alive(born, LINK_LIFE_MS)) return null;
      used = true;
      session = { secret: random(), media: random(), since: now() };
      return session.secret;
    },
    accepts(secret) {
      return (
        session !== null && same(secret, session.secret) && alive(session.since, SESSION_LIFE_MS)
      );
    },
    mediaSecret: () => session?.media ?? null,
    acceptsMedia(secret) {
      return (
        session !== null && same(secret, session.media) && alive(session.since, SESSION_LIFE_MS)
      );
    },
  };
}
