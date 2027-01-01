// The projects with the accounts where each one publishes (E10-REQ-01.2).
import type { AccountData, Page, ProjectData, ProjectItem } from '../shared/api.js';
import type { Api, Failure, Result, Warning } from './api.js';

// The panel runs four `mcc` at a time and queues few: the page asks no more at once.
const AT_ONCE = 4;

export interface Project {
  id: string;
  name: string;
  paused: boolean;
  /** The identifiers of its accounts, in the order of `handles`. */
  accounts: string[];
  /** The handles, with their `@`; null if its accounts could not be read. */
  handles: string[] | null;
  /** Null when its accounts could not be read. */
  letter: string | null;
  /** The colour of its first account: `pn` if it has none, or if any account is unread. */
  tone: 'pa' | 'pb' | 'pn';
}

export interface Unread {
  /** The project or the account that was asked about. */
  of: string;
  failure: Failure;
}

export interface Projects {
  projects: Project[];
  /** Accounts that could not be read: the projects are listed all the same. */
  failures: Unread[];
}

async function inTurns<Item, Out>(items: Item[], one: (item: Item) => Promise<Out>) {
  const done: Out[] = [];
  for (let start = 0; start < items.length; start += AT_ONCE) {
    done.push(...(await Promise.all(items.slice(start, start + AT_ONCE).map(one))));
  }
  return done;
}

export async function loadProjects(api: Api, signal: AbortSignal): Promise<Result<Projects>> {
  const listed = await api<Page<ProjectItem>>('/api/projects', signal);
  if (listed.kind !== 'ok') return listed;
  const warnings: Warning[] = [...listed.warnings];
  const failures: Unread[] = [];
  let stopped: Result<never> | null = null;

  /** The data of one more question, or null if it has none. */
  async function ask<Data>(path: string, of: string): Promise<Data | null> {
    const result = await api<Data>(path, signal);
    if (result.kind === 'ok') {
      warnings.push(...result.warnings);
      return result.data;
    }
    if (result.kind === 'failed') failures.push({ of, failure: result.failure });
    else stopped = result;
    return null;
  }

  const shown = await inTurns(listed.data.items, async (item) => {
    const query = new URLSearchParams({ project: item.project_id });
    const data = await ask<ProjectData>(`/api/project?${query}`, `Proyecto ${item.name}`);
    return { item, accounts: data?.project.accounts ?? null };
  });
  // In the order of the projects, which `mcc` sorts: the first account of the first one has
  // the first colour, and each keeps its own while no project is added before it.
  const accounts = [...new Set(shown.flatMap((one) => one.accounts ?? []))];
  const handles = new Map(
    await inTurns(accounts, async (id) => {
      const query = new URLSearchParams({ account: id });
      const data = await ask<AccountData>(`/api/account?${query}`, `Cuenta ${id}`);
      // Never an identifier in the place of a handle: it is not the name of the account.
      const handle = data ? `@${data.account.handle.replace(/^@+/, '')}` : null;
      return [id, handle] as const;
    }),
  );
  if (stopped) return stopped;
  // With one project unread, nobody knows which account goes first: no colour for anyone.
  const everything = failures.length === 0;
  const projects = shown.map(({ item, accounts: own }, index): Project => {
    const named = own?.map((id) => handles.get(id) ?? null) ?? null;
    const read = named?.every((handle) => handle !== null) ?? false;
    const first = own?.[0];
    return {
      id: item.project_id,
      name: item.name,
      paused: item.status === 'paused',
      accounts: own ?? [],
      handles: read ? (named as string[]) : null,
      letter: read ? String.fromCharCode('A'.charCodeAt(0) + (index % 26)) : null,
      tone:
        !everything || first === undefined ? 'pn' : accounts.indexOf(first) % 2 === 0 ? 'pa' : 'pb',
    };
  });
  return { kind: 'ok', data: { projects, failures }, warnings };
}

export function together(names: string[] | null): string {
  if (names === null) return 'Cuentas sin leer';
  if (names.length === 0) return 'Sin cuentas';
  const last = names.at(-1) ?? '';
  return names.length === 1 ? last : `${names.slice(0, -1).join(', ')} y ${last}`;
}
