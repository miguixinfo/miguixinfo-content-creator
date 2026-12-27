"""What `mcc.storage` may read of the videos of one project to recommend a cleanup of the
cloud (E06-REQ-10): their manifest and the bytes of their publications.

Read only, and only inside that project (INV-13). A publication is handed as it is, for the
caller to check: this module does not know that contract. What cannot be read is returned as a
failure, so that nothing goes missing in silence.
"""

from dataclasses import dataclass

from mcc.shared.api import CommandError
from mcc.workspace.application.projects import Projects
from mcc.workspace.application.videos import duplicate, load_video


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


@dataclass(frozen=True)
class VideoRecords:
    # In the order of their folders.
    videos: tuple[VideoRecord, ...]
    failures: tuple[CommandError, ...]


def read_video_records(projects: Projects, project_id: str) -> VideoRecords:
    manifests, _ = projects.open_project(project_id, writes=False)
    project = projects.snapshot(manifests.project(project_id), project_id).document
    failures: list[CommandError] = []
    videos: list[VideoRecord] = []
    seen: set[str] = set()
    for name in manifests.video_folders(project_id, failures):
        try:
            folder, snapshot = load_video(manifests, project_id, name, project["kind"])
            video = snapshot.document
            if video["id"] in seen:
                raise duplicate(folder)
            publications = []
            for stem in manifests.publication_files(project_id, name):
                content = manifests.publication(project_id, name, stem)
                if content is not None:
                    path = f"videos/{name}/publications/{stem}.json"
                    publications.append(RecordedPublication(stem, path, content))
        except CommandError as error:
            failures.append(error)
            continue
        seen.add(video["id"])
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
                tuple(publications),
            )
        )
    return VideoRecords(tuple(videos), tuple(failures))
