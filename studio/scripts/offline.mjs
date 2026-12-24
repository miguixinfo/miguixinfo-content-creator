// What every launch of Chrome on a composition shares: the flags that keep it off the network
// and, inside the page, the watch that names what a scene tried.

export const OFFLINE_ARGS = [
  "--no-sandbox",
  // Nothing leaves the machine, whatever asks: also what interception does not see.
  "--proxy-server=127.0.0.1:9",
  "--proxy-bypass-list=<-loopback>",
  "--host-resolver-rules=MAP * ~NOTFOUND",
  // WebRTC sends UDP past the proxy unless it is told not to.
  "--webrtc-ip-handling-policy=disable_non_proxied_udp",
  // A page opened from disk may load the font that is beside it.
  "--allow-file-access-from-files",
];

const BINDING = "__mccBlocked";

// Runs in every document before any code of the composition. WebRTC and WebTransport have
// their own way to the network, which interception does not see, and another window would take
// the screen from the one being drawn: none of them is there to be used.
function deny(binding) {
  const report = window[binding] ?? window.top?.[binding];
  const refuse = (name, what) => {
    Object.defineProperty(window, name, {
      configurable: false,
      writable: false,
      value: function (first) {
        report?.(what(first));
        throw new DOMException(`${name} no tiene red en una composición`, "SecurityError");
      },
    });
  };
  for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection"]) {
    refuse(name, () => `webrtc:${name}`);
  }
  refuse("WebTransport", (url) => String(url));
  Object.defineProperty(window, "open", {
    configurable: false,
    writable: false,
    value: (url) => {
      report?.(url ? new URL(url, document.baseURI).href : "about:blank");
      return null;
    },
  });
}

/** The watch as a script for a page with no one to call back: what a scene tries is named in a
 * request that the proxy of the render writes down (`jail.py`). */
export function guard() {
  const report = (binding) => {
    Object.defineProperty(window, binding, {
      value: (what) => {
        new Image().src = `http://mcc-blocked.invalid/${encodeURIComponent(what)}`;
      },
    });
  };
  const name = JSON.stringify(BINDING);
  return `(${report})(${name});(${deny})(${name});`;
}

/** Closes what a link of the composition opens. */
export function closeOpened(browser) {
  browser.on("targetcreated", async (target) => {
    if (target.opener()) await (await target.page())?.close().catch(() => {});
  });
}

/** Before the page loads: `asked(url)` for what it asks that interception does not see. */
export async function watch(page, asked) {
  await page.exposeFunction(BINDING, (what) => asked(String(what)));
  await page.evaluateOnNewDocument(deny, BINDING);
  const session = await page.createCDPSession();
  await session.send("Network.enable");
  session.on("Network.webSocketCreated", (event) => asked(event.url));
  // Also a link that opens another window.
  await session.send("Page.enable");
  session.on("Page.windowOpen", (event) => asked(event.url));
}
