"""The levelling of the current system (`igualar`), and the bytes of a take. No ffmpeg."""

import io
import math
import struct
import wave
from array import array

import pytest

from mcc.media.application.level import level
from mcc.media.domain.audio import (
    PASSES,
    PEAK_DB,
    SAMPLE_RATE,
    TARGET_LUFS,
    TOLERANCE_LU,
    Levelled,
    Loudness,
    wav_bytes,
)


class Meter:
    """Answers one reading per call; records what it was asked."""

    def __init__(self, *readings: float | None) -> None:
        self.readings = list(readings)
        self.measured: list[bytes] = []
        self.applied: list[tuple[bytes, float]] = []

    def measure(self, samples: bytes) -> Loudness:
        self.measured.append(samples)
        return Loudness(self.readings.pop(0), -3.0)

    def limit(self, samples: bytes, gain_db: float) -> bytes:
        self.applied.append((samples, gain_db))
        return f"pass-{len(self.applied)}".encode()


def test_the_targets_are_those_of_the_current_system() -> None:
    assert (TARGET_LUFS, PEAK_DB, TOLERANCE_LU, PASSES, SAMPLE_RATE) == (
        -14.0,
        -1.5,
        0.3,
        4,
        44_100,
    )


def test_the_gain_adds_up_and_is_always_applied_to_the_original() -> None:
    meter = Meter(-23.0, -14.8, -14.1)

    result = level(meter, b"voice")

    assert [samples for samples, _ in meter.applied] == [b"voice", b"voice"]
    assert [gain for _, gain in meter.applied] == pytest.approx([9.0, 9.8])
    assert meter.measured == [b"voice", b"pass-1", b"pass-2"]
    assert (result.samples, result.loudness.integrated_lufs) == (b"pass-2", -14.1)


@pytest.mark.parametrize("close", [-13.71, -14.29])
def test_what_is_close_enough_is_left_as_it_is(close: float) -> None:
    meter = Meter(close)

    assert level(meter, b"voice").samples == b"voice"
    assert meter.applied == []


@pytest.mark.parametrize("off", [-13.7, -14.3])
def test_at_the_tolerance_or_beyond_it_is_corrected(off: float) -> None:
    meter = Meter(off, -14.0)

    assert level(meter, b"voice").samples == b"pass-1"


def test_after_four_passes_the_last_one_stays() -> None:
    meter = Meter(-20.0, -16.0, -15.0, -14.6, -14.5)

    result = level(meter, b"voice")

    assert len(meter.applied) == PASSES
    assert meter.applied[-1][1] == pytest.approx(6 + 2 + 1 + 0.6)
    assert (result.samples, result.loudness.integrated_lufs) == (b"pass-4", -14.5)


def test_what_cannot_be_measured_is_not_amplified() -> None:
    meter = Meter(None)

    result = level(meter, b"voice")

    assert (result.samples, meter.applied) == (b"voice", [])
    assert result.loudness.integrated_lufs is None


@pytest.mark.parametrize(
    ("found", "on_target"),
    [(-14.0, True), (-14.3, True), (-14.5, True), (-14.6, False), (-13.4, False), (None, False)],
)
def test_only_a_volume_clearly_off_is_told(found: float | None, on_target: bool) -> None:
    assert Levelled(b"", Loudness(found, None), 0.0).on_target is on_target


def test_a_take_is_mono_16_bit_cut_at_full_scale_and_truncated() -> None:
    values = [0.0, 0.5, -0.5, 1.0, -1.0, 1.5, -2.0, 0.99999]

    content = wav_bytes(array("f", values).tobytes())

    with wave.open(io.BytesIO(content)) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, 44_100)
        frames = file.readframes(file.getnframes())
    # Towards zero, as the current system does, and computed in 32 bits as it is there.
    expected = [0, 16383, -16383, 32767, -32767, 32767, -32767]
    product = struct.unpack("<f", struct.pack("<f", array("f", [0.99999])[0] * 32767))[0]
    assert list(struct.unpack("<8h", frames)) == [*expected, math.trunc(product)]
