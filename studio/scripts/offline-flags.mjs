// The flags of the Chrome that HyperFrames opens to render, as JSON: those of every launch on
// a composition, pointed at the proxy that writes down what was asked (the first argument).
// HyperFrames serves the composition on loopback, so loopback is not sent to the proxy.
import { OFFLINE_ARGS } from "./offline.mjs";

const proxy = process.argv[2];
const flags = OFFLINE_ARGS.filter((flag) => !flag.startsWith("--proxy-bypass-list="))
  .filter((flag) => flag !== "--allow-file-access-from-files")
  .map((flag) => {
    if (flag.startsWith("--proxy-server=")) return `--proxy-server=${proxy}`;
    if (flag.startsWith("--host-resolver-rules=")) return `${flag}, EXCLUDE localhost, EXCLUDE 127.0.0.1`;
    return flag;
  });
// Nothing Chrome would ask for on its own: every request seen is one of the composition.
flags.push("--disable-background-networking", "--disable-component-update", "--no-first-run");
process.stdout.write(JSON.stringify(flags));
