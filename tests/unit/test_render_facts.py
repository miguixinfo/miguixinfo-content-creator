"""E10-REQ-02.7, 02.9, INV-13: what is taken from `renders/vNNN.json`, which is data, and how
much of it is read."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from mcc.workspace.adapters.outbound.renders import FileRenders
from mcc.workspace.domain.approval import render_facts

RENDER_ID = "rnd_01ARZ3NDEKTSV4RRFFQ69G5FAV"


def facts(**fields: Any) -> tuple[str | None, str | None]:
    content = json.dumps({"render_id": RENDER_ID, **fields}).encode()
    found = render_facts(content, RENDER_ID)
    return found.created_at, found.frame_rate


@pytest.mark.parametrize(
    "value",
    [
        "2026-03-04T05:06:07+00:00",
        "2026-03-04T05:06:07Z",
        "2026-03-04T05:06:07.123456-03:30",
    ],
)
def test_an_iso_instant_with_its_zone_is_given_as_written(value: str) -> None:
    assert facts(created_at=value)[0] == value


@pytest.mark.parametrize(
    "value",
    [
        "2026-03-04T05:06:07." + "1" * 200_000 + "+00:00",
        "2026-03-04\n05:06:07+00:00",
        "2026-03-04\x0005:06:07+00:00",
        "2026-03-04<05:06:07+00:00",
        "2026-03-04\u202e05:06:07+00:00",
        "2026-03-04\ud80005:06:07+00:00",
        "2026-03-04T05:06:07",
        "2026-03-04",
        "20260304",
        "2026-W10-3",
        "2026-03-04T05:06:07+00:00\n",
        "2026-13-04T05:06:07+00:00",
        "\u0662\u0660\u0662\u0666-03-04T05:06:07+00:00",
    ],
    ids=lambda value: ascii(value)[:40],
)
def test_anything_else_is_not_a_date(value: str) -> None:
    assert facts(created_at=value)[0] is None


@pytest.mark.parametrize("value", ["1", "30", "30/1", "240", "30000/1001", "240/1", "7/7"])
def test_a_rate_between_1_and_240_is_given(value: str) -> None:
    assert facts(fps=value)[1] == value


@pytest.mark.parametrize("value", [1, 30, 240])
def test_a_whole_rate_between_1_and_240_is_given(value: int) -> None:
    assert facts(fps=value)[1] == str(value)


@pytest.mark.parametrize(
    "value",
    [
        "999999999",
        "1/999999999",
        "0/1",
        "1/0",
        "241",
        "241/1",
        "240001/1000",
        "999/1000",
        "1" * 5000,
        "30/" + "1" * 5000,
        241,
        10**9,
    ],
    ids=lambda value: str(value)[:20],
)
def test_a_rate_that_no_video_has_is_not_given(value: str | int) -> None:
    assert facts(fps=value)[1] is None
    assert facts(frame_rate=value)[1] is None


@pytest.mark.parametrize("size", [101, 50_000_000])
def test_no_more_than_one_byte_beyond_the_limit_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    folder = tmp_path.resolve()
    (folder / "renders").mkdir()
    with (folder / "renders" / "v001.json").open("wb") as file:
        file.truncate(size)
    opened = os.fdopen
    read_sizes: list[int] = []

    def watched(handle: int, *args: Any, **kwargs: Any) -> Any:
        file = opened(handle, *args, **kwargs)
        read = file.read

        def counting(amount: int = -1) -> bytes:
            content: bytes = read(amount)
            read_sizes.append(len(content))
            return content

        file.read = counting
        return file

    monkeypatch.setattr(os, "fdopen", watched)

    assert FileRenders().read(str(folder), "renders/v001.json", 100) is None
    assert read_sizes == [101]
