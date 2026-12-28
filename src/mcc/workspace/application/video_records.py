"""What `mcc.storage` may read of the videos of one project to recommend a cleanup of the
cloud (E06-REQ-10): their manifest and the bytes of their publications.

Read only, and only inside that project (INV-13). A publication is handed as it is, for the
caller to check: this module does not know that contract. What cannot be read is returned as a
failure, so that nothing goes missing in silence. The fingerprints of the manifests are those of
the very bytes read, for the caller to match them with what it compares.
"""

from collections import Counter
from dataclasses import dataclass, replace

from mcc.shared.api import CommandError
from mcc.workspace.application.projects import Manifests, Projects
from mcc.workspace.application.videos import duplicate, load_video
from mcc.workspace.domain.sync import CLEANUP_AFTER_DAYS


@dataclass(frozen=True)
class RecordedRender:
    kind: str
    version: int
    # Relative to the folder of the video.
    path: str
    sha256: str


@dataclass(frozen=True)
class RecordedPublication:
    # The name of the file without `.json`: a conflict copy keeps its odd name.
    file_stem: str
    path: str
    content: bytes


@dataclass(frozen=True)
class VideoRecord:
    video_id: str
    # The name of its folder under `videos/`.
    folder: str
    title: str
    status: str
    renders: tuple[RecordedRender, ...]
    publications: tuple[RecordedPublication, ...]
    # The SHA-256 of the `video.json` that was read.
    manifest_sha256: str
    # Something in its `publications/` could not be read.
    unreadable: bool
    # Another folder holds a video with the same identifier.
    shared_id: bool = False


@dataclass(frozen=True)
class VideoRecords:
    # In the order of their folders.
    videos: tuple[VideoRecord, ...]
    failures: tuple[CommandError, ...]
    # Of the `project.yaml` that was read: its fingerprint and the term that it says.
    project_sha256: str
    after_days: int


def read_video_records(projects: Projects, project_id: str) -> VideoRecords:
    manifests, _ = projects.open_project(project_id, writes=False)
    snapshot = projects.snapshot(manifests.project(project_id), project_id)
    project = snapshot.document
    failures: list[CommandError] = []
    videos: list[VideoRecord] = []
    for name in manifests.video_folders(project_id, failures):
        try:
            _, loaded = load_video(manifests, project_id, name, project["kind"])
        except CommandError as error:
            failures.append(error)
            continue
        video = loaded.document
        publications, unreadable = _publications(manifests, project_id, name, failures)
        renders = tuple(
            RecordedRender(r["kind"], r["version"], r["path"], r["sha256"])
            for r in video["renders"]
        )
        videos.append(
            VideoRecord(
                video["id"],
                name,
                video["title"],
                video["status"],
                renders,
                publications,
                loaded.fingerprint,
                unreadable,
            )
        )
    # Which of the folders that share an identifier is the video cannot be told: none is.
    repeated = {i for i, count in Counter(v.video_id for v in videos).items() if count > 1}
    for number, record in enumerate(videos):
        if record.video_id in repeated:
            failures.append(duplicate(manifests.video(project_id, record.folder)))
            videos[number] = replace(record, shared_id=True)
    return VideoRecords(
        tuple(videos),
        tuple(failures),
        snapshot.fingerprint,
        project["sync"].get("cleanup_after_days", CLEANUP_AFTER_DAYS),
    )


def _publications(
    manifests: Manifests, project_id: str, folder: str, failures: list[CommandError]
) -> tuple[tuple[RecordedPublication, ...], bool]:
    """The publications of one video, and whether any of them could not be read."""
    try:
        stems = manifests.publication_files(project_id, folder)
    except CommandError as error:
        failures.append(error)
        return (), True
    found: list[RecordedPublication] = []
    unreadable = False
    for stem in stems:
        try:
            content = manifests.publication(project_id, folder, stem)
        except CommandError as error:
            failures.append(error)
            content = None
        if content is None:
            unreadable = True
            continue
        path = f"videos/{folder}/publications/{stem}.json"
        found.append(RecordedPublication(stem, path, content))
    return tuple(found), unreadable
