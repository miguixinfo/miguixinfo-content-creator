"""E07-REQ-02: whether a file has all the bytes that its container says, from its sizes."""

import struct

import pytest

from mcc.media.domain.completeness import completeness

ISO = "mov,mp4,m4a,3gp,3g2,mj2"
MKV = "matroska,webm"


def box(kind: bytes, body: bytes = b"") -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


def large(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 1) + kind + struct.pack(">Q", 16 + len(body)) + body


def riff(body: bytes) -> bytes:
    return b"RIFF" + struct.pack("<I", len(body)) + body


# The header of EBML, empty, and a segment of four bytes, or of a size not known.
EBML = bytes.fromhex("1a45dfa380")
SEGMENT = bytes.fromhex("18538067")

WHOLE = box(b"ftyp") + box(b"moov", b"m" * 4) + box(b"mdat", b"d" * 20)


@pytest.mark.parametrize(
    ("form", "content", "said"),
    [
        (ISO, WHOLE, "complete"),
        (ISO, box(b"moov") + large(b"mdat", b"d" * 9), "complete"),
        (ISO, WHOLE[:-1], "truncated"),
        (ISO, WHOLE + b"\0\0\0", "truncated"),
        (ISO, box(b"ftyp") + box(b"moov"), "truncated"),
        (ISO, box(b"mdat"), "truncated"),
        (ISO, box(b"moov") + large(b"mdat", b"")[:12], "truncated"),
        # A box to the end, or a size that says nothing.
        (ISO, box(b"moov") + bytes(4) + b"mdat" + b"d", "unverified"),
        (ISO, box(b"moov") + struct.pack(">I", 3) + b"mdat", "unverified"),
        ("avi", riff(b"AVI ") + riff(b"AVIX"), "complete"),
        ("avi", riff(b"AVI data")[:-2], "truncated"),
        ("avi", riff(b"AVI ") + bytes(10), "unverified"),
        ("avi", b"RIFF" + bytes(4) + b"AVI ", "unverified"),
        (MKV, EBML + SEGMENT + b"\x84abcd", "complete"),
        (MKV, EBML + SEGMENT + b"\x84ab", "truncated"),
        (MKV, EBML + SEGMENT + b"\xffabcd", "unverified"),
        (MKV, EBML + SEGMENT + b"\x84abcdmore", "unverified"),
        (MKV, EBML, "unverified"),
        (MKV, b"nothing", "unverified"),
        ("mpegts", b"G" * 376, "unverified"),
        ("", WHOLE, "unverified"),
    ],
)
def test_completeness(form: str, content: bytes, said: str) -> None:
    def read(offset: int, length: int) -> bytes:
        return content[offset : offset + length]

    assert completeness(form, read, len(content)) == said
