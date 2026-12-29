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

export interface Page<Item> {
  items: Item[];
  next_cursor: string | null;
}
