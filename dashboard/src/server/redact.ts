// What the panel writes of the `stderr` of `mcc` in its terminal goes through here: nothing
// shaped like a credential, none of the secrets of the session and no terminal sequences.

const HIDDEN = '***';

// Control characters but the line break and the tab.
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g;

const SHAPES: readonly (readonly [RegExp, string])[] = [
  // `https://user:password@host`.
  [/(\b[a-z][a-z0-9+.-]*:\/\/)[^\s/@]+@/gi, `$1${HIDDEN}@`],
  // `Authorization: Bearer x`, `password=x`, `"client_secret": "x"`.
  [
    /((?:authorization|cookie|password|passwd|secret|token|api[_-]?key|(?<![a-z])key)["']?\s*[=:]\s*["']?)(?:(?:bearer|basic)\s+)?[^\s"',;]+/gi,
    `$1${HIDDEN}`,
  ],
  [/\bbearer\s+[^\s"',;]+/gi, HIDDEN],
  // Known starts, JWT and AWS keys.
  [/\b(?:sk|rk|pk)-[A-Za-z0-9_-]{8,}/g, HIDDEN],
  [/\b(?:gh[pousr]_|github_pat_|xox[abprs]-|AIza|ya29\.)[A-Za-z0-9_.-]{8,}/g, HIDDEN],
  [/\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g, HIDDEN],
  [/\b(?:AKIA|ASIA)[A-Z0-9]{16}\b/g, HIDDEN],
  // Any long run that could be one. Paths are cut by `/`.
  [/[A-Za-z0-9_+=-]{32,}/g, HIDDEN],
];

export function redact(text: string, secrets: readonly string[]): string {
  let clean = text.replace(CONTROL, '');
  for (const secret of secrets) {
    if (secret) clean = clean.replaceAll(secret, HIDDEN);
  }
  for (const [shape, shown] of SHAPES) clean = clean.replace(shape, shown);
  return clean;
}
