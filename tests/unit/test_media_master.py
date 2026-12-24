"""The passes of `mcc.media`'s mastering, over invented measures."""

import pytest

from mcc.media.application.master import master
from mcc.media.domain.audio import Loudness


class Files:
    """A file whose sound is what each pass is said to leave, one after another."""

    def __init__(self, *left: Loudness) -> None:
        self.left = list(left)
        self.passes: list[tuple[float, float]] = []

    def file_loudness(self, path: str) -> Loudness:
        return self.left.pop(0)

    def remaster(self, source: str, target: str, gain_db: float, ceiling_db: float) -> None:
        assert source == "in"
        self.passes.append((gain_db, ceiling_db))


def test_a_pass_that_falls_short_is_followed_by_another() -> None:
    files = Files(Loudness(-20.0, -6.0), Loudness(-16.0, -3.0), Loudness(-14.0, -1.6))

    found = master(files, "in", "out")

    assert files.passes == [(6.0, -1.5), (8.0, -1.5)]
    assert (found.gain_db, found.loudness.integrated_lufs) == (8.0, -14.0)


def test_a_peak_over_the_maximum_lowers_the_ceiling() -> None:
    files = Files(Loudness(-20.0, -6.0), Loudness(-14.0, -0.4), Loudness(-14.0, -1.3))

    found = master(files, "in", "out")

    assert files.passes == [(6.0, -1.5), (6.0, pytest.approx(-2.3))]
    assert found.ceiling_db == pytest.approx(-2.3)
    assert found.loudness.true_peak_db == -1.3
