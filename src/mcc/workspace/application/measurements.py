"""What `mcc.brain` may read of the videos of one project and their measurements (AD-22).

Read only, and only inside that project (INV-13). What cannot be read is returned as a
failure, so that nothing goes missing in silence.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from mcc.shared.api import CommandError
from mcc.workspace.application.accounts import require_account
from mcc.workspace.application.projects import Manifests, Projects
from mcc.workspace.application.videos import duplicate, load_video


@dataclass(frozen=True)
class MetricsFile:
    """`metrics/<account_id>.jsonl`; `content` is None if the file cannot be read."""

    account_id: str
    # The network of the account; None if the account cannot be read.
    platform: str | None
    content: bytes | None


@dataclass(frozen=True)
class MeasuredVideo:
    video_id: str
    length_class: str
    experiment: Mapping[str, Any]
    legacy: Mapping[str, Any]
    files: tuple[MetricsFile, ...]
    # The networks of its publications.
    published_on: tuple[str, ...]
    # The accounts of publications whose network cannot be told.
    unknown_publications: tuple[str, ...]


@dataclass(frozen=True)
class ProjectVideos:
    niche: str | None
    # In the order of their folders.
    videos: tuple[MeasuredVideo, ...]
    failures: tuple[CommandError, ...]


@dataclass(frozen=True)
class Measurements:
    projects: Projects

    def ids(self, project_id: str) -> frozenset[str]:
        """The identifiers of the videos that can be read, without their measurements."""
        manifests, _ = self.projects.open_project(project_id, writes=False)
        project = self.projects.snapshot(manifests.project(project_id), project_id).document
        found = set()
        for name in manifests.video_folders(project_id, []):
            try:
                _, snapshot = load_video(manifests, project_id, name, project["kind"])
            except CommandError:
                continue
            found.add(snapshot.document["id"])
        return frozenset(found)

    def read(self, project_id: str) -> ProjectVideos:
        manifests, _ = self.projects.open_project(project_id, writes=False)
        project = self.projects.snapshot(manifests.project(project_id), project_id).document
        failures: list[CommandError] = []
        videos: list[MeasuredVideo] = []
        seen: set[str] = set()
        platforms: dict[str, str | None] = {}
        for name in manifests.video_folders(project_id, failures):
            try:
                folder, snapshot = load_video(manifests, project_id, name, project["kind"])
                video = snapshot.document
                if video["id"] in seen:
                    raise duplicate(folder)
                files = []
                for account_id in manifests.metric_accounts(project_id, name):
                    platform = _platform(manifests, account_id, platforms)
                    try:
                        content = manifests.metrics(project_id, name, account_id)
                    except CommandError as error:
                        failures.append(error)
                        content = None
                    files.append(MetricsFile(account_id, platform, content))
                accounts = manifests.publication_accounts(project_id, name)
                networks = {a: _platform(manifests, a, platforms) for a in accounts}
                published = tuple(sorted({n for n in networks.values() if n is not None}))
                unknown = tuple(a for a, network in networks.items() if network is None)
            except CommandError as error:
                failures.append(error)
                continue
            seen.add(video["id"])
            videos.append(
                MeasuredVideo(
                    video["id"],
                    video["length_class"],
                    video["experiment"] or {},
                    video.get("legacy") or {},
                    tuple(files),
                    published,
                    unknown,
                )
            )
        return ProjectVideos(project["niche"], tuple(videos), tuple(failures))


def _platform(manifests: Manifests, account_id: str, known: dict[str, str | None]) -> str | None:
    if account_id not in known:
        try:
            known[account_id] = require_account(manifests, account_id)["platform"]
        except CommandError:
            known[account_id] = None
    return known[account_id]
