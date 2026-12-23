"""Keep media, archives, unknown binaries and big files out of the git history (INV-1).

Every commit of the range is checked, so a file added and deleted later still fails. Files are
identified by content, never by name. Any doubt fails: a check that could not run is a failure.

Environment (all optional; without it, the range is origin/main..HEAD):
    MEDIA_GUARD_EVENT  CI event name. `push` (to main) has no range: nothing is checked.
    MEDIA_GUARD_BASE   commit whose history is already accepted
    MEDIA_GUARD_HEAD   last commit to check

It runs with the runner's Python and the standard library only.
"""

import os
import re
import subprocess
import sys
from collections.abc import Iterator

MAX_BYTES = 1_000_000
FIXTURES = "tests/fixtures/media/"
# Closed list of exact repository paths of binaries that are not media, such as a font.
ALLOWED_BINARIES: frozenset[str] = frozenset()

MEDIA = "medio"
ARCHIVE = "archivo comprimido"
# A pointer stands for a file kept in Git LFS: the media would be on GitHub all the same.
LFS_POINTER = b"version https://git-lfs.github.com/spec/"

# (kind, offset, signature). A signature that could open a text file includes the bytes that
# follow it in the real format.
SIGNATURES: tuple[tuple[str, int, bytes], ...] = (
    (MEDIA, 4, b"ftyp"),  # MP4, MOV, M4V, M4A, LRV, 360, HEIC, AVIF
    (MEDIA, 0, b"\x1a\x45\xdf\xa3"),  # MKV, WebM
    (MEDIA, 0, b"FLV\x01"),
    (MEDIA, 0, b"\x00\x00\x01\xba"),  # MPEG program stream
    (MEDIA, 0, b"\x00\x00\x01\xb3"),  # MPEG video
    (MEDIA, 0, b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"),  # WMV, WMA
    (MEDIA, 0, b"OggS\x00"),
    (MEDIA, 0, b"fLaC\x00"),
    (MEDIA, 0, b"fLaC\x80"),
    (MEDIA, 0, b"ID3\x02\x00"),
    (MEDIA, 0, b"ID3\x03\x00"),
    (MEDIA, 0, b"ID3\x04\x00"),
    (MEDIA, 0, b"\xff\xfb"),  # MP3 frames
    (MEDIA, 0, b"\xff\xf3"),
    (MEDIA, 0, b"\xff\xf2"),
    (MEDIA, 0, b"\xff\xf1"),  # AAC
    (MEDIA, 0, b"\xff\xf9"),
    (MEDIA, 0, b"MThd\x00"),
    (MEDIA, 0, b"#!AMR"),
    (MEDIA, 0, b"\x89PNG\r\n\x1a\n"),
    (MEDIA, 0, b"\xff\xd8\xff"),  # JPEG, THM
    (MEDIA, 0, b"GIF87a"),
    (MEDIA, 0, b"GIF89a"),
    (MEDIA, 0, b"II*\x00"),  # TIFF and camera raw formats
    (MEDIA, 0, b"MM\x00*"),
    (MEDIA, 0, b"8BPS\x00"),  # PSD
    (MEDIA, 0, b"\x00\x00\x01\x00"),  # ICO
    (MEDIA, 0, b"\x00\x00\x00\x0cjP  "),  # JPEG 2000
    (MEDIA, 0, b"\x00\x00\x00\x0cJXL "),
    (MEDIA, 0, b"\xff\x0a"),  # JPEG XL
    (ARCHIVE, 0, b"PK\x03\x04"),
    (ARCHIVE, 0, b"PK\x05\x06"),
    (ARCHIVE, 0, b"\x1f\x8b"),
    (ARCHIVE, 0, b"7z\xbc\xaf\x27\x1c"),
    (ARCHIVE, 0, b"\xfd7zXZ\x00"),
    (ARCHIVE, 0, b"\x28\xb5\x2f\xfd"),  # Zstandard
    (ARCHIVE, 0, b"Rar!\x1a\x07"),
    (ARCHIVE, 257, b"ustar"),
)
RIFF_FORMS = (b"AVI ", b"WAVE", b"WEBP")
AIFF_FORMS = (b"AIFF", b"AIFC")
# QuickTime files written without `ftyp`.
QUICKTIME_BOXES = (b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")
CUBE_SIZE = re.compile(rb"^LUT_[13]D_SIZE[ \t]+\d+[ \t\r]*$", re.MULTILINE)
CUBE_ROW = re.compile(rb"^[ \t]*(?:-?[\d.eE+-]+[ \t]+){2}-?[\d.eE+-]+[ \t\r]*$", re.MULTILINE)


class GuardError(Exception):
    """The range cannot be checked completely."""


def is_binary(data: bytes) -> bool:
    if b"\x00" in data:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def recognise(data: bytes) -> str | None:
    """MEDIA or ARCHIVE when the content has a known format, else None."""
    for kind, offset, signature in SIGNATURES:
        if data.startswith(signature, offset):
            return kind
    if re.match(rb"BZh[1-9]1AY&SY", data):
        return ARCHIVE
    head, form = data[:4], data[8:12]
    if (
        (head == b"RIFF" and form in RIFF_FORMS)
        or (head == b"FORM" and form in AIFF_FORMS)
        # A box starts with its size, so the first byte of a real one is zero.
        or (data[:1] == b"\x00" and data[4:8] in QUICKTIME_BOXES)
        or (data[:2] == b"BM" and data[6:10] == b"\x00" * 4)
    ):
        return MEDIA
    # MPEG transport stream: a sync byte every 188 bytes.
    if data[:1] == data[188:189] == data[376:377] == b"G" and is_binary(data):
        return MEDIA
    if CUBE_SIZE.search(data) and CUBE_ROW.search(data):
        return MEDIA
    return None


def content_problem(path: str, data: bytes) -> str | None:
    if data.startswith(LFS_POINTER):
        return "puntero de Git LFS: los medios no van a GitHub, tampoco con Git LFS"
    kind = recognise(data)
    if kind == MEDIA:
        return None if path.startswith(FIXTURES) else f"{MEDIA} fuera de {FIXTURES}"
    if kind == ARCHIVE:
        return f"{ARCHIVE}, no permitido"
    if is_binary(data) and path not in ALLOWED_BINARIES:
        return "binario que no está en la lista de binarios permitidos"
    return None


def git(*args: str) -> bytes:
    environment = {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"}
    try:
        done = subprocess.run(["git", *args], capture_output=True, env=environment, check=True)
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode(errors="replace").strip()
        raise GuardError(f"git {args[0]} ha fallado: {detail}") from error
    return done.stdout


def resolve(revision: str) -> str:
    output = git("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}")
    return output.decode().strip()


def default_base() -> str:
    for name in ("refs/remotes/origin/main", "refs/heads/main"):
        try:
            return resolve(name)
        except GuardError:
            continue
    raise GuardError("no existe origin/main ni main; ejecuta `git fetch origin main`")


def commit_range(event: str) -> tuple[str, str]:
    base = os.environ.get("MEDIA_GUARD_BASE", "")
    head = os.environ.get("MEDIA_GUARD_HEAD", "")
    if event == "pull_request" and not (base and head):
        raise GuardError("faltan los commits inicial y final de la PR")
    if event not in ("", "pull_request"):
        raise GuardError(f"evento no previsto: {event}")
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise GuardError(
            "historia recortada (clon superficial): no se pueden leer todos los commits; "
            "usa `fetch-depth: 0` o `git fetch --unshallow`"
        )
    return (resolve(base) if base else default_base()), resolve(head or "HEAD")


def files(commit: str) -> Iterator[tuple[str, str, str, str]]:
    """Every entry of a commit's tree, as (path, type, object id, size)."""
    for entry in git("ls-tree", "-r", "-z", "-l", "--full-tree", commit).split(b"\x00"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            _, kind, oid, size = meta.decode().split()
            yield path.decode("utf-8", errors="surrogateescape"), kind, oid, size


def problem(path: str, kind: str, oid: str, size: str) -> str | None:
    if kind != "blob":
        return "submódulo: su contenido no se puede revisar"
    if not size.isdigit():
        raise GuardError(f"no se puede leer el objeto {oid} de {path!r}")
    if int(size) > MAX_BYTES:
        return f"supera 1 MB ({size} bytes)"
    return content_problem(path, git("cat-file", "blob", oid))


def check(base: str, head: str) -> tuple[int, list[str]]:
    """Number of commits checked and one message per rejected file."""
    commits = git("rev-list", "--reverse", "--topo-order", f"{base}..{head}", "--").decode().split()
    seen = {(path, oid) for path, _, oid, _ in files(base)}
    rejected: list[str] = []
    for commit in commits:
        for path, kind, oid, size in files(commit):
            if (path, oid) in seen:
                continue
            seen.add((path, oid))
            reason = problem(path, kind, oid, size)
            if reason:
                shown = path if path.isprintable() else ascii(path)
                rejected.append(f"{shown} (commit {commit[:12]}): {reason}")
    return len(commits), rejected


def main() -> int:
    event = os.environ.get("MEDIA_GUARD_EVENT", "")
    if event == "push":
        print("media-guard: integración en main, nada que revisar")
        return 0
    try:
        count, rejected = check(*commit_range(event))
    except GuardError as error:
        print(f"media-guard: {error}", file=sys.stderr)
        return 1
    for message in rejected:
        print(f"media-guard: {message}", file=sys.stderr)
    if rejected:
        print(
            "media-guard: borrar el archivo en otro commit no basta; hay que reescribir la rama",
            file=sys.stderr,
        )
        return 1
    print(f"media-guard: {count} commits revisados, sin medios ni binarios no permitidos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
