// Only what the page shows leaves the server, whatever `mcc` answers: nothing of the disk,
// of the permissions, of the money or of the credentials.
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { ROUTES } from '../../src/server/orders.js';
import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel, type Panel } from '../support/panel.js';

// As `mcc` writes them: another one would not be asked about.
const RENDER = `rnd_${'1'.repeat(26)}`;

const SECRET = 'must-not-leave';
const extra = { path: `/home/${SECRET}`, extra: SECRET };

interface Case {
  query: string;
  given: unknown;
  kept: unknown;
  /** The address asked, if the route has a part that changes. */
  path?: string;
  /** `data` of an order that fails, if it is not `kept`. */
  failed?: unknown;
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
  '/api/videos/:id': {
    path: `/api/videos/vid_${'1'.repeat(26)}`,
    query: '?project=uno',
    // The fake answers the same to `video show` and to `asset resolve`.
    given: {
      video: {
        id: 'vid_1',
        title: 'Uno',
        status: 'approved',
        project_id: SECRET,
        renders: [
          {
            render_id: RENDER,
            version: 1,
            kind: 'final',
            duration_s: 2,
            path: SECRET,
            sha256: SECRET,
          },
        ],
        approval: { render_id: RENDER, sha256: SECRET, source: SECRET },
        decisions: [{ source: SECRET }],
        facts: [SECRET],
      },
      created_at: '2026-12-24T10:00:00Z',
      frame_rate: '30',
      ...extra,
    },
    kept: {
      video_id: 'vid_1',
      title: 'Uno',
      status: 'approved',
      versions: [
        {
          render_id: RENDER,
          version: 1,
          kind: 'final',
          duration_s: 2,
          created_at: '2026-12-24T10:00:00Z',
          frame_rate: '30',
          approved: true,
          latest_final: true,
        },
      ],
    },
    // A video that cannot be read has no data at all.
    failed: null,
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
      const { path = route, query, given, kept, failed } = CASES[route] as Case;
      const shown = exit !== 0 && failed !== undefined ? failed : kept;
      const answer = {
        ...(JSON.parse(envelope(exit)) as Record<string, unknown>),
        data: given,
        warnings: [{ code: 'SOME_WARNING', message: 'Aviso' }],
      };
      mcc.plan({ exit, stdout: JSON.stringify(answer) });

      const reply = await panel.send(`${path}${query}`, { headers: session });

      expect(reply.status).toBe(exit === 0 ? 200 : 404);
      expect(reply.headers['x-mcc-exit-code']).toBe(String(exit));
      expect(JSON.parse(reply.body)).toStrictEqual({ ...answer, data: shown });
      expect(reply.body).not.toContain(SECRET);
    },
  );
});
