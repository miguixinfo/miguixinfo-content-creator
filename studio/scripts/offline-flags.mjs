// What the Chrome that HyperFrames opens to render gets, as JSON: the flags of every launch on
// a composition, pointed at the proxy that writes down what was asked (the first argument), and
// the script of the watch that goes into the page. Loopback and link-local go to the proxy too:
// it lets through only the server HyperFrames draws the composition from.
import { OFFLINE_ARGS, guard } from "./offline.mjs";

const proxy = process.argv[2];
const flags = OFFLINE_ARGS.filter((flag) => flag !== "--allow-file-access-from-files").map((flag) => {
  if (flag.startsWith("--proxy-server=")) return `--proxy-server=${proxy}`;
  if (flag.startsWith("--host-resolver-rules=")) return `${flag}, EXCLUDE localhost, EXCLUDE 127.0.0.1`;
  return flag;
});
// Nothing Chrome would ask for on its own: every request seen is one of the composition.
flags.push("--disable-background-networking", "--disable-component-update", "--no-first-run");
process.stdout.write(JSON.stringify({ flags, guard: guard() }));
