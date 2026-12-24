"""`brain compare`: which format or hook does better, from the videos of one project.

A read-only query (INV-13). A video or a measurement that lacks what makes it comparable is
left out and named, never guessed (E03-REQ-07, 08).
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from mcc.brain.domain.compare import (
    UNNOTED,
    Measurement,
    Sample,
    compare,
    day_seven,
    measurement,
)
from mcc.shared.api import REDACTED, CommandResult, WarningInfo, looks_secret
from mcc.workspace.api import MeasuredVideo, ProjectVideos

MEASUREMENT_EXCLUDED = "MEASUREMENT_EXCLUDED"
# The importer only takes the cards of that network.
_LEGACY_CARDS, _LEGACY_PLATFORM = "cerebro/videos/", "instagram"


@dataclass(frozen=True)
class CompareVideos:
    # The read port: E05 adds measurements in the same files.
    videos: Callable[[str], ProjectVideos]
    now: Callable[[], datetime]

    def compare(
        self,
        project_id: str,
        field: str,
        metric: str,
        platform: str | None,
        length_class: str | None,
    ) -> CommandResult:
        found = self.videos(project_id)
        now = self.now()
        excluded: list[dict[str, Any]] = []
        warnings = [WarningInfo(f.code, f.message) for f in found.failures]
        samples: list[Sample] = []
        unmeasured = 0
        incomplete = bool(found.failures)
        for video in found.videos:
            if length_class not in (None, video.length_class):
                continue
            networks = _networks(video)
            if platform is not None:
                networks = [n for n in networks if n == platform]
                if not networks:
                    continue
            if found.niche is None:
                excluded.append({"video_id": video.video_id, "reason": "no_niche"})
                continue
            by_network, problems = _measurements(video, metric, now, platform)
            for problem in problems:
                incomplete = True
                excluded.append(problem)
                line = "" if problem["line"] is None else f", línea {problem['line']}"
                message = (
                    f"Medición fuera del cálculo: vídeo {video.video_id}, "
                    f"cuenta «{problem['account_id']}»{line} ({problem['reason']})."
                )
                warnings.append(WarningInfo(MEASUREMENT_EXCLUDED, message))
            if not networks:
                unmeasured += 1
                excluded.append({"video_id": video.video_id, "reason": "no_network"})
            for network in networks:
                value = day_seven(by_network.get(network, []))
                if value is None:
                    unmeasured += 1
                    excluded.append(
                        {
                            "video_id": video.video_id,
                            "platform": network,
                            "reason": "no_measurement",
                        }
                    )
                option = _option(video, field)
                samples.append(Sample(video.video_id, network, video.length_class, option, value))
        groups = [] if found.niche is None else compare(samples, found.niche)
        if found.niche is None:
            message = "El proyecto no dice su nicho: no se compara ningún vídeo."
            warnings.append(WarningInfo(MEASUREMENT_EXCLUDED, message))
        data = {
            "project_id": project_id,
            "niche": found.niche,
            "field": field,
            "metric": metric,
            "groups": groups,
            "unmeasured": unmeasured,
            "excluded": excluded,
            "incomplete": incomplete,
        }
        text = _text(groups, metric, unmeasured, warnings)
        return CommandResult(data=data, text=text, warnings=tuple(warnings))


def _networks(video: MeasuredVideo) -> list[str]:
    """Where it was measured or published; else what its import says."""
    found = {f.platform for f in video.files if f.platform is not None}
    found.update(video.published_on)
    if not found and str(video.legacy.get("source", "")).startswith(_LEGACY_CARDS):
        found.add(_LEGACY_PLATFORM)
    return sorted(found)


def _measurements(
    video: MeasuredVideo, metric: str, now: datetime, platform: str | None
) -> tuple[dict[str, list[Measurement]], list[dict[str, Any]]]:
    """The usable measurements by network, by account and line, and those left out."""
    usable: dict[str, list[Measurement]] = {}
    problems: list[dict[str, Any]] = []
    for file in video.files:
        if platform is not None and file.platform not in (None, platform):
            continue
        account = REDACTED if looks_secret(file.account_id) else file.account_id

        def leave(line: int | None, reason: str, account: str = account) -> None:
            problem = {"video_id": video.video_id, "account_id": account}
            problems.append(problem | {"line": line, "reason": reason})

        if file.platform is None:
            leave(None, "unknown_account")
            continue
        if file.content is None:
            leave(None, "unreadable_file")
            continue
        for number, line in enumerate(file.content.split(b"\n"), start=1):
            if not line.strip():
                continue
            try:
                row: object = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                leave(number, "unreadable_line")
                continue
            found = measurement(row, metric, now)
            if isinstance(found, str):
                leave(number, found)
            else:
                usable.setdefault(file.platform, []).append(found)
    return usable, problems


def _option(video: MeasuredVideo, field: str) -> str:
    """From the experiment and, where it says nothing, from the legacy card."""
    value = str(video.experiment.get(field) or video.legacy.get(field) or UNNOTED)
    return REDACTED if looks_secret(value) else value


def _text(
    groups: list[dict[str, Any]], metric: str, unmeasured: int, warnings: list[WarningInfo]
) -> str:
    lines = []
    for group in groups:
        lines.append(f"{group['platform']}, {group['length_class']}: {group['result']}")
        for row in group["options"]:
            short = "  <- menos de 5 vídeos, no concluir" if row["insufficient"] else ""
            # Quoted, so that a text of a card cannot pass for a line of `mcc`.
            name = json.dumps(row["value"], ensure_ascii=False)
            lines.append(
                f"  {name}: mediana {row['median']:g} {metric}, {row['count']} vídeos, "
                f"de {row['min']:g} a {row['max']:g}{short}"
            )
    if not any(group["options"] for group in groups):
        lines.append("No hay vídeos con medición del día 7 para esa selección.")
    if unmeasured:
        lines.append(f"Sin medición del día 7: {unmeasured}")
    lines += [warning.message for warning in warnings]
    return "\n".join(lines)
