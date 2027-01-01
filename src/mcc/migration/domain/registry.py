"""The register of the old publisher, written from what `mcc` knows (E05-REQ-01.13).

The old publisher refuses a file whose `huella` is in any line, whatever its `estado`.
"""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Final
from zoneinfo import ZoneInfo

from mcc.migration.domain.legacy import TIMEZONE
from mcc.migration.domain.queue import RESERVE

SENT: Final = "publicado"
# It may or may not have reached the network.
DOUBTFUL: Final = "enviado"
STATES: Final = (SENT, DOUBTFUL)


def file_name(folder: str) -> str:
    """The name that the old system gives to the video of `<yyyymmdd>-<slug>`."""
    day, _, slug = folder.partition("-")
    if RESERVE.fullmatch(slug):
        return f"{slug}.mp4"
    return f"{day[:4]}-{day[4:6]}-{day[6:]}-{slug}.mp4"


def line(
    *,
    sha256: str | None,
    file: str,
    container: str | None,
    certain: bool,
    at: str | None,
    day_only: bool,
    post_id: str | None,
    url: str | None,
) -> dict[str, Any]:
    """`huella` is always there, as the old publisher reads it from every line."""
    written: dict[str, Any] = {"huella": sha256, "archivo": file}
    if container:
        written["contenedor"] = container
    written["estado"] = SENT if certain else DOUBTFUL
    if at is not None:
        moment = datetime.fromisoformat(at)
        written["fecha"] = (
            moment.astimezone(ZoneInfo(TIMEZONE)).date().isoformat()
            if day_only
            else moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        )
    if post_id:
        written["id"] = post_id
    if url:
        written["enlace"] = url
    return written


def other_file(sent: Mapping[str, Any], file: str, sha256: str) -> dict[str, Any]:
    """A line that stops another file of what was sent. It did not go out itself: no more than
    `enviado`, so that it never says which file the network has."""
    kept = {name: sent[name] for name in ("fecha", "enlace") if name in sent}
    return {"huella": sha256, "archivo": file, "estado": DOUBTFUL} | kept


def covered(new: Mapping[str, Any], lines: Sequence[Mapping[str, Any]]) -> bool:
    """Whether a line there already says the same send, and no less surely."""
    keys = ("huella",) if new["huella"] else ("id", "enlace", "archivo")
    key = next(k for k in keys if new.get(k))
    return any(
        there.get(key) == new[key] and there.get("estado") in (SENT, new["estado"])
        for there in lines
    )
