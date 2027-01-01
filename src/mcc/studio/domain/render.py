"""What a render leaves on record: its provenance and the last quality control."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from mcc.studio.domain.quality import Measures, QualityFailure

# Where the last quality control of a video is written, under its folder.
QUALITY_FILE: Final = "quality.json"
# The states a final render is asked in, and those a preview is (any but an archived video).
FINAL_STATES: Final = ("production", "render", "approved")
PREVIEW_STATES: Final = (
    "idea",
    "script",
    "production",
    "render",
    "review",
    "approved",
    "rejected",
)


def record_name(render_path: str) -> str:
    """`renders/v001.json`, beside `renders/v001.mp4`."""
    return render_path.removesuffix(".mp4") + ".json"


def time_limit(duration_s: float) -> float:
    """How long HyperFrames may take: far over the 30 to 75 seconds of a Short."""
    return 300.0 + 30.0 * duration_s


@dataclass(frozen=True)
class Trim:
    """The part of an untrimmed render that a version keeps, in its frames: a trim of a trim
    says the same render, so that the picture is encoded again only once."""

    source_render_id: str
    first_frame: int
    # Not in.
    end_frame: int


@dataclass(frozen=True)
class Provenance:
    """`renders/vNNN.json`: what a version was made from and with."""

    project_id: str
    video_id: str
    render_id: str
    version: int
    kind: str
    created_at: str
    fingerprint: str
    engine: str
    pieces: tuple[str, ...]
    aspect: str
    fps: int
    # The SHA-256 of each input of the composition under its logical name.
    inputs: Mapping[str, str]
    tools: Mapping[str, str]
    settings: Mapping[str, Any]
    measures: Measures
    # The profile it passed; None for a preview, which is not controlled.
    profile: str | None
    output_sha256: str
    # Of a version made from another one: which one was trimmed, and what is left.
    parent_render_id: str | None = None
    trim: Trim | None = None


@dataclass(frozen=True)
class QualityRecord:
    """`qa/quality.json`: how the last final render of a video did."""

    project_id: str
    video_id: str
    checked_at: str
    fingerprint: str
    profile: str
    sha256: str
    measures: Measures
    failures: tuple[QualityFailure, ...]

    @property
    def passed(self) -> bool:
        return not self.failures
