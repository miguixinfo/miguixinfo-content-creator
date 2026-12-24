// Opens compositions in a headless Chrome with no network and says what they draw.
// Used by `tests/chrome/` (`make studio`). Request by stdin, answer by stdout, both JSON:
//   {"chrome": <path>, "pages": [{"path": <index.html>, "times": [<second>, …]}]}
import { pathToFileURL } from "node:url";
import { text } from "node:stream/consumers";
import puppeteer from "puppeteer-core";

const LOCAL = ["file:", "data:", "blob:"];
// The subtitles are the only text the engine strokes before filling it.
const WATCH = () => {
  const context = CanvasRenderingContext2D.prototype;
  const { strokeText, fillText } = context;
  let stroked = null;
  window.__words = [];
  context.strokeText = function (...args) {
    stroked = args.join("\n");
    return strokeText.apply(this, args);
  };
  context.fillText = function (...args) {
    if (stroked === args.join("\n")) window.__words.push({ text: args[0], color: this.fillStyle });
    stroked = null;
    return fillText.apply(this, args);
  };
};

async function read(browser, { path, times }) {
  const page = await browser.newPage();
  const errors = [];
  const remote = [];
  page.on("pageerror", (error) => errors.push(String(error.message)));
  page.on("console", (line) => line.type() === "error" && errors.push(line.text()));
  await page.setRequestInterception(true);
  page.on("request", (request) => {
    if (LOCAL.includes(new URL(request.url()).protocol)) return request.continue();
    remote.push(request.url());
    return request.abort();
  });
  await page.evaluateOnNewDocument(WATCH);
  await page.goto(pathToFileURL(path).href, { waitUntil: "load" });
  const found = await page.evaluate(async () => {
    await document.fonts.load("800 82px Bri").catch(() => {});
    const canvas = document.getElementById("c");
    const box = canvas.getBoundingClientRect();
    return {
      canvas: [canvas.width, canvas.height],
      box: [box.width, box.height],
      fonts: [...document.fonts].map((face) => [face.family, face.status]),
      duration: window.__timelines?.main?.duration() ?? null,
      scripts: document.scripts.length,
      canary: typeof window.canario,
    };
  });
  const frames = [];
  for (const time of found.duration === null ? [] : times) {
    frames.push(
      await page.evaluate((second) => {
        const timeline = window.__timelines.main;
        // A seek to where it already is draws nothing: leave that second first.
        timeline.totalTime(second === 0 ? timeline.duration() : 0, false);
        window.__words = [];
        timeline.totalTime(second, false);
        return window.__words;
      }, time),
    );
  }
  // What a scene asked for while being drawn has had the time to be seen.
  await page.evaluate(() => new Promise((done) => setTimeout(done, 50)));
  await page.close();
  return { ...found, errors, remote, frames };
}

const request = JSON.parse(await text(process.stdin));
const browser = await puppeteer.launch({
  executablePath: request.chrome,
  headless: true,
  args: [
    "--no-sandbox",
    // Nothing leaves the machine, whatever asks: also what interception does not see.
    "--proxy-server=127.0.0.1:9",
    "--host-resolver-rules=MAP * ~NOTFOUND",
    // A page opened from disk may load the font that is beside it.
    "--allow-file-access-from-files",
  ],
});
try {
  const pages = [];
  for (const page of request.pages) pages.push(await read(browser, page));
  process.stdout.write(JSON.stringify({ pages }));
} finally {
  await browser.close();
}
