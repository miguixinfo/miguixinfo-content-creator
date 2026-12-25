"""Settings of `mcc`: their names, where each value comes from and their defaults."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Final

SECRET_PREFIX: Final = "MCC_SECRET_"
APPLICATION: Final = "mcc"

CONTENT_ROOT: Final = "content_root"
HOST_ID: Final = "host_id"
HOST_ROLE: Final = "host_role"
STATE_DIR: Final = "state_dir"
WORK_DIRS: Final = (STATE_DIR, "cache_dir", "scratch_dir")
# Each key is also the name in config.toml and, with dashes, the command line option.
KEYS: Final = (
    CONTENT_ROOT,
    "host_role",
    HOST_ID,
    "credentials_mode",
    *WORK_DIRS,
    "chrome_path",
)
CHOICES: Final[Mapping[str, tuple[str, ...]]] = {
    "host_role": ("cloud", "local"),
    "credentials_mode": ("keychain", "proxy"),
}
# The host identifier becomes part of file names, so no separators.
HOST_ID_SHAPE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
# The content root has no default on purpose (E02-REQ-04.2).
FIXED_DEFAULTS: Final[Mapping[str, str]] = {
    "host_role": "local",
    "credentials_mode": "keychain",
}


def variable_of(key: str) -> str:
    return f"MCC_{key.upper()}"


@dataclass(frozen=True)
class Setting:
    key: str
    value: str | None
    source: str  # "option", "env", "file" or "default"

    @property
    def variable(self) -> str:
        return variable_of(self.key)


def resolve_settings(
    options: Mapping[str, str],
    env: Mapping[str, str],
    file: Mapping[str, str],
    defaults: Mapping[str, str],
) -> dict[str, Setting]:
    """The first non-empty value wins: option, variable, file and default."""
    layers = (
        ("option", options),
        ("env", {key: env.get(variable_of(key), "") for key in KEYS}),
        ("file", file),
        ("default", defaults),
    )
    settings = {}
    for key in KEYS:
        found = next(
            ((values[key], source) for source, values in layers if values.get(key)),
            (None, "default"),
        )
        settings[key] = Setting(key, *found)
    return settings


def invalid_setting(settings: Mapping[str, Setting]) -> tuple[Setting, str] | None:
    """The first setting with a value that means nothing, and what it should be."""
    for setting in settings.values():
        # Bytes of the environment or the command line that are not UTF-8 arrive as
        # surrogates: no file name or document can hold them as text.
        if setting.value is not None and not _is_text(setting.value):
            return setting, "un texto en UTF-8"
    for key, choices in CHOICES.items():
        if settings[key].value not in choices:
            return settings[key], " o ".join(choices)
    host = settings[HOST_ID]
    if host.value is not None and not HOST_ID_SHAPE.fullmatch(host.value):
        return host, "letras, números, «.», «_» o «-», hasta 64 caracteres"
    return None


def _is_text(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def secret_variables(env: Mapping[str, str]) -> list[str]:
    """Only the names: a value never leaves the environment (INV-2)."""
    return sorted(name for name in env if name.startswith(SECRET_PREFIX))


def default_folders(
    system: str, home: PurePosixPath, env: Mapping[str, str], temp: PurePosixPath
) -> dict[str, str]:
    """The folders of the system for an application, as `platform.system()` names it."""

    def base(variable: str, fallback: str) -> PurePosixPath:
        # The XDG specification ignores relative values.
        given = PurePosixPath(env.get(variable, ""))
        return given if given.is_absolute() else home / fallback

    if system == "Darwin":
        state = home / "Library/Application Support"
        cache = home / "Library/Caches"
    else:
        state = base("XDG_STATE_HOME", ".local/state")
        cache = base("XDG_CACHE_HOME", ".cache")
    folders = (state, cache, temp)
    return {key: str(folder / APPLICATION) for key, folder in zip(WORK_DIRS, folders, strict=True)}
