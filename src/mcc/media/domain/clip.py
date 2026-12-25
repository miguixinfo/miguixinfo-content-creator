"""What is kept of a clip of a camera (E07-REQ-01.9 to 01.11), from the answer of ffprobe.

Only what is listed here is read: the place, the serial number and any other tag never pass.
A field that cannot be parsed is a `ValueError`: the file is taken for damaged, and no number
that is not finite or within reason reaches the inventory.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal

from mcc.media.domain.completeness import Completeness

# Tracks of positions and motion: of GoPro and of 360 and Android cameras.
_TELEMETRY: Final = frozenset({"gpmd", "camm"})
# Data tracks known to hold no place. Any other one may (`rtmd`, `djmd`, `dbgi`, `mebx`).
_PLACELESS: Final = frozenset({"tmcd"})
_MAKES: Final = ("make", "com.apple.quicktime.make", "com.android.manufacturer")
_MODELS: Final = ("model", "com.apple.quicktime.model", "com.android.model")
_MODEL_SHAPE: Final = re.compile(r"[A-Za-z0-9 ._()+-]{1,60}")
_RATE: Final = re.compile(r"\d{1,10}/\d{1,10}")
# Far above any clip; what is beyond is not a measure.
_LONGEST_S: Final = 1e9
_LARGEST: Final = 1_000_000_000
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
    has_location: bool | Literal["unknown"]
    has_picture: bool
    tracks: tuple[Track, ...]
    # Told from the bytes of the file, not from what ffprobe says.
    completeness: Completeness = "unverified"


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
        _number(form.get("start_time"), -_LONGEST_S),
        recorded if _INSTANT.fullmatch(recorded) else None,
        _device(tags, handlers),
        _location(places, streams),
        any(
            s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
            for s in streams
        ),
        tuple(_track(s) for s in streams),
    )


def _location(places: list[str], streams: list[Mapping[str, Any]]) -> bool | Literal["unknown"]:
    if any("location" in key for key in places) or any(
        s.get("codec_tag_string") in _TELEMETRY for s in streams
    ):
        return True
    if any(
        s["codec_type"] == "data" and s.get("codec_tag_string") not in _PLACELESS for s in streams
    ):
        return "unknown"
    return False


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
        _index(stream["index"]),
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
        _rate(stream.get("r_frame_rate")) if video else None,
        _rate(stream.get("avg_frame_rate")) if video else None,
        _rotation(stream) if video else None,
        _whole(stream.get("channels")),
        _whole(stream.get("sample_rate")),
        _number(stream.get("duration")),
    )


def _rotation(stream: Mapping[str, Any]) -> int:
    """The display matrix, or the old `rotate` tag, which counts the other way round."""
    turns = [d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d]
    if turns:
        degrees = _number(turns[0], -36000)
    else:
        # Matroska writes it in capitals.
        tags = {str(k).lower(): v for k, v in stream.get("tags", {}).items()}
        old = _number(tags.get("rotate"), -36000)
        degrees = None if old is None else -old
    return 0 if degrees is None else round(degrees) % 360


def _bits(said: object, pix_fmt: str | None) -> int | None:
    found = _whole(said)
    if found is not None or pix_fmt is None:
        return found
    deep = re.search(r"(?:p0?|gray)(9|10|12|14|16)(?:le|be)$", pix_fmt)
    return int(deep[1]) if deep else 8


def _text(said: object) -> str | None:
    return None if said in (None, "", "unknown") else str(said)


def _rate(said: object) -> str | None:
    """A ratio; `0/0` is how ffprobe says that it does not know."""
    if said in (None, "", "N/A", "0/0"):
        return None
    text = str(said)
    if not _RATE.fullmatch(text) or not int(text.partition("/")[2]):
        raise ValueError("rate")
    return text


def _index(said: object) -> int:
    found = _whole(said)
    if found is None:
        raise ValueError("index")
    return found


def _whole(said: object) -> int | None:
    if said in (None, "N/A"):
        return None
    found = int(str(said))
    if not 0 <= found <= _LARGEST:
        raise ValueError("out of range")
    return found


def _number(said: object, least: float = 0.0) -> float | None:
    if said in (None, "N/A"):
        return None
    found = float(str(said))
    # `nan` is within no range.
    if not least <= found <= _LONGEST_S:
        raise ValueError("out of range")
    return found
