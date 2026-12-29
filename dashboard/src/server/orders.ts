// The closed list of what a request can make `mcc` do, and of what comes back. The browser
// sends identifiers, never paths or orders (AD-25, E10-REQ-10.5).

// As `mcc` writes them, projects and accounts alike: none of them can start with `-` and be taken for an option.
const PROJECT_ID = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const PROJECT_ID_LENGTH = 64;
const LIMIT = /^[1-9][0-9]{0,2}$/;
const MAX_LIMIT = 500;
const CURSOR = /^[A-Za-z0-9][A-Za-z0-9_-]{0,399}={0,2}$/;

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

function isProjectId(value: string): boolean {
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
      args: ({ project, limit, cursor }) => {
        // Always one project: the library never mixes them (E10-REQ-01.3).
        if (project === undefined || !isProjectId(project)) return null;
        const args = ['video', 'list', '--project', project];
        if (limit !== undefined) {
          if (!LIMIT.test(limit) || Number(limit) > MAX_LIMIT) return null;
          args.push('--limit', limit);
        }
        if (cursor !== undefined) {
          if (!CURSOR.test(cursor)) return null;
          args.push('--cursor', cursor);
        }
        return args;
      },
    },
  ],
]);

export const ROUTES: readonly string[] = [...ORDERS.keys()];

/** Null for an unknown route, an unknown or repeated parameter, or a bad value. */
export function orderFor(path: string, query: URLSearchParams): string[] | null {
  const order = ORDERS.get(path);
  if (!order) return null;
  const given: Record<string, string> = {};
  for (const [name, value] of query) {
    if (!order.parameters.includes(name) || Object.hasOwn(given, name)) return null;
    given[name] = value;
  }
  return order.args(given);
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

/** The envelope of a route with its `data` cut to what the page shows; the rest, as it was. */
export function trimmed(path: string, body: string): string {
  const order = ORDERS.get(path);
  const envelope = JSON.parse(body) as { data: unknown };
  // The refusals of the panel have none.
  if (!order || envelope.data === null) return body;
  return JSON.stringify({ ...envelope, data: pick(envelope.data, order.data) });
}
