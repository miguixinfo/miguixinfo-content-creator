// The fields that the panel reads of each order, against the real `mcc` (`data` has no
// schema). The example store is made here with `mcc`: nothing of it is in git.
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import type {
  AccountData,
  Envelope,
  Page,
  ProjectData,
  ProjectItem,
  VideoDetail,
  VideoItem,
} from '../../src/shared/api.js';
import { startPanel, type Panel } from '../support/panel.js';

const ROOT = fileURLToPath(new URL('../../../', import.meta.url));
// The same `mcc` that the panel launches by default.
const MCC = join(ROOT, '.venv/bin/mcc');

const folder = mkdtempSync(join(tmpdir(), 'panel-store-'));
const env = {
  PATH: process.env.PATH,
  HOME: join(folder, 'home'),
  MCC_CONTENT_ROOT: join(folder, 'store'),
  MCC_STATE_DIR: join(folder, 'state'),
};
let panel: Panel;
let session: Record<string, string>;

function mcc(...args: string[]): { data: Record<string, unknown> } {
  let output: string;
  try {
    output = execFileSync(MCC, args, { env, encoding: 'utf8' });
  } catch (error) {
    // The envelope says why.
    const { stdout } = error as { stdout: string };
    throw new Error(`mcc ${args.join(' ')}: ${stdout}`, { cause: error });
  }
  return JSON.parse(output) as { data: Record<string, unknown> };
}

async function get<Data>(path: string) {
  const reply = await panel.send(path, { headers: session });
  const body = JSON.parse(reply.body) as Envelope;
  return {
    status: reply.status,
    exit: reply.headers['x-mcc-exit-code'],
    body,
    data: body.data as Data,
  };
}

const RENDER = `rnd_${'1'.repeat(26)}`;

/**
 * A render and a publication for a video. The account is made with `mcc`; the two entries
 * cannot be made without a browser, real footage and an account enabled by hand, so they
 * are written here.
 */
function publish(project: string, folderName: string) {
  const video = join(env.MCC_CONTENT_ROOT, `projects/${project}/videos/${folderName}`);
  const manifest = join(video, 'video.json');
  const read = JSON.parse(readFileSync(manifest, 'utf8')) as Record<string, unknown>;
  const render = {
    render_id: RENDER,
    kind: 'preview',
    version: 1,
    path: 'renders/v001.mp4',
    sha256: '0'.repeat(64),
    duration_s: 12.5,
  };
  writeFileSync(manifest, JSON.stringify({ ...read, renders: [render] }));
  const zone = ['--timezone', 'Europe/Madrid', '--credential-ref', 'EXAMPLE_REF'];
  mcc('account', 'create', 'cuenta-uno', '--platform', 'youtube', '--handle', 'prueba', ...zone);
  mkdirSync(join(video, 'publications'), { recursive: true });
  writeFileSync(
    join(video, 'publications/cuenta-uno.json'),
    JSON.stringify({ schema_version: 1, video_id: read.id, account_id: 'cuenta-uno' }),
  );
}

beforeAll(async () => {
  mkdirSync(env.HOME);
  mkdirSync(env.MCC_CONTENT_ROOT);
  for (const project of ['uno', 'dos', 'vacio']) {
    mcc('project', 'create', project, '--kind', 'generated');
  }
  for (const [slug, project] of [
    ['a', 'uno'],
    ['b', 'uno'],
    ['c', 'dos'],
  ] as const) {
    mcc('video', 'create', slug, '--project', project, '--date', '20261224');
  }
  publish('uno', '20261224-a');
  mcc('project', 'add-account', 'uno', 'cuenta-uno', '--actor', 'owner');
  // No `mccCommand`: the one the panel looks for by itself.
  panel = await startPanel({ env });
  session = await panel.enter();
}, 120_000);

afterAll(async () => {
  await panel?.close();
  rmSync(folder, { recursive: true, force: true });
});

describe('what the panel reads', () => {
  it('of project list', async () => {
    const { status, exit, data } = await get<Page<ProjectItem>>('/api/projects');

    expect([status, exit]).toEqual([200, '0']);
    expect(data.next_cursor).toBeNull();
    expect(data.items.map((item) => item.project_id)).toEqual(['dos', 'uno', 'vacio']);
    expect(Object.keys(data).sort()).toEqual(['items', 'next_cursor']);
    for (const item of data.items) {
      expect(Object.keys(item).sort()).toEqual(['name', 'project_id', 'status']);
    }
    expect(data.items[0]).toEqual({ project_id: 'dos', name: 'dos', status: 'active' });
  });

  it('of the accounts of a project', async () => {
    const project = await get<ProjectData>('/api/project?project=uno');
    const account = await get<AccountData>('/api/account?account=cuenta-uno');

    expect([project.status, account.status]).toEqual([200, 200]);
    expect(project.data).toStrictEqual({ project: { accounts: ['cuenta-uno'] } });
    expect(account.data).toStrictEqual({ account: { handle: 'prueba' } });
  });

  it('of video list, of one project and page by page', async () => {
    const first = await get<Page<VideoItem>>('/api/videos?project=uno&limit=1');

    expect(first.status).toBe(200);
    expect(first.data.items).toHaveLength(1);
    expect(Object.keys(first.data).sort()).toEqual(['items', 'next_cursor']);
    expect(first.data.items[0]).toStrictEqual({
      video_id: expect.stringMatching(/^vid_/),
      title: 'a',
      kind: 'generated',
      status: 'idea',
      latest_render: { version: 1, duration_s: 12.5 },
    });
    const cursor = first.data.next_cursor;
    expect(cursor).toEqual(expect.any(String));

    const next = await get<Page<VideoItem>>(`/api/videos?project=uno&limit=1&cursor=${cursor}`);

    expect(next.data.items.map((item) => [item.title, item.latest_render])).toEqual([['b', null]]);
    expect(next.data.next_cursor).toBeNull();

    // The page asks for what is left all at once, with the cursor of a smaller page.
    const rest = await get<Page<VideoItem>>(`/api/videos?project=uno&limit=500&cursor=${cursor}`);

    expect(rest.data).toStrictEqual(next.data);
  });

  it('of a project without videos', async () => {
    expect((await get('/api/videos?project=vacio')).data).toEqual({ items: [], next_cursor: null });
  });

  it('of a warning about a video that cannot be read', async () => {
    const broken = join(env.MCC_CONTENT_ROOT, 'projects/dos/videos/20261224-c/video.json');
    writeFileSync(broken, '{');

    const { status, body } = await get('/api/videos?project=dos');

    expect(status).toBe(200);
    expect(body.warnings).toMatchObject([{ code: 'MANIFEST_INVALID' }]);
  });

  it('of an order that fails', async () => {
    const { status, exit, body } = await get('/api/videos?project=no-existe');

    expect([status, exit]).toEqual([404, '4']);
    expect(body.error).toMatchObject({
      code: 'PROJECT_NOT_FOUND',
      message: expect.any(String),
      hint: expect.any(String),
    });
  });
});

// Last, so that the project it adds is not in the lists of the tests above.
describe('what the screen of a video reads', () => {
  const CONTENT = 'bytes of a render';
  const IMPORTED = `rnd_${'3'.repeat(26)}`;
  const MADE = `rnd_${'4'.repeat(26)}`;
  let id: string;
  let cookie: string;

  beforeAll(async () => {
    mcc('project', 'create', 'medios', '--kind', 'generated');
    const made = mcc('video', 'create', 'e', '--project', 'medios', '--date', '20261224');
    id = (made.data['video'] as { id: string }).id;
    const video = join(env.MCC_CONTENT_ROOT, 'projects/medios/videos/20261224-e');
    const render = (render_id: string, version: number) => ({
      render_id,
      version,
      kind: 'final',
      path: `renders/v00${version}.mp4`,
      sha256: '0'.repeat(64),
      duration_s: 2,
    });
    const manifest = join(video, 'video.json');
    const read = JSON.parse(readFileSync(manifest, 'utf8')) as Record<string, unknown>;
    const renders = [render(IMPORTED, 1), render(MADE, 2)];
    writeFileSync(manifest, JSON.stringify({ ...read, renders }));
    mkdirSync(join(video, 'renders'), { recursive: true });
    writeFileSync(join(video, 'renders/v001.mp4'), CONTENT);
    writeFileSync(join(video, 'renders/v002.mp4'), CONTENT);
    writeFileSync(
      join(video, 'renders/v002.json'),
      JSON.stringify({ render_id: MADE, created_at: '2026-12-24T10:00:00Z', fps: 30 }),
    );
    // A panel of its own: the link of the other one is spent.
    await panel.close();
    panel = await startPanel({ env });
    const entered = await panel.exchange();
    session = { 'x-mcc-session': (JSON.parse(entered.body) as { secret: string }).secret };
    cookie = String(entered.headers['set-cookie']?.[0]).split(';')[0] ?? '';
  }, 120_000);

  it('of video show and asset resolve', async () => {
    const { status, data } = await get<VideoDetail>(`/api/videos/${id}?project=medios`);

    expect(status).toBe(200);
    const version = { kind: 'final', duration_s: 2, approved: false };
    expect(data).toStrictEqual({
      video_id: id,
      title: 'e',
      status: 'idea',
      versions: [
        {
          ...version,
          render_id: MADE,
          version: 2,
          created_at: '2026-12-24T10:00:00Z',
          frame_rate: '30',
          latest_final: true,
        },
        {
          ...version,
          render_id: IMPORTED,
          version: 1,
          created_at: null,
          frame_rate: null,
          latest_final: false,
        },
      ],
    });
  });

  it('of config show and asset resolve, to serve a render', async () => {
    const reply = await panel.send(`/media/${MADE}?project=medios`, { headers: { cookie } });

    expect([reply.status, reply.body]).toEqual([200, CONTENT]);
    const elsewhere = await panel.send(`/media/${MADE}?project=uno`, { headers: { cookie } });
    expect(elsewhere.status).toBe(404);
    expect(elsewhere.body).toContain('MEDIA_NOT_FOUND');
  });
});
