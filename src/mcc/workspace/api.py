"""Public facade of mcc.workspace.

`video_approval` answers about one moment. Whoever publishes (E05) must upload the very
bytes that were verified, through a descriptor already open and verified or a verified
copy, and never by opening the returned `path` again.
"""

from mcc.workspace.application.approvals import NewRender
from mcc.workspace.application.documents import TextStore
from mcc.workspace.application.measurements import MeasuredVideo, MetricsFile, ProjectVideos
from mcc.workspace.application.profiles import LinkedAccount, ProjectProfile
from mcc.workspace.application.projects import Written, sync_warnings
from mcc.workspace.application.status import ProjectChange, SendStatus
from mcc.workspace.application.turns import LineFile, ProjectTurn
from mcc.workspace.domain.approval import ApprovalRefusal, RenderKind, VideoApproval
from mcc.workspace.domain.permissions import (
    PublishingApproval,
    Refusal,
    SpendingLimit,
    is_credential_ref,
    is_service_name,
)
from mcc.workspace.domain.project import SendBlock
from mcc.workspace.domain.video import VideoSheet, VideoStatus
from mcc.workspace.wiring import (
    DuplicateKey,
    Proofs,
    brain_folder,
    cache_folder,
    can_send,
    credentials_mode,
    note_change,
    project_ids,
    project_profile,
    project_turn,
    project_video_ids,
    project_videos,
    publishing_approval,
    read_yaml,
    register_render,
    repository_brain,
    scratch_folder,
    shared_folder,
    spending_limit,
    store_lock,
    store_render,
    sweep_renders,
    transition_video,
    video_approval,
    video_folder,
    video_sheet,
    write_yaml,
)

__all__ = [
    "ApprovalRefusal",
    "DuplicateKey",
    "LineFile",
    "LinkedAccount",
    "MeasuredVideo",
    "MetricsFile",
    "NewRender",
    "ProjectChange",
    "ProjectProfile",
    "ProjectTurn",
    "ProjectVideos",
    "Proofs",
    "PublishingApproval",
    "Refusal",
    "RenderKind",
    "SendBlock",
    "SendStatus",
    "SpendingLimit",
    "TextStore",
    "VideoApproval",
    "VideoSheet",
    "VideoStatus",
    "Written",
    "brain_folder",
    "cache_folder",
    "can_send",
    "credentials_mode",
    "is_credential_ref",
    "is_service_name",
    "note_change",
    "project_ids",
    "project_profile",
    "project_turn",
    "project_video_ids",
    "project_videos",
    "publishing_approval",
    "read_yaml",
    "register_render",
    "repository_brain",
    "scratch_folder",
    "shared_folder",
    "spending_limit",
    "store_lock",
    "store_render",
    "sweep_renders",
    "sync_warnings",
    "transition_video",
    "video_approval",
    "video_folder",
    "video_sheet",
    "write_yaml",
]
