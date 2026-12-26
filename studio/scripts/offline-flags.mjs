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
// Nothing Chrome would ask for on its own: every request seen is one of the composition. A full
// Chrome asks for more than `chrome-headless-shell`. What no flag turns off is pointed at port
// 1, which Chrome refuses before it gets to the proxy; the proxy itself lets nothing else by.
const NOWHERE = "https://127.0.0.1:1";
flags.push(
  "--disable-background-networking",
  "--disable-component-update",
  "--no-first-run",
  // The spelling dictionary.
  "--disable-sync",
  // The list of signed-in accounts.
  `--gaia-url=${NOWHERE}`,
  // The model that ranks what to translate.
  `--translate-ranker-model-url=${NOWHERE}`,
);
// The time, the AI mode of the search engine and the early connection to it. Apart, because
// Chrome takes only the last `--disable-features`: `jail.py` joins these to HyperFrames'.
const features = ["NetworkTimeServiceQuerying", "AimEnabled", "PreconnectToSearch"];
process.stdout.write(JSON.stringify({ flags, disabled_features: features, guard: guard() }));
