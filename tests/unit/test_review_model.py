"""Story 4.5, step 2: the adapter of sherpa-onnx at its boundary, with a fake module, and the
download of the model, with a fake archive. Nothing is downloaded."""

import io
import sys
import tarfile
import types
from array import array
from pathlib import Path
from typing import Any, BinaryIO

import pytest

from mcc.shared.api import CommandError
from mcc.voice.adapters.outbound import sherpa
from scripts import review_model

FILES = {"model.onnx": b"weights", "tokens.txt": b"a 1"}


def pins(folder: Path) -> dict[str, str]:
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in FILES.items():
        (folder / name).write_bytes(content)
    return {name: sherpa.sha256_of(folder / name) for name in FILES}


class Stream:
    def __init__(self, log: list[Any]) -> None:
        self.log, self.result = log, types.SimpleNamespace(text="")

    def accept_waveform(self, rate: int, samples: array[float]) -> None:
        self.log.append((rate, list(samples)))


def module(log: list[Any], text: Any = "hola") -> types.SimpleNamespace:
    class Recognizer:
        @staticmethod
        def from_nemo_ctc(**options: Any) -> "Recognizer":
            log.append(options)
            return Recognizer()

        def create_stream(self) -> Stream:
            return Stream(log)

        def decode_stream(self, stream: Stream) -> None:
            stream.result.text = text

    return types.SimpleNamespace(OfflineRecognizer=Recognizer)


def test_it_loads_the_pinned_files_once_and_hears_at_16_khz(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = sherpa.model_folder(str(tmp_path))
    pinned = pins(folder)
    log: list[Any] = []
    monkeypatch.setitem(sys.modules, "sherpa_onnx", module(log))
    reviewer = sherpa.SherpaReviewer(lambda: str(tmp_path), pinned)

    found = reviewer.require()
    heard = reviewer.hear(array("f", [0.5, -0.5]).tobytes())

    assert (found.name, found.sha256) == (sherpa.MODEL_NAME, pinned["model.onnx"])
    assert heard == "hola"
    assert log[0] == {
        "model": str(folder / "model.onnx"),
        "tokens": str(folder / "tokens.txt"),
        "num_threads": 2,
    }
    assert log[-1] == (16_000, [0.5, -0.5]) and len(log) == 3


def test_a_recogniser_that_gives_no_text_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pinned = pins(sherpa.model_folder(str(tmp_path)))
    monkeypatch.setitem(sys.modules, "sherpa_onnx", module([], text=None))

    with pytest.raises(CommandError) as raised:
        sherpa.SherpaReviewer(lambda: str(tmp_path), pinned).require()

    assert raised.value.code == "REVIEW_UNAVAILABLE"


def test_the_doctor_says_whether_the_model_is_there_with_its_fingerprint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = sherpa.model_folder(str(tmp_path))
    pinned = pins(folder)
    monkeypatch.setitem(sys.modules, "sherpa_onnx", module([]))

    def probe() -> tuple[bool, str]:
        found = sherpa.review_model_probe(lambda: str(tmp_path), pinned)
        return found.ok, found.detail

    assert probe()[0] and pinned["model.onnx"] in probe()[1]
    (folder / "tokens.txt").write_bytes(b"b 1")
    assert probe()[0] is False and "tokens.txt" in probe()[1]
    monkeypatch.setitem(sys.modules, "sherpa_onnx", None)
    assert probe()[0] is False and "extra" in probe()[1]


def archive(files: dict[str, bytes]) -> bytes:
    content = io.BytesIO()
    with tarfile.open(fileobj=content, mode="w:bz2") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"./{sherpa.MODEL_NAME}/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return content.getvalue()


def installer(tmp_path: Path, content: bytes) -> tuple[list[str], Any]:
    asked: list[str] = []

    def download(url: str, target: BinaryIO) -> None:
        asked.append(url)
        target.write(content)

    return asked, download


def test_the_model_is_checked_and_put_in_place_once(tmp_path: Path) -> None:
    content = archive(FILES | {"test_wavs/a.wav": b"x"})
    (tmp_path / "a").write_bytes(content)
    expected = pins(tmp_path / "expected")
    asked, download = installer(tmp_path, content)
    folder = tmp_path / "cache"
    args = (folder, download, sherpa.sha256_of(tmp_path / "a"), expected)

    assert review_model.install(*args) is True
    assert review_model.install(*args) is False
    assert asked == [sherpa.ARCHIVE_URL]
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == FILES


@pytest.mark.parametrize("wrong", ["archive", "file", "missing"])
def test_what_does_not_match_is_not_put_in_place(tmp_path: Path, wrong: str) -> None:
    files = dict(FILES)
    if wrong == "file":
        files["model.onnx"] = b"other"
    if wrong == "missing":
        del files["tokens.txt"]
    content = archive(files)
    (tmp_path / "a").write_bytes(content)
    pin = "0" * 64 if wrong == "archive" else sherpa.sha256_of(tmp_path / "a")
    folder = tmp_path / "cache"

    with pytest.raises(review_model.Refused):
        review_model.install(folder, installer(tmp_path, content)[1], pin, pins(tmp_path / "e"))

    assert list(folder.iterdir()) == []


@pytest.mark.parametrize(("refused", "code"), [(False, 0), (True, 1)])
def test_the_order_says_if_the_model_could_not_be_left(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, refused: bool, code: int
) -> None:
    def install(folder: Path) -> bool:
        if refused:
            raise review_model.Refused("no")
        return True

    monkeypatch.setattr(review_model, "cache_folder", lambda: str(tmp_path))
    monkeypatch.setattr(review_model, "install", install)

    assert review_model.main() == code
