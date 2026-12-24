"""`igualar` of the current system: a fixed gain to the target volume, with the peaks held."""

from typing import Protocol

from mcc.media.domain.audio import PASSES, TARGET_LUFS, TOLERANCE_LU, Levelled, Loudness


class Meter(Protocol):
    def measure(self, samples: bytes) -> Loudness: ...

    def limit(self, samples: bytes, gain_db: float) -> bytes:
        """The samples with that gain and the peaks held under the limit."""
        ...


def level(meter: Meter, samples: bytes) -> Levelled:
    result = samples
    gain = 0.0
    for _ in range(PASSES):
        found = meter.measure(result)
        if found.integrated_lufs is None:
            # Silence has no volume to correct: no gain is made up for it.
            return Levelled(samples, found, 0.0)
        missing = TARGET_LUFS - found.integrated_lufs
        if abs(missing) < TOLERANCE_LU:
            return Levelled(result, found, gain)
        gain += missing
        # Always from what came in, so that the limiter is applied once.
        result = meter.limit(samples, gain)
    return Levelled(result, meter.measure(result), gain)
