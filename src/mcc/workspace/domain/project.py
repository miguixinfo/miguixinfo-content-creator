"""Projects and the store that holds them: identifiers and new manifests (E02-REQ-01)."""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

# The newest version of each manifest that this code understands.
SCHEMA_VERSION: Final = 1
# Also the name of its folder, so it never holds a separator.
PROJECT_ID_PATTERN: Final = r"^[a-z0-9]+(-[a-z0-9]+)*$"
PROJECT_ID_LENGTH: Final = 64
DEFAULT_LANGUAGE: Final = "es-ES"
PROJECTS: Final = "projects"
PROJECT_FILE: Final = "project.yaml"
STORE_FILE: Final = "store.json"
# Crockford's alphabet, as ULIDs use it.
_BASE32: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


class Kind(StrEnum):
    GENERATED = "generated"
    FOOTAGE = "footage"
    MIXED = "mixed"


def is_project_id(value: str) -> bool:
    return len(value) <= PROJECT_ID_LENGTH and re.fullmatch(PROJECT_ID_PATTERN, value) is not None


@dataclass(frozen=True)
class NewProject:
    """What a creation order says. Repeating it with the same values is not a change."""

    project_id: str
    name: str
    kind: str
    niche: str | None
    language: str

    @property
    def location(self) -> str:
        # Real footage stays on the machine that holds it (AD-20).
        return "local_only" if self.kind == Kind.FOOTAGE else "any"

    def blank_field(self) -> str | None:
        """The first given text that says nothing or cannot be written as UTF-8."""
        texts = {"name": self.name, "niche": self.niche, "language": self.language}
        for field, value in texts.items():
            if value is None:
                continue
            if not value.strip() or any("\ud800" <= char <= "\udfff" for char in value):
                return field
        return None

    def differences(self, document: dict[str, Any]) -> list[str]:
        """The fields of an existing manifest that this order would not have written."""
        # `location` follows the kind and may be changed by hand later.
        expected = {
            "name": self.name,
            "kind": self.kind,
            "niche": self.niche,
            "language": self.language,
        }
        return [field for field, value in expected.items() if document.get(field) != value]


def project_document(new: NewProject) -> dict[str, Any]:
    """A new `project.yaml`. It has no permissions, so it neither publishes nor spends."""
    return {
        "schema_version": SCHEMA_VERSION,
        "project_id": new.project_id,
        "name": new.name,
        "kind": new.kind,
        "location": new.location,
        "niche": new.niche,
        "language": new.language,
        "status": "active",
        "accounts": [],
        "authorizations": [],
        "excluded_topics": [],
        "defaults": {"format": None, "voice": None, "engine": None, "output_profile": None},
        "budgets": [],
        "sync": {"backend": "rclone", "remote": None, "include_raw": False},
    }


def store_document(store_id: str, created_at: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "store_id": store_id,
        "revision": 1,
        "created_at": created_at,
    }


def ulid(milliseconds: int, randomness: bytes) -> str:
    """48 bits of time and 80 random bits, so that identifiers sort by creation."""
    number = (milliseconds << 80) | int.from_bytes(randomness[:10])
    return "".join(_BASE32[(number >> shift) & 31] for shift in range(125, -1, -5))
