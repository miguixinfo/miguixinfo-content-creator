"""What the files of the legacy folder say (migration-map.md). Pure: nothing is read here.

Only the fields that the store needs are taken; captions, ids, containers and notes stay
where they are.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.migration.domain.secrets import looks_secret

ROUTINE: Final = "diario/RUTINA.md"
QUEUE: Final = "diario/cola.json"
PUBLISHED: Final = "publicacion/publicados-instagram.json"
CARDS: Final = "cerebro/videos"
DAILY: Final = "diario"
# The folders that the legacy system lives in: a store may not be inside any of them.
SOURCE_FOLDERS: Final = ("cerebro", "diario", "estudio", "publicacion")

TIMEZONE: Final = "Europe/Madrid"
# `cola.py`: a video that is more than 20 h late does not go out by itself.
STALE_AFTER_H: Final = 20
CREDENTIAL_REF: Final = "INSTAGRAM_PRINCIPAL"
SPEECH_PROVIDER: Final = "elevenlabs"
SPEECH_UNIT: Final = "credits"

_HANDLE: Final = re.compile(r"\(@([A-Za-z0-9._]{1,30})\)")
_ORDER: Final = re.compile(r"Encargo de Miguel \((\d{4}-\d{2}-\d{2})\)[^\n]*sin visto bueno")
_CAPS: Final = re.compile(r"ElevenLabs:[^\n]*?([\d.]+) créditos al día, ([\d.]+) al mes")
_ONE_A_DAY: Final = re.compile(r"Un vídeo al día")
_EXCLUDED: Final = re.compile(r"^- Nada de ([^\n.]+)\.", re.MULTILINE)
_CARD_NAME: Final = re.compile(r"(\d{4})-(\d{2})-(\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)\.json")
_SLUG_LENGTH: Final = 64
_POST_URL: Final = re.compile(r"https://www\.instagram\.com/(reel|p)/[A-Za-z0-9_-]{5,20}/?")
_SHA256: Final = re.compile(r"[0-9a-f]{64}")


class Excluded(Exception):
    """A record that cannot be imported. It names the field, never its value."""

    def __init__(self, reason: str, field: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.field = field


@dataclass(frozen=True)
class Routine:
    handle: str
    # The day of Miguel's standing order, only if the routine states it.
    decided_on: date | None
    daily_credits: int | None
    monthly_credits: int | None
    max_per_day: int | None
    excluded_topics: tuple[str, ...]

    @property
    def project_id(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.handle.lower()).strip("-")

    @property
    def account_id(self) -> str:
        return f"instagram-{self.project_id}"

    @property
    def decided_at(self) -> str | None:
        if self.decided_on is None:
            return None
        day = self.decided_on
        return datetime(day.year, day.month, day.day, tzinfo=ZoneInfo(TIMEZONE)).isoformat()

    @property
    def source(self) -> str:
        return f"Encargo de Miguel del {self.decided_on}, citado en {ROUTINE}"


def routine(text: str) -> Routine:
    """What is not stated stays empty: no permission or cap is assumed."""
    handle = _HANDLE.search(text)
    if handle is None or looks_secret(handle[1]):
        raise Excluded("no_account_handle", "handle")
    order, caps = _ORDER.search(text), _CAPS.search(text)
    excluded = _EXCLUDED.search(text)
    topics = re.split(r", | ni | y ", excluded[1]) if excluded else []
    decided = None
    if order is not None:
        try:
            decided = date.fromisoformat(order[1])
        except ValueError:
            decided = None
    daily, monthly = (_number(caps[1]), _number(caps[2])) if caps else (None, None)
    return Routine(
        handle=f"@{handle[1].rstrip('.')}",
        decided_on=decided,
        daily_credits=daily,
        monthly_credits=monthly,
        max_per_day=1 if _ONE_A_DAY.search(text) else None,
        excluded_topics=tuple(t.strip() for t in topics if t.strip() and not looks_secret(t)),
    )


def _number(written: str) -> int | None:
    digits = written.replace(".", "")
    return int(digits) if digits.isdigit() else None


@dataclass(frozen=True)
class QueueEntry:
    card: str
    video: str | None
    published: bool


def queue_entry(entry: object) -> QueueEntry:
    if not isinstance(entry, dict) or not isinstance(entry.get("ficha"), str):
        raise Excluded("invalid_entry", "ficha")
    video = entry.get("video")
    return QueueEntry(
        card=entry["ficha"],
        video=video if isinstance(video, str) else None,
        published=bool(entry.get("enlace")),
    )


@dataclass(frozen=True)
class Publication:
    """One line of the register of the publisher."""

    file: str | None
    url: str | None
    sha256: str | None
    # `publicado`; `enviado` may or may not have reached the network.
    state: str | None


def publication(entry: object) -> Publication:
    if not isinstance(entry, dict):
        raise Excluded("invalid_entry")
    name, url = entry.get("archivo"), entry.get("enlace")
    print_, state = entry.get("huella"), entry.get("estado")
    return Publication(
        file=name if isinstance(name, str) and "/" not in name else None,
        url=url if isinstance(url, str) else None,
        sha256=print_ if isinstance(print_, str) and _SHA256.fullmatch(print_) else None,
        state=state if state in ("publicado", "enviado") else None,
    )


@dataclass(frozen=True)
class Card:
    """A video file of `cerebro/videos/`."""

    stem: str
    date: str
    slug: str
    title: str
    length_class: str
    duration_s: float
    url: str | None
    niche: str | None
    format: str | None
    hook: str | None


def card(name: str, data: object) -> Card:
    found = _CARD_NAME.fullmatch(name)
    if found is None or len(found[4]) > _SLUG_LENGTH or looks_secret(name):
        raise Excluded("invalid_file_name")
    year, month, day, slug = found.groups()
    try:
        date(int(year), int(month), int(day))
    except ValueError:
        raise Excluded("invalid_file_name") from None
    if not isinstance(data, dict):
        raise Excluded("invalid_record")
    title = _text(data, "titulo")
    if title is None:
        raise Excluded("missing_field", "titulo")
    if data.get("red", "instagram") != "instagram":
        raise Excluded("other_network", "red")
    length = data.get("tipo")
    if length not in ("short", "largo"):
        raise Excluded("invalid_field", "tipo")
    duration = data.get("duracion_s", 0)
    if (
        not isinstance(duration, int | float)
        or isinstance(duration, bool)
        or not math.isfinite(duration)
        or duration < 0
    ):
        raise Excluded("invalid_field", "duracion_s")
    url = data.get("url") or None
    if url is not None and (not isinstance(url, str) or not _POST_URL.fullmatch(url)):
        raise Excluded("invalid_field", "url")
    return Card(
        stem=name.removesuffix(".json"),
        date=f"{year}{month}{day}",
        slug=slug,
        title=title,
        length_class=length,
        duration_s=float(duration),
        url=url,
        niche=_text(data, "nicho"),
        format=_text(data, "formato"),
        hook=_text(data, "gancho"),
    )


def _text(data: Mapping[str, Any], field: str) -> str | None:
    """A text that may be copied into the store."""
    value = data.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str) or any(unicodedata.category(c) == "Cs" for c in value):
        raise Excluded("invalid_field", field)
    if not value.strip():
        return None
    if looks_secret(value):
        raise Excluded("secret_like_value", field)
    return value


@dataclass(frozen=True)
class Trace:
    """What the legacy system did with one card and where its file may be."""

    publication: str
    candidates: tuple[str, ...]
    # The fingerprint of what was published, if the register says.
    sha256: str | None

    @property
    def delivered(self) -> bool:
        return self.publication != "none"


def trace(found: Card, queue: Sequence[QueueEntry], published: Sequence[Publication]) -> Trace:
    entries = [e for e in queue if e.card == found.stem]
    videos = [e.video for e in entries if e.video is not None]
    names = {video.rsplit("/", 1)[-1] for video in videos}
    records = [
        p
        for p in published
        if (found.url is not None and p.url == found.url)
        or (p.file is not None and p.file in names)
    ]
    state = "none"
    if found.url or any(e.published for e in entries) or _has(records, "publicado"):
        state = "published"
    elif _has(records, "enviado"):
        state = "sent_unknown"
    elif entries:
        state = "queued"
    candidates = list(videos)
    for record_ in records:
        if record_.file is not None:
            candidates += [f"{DAILY}/{record_.file}", record_.file]
    candidates.append(f"{DAILY}/{found.stem}.mp4")
    prints = [p.sha256 for p in records if p.sha256 is not None and p.state is not None]
    return Trace(state, tuple(dict.fromkeys(candidates)), prints[-1] if prints else None)


def _has(records: Sequence[Publication], state: str) -> bool:
    return any(p.state == state for p in records)


def niche_of(cards: Sequence[Card]) -> str | None:
    """The niche that most videos name; it is the project's."""
    counted = Counter(c.niche for c in cards if c.niche is not None)
    return counted.most_common(1)[0][0] if counted else None
