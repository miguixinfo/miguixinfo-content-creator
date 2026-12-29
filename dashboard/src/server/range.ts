// The `Range` header of a request for a media file (E10-REQ-02.1 and 02.2).

export type Range = 'all' | 'none' | { start: number; end: number };

const ONE = /^\s*(?:(\d+)-(\d*)|-(\d+))\s*$/;

/**
 * The part of a file of `size` bytes that is asked for: `all` without a range or with one
 * that is badly written, which is ignored; `none` for one past the end, and for several,
 * which the panel does not serve.
 */
export function rangeOf(header: string | undefined, size: number): Range {
  if (header === undefined || !header.startsWith('bytes=')) return 'all';
  const parts = header.slice('bytes='.length).split(',');
  const read = parts.map((part) => ONE.exec(part));
  if (read.some((one) => one === null)) return 'all';
  if (read.length > 1) return 'none';
  const [, first, last, suffix] = read[0] as RegExpExecArray;
  if (suffix !== undefined) {
    const length = Math.min(Number(suffix), size);
    return length === 0 ? 'none' : { start: size - length, end: size - 1 };
  }
  const start = Number(first);
  const end = last ? Number(last) : Number.POSITIVE_INFINITY;
  if (end < start) return 'all';
  return start >= size ? 'none' : { start, end: Math.min(end, size - 1) };
}
