"""What `mcc sync restore` can do with each render that a cleanup took out (E06-REQ-11.14, 11.15).

Only the content that the mark names goes back up, and nothing that the cloud has is replaced.
"""

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from mcc.storage.domain.compare import FileState
from mcc.storage.domain.exclusions import Reason, path_key
from mcc.storage.domain.marks import Mark


class Action(StrEnum):
    UPLOAD = "upload"
    # The cloud already has it: only the mark is cancelled.
    UNMARK = "unmark"


class Problem(StrEnum):
    """Why nothing can be done with a file, the worst first."""

    CLOUD_CONFLICT = "cloud_conflict"
    SECRET = "secret_content"
    LINKED = "linked_path"
    NO_LOCAL_COPY = "no_local_copy"
    CHANGED = "changed_local"


@dataclass(frozen=True)
class Item:
    # As the file is written where it is; as the mark says it if it is nowhere.
    path: str
    video_id: str
    mark: Mark
    # What goes up, or what the cloud already has.
    state: FileState | None
    action: Action | None = None
    problem: Problem | None = None


def plan_restore(
    folders: Mapping[str, str],
    marks: Mapping[str, Mark],
    local: Mapping[str, FileState],
    remote: Mapping[str, FileState],
    excluded: Mapping[str, Reason],
) -> tuple[Item, ...]:
    """One item per mark of the renders of those videos, `{folder: video_id}`, by path."""
    renders = {path_key(f"videos/{f}/renders") + "/": video for f, video in folders.items()}
    here = {path_key(path): path for path in local}
    there = {path_key(path): path for path in remote}
    left_out = {path_key(path): reason for path, reason in excluded.items()}
    items = []
    for key, mark in marks.items():
        video = next((v for prefix, v in renders.items() if key.startswith(prefix)), None)
        if video is None:
            continue
        parts = key.split("/")
        above = ("/".join(parts[:end]) for end in range(1, len(parts) + 1))
        reason = next((left_out[a] for a in above if a in left_out), None)
        cloud, found = there.get(key), here.get(key)
        path, state, action, problem = mark.path, None, None, None
        if reason is not None:
            # A pipe or a device is no more a file to upload than a link is.
            unfit = reason in (Reason.LINK, Reason.SPECIAL)
            problem = Problem.LINKED if unfit else Problem.SECRET
        elif cloud is not None:
            path, state = cloud, remote[cloud]
            if state.sha256 == mark.sha256 and _same(cloud, mark.path):
                action = Action.UNMARK
            else:
                problem = Problem.CLOUD_CONFLICT
        elif found is None or not _same(found, mark.path):
            problem = Problem.NO_LOCAL_COPY
        else:
            path, state = found, local[found]
            if state.sha256 == mark.sha256:
                action = Action.UPLOAD
            else:
                problem = Problem.CHANGED
        items.append(Item(path, video, mark, state, action, problem))
    return tuple(sorted(items, key=lambda item: item.path))


def _same(path: str, marked: str) -> bool:
    """The same name; a Mac may write an accent in another form, other capitals are another."""
    return unicodedata.normalize("NFC", path) == unicodedata.normalize("NFC", marked)
