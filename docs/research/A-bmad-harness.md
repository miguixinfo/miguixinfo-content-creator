# Research A: BMAD, AGENTS.md, Claude Code extensibility, driving the agent from a dashboard

Checked 2026-12-23. "Tested" means I ran it in this cloud sandbox. "Docs" means I read the official page or repo.

## 0. What changes the plan

1. **BMAD is now v7.** The v6 workflow names (`bmad-prd`, `sprint-status.yaml`, `epics.md`, create-story, dev-story) are mostly gone. Plan against v7, or deliberately pin 6.12.4.
2. **Claude Code now reads `AGENTS.md` natively** (v2.1.277+). A `CLAUDE.md` is optional.
3. **The dashboard can run on the Max login today** for personal local use, but the docs tell developers building products to use API keys (section 4).

---

## 1. BMAD method

Repo: https://github.com/bmad-code-org/BMAD-METHOD · docs: https://docs.bmad-method.org

### Versions
- npm `latest` = **7.3.0**, published 2026-12-23 04:38 UTC (today). 7.0.0 was 2026-11-30, 7.2.1 was 2026-12-07.
- Last v6 = **6.12.4** (2026-10-14).
- Needs Node >= 22. Its scripts need `uv` and Python >= 3.11.

### Non-interactive install (tested, exit 0)
```bash
npx -y bmad-method@7.3.0 install -d <dir> -m method -t claude-code -y
```
**Pinned and multi-agent variant (tested, recommended):**
```bash
npx -y bmad-method@7.3.0 install -d <dir> \
  -m 'core-tools#v7.3.0,method#v7.3.0' -t claude-code,codex -y
```
- **Pin with `#v7.3.0`.** Pinning only the npm version is not enough: the unpinned install took skills from `main` (commit 2047f07), not from the tag (8ab4695). The pinned install recorded the tag commit in `skills-lock.json`.
- Flags: `-d/--directory`, `-m/--modules`, `-t/--tools`, `--list-tools`, `-y/--yes`, `--action`, `--no-telemetry`, `--copy` (no symlinks), `--debug`.
- Without `-y` the installer refuses to run inside a coding agent.
- v6-only flags such as `--output-folder` are not in v7.

### Modules (`-m` codes)
| Code | Contents |
|---|---|
| `core-tools` | always installed: the `bmad` agent, facilitate, brainstorming, research, review, customize |
| `method` (alias `bmm`) | the SDLC method |
| `toolsmith` | author skills and modules, with evals. Useful for this harness |
| `creative` (alias `cis`) | creative director: scripts, stories, characters, studio rooms. Relevant to content planning. Install tested |
| `founder` | business documents |
| `tea` | test architect |
| `bmad-loop` (alias `loop`) | unattended ticket-by-ticket orchestrator, marked **experimental** |

`-y` without `-m` installs `method` and `toolsmith`.

### Step 2: setup (the installer does not create `_bmad/`)
Interactive route: open the agent and say `bmad setup`. Headless route (tested):
```bash
S=$PWD/.claude/skills
cat > /tmp/answers.toml <<'EOF'
[modules."core-tools"]
"design_system" = ""
[modules."method"]
"repo_topology" = "monorepo"
EOF
uv run --no-cache $S/bmad/scripts/setup.py --project-root $PWD --skill $S/bmad --root $S \
  --module-answers /tmp/answers.toml
```
Without the answers file it fails with: `error: pending question modules.core-tools.design_system has no answer; pass --module-answers (run --list-config-questions first)`. The BMAD skill tells agents not to answer these on the user's behalf.

### Resulting tree (tested, `-t claude-code`, after setup)
```
skills-lock.json                  # commit this
.claude/skills/
  bmad  bmod-core-tools  bmod-method
  bmad-{advanced-elicitation,brainstorming,customize,deep-recon,distill,facilitate,forge-idea,party-mode,review,shard-pro}
  bmad-agent-{analyst,architect,dev,pm,po,ux-designer}
  bmad-{build,build-auto,code-review,project-context,retrospective,walkthrough}
_bmad/
  config.toml                     # [core] project_name, output_folder; module answers
  custom/.gitignore               # ignores *.user.toml
  scripts/  method/scripts/tickets.py  render/
_bmad-output/                     # default output folder (empty)
```
With `-t claude-code,codex` the files live in `.agents/skills/` and `.claude/skills/*` are symlinks to them (tested, 25 skills each).

### Point output to `docs/` (tested)
Add to `_bmad/custom/config.toml` (committed team override; do not edit `_bmad/config.toml`):
```toml
[core]
output_folder = "{project-root}/docs"
```
`resolve_config.py` then returned the `docs` path. v7 has one `output_folder`, not separate planning and implementation folders.

**Cloud/fresh-clone trap:** `active_initiative` is normally written to `_bmad/custom/config.user.toml`, which is gitignored. Cloud agents on a fresh clone would not have it. Setting it in the committed `config.toml` also resolved (tested); this is my workaround, not a documented convention. The named folder must exist, with its `initiative-<slug>.md`.

### v7 artifacts and default paths
Layout from the shipped method help (I did not run the planning workflows to generate documents):
```
<output_folder>/
  initiative-<slug>/
    initiative-<slug>.md          # spec for the body of work
    prd-<slug>/                   # PRD
    arch-spine-<slug>/            # architecture
    ux-system-<slug>/
    tickets/
      tickets.toml                # [[epic]] list
      epic-<slug>/
        epic-<slug>.md
        epic-<slug>-retrospective.md
        tickets/
          tickets.toml            # [[entry]] stories
          story-<slug>.md
          story-<slug>-result.md  # build record, owns status
  backlog/
```
- **Brief:** `<output_folder>/brief-<slug>/` before an initiative exists, or inside the initiative.
- General document path: `{output_folder}/{active_initiative}/{id}-{slug}` (`bmad-facilitate/customize.toml`).
- **There is no `epics.md` or `sprint-status.yaml`.** Status comes from `uv run _bmad/method/scripts/tickets.py --project-root . status`.

### Who does what in v7
| Need | v7 (`method`) | v6.12.4 equivalent |
|---|---|---|
| Product brief | `bmad-agent-analyst` (Mary), template `brief` | `bmad-product-brief` |
| PRD | `bmad-agent-pm` (John), `prd` / `prd-epic` | `bmad-prd` |
| Architecture | `bmad-agent-architect` (Winston), `arch-spine` / `arch-epic` | `bmad-architecture` |
| Epics and stories | `bmad-agent-po` (Sofia) | `bmad-create-epics-and-stories` |
| Sprint planning | `bmad-agent-po`, board and `tickets.py status` (no sprint skill) | `bmad-sprint-planning` |
| Create story | `bmad-agent-po` (refine) | folded into `bmad-build` / `bmad-spec` |
| Dev story | `bmad-agent-dev` (Amelia): BUILD, ORCHESTRATE, DEBUG | `bmad-build` |
| Code review | `bmad-code-review` | `bmad-code-review` |

`bmad-build` and `bmad-build-auto` still ship in v7 but are marked deprecated. Amelia never pushes and guards `main`/`master`.

### v6 fallback (tested, exit 0)
```bash
npx -y bmad-method@6.12.4 install --directory <dir> --modules bmm --tools claude-code --output-folder docs --yes
```
Gives `_bmad/`, 29 skills in `.claude/skills/`, `docs/`. Config: `planning_artifacts = docs/planning-artifacts` (`briefs/`, `prds/`, `architecture/`, `epics.md`), `implementation_artifacts = docs/implementation-artifacts` (`sprint-status.yaml`).

**Recommendation:** start a new repo on v7, pinned. It is under four weeks old and releasing fast, so upgrade only on purpose. If it must match an existing v6 software factory, use 6.12.4; `bmad migrate method` moves it later (the v6 installer itself calls that migration "still in beta").

---

## 2. AGENTS.md

Sources: https://github.com/agentsmd/agents.md (site https://agents.md was blocked from this sandbox) and https://code.claude.com/docs/en/memory

### Standard
- Plain Markdown, no required fields.
- Nested files are allowed; **the closest one to the edited file wins**; explicit chat prompts override.
- Agents are expected to run the checks listed in it.

### Claude Code behaviour (docs)
- Reads `AGENTS.md` directly since **v2.1.277**, but by default **only if there is no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md`** in the working directory or above.
- Nested `AGENTS.md` loads when Claude reads a file in that subdirectory. `@path` imports are expanded (max depth 4).
- Not read: `AGENTS.override.md`, `AGENTS.local.md`, anything under `.agents/`.
- Trap: adding a `CLAUDE.local.md` silently stops `AGENTS.md` loading.
- If you want Claude-only additions, create a `CLAUDE.md` whose first line is `@AGENTS.md`. This also covers older versions and sessions that cannot load it.
- Keep it under about 200 lines; move procedures to skills, path-specific rules to `.claude/rules/*.md`.
- Gemini CLI needs `{"context":{"fileName":["AGENTS.md"]}}` in `.gemini/settings.json`.

**Recommendation:** `AGENTS.md` as the single source, plus a two-line `CLAUDE.md` with `@AGENTS.md`. `bmad-project-context` can generate and audit it.

---

## 3. Claude Code extensibility

Latest npm `@anthropic-ai/claude-code` = 2.1.357, same as installed here.

### Formats
**Skills** — `.claude/skills/<name>/SKILL.md` ([docs](https://code.claude.com/docs/en/skills)). Also nested `<subdir>/.claude/skills/`, `~/.claude/skills/`, and plugin `skills/`.
```yaml
---
name: edit-travel-video
description: What it does and when to use it
---
```
Claude-specific extras: `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `allowed-tools`, `disallowed-tools`, `model`, `effort`, `context`, `agent`, `background`, `hooks`, `paths`, `shell`.

**Subagents** — `.claude/agents/<name>.md` ([docs](https://code.claude.com/docs/en/sub-agents)). `name` and `description` required. Optional: `tools`, `disallowedTools`, `model` (`sonnet|opus|haiku|fable|<full id>|inherit`), `effort`, `skills`, `mcpServers`, `permissionMode`, `maxTurns`, `memory`, `background`, `isolation: worktree`, `hooks`, `color`.

**Slash commands** — merged into skills. `.claude/commands/*.md` still works; use skills for new work.

**Hooks** — `.claude/settings.json` ([docs](https://code.claude.com/docs/en/hooks)):
```json
{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[
  {"type":"command","command":"${CLAUDE_PROJECT_DIR}/.claude/hooks/guard.sh","args":[]}]}]}}
```
Handler types: `command`, `http`, `mcp_tool`, `prompt`, `agent`. Exit 2 blocks. Events include `SessionStart`, `PreToolUse`, `PostToolUse`, `Stop`, `SubagentStop`, `SessionEnd`.

**MCP** — `.mcp.json` at repo root ([docs](https://code.claude.com/docs/en/mcp)), `{"mcpServers":{...}}`, with `${VAR}` / `${VAR:-default}` expansion, so no secrets in git. Interactive sessions ask approval; **`claude -p`, the SDK and cloud sessions load them without asking**.

**Plugins** ([manifest](https://code.claude.com/docs/en/plugins/manifest-reference), [marketplaces](https://code.claude.com/docs/en/plugin-marketplaces)):
```
plugins/video-editing/
  .claude-plugin/plugin.json      # only "name" required
  skills/<name>/SKILL.md
  agents/*.md
  hooks/hooks.json
  .mcp.json
  scripts/
.claude-plugin/marketplace.json   # name, owner, plugins[{name, source:"./plugins/video-editing"}]
```

### Cross-agent standard: yes, Agent Skills
- Spec: https://agentskills.io/specification (read from https://github.com/agentskills/agentskills).
- Fields: `name` (required, lowercase-hyphen, <=64, equals folder name), `description` (required, <=1024), `license`, `compatibility`, `metadata`, `allowed-tools`. Folders `scripts/`, `references/`, `assets/`. Keep `SKILL.md` under 500 lines.
- Listed clients include Claude Code, ChatGPT & Codex, Cursor, Gemini CLI, GitHub Copilot, VS Code, OpenCode, Goose, Amp, Junie, Roo Code, Kiro.
- `.agents/skills/` is the shared convention. Gemini CLI reads `.gemini/skills/` or `.agents/skills/` (repo docs). The `skills` CLI maps Codex, Cursor, Copilot, Gemini CLI to `.agents/skills`.
- Claude Code documents `.claude/skills/`, **not** `.agents/skills/`, so symlink (or copy) between them.
- AGENTS.md users per agents.md repo include Codex, Cursor, Jules, Amp, Factory, goose, opencode, Zed, Warp, Devin, VS Code, Gemini CLI (with config).
- **Not verified** against Codex or Cursor vendor docs (`developers.openai.com`, `cursor.com` blocked here).

### Recommended packaging
1. Author content skills as **standard Agent Skills** in `.agents/skills/<name>/`, symlinked into `.claude/skills/`. Use only spec frontmatter in portable skills; put deterministic work (ffmpeg, API calls) in `scripts/`.
2. Keep Claude-only pieces (subagents, hooks, `model`, `context: fork`) in `.claude/` as a thin adapter.
3. Add **plugins + a repo marketplace** only when bundles need to be versioned or reused in other repos. A plugin is the natural unit for "skills + agents + MCP for one capability", but it is Claude-specific and namespaces skills as `plugin:skill`.
4. Add skills with `npx skills add <source>` and commit `skills-lock.json`. Review third-party skills first: `-p` runs repo hooks and MCP servers without a trust prompt.
5. Note that BMAD installs into the same skill folders; a `bmad-` prefix vs your own prefix keeps them apart.

---

## 4. Driving Claude Code from a local dashboard

### Option A: Claude Agent SDK
- TypeScript `@anthropic-ai/claude-agent-sdk` **0.3.357**; Python `claude-agent-sdk` **0.2.204** (PyPI).
- Runs the Claude Code binary; loads `.claude/` skills, `CLAUDE.md`, MCP, hooks, subagents, plugins. Sessions, permission callbacks (`canUseTool`), interrupt, streaming.
- Docs: https://code.claude.com/docs/en/agent-sdk/overview

### Option B: `claude -p` subprocess
```bash
claude -p "cut seconds 3-5 of clip X" --output-format stream-json --verbose \
  --include-partial-messages --permission-mode acceptEdits --allowedTools "Bash(ffmpeg *),Read"
claude -p "now add a fade" --resume <session_id> --output-format stream-json --verbose
```
- Docs: https://code.claude.com/docs/en/headless
- **Do not use `--bare` on a subscription:** it ignores the claude.ai login and `CLAUDE_CODE_OAUTH_TOKEN`. The docs say `--bare` **will become the default for `-p`**, so pin and test the CLI version.
- Since v2.1.302 `-p` starts in Manual mode if nothing sets a permission mode, so unapproved tool calls are denied.

**Recommendation:** TypeScript SDK in a small local backend, pushing events to the browser over SSE or WebSocket. Put the agent behind an interface so another agent's CLI can be swapped in.

### Max subscription: what the docs and terms say
- [Help article](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan) (dated 2026-10-30): when signed in with your Claude plan, **the Agent SDK and `claude -p` draw from subscription limits**. The June 2026 change to split them off was paused. Since 2026-10-07 Max also includes monthly API credits, used only when running with an API key from a linked Console organization.
- [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance): OAuth is for subscribers' ordinary use of Claude Code and native apps; **developers building products or services, including with the Agent SDK, should use API keys**; third parties may not offer claude.ai login or route other users' requests through plan credentials. Plan limits assume ordinary individual use.
- [SDK overview](https://code.claude.com/docs/en/agent-sdk/overview): no claude.ai login or rate limits in third-party products unless approved.

**My reading (interpretation, not a ruling):** you running your own unmodified Claude Code, on your own machine, with your own login, for yourself, fits what the help article describes. It stops fitting if anyone else uses the dashboard, if it is hosted as a service, or if it collects or stores OAuth tokens. Heavy unattended publishing automation may strain "ordinary individual use". No page I found addresses a "personal local dashboard" explicitly. Terms: https://www.anthropic.com/legal/consumer-terms (not read).

**Practical:** log in once with `claude` / `claude auth login`; make sure `ANTHROPIC_API_KEY` is **unset** (in `-p` it always wins and bills the API). For headless use, `claude setup-token` gives a one-year `CLAUDE_CODE_OAUTH_TOKEN`. Keep an API-key switch in config for later.

---

## Not verified
- BMAD planning workflows were not run end to end; artifact paths come from the shipped skill and help files.
- Running v7 skills under Codex or other agents (only the file install was tested).
- Codex and Cursor vendor docs; the agents.md and agentskills.io websites (their GitHub repos were read).
- The Consumer Terms text itself.
- Long docs pages (skills, sub-agents, MCP, hooks) were read only up to the first 100k characters.
- Windows symlink behaviour for `.agents` / `.claude` (BMAD offers `--copy`). Relevant if you develop on Windows.
