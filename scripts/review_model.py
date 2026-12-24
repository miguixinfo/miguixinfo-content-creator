"""Download the model of the voice reviewer to `MCC_CACHE_DIR`, only if it is not there.

Usage: python -m scripts.review_model. `scripts/bootstrap.sh` runs it; `mcc` never downloads.
It comes from the releases of k2-fsa/sherpa-onnx and is checked against the pinned SHA-256.
"""

import shutil
import sys
import tarfile
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import BinaryIO, Final

import httpx

from mcc.shared.api import CommandError
from mcc.voice.adapters.outbound.sherpa import (
    ARCHIVE_SHA256,
    ARCHIVE_URL,
    FILE_SHA256,
    MODEL_NAME,
    model_folder,
    sha256_of,
    wrong_files,
)
from mcc.workspace.api import cache_folder

_TIMEOUT: Final = httpx.Timeout(60.0)


class Refused(Exception):
    """What was downloaded is not what is pinned."""


def fetch(url: str, target: BinaryIO) -> None:
    with httpx.stream("GET", url, follow_redirects=True, timeout=_TIMEOUT) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            target.write(chunk)


def install(
    folder: Path,
    download: Callable[[str, BinaryIO], None] = fetch,
    archive_pin: str = ARCHIVE_SHA256,
    pins: Mapping[str, str] = FILE_SHA256,
) -> bool:
    """Leaves the pinned files in `folder`; False if they were there already.

    Everything is checked aside, and nothing is put in place that does not match.
    """
    if not wrong_files(folder, pins):
        return False
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".download.") as temporary:
        aside = Path(temporary)
        archive = aside / "model.tar.bz2"
        with archive.open("wb") as file:
            download(ARCHIVE_URL, file)
        if sha256_of(archive) != archive_pin:
            raise Refused("el archivo descargado no tiene la huella esperada")
        with tarfile.open(archive, "r:bz2") as tar:
            # Only the pinned names are read out, and written under them: no path of the
            # archive is used.
            for name in pins:
                try:
                    member = tar.extractfile(f"./{MODEL_NAME}/{name}")
                except KeyError:
                    member = None
                if member is None:
                    raise Refused(f"el archivo descargado no trae {name}")
                with member, (aside / name).open("wb") as file:
                    shutil.copyfileobj(member, file)
                if sha256_of(aside / name) != pins[name]:
                    raise Refused(f"{name} no tiene la huella esperada")
        for name in pins:
            (aside / name).replace(folder / name)
    return True


def main() -> int:
    try:
        folder = model_folder(cache_folder())
        changed = install(folder)
    except (CommandError, Refused, OSError, httpx.HTTPError, tarfile.TarError) as error:
        print(f"review_model: no se ha podido dejar el modelo: {error}", file=sys.stderr)
        return 1
    state = "descargado" if changed else "ya estaba"
    print(f"review_model: modelo {state} en {folder}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
