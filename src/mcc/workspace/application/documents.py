"""The text documents of one folder of knowledge: a `brain/` (AD-21, INV-13)."""

from typing import Protocol

from mcc.workspace.application.projects import Written


class TextStore(Protocol):
    """Names are relative to the folder, with `/`.

    Whatever leaves it, or goes through a link, is rejected with `PATH_OUTSIDE_PROJECT`.
    """

    @property
    def archived(self) -> bool:
        """Whether the folder belongs to an archived project."""
        ...

    def names(self, group: str) -> list[str]:
        """The Markdown documents of a subfolder, or of the folder if `group` is empty.

        The extension counts in any case. A folder that cannot be listed is `CARD_INVALID`.
        """
        ...

    def others(self, group: str) -> list[str]:
        """The folders and links there that have no Markdown name; none is gone into."""
        ...

    def read(self, name: str) -> bytes | None:
        """None if there is no file; a file larger than a manifest comes cut."""
        ...

    def check(self, name: str) -> None:
        """Raise if `write` could not put a file there; writes nothing."""
        ...

    def write(self, name: str, content: bytes, previous: bytes | None) -> Written:
        """Put `content` there, only if the file is still `previous` (None: no file).

        With `content` already there nothing is written; with anything else,
        `REVISION_CONFLICT` is raised.
        """
        ...
