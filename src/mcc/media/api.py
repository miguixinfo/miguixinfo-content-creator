"""Public facade of mcc.media: decode, measure and level audio.

Samples are mono 32-bit floats at 44,100 Hz, as bytes.
"""

from mcc.media.adapters.outbound.ffmpeg import AudioError
from mcc.media.domain.audio import SAMPLE_RATE, Levelled, Loudness, wav_bytes
from mcc.media.wiring import AudioTool, audio_tool

__all__ = [
    "SAMPLE_RATE",
    "AudioError",
    "AudioTool",
    "Levelled",
    "Loudness",
    "audio_tool",
    "wav_bytes",
]
