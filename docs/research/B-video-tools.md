# B — Zero-cost-first toolchain for agent-driven video editing

Research date: 2026-12-23. Nothing here was installed or run; it comes from web search, GitHub pages, PyPI/npm metadata and the FFmpeg filter docs.

**Reading the labels:** **[U]** = unverified (from general knowledge, a third-party blog, or a conflicting source). Versions and dates are from PyPI/npm unless noted. Star counts are as GitHub pages showed them today. `elevenlabs.io`, `docs.gyroflow.xyz` and `hyperframes.heygen.com` could not be fetched from this session (they need allowing in its network settings), so those facts come from search results or GitHub copies.

"Free for a solo commercial creator" below is a reading of the licence name, not legal advice. GPL/AGPL tools used locally do not restrict the videos you make; the obligations matter if you distribute or host the software (relevant if your own repo bundles or links them).

---

## 1. Timeline / edit representation

### Recommendation
- **Source of truth:** a small project-owned `edl.json` (with a JSON Schema): sources, ranges, transitions, overlays, audio, grade, reframe keyframes, and a `reason` for each cut. [video-use](https://github.com/browser-use/video-use/blob/main/SKILL.md) already uses this shape.
- **Renderer:** your script, `edl.json` → ffmpeg.
- **GUI handoff:** compile `edl.json` → **OpenTimelineIO** (`.otio`) for Kdenlive or Resolve.

Why not make OTIO or MLT canonical: OTIO is an interchange format with no renderer, and grades, titles and animations do not carry portably between apps. MLT XML renders, but Kdenlive and Shotcut each add their own project conventions, so hand-writing it is fragile **[U]**.

**Treat the GUI handoff as one-way** (agent → GUI → final export). Re-importing manual edits is at best cuts-only.

| Option | Licence / solo commercial | Maturity | Agent drives via | Caveats |
|---|---|---|---|---|
| [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | Apache-2.0, free | 0.18.1 (2025-11-09), releases labelled Beta | Python | Non-native adapters moved to separate packages (`OpenTimelineIO-Plugins`) |
| ffmpeg filtergraphs ([filters](https://ffmpeg.org/ffmpeg-filters.html)) | LGPL/GPL by build, free | Very mature | CLI | Long graphs are brittle. Render segments, then concat (video-use's rule); `xfade` only at transition joins |
| [MLT / melt](https://github.com/mltframework/mlt) | LGPL-2.1, free | Mature | `melt project.mlt -consumer avformat:out.mp4` **[U]** | Good second backend if you want the GUI file to be what renders |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | **Apache-2.0**, free | 0.10.65 (2026-12-23), ~113k stars, pre-1.0 and fast-moving | `npx hyperframes render`, ships agent skills; Node ≥22.19 + ffmpeg | See below |
| [Remotion](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md) | Source-available. **Free for individuals and for-profits with ≤3 employees**, commercial use included | 4.0.551 (2026-12-21) | React, CLI | Paid company licence above 3. [5.0 changes terms](https://www.remotion.dev/docs/5-0-migration); mandatory telemetry is described for the "Automators" licence **[U]**. Redundant with HyperFrames |
| [MoviePy v2](https://github.com/Zulko/moviepy) | MIT, free | 2.2.1 (2025-05-21); asks for maintainer help | Python | v2 broke v1 APIs (agents often write v1 code); slower than plain ffmpeg **[U]** |
| [Editly](https://github.com/mifi/editly) | MIT, free | npm latest 0.14.2 dated 2022-12 | JSON spec, CLI | Effectively stale; skip |

**HyperFrames with real footage: yes.** `<video>` clips take `data-start`, `data-duration` and `data-media-start` (source trim), plus `data-has-audio="true"` to keep their sound ([format reference](https://github.com/heygen-com/hyperframes/blob/main/skills/hyperframes/references/format.md)). Its [rendering guide](https://github.com/heygen-com/hyperframes/blob/main/docs/guides/rendering.mdx) covers HDR10 output, `--sdr`-style tone mapping (needs zscale) and **transparent ProRes 4444 / WebM overlays**. There is an [open HLG duplicate-frame issue #6556](https://github.com/heygen-com/hyperframes/issues/6556) (status **[U]**).
Use it for titles, lower thirds, animated captions and fully generated shorts. For long real-footage timelines, render overlays with alpha and composite with ffmpeg.

**GUI import**
- **Kdenlive** (GPL, free): native OTIO import/export rewritten in [25.04](https://kdenlive.org/fr/news/releases/25.04.0/). Early bugs included [track order inverted going to Resolve and poor missing-media handling](https://bugs.kde.org/show_bug.cgi?id=503692).
- **DaVinci Resolve** (free edition, proprietary): OTIO import since 18.5; availability in the free edition is not confirmed **[U]**. Free edition HEVC 10-bit support, especially on Linux, is doubtful **[U]**: feed it proxies or an intermediate codec.
- **Shotcut**: no OTIO support confirmed **[U]**; reach it through MLT XML (auto-editor exports it).

---

## 2. Footage understanding

| Need | Pick | Licence / version | Drive | Caveats |
|---|---|---|---|---|
| Shot detection | [PySceneDetect](https://github.com/Breakthrough/PySceneDetect) | BSD-3; 0.7.4 (2026-12-05) | CLI/Python; [`save-otio`, `save-edl`, `save-fcp`](https://www.scenedetect.com/docs/latest/cli.html) | Action-cam footage has few hard cuts; `detect-adaptive` helps, but you still need time-window scoring |
| Dead air | [auto-editor](https://github.com/WyattBlue/auto-editor) | Unlicense; 31.13.0 (2026-12-19) | CLI; `--export kdenlive\|shotcut\|resolve\|premiere\|final-cut-pro\|edl` | Audio/motion thresholds, not semantic. Poor on windy travel audio |
| Transcription | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT; 1.2.1 (2025-10-31) | Python, `word_timestamps=True`, `vad_filter=True`, int8 | Repo benchmark: `small` int8 1m42s on an i7-12700K (test clip about 13 min **[U]**). Whisper tends to drop fillers |
| Alternative | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | MIT | `whisper-cli -ml 1` (word level marked experimental) | No Python needed |
| Alignment, if needed | [WhisperX](https://pypi.org/project/whisperx/) | BSD-2; 3.8.6 | Python | Heavier; defer |

**Quality scoring** (all local, free):
- ffmpeg `blurdetect`, `signalstats` (exposure), `blackdetect`, `freezedetect`, `scdet`, `silencedetect`.
- Shake: GoPro gyro/accelerometer variance from GPMF; otherwise OpenCV optical flow or the `vidstabdetect` transforms.
- Learned quality models such as [DOVER](https://github.com/VQAssessment/DOVER): defer; licence not checked **[U]**.

**Picking highlights:** score 1–3 s windows (sharpness, exposure, shake, speech, audio energy, faces; GoPro HiLight tags **[U]**), keep the top candidates, then let the agent choose from thumbnails plus transcript.

**Letting the LLM "watch" cheaply**
1. Make a 540p or 720p SDR proxy.
2. Build one contact sheet per shot or per N seconds with timestamps burned in (ffmpeg `select`/`fps`, `scale`, `drawtext`, `tile`). Claude Code can read the image directly, with no extra API.
3. Give it a packed transcript and a scores table as text. This is [video-use](https://github.com/browser-use/video-use)'s approach: the model reads the transcript and only views filmstrip PNGs at decision points.
4. After rendering, sample frames at each cut for self-review.
5. Optional: Gemini API accepts video natively and has a free tier, but limits vary and free-tier content may be used to improve Google's products **[U]**. Do not send private or family footage without deciding that deliberately.

A contact sheet around 1500×1500 px costs on the order of a few thousand tokens **[U]**.

---

## 3. GoPro and phone specifics

**Ingest order**
1. Keep originals read-only.
2. `ffprobe` every file (codec, bit depth, transfer, frame rate, rotation, streams).
3. Extract GPMF from the originals.
4. Gyro-stabilize from the originals.
5. Build proxies.
6. Edit on proxies; render from originals or stabilized intermediates.

- **HEVC 10-bit / HDR:** check `color_transfer`. `arib-std-b67` = HLG, `smpte2084` = PQ. For SDR delivery, tone-map with `zscale` + `tonemap` (needs `--enable-libzimg`) or `libplacebo` (Vulkan). 10-bit log or flat footage that is not HDR needs a LUT, not tone mapping. Phones may also record variable frame rate; convert to constant frame rate in proxies and intermediates.
- **Proxies:** ffmpeg to H.264 SDR, short GOP. GoPro's own `.LRV` files are usable low-res copies **[U]**.
- **Chapters:** `GX010001`, `GX020001`… share the last four digits **[U]**. Join with the concat demuxer and `-c copy`. A plain concat [drops telemetry](https://www.github.com/progweb/gpx2video/issues/24); [GoPro Labs' method](https://gopro.github.io/labs/control/chapters) maps the gpmd stream and then restores metadata with `udtacopy`. The stream index varies, so read it with `ffprobe`.
- **Telemetry:** [gpmf-extract](https://github.com/JuanIrache/gpmf-extract) (ISC, 0.3.5, 2026-12-07) + [gopro-telemetry](https://github.com/JuanIrache/gopro-telemetry) (page says MIT, npm says ISC; 1.2.11, 2025-10-15). It accepts an array of chapters; expect a 1–2 s gap at file ends. [gpmf-parser](https://github.com/gopro/gpmf-parser) (Apache-2.0/MIT) is the C alternative; not needed.
- **Gyro stabilization:** [Gyroflow](https://github.com/gyroflow/gyroflow), GPLv3 (links a closed-source SDK), free. HERO5+ gyro data, lens profiles HERO6–13, HyperSmooth-already footage from HERO8. CLI flags per [`cli.rs`](https://raw.githubusercontent.com/gyroflow/gyroflow/master/src/cli.rs): inputs include videos, presets and lens-profile JSON; `--preset`, `-p` (output params), `-s` (sync), `--stdout-progress`, `-f`. GPU via OpenCL/wgpu with CPU fallback; **headless behaviour on a GPU-less cloud box is untested [U]**, so plan to run it on the local machine.
- **Fallback (phones, no gyro):** ffmpeg `vidstabdetect` → `vidstabtransform` ([vid.stab](https://github.com/georgmartius/vid.stab), LGPL-2.1+; ffmpeg needs `--enable-libvidstab`, which needs a GPL build). Crops and can wobble; apply only to shots that score shaky.
- **Lens correction:** prefer Gyroflow's profiles. Otherwise ffmpeg `lensfun` (database lookup) or `lenscorrection` (manual k1/k2).

---

## 4. Music, beat sync, loudness

- **Beats:** [librosa](https://github.com/librosa/librosa) (ISC; 1.1.0, 2026-12-14) for tempo, beats and onsets. [beat_this](https://github.com/CPJKU/beat_this) (MIT; 1.1.0, 2026-04-14) when downbeats matter. Skip [aubio](https://github.com/aubio/aubio): GPL-3, last PyPI release 2019.
- **Use:** write `beats.json`; the agent snaps cut points to beats or downbeats.
- **Loudness:** ffmpeg `loudnorm` two-pass, or [ffmpeg-normalize](https://github.com/slhck/ffmpeg-normalize) (MIT; 1.46.7, 2026-12-18). About −14 LUFS / −1 dBTP is a common social target, not an official one **[U]**. Duck music under speech with `sidechaincompress`.

**Music sources** (no source guarantees zero claims):

| Source | Use | Caveats |
|---|---|---|
| YouTube Audio Library | Safest for YouTube **[U]** | Reuse on Instagram is a grey area **[U]**; manual download |
| [Pixabay Music](https://pixabay.com/service/terms/) | Free, cross-platform per blogs **[U]** | [Some tracks are in Content ID](https://pixabay.com/blog/posts/how-to-clear-a-youtube-content-id-claim-with-a-pix-190/); keep the licence certificate, avoid shield-marked tracks |
| Meta Sound Collection | Instagram/Facebook | Reported as Meta-products only **[U]** |
| Paid library (Uppbeat, Epidemic, etc.) | Sponsored or cross-platform work | Not free, or free tiers with limits **[U]** |

Keep a `music/licenses.json` ledger: track, URL, licence, date, certificate file.

---

## 5. Color

- **LUTs:** ffmpeg `lut3d=file=x.cube` (also `haldclut`). Order: normalize each camera to Rec.709 (tone map or camera LUT) → match → creative look.
- **Camera matching:** [color-matcher](https://pypi.org/project/color-matcher/) (GPL-3.0; 0.6.0, 2025-03-30). Match a representative GoPro frame to a phone reference and bake **one LUT per camera per lighting setup**. Per-frame matching flickers. Check results by eye on a side-by-side contact sheet.
- Fine grading: hand off to Kdenlive or Resolve.

---

## 6. Reframing 16:9 → 9:16

**Recommended:** own small script: detect (faces first) → track → smooth with dead zone and max pan speed → write crop keyframes into `edl.json` → ffmpeg `crop` (via `sendcmd`). Never smooth across shot boundaries. Fall back to center crop or blurred fill, and allow a manual x-offset per shot.

- Detector: [MediaPipe](https://pypi.org/project/mediapipe/) (Apache-2.0; 1.5.0). Add [Ultralytics YOLO](https://pypi.org/project/ultralytics/) (**AGPL-3.0**; 8.4.254) only if you need people, bikes or animals.
- Ready-made: [KazKozDev/auto-vertical-reframe](https://github.com/KazKozDev/auto-vertical-reframe) (YOLO, per-scene tracking; maturity and licence not checked **[U]**) is the best one to evaluate. MakeMyClip also reframes. Kinocut's is only a center crop.
- Google's AutoFlip: maintenance status not verified **[U]**; do not build on it.
- Travel footage often has no clear subject, so expect to review every vertical cut.

---

## 7. Existing MCP servers and skills

| Project | Stars | Licence | What | Verdict |
|---|---|---|---|---|
| [browser-use/video-use](https://github.com/browser-use/video-use) | 32.7k | MIT | Claude Code skill: transcript → EDL → ffmpeg → self-check | **Best reference; borrow or fork.** Depends on ElevenLabs Scribe (paid beyond free credits, and free plan is non-commercial). Swap in faster-whisper. Speech-centric: weak for music-driven travel montages |
| [kajisho5/ffmpeg-skill](https://github.com/kajisho5/ffmpeg-skill) | 18.6k | MIT | 41 local ffmpeg tools, skill + MCP, stdlib Python | Good source of recipes; review code first |
| [MakeMyClip/editor](https://github.com/MakeMyClip/editor) | 137 | MIT | Silence/retake removal, whisper.cpp, captions, reframe, FCPXML/xmeml export, CLI+MCP+browser timeline | Closest to your needs for talking-head; young |
| [KyaniteLabs/kinocut](https://github.com/KyaniteLabs/kinocut) | 328 | Apache-2.0 | 2.4.0 (2026-12-12), ffmpeg + HyperFrames, guardrails | Optional; large tool surface |
| [samuelgursky/davinci-resolve-mcp](https://github.com/samuelgursky/davinci-resolve-mcp) | ~5k | MIT | Drives Resolve | External scripting needs **Studio (paid)**; free-edition bridge works only to 21.0.x |
| [sun-guannan/VectCutAPI](https://github.com/sun-guannan/VectCutAPI) | 2.4k (via [comparison list](https://github.com/LearnedVector/mcp-servers-for-video-editing)) | not checked | CapCut-style drafts | Not needed |
| [kevinwatt/ffmpeg-mcp-lite](https://github.com/kevinwatt/ffmpeg-mcp-lite) | 28 | not checked | Basic ffmpeg | Not needed |

**Build, don't adopt an MCP:** Claude Code already runs CLIs, so a skill plus scripts is cheaper in context and easier to control. No Kdenlive/Shotcut/MLT MCP turned up. Treat third-party skills as untrusted code: read them and pin a commit.

---

## 8. Generative integrations

### Higgsfield (paid; no free path found)
- **MCP:** `https://mcp.higgsfield.ai/mcp`, OAuth, no API key. [Needs an active paid subscription and spends plan credits](https://higgsfield.ai/creator-hub/help-center/integrations/what-is-higgsfield-mcp); "unlimited" and free generations on the website do not apply.
- **CLI:** [higgsfield-ai/cli](https://github.com/higgsfield-ai/cli) (MIT, 751 stars), `npm i -g @higgsfield/cli`, `higgsfield auth login`. Higgsfield's help pages point Claude Code to the CLI.
- **API:** [separate product](https://higgsfield.ai/blog/higgsfield-api), header `Authorization: Key ID:SECRET`, prepaid USD, per-second pricing, $5 minimum **[U]**. Example: Kling 4.0 720p about $0.126/s per Higgsfield's blog.
- **Plans [U]:** about $19 / 270 credits, $59 / 1,200, $129 / 3,000 per month ([third party](https://mcp.film/mcps/higgsfield/)).

### ElevenLabs
- **Official MCP is now hosted:** `https://api.elevenlabs.io/v1/mcp`, OAuth. The local [elevenlabs-mcp](https://github.com/elevenlabs/elevenlabs-mcp) (MIT, 1.6k) was **archived 2026-08-20**; do not build on it.
- Exposes speech generation, voices, transcription, agents, audio isolation, music and more. The Claude directory connector is reportedly restricted; add the custom URL for the full set **[U]**.
- Free tier: 10k credits/month, but **no commercial licence** and attribution required. Starter (about $6/month) is the first commercial tier; Eleven Music has extra restrictions and sources conflict **[U]**.

### Pluggable adapters
| Provider | Free? | Use |
|---|---|---|
| [Pexels](https://help.pexels.com/hc/en-us/articles/360042295174) | Yes, commercial, no attribution | Stock B-roll (check API terms) |
| [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) | 10,000 neurons/day | Images, some audio; check each model's licence |
| Gemini API | Free tier for some text/multimodal models; no free Veo or image tier reported **[U]** | Video understanding |
| Hugging Face | About $0.10/month, or removed in Oct 2026; sources conflict **[U]** | Do not rely on it |
| fal.ai, Replicate, Kling and others | Trial credits at most **[U]** | Paid adapter later |
| Local TTS / generation | Free | Piper, Kokoro, ComfyUI: licences and hardware not researched **[U]** |

**Assume there is no dependable free video-generation API.** Define one interface, `generate(kind, prompt, refs, budget) → file + provenance + cost`, and require a confirmed budget before paid calls.

---

## Recommended v1 stack
1. **ffmpeg/ffprobe** with libzimg, libvidstab, libass.
2. **`edl.json` + schema + `render.py`** (proxy preview and full render).
3. **OTIO export** to Kdenlive.
4. **PySceneDetect, auto-editor, faster-whisper.**
5. **`analyze.py`**: ffmpeg/OpenCV scores, contact sheets, packed transcript.
6. **librosa** beats + ffmpeg `loudnorm`; licensed-music folder with ledger.
7. **HyperFrames** for titles, captions, overlays and generated shorts.
8. **GoPro ingest**: ffprobe, chapter handling, HDR→SDR, proxies, gpmf-extract/gopro-telemetry; **Gyroflow** (local) or vidstab.
9. **A few Claude skills** (ingest, rough-cut, montage, vertical, review) built on the above, borrowing from video-use.

**Defer:** subject-tracking reframe (ship center crop + manual offset first), auto color matching (manual per-camera LUT first), learned quality models, beat_this, WhisperX, Remotion, MoviePy, Editly, custom MCP server, GUI round-trip, paid generation adapters (Higgsfield, ElevenLabs).

**Spike before committing (half a day each):**
1. `edl.json` → OTIO → Kdenlive with mixed GoPro and phone clips, and Resolve free if you want it.
2. Gyroflow CLI on your camera, on your machine.
3. HDR tone mapping on real clips from both devices.
4. faster-whisper speed and quality on your hardware and language (Spanish, wind noise).

## Open items
- Which GoPro and phone models, which OS, and whether there is a GPU. These decide Gyroflow, HDR handling and transcription speed.
- Whether rendering happens locally or in the cloud. Raw travel footage is large, and Gyroflow and GUI retouching favour local.
- Everything marked **[U]** above.
