"""Story 9.6, second part: the hook stops a paid MCP with no permit and direct paid calls.

The events are those Claude Code hands to a `PreToolUse` hook. Nothing is connected or run:
the commands are only text.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude/hooks"
NOON = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def load(script: Path) -> Any:
    spec = importlib.util.spec_from_file_location("paid_guard", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["paid_guard"] = module  # for its dataclasses
    spec.loader.exec_module(module)
    return module


guard = load(HOOKS / "paid_guard.py")


def guard_json(root: Path, service: str, content: str | None = None, **changes: Any) -> Path:
    folder = root / "integrations" / service
    folder.mkdir(parents=True, exist_ok=True)
    document = {
        "schema_version": 1,
        "mcp_url": f"https://mcp.{service}.ai/mcp",
        "mcp_command": None,
        "mcp_servers": [service],
        "mcp_env": [],
        "free_tools": [],
        "paid_hosts": [f"api.{service}.ai", f"mcp.{service}.ai"],
        "unit": "credits",
        **changes,
    }
    (folder / "guard.json").write_text(content or json.dumps(document), "utf-8")
    return folder


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A copy with the real hooks and ElevenLabs, and an invented Higgsfield folder."""
    root = tmp_path / "repo"
    shutil.copytree(HOOKS, root / ".claude/hooks", ignore=shutil.ignore_patterns("__pycache__"))
    elevenlabs = root / "integrations/elevenlabs"
    elevenlabs.mkdir(parents=True)
    shutil.copy(ROOT / "integrations/elevenlabs/guard.json", elevenlabs)
    guard_json(root, "higgsfield", free_tools=["show_balance"])
    return root


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "state"


def permit(
    state: Path,
    service: str = "higgsfield",
    tool: str = "generate_video",
    at: datetime | None = None,
    name: str = "spn_1",
    content: str | None = None,
) -> Path:
    folder = state / "mcp-permits" / service
    folder.mkdir(parents=True, exist_ok=True)
    created = (at or datetime.now(UTC)).isoformat(timespec="seconds")
    document = {"schema_version": 1, "integration": service, "tool": tool, "created_at": created}
    file = folder / f"{name}.json"
    file.write_text(content or json.dumps(document), "utf-8")
    return file


def call(tool: str, **tool_input: Any) -> str:
    return json.dumps(
        {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
    )


def bash(command: str) -> str:
    return call("Bash", command=command)


def environment(state: Path) -> dict[str, str]:
    return {"MCC_STATE_DIR": str(state), "HOME": str(state.parent), "PATH": "/usr/bin:/bin"}


def launch(repo: Path, state: Path, stdin: str) -> subprocess.Popen[str]:
    process = subprocess.Popen(
        [sys.executable, str(repo / ".claude/hooks/paid_guard.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=environment(state),
    )
    assert process.stdin is not None
    process.stdin.write(stdin)
    process.stdin.close()
    process.stdin = None
    return process


def hook(repo: Path, state: Path, stdin: str) -> tuple[int, str]:
    process = launch(repo, state, stdin)
    _, errors = process.communicate(timeout=30)
    return process.returncode, errors


def decide(repo: Path, state: Path, tool: str, now: datetime = NOON) -> str | None:
    """With a fixed clock."""
    event = json.loads(call(tool))
    problem: str | None = guard.find_problem(
        event, repo, environment(state), state.parent, now.timestamp()
    )
    return problem


# INV-5.17


def test_a_paid_mcp_without_a_permit_is_blocked_with_the_reason(repo: Path, state: Path) -> None:
    code, errors = hook(repo, state, call("mcp__higgsfield__generate_video", prompt="x"))

    assert code == 2
    assert "higgsfield" in errors and "cobra" in errors
    assert "mcc integrations allow-mcp higgsfield" in errors
    assert "--tool generate_video" in errors


def test_an_mcp_that_is_not_declared_passes(repo: Path, state: Path) -> None:
    assert hook(repo, state, call("mcp__trello__read")) == (0, "")


@pytest.mark.parametrize(
    "tool",
    [
        "mcp__Higgsfield__generate_video",
        "mcp__HIGGS_FIELD__generate_video",
        "mcp__higgs-field__generate_video",
        "mcp__\uff48\uff49\uff47\uff47\uff53\uff46\uff49\uff45\uff4c\uff44__generate_video",
        "mcp__higgs\u200bfield__generate_video",
        "MCP__higgsfield__generate_video",
        "mcp__claude_ai_Higgsfield__generate_video",
        "mcp__plugin_media_higgsfield__generate_video",
        "mcp__plugin_higgsfield_higgsfield__generate_video",
        "mcp__higgsfield__show__balance",
        "mcp__higgsfield",
        "mcp__elevenlabs__text_to_speech",
        "mcp__ElevenLabs__text_to_speech",
        "mcp__claude_ai_ElevenLabs__text_to_speech",
        "mcp__claude_ai_Eleven_Labs__text_to_speech",
    ],
)
def test_no_spelling_of_the_name_gets_through(repo: Path, state: Path, tool: str) -> None:
    assert decide(repo, state, tool) is not None


@pytest.mark.parametrize(
    "tool",
    [
        "mcp__Trello__trelloReadCard",
        "mcp__claude_ai_Google_Drive__search_files",
        "mcp__claude-artifacts__publish_files",
        # The accepted limit: a paid server under a name that nobody declared.
        "mcp__voices__text_to_speech",
        "Read",
        "Write",
    ],
)
def test_the_other_tools_pass(repo: Path, state: Path, tool: str) -> None:
    assert decide(repo, state, tool) is None


@pytest.mark.parametrize(
    "stdin",
    [
        "",
        "not json",
        "[]",
        "{}",
        '{"tool_name": 3}',
        '{"tool_name": "Bash"}',
        '{"tool_name": "Bash", "tool_input": {}}',
        '{"tool_name": "Bash", "tool_input": {"command": 3}}',
    ],
)
def test_an_unreadable_event_is_blocked(repo: Path, state: Path, stdin: str) -> None:
    code, errors = hook(repo, state, stdin)

    assert code == 2 and "paid-guard" in errors


def test_without_the_folder_of_integrations_nothing_is_known_and_it_blocks(
    repo: Path, state: Path
) -> None:
    shutil.rmtree(repo / "integrations")

    assert hook(repo, state, call("mcp__trello__read"))[0] == 2


# INV-5.19


def test_a_permit_is_for_one_call(repo: Path, state: Path) -> None:
    permit(state)

    assert hook(repo, state, call("mcp__higgsfield__generate_video"))[0] == 0
    assert hook(repo, state, call("mcp__higgsfield__generate_video"))[0] == 2


@pytest.mark.parametrize(
    ("minutes", "passes"), [(0, True), (14, True), (15, True), (16, False), (-10, False)]
)
def test_a_permit_lasts_15_minutes(repo: Path, state: Path, minutes: int, passes: bool) -> None:
    permit(state, at=NOON)

    problem = decide(
        repo, state, "mcp__higgsfield__generate_video", NOON + timedelta(0, 0, 0, 0, minutes)
    )

    assert (problem is None) is passes


def test_of_two_calls_at_once_only_one_passes(repo: Path, state: Path) -> None:
    for attempt in range(5):
        permit(state, name=f"spn_{attempt}")
        event = call("mcp__higgsfield__generate_video")
        both = [launch(repo, state, event), launch(repo, state, event)]
        for process in both:
            process.communicate(timeout=30)

        assert sorted(process.returncode for process in both) == [0, 2]


def test_a_permit_is_only_for_its_tool_and_service(repo: Path, state: Path) -> None:
    permit(state, at=NOON)

    assert decide(repo, state, "mcp__higgsfield__generate_image") is not None
    assert decide(repo, state, "mcp__elevenlabs__generate_video") is not None
    assert decide(repo, state, "mcp__claude_ai_Higgsfield__generate_video") is None


@pytest.mark.parametrize(
    "content",
    [
        "{broken",
        "[]",
        "{}",
        '{"integration": "higgsfield", "tool": "generate_video", "created_at": 5}',
        # Without its time zone nobody knows when it was.
        '{"integration": "higgsfield", "tool": "generate_video",'
        ' "created_at": "2026-12-27T12:00:00"}',
    ],
)
def test_a_permit_that_cannot_be_read_permits_nothing(
    repo: Path, state: Path, content: str
) -> None:
    permit(state, content=content)

    assert decide(repo, state, "mcp__higgsfield__generate_video") is not None


@pytest.mark.parametrize("where", ["config", "xdg", "home"])
def test_the_permit_is_looked_for_where_mcc_leaves_it(
    repo: Path, tmp_path: Path, where: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(guard.platform, "system", lambda: "Linux")
    env = {}
    if where == "config":
        state = tmp_path / "elsewhere"
        config = tmp_path / ".config/mcc/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'state_dir = "{state}"\n', "utf-8")
    elif where == "xdg":
        state = tmp_path / "xdg/mcc"
        env["XDG_STATE_HOME"] = str(tmp_path / "xdg")
    else:
        state = tmp_path / ".local/state/mcc"
    permit(state, at=NOON)
    event = json.loads(call("mcp__higgsfield__generate_video"))

    assert guard.find_problem(event, repo, env, tmp_path, NOON.timestamp()) is None


# INV-5.20


@pytest.mark.parametrize(
    ("tool", "code"),
    [
        ("mcp__higgsfield__show_balance", 0),
        ("mcp__claude_ai_Higgsfield__show_balance", 0),
        ("mcp__higgsfield__Show_Balance", 2),
        ("mcp__higgsfield__\uff53how_balance", 2),
    ],
)
def test_a_tool_declared_free_passes_without_a_permit(
    repo: Path, state: Path, tool: str, code: int
) -> None:
    assert hook(repo, state, call(tool))[0] == code


# INV-5.21

DENIED = [
    "curl https://api.elevenlabs.io/v1/text-to-speech/x",
    "bash -c 'curl https://api.elevenlabs.io/v1/voices'",
    'sh -lc "cd x && curl -s api.elevenlabs.io"',
    "eval 'curl https://api.elevenlabs.io'",
    "curl https://API.ElevenLabs.IO/v1",
    "curl https://api.eleven''labs.io/v1",
    'curl "https://api.eleven"labs.io/v1',
    "curl https://api%2Eelevenlabs%2Eio/v1",
    "curl https://\uff41\uff50\uff49.elevenlabs\u3002io/v1",
    "curl https://api.elevenlabs.io./v1",
    "wget https://mcp.higgsfield.ai/mcp",
    "python3 -c 'import httpx; httpx.post(\"https://api.higgsfield.ai/v1\")'",
    "python3 - <<'EOF'\nimport httpx\nhttpx.post('https://api.elevenlabs.io')\nEOF",
    "bash <<EOF\ncurl https://api.elevenlabs.io\nEOF",
    "cat <<EOF | sh\ncurl https://api.elevenlabs.io\nEOF",
    "cat > x.py <<EOF\nURL = 'https://api.elevenlabs.io'\nEOF\npython3 x.py",
    'bash -c "$(cat <<EOF\ncurl https://api.elevenlabs.io\nEOF\n)"',
    "bash <<< 'curl https://api.elevenlabs.io'",
    "exec 3<>/dev/tcp/api.elevenlabs.io/443",
    "H=api.elevenlabs.io; curl https://$H/v1",
    "export U=https://api.elevenlabs.io",
    "echo https://api.elevenlabs.io | xargs curl",
    "mcc voice take && curl https://api.elevenlabs.io",
    "mcc voice take $(curl https://api.elevenlabs.io)",
    'git commit -m "$(curl https://api.elevenlabs.io)"',
    "git clone https://api.elevenlabs.io/x",
    "uv run --with requests python fetch.py https://api.elevenlabs.io",
    "timeout 30 curl https://api.elevenlabs.io",
]

ALLOWED = [
    "mcc voice take --project uno --video v --execute",
    "mcc brain new --general --text 'https://api.elevenlabs.io/v1'",
    "uv run mcc brain new --general api.elevenlabs.io",
    "uv run --locked python -m mcc.cli.wiring doctor api.elevenlabs.io",
    "MCC_HOST_ROLE=cloud .venv/bin/mcc integrations list api.elevenlabs.io",
    "timeout 60 mcc brain index api.elevenlabs.io",
    "git commit -m 'docs: la voz va por api.elevenlabs.io'",
    "git -C repo commit -am 'api.elevenlabs.io'",
    "git commit -m \"$(cat <<'EOF'\ndocs: cita https://api.elevenlabs.io/v1/mcp\nEOF\n)\"",
    "git commit -F - <<EOF\napi.elevenlabs.io\nEOF",
    "cat > nota.md <<EOF\napi.elevenlabs.io\nEOF",
    "bash -c 'mcc brain new api.elevenlabs.io'",
    "ls # api.elevenlabs.io",
    "curl https://elevenlabs.io/terms-of-use",
    "curl https://notapi.elevenlabs.io.example.com",
    "curl https://api.github.com/repos",
    "git status",
    "",
]


@pytest.mark.parametrize("command", DENIED)
def test_a_direct_call_to_a_paid_site_is_blocked(repo: Path, state: Path, command: str) -> None:
    code, errors = hook(repo, state, bash(command))

    assert code == 2 and "mcc" in errors


@pytest.mark.parametrize("command", ALLOWED)
def test_the_other_commands_pass(repo: Path, state: Path, command: str) -> None:
    assert hook(repo, state, bash(command)) == (0, "")


def test_a_permit_does_not_open_a_direct_call(repo: Path, state: Path) -> None:
    permit(state, "elevenlabs", "text_to_speech")

    assert hook(repo, state, bash("curl https://api.elevenlabs.io"))[0] == 2


# INV-5.22

BROKEN = [
    "{broken",
    "[]",
    "{}",
    '{"schema_version": 1, "schema_version": 1}',
    " " * 70_000,
]


@pytest.mark.parametrize("content", BROKEN)
def test_a_list_that_cannot_be_read_blocks_its_server_only(
    repo: Path, state: Path, content: str
) -> None:
    guard_json(repo, "higgsfield", content)
    permit(state)

    code, errors = hook(repo, state, call("mcp__higgsfield__show_balance"))
    assert code == 2 and "guard.json" in errors
    assert hook(repo, state, call("mcp__claude_ai_Higgsfield__generate_video"))[0] == 2
    assert hook(repo, state, call("mcp__trello__read")) == (0, "")


@pytest.mark.parametrize("kind", ["link", "folder"])
def test_a_list_that_is_not_a_file_is_not_read(repo: Path, state: Path, kind: str) -> None:
    file = repo / "integrations/higgsfield/guard.json"
    copy = repo / "copy.json"
    file.rename(copy)
    if kind == "link":
        file.symlink_to(copy)
    else:
        file.mkdir()

    assert decide(repo, state, "mcp__higgsfield__show_balance") is not None


def test_with_a_broken_list_its_sites_are_not_opened(repo: Path, state: Path) -> None:
    guard_json(repo, "higgsfield", "{broken")

    assert hook(repo, state, bash("curl https://api.higgsfield.ai/v1"))[0] == 2
    assert hook(repo, state, bash("cat integrations/higgsfield/guard.json"))[0] == 0


def test_a_free_service_is_not_stopped(repo: Path, state: Path) -> None:
    guard_json(repo, "ejemplo", paid_hosts=[], unit=None)

    assert decide(repo, state, "mcp__ejemplo__search") is None
    assert hook(repo, state, bash("curl https://mcp.ejemplo.ai/mcp"))[0] == 0


def test_the_real_repository_stops_elevenlabs(state: Path) -> None:
    assert hook(ROOT, state, call("mcp__elevenlabs__text_to_speech"))[0] == 2
    assert hook(ROOT, state, bash("curl https://api.elevenlabs.io/v1/voices"))[0] == 2
    assert hook(ROOT, state, bash("make check")) == (0, "")


def test_claude_code_runs_the_hook_before_bash_and_every_mcp() -> None:
    settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    mine = {
        "type": "command",
        "command": 'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/paid_guard.py',
    }

    matchers = [e["matcher"] for e in settings["hooks"]["PreToolUse"] if mine in e["hooks"]]

    assert matchers == ["Bash", "mcp__.*"]
