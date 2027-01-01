// What the server and the page agree on.
import type { EnvelopeModel } from './generated/cli-envelope.js';
import type { Status as ProjectStatus } from './generated/project.js';
import type { Kind as VideoKind, Status as VideoStatus } from './generated/video.js';

export const PANEL_NAME = 'Panel';
export const SESSION_HEADER = 'X-MCC-Session';
// The exit code of the `mcc` order behind an answer: the body does not say it.
export const EXIT_CODE_HEADER = 'X-MCC-Exit-Code';
// The one-use token travels after `#`, which the browser never sends to a server.
export const LINK_PARAMETER = 't';

/** The document of every answer: the one of `mcc`, or one of the panel with the same shape. */
export type Envelope = EnvelopeModel;

export interface SessionGrant {
  secret: string;
}

// `data` of each order has no schema, and the server only lets through what is written here
// (`server/orders.ts`): a contract test checks these fields against the real `mcc`.

/** An item of `mcc project list`. */
export interface ProjectItem {
  project_id: string;
  name: string;
  status: ProjectStatus;
}

/** `data` of `mcc project show`, as far as the panel reads it. */
export interface ProjectData {
  project: { accounts: string[] };
}

/** `data` of `mcc account show`, as far as the panel reads it. */
export interface AccountData {
  account: { handle: string };
}

export interface LatestRender {
  version: number;
  duration_s: number;
}

/** An item of `mcc video list`. */
export interface VideoItem {
  video_id: string;
  title: string;
  kind: VideoKind;
  status: VideoStatus;
  latest_render: LatestRender | null;
}

/**
 * A version of a video, as `GET /api/videos/:id` gives it: an entry of `renders[]` of `mcc
 * video show` with what `mcc asset resolve` says of it. Never its path nor its whole fingerprint.
 */
export interface Version {
  render_id: string;
  version: number;
  kind: 'preview' | 'final';
  duration_s: number;
  /** ISO 8601 with its zone; null in an imported render. */
  created_at: string | null;
  /** Frames a second, exact: `30` or `30000/1001`; null in an imported render. */
  frame_rate: string | null;
  /** It is the render that the approval of the video names. */
  approved: boolean;
  /** It is the final render with the highest version. */
  latest_final: boolean;
  /** The ends of the SHA-256 of its file, `a3f9…c21`; null if the manifest has none. */
  fingerprint: string | null;
}

export interface VideoDetail {
  video_id: string;
  title: string;
  status: VideoStatus;
  /** The reason of the last rejection, while the video is rejected. */
  rejection: string | null;
  /** The newest first. */
  versions: Version[];
}

export interface Page<Item> {
  items: Item[];
  next_cursor: string | null;
}

/** An item of `GET /api/queue`: a video in `review`, with its project. */
export interface QueueItem {
  project_id: string;
  video_id: string;
  title: string;
  /** It may be a preview: what is approved is the latest final one. */
  latest_render: (LatestRender & { kind: Version['kind'] }) | null;
}

/** `data` of `mcc publish preflight`, also when something stops the send. */
export interface Preflight {
  ready: boolean;
  impediments: { code: string; detail: string }[];
  violations: { rule: string; limit: string; measured: string }[];
  /** Null when there is no publication for that account. */
  publication: { status: string; scheduled_at: string | null } | null;
}

/**
 * What `GET /api/events` says, one JSON document per event:
 * - `ready`: from now on every change is told; what was read before may be old.
 * - `changed`: those videos are not as they were, or are not there any more.
 * - `blind`: `mcc` does not answer, so a change would not be seen; `ready` follows when it does.
 */
export type PanelEvent =
  | { type: 'ready' }
  | { type: 'changed'; videos: { project_id: string; video_id: string }[] }
  | { type: 'blind'; code: string };
