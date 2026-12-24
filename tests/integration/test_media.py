"""`mcc.media` with the real ffmpeg: how it is run, what it decodes and how it levels."""

import subprocess
from array import array
from pathlib import Path
from typing import Any

import pytest

from mcc.cli.api import create_app, execute
from mcc.media.adapters.outbound import ffmpeg as adapter
from mcc.media.api import AudioError, AudioTool, audio_tool
from mcc.shared.api import CommandError, exit_code_for
from mcc.studio import wiring as studio
from tests.support.audio import ffmpeg, tone


@pytest.fixture
def tool() -> AudioTool:
    ffmpeg()
    return audio_tool()


Calls = list[tuple[list[str], dict[str, Any]]]


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Calls:
    # Made before the spy, which sees every process.
    tone(), tone(volume_db=-20)
    seen: Calls = []
    real = subprocess.run

    def spy(command: list[str], **options: Any) -> Any:
        seen.append((command, options))
        return real(command, **options)

    monkeypatch.setattr(subprocess, "run", spy)
    return seen


def test_ffmpeg_only_reads_the_pipe_it_is_given(tool: AudioTool, calls: Calls) -> None:
    tool.level(tool.decode(tone()))

    assert len(calls) >= 3
    for command, options in calls:
        assert isinstance(command, list) and Path(command[0]).is_absolute()
        assert not options.get("shell")
        assert options["timeout"] > 0
        assert set(options["env"]) == {"PATH", "LC_ALL"}
        assert "-nostdin" in command
        source = command.index("-i")
        assert command[source + 1] == "pipe:0"
        before = command[:source]
        assert before[before.index("-protocol_whitelist") + 1] == "pipe"
    decode, _ = calls[0]
    before = decode[: decode.index("-i")]
    # The demuxer is not guessed: a playlist is not read as one.
    assert before[before.index("-f") + 1] == "mp3"
    assert "-t" in decode[decode.index("-i") :]


def test_the_filters_of_the_current_system(tool: AudioTool, calls: Calls) -> None:
    levelled = tool.level(tool.decode(tone(volume_db=-20)))

    filters = [command[command.index("-af") + 1] for command, _ in calls if "-af" in command]
    applied = [f for f in filters if f.startswith("volume=")]
    assert applied and all(
        f.endswith("dB,alimiter=limit=0.8414:level=0:latency=1") for f in applied
    )
    assert applied[0] == f"volume={levelled.gain_db:.2f}dB" + applied[0][applied[0].index(",") :]


@pytest.mark.parametrize("volume_db", [-30, -20, 0])
def test_a_voice_ends_at_minus_14_lufs_with_its_peaks_held(tool: AudioTool, volume_db: int) -> None:
    decoded = tool.decode(tone(volume_db=volume_db))

    levelled = tool.level(decoded)

    assert levelled.loudness.integrated_lufs == pytest.approx(-14, abs=0.3)
    assert len(levelled.samples) == len(decoded)
    assert max(map(abs, array("f", levelled.samples))) <= 10 ** (-1.5 / 20) + 1e-3
    assert levelled.loudness.true_peak_db is not None


def test_the_same_input_gives_the_same_bytes(tool: AudioTool) -> None:
    first, second = (tool.level(tool.decode(tone())).samples for _ in range(2))

    assert first == second


def test_silence_is_left_as_it_is(tool: AudioTool) -> None:
    silence = bytes(4 * 44_100)

    levelled = tool.level(silence)

    assert (levelled.samples, levelled.loudness.integrated_lufs) == (silence, None)


@pytest.mark.parametrize(
    "content",
    [
        b"not really audio",
        b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n",
        b"ffconcat version 1.0\nfile '/etc/passwd'\n",
        b"",
    ],
)
def test_what_is_not_an_mp3_is_refused_without_repeating_it(
    tool: AudioTool, content: bytes
) -> None:
    with pytest.raises(AudioError) as raised:
        tool.decode(content)

    assert "passwd" not in str(raised.value)


def test_audio_longer_than_the_bound_is_refused(
    tool: AudioTool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter, "MAX_SECONDS", 1)

    with pytest.raises(AudioError):
        tool.decode(tone())


@pytest.mark.parametrize("failure", [OSError("no"), subprocess.TimeoutExpired("ffmpeg", 1)])
def test_a_tool_that_fails_or_hangs_is_an_error_with_a_code(
    tool: AudioTool, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    def fail(*args: object, **options: object) -> None:
        raise failure

    monkeypatch.setattr(subprocess, "run", fail)

    with pytest.raises(CommandError) as raised:
        tool.level(bytes(400))

    assert (raised.value.code, exit_code_for(raised.value.code)) == ("AUDIO_TOOL_FAILED", 7)


def test_a_non_zero_exit_never_echoes_what_ffmpeg_said(
    tool: AudioTool, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(command: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, 1, b"", b"ruta /home/secreta")

    monkeypatch.setattr(subprocess, "run", fail)

    with pytest.raises(CommandError) as raised:
        tool.level(bytes(400))

    assert "secreta" not in f"{raised.value.message} {raised.value.hint} {raised.value.details}"


def test_without_ffmpeg_the_error_says_how_to_get_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(CommandError) as raised:
        audio_tool().require()

    assert raised.value.code == "TOOL_MISSING"
    assert "doctor --profile studio" in raised.value.hint


@pytest.fixture(autouse=True)
def without_the_browser_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """These are about ffmpeg; those of Node and Chrome have their own tests."""
    monkeypatch.setattr(studio, "health_checks", lambda *args: ())


def doctor(capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, Any]]:
    import json

    capsys.readouterr()
    code = execute(create_app(), ["doctor", "--profile", "studio"])
    return code, json.loads(capsys.readouterr().out)


def test_the_studio_profile_checks_ffmpeg_and_its_filters(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ffmpeg()
    # Without the model: it only warns.
    monkeypatch.setenv("MCC_CACHE_DIR", str(tmp_path / "cache"))

    code, document = doctor(capsys)

    assert code == 0, document
    checks = {check["name"]: check["status"] for check in document["data"]["checks"]}
    assert checks == {"ffmpeg": "ok", "ffmpeg-filters": "ok", "review-model": "warning"}


@pytest.mark.parametrize(
    ("stub", "missing"),
    [
        (None, ["ffmpeg", "ffmpeg-filters"]),
        ("echo ' ..C volume A->A x'", ["ffmpeg-filters"]),
        ("exit 1", ["ffmpeg", "ffmpeg-filters"]),
    ],
)
def test_the_studio_profile_names_what_is_missing(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    stub: str | None,
    missing: list[str],
) -> None:
    if stub is not None:
        (tmp_path / "ffmpeg").write_text(f"#!/bin/sh\n{stub}\n", encoding="utf-8")
        (tmp_path / "ffmpeg").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))

    code, document = doctor(capsys)

    assert code == 7
    assert document["error"]["details"]["missing"] == missing


def test_a_filter_that_does_not_run_is_found_by_trying_it(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Listed by name and yet unable to run, as an old `alimiter` without `latency`."""
    listed = "\n".join(f" ..C {name} A->A x" for name in ("alimiter", "ebur128", "volume"))
    stub = tmp_path / "ffmpeg"
    stub.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        f"  *-filters*) echo '{listed}' ;;\n"
        "  *latency=1*) exit 1 ;;\n"
        f'  *) exec "{ffmpeg()}" "$@" ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(CommandError) as raised:
        audio_tool().require()
    code, document = doctor(capsys)

    assert raised.value.code == "AUDIO_TOOL_FAILED"
    assert "No se ha pagado" in raised.value.hint
    assert code == 7
    assert document["error"]["details"]["missing"] == ["ffmpeg-filters"]
