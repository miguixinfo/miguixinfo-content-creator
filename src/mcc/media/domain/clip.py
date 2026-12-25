"""What is kept of a clip of a camera (E07-REQ-01.9 to 01.11), from the answer of ffprobe.

Only what is listed here is read: the place, the serial number and any other tag never pass.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

# Tracks of positions and motion: of GoPro and of 360 and Android cameras.
_TELEMETRY: Final = frozenset({"gpmd", "camm"})
_MAKES: Final = ("make", "com.apple.quicktime.make", "com.android.manufacturer")
_MODELS: Final = ("model", "com.apple.quicktime.model", "com.android.model")
_MODEL_SHAPE: Final = re.compile(r"[A-Za-z0-9 ._()+-]{1,60}")
_INSTANT: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})")


@dataclass(frozen=True)
class Track:
    index: int
    kind: str
    codec: str | None
    # The four letters of the container, such as `gpmd`.
    tag: str | None
    profile: str | None
    width: int | None
    height: int | None
    pix_fmt: str | None
    bits: int | None
    color_range: str | None
    color_space: str | None
    color_transfer: str | None
    color_primaries: str | None
    rate_nominal: str | None
    rate_average: str | None
    # Degrees of the display matrix, as ffprobe counts them: 0 to 359.
    rotation: int | None
    channels: int | None
    sample_rate: int | None
    duration_s: float | None


@dataclass(frozen=True)
class ClipFacts:
    duration_s: float | None
    start_s: float | None
    # What the camera says; nothing tells whether its clock was right.
    recorded_at: str | None
    device: str | None
    has_location: bool
    has_picture: bool
    tracks: tuple[Track, ...]


def read_clip(said: Mapping[str, Any]) -> ClipFacts:
    """`ValueError`, `KeyError` or `TypeError` for an answer that cannot be understood."""
    streams = list(said["streams"])
    form = said["format"]
    tags = {str(k).lower(): str(v) for k, v in form.get("tags", {}).items()}
    handlers = [str(s.get("tags", {}).get("handler_name", "")) for s in streams]
    places = [*tags, *(str(k).lower() for s in streams for k in s.get("tags", {}))]
    recorded = tags.get("creation_time", "")
    return ClipFacts(
        _number(form.get("duration")),
        _number(form.get("start_time")),
        recorded if _INSTANT.fullmatch(recorded) else None,
        _device(tags, handlers),
        any("location" in key for key in places)
        or any(s.get("codec_tag_string") in _TELEMETRY for s in streams),
        any(
            s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
            for s in streams
        ),
        tuple(_track(s) for s in streams),
    )


def _device(tags: Mapping[str, str], handlers: list[str]) -> str | None:
    if any("GoPro" in handler for handler in handlers):
        return "GoPro"
    found = [next((tags[k] for k in keys if k in tags), "") for keys in (_MAKES, _MODELS)]
    name = " ".join(part.strip() for part in found if part.strip())
    return name if _MODEL_SHAPE.fullmatch(name) else None


def _track(stream: Mapping[str, Any]) -> Track:
    kind = str(stream["codec_type"])
    video = kind == "video"
    pix_fmt = _text(stream.get("pix_fmt"))
    tag = _text(stream.get("codec_tag_string"))
    return Track(
        int(stream["index"]),
        kind,
        _text(stream.get("codec_name")),
        None if tag is None or tag.startswith("[") else tag,
        _text(stream.get("profile")),
        _whole(stream.get("width")),
        _whole(stream.get("height")),
        pix_fmt,
        _bits(stream.get("bits_per_raw_sample"), pix_fmt) if video else None,
        _text(stream.get("color_range")),
        _text(stream.get("color_space")),
        _text(stream.get("color_transfer")),
        _text(stream.get("color_primaries")),
        _text(stream.get("r_frame_rate")) if video else None,
        _text(stream.get("avg_frame_rate")) if video else None,
        _rotation(stream) if video else None,
        _whole(stream.get("channels")),
        _whole(stream.get("sample_rate")),
        _number(stream.get("duration")),
    )


def _rotation(stream: Mapping[str, Any]) -> int:
    """The display matrix, or the old `rotate` tag, which counts the other way round."""
    turns = [d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d]
    degrees = turns[0] if turns else -float(stream.get("tags", {}).get("rotate", 0))
    return round(float(degrees)) % 360


def _bits(said: object, pix_fmt: str | None) -> int | None:
    if said is not None:
        return int(str(said))
    if pix_fmt is None:
        return None
    deep = re.search(r"(?:p0?|gray)(9|10|12|14|16)(?:le|be)$", pix_fmt)
    return int(deep[1]) if deep else 8


def _text(said: object) -> str | None:
    return None if said in (None, "", "unknown") else str(said)


def _whole(said: object) -> int | None:
    return None if said is None else int(str(said))


def _number(said: object) -> float | None:
    return None if said in (None, "N/A") else float(str(said))
