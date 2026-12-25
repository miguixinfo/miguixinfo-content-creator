"""E07-REQ-02.1, 03, 03.1 and 03.2: what is left out, the batch and the chapters of GoPro."""

import pytest

from mcc.editing.domain.intake import (
    Found,
    batch_name,
    excluded_reason,
    group_clips,
    is_batch_id,
)


def found(path: str, seconds: float = 2.0, technical: str = "4k") -> Found:
    return Found(path, 10, seconds, (technical,), {}, None, None, False)


def grouped(*files: Found) -> list[tuple[list[str], bool]]:
    return [([f.path for f in c.files], c.chapter_missing) for c in group_clips(files)]


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        # Two recordings; the chapters join in their order, however they arrive.
        (["GX020042.MP4", "GX010043.MP4", "GX010042.MP4"],
         [(["GX010042.MP4", "GX020042.MP4"], False), (["GX010043.MP4"], False)]),
        (["GH010007.mp4", "GH020007.mp4", "GH030007.mp4"],
         [(["GH010007.mp4", "GH020007.mp4", "GH030007.mp4"], False)]),
        # The old names: the first chapter has its own.
        (["GP010042.MP4", "GOPR0042.MP4", "GP020042.MP4"],
         [(["GOPR0042.MP4", "GP010042.MP4", "GP020042.MP4"], False)]),
        # The same number in another folder, or from another family, is another recording.
        (["100GOPRO/GX010042.MP4", "101GOPRO/GX020042.MP4"],
         [(["100GOPRO/GX010042.MP4"], False), (["101GOPRO/GX020042.MP4"], True)]),
        (["GH010042.MP4", "GX020042.MP4"],
         [(["GH010042.MP4"], False), (["GX020042.MP4"], True)]),
        # A chapter is missing: each continuous span is a clip.
        (["GX010042.MP4", "GX030042.MP4"],
         [(["GX010042.MP4"], True), (["GX030042.MP4"], True)]),
        (["GP010042.MP4"], [(["GP010042.MP4"], True)]),
        # Names that are not of chapters are never joined.
        (["GX01004.MP4", "GX000042.MP4", "GX010042.MOV.bak", "boda.mp4"],
         [(["GX000042.MP4"], False), (["GX01004.MP4"], False),
          (["GX010042.MOV.bak"], False), (["boda.mp4"], False)]),
    ],
)  # fmt: skip
def test_chapters(files: list[str], expected: list[tuple[list[str], bool]]) -> None:
    assert grouped(*map(found, files)) == expected


def test_other_technical_data_is_another_clip_and_nothing_is_missing() -> None:
    files = found("GX010042.MP4"), found("GX020042.MP4", technical="1080p")

    assert grouped(*files) == [(["GX010042.MP4"], False), (["GX020042.MP4"], False)]


def test_a_clip_lasts_what_its_chapters_add_up_to() -> None:
    (clip,) = group_clips([found("GX020042.MP4", 1.5), found("GX010042.MP4", 2.25)])

    assert clip.starts_s == (0.0, 2.25)
    assert clip.duration_s == 3.75
    assert clip.size_bytes == 20


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("GL010042.LRV", "low_res_copy"),
        ("GX010042.thm", "thumbnail"),
        ("GX010042.WAV", "audio_sidecar"),
        ("GOPR0001.JPG", "photo"),
        ("GOPR0001.GPR", "photo"),
        ("GS010001.360", "video_360"),
        (".GX010042.MP4.icloud", "not_downloaded"),
        (".DS_Store", "hidden"),
        ("._GX010042.MP4", "hidden"),
        ("GX010042.MP4", None),
        ("notas.txt", None),
    ],
)
def test_what_is_left_out_by_name(name: str, reason: str | None) -> None:
    assert excluded_reason(name, is_folder=False) == reason


def test_a_folder_is_only_left_out_if_hidden() -> None:
    assert excluded_reason(".Trashes", is_folder=True) == "hidden"
    assert excluded_reason("fotos.jpg", is_folder=True) is None


@pytest.mark.parametrize(
    ("folder", "batch"),
    [("Viaje a Cádiz (2)", "viaje-a-cadiz-2"), ("DCIM", "dcim"), ("¡¡!!", "batch"),
     ("a" * 80, "a" * 64), ("a" * 63 + " b", "a" * 63)],
)  # fmt: skip
def test_the_batch_is_named_after_the_folder(folder: str, batch: str) -> None:
    assert batch_name(folder) == batch
    assert is_batch_id(batch)


@pytest.mark.parametrize("value", ["", "../x", "a/b", "A", "a--b", "a" * 65, "á"])
def test_a_batch_identifier_is_kebab_case(value: str) -> None:
    assert not is_batch_id(value)
