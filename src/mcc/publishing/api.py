"""Public facade of mcc.publishing."""

from mcc.publishing.application.credential import with_warnings
from mcc.publishing.application.ports import Figures
from mcc.publishing.application.sent import SentPublication
from mcc.publishing.application.shadow import ShadowDecision
from mcc.publishing.application.statistics import PublishedPost, PublishedPosts, ReadRefused
from mcc.publishing.domain.adoption import Adopted, Legacy
from mcc.publishing.domain.publication import Status, can_move, may_have_gone_out, text_problem
from mcc.publishing.wiring import (
    account_figures,
    adopt_publication,
    broken_limits,
    close_post,
    published_posts,
    recorded_files,
    sent_publications,
    shadow_decision,
)

__all__ = [
    "Adopted",
    "Figures",
    "Legacy",
    "PublishedPost",
    "PublishedPosts",
    "ReadRefused",
    "SentPublication",
    "ShadowDecision",
    "Status",
    "account_figures",
    "adopt_publication",
    "broken_limits",
    "can_move",
    "close_post",
    "may_have_gone_out",
    "published_posts",
    "recorded_files",
    "sent_publications",
    "shadow_decision",
    "text_problem",
    "with_warnings",
]
