"""Public facade of mcc.workspace.

`video_approval` answers about one moment. Whoever publishes (E05) must upload the very
bytes that were verified, through a descriptor already open and verified or a verified
copy, and never by opening the returned `path` again.
"""

from mcc.workspace.application.status import SendStatus
from mcc.workspace.domain.adoption import (
    AccountSeed,
    AdoptedProject,
    AdoptedVideo,
    BudgetSeed,
    GrantSeed,
    ProjectSeed,
    VideoFile,
    VideoSeed,
)
from mcc.workspace.domain.approval import ApprovalRefusal, RenderKind, VideoApproval
from mcc.workspace.domain.permissions import PublishingApproval, Refusal, SpendingLimit
from mcc.workspace.domain.project import SendBlock
from mcc.workspace.wiring import (
    adopt_project,
    adopt_video,
    can_send,
    publishing_approval,
    register_render,
    spending_limit,
    video_approval,
    write_roots,
)

__all__ = [
    "AccountSeed",
    "AdoptedProject",
    "AdoptedVideo",
    "ApprovalRefusal",
    "BudgetSeed",
    "GrantSeed",
    "ProjectSeed",
    "PublishingApproval",
    "Refusal",
    "RenderKind",
    "SendBlock",
    "SendStatus",
    "SpendingLimit",
    "VideoApproval",
    "VideoFile",
    "VideoSeed",
    "adopt_project",
    "adopt_video",
    "can_send",
    "publishing_approval",
    "register_render",
    "spending_limit",
    "video_approval",
    "write_roots",
]
