// Stands in for `mcc`: `node fake-mcc.mjs <folder> ...args`. It does what
// `<folder>/plan.json` says and records how it was launched in `<folder>/calls.jsonl`.
import { spawn } from 'node:child_process';
import { appendFileSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const [folder, ...args] = process.argv.slice(2);
const written = JSON.parse(readFileSync(join(folder, 'plan.json'), 'utf8'));
// An answer of its own for an order, by its first two words.
const plan = { ...written, ...written.answers?.[args.slice(0, 2).join(' ')] };
const record = (event) => appendFileSync(join(folder, 'calls.jsonl'), `${JSON.stringify(event)}\n`);

if (plan.deaf) process.on('SIGTERM', () => {});
record({ event: 'start', args, env: process.env });
if (plan.child) {
  // A child that keeps the output open, as `mcc` behind a launcher would.
  const child = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], {
    stdio: ['ignore', 'inherit', 'ignore'],
  });
  record({ event: 'child', pid: child.pid });
}
if (plan.straggler) {
  const child = spawn(process.execPath, ['-e', 'setTimeout(() => {}, 20000)'], {
    stdio: ['ignore', 'ignore', 'inherit'],
  });
  child.unref();
  record({ event: 'child', pid: child.pid });
}
if (plan.stubborn) {
  // It says so once it does not listen: before, a signal would still end it.
  const code = `process.on('SIGTERM', () => {}); setInterval(() => {}, 1000); process.send('ready')`;
  const child = spawn(process.execPath, ['-e', code], {
    stdio: ['ignore', 'ignore', 'ignore', 'ipc'],
  });
  child.once('message', () => record({ event: 'child', pid: child.pid }));
}
if (plan.stderr) process.stderr.write(plan.stderr);
if (plan.hang) setInterval(() => {}, 1000);
else {
  setTimeout(() => {
    record({ event: 'end' });
    process.stdout.write(plan.stdout, () => process.exit(plan.exit));
  }, plan.waitMs ?? 0);
}
