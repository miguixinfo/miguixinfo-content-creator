// The trims that run behind the page (E10-REQ-03.20 to 03.24): two at a time and one for
// each video. Each is written down in `<state folder of mcc>/dashboard/jobs/`, which is not
// the store: deleting it loses nothing. No path and no text of an account is written.
import { randomUUID } from 'node:crypto';
import { promises } from 'node:fs';
import { isAbsolute, join } from 'node:path';

import type { Envelope, Job } from '../shared/api.js';
import { PANEL_ERRORS, refusal, type Answer } from './errors.js';
import type { RunLong, RunMcc } from './mcc.js';
import { trimArgs, type Trim } from './orders.js';

const AT_ONCE = 2;
const MAX_WAITING = 20;
const KEPT_MS = 30 * 24 * 60 * 60 * 1000;
/** What a page is given: the newest ones. */
const MAX_LISTED = 200;
const JOB_FILE = /^(job_[0-9a-f]{32})\.json(\.part)?$/;
const MAX_FILE_BYTES = 16 * 1024;
const STATES: readonly Job['state'][] = [
  'waiting',
  'running',
  'done',
  'failed',
  'cancelled',
  'interrupted',
];
// Of a text of `mcc`, what may be a path of this computer.
const PATH = /\bfile:\/|(^|[^\p{L}\p{N}_/])(~?\/|[A-Za-z]:\\|\\\\)\S/iu;
const UNSAID = 'mcc no lo ha hecho.';

/** As it is written: with the port, which says whose it is. */
interface Written extends Job {
  schema_version: 1;
  port: number;
}

interface Live {
  job: Job;
  trim: Trim;
  stop: AbortController;
}

export interface Jobs {
  /** Written down and answered; it runs when there is a place. */
  start: (trim: Trim) => Promise<Job | Answer>;
  /** The newest first. */
  list: () => Promise<Job[] | Answer>;
  /** Asks it to stop: how it ends is told later. One that has ended stays as it is. */
  cancel: (id: string) => Promise<Job | Answer>;
}

const ended = ({ state }: Job) => state !== 'waiting' && state !== 'running';
const isText = (value: unknown) => typeof value === 'string';
const isTextOrNull = (value: unknown) => value === null || typeof value === 'string';
const isNumberOrNull = (value: unknown) => value === null || typeof value === 'number';

/** The job of a file, or null if it is not one that this panel wrote. */
function read(content: string, id: string, port: number): Job | null {
  let document: unknown;
  try {
    document = JSON.parse(content);
  } catch {
    return null;
  }
  if (typeof document !== 'object' || document === null) return null;
  const { schema_version: schema, port: whose, ...job } = document as Written;
  const { failure } = job;
  const sound =
    schema === 1 &&
    whose === port &&
    job.job_id === id &&
    STATES.includes(job.state) &&
    [job.project_id, job.video_id, job.render_id, job.in_s, job.out_s].every(isText) &&
    isText(job.created_at) &&
    !Number.isNaN(Date.parse(job.created_at)) &&
    [job.stage, job.ended_at].every(isTextOrNull) &&
    typeof job.pct === 'number' &&
    [job.made, job.exit_code].every(isNumberOrNull) &&
    (failure === null ||
      (typeof failure === 'object' && [failure.code, failure.message, failure.hint].every(isText)));
  return sound ? job : null;
}

function failureOf({ error }: Envelope): NonNullable<Job['failure']> {
  const { code, message, hint } = error ?? { code: 'PANEL_FAILED', message: '', hint: '' };
  const clean = (text: string, instead: string) => (PATH.test(text) ? instead : text);
  return { code, message: clean(message, UNSAID), hint: clean(hint, '') };
}

/** The number of the version that `mcc video trim` says that it has made. */
function madeBy({ data }: Envelope): number | null {
  const render = (data as { render?: { version?: unknown } } | null)?.render;
  return typeof render?.version === 'number' ? render.version : null;
}

const newest = (one: Job, other: Job) => Date.parse(other.created_at) - Date.parse(one.created_at);

export function createJobs({
  port,
  runMcc,
  runLong,
  tell,
}: {
  port: number;
  runMcc: RunMcc;
  runLong: RunLong;
  tell: (job: Job) => void;
}): Jobs {
  const live = new Map<string, Live>();
  // Everything this panel knows, once its folder has been read.
  let known: Promise<{ folder: string; jobs: Map<string, Job> }> | null = null;
  // One file is written at a time, in the order of what happened.
  let writing: Promise<unknown> = Promise.resolve();

  async function folderOf(): Promise<string> {
    const answer = await runMcc(['config', 'show']);
    // It fails without a content root, and still says where its folders are.
    const { data } = JSON.parse(answer.body) as Envelope;
    const { settings } = (data ?? {}) as { settings?: { state_dir?: { value?: unknown } } };
    const value = settings?.state_dir?.value;
    if (typeof value !== 'string' || !isAbsolute(value)) throw new Error('no state folder');
    const folder = join(value, 'dashboard', 'jobs');
    await promises.mkdir(folder, { recursive: true, mode: 0o700 });
    return folder;
  }

  async function write(folder: string, job: Job): Promise<void> {
    const written: Written = { schema_version: 1, port, ...job };
    const target = join(folder, `${job.job_id}.json`);
    const draft = `${target}.part`;
    await promises.rm(draft, { force: true });
    await promises.writeFile(draft, JSON.stringify(written), { mode: 0o600, flag: 'wx' });
    await promises.rename(draft, target);
  }

  function save(folder: string, job: Job): Promise<void> {
    const now = { ...job };
    const done = writing.then(() => write(folder, now));
    writing = done.catch(() => {});
    return done;
  }

  async function load() {
    const folder = await folderOf();
    const jobs = new Map<string, Job>();
    for (const name of await promises.readdir(folder)) {
      const [, id, draft] = JOB_FILE.exec(name) ?? [];
      if (id === undefined) continue;
      const path = join(folder, name);
      // Another panel may have just taken it away.
      const stat = await promises.lstat(path).catch(() => null);
      if (!stat?.isFile()) continue;
      if (Date.now() - stat.mtimeMs > KEPT_MS) {
        // Whoever wrote it: the panel of its port may never come back.
        await promises.rm(path, { force: true });
        continue;
      }
      if (draft || stat.size > MAX_FILE_BYTES) continue;
      const job = read(await promises.readFile(path, 'utf8'), id, port);
      if (!job) continue;
      if (Date.now() - Date.parse(job.created_at) > KEPT_MS) {
        await promises.rm(path, { force: true });
        continue;
      }
      if (!ended(job)) {
        // Only one panel listens on a port: whoever was running it is gone (E10-REQ-03.23).
        const [, message, hint] = PANEL_ERRORS.JOB_INTERRUPTED;
        job.state = 'interrupted';
        job.failure = { code: 'JOB_INTERRUPTED', message, hint };
        job.ended_at = new Date().toISOString();
        await save(folder, job);
      }
      jobs.set(id, job);
    }
    return { folder, jobs };
  }

  function all() {
    known ??= load().catch((error: unknown) => {
      // Asked again the next time.
      known = null;
      throw error;
    });
    return known;
  }

  /** What keeps the page informed does not stop the trim if it cannot be written. */
  function changed(folder: string, job: Job): void {
    tell({ ...job });
    void save(folder, job).catch(() => {});
  }

  function end(folder: string, { job }: Live, answer: Answer): void {
    const envelope = JSON.parse(answer.body) as Envelope;
    job.ended_at = new Date().toISOString();
    job.exit_code = answer.exitCode;
    if (envelope.ok) {
      job.state = 'done';
      job.pct = 100;
      job.made = madeBy(envelope);
    } else if (envelope.command === 'panel' && envelope.error?.code === 'CANCELLED') {
      job.state = 'cancelled';
    } else {
      job.state = 'failed';
      job.failure = failureOf(envelope);
    }
    live.delete(job.job_id);
    changed(folder, job);
    next(folder);
  }

  async function run(folder: string, one: Live): Promise<void> {
    const { job, trim, stop } = one;
    job.state = 'running';
    changed(folder, job);
    const answer = await runLong(trimArgs(trim), stop.signal, ({ stage, pct }) => {
      if (stop.signal.aborted) return;
      job.stage = stage.slice(0, 40);
      job.pct = Math.min(Math.max(Math.round(pct), 0), 100);
      // Only for the pages: the file changes when the state does.
      tell({ ...job });
    }).catch(() => refusal('PANEL_FAILED'));
    end(folder, one, answer);
  }

  /** Starts what has a place: in order, and never two of the same video. */
  function next(folder: string): void {
    for (const one of live.values()) {
      const running = [...live.values()].filter(({ job }) => job.state === 'running');
      if (running.length >= AT_ONCE) return;
      const taken = running.some(({ job }) => job.video_id === one.job.video_id);
      if (one.job.state === 'waiting' && !taken) void run(folder, one);
    }
  }

  return {
    async start(trim) {
      try {
        const { folder, jobs } = await all();
        // The same trim, asked twice, is one (a double press).
        const same = [...live.values()].find(
          ({ trim: other, stop }) =>
            !stop.signal.aborted && JSON.stringify(other) === JSON.stringify(trim),
        );
        if (same) return { ...same.job };
        if (live.size >= AT_ONCE + MAX_WAITING) return refusal('PANEL_BUSY');
        const job: Job = {
          job_id: `job_${randomUUID().replaceAll('-', '')}`,
          project_id: trim.project,
          video_id: trim.video,
          render_id: trim.render,
          in_s: trim.in_s,
          out_s: trim.out_s,
          state: 'waiting',
          stage: null,
          pct: 0,
          created_at: new Date().toISOString(),
          ended_at: null,
          made: null,
          failure: null,
          exit_code: null,
        };
        const one = { job, trim, stop: new AbortController() };
        // Taken before it is written, so that a second press finds it.
        live.set(job.job_id, one);
        try {
          await save(folder, job);
        } catch (error) {
          live.delete(job.job_id);
          throw error;
        }
        jobs.set(job.job_id, job);
        tell({ ...job });
        next(folder);
        return { ...job };
      } catch {
        return refusal('JOBS_UNAVAILABLE');
      }
    },

    async list() {
      try {
        const { jobs } = await all();
        return [...jobs.values()].sort(newest).slice(0, MAX_LISTED);
      } catch {
        return refusal('JOBS_UNAVAILABLE');
      }
    },

    async cancel(id) {
      try {
        const { folder, jobs } = await all();
        const job = jobs.get(id);
        if (!job) return refusal('PANEL_JOB_NOT_FOUND');
        const one = live.get(id);
        if (one && !one.stop.signal.aborted) {
          one.stop.abort();
          // One that waits has nothing to stop.
          if (job.state === 'waiting') end(folder, one, refusal('CANCELLED'));
        }
        return { ...job };
      } catch {
        return refusal('JOBS_UNAVAILABLE');
      }
    },
  };
}
