"""E06-REQ-05: what never takes part in a synchronization, and why."""

import pytest

from mcc.storage.api import Reason, holds_secret, path_exclusion, scans_content, shown_path
from mcc.storage.domain.exclusions import SecretScan

# In two pieces, so that no scanner takes it for a real one.
KEY = "sk_" + "a1b2c3d4e5f6a7b8c9d0e1f2"


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        (".mcc/sync/viajes.json", Reason.HIDDEN),
        ("videos/x/.x.tmp", Reason.HIDDEN),
        (".mcc-add.x", Reason.HIDDEN),
        (".env", Reason.HIDDEN),
        ("a.partial", Reason.PARTIAL),
        ("videos/a.tmp", Reason.TEMPORARY),
        ("a.sqlite", Reason.DATABASE),
        ("a.sqlite-wal", Reason.DATABASE),
        ("rclone.conf", Reason.CREDENTIALS_FILE),
        ("x/RCLONE.CONF", Reason.CREDENTIALS_FILE),
        ("x.pem", Reason.CREDENTIALS_FILE),
        ("x.KEY", Reason.CREDENTIALS_FILE),
        ("client_secret_123.json", Reason.CREDENTIALS_FILE),
        ("library/proxies/a.mp4", Reason.PROXIES),
        ("library/raw/b1/a.mp4", Reason.RAW),
        (f"notas/{KEY}.txt", Reason.SECRET_NAME),
        ("../x", Reason.UNSAFE_PATH),
        ("a/../../x", Reason.UNSAFE_PATH),
        ("/etc/passwd", Reason.UNSAFE_PATH),
        ("a//b", Reason.UNSAFE_PATH),
        ("a\nb", Reason.UNSAFE_PATH),
        ("a\x00b", Reason.UNSAFE_PATH),
        ("a\udcffb", Reason.UNSAFE_PATH),
        ("", Reason.UNSAFE_PATH),
    ],
)
def test_excluded_by_its_name(path: str, reason: Reason) -> None:
    assert path_exclusion(path, include_raw=False) is reason


@pytest.mark.parametrize(
    "path",
    ["project.yaml", "videos/a/renders/v001-proxy.mp4", "library/assets/logo.png", "a.tmpl"],
)
def test_what_takes_part(path: str) -> None:
    assert path_exclusion(path, include_raw=False) is None


def test_originals_take_part_only_when_asked() -> None:
    assert path_exclusion("library/raw/b1/a.mp4", include_raw=True) is None


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("videos/a/script.json", True),
        ("a.JSONL", True),
        ("project.yaml", True),
        ("a.yml", True),
        ("a.md", True),
        ("a.js", True),
        ("a.txt", True),
        ("a.mp4", False),
        ("shared/voice-cache/a.json", False),
    ],
)
def test_which_content_is_read_for_a_key(path: str, expected: bool) -> None:
    assert scans_content(path) is expected


@pytest.mark.parametrize("before", [0, 1024 * 1024 - 9, 3 * 1024 * 1024 + 5, 9 * 1024 * 1024])
def test_a_long_text_is_searched_in_pieces(before: int) -> None:
    text = (b"word " * (before // 5 + 1))[:before] + f" {KEY} ".encode() + b"end " * (512 * 1024)
    for content, expected in ((text, True), (text.replace(KEY.encode(), b"x"), False)):
        scan = SecretScan("a.md")
        for start in range(0, len(content), 4096):
            scan.feed(content[start : start + 4096])
        assert scan.found() is expected


def test_a_key_in_the_content_is_noticed() -> None:
    assert holds_secret(f"di: {KEY}".encode())
    assert holds_secret(b"\xff" + KEY.encode())
    assert not holds_secret(b'{"credential_ref": "INSTAGRAM_MAIN"}')


def test_a_path_that_looks_like_a_key_is_not_repeated() -> None:
    assert shown_path(f"a/{KEY}") == "[oculto]"
    assert shown_path("a/b.txt") == "a/b.txt"


SLUGS = ["hf-escenas-noruega", "sk-viaje-noruega-2026-parte", "tokio-hf-montaje-final"]


@pytest.mark.parametrize("slug", SLUGS)
def test_a_video_is_not_left_out_for_the_name_of_its_folder(slug: str) -> None:
    folder = f"videos/20261225-{slug}"

    for file in ("video.json", "script.json", "renders/v001.mp4"):
        assert path_exclusion(f"{folder}/{file}", include_raw=False) is None
    content = f'{{"slug": "{slug}", "folder": "{folder}"}}'.encode()
    assert not holds_secret(content, f"{folder}/video.json")
    assert holds_secret(content + KEY.encode(), f"{folder}/video.json")
    # What stays out is still named.
    assert shown_path(f"{folder}/a.tmp") == f"{folder}/a.tmp"


@pytest.mark.parametrize(
    "path",
    [
        f"videos/20261225-viaje/{KEY}.txt",
        f"videos/{KEY}/video.json",
        f"notas/20261225-{SLUGS[0]}/a.txt",
        f"videos/{SLUGS[0]}/a.txt",
        "videos/20261225-viaje/sk-viaje-noruega-2026-parte.txt",
    ],
)
def test_elsewhere_a_name_like_a_key_is_still_left_out(path: str) -> None:
    assert path_exclusion(path, include_raw=False) is Reason.SECRET_NAME


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("Thumbs.db", Reason.SYSTEM_FILE),
        ("a/desktop.ini", Reason.SYSTEM_FILE),
        (".DS_Store", Reason.SYSTEM_FILE),
        ("a/._foto.png", Reason.SYSTEM_FILE),
        ("video.mp4.a1b2c3.partial", Reason.PARTIAL),
        ("id_rsa", Reason.CREDENTIALS_FILE),
        ("x/id_rsa.pub", Reason.CREDENTIALS_FILE),
        ("x.p12", Reason.CREDENTIALS_FILE),
        ("x.pem", Reason.CREDENTIALS_FILE),
        ("spend/202612-mac (1).jsonl", Reason.CONFLICT_COPY),
        ("events/20261225-mac (12).jsonl", Reason.CONFLICT_COPY),
    ],
)
def test_junk_and_copies_are_left_out_with_their_reason(path: str, reason: Reason) -> None:
    assert path_exclusion(path, include_raw=False) is reason


def test_a_numbered_name_is_a_copy_only_among_the_logs() -> None:
    assert path_exclusion("library/assets/logo (1).png", include_raw=False) is None
