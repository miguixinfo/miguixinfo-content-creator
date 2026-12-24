// Draws some seconds of a composition in a headless Chrome with no network, joins them into
// one sheet with the second of each, and reports what it saw. Run by `mcc video frames`:
//   node sample-frames.mjs <chrome> <index.html> <report.json> <sheet.jpg>
//                          <width> <height> <font family> <second,second,…> <bytes a frame may weigh>
// Everything that comes from the composition is data here: it only ever runs in the page.
import { createHash } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import { dirname, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import puppeteer from "puppeteer-core";
import { closeOpened, OFFLINE_ARGS, watch } from "./offline.mjs";

const [chrome, index, reportPath, sheetPath, widthArg, heightArg, family, list, limitArg] =
  process.argv.slice(2);
const width = Number(widthArg);
const height = Number(heightArg);
const seconds = list.split(",").map(Number);
const limit = Number(limitArg);
const folder = dirname(index) + sep;

const errors = new Map();
const remote = new Map();
// What the page says is bounded: it is kept once, shortened, and only so much of it.
function note(map, key, value) {
  if (map.size < 20 && !map.has(key)) map.set(key, value);
}
const short = (text) => String(text).slice(0, 300);

function local(url) {
  const parsed = new URL(url);
  if (parsed.protocol === "data:" || parsed.protocol === "blob:") return true;
  return parsed.protocol === "file:" && fileURLToPath(parsed).startsWith(folder);
}

async function open(browser) {
  const page = await browser.newPage();
  const at = { second: null };
  const failed = (kind, message) =>
    note(errors, `${kind}\n${message}`, { kind, message: short(message), second: at.second });
  const asked = (url) => note(remote, url, { url: short(url), second: at.second });
  page.on("pageerror", (error) => failed("page", error?.message ?? error));
  page.on("console", (line) => line.type() === "error" && failed("console", line.text()));
  page.on("dialog", (dialog) => dialog.dismiss().catch(() => {}));
  await page.setRequestInterception(true);
  page.on("request", (request) => {
    if (local(request.url())) return request.continue();
    asked(request.url());
    return request.abort();
  });
  await watch(page, asked);
  await page.setViewport({ width, height, deviceScaleFactor: 1 });
  await page.goto(pathToFileURL(index).href, { waitUntil: "load", timeout: 30000 });
  const state = await page.evaluate(async (name) => {
    const faces = [...document.fonts].filter(
      (face) => face.family.replace(/^["']|["']$/g, "") === name,
    );
    await Promise.all(faces.map((face) => face.load().catch(() => {})));
    // The engine draws again once the font is there.
    await new Promise((done) => setTimeout(done, 50));
    return {
      timeline: Boolean(window.__timelines?.main),
      fontLoaded: faces.length > 0 && faces.every((face) => face.status === "loaded"),
    };
  }, family);
  return { page, at, failed, ...state };
}

async function draw(opened, second) {
  opened.at.second = second;
  const found = await opened.page.evaluate((time) => {
    const timeline = window.__timelines.main;
    // A seek to where it already is draws nothing: leave that second first.
    try {
      timeline.totalTime(time === 0 ? timeline.duration() : 0, false);
    } catch {
      // What fails at another second is reported when that second is drawn.
    }
    let thrown = null;
    try {
      timeline.totalTime(time, false);
    } catch (error) {
      thrown = String(error?.message ?? error);
    }
    const canvas = document.getElementById("c");
    return { thrown, canvas: [canvas?.width ?? 0, canvas?.height ?? 0] };
  }, second);
  if (found.thrown !== null) opened.failed("page", found.thrown);
  // A window that the composition opened may have taken its place.
  await opened.page.bringToFront();
  const image = await opened.page.screenshot({ type: "png" });
  if (image.length > limit) {
    throw new Error(
      `el fotograma del segundo ${second} pesa ${image.length} bytes, más que el límite de ${limit}`,
    );
  }
  const hash = createHash("sha256").update(image).digest("hex");
  return { canvas: found.canvas, image, hash };
}

// Runs in an empty page, apart from the composition: it leaves there the two steps of the
// sheet, so that frames arrive one at a time. The digits are drawn with rectangles: no
// typeface of the machine takes part.
function prepare({ count, width, height }) {
  const glyphs = {
    0: "01110 10001 10011 10101 11001 10001 01110",
    1: "00100 01100 00100 00100 00100 00100 01110",
    2: "01110 10001 00001 00010 00100 01000 11111",
    3: "11110 00001 00001 01110 00001 00001 11110",
    4: "00010 00110 01010 10010 11111 00010 00010",
    5: "11111 10000 11110 00001 00001 10001 01110",
    6: "00110 01000 10000 11110 10001 10001 01110",
    7: "11111 00001 00010 00100 01000 01000 01000",
    8: "01110 10001 10001 01110 10001 10001 01110",
    9: "01110 10001 10001 01111 00001 00010 01100",
    ".": "00000 00000 00000 00000 00000 01100 01100",
    s: "00000 00000 01111 10000 01110 00001 11110",
  };
  const load = (data) =>
    new Promise((done, fail) => {
      const image = new Image();
      image.onload = () => done(image);
      image.onerror = fail;
      image.src = `data:image/png;base64,${data}`;
    });
  const thumb = width < height ? 300 : 480;
  const tall = Math.round((thumb * height) / width);
  const label = 44;
  const columns = Math.min(width < height ? 7 : 4, Math.max(1, count));
  const sheet = document.createElement("canvas");
  sheet.width = columns * thumb;
  sheet.height = Math.max(1, Math.ceil(count / columns)) * (tall + label);
  const paint = sheet.getContext("2d");
  paint.fillStyle = "#000";
  paint.fillRect(0, 0, sheet.width, sheet.height);
  paint.imageSmoothingQuality = "high";
  const probe = document.createElement("canvas");
  const read = probe.getContext("2d", { willReadFrequently: true });
  // Draws one frame in its place and says whether it is of one colour.
  window.add = async ({ data, second, number }) => {
    const image = await load(data);
    probe.width = image.width;
    probe.height = image.height;
    read.drawImage(image, 0, 0);
    const pixels = new Uint32Array(
      read.getImageData(0, 0, probe.width, probe.height).data.buffer,
    );
    const x = (number % columns) * thumb;
    const y = Math.floor(number / columns) * (tall + label);
    paint.drawImage(image, x, y, thumb, tall);
    paint.fillStyle = "#fff";
    [...`${second.toFixed(2)}s`].forEach((character, place) => {
      glyphs[character].split(" ").forEach((row, down) => {
        [...row].forEach((dot, across) => {
          if (dot === "1") {
            paint.fillRect(x + 8 + place * 30 + across * 5, y + tall + 5 + down * 5, 5, 5);
          }
        });
      });
    });
    return pixels.every((pixel) => pixel === pixels[0]);
  };
  window.finish = () => ({
    size: [sheet.width, sheet.height],
    jpeg: sheet.toDataURL("image/jpeg", 0.85),
  });
}

const browser = await puppeteer.launch({
  executablePath: chrome,
  headless: true,
  protocolTimeout: 60000,
  args: [...OFFLINE_ARGS, "--force-color-profile=srgb"],
});
try {
  closeOpened(browser);
  browser.on("targetcreated", (target) => {
    if (/^(https?|wss?|ftp):/.test(target.url())) {
      note(remote, target.url(), { url: short(target.url()), second: null });
    }
  });
  const first = await open(browser);
  const frames = [];
  let again = null;
  if (first.timeline) {
    // Each frame waits on disk for the sheet: only one is held in memory.
    for (const [number, second] of seconds.entries()) {
      const { canvas, image, hash } = await draw(first, second);
      const file = `${dirname(reportPath)}${sep}frame-${number}.png`;
      await writeFile(file, image);
      frames.push({ second, canvas, hash, file });
    }
    // A new page and the other way round: what depends on chance, on the clock or on what
    // was drawn before does not come out the same.
    again = await open(browser);
    for (const frame of [...frames].reverse()) {
      const other = again.timeline ? await draw(again, frame.second) : null;
      frame.repeatable = other?.hash === frame.hash;
    }
  }
  // What a scene asked for while being drawn has had the time to be seen.
  await first.page.evaluate(() => new Promise((done) => setTimeout(done, 100)));
  const clean = await browser.newPage();
  await clean.evaluate(prepare, { count: frames.length, width, height });
  const uniform = [];
  for (const [number, { second, file }] of frames.entries()) {
    const data = await readFile(file, "base64");
    uniform.push(await clean.evaluate((frame) => window.add(frame), { data, second, number }));
  }
  const joined = await clean.evaluate(() => window.finish());
  await writeFile(sheetPath, Buffer.from(joined.jpeg.split(",")[1], "base64"));
  await writeFile(
    reportPath,
    JSON.stringify({
      timeline: first.timeline,
      font_loaded: first.fontLoaded,
      errors: [...errors.values()],
      remote: [...remote.values()],
      frames: frames.map((frame, number) => ({
        second: frame.second,
        canvas: frame.canvas,
        uniform: uniform[number],
        repeatable: frame.repeatable,
      })),
      size: joined.size,
    }),
  );
} catch (error) {
  // The last thing said is what `mcc` shows.
  process.stderr.write(`\n${error.message}`);
  process.exitCode = 1;
} finally {
  await browser.close();
}
