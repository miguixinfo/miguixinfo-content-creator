"""E06-REQ-10: the pure rules of what may be recommended to leave the cloud."""

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from mcc.storage.domain.cleanup import (
    Publication,
    Render,
    Sides,
    Verdict,
    Video,
    Why,
    is_published,
    judge,
)
from mcc.storage.domain.compare import FileState

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone(timedelta(hours=1)))
FOLDER = "20261101-mar"
RENDERS = f"videos/{FOLDER}/renders/"


def state(content: str) -> FileState:
    return FileState(hashlib.sha256(content.encode()).hexdigest(), len(content))


ONE, TWO = state("first final"), state("second final")


def ago(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat()


def sent(account: str = "uno", days: float = 40, **changes: Any) -> Publication:
    values: dict[str, Any] = {
        "status": "published",
        "published_at": ago(days),
        "post_id": "post-1",
        "sha256": ONE.sha256,
    }
    return Publication(account, **values | changes)


def final(version: int, content: FileState = ONE) -> Render:
    return Render("final", version, f"renders/v{version:03}.mp4", content.sha256)


def judged(
    *publications: Publication,
    status: str = "archived",
    renders: tuple[Render, ...] = (final(1),),
    files: dict[str, FileState] | None = None,
) -> Verdict:
    sides = files or {f"{RENDERS}v001.mp4": ONE}
    video = Video("vid", FOLDER, "Mar", status, renders, publications)
    return judge(video, Sides(sides, sides, frozenset()), now=NOW, after_days=14)


@pytest.mark.parametrize(("days", "reasons"), [(13, (Why.TOO_RECENT,)), (14, ()), (40, ())])
def test_fourteen_days_or_more(days: int, reasons: tuple[Why, ...]) -> None:
    verdict = judged(sent(days=days))

    assert (verdict.reasons, verdict.days) == (reasons, days)


@pytest.mark.parametrize(
    ("publications", "reasons", "days"),
    [
        # E06-REQ-10.4: the most recent of all of them counts.
        ((sent("uno", 40), sent("dos", 5)), (Why.TOO_RECENT,), 5),
        ((sent("uno", 40), sent("dos", 20)), (), 20),
        # Only the day is known: the count starts when that day ends.
        ((sent(published_at="2026-12-12T00:00:00+01:00", time_unknown=True),), (), 14),
        ((sent(published_at="2026-12-13T00:00:00+01:00"),), (), 14),
        (
            (sent(published_at="2026-12-13T00:00:00+01:00", time_unknown=True),),
            (Why.TOO_RECENT,),
            13,
        ),
        ((sent(published_at=None),), (Why.NO_DATE,), None),
        ((sent("uno"), sent("dos", published_at=None)), (Why.NO_DATE,), 40),
    ],
)
def test_counted_from_the_latest_publication(
    publications: tuple[Publication, ...], reasons: tuple[Why, ...], days: int | None
) -> None:
    verdict = judged(*publications)

    assert (verdict.reasons, verdict.days) == (reasons, days)


def test_without_publications_it_is_neither_published_nor_recommended() -> None:
    video = Video("vid", FOLDER, "Mar", "archived", (final(1),), ())

    assert not is_published(video)


@pytest.mark.parametrize("status", ["draft", "scheduled", "publishing", "failed"])
def test_one_publication_short_of_published_holds_it(status: str) -> None:
    other = Publication("dos", status)

    verdict = judged(sent("uno"), other)

    assert verdict.reasons == (Why.NOT_PUBLISHED,)
    assert verdict.files == ()


@pytest.mark.parametrize("status", ["published", "measured"])
def test_published_and_measured_are_recommended(status: str) -> None:
    verdict = judged(sent(status=status))

    assert verdict.reasons == ()
    assert [(f.path, f.size_bytes) for f in verdict.files] == [
        (f"{RENDERS}v001.mp4", ONE.size_bytes)
    ]


BOTH = {f"{RENDERS}v001.mp4": ONE, f"{RENDERS}v002.mp4": TWO}


@pytest.mark.parametrize(
    ("status", "renders", "reasons"),
    [
        ("archived", (final(1), final(2, TWO)), (Why.NEWER_RENDER,)),
        ("archived", (final(1), Render("preview", 2, "renders/v002.mp4", TWO.sha256)), ()),
        ("review", (final(1),), (Why.NOT_APPROVED,)),
        ("approved", (final(1),), ()),
        ("archived", (final(1),), ()),
    ],
)
def test_a_video_edited_again(
    status: str, renders: tuple[Render, ...], reasons: tuple[Why, ...]
) -> None:
    files = {
        f"{RENDERS}{r.path.rpartition('/')[2]}": BOTH[f"videos/{FOLDER}/{r.path}"] for r in renders
    }
    verdict = judged(sent(), status=status, renders=renders, files=files)

    assert verdict.reasons == reasons


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("v002.mp4", Why.NEWER_RENDER),
        ("v002-proxy.mp4", Why.NEWER_RENDER),
        ("v000.mp4", Why.PENDING_SYNC),
        ("v001-proxy.MP4", Why.PENDING_SYNC),
        ("v001.mov", Why.PENDING_SYNC),
        ("clip-original.mov", Why.PENDING_SYNC),
    ],
)
def test_a_video_of_renders_that_the_manifest_does_not_know(name: str, reason: Why) -> None:
    verdict = judged(sent(), files={f"{RENDERS}v001.mp4": ONE, f"{RENDERS}{name}": TWO})

    assert (verdict.reasons, verdict.files) == ((reason,), ())


def test_newer_than_any_of_the_published_not_only_than_the_last() -> None:
    three = state("third final")
    files = BOTH | {f"{RENDERS}v003.mp4": three}
    renders = (final(1), final(2, TWO), final(3, three))

    verdict = judged(sent("uno"), sent("dos", sha256=three.sha256), renders=renders, files=files)

    assert verdict.reasons == (Why.NEWER_RENDER,)


@pytest.mark.parametrize("post_id", ["", "   "])
def test_an_empty_post_id_proves_nothing(post_id: str) -> None:
    assert judged(sent(post_id=post_id)).reasons == (Why.NO_EVIDENCE,)


def test_two_versions_that_were_both_published_are_recommended() -> None:
    verdict = judged(
        sent("uno"),
        sent("dos", sha256=TWO.sha256),
        renders=(final(1), final(2, TWO)),
        files=BOTH,
    )

    assert verdict.reasons == ()
    assert len(verdict.files) == 2


@pytest.mark.parametrize(
    "publications",
    [
        (sent(post_id=None),),
        (sent(sha256=None),),
        (sent(sha256=TWO.sha256),),
        (sent("uno"), sent("dos", post_id=None)),
        (Publication("uno", None),),
    ],
)
def test_without_proof_of_publication(publications: tuple[Publication, ...]) -> None:
    verdict = judged(*publications)

    assert verdict.reasons == (Why.NO_EVIDENCE,)


def test_the_published_render_has_to_be_final_and_among_the_files() -> None:
    preview = Render("preview", 1, "renders/v001.mp4", ONE.sha256)

    assert judged(sent(), renders=(preview,)).reasons == (Why.NO_EVIDENCE,)
    assert judged(sent(), files={f"{RENDERS}v009.mp4": TWO}).reasons == (
        Why.NEWER_RENDER,
        Why.NO_EVIDENCE,
    )


@pytest.mark.parametrize(
    ("local", "remote", "reason"),
    [
        (ONE, state("first finaL"), Why.NOT_IDENTICAL),
        (None, ONE, Why.CLOUD_ONLY),
        (ONE, None, Why.PENDING_SYNC),
    ],
)
def test_the_copy_of_every_render_is_checked(
    local: FileState | None, remote: FileState | None, reason: Why
) -> None:
    path = f"{RENDERS}v001-proxy.mp4"
    here = {f"{RENDERS}v001.mp4": ONE} | ({path: local} if local else {})
    there = {f"{RENDERS}v001.mp4": ONE} | ({path: remote} if remote else {})
    video = Video("vid", FOLDER, "Mar", "archived", (final(1),), (sent(),))

    verdict = judge(video, Sides(here, there, frozenset()), now=NOW, after_days=14)

    assert verdict.reasons == (reason,)


def test_only_the_videos_of_renders_are_freed() -> None:
    other = [
        f"{RENDERS}v001.json",
        f"{RENDERS}old/v001.mp4",
        f"videos/{FOLDER}/video.json",
        "videos/20261101-otro/renders/v001.mp4",
        "library/raw/clip.mp4",
    ]
    files = {f"{RENDERS}v001.mp4": ONE, f"{RENDERS}v001-proxy.mp4": TWO}

    verdict = judged(sent(), files=files | dict.fromkeys(other, TWO))

    assert [f.path for f in verdict.files] == [f"{RENDERS}v001-proxy.mp4", f"{RENDERS}v001.mp4"]


@pytest.mark.parametrize(("marked", "reasons"), [(ONE, ()), (TWO, (Why.NO_EVIDENCE,))])
def test_what_was_taken_out_proves_only_with_the_marked_hash(
    marked: FileState, reasons: tuple[Why, ...]
) -> None:
    path = f"{RENDERS}v001.mp4"
    video = Video("vid", FOLDER, "Mar", "archived", (final(1),), (sent(),))
    both = {f"{RENDERS}v001-proxy.mp4": TWO}
    sides = Sides(both | {path: ONE}, both, frozenset(), {path: marked.sha256})

    assert judge(video, sides, now=NOW, after_days=14).reasons == reasons
