"""The sound of a finished file at -14 LUFS with its true peak held (arch, «Sonoridad»).

The picture is copied as it is; the sound is always made from the source, so it is encoded
once. Silence is left as it is: there is no volume to correct.
"""

from typing import Protocol

from mcc.media.domain.audio import TARGET_LUFS, Loudness
from mcc.media.domain.video import (
    MASTER_PASSES,
    TRUE_PEAK_AIM_DB,
    Mastered,
    next_correction,
)


class SoundFiles(Protocol):
    def file_loudness(self, path: str) -> Loudness: ...

    def remaster(self, source: str, target: str, gain_db: float, ceiling_db: float) -> None:
        """`source` with that gain and its true peak held, written to `target`."""
        ...


def master(files: SoundFiles, source: str, target: str) -> Mastered:
    before = files.file_loudness(source)
    gain, ceiling = 0.0, TRUE_PEAK_AIM_DB
    if before.integrated_lufs is not None:
        gain = round(TARGET_LUFS - before.integrated_lufs, 2)
    for number in range(1, MASTER_PASSES + 1):
        files.remaster(source, target, gain, ceiling)
        found = files.file_loudness(target)
        wanted = next_correction(found, gain, ceiling)
        if wanted == (gain, ceiling) or number == MASTER_PASSES:
            break
        gain, ceiling = wanted
    return Mastered(gain, ceiling, found)
