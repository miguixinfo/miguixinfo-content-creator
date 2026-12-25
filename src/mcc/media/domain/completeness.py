"""Whether a file has every byte that its container says it has (E07-REQ-02).

Only the sizes written in the headers are followed, never the content: a clip may be of many
gigabytes. `unverified` when the container does not say its size, or says it in a way that
cannot be followed; it never means healthy.
"""

from collections.abc import Callable
from typing import Final, Literal

Completeness = Literal["complete", "truncated", "unverified"]
# The bytes from an offset; fewer than asked at the end of the file.
Read = Callable[[int, int], bytes]

# A fragmented file has two boxes per fragment; no clip of a camera comes near.
_MOST_BOXES: Final = 100_000
_EBML: Final = b"\x1a\x45\xdf\xa3"
_SEGMENT: Final = b"\x18\x53\x80\x67"


def completeness(format_name: str, read: Read, size: int) -> Completeness:
    """`format_name` is the one of ffprobe. MPEG-TS declares no size."""
    names = format_name.split(",")
    if "mov" in names:
        return _boxes(read, size)
    if "avi" in names:
        return _riff(read, size)
    if "matroska" in names:
        return _matroska(read, size)
    return "unverified"


def _boxes(read: Read, size: int) -> Completeness:
    """MP4 and MOV: the top-level boxes add up to the file, with `moov` and `mdat` among them."""
    offset = 0
    kinds: set[bytes] = set()
    for _ in range(_MOST_BOXES):
        if offset == size:
            return "complete" if {b"moov", b"mdat"} <= kinds else "truncated"
        header = read(offset, 16)
        if len(header) < 8:
            return "truncated"
        length, kind, least = int.from_bytes(header[:4]), header[4:8], 8
        if length == 1:
            if len(header) < 16:
                return "truncated"
            length, least = int.from_bytes(header[8:16]), 16
        # Zero is "to the end of the file", which a cut file meets too.
        if length < least:
            return "unverified"
        if offset + length > size:
            return "truncated"
        kinds.add(kind)
        offset += length
    return "unverified"


def _riff(read: Read, size: int) -> Completeness:
    """AVI: one `RIFF` chunk, or several in a long one, each with its length."""
    offset = 0
    for _ in range(_MOST_BOXES):
        if offset == size:
            return "complete"
        header = read(offset, 8)
        length = int.from_bytes(header[4:8], "little")
        # Zero is left by whoever could not go back to write it.
        if len(header) < 8 or header[:4] != b"RIFF" or not length:
            return "unverified"
        offset += 8 + length + length % 2
        if offset > size:
            return "truncated"
    return "unverified"


def _matroska(read: Read, size: int) -> Completeness:
    """MKV and WebM: the header of EBML and the length of the segment after it."""
    header = read(0, 4)
    first = _length(read, 4)
    if header != _EBML or first is None:
        return "unverified"
    segment = first[1] + first[0]
    if read(segment, 4) != _SEGMENT:
        return "unverified"
    body = _length(read, segment + 4)
    if body is None:
        return "unverified"
    end = body[1] + body[0]
    if end > size:
        return "truncated"
    return "complete" if end == size else "unverified"


def _length(read: Read, offset: int) -> tuple[int, int] | None:
    """A length of EBML and where what it measures begins; None if not known."""
    first = read(offset, 1)
    if not first or not first[0]:
        return None
    width = 9 - first[0].bit_length()
    said = read(offset, width)
    if len(said) < width:
        return None
    unknown = (1 << (7 * width)) - 1
    value = int.from_bytes(said) & unknown
    return None if value == unknown else (value, offset + width)
