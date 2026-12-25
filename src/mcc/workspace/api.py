"""Public facade of mcc.workspace.

`video_approval` answers about one moment. Whoever publishes (E05) must upload the very
bytes that were verified, through a descriptor already open and verified or a verified
copy, and never by opening the returned `path` again.
"""

from mcc.workspace.application.accounts import require_account_identifier
from mcc.workspace.application.approvals import NewRender
from mcc.workspace.application.documents import TextStore
from mcc.workspace.application.measurements import MeasuredVideo, MetricsFile, ProjectVideos
from mcc.workspace.application.profiles import (
    FootageSite,
    LinkedAccount,
    ProjectProfile,
    SyncSettings,
)
from mcc.workspace.application.projects import Written, sync_warnings
from mcc.workspace.application.send_permission import RenderControl
from mcc.workspace.application.status import ProjectChange, SendStatus
from mcc.workspace.application.turns import LineFile, ProjectTurn
from mcc.workspace.application.videos import StoredPublication, StoredPublications
from mcc.workspace.domain.approval import (
    ApprovalRefusal,
    HashedRender,
    RenderKind,
    VideoApproval,
)
from mcc.workspace.domain.permissions import (
    PublishingApproval,
    Refusal,
    SpendingLimit,
    is_credential_ref,
    is_service_name,
)
from mcc.workspace.domain.project import SendBlock
from mcc.workspace.domain.send_permission import Blocker, Impediment, SendPermission
from mcc.workspace.domain.video import VideoSheet, VideoStatus
from mcc.workspace.wiring import (
    DuplicateKey,
    Proofs,
    account_publications,
    brain_folder,
    cache_folder,
    can_send,
    configured_store,
    credentials_mode,
    every_publication,
    footage_library,
    footage_site,
    new_identifier,
    note_change,
    project_hold,
    project_ids,
    project_profile,
    project_turn,
    project_video_ids,
    project_videos,
    publication_folder,
    publishing_approval,
    read_yaml,
    register_render,
    render_file,
    repository_brain,
    scratch_folder,
    send_permission,
    shared_folder,
    spending_limit,
    store_lock,
    store_render,
    sweep_renders,
    sync_settings,
    transition_video,
    video_approval,
    video_folder,
    video_sheet,
    write_yaml,
)

__all__ = [
    "ApprovalRefusal",
    "Blocker",
    "DuplicateKey",
    "FootageSite",
    "HashedRender",
    "Impediment",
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
    "RenderControl",
    "RenderKind",
    "SendBlock",
    "SendPermission",
    "SendStatus",
    "SpendingLimit",
    "StoredPublication",
    "StoredPublications",
    "SyncSettings",
    "TextStore",
    "VideoApproval",
    "VideoSheet",
    "VideoStatus",
    "Written",
    "account_publications",
    "brain_folder",
    "cache_folder",
    "can_send",
    "configured_store",
    "credentials_mode",
    "every_publication",
    "footage_library",
    "footage_site",
    "is_credential_ref",
    "is_service_name",
    "new_identifier",
    "note_change",
    "project_hold",
    "project_ids",
    "project_profile",
    "project_turn",
    "project_video_ids",
    "project_videos",
    "publication_folder",
    "publishing_approval",
    "read_yaml",
    "register_render",
    "render_file",
    "repository_brain",
    "require_account_identifier",
    "scratch_folder",
    "send_permission",
    "shared_folder",
    "spending_limit",
    "store_lock",
    "store_render",
    "sweep_renders",
    "sync_settings",
    "sync_warnings",
    "transition_video",
    "video_approval",
    "video_folder",
    "video_sheet",
    "write_yaml",
]
