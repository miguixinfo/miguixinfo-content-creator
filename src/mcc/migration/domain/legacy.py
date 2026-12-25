"""What the files of the legacy folder say (migration-map.md). Pure: nothing is read here.

Only the fields that the store needs are taken; captions, ids, containers and notes stay
where they are.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.shared.domain.secrets import REDACTED
from mcc.shared.domain.secrets import looks_secret_strict as looks_secret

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
# A day of video, and caps of a thousand million: anything beyond is a broken record.
_MAX_DURATION_S: Final = 86_400
_MAX_DIGITS: Final = 10
_POST_URL: Final = re.compile(r"https://www\.instagram\.com/(reel|p)/[A-Za-z0-9_-]{5,20}/?")
_SHA256: Final = re.compile(r"[0-9a-f]{64}")
# The names of `cerebro/videos/` and those of `metrics/<account_id>.jsonl`.
_METRICS: Final = {
    "vistas": "views",
    "alcance": "reach",
    "me_gusta": "likes",
    "comentarios": "comments",
    "compartidos": "shares",
    "guardados": "saves",
    "segundos_medios": "avg_watch_s",
    "retencion_pct": "retention_pct",
    "seguidores": "followers",
}
_MAX_VALUE: Final = 1e12
# `medir.py` takes each window on its day or up to three days later.
_WINDOWS: Final = (2, 7, 28)
_WINDOW_MARGIN: Final = 3
_MAX_MEASUREMENTS: Final = 200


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
    # Fields left out because they look like a credential.
    dropped: tuple[str, ...] = ()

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
        dropped=("excluded_topics",) if any(map(looks_secret, topics)) else (),
    )


def _number(written: str) -> int | None:
    digits = written.replace(".", "")
    return int(digits) if digits.isdigit() and len(digits) <= _MAX_DIGITS else None


@dataclass(frozen=True)
class QueueEntry:
    card: str
    video: str | None
    published: bool
    url: str | None = None
    # `cuando` and `texto` (the path of a text file) as written; judged in `queue.py`.
    when: str | None = None
    text: str | None = None
    # It names another account or network.
    foreign: bool = False


def queue_entry(entry: object) -> QueueEntry:
    if not isinstance(entry, dict) or not isinstance(entry.get("ficha"), str):
        raise Excluded("invalid_entry", "ficha")
    video = entry.get("video")
    return QueueEntry(
        card=entry["ficha"],
        video=video if isinstance(video, str) else None,
        published=bool(entry.get("enlace")),
        url=_post_url(entry.get("enlace")),
        when=_string(entry.get("cuando")),
        text=_string(entry.get("texto")),
    )


def _string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def of_another_account(entry: object, handle: str, account_id: str) -> bool:
    """Whether a line of the queue or the register says it is of someone else."""
    if not isinstance(entry, dict):
        return False
    own = {handle.lstrip("@").lower(), account_id}
    named = entry.get("cuenta")
    if named is not None and (not isinstance(named, str) or named.lstrip("@").lower() not in own):
        return True
    return bool(entry.get("red", "instagram") != "instagram")


def _post_url(value: object) -> str | None:
    return value if isinstance(value, str) and _POST_URL.fullmatch(value) else None


@dataclass(frozen=True)
class Publication:
    """One line of the register of the publisher."""

    file: str | None
    url: str | None
    sha256: str | None
    # `publicado`; `enviado` may or may not have reached the network.
    state: str | None
    # Its place in the register.
    number: int = 0
    post_id: str | None = None
    container: str | None = None
    # `fecha`, as written.
    when: str | None = None
    # `huella` is there and is no SHA-256.
    broken_print: bool = False
    foreign: bool = False


def publication(entry: object) -> Publication:
    if not isinstance(entry, dict):
        raise Excluded("invalid_entry")
    name, url = entry.get("archivo"), entry.get("enlace")
    print_, state = entry.get("huella"), entry.get("estado")
    return Publication(
        file=name if isinstance(name, str) and "/" not in name else None,
        url=_post_url(url),
        sha256=print_ if isinstance(print_, str) and _SHA256.fullmatch(print_) else None,
        state=state if state in ("publicado", "enviado") else None,
        post_id=_digits(entry.get("id")),
        container=_digits(entry.get("contenedor")),
        when=_string(entry.get("fecha")),
        broken_print=bool(print_) and not (isinstance(print_, str) and _SHA256.fullmatch(print_)),
    )


def _digits(value: object) -> str | None:
    """An id of the network; anything else could be anything and is not copied."""
    return value if isinstance(value, str) and re.fullmatch(r"[0-9]{1,40}", value) else None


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
    published_on: str | None = None
    # As the card holds them; `measurements` reads them.
    measured: object = None
    # Fields left out because they look like a credential.
    dropped: tuple[str, ...] = ()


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
        # False for NaN too.
        or not 0 <= duration <= _MAX_DURATION_S
    ):
        raise Excluded("invalid_field", "duracion_s")
    url = data.get("url") or None
    if url is not None and (not isinstance(url, str) or not _POST_URL.fullmatch(url)):
        raise Excluded("invalid_field", "url")
    dropped: list[str] = []
    niche, format_, hook = (
        _optional(data, field, dropped) for field in ("nicho", "formato", "gancho")
    )
    return Card(
        stem=name.removesuffix(".json"),
        date=f"{year}{month}{day}",
        slug=slug,
        title=title,
        length_class=length,
        duration_s=float(duration),
        url=url,
        niche=niche,
        format=format_,
        hook=hook,
        published_on=_day(data.get("publicado")),
        measured=data.get("mediciones"),
        dropped=tuple(dropped),
    )


@dataclass(frozen=True)
class Measurements:
    """The measurements of a card: every one is a row or is excluded."""

    rows: list[dict[str, Any]]
    # `index` in the card (None: the whole list) and `reason`; never the value.
    excluded: list[dict[str, Any]]
    # `index` and legacy `field` of the figures of a row that were not taken.
    invalid: list[dict[str, Any]]
    # `index` and name of the fields that are not taken; a name like a secret is hidden.
    unknown: list[dict[str, Any]]


def measurements(card_: Card, today: date) -> Measurements:
    """The measurements of a card as lines of `metrics/`.

    Nothing is made up: one without a date is no fact and is left out (INV-9); a figure that
    is missing or is no sensible number is `null` with its reason.
    """
    result = Measurements([], [], [], [])
    found = card_.measured
    if found is None:
        return result
    if not isinstance(found, list) or len(found) > _MAX_MEASUREMENTS:
        result.excluded.append({"index": None, "reason": "invalid_field"})
        return result
    for index, item in enumerate(found):
        try:
            row = _measurement(card_, item, today)
        except Excluded as error:
            result.excluded.append({"index": index, "reason": error.reason})
            continue
        result.rows.append(row)
        result.unknown.extend(
            {"index": index, "field": REDACTED if looks_secret(name) else name[:_SLUG_LENGTH]}
            for name in item
            if name != "dia" and name not in _METRICS
        )
        result.invalid.extend(
            {"index": index, "field": theirs}
            for theirs, ours in _METRICS.items()
            if row["missing"].get(ours) == "invalid_value"
        )
    return result


def left_out(data: object, reason: str) -> list[dict[str, Any]]:
    """The measurements of a card that did not come in: one entry each, without values."""
    found = data.get("mediciones") if isinstance(data, dict) else None
    if found is None or found == []:
        return []
    if not isinstance(found, list) or len(found) > _MAX_MEASUREMENTS:
        return [{"index": None, "reason": reason}]
    return [{"index": index, "reason": reason} for index in range(len(found))]


def _measurement(card_: Card, item: object, today: date) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise Excluded("invalid_record")
    age = item.get("dia")
    if age is None:
        raise Excluded("no_age")
    if type(age) is not int or age < 0:
        raise Excluded("invalid_age")
    if card_.published_on is None:
        raise Excluded("no_publication_date")
    published = date.fromisoformat(card_.published_on)
    # Compared as numbers: a huge age would overflow a date.
    if age > (today - published).days:
        raise Excluded("future_date")
    day = published + timedelta(days=age)
    missing = {"publication_id": "not_imported"}
    window = next((w for w in _WINDOWS if w <= age <= w + _WINDOW_MARGIN), None)
    if window is None:
        missing["window_day"] = "outside_windows"
    row: dict[str, Any] = {
        "publication_id": None,
        "window_day": window,
        "age_days": age,
        "fetched_at": datetime(day.year, day.month, day.day, tzinfo=ZoneInfo(TIMEZONE)).isoformat(),
    }
    for theirs, ours in _METRICS.items():
        value = item.get(theirs)
        sensible = (
            isinstance(value, int | float)
            and not isinstance(value, bool)
            # False for NaN too.
            and 0 <= value <= _MAX_VALUE
        )
        row[ours] = value if sensible else None
        if not sensible:
            missing[ours] = "not_in_source" if value is None else "invalid_value"
    return row | {"missing": missing, "source": f"{CARDS}/{card_.stem}.json"}


def _day(value: object) -> str | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _optional(data: Mapping[str, Any], field: str, dropped: list[str]) -> str | None:
    """Like `_text`, but what looks like a credential is left out instead of the card."""
    try:
        return _text(data, field)
    except Excluded as error:
        if error.reason != "secret_like_value":
            raise
        dropped.append(field)
        return None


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
    url: str | None
    # The lines of the register that are about this card.
    records: tuple[int, ...]

    @property
    def delivered(self) -> bool:
        return self.publication != "none"


def is_card_stem(stem: str) -> bool:
    name = f"{stem}.json"
    found = _CARD_NAME.fullmatch(name)
    return found is not None and len(found[4]) <= _SLUG_LENGTH and not looks_secret(name)


def card_files(stem: str, queue: Sequence[QueueEntry]) -> tuple[str, ...]:
    """Where the video of a card may be, without asking the register."""
    queued = [e.video for e in queue if e.card == stem and e.video is not None]
    return tuple(dict.fromkeys([*queued, f"{DAILY}/{stem}.mp4", f"{stem}.mp4"]))


def trace(
    stem: str,
    url: str | None,
    queue: Sequence[QueueEntry],
    published: Sequence[Publication],
    prints: frozenset[str],
) -> Trace:
    """`prints` are the fingerprints of the files found where the video of the card may be."""
    entries = [e for e in queue if e.card == stem]
    videos = [e.video for e in entries if e.video is not None]
    names = {video.rsplit("/", 1)[-1] for video in videos} | {f"{stem}.mp4"}
    records = [
        p
        for p in published
        if (url is not None and p.url == url)
        or (p.file is not None and p.file in names)
        or p.sha256 in prints
    ]
    state = "none"
    if url or any(e.published for e in entries) or _has(records, "publicado"):
        state = "published"
    elif records:
        # `enviado`, or a line with no state that is known: it may have gone out.
        state = "sent_unknown"
    elif entries:
        state = "queued"
    candidates = list(videos)
    for record_ in records:
        if record_.file is not None:
            candidates += [f"{DAILY}/{record_.file}", record_.file]
    candidates.append(f"{DAILY}/{stem}.mp4")
    known = [p.sha256 for p in records if p.sha256 is not None and p.state is not None]
    links = [url, *(e.url for e in entries), *(p.url for p in records)]
    return Trace(
        publication=state,
        candidates=tuple(dict.fromkeys(candidates)),
        sha256=known[-1] if known else None,
        url=next((link for link in links if link), None),
        records=tuple(p.number for p in records),
    )


def _has(records: Sequence[Publication], state: str) -> bool:
    return any(p.state == state for p in records)


def niche_of(cards: Sequence[Card]) -> str | None:
    """The niche that most videos name; it is the project's."""
    counted = Counter(c.niche for c in cards if c.niche is not None)
    return counted.most_common(1)[0][0] if counted else None
