// The session of the page: the secret lives in `sessionStorage`, never in a cookie.
import { LINK_PARAMETER, type SessionGrant } from '../shared/api.js';

export const STORAGE_KEY = 'mcc-session';
/** The project that was chosen, to stay on it when the page is loaded again. */
export const PROJECT_KEY = 'mcc-project';
/** The section that was open, for the same. */
export const SECTION_KEY = 'mcc-section';

export interface Browser {
  hash: string;
  /** Takes the token out of the address bar and of the history. */
  clearHash: () => void;
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
  request: typeof fetch;
}

/** Whether the page has a session, exchanging the entry link for one if it brings it. */
export async function enter({ hash, clearHash, storage, request }: Browser): Promise<boolean> {
  const token = new URLSearchParams(hash.slice(1)).get(LINK_PARAMETER);
  if (token === null) return storage.getItem(STORAGE_KEY) !== null;
  clearHash();
  storage.removeItem(STORAGE_KEY);
  try {
    const response = await request('/api/session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token }),
    });
    if (!response.ok) return false;
    const { secret } = (await response.json()) as SessionGrant;
    storage.setItem(STORAGE_KEY, secret);
    return true;
  } catch {
    return false;
  }
}
