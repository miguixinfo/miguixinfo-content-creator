// @vitest-environment jsdom
// How the page enters with the link, and what it shows before it has anything.
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Api } from '../../src/web/api.js';
import { App } from '../../src/web/App.js';
import { enter, STORAGE_KEY, type Browser } from '../../src/web/session.js';

afterEach(() => {
  cleanup();
  sessionStorage.clear();
});

function browser(hash: string, reply: () => Promise<Response>) {
  const given = {
    hash,
    clearHash: vi.fn(),
    storage: sessionStorage,
    request: vi.fn(reply),
  };
  return given satisfies Browser;
}

const granted = async () => Response.json({ secret: 'granted' });

describe('entering', () => {
  it('exchanges the link for a session and takes it out of the address', async () => {
    const page = browser('#t=link', granted);

    expect(await enter(page)).toBe(true);
    expect(page.clearHash).toHaveBeenCalledOnce();
    expect(page.request).toHaveBeenCalledWith('/api/session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{"token":"link"}',
    });
    expect(sessionStorage.getItem(STORAGE_KEY)).toBe('granted');
    expect(document.cookie).toBe('');
  });

  it('keeps the session on reload, and has none without a link', async () => {
    expect(await enter(browser('', granted))).toBe(false);
    sessionStorage.setItem(STORAGE_KEY, 'kept');
    const reload = browser('', granted);

    expect(await enter(reload)).toBe(true);
    expect(reload.request).not.toHaveBeenCalled();
  });

  it.each([
    ['refused', async () => new Response('{}', { status: 401 })],
    ['unanswered', async () => Promise.reject(new Error('down'))],
  ])('has no session if the link is %s', async (_, reply) => {
    sessionStorage.setItem(STORAGE_KEY, 'of another process');

    expect(await enter(browser('#t=link', reply))).toBe(false);
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
  });
});

describe('the page', () => {
  const api: Api = async () => new Promise(() => {});

  it('shows the name of the panel', () => {
    render(<App entering={new Promise(() => {})} api={api} />);

    expect(screen.getByRole('navigation').textContent).toContain('Panel');
    expect(screen.getByRole('heading', { level: 1 }).textContent).toContain('Cargando');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('says when there is no session', async () => {
    render(<App entering={Promise.resolve(false)} api={api} />);

    expect((await screen.findByRole('heading', { level: 1 })).textContent).toBeTruthy();
    expect(await screen.findByText('La sesión ha caducado')).toBeTruthy();
    expect(screen.getByText('SESSION_EXPIRED')).toBeTruthy();
    expect(screen.queryByRole('navigation')).toBeNull();
  });
});
