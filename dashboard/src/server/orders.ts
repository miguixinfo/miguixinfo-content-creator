// The closed list of what a request can make `mcc` do. The browser sends identifiers,
// never paths or orders (AD-25, E10-REQ-10.5).

// As `mcc` writes them: none of them can start with `-` and be taken for an option.
const PROJECT_ID = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const PROJECT_ID_LENGTH = 64;
const LIMIT = /^[1-9][0-9]{0,2}$/;
const MAX_LIMIT = 500;
const CURSOR = /^[A-Za-z0-9][A-Za-z0-9_-]{0,399}={0,2}$/;

type Parameters = Readonly<Record<string, string>>;

interface Order {
  /** The arguments of `mcc`, or null if a value is not what it has to be. */
  args: (given: Parameters) => string[] | null;
  parameters: readonly string[];
}

function isProjectId(value: string): boolean {
  return value.length <= PROJECT_ID_LENGTH && PROJECT_ID.test(value);
}

const ORDERS: ReadonlyMap<string, Order> = new Map<string, Order>([
  ['/api/projects', { parameters: [], args: () => ['project', 'list'] }],
  [
    '/api/videos',
    {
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
