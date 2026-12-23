# C. Storage, metadata, publishing, trends, analytics, design handoff, dashboard

Research date: 2026-12-23.

## How to read this
- **[R]** = I opened the source page (only the rclone docs source on GitHub and the Postiz README).
- **[S]** = from web-search summaries of the linked pages; I did not open them. Many are vendor blogs.
- **[U]** = unverified: from model background knowledge, or sources conflict. Check before building on it.
- Links were not all opened or checked; a few official ones (Trends apply page, pytrends, Reddit policy, GDELT, content publishing, TikTok get-started, tool home pages) come from background knowledge and may have moved.
- `rclone.org` and `developers.google.com` did not resolve in this cloud session. Allow them in the session's network settings to verify Google-side claims first-hand.

---
## 1. Content store and cloud sync

### Facts
- **bisync** reportedly left beta in rclone v1.71 [S] ([changelog](https://rclone.org/changelog/)). Latest is v1.76.1, 2026-12-09 [R]. The docs still call it an "advanced command, use with care" [R] ([bisync docs](https://rclone.org/bisync/), [source](https://github.com/rclone/rclone/blob/master/docs/content/bisync.md)).
  - Safety: `--check-access` (needs `RCLONE_TEST` files on both sides), `--max-delete` (default 50%), `--dry-run`, `--resilient --recover --max-lock 2m`, `--conflict-resolve`. `--resync` only for the first run or repair; it can bring back deleted files [R].
  - Folder renames become delete + copy unless `--track-renames`; files changing mid-run cause trouble (bad while rendering) [R].
  - Use `--drive-skip-gdocs` [R].
- **Own OAuth client is now required in practice**: rclone says its shared Drive client_id is being retired and stops working during 2026 [R] ([drive docs](https://rclone.org/drive/#making-your-own-client-id)).
  - Google Cloud project → enable Drive API → consent screen "External" → "Desktop app" OAuth client → give ID/secret to rclone [R].
  - **Publish the app.** In "Testing" the grant expires after 7 days. Unverified personal use shows a warning screen but works [R].
  - Scope: `drive.file` is least privilege but rclone then sees only files it created, so footage you drop into Drive from the phone is invisible. Use `drive` for that case [R for scope behaviour].
- **Limits**: about 750 GiB upload/day (undocumented by Google, per rclone) [R]; Google's quota page reportedly mentions a 1 TiB/day limit not yet enforced [U, conflict]. About 2 files/s, so many small files are slow; large files are fast. `--drive-chunk-size` default 8 MiB; raise to 64–128 MiB for video (uses RAM per transfer) [R]. `--drive-stop-on-upload-limit` [R].
- **Quotas/billing**: 1,000,000 quota units/min/project and 325,000/min/user for new projects; Google announces tier/billing changes (higher limits need "Scaled Tier" from 2026-11/2027-04, overage charges planned) [S] ([limits](https://developers.google.com/workspace/drive/api/guides/limits), [quotas](https://developers.google.com/workspace/drive/api/guides/quotas)). One-person use should sit far below this [U].
- Free Drive storage is 15 GB shared with Gmail/Photos [U]. GoPro footage will need paid storage.

### Alternatives
| Option | Verdict |
|---|---|
| Google Drive for desktop | No official Linux client [U]; app-level mirroring, hard to script per project. Fine as a manual extra on Win/mac. |
| git-annex (+rclone special remote) | Powerful, but puts media bookkeeping in git and is complex. Against the "media never near git" rule. [U] |
| DVC gdrive remote | Built-in OAuth app is blocked by Google, needs own client; content-addressed cache makes Drive unreadable to humans [S] ([DVC docs](https://dvc.org/doc/user-guide/data-management/remote-storage/google-drive), [issue](https://github.com/treeverse/dvc/issues/10516)). No. |
| restic | Backup, not sync: encrypted, versioned snapshots. Good **complement** for raw footage ([docs](https://restic.readthedocs.io/)) [U]. |

### Recommendation
**rclone, with explicit per-project push/pull as the default, not continuous bisync.**
- `push` / `pull` = `rclone copy` (never deletes). Mirroring with deletes is opt-in: `rclone sync --backup-dir <remote>:_trash/<date>`, dry-run shown first.
- `raw/` is immutable (add-only, `--immutable`). `renders/` can be regenerated.
- bisync only if two machines really edit the same project; per project, with the safety flags, never during a render.
- Sync is not backup.

### Pluggable backend
rclone already abstracts Drive, S3/R2/B2, OneDrive, SFTP/SMB NAS, so keep the interface small and ship one implementation:
```python
class StorageBackend(Protocol):
    def capabilities(self) -> set[str]            # "hashes", "public_url", "trash"
    def status(self, project: str) -> Diff        # local-only / remote-only / differs
    def push(self, project, include, *, dry_run=True) -> Report
    def pull(self, project, include, *, dry_run=True) -> Report
    def public_url(self, path, ttl_s) -> str | None   # S3/R2 presigned; useful for Instagram
```
Config per project: `storage: {backend: rclone, remote: "gdrive:ContentStore/acme", policy: copy}`. Secrets stay in `rclone.conf` / OS keychain, never in the repo or content store.

R2: free 10 GB-month, $0.015/GB-month after, no egress fees [S] ([pricing](https://developers.cloudflare.com/r2/pricing)). B2 pricing not checked.

### Keeping media out of git (layers)
1. **Content root outside the repo** (`CONTENT_ROOT=~/ContentStore`); the tool refuses to start if it resolves inside a git work tree. This is the main guarantee.
2. `.gitignore`, allowlist-minded: video, audio, image, archive, LUT/project-cache extensions; `content/`, `*.sqlite*`, `.env`, `rclone.conf`.
3. `pre-commit` (+ `pre-push`): [`check-added-large-files`](https://github.com/pre-commit/pre-commit-hooks) (e.g. 1 MB), a custom magic-byte/MIME check that catches renamed media, and [gitleaks](https://github.com/gitleaks/gitleaks). Tiny test fixtures only in one allowlisted folder, or generated by ffmpeg in tests.
4. CI job running the same checks over the whole PR history, not just the tip. CI runs **after** the push, so it blocks merge, not upload.
5. Server side: GitHub rejects files >100 MB; push rulesets can block paths/extensions/sizes, but plan availability for private repos needs checking [U] ([docs](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets)).
6. Agent rules in AGENTS.md plus a tool hook denying `git add -f` and `--no-verify`.

Note: cloud agent sessions cannot see the local content store. Develop in the cloud with synthetic fixtures; run media work locally.

---
## 2. Metadata and indexing (design proposal)
```
$CONTENT_ROOT/
  accounts/<account>/account.yaml         # platform IDs, niche, tone, cadence; token *reference* only
  projects/<project>/
    project.yaml                          # type, brand kit, target accounts, storage, defaults
    library/raw/  library/assets/         # immutable footage, music, fonts
    videos/<yyyymmdd-slug>/
      video.json                          # manifest (source of truth)
      idea.md  script.md
      edit/timeline.json
      renders/v001.mp4
      publications/<account>-<platform>.json
      metrics/<publication>.jsonl         # append-only snapshots
  .index/library.sqlite                   # rebuildable, never synced
```
- YAML for human-edited config; JSON validated by JSON Schema (with `schema_version`) for machine-written manifests.
- `video.json`: id (ULID), title, status, format/duration, asset list with relative path + size + hash + origin (camera / AI model / stock) + licence, generation prompts/model/seed/cost, `ai_disclosure`, approved render, history.
- **Two state machines**, because one video goes to several accounts:
  - video: `idea → script → production → render → review → approved` (+ `rejected`, `archived`)
  - publication: `draft → scheduled → publishing → published → measured` (+ `failed`)
- Transitions only through one library/CLI (atomic write, event log) so agent and dashboard cannot diverge. Store platform post ID before retrying, to avoid double posts.
- **Index: files are truth, SQLite is a cache** ([SQLite](https://www.sqlite.org/whentouse.html)): WAL mode, FTS5 for scripts/tags, `reindex` command + file watcher. Plain-file scanning is fine for tens of videos but weak for filtering and metrics. Do not put the live DB in a synced folder.

---
## 3. Publishing APIs

### Instagram (Reels)
| | Instagram Login | Facebook Login |
|---|---|---|
| Needs a linked Facebook Page | No | Yes |
| Professional (Business/Creator) account | Yes | Yes |
| Hashtag search | No (documented under Facebook Login) | Yes |

[S] ([business login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login), [hashtag search](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/hashtag-search)). "No hashtag search" on Instagram Login is partly [U]: one summary mentioned a "Unified Login" with the same limit.
- Publishing limit: 100 API posts per account per rolling 24 h; some Meta examples still show 50. Read `GET /<IG_ID>/content_publishing_limit` [S] ([overview](https://adaptlypost.com/blog/instagram-api-100-posts-per-24-hours-limit)).
- Tokens (Instagram Login): short-lived → 60-day; refresh via `/refresh_access_token` once ≥24 h old and before expiry; after 60 days unrefreshed you must log in again [S]. Run a weekly refresh job with an alert. Facebook Login token behaviour differs (long-lived Page tokens) [U].
- Multi-account: one Meta app; own accounts work with Standard Access without App Review, each account added/authorised in the app dashboard [S/U] ([guide](https://emit-solution.com/en/blog/instagram-feed-website-without-app-review)). One search hit mentioned a change for new apps in late October 2026 whose content I could not determine [U]. **Prove this with a spike before committing.**
- Flow: create media container → poll → `media_publish`. The video must be at a public HTTPS URL or sent by resumable upload; which login path supports resumable upload needs checking [U] ([content publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing)). This may require R2 presigned URLs.

### YouTube
- Since 2026-06-01 `videos.insert` has its own bucket: **100 uploads/day/project by default** (cost 1); other calls share 10,000 units (`videos.update` 50, thumbnails 50, captions.insert 400) [S] ([revision history](https://developers.google.com/youtube/data/revision_history), [quota audits](https://developers.google.com/youtube/data/guides/quota_and_compliance_audits)).
- **Changed 2026-11-02:** uploads from unverified projects are no longer forced private; no audit needed for public/unlisted [S] ([videos](https://developers.google.com/youtube/data/reference/rest/v3/videos), [upload guide](https://developers.google.com/youtube/data/guides/uploading_a_video)). Some older pages still say otherwise; test with one upload. Omitted privacy may default to public, so always set it. Audit still needed for more quota.
- Shorts: no separate endpoint; vertical/square up to 3 min is classified automatically [U].
- Publish the OAuth app, or refresh tokens expire weekly [U for YouTube scopes; R for Drive].
- Data retention: non-authorized API data max 30 days, then refresh or delete [S] ([developer policies](https://developers.google.com/youtube/terms/developer-policies)).

### TikTok
- Unaudited clients: posts are private-only, max 5 posting users/24 h [S] ([content sharing guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines)).
- TikTok's guidelines, as I remember them, list a utility to upload to your own or your team's accounts as **not acceptable** for audit. My search did not reproduce the wording [U]. Read the page before planning on approval.
- Practical route: upload to the creator's inbox as a draft and finish on the phone [S/U] ([Content Posting API](https://developers.tiktok.com/doc/content-posting-api-get-started)). No watermarks or promo text added by the app [S].

### Others
- **Facebook Reels**: Pages only, 30 API Reels per Page/24 h, 3–90 s [S] ([Meta docs](https://developers.facebook.com/docs/video-api/guides/reels-publishing), [overview](https://postgate.studio/how-to/facebook-reels-api)).
- **Threads**: 250 posts/24 h per profile, free API [S] ([overview](https://blog.lots.social/threads-api-free-access-posting-limits-app-review)).
- **X**: pay-per-use, no general free tier; about $0.015 per post, $0.20 if it has a link [S] ([overview](https://www.postzen.dev/blog/twitter-api-pricing)). Skip in v1.
- **Pinterest**: trial access pins are visible only to you; Standard needs review (video demo per third parties) and can take weeks [S] ([access tiers](https://developers.pinterest.com/docs/key-concepts/access-tiers/)).

### Adopt or build
- **[Postiz](https://github.com/gitroomhq/postiz-app)**: AGPL-3.0, public API, MCP, CLI, covers IG/YouTube/TikTok/FB/Threads/Pinterest/X [R]. Needs Postgres, Redis, Temporal; 4 GB RAM recommended [S] ([requirements](https://docs.postiz.com/installation/system-requirements)). **You still create your own developer apps and pass each platform's review** [R].
- **[Mixpost](https://github.com/inovector/mixpost)**: free Lite (MIT) has no Instagram; Pro is paid (about $299 once) [S].
- **Recommendation: own thin adapters** (`validate / publish / status / metrics / refresh_auth`) for Instagram and YouTube first. Keep a `PostizPublisher` as a later optional adapter if the platform count grows. Postiz removes plumbing, not platform approval.
- Require human approval before publish; idempotency keys; per-account rate counters.

### Account-safety risk (affects the niche-testing plan)
Platforms require labels on realistic AI content and reportedly limit or demonetise mass-produced, repetitive or reused content [S, secondary and inconsistent] ([summary](https://www.postora.org/blog/ai-generated-content-labels-social-media-2026)). Running several automated accounts carries suspension risk: stay on official APIs, do not cross-post identical files between accounts, keep a human review step, and set the disclosure flag.

---
## 4. Trend research at zero cost
| Source | Automate? | Limits / notes |
|---|---|---|
| Google Trends official API | Apply only | Invite-only alpha since 2025-07; many applicants get no reply [S] ([apply](https://developers.google.com/search/apis/trends)) |
| pytrends | No | Repo archived 2025-04-17 [S] ([repo](https://github.com/GeneralMills/pytrends)). `trendspyg` is an alternative, but unofficial scraping, can 429 or break [S] ([repo](https://github.com/flack0x/trendspyg)) |
| Google Trends "trending" RSS | Yes, light use | `https://trends.google.com/trending/rss?geo=ES` [U] |
| YouTube Data API | Yes | `mostPopular` covers only Music, Movies, Gaming since 2025-07 [S]. `search.list` has its own bucket, about 100 calls/day [S]. 30-day retention rule |
| Reddit API | Only if approved | Approval mandatory; reports say new public-API requests closed 2026-10-31 (dates conflict); free non-commercial 100 QPM [S/U] ([policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy)). Treat as unavailable; no scraping |
| TikTok Creative Center | Manual / assisted browsing | Free web UI ([link](https://ads.tiktok.com/business/creativecenter)) [S]; no official trends API for this use and scraping is against terms [U] |
| Instagram hashtag search | Yes (Facebook Login) | 30 unique hashtags per account per rolling 7 days; top/recent media calls count too [S] ([docs](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/hashtag-search)) |
| Wikipedia pageviews | Yes | Reported 2026 limits: 10 req/min anonymous, 200 with a compliant User-Agent [S] ([limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits)). Use a generic client name plus project URL as contact |
| GDELT DOC 2.0 | Yes | Free, no key [S]; about 1 request per 5 s [U] ([docs](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/)) |
| Hacker News API | Yes | Free, tech niches only ([repo](https://github.com/HackerNews/API)) [U] |
| RSS / Google News RSS | Yes | Cache, respect each feed's terms; Google News RSS is meant for personal, non-commercial use [U] |
| Exploding Topics | Manual | Limited free plan/newsletter; API not free [S] |

v1: YouTube + Wikipedia + GDELT + RSS + Trends RSS, cached daily, each signal stored with source and date; TikTok/Instagram inspiration as human-pasted links.

---
## 5. Analytics read-back
- **Instagram Reels** (`GET /<media-id>/insights`): `views`, `reach`, `likes`, `comments`, `saved`, `shares`, `total_interactions`, `ig_reels_avg_watch_time`, `ig_reels_video_view_total_time`, `reels_skip_rate`. `plays` and `impressions` are retired (a request naming them fails) [S; names of some metrics U] ([insights reference](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/insights)). Needs the insights permission.
- **YouTube Analytics API**: `views` (Shorts counts every start/replay since 2025), `engagedViews`, `averageViewDuration` [S]; `averageViewPercentage`, `estimatedMinutesWatched`, `subscribersGained`, retention curve via `audienceWatchRatio` by `elapsedVideoTimeRatio` [U] ([metrics](https://developers.google.com/youtube/analytics/metrics)).
- Loop: snapshot at 1 h, 24 h, 7 d, 28 d; append to `metrics/*.jsonl`; record hypothesis tags (hook, format, length, niche) on each video so the agent compares like with like. Small samples: report them as hints, not conclusions.

---
## 6. Claude Design
- Anthropic Labs visual design tool at [claude.ai/design](https://claude.ai/design), launched 2026-04-17 as beta/research preview [S] ([announcement](https://www.anthropic.com/news/claude-design-anthropic-labs), [product](https://claude.com/product/design), [get started](https://support.claude.com/en/articles/14604416-get-started-with-claude-design)). Current beta status not confirmed.
- Outputs: interactive designs/prototypes; export as HTML bundle, PPTX, PDF, Google Slides [S] ([admin guide](https://support.claude.com/en/articles/14604406-claude-design-admin-guide-for-team-and-enterprise-plans)).
- Handoff: Share → Export, or the design-name menu → **"Hand off to Claude Code"**; produces a handoff bundle (design intent, components, styling) passed to Claude Code with one instruction, local or web [S]. Requires a plan that includes Claude Code [S].
- Claude Code also has a `/design` command (research preview since August 2026) [S].
- Suggested use: design 4 screens (library, video detail with player/trim, review queue, chat panel) with realistic fake data; hand off; treat output as a visual spec and rebuild as components; keep the bundle in `docs/design/`.

---
## 7. Dashboard stack
| | For | Against |
|---|---|---|
| FastAPI + React/Vite | Direct access to Python media libs; good typed API | Two languages in the app layer, client types must be generated |
| Next.js | Batteries included | SSR/server components add nothing locally; long-running jobs, watchers and streaming agent processes fit badly |
| **Node (Hono) + React/Vite** | One language UI-to-server, shared schemas; same runtime as Chrome rendering; TypeScript Agent SDK; small | Python tools are called as subprocesses |

**Recommendation: Hono + React/Vite in TypeScript** ([Hono](https://hono.dev/), [Vite](https://vite.dev/)).
- Keep the dashboard thin: it reads manifests/SQLite and calls the same CLI the agent uses. Python media tools stay behind that CLI (JSON in/out), so no business logic lives in the web server. If most core logic ends up as Python libraries, FastAPI becomes the better choice.
- Chat: [Claude Agent SDK](https://docs.claude.com/en/api/agent-sdk/overview) (Python and TypeScript), streamed over SSE, behind an `AgentRunner` interface so another agent can be swapped in. Using your own subscription for personal local use reportedly works; offering claude.ai login in a product is not allowed; billing rules changed or were paused in mid-2026 [S/U]. Check current terms.
- Video: HTTP range requests; generate H.264 proxies, since GoPro HEVC may not play in the browser [U].
- Trim: UI stores in/out points in the timeline; server runs ffmpeg to a new version. Stream copy is fast but cuts on keyframes; re-encode for exact cuts. Never overwrite raw.
- **Security**: the chat drives an agent with file/shell access. Bind to 127.0.0.1, check Origin/Host, require a session token, keep agent permission prompts on. For phone access use a private VPN (e.g. Tailscale), not a public port.

---
## Spikes to run before building
1. Instagram: one Reel to two own accounts from one app (access level, token refresh, resumable vs public URL).
2. YouTube: one public upload from a new unverified project.
3. rclone: own client_id, published consent screen, a multi-GB push/pull.
4. TikTok: read the Content Sharing Guidelines; try an inbox draft upload.
