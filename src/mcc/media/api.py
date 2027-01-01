"""Public facade of mcc.media: decode, measure and level audio; probe and master video files.

Samples are mono 32-bit floats at 44,100 Hz, as bytes.
"""

from mcc.media.adapters.outbound.ffmpeg import AudioError
from mcc.media.adapters.outbound.files import VideoTimeout, VideoUnreadable
from mcc.media.domain.audio import SAMPLE_RATE, Levelled, Loudness, wav_bytes
from mcc.media.domain.clip import ClipFacts, Track
from mcc.media.domain.completeness import Completeness
from mcc.media.domain.video import (
    TRUE_PEAK_AIM_DB,
    TRUE_PEAK_MAX_DB,
    AudioStream,
    Mastered,
    Probe,
    VideoStream,
    nearest_frame,
)
from mcc.media.wiring import AudioTool, VideoTool, audio_tool, video_tool

__all__ = [
    "SAMPLE_RATE",
    "TRUE_PEAK_AIM_DB",
    "TRUE_PEAK_MAX_DB",
    "AudioError",
    "AudioStream",
    "AudioTool",
    "ClipFacts",
    "Completeness",
    "Levelled",
    "Loudness",
    "Mastered",
    "Probe",
    "Track",
    "VideoStream",
    "VideoTimeout",
    "VideoTool",
    "VideoUnreadable",
    "audio_tool",
    "nearest_frame",
    "video_tool",
    "wav_bytes",
]
