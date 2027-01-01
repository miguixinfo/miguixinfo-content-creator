// The part of a version that is kept: what Miguel writes, in seconds, and whether it is one
// (E10-REQ-04, 04.1 and 05). `mcc` checks it again.
import type { Version } from '../shared/api.js';
import { clock, frameOf, length, rateOf, type Rate } from './video.js';

export const MIN_S = 1;

/** As they are written in their fields. */
export interface Marks {
  from: string;
  to: string;
}

/** `0:05,000`, `5`, `3.500` or `1:02,5`, in seconds; null if it says no instant. */
export function seconds(written: string): number | null {
  const parts = /^(?:([0-9]{1,3}):([0-5]?[0-9])|([0-9]{1,5}))(?:[.,]([0-9]{1,3}))?$/.exec(
    written.trim(),
  );
  if (!parts) return null;
  const [, minutes = '0', rest, alone = '0', after = ''] = parts;
  const whole = rest === undefined ? Number(alone) : Number(minutes) * 60 + Number(rest);
  return (whole * 1000 + Number(after.padEnd(3, '0'))) / 1000;
}

export const wholeOf = (version: Version): Marks => ({
  from: clock(0),
  to: clock(version.duration_s),
});

/** The start of the frame that is seen, to the millisecond that leads to it again. */
export function markAt(instant: number, rate: Rate | null): string {
  if (!rate) return clock(instant);
  const start = (frameOf(instant, rate) * rate.seconds) / rate.frames;
  return clock(Math.round(start * 1000) / 1000);
}

export type Part =
  | { kind: 'part'; from: number; to: number }
  /** Nothing would be cut. */
  | { kind: 'whole'; from: number; to: number }
  | { kind: 'wrong'; why: string };

/** What the marks leave, counted in frames when the rate is known, as `mcc` does. */
export function partOf({ from: one, to: other }: Marks, version: Version): Part {
  const [from, to] = [seconds(one), seconds(other)];
  if (from === null || to === null) {
    return { kind: 'wrong', why: 'Escribe la entrada y la salida así: 0:05,000.' };
  }
  const rate = rateOf(version.frame_rate) ?? { frames: 1000, seconds: 1 };
  const frame = (instant: number) => Math.floor((instant * rate.frames) / rate.seconds + 0.5);
  const [first, end, last] = [frame(from), frame(to), frame(version.duration_s)];
  if (end <= first) return { kind: 'wrong', why: 'La salida tiene que ir después de la entrada.' };
  if (end > last) {
    return {
      kind: 'wrong',
      why: `La salida está fuera del vídeo. Dura ${length(version.duration_s)}.`,
    };
  }
  if ((end - first) * rate.seconds < MIN_S * rate.frames) {
    return { kind: 'wrong', why: 'El tramo tiene que durar al menos 1 segundo.' };
  }
  return { kind: first === 0 && end === last ? 'whole' : 'part', from, to };
}
