"""A permit for one call to a paid MCP (story 9.6, INV-5.18). Pure rules.

`.claude/hooks/paid_guard.py` reads these files with the standard library only, so it repeats
the folder and the 15 minutes: a test joins both ends.
"""

import json
import re
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Final

from mcc.integrations.domain.spend import is_reference
from mcc.shared.domain.secrets import has_secret_prefix, looks_secret

PERMITS: Final = "mcp-permits"
PERMIT_TTL: Final = timedelta(minutes=15)
_TOOL: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


def is_tool(name: str) -> bool:
    """A tool as its server calls it, without `mcp__<server>__`, and not a credential."""
    if _TOOL.fullmatch(name) is None or name.casefold().startswith("mcp__"):
        return False
    return not (looks_secret(name) or has_secret_prefix(name))


def subject_of(integration: str, tool: str) -> str:
    """What a quote and its approval are about: the same on every attempt."""
    subject = f"mcp:{integration}:{tool}"
    if is_reference(subject):
        return subject
    return f"mcp:{integration}:{sha256(tool.encode('utf-8')).hexdigest()[:16]}"


def permit_document(
    integration: str, tool: str, project_id: str, reservation_id: str, created_at: datetime
) -> bytes:
    document = {
        "schema_version": 1,
        "integration": integration,
        "tool": tool,
        "project_id": project_id,
        "reservation_id": reservation_id,
        "created_at": created_at.isoformat(timespec="seconds"),
    }
    return (json.dumps(document) + "\n").encode("utf-8")
