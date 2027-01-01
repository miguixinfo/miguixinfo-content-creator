// The closed list of what a request can make `mcc` do, and of what comes back. The browser
// sends identifiers, never paths or orders (AD-25, E10-REQ-10.5).

import type { Envelope } from '../shared/api.js';

// As `mcc` writes them, projects and accounts alike: none of them can start with `-` and be taken for an option.
const PROJECT_ID = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const PROJECT_ID_LENGTH = 64;
const LIMIT = /^[1-9][0-9]{0,2}$/;
const MAX_LIMIT = 500;
const CURSOR = /^[A-Za-z0-9][A-Za-z0-9_-]{0,399}={0,2}$/;
// Identifiers as `mcc` makes them: a prefix and a ULID.
const VIDEO_ID = /^vid_[0-9A-HJKMNP-TV-Z]{26}$/;
const RENDER_ID = /^rnd_[0-9A-HJKMNP-TV-Z]{26}$/;
// The only routes with a part that changes, and the names they have in the lists.
const ONE_VIDEO = '/api/videos/:id';
const PREFLIGHT = `${ONE_VIDEO}/preflight`;
const APPROVE = `${ONE_VIDEO}/approve`;
const REJECT = `${ONE_VIDEO}/reject`;
const TRIM = `${ONE_VIDEO}/trim`;
const OF_ONE_VIDEO = /^\/api\/videos\/([^/]+)(\/[a-z]+)?$/;
// Where Miguel says that he approved it: it stays in the approval.
const SOURCE = 'panel';
const REASON_LENGTH = 2000;
// Of a text, lines and tabs; no other control character, which no keyboard writes.
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/;

// Seconds, to the millisecond: no sign, so that none can be taken for an option.
const SECONDS = /^[0-9]{1,5}(\.[0-9]{1,3})?$/;

type Parameters = Readonly<Record<string, string>>;

/** What is kept of a field: a value or a list of values, a list of objects, or an object. */
type Kept = 'value' | readonly [Kept] | { readonly [field: string]: Kept };

interface Order {
  /** The arguments of `mcc`, or null if a value is not what it has to be. */
  args: (given: Parameters) => string[] | null;
  parameters: readonly string[];
  /** The only fields of `data` that leave the server: the ones that the page shows. */
  data: Kept;
}

export function isRenderId(value: string): boolean {
  return RENDER_ID.test(value);
}

export function isProjectId(value: string): boolean {
  return value.length <= PROJECT_ID_LENGTH && PROJECT_ID.test(value);
}

/** `mcc project show` or `mcc account show`, of the identifier in the parameter of that name. */
function show(noun: 'project' | 'account', data: Kept): Order {
  return {
    data,
    parameters: [noun],
    args: (given) => {
      const id = given[noun];
      return id !== undefined && isProjectId(id) ? [noun, 'show', id] : null;
    },
  };
}

/** `limit` and `cursor` of a list as arguments; null if one is not what it has to be. */
function paging({ limit, cursor }: Parameters): string[] | null {
  const args: string[] = [];
  if (limit !== undefined) {
    if (!LIMIT.test(limit) || Number(limit) > MAX_LIMIT) return null;
    args.push('--limit', limit);
  }
  if (cursor !== undefined) {
    if (!CURSOR.test(cursor)) return null;
    args.push('--cursor', cursor);
  }
  return args;
}

/** What only reads. */
const ORDERS: ReadonlyMap<string, Order> = new Map<string, Order>([
  [
    '/api/projects',
    {
      parameters: [],
      args: () => ['project', 'list'],
      data: {
        items: [{ project_id: 'value', name: 'value', status: 'value' }],
        next_cursor: 'value',
      },
    },
  ],
  ['/api/project', show('project', { project: { accounts: 'value' } })],
  ['/api/account', show('account', { account: { handle: 'value' } })],
  [
    '/api/videos',
    {
      data: {
        items: [
          {
            video_id: 'value',
            title: 'value',
            kind: 'value',
            status: 'value',
            latest_render: { version: 'value', duration_s: 'value' },
          },
        ],
        next_cursor: 'value',
      },
      parameters: ['project', 'limit', 'cursor'],
      args: ({ project, ...rest }) => {
        // Always one project: the library never mixes them (E10-REQ-01.3).
        if (project === undefined || !isProjectId(project)) return null;
        const page = paging(rest);
        return page && ['video', 'list', '--project', project, ...page];
      },
    },
  ],
  [
    '/api/queue',
    {
      // What waits for a decision, of every project and each with its own (E10-REQ-03.1).
      data: {
        items: [
          {
            project_id: 'value',
            video_id: 'value',
            title: 'value',
            latest_render: { kind: 'value', version: 'value', duration_s: 'value' },
          },
        ],
        next_cursor: 'value',
      },
      parameters: ['limit', 'cursor'],
      args: (given) => {
        const page = paging(given);
        return page && ['video', 'list', '--status', 'review', ...page];
      },
    },
  ],
  [
    ONE_VIDEO,
    {
      // `video show`; `versions.ts` turns its answer into these fields.
      data: {
        video_id: 'value',
        title: 'value',
        kind: 'value',
        status: 'value',
        rejection: 'value',
        versions: [
          {
            render_id: 'value',
            version: 'value',
            kind: 'value',
            duration_s: 'value',
            created_at: 'value',
            frame_rate: 'value',
            approved: 'value',
            latest_final: 'value',
            parent_render_id: 'value',
            fingerprint: 'value',
          },
        ],
      },
      parameters: ['project'],
      args: ({ project, video }) =>
        project !== undefined && isProjectId(project) && video !== undefined && VIDEO_ID.test(video)
          ? ['video', 'show', video, '--project', project]
          : null,
    },
  ],
  [
    PREFLIGHT,
    {
      // Everything that would stop a send (E10-REQ-03.5). It fails when something does, and
      // then its `data` says what.
      data: {
        ready: 'value',
        impediments: [{ code: 'value', detail: 'value' }],
        violations: [{ rule: 'value', limit: 'value', measured: 'value' }],
        publication: { status: 'value', scheduled_at: 'value' },
      },
      parameters: ['project', 'account'],
      args: ({ project, account, video }) =>
        project !== undefined &&
        isProjectId(project) &&
        account !== undefined &&
        isProjectId(account) &&
        video !== undefined &&
        VIDEO_ID.test(video)
          ? ['publish', 'preflight', video, '--project', project, '--account', account]
          : null,
    },
  ],
]);

/**
 * What changes something: each is an order that Miguel has asked for with a button. Its
 * parameters come in the body, all of them and no other. None grants a permission, nor
 * schedules, nor publishes (INV-6.15).
 */
const DECISIONS: ReadonlyMap<string, Order> = new Map<string, Order>([
  [
    APPROVE,
    {
      data: { changed: 'value' },
      parameters: ['project', 'render'],
      // `--render` is the one that is on the screen: `mcc` refuses it if it is not the last.
      args: ({ project, render, video }) =>
        project !== undefined &&
        isProjectId(project) &&
        render !== undefined &&
        isRenderId(render) &&
        video !== undefined &&
        VIDEO_ID.test(video)
          ? [
              ...['video', 'approve', video, '--project', project, '--render', render],
              ...['--by', 'owner', '--source', SOURCE, '--actor', 'owner'],
            ]
          : null,
    },
  ],
  [
    REJECT,
    {
      data: { changed: 'value' },
      parameters: ['project', 'reason'],
      args: ({ project, reason, video }) =>
        project !== undefined &&
        isProjectId(project) &&
        reason !== undefined &&
        reason.trim() !== '' &&
        reason.length <= REASON_LENGTH &&
        !CONTROL.test(reason) &&
        video !== undefined &&
        VIDEO_ID.test(video)
          ? // In one piece, so that a reason that starts with `-` is not taken for an option.
            [
              ...['video', 'reject', video, '--project', project, `--reason=${reason.trim()}`],
              ...['--actor', 'owner'],
            ]
          : null,
    },
  ],
]);

export const ROUTES: readonly string[] = [...ORDERS.keys()];
export const DECISION_ROUTES: readonly string[] = [...DECISIONS.keys()];

export interface Trim {
  project: string;
  video: string;
  render: string;
  in_s: string;
  out_s: string;
}

export function isTrimPath(path: string): boolean {
  return routeOf(path).route === TRIM;
}

/** What a trim is asked with, or null if it is not exactly that (E10-REQ-04 and 05). */
export function trimFor(path: string, body: string): Trim | null {
  const { inPath } = routeOf(path);
  const given = textsOf(body, ['project', 'render', 'in_s', 'out_s']);
  if (!given) return null;
  const { project, render, in_s, out_s } = given;
  const { video } = inPath;
  return project !== undefined &&
    isProjectId(project) &&
    render !== undefined &&
    isRenderId(render) &&
    in_s !== undefined &&
    SECONDS.test(in_s) &&
    out_s !== undefined &&
    SECONDS.test(out_s) &&
    Number(out_s) > Number(in_s) &&
    video !== undefined &&
    VIDEO_ID.test(video)
    ? { project, video, render, in_s, out_s }
    : null;
}

export function trimArgs({ project, video, render, in_s, out_s }: Trim): string[] {
  return [
    ...['video', 'trim', video, '--project', project, '--render', render],
    ...['--in', in_s, '--out', out_s, '--actor', 'owner'],
  ];
}

/** The texts of a JSON object with no other names than those; null if it is not one. */
function textsOf(body: string, names: readonly string[]): Parameters | null {
  let given: unknown;
  try {
    given = JSON.parse(body);
  } catch {
    return null;
  }
  if (typeof given !== 'object' || given === null) return null;
  const known = Object.entries(given).every(
    ([name, value]) => names.includes(name) && typeof value === 'string',
  );
  return known ? (given as Parameters) : null;
}

/** The name in the lists of a path, with what the path itself says. */
function routeOf(path: string): { route: string; inPath: Parameters } {
  const [, video, what = ''] = OF_ONE_VIDEO.exec(path) ?? [];
  return video === undefined
    ? { route: path, inPath: {} }
    : { route: `${ONE_VIDEO}${what}`, inPath: { video } };
}

export function isVideoPath(path: string): boolean {
  return routeOf(path).route === ONE_VIDEO;
}

/** Null for an unknown route, an unknown or repeated parameter, or a bad value. */
export function orderFor(path: string, query: URLSearchParams): string[] | null {
  const { route, inPath } = routeOf(path);
  const order = ORDERS.get(route);
  if (!order) return null;
  const given: Record<string, string> = {};
  for (const [name, value] of query) {
    if (!order.parameters.includes(name) || Object.hasOwn(given, name)) return null;
    given[name] = value;
  }
  return order.args({ ...given, ...inPath });
}

/** Null for an unknown decision or a body that is not exactly its parameters, as texts. */
export function decisionFor(path: string, body: string): string[] | null {
  const { route, inPath } = routeOf(path);
  const order = DECISIONS.get(route);
  if (!order) return null;
  const given = textsOf(body, order.parameters);
  return given && order.args({ ...given, ...inPath });
}

const isValue = (value: unknown) => value === null || typeof value !== 'object';

/** The part of `value` that `kept` names; `undefined`, which JSON leaves out, if none. */
function pick(value: unknown, kept: Kept): unknown {
  if (value === null) return null;
  if (kept === 'value') {
    return isValue(value) || (Array.isArray(value) && value.every(isValue)) ? value : undefined;
  }
  if (Array.isArray(kept)) {
    const [each] = kept as readonly [Kept];
    return Array.isArray(value) ? value.map((one) => pick(one, each)) : undefined;
  }
  if (typeof value !== 'object' || Array.isArray(value)) return undefined;
  const given = value as Record<string, unknown>;
  return Object.fromEntries(
    Object.entries(kept)
      .filter(([field]) => Object.hasOwn(given, field))
      .map(([field, inner]) => [field, pick(given[field], inner)]),
  );
}

/**
 * What `mcc publish preflight` answers, without the details that name a file: some are paths
 * of the disk, even of another project. The code is enough to say what happens.
 */
function withoutPaths(envelope: Envelope): Envelope {
  const data = envelope.data as { impediments?: { detail?: unknown }[] } | null;
  const impediments = data?.impediments?.map((one) => ({
    ...one,
    detail: typeof one.detail === 'string' && !/[/\\]/.test(one.detail) ? one.detail : '',
  }));
  return {
    ...envelope,
    ...(impediments && { data: { ...data, impediments } }),
    // It repeats the same lists.
    error: envelope.error && { ...envelope.error, details: {} },
  };
}

/** The envelope of a route with its `data` cut to what the page shows; the rest, as it was. */
export function trimmed(path: string, body: string): string {
  const { route } = routeOf(path);
  const order = ORDERS.get(route) ?? DECISIONS.get(route);
  const given = JSON.parse(body) as Envelope;
  // The refusals of the panel have none.
  if (!order || given.data === null) return body;
  const envelope = route === PREFLIGHT ? withoutPaths(given) : given;
  return JSON.stringify({ ...envelope, data: pick(envelope.data, order.data) });
}
