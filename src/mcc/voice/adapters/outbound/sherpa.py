"""The reviewer: sherpa-onnx with a CTC model, which writes down hesitations as they sound.

Whisper would not do: it corrects them. The model is not downloaded by `mcc`
(`scripts/bootstrap.sh` does it) and is only loaded if its files are the pinned ones. The
extra `review` is imported only when something has to be listened to.
"""

import hashlib
import importlib
from array import array
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from mcc.shared.api import REVIEW_UNAVAILABLE, CommandError, Probe
from mcc.voice.application.ports import ReviewModel

MODEL_NAME: Final = "sherpa-onnx-nemo-fast-conformer-ctc-es-1424"
ARCHIVE_URL: Final = (
    f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{MODEL_NAME}.tar.bz2"
)
ARCHIVE_SHA256: Final = "33e5aeb6387684e6484b889e8f165ab86094c78a159d4719e2e48109ebc4fbc9"
MODEL_FILE: Final = "model.onnx"
# The list of the pieces of text the model writes.
VOCABULARY_FILE: Final = "tokens.txt"
FILE_SHA256: Final[Mapping[str, str]] = {
    MODEL_FILE: "f88f0212b461da87deee80e5e8525eaa540fd45dbc9eb0c34966581afd780147",
    VOCABULARY_FILE: "6191b4853e3654f053c42f6fd184ca53b402987aefdd6ff6baa68034d803ee85",
}
_RATE: Final = 16_000
_EXTRA: Final = "`uv sync --locked --extra review`"


def model_folder(cache: str) -> Path:
    return Path(cache) / "models" / MODEL_NAME


def sha256_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def wrong_files(folder: Path, pins: Mapping[str, str]) -> list[str]:
    """The files of the model that are not there or are not the pinned ones."""
    wrong = []
    for name, pin in pins.items():
        path = folder / name
        if not path.is_file() or sha256_of(path) != pin:
            wrong.append(name)
    return wrong


class SherpaReviewer:
    """The `TakeReviewer`. `cache` says where `MCC_CACHE_DIR` is, when it is needed."""

    def __init__(self, cache: Callable[[], str], pins: Mapping[str, str] = FILE_SHA256) -> None:
        self._cache = cache
        self._pins = pins
        self._recognizer: Any = None

    def require(self) -> ReviewModel:
        if self._recognizer is None:
            self._recognizer = self._loaded()
        return ReviewModel(MODEL_NAME, self._pins[MODEL_FILE])

    def hear(self, samples: bytes) -> str:
        self.require()
        try:
            return _decode(self._recognizer, samples)
        except Exception as error:
            raise _unavailable("el reconocedor ha fallado al escuchar") from error

    def _loaded(self) -> Any:
        try:
            sherpa: Any = importlib.import_module("sherpa_onnx")
        except ImportError as error:
            raise _unavailable(f"falta sherpa-onnx; instálalo con {_EXTRA}") from error
        folder = model_folder(self._cache())
        try:
            wrong = wrong_files(folder, self._pins)
        except OSError as error:
            raise _unavailable(f"no se puede leer el modelo de «{folder}»") from error
        if wrong:
            raise _unavailable(
                f"falta el modelo o no tiene la huella esperada ({', '.join(wrong)} en "
                f"«{folder}»); lo deja `scripts/bootstrap.sh`"
            )
        try:
            recognizer = sherpa.OfflineRecognizer.from_nemo_ctc(
                model=str(folder / MODEL_FILE), tokens=str(folder / VOCABULARY_FILE), num_threads=2
            )
            # Listening once shows that it can, before anything is paid.
            _decode(recognizer, bytes(_RATE))
        except Exception as error:
            raise _unavailable("el modelo no se puede cargar") from error
        return recognizer


def _decode(recognizer: Any, samples: bytes) -> str:
    stream = recognizer.create_stream()
    stream.accept_waveform(_RATE, array("f", samples))
    recognizer.decode_stream(stream)
    text = stream.result.text
    if not isinstance(text, str):
        raise TypeError("the recogniser did not return text")
    return text


def review_model_probe(cache: Callable[[], str], pins: Mapping[str, str] = FILE_SHA256) -> Probe:
    """For `mcc doctor`: whether it is installed and its fingerprint, without loading it."""
    try:
        folder = model_folder(cache())
        wrong = wrong_files(folder, pins)
        importlib.import_module("sherpa_onnx")
    except ImportError:
        return Probe(False, "falta sherpa-onnx (extra `review`)")
    except (CommandError, OSError) as error:
        return Probe(False, f"no se puede comprobar: {error}")
    if wrong:
        return Probe(False, f"falta o no coincide la huella: {', '.join(wrong)} en {folder}")
    return Probe(True, f"{MODEL_NAME}, huella {pins[MODEL_FILE]}")


def _unavailable(reason: str) -> CommandError:
    return CommandError(
        REVIEW_UNAVAILABLE,
        f"No se puede revisar la voz: {reason}.",
        "Compruébalo con `mcc doctor --profile studio`.",
    )
