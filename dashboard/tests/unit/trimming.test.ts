// Only what the page shows leaves the server, whatever `mcc` answers: nothing of the disk,
// of the permissions, of the money or of the credentials.
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { DECISION_ROUTES, ROUTES } from '../../src/server/orders.js';
import { envelope, fakeMcc } from '../support/fake.js';
import { startPanel, type Panel } from '../support/panel.js';

// As `mcc` writes them: another one would not be asked about.
const RENDER = `rnd_${'1'.repeat(26)}`;

const SECRET = 'must-not-leave';
const SHA256 = `a3f9${'0'.repeat(57)}c21`;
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
  '/api/queue': {
    query: '',
    given: {
      items: [
        {
          project_id: 'uno',
          video_id: 'vid_1',
          title: 'Uno',
          status: 'review',
          revision: 3,
          latest_render: {
            kind: 'preview',
            version: 1,
            duration_s: 2,
            render_id: SECRET,
            ...extra,
          },
          ...extra,
        },
      ],
      next_cursor: null,
    },
    kept: {
      items: [
        {
          project_id: 'uno',
          video_id: 'vid_1',
          title: 'Uno',
          latest_render: { kind: 'preview', version: 1, duration_s: 2 },
        },
      ],
      next_cursor: null,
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
        kind: 'generated',
        status: 'approved',
        project_id: SECRET,
        renders: [
          {
            render_id: RENDER,
            version: 1,
            kind: 'final',
            duration_s: 2,
            path: SECRET,
            sha256: SHA256,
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
      kind: 'generated',
      status: 'approved',
      rejection: null,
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
          parent_render_id: null,
          fingerprint: 'a3f9…c21',
        },
      ],
    },
    // A video that cannot be read has no data at all.
    failed: null,
  },
  '/api/videos/:id/preflight': {
    path: `/api/videos/vid_${'1'.repeat(26)}/preflight`,
    query: '?project=uno&account=cuenta-uno',
    given: {
      ready: false,
      impediments: [{ code: 'project_paused', detail: 'pausado', ...extra }],
      violations: [{ rule: 'duration', limit: '90 s', measured: '91 s', ...extra }],
      publication: {
        publication_id: SECRET,
        status: 'scheduled',
        scheduled_at: '2026-12-24T10:00:00Z',
        render_id: SECRET,
        sha256: SHA256,
      },
      ...extra,
    },
    kept: {
      ready: false,
      impediments: [{ code: 'project_paused', detail: 'pausado' }],
      violations: [{ rule: 'duration', limit: '90 s', measured: '91 s' }],
      publication: { status: 'scheduled', scheduled_at: '2026-12-24T10:00:00Z' },
    },
  },
};

/** The bodies of the decisions, which all answer the same. */
const BODIES: Record<string, object> = {
  '/api/videos/:id/approve': { project: 'uno', render: RENDER },
  '/api/videos/:id/reject': { project: 'uno', reason: 'Largo' },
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
      expect(reply.body).not.toContain(SHA256);
    },
  );

  it('has a body for every decision', () => {
    expect(Object.keys(BODIES)).toEqual(DECISION_ROUTES);
  });

  it.each(DECISION_ROUTES)('of %s is only whether it has changed something', async (route) => {
    const video = { id: 'vid_1', approval: { source: SECRET }, ...extra };
    mcc.plan({ stdout: envelope(0, { changed: true, video, path: SECRET }) });

    const reply = await panel.send(route.replace(':id', `vid_${'1'.repeat(26)}`), {
      method: 'POST',
      headers: { ...session, origin: panel.origin, 'content-type': 'application/json' },
      body: JSON.stringify(BODIES[route]),
    });

    expect(reply.status).toBe(200);
    expect((JSON.parse(reply.body) as { data: unknown }).data).toEqual({ changed: true });
  });

  it('of what would stop a send has no path of the disk, whatever names it', async () => {
    const impediments = [
      { code: 'video_manifest_missing', detail: '/store/projects/ajeno/videos/a/publications' },
      { code: 'publication_unreadable', detail: 'No válida «projects/ajeno/cuenta.json»' },
      { code: 'not_scheduled', detail: 'está en draft' },
    ];
    const answer = JSON.parse(envelope(5)) as { error: object };
    const data = { ready: false, impediments, violations: [], publication: null };
    const error = { ...answer.error, details: { impediments } };
    mcc.plan({ exit: 5, stdout: JSON.stringify({ ...answer, data, error }) });
    const { path, query } = CASES['/api/videos/:id/preflight'] as Case;

    const reply = await panel.send(`${path}${query}`, { headers: session });

    expect(reply.body).not.toContain('ajeno');
    const body = JSON.parse(reply.body) as { data: unknown };
    expect(body.data).toEqual({
      ...data,
      impediments: [
        { code: 'video_manifest_missing', detail: '' },
        { code: 'publication_unreadable', detail: '' },
        { code: 'not_scheduled', detail: 'está en draft' },
      ],
    });
  });
});
