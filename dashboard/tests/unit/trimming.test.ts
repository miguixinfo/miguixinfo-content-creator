// Only what the page shows leaves the server, whatever `mcc` answers: nothing of the disk,
// of the permissions, of the money or of the credentials.
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { ROUTES } from '../../src/server/orders.js';
import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel, type Panel } from '../support/panel.js';

const SECRET = 'must-not-leave';
const extra = { path: `/home/${SECRET}`, extra: SECRET };

interface Case {
  query: string;
  given: unknown;
  kept: unknown;
}

const CASES: Record<string, Case> = {
  '/api/projects': {
    query: '',
    given: {
      items: [
        { project_id: 'uno', name: 'Uno', status: 'paused', kind: SECRET, niche: SECRET, ...extra },
      ],
      next_cursor: null,
      ...extra,
    },
    kept: { items: [{ project_id: 'uno', name: 'Uno', status: 'paused' }], next_cursor: null },
  },
  '/api/project': {
    query: '?project=uno',
    given: {
      project: {
        project_id: 'uno',
        accounts: ['cuenta-uno'],
        authorizations: [{ source: SECRET }],
        budgets: [{ source: SECRET }],
        excluded_topics: [SECRET],
        ...extra,
      },
      ...extra,
    },
    kept: { project: { accounts: ['cuenta-uno'] } },
  },
  '/api/account': {
    query: '?account=cuenta-uno',
    given: {
      account: {
        handle: 'prueba',
        credential_ref: SECRET,
        credential_status: SECRET,
        publishing: { runner: SECRET },
        ...extra,
      },
      ...extra,
    },
    kept: { account: { handle: 'prueba' } },
  },
  '/api/videos': {
    query: '?project=uno',
    given: {
      items: [
        {
          video_id: 'vid_1',
          title: 'Uno',
          kind: 'generated',
          status: 'idea',
          latest_render: { version: 1, duration_s: 2, render_id: SECRET, ...extra },
          accounts: [SECRET],
          ...extra,
        },
        // Not what the field should be: it does not pass either.
        { video_id: 'vid_2', title: { ...extra }, latest_render: null },
      ],
      next_cursor: 'YWJj',
    },
    kept: {
      items: [
        {
          video_id: 'vid_1',
          title: 'Uno',
          kind: 'generated',
          status: 'idea',
          latest_render: { version: 1, duration_s: 2 },
        },
        { video_id: 'vid_2', latest_render: null },
      ],
      next_cursor: 'YWJj',
    },
  },
};

const mcc = fakeMcc();
let panel: Panel;
let session: Record<string, string>;

beforeAll(async () => {
  panel = await startPanel({ mccCommand: mcc.command });
  session = await panel.enter();
});

afterAll(async () => {
  await panel.close();
  mcc.remove();
});

describe('what leaves the server', () => {
  it('has a case for every route', () => {
    expect(Object.keys(CASES)).toEqual(ROUTES);
  });

  // An order that fails can carry data too.
  it.each(ROUTES.flatMap((route) => [[route, 0] as const, [route, 4] as const]))(
    'of %s, with exit code %i, is only what the page shows',
    async (route, exit) => {
      const { query, given, kept } = CASES[route] as Case;
      const answer = {
        ...(JSON.parse(envelope(exit)) as Record<string, unknown>),
        data: given,
        warnings: [{ code: 'SOME_WARNING', message: 'Aviso' }],
      };
      mcc.plan({ exit, stdout: JSON.stringify(answer) });

      const reply = await panel.send(`${route}${query}`, { headers: session });

      expect(reply.status).toBe(exit === 0 ? 200 : 404);
      expect(reply.headers['x-mcc-exit-code']).toBe(String(exit));
      expect(JSON.parse(reply.body)).toStrictEqual({ ...answer, data: kept });
      expect(reply.body).not.toContain(SECRET);
    },
  );
});
