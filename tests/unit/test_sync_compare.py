"""E06-REQ-02: the three-way comparison, on fingerprints only."""

import hashlib
from collections.abc import Mapping

import pytest

from mcc.storage.api import (
    Base,
    BaseRelation,
    Change,
    Comparison,
    Difference,
    FileState,
    Reason,
    Side,
    compare,
    starts_with,
)

REMOTE = "mccdrive:contenido"


def state(content: bytes) -> FileState:
    return FileState(hashlib.sha256(content).hexdigest(), len(content))


OLD, NEW, OTHER = state(b"old"), state(b"new!"), state(b"other")


def never(path: str, side: Side, shorter: FileState) -> bool:
    return False


def base(files: Mapping[str, FileState], remote: str = REMOTE) -> Base:
    return Base(remote=remote, revision=1, files=files)


def one(
    local: FileState | None,
    remote: FileState | None,
    seen: FileState | None,
    path: str = "a/file.txt",
) -> Change | None:
    result = compare(
        {path: local} if local else {},
        [(path, remote)] if remote else [],
        base=base({path: seen} if seen else {}),
        remote_name=REMOTE,
        include_raw=False,
        excluded={},
        extends=never,
    )
    assert len(result.differences) <= 1
    return result.differences[0].change if result.differences else None


@pytest.mark.parametrize(
    ("local", "remote", "seen", "expected"),
    [
        # With a base: every row of the table.
        (OLD, OLD, OLD, None),
        (NEW, OLD, OLD, Change.PUSH),
        (NEW, None, None, Change.PUSH),
        (OLD, NEW, OLD, Change.PULL),
        (None, NEW, None, Change.PULL),
        (NEW, NEW, OLD, None),
        (NEW, OTHER, OLD, Change.CONFLICT),
        (None, OLD, OLD, Change.DELETED_LOCAL),
        (None, NEW, OLD, Change.CONFLICT),
        (OLD, None, OLD, Change.DELETED_REMOTE),
        (NEW, None, OLD, Change.CONFLICT),
        (None, None, OLD, Change.DELETED_BOTH),
        # Without an entry in the base.
        (OLD, OLD, None, None),
        (OLD, NEW, None, Change.CONFLICT),
    ],
)
def test_the_three_way_table(
    local: FileState | None,
    remote: FileState | None,
    seen: FileState | None,
    expected: Change | None,
) -> None:
    assert one(local, remote, seen) is expected


def test_each_side_has_its_group_with_the_size() -> None:
    result = compare(
        {"b.txt": NEW, "c.txt": OLD},
        [("c.txt", OTHER), ("a.txt", OLD)],
        base=None,
        remote_name=REMOTE,
        include_raw=False,
        excluded={},
        extends=never,
    )

    assert result.differences == (
        Difference("a.txt", Change.PULL, None, OLD),
        Difference("b.txt", Change.PUSH, NEW, None),
        Difference("c.txt", Change.CONFLICT, OLD, OTHER),
    )


def test_the_same_size_with_other_content_differs() -> None:
    assert one(state(b"abc"), state(b"abd"), None) is Change.CONFLICT


def test_a_base_of_another_remote_does_not_count() -> None:
    result = compare(
        {"a.txt": NEW},
        [("a.txt", OLD)],
        base=base({"a.txt": OLD, "gone.txt": OLD}, remote="mccdrive:otra"),
        remote_name=REMOTE,
        include_raw=False,
        excluded={},
        extends=never,
    )

    assert [(d.path, d.change) for d in result.differences] == [("a.txt", Change.CONFLICT)]


def extends_from(contents: Mapping[Side, bytes]):  # type: ignore[no-untyped-def]
    def extends(path: str, side: Side, shorter: FileState) -> bool:
        return starts_with(iter([contents[side]]), shorter)

    return extends


@pytest.mark.parametrize("seen", [None, b"a\n", b"a\nb\n", b"zzz"])
@pytest.mark.parametrize(
    ("local", "remote", "expected"),
    [
        (b"a\nb\n", b"a\n", Change.PUSH),
        (b"a\n", b"a\nb\n", Change.PULL),
        (b"a\nb\n", b"", Change.PUSH),
        (b"a\nb\n", b"a\nc\n", Change.CONFLICT),
        (b"a\nb\n", b"c\n", Change.CONFLICT),
        # Rewritten: the same size, and longer without being a continuation.
        (b"a\nb\n", b"a\nc\n", Change.CONFLICT),
        (b"a\nb\n", b"x\ny\nz\n", Change.CONFLICT),
    ],
)
def test_the_longer_of_a_growing_log_is_newer(
    seen: bytes | None, local: bytes, remote: bytes, expected: Change
) -> None:
    path = "spend/202612-mac.jsonl"
    result = compare(
        {path: state(local)},
        [(path, state(remote))],
        base=None if seen is None else base({path: state(seen)}),
        remote_name=REMOTE,
        include_raw=False,
        excluded={},
        extends=extends_from({Side.LOCAL: local, Side.REMOTE: remote}),
    )

    assert [d.change for d in result.differences] == [expected]


def test_only_jsonl_files_are_read_as_growing_logs() -> None:
    result = compare(
        {"a.txt": state(b"a\nb\n")},
        [("a.txt", state(b"a\n"))],
        base=None,
        remote_name=REMOTE,
        include_raw=False,
        excluded={},
        extends=lambda *_: pytest.fail("read"),
    )

    assert [d.change for d in result.differences] == [Change.CONFLICT]


@pytest.mark.parametrize(
    ("content", "expected"), [(b"abcdef", True), (b"abc", True), (b"ab", False), (b"abX", False)]
)
def test_a_start_is_compared_across_chunks(content: bytes, expected: bool) -> None:
    chunks = (content[i : i + 2] for i in range(0, len(content), 2))

    assert starts_with(chunks, state(b"abc")) is expected


@pytest.mark.parametrize("seen", [None, OLD, NEW])
def test_a_paid_voice_with_other_bytes_is_kept_both(seen: FileState | None) -> None:
    assert one(OLD, NEW, seen, path="shared/voice-cache/abc.json") is Change.KEPT_BOTH


def test_a_path_twice_in_the_cloud_is_a_conflict() -> None:
    result = compare(
        {"a.txt": OLD},
        [("a.txt", OLD), ("a.txt", NEW), ("b.txt", OLD), ("b.txt", OLD)],
        base=None,
        remote_name=REMOTE,
        include_raw=False,
        excluded={},
        extends=never,
    )

    assert result.differences == (
        Difference("a.txt", Change.REMOTE_DUPLICATE, OLD, None),
        Difference("b.txt", Change.REMOTE_DUPLICATE, None, None),
    )


def test_what_is_excluded_on_one_side_is_compared_on_neither() -> None:
    """A link or a file with a key here must not look like one that is only in the cloud."""
    files = ["linked/x.txt", "guion.md", "keep.txt", ".mcc/x", "../x"]
    result = compare(
        {},
        [(path, OLD) for path in files],
        base=base({"linked/y.txt": OLD, "guion.md": OLD}),
        remote_name=REMOTE,
        include_raw=False,
        excluded={"linked": Reason.LINK, "guion.md": Reason.SECRET_CONTENT},
        extends=never,
    )

    assert [(d.path, d.change) for d in result.differences] == [("keep.txt", Change.PULL)]
    assert [(e.path, e.reason) for e in result.excluded] == [
        ("../x", Reason.UNSAFE_PATH),
        (".mcc/x", Reason.HIDDEN),
        ("guion.md", Reason.SECRET_CONTENT),
        ("linked", Reason.LINK),
        ("linked/x.txt", Reason.LINK),
    ]


def test_a_large_tree_comes_out_sorted() -> None:
    names = [f"videos/{n:05d}/video.json" for n in range(5000)]
    result = compare(
        dict.fromkeys(reversed(names), OLD),
        [],
        base=None,
        remote_name=REMOTE,
        include_raw=False,
        excluded={},
        extends=never,
    )

    assert [d.path for d in result.differences] == names


def run(
    local: Mapping[str, FileState],
    remote: Mapping[str, FileState],
    seen: Mapping[str, FileState] | None = None,
    excluded: Mapping[str, Reason] | None = None,
) -> Comparison:
    return compare(
        local,
        remote.items(),
        base=None if seen is None else base(seen),
        remote_name=REMOTE,
        include_raw=False,
        excluded=excluded or {},
        extends=never,
    )


NFC_NAME = "gui\u00f3n.md"
NFD_NAME = "guio\u0301n.md"


@pytest.mark.parametrize(
    ("first", "second"),
    [(NFD_NAME, NFC_NAME), ("Foto.png", "foto.png"), ("Fotos/a.png", "fotos/a.png")],
)
@pytest.mark.parametrize("content", [OLD, NEW])
def test_names_that_are_one_file_on_a_mac_collide(
    first: str, second: str, content: FileState
) -> None:
    both = tuple(sorted((first, second)))
    for local, remote in (({first: OLD}, {second: content}), ({}, {first: OLD, second: content})):
        (found,) = run(local, remote).differences

        # With a folder spelled twice, the folders are named too.
        assert found.change is Change.CONFLICT
        assert set(both) <= set(found.spellings)


def test_folders_spelled_in_two_ways_collide() -> None:
    result = run({"Fotos/a.png": OLD}, {"fotos/b.png": OLD})

    assert [(d.path, d.change) for d in result.differences] == [
        ("Fotos/a.png", Change.CONFLICT),
        ("fotos/b.png", Change.CONFLICT),
    ]


@pytest.mark.parametrize(("file", "inside"), [("a", "a/b"), ("A", "a/b")])
def test_a_file_where_the_other_side_has_a_folder_collides(file: str, inside: str) -> None:
    sides: list[tuple[dict[str, FileState], dict[str, FileState]]] = [
        ({file: OLD}, {inside: OLD}),
        ({inside: OLD}, {file: OLD}),
    ]
    for local, remote in sides:
        result = run(local, remote)

        assert [d.change for d in result.differences] == [Change.CONFLICT] * 2
        for found in result.differences:
            assert {file, inside} <= set(found.spellings)


@pytest.mark.parametrize(
    ("local", "remote"), [({"foto.png": NEW}, {"foto.png": OLD}), ({}, {"foto.png": OLD})]
)
def test_a_base_under_another_spelling_is_a_doubt(
    local: dict[str, FileState], remote: dict[str, FileState]
) -> None:
    (found,) = run(local, remote, {"Foto.png": OLD}).differences

    assert (found.change, found.spellings) == (Change.CONFLICT, ("Foto.png", "foto.png"))


@pytest.mark.parametrize(
    ("excluded", "listed"),
    [(NFD_NAME, NFC_NAME), ("linked", "Linked/x"), ("Linked", "linked")],
)
def test_an_exclusion_covers_every_spelling(excluded: str, listed: str) -> None:
    result = run({}, {listed: OLD}, excluded={excluded: Reason.LINK})

    assert result.differences == ()
    assert (listed, Reason.LINK) in [(e.path, e.reason) for e in result.excluded]


@pytest.mark.parametrize(
    ("local", "remote", "seen", "change", "relation"),
    [
        (None, OLD, OLD, Change.DELETED_LOCAL, BaseRelation.UNCHANGED),
        (OLD, None, OLD, Change.DELETED_REMOTE, BaseRelation.UNCHANGED),
        (None, NEW, OLD, Change.CONFLICT, BaseRelation.CHANGED),
        (NEW, None, OLD, Change.CONFLICT, BaseRelation.CHANGED),
        (NEW, OTHER, OLD, Change.CONFLICT, BaseRelation.CHANGED),
        (NEW, OLD, OLD, Change.PUSH, BaseRelation.UNCHANGED),
        (None, None, OLD, Change.DELETED_BOTH, BaseRelation.UNCHANGED),
        (NEW, None, None, Change.PUSH, BaseRelation.NONE),
    ],
)
def test_a_difference_says_how_it_stands_to_the_base(
    local: FileState | None,
    remote: FileState | None,
    seen: FileState | None,
    change: Change,
    relation: BaseRelation,
) -> None:
    (found,) = run(
        {"a.txt": local} if local else {},
        {"a.txt": remote} if remote else {},
        {"a.txt": seen} if seen else {},
    ).differences

    assert (found.change, found.base) == (change, relation)


def test_a_paid_voice_deleted_on_one_side_is_never_a_conflict() -> None:
    """Story 3 copies it back whatever the base says (E06-REQ-03.16)."""
    assert one(None, NEW, OLD, path="shared/voice-cache/a.json") is Change.DELETED_LOCAL
    assert one(NEW, None, OLD, path="shared/voice-cache/a.json") is Change.DELETED_REMOTE


def test_the_same_hash_with_another_size_differs() -> None:
    assert one(FileState(OLD.sha256, 3), FileState(OLD.sha256, 4), None) is Change.CONFLICT


@pytest.mark.parametrize(
    ("sha256", "size"),
    [("", 0), ("a" * 63, 0), ("a" * 65, 0), ("g" * 64, 0), ("a" * 64 + "\n", 0), ("a" * 64, -1)],
)
def test_a_state_without_a_hash_or_a_size_is_an_error(sha256: str, size: int) -> None:
    with pytest.raises(ValueError):
        FileState(sha256, size)
