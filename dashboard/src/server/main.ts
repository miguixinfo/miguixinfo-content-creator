// `npm start`.
import { openBrowser } from './browser.js';
import { start } from './panel.js';

const result = await start({
  argv: process.argv.slice(2),
  env: process.env,
  say: (line) => process.stdout.write(`${line}\n`),
  complain: (line) => process.stderr.write(`${line}\n`),
  open: (url, spent) => openBrowser(url, process.env, spent),
  signals: process,
});
if (typeof result === 'number') process.exitCode = result;
