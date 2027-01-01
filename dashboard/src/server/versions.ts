// A video and its versions (E10-REQ-02.7 and 02.8): `video show` says which renders it has
// and which is approved; the date and the rate of each one, only `asset resolve` says.
import type { Envelope, Version, VideoDetail } from '../shared/api.js';
import type { Answer } from './errors.js';
import { MAX_RUNNING, type RunMcc } from './mcc.js';
import { isRenderId } from './orders.js';

// One place of the launcher is left for the rest: the video that is being watched and the
// look for changes ask too, and wait for each other at worst.
const AT_ONCE = MAX_RUNNING - 1;
// Each one is a process of `mcc`: an older version goes without its date and rate.
const MAX_READ = 20;

const unread = (code: string, { version }: Version) => ({
  code,
  message: `No se ha podido leer el archivo de la versión ${version}.`,
});

type Fields = Readonly<Record<string, unknown>>;

const fields = (value: unknown): Fields =>
  typeof value === 'object' && value !== null ? (value as Fields) : {};
const text = (value: unknown) => (typeof value === 'string' ? value : null);

const SHA256 = /^[0-9a-f]{64}$/;

/** `a3f9…c21`: enough for Miguel to compare it, as the design writes it. */
function short(sha256: unknown): string | null {
  const whole = text(sha256) ?? '';
  return SHA256.test(whole) ? `${whole.slice(0, 4)}…${whole.slice(-3)}` : null;
}

/** Why it was rejected, while it is. */
function rejectionOf(video: Fields): string | null {
  if (video['status'] !== 'rejected' || !Array.isArray(video['decisions'])) return null;
  const last = video['decisions'].map(fields).findLast((one) => one['decision'] === 'rejected');
  return text(last?.['reason']);
}

/** The versions of a video as `video.json` has them, the newest first. */
function versionsOf(video: Fields): Version[] {
  const renders = (Array.isArray(video['renders']) ? video['renders'] : []).map(fields);
  renders.sort((one, other) => Number(other['version']) - Number(one['version']));
  const approved = fields(video['approval'])['render_id'];
  const final = renders.find((render) => render['kind'] === 'final');
  return renders.map((render) => ({
    render_id: render['render_id'] as string,
    version: render['version'] as number,
    kind: render['kind'] as Version['kind'],
    duration_s: render['duration_s'] as number,
    created_at: null,
    frame_rate: null,
    approved: render['render_id'] === approved,
    latest_final: render === final,
    parent_render_id: null,
    fingerprint: short(render['sha256']),
  }));
}

/**
 * The answer of `video show` with its versions completed. A version that `mcc` cannot
 * resolve stays without date and rate, with a warning; a refusal of the panel itself (busy,
 * too slow, not understood) is the answer of the whole, which can be asked again.
 */
export async function withVersions(
  shown: Answer,
  project: string,
  runMcc: RunMcc,
  gone: AbortSignal,
): Promise<Answer> {
  const envelope = JSON.parse(shown.body) as Envelope;
  // An error says nothing of a video.
  if (!envelope.ok) return { ...shown, body: JSON.stringify({ ...envelope, data: null }) };
  const video = fields(fields(envelope.data)['video']);
  const versions = versionsOf(video);
  const warnings = [...envelope.warnings];
  // An identifier of `video.json` goes to the arguments of `mcc` only if it is one, as in
  // `/media`: another one could be taken for an option.
  const read = versions.slice(0, MAX_READ).filter((one) => {
    const valid = isRenderId(text(one.render_id) ?? '');
    if (!valid) warnings.push(unread('BAD_RENDER_ID', one));
    return valid;
  });
  if (versions.length > MAX_READ) {
    warnings.push({
      code: 'VERSIONS_NOT_READ',
      message: `Solo se lee el archivo de las ${MAX_READ} versiones más nuevas: las demás salen sin fecha ni cadencia.`,
    });
  }
  for (let start = 0; start < read.length; start += AT_ONCE) {
    const batch = read.slice(start, start + AT_ONCE);
    const answers = await Promise.all(
      batch.map((one) => runMcc(['asset', 'resolve', one.render_id, '--project', project], gone)),
    );
    for (const [index, answer] of answers.entries()) {
      const one = batch[index] as Version;
      const resolved = JSON.parse(answer.body) as Envelope;
      if (resolved.ok) {
        const data = fields(resolved.data);
        one.created_at = text(data['created_at']);
        one.frame_rate = text(data['frame_rate']);
        one.parent_render_id = text(data['parent_render_id']);
      } else if (resolved.command === 'panel') {
        return answer;
      } else {
        // Not its message, which may name the file.
        warnings.push(unread(resolved.error?.code ?? 'PANEL_FAILED', one));
      }
    }
  }
  const data = {
    video_id: video['id'],
    title: video['title'],
    kind: video['kind'],
    status: video['status'],
    rejection: rejectionOf(video),
    versions,
  } as VideoDetail;
  return { ...shown, body: JSON.stringify({ ...envelope, data, warnings }) };
}
