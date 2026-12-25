"""Load the configuration, open the store and report both (INV-11.8, E02-REQ-04)."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Protocol

from mcc.shared.api import (
    CONFIG_INVALID,
    CommandError,
    CommandResult,
    InstallHint,
    Probe,
)
from mcc.workspace.application.guard import (
    FolderInspector,
    check_store,
    check_work_dirs,
    work_dir_not_usable,
)
from mcc.workspace.domain.config import (
    CONTENT_ROOT,
    FIXED_DEFAULTS,
    HOST_ID,
    STATE_DIR,
    Setting,
    invalid_setting,
    resolve_settings,
    secret_variables,
)


class ConfigFile(Protocol):
    @property
    def path(self) -> str: ...

    def read(self) -> Mapping[str, str]:
        """The known keys of the file; empty without one, `CONFIG_INVALID` if broken."""
        ...

    def volumes(self) -> Mapping[str, str]:
        """`[volumes]`: the folder of each volume of originals on this machine (AD-20)."""
        ...


class HostIdStore(Protocol):
    def get_or_create(self, state_dir: str) -> tuple[str, bool]:
        """The identifier of this machine and whether it has just been written."""
        ...

    def peek(self, state_dir: str) -> str | None:
        """The identifier if it is there; writes nothing."""
        ...


@dataclass(frozen=True)
class Workspace:
    env: Mapping[str, str]
    file: ConfigFile
    folder_defaults: Mapping[str, str]
    inspector: FolderInspector
    host_ids: HostIdStore

    def settings(self, options: Mapping[str, str]) -> dict[str, Setting]:
        defaults = {**FIXED_DEFAULTS, **self.folder_defaults}
        settings = resolve_settings(options, self.env, self.file.read(), defaults)
        if invalid := invalid_setting(settings):
            setting, expected = invalid
            details = {"variable": setting.variable, "source": setting.source}
            if setting.source == "file":
                details["path"] = self.file.path
            raise CommandError(
                CONFIG_INVALID,
                f"El valor de `{setting.key}` no es válido: debe ser {expected}.",
                f"Corrige el valor indicado por origen «{setting.source}».",
                details=details,
            )
        return settings

    def check(self, settings: dict[str, Setting]) -> dict[str, Setting]:
        """Writes nothing. Returns the settings with each folder as it was checked.

        Those absolute, resolved paths are the only ones an order may use.
        """
        root = check_store(settings, self.inspector)
        folders = {CONTENT_ROOT: root, **check_work_dirs(settings, self.inspector)}
        checked = {key: replace(settings[key], value=path) for key, path in folders.items()}
        return {**settings, **checked}

    def open_store(self, settings: dict[str, Setting]) -> tuple[dict[str, Setting], bool]:
        """What every order that uses the store does first; only then may it write.

        Returns the checked settings with the host identified, and whether it was saved now.
        """
        checked = self.check(settings)
        if checked[HOST_ID].value is not None:
            return checked, False
        state = checked[STATE_DIR].value
        assert state is not None  # it has a default
        try:
            identifier, created = self.host_ids.get_or_create(state)
        except OSError as error:
            raise work_dir_not_usable(settings[STATE_DIR]) from error
        host = replace(checked[HOST_ID], value=identifier)
        return {**checked, HOST_ID: host}, created


def show_config(workspace: Workspace, options: Mapping[str, str]) -> CommandResult:
    settings = workspace.settings(options)
    secrets = secret_variables(workspace.env)
    try:
        settings, created = workspace.open_store(settings)
    except CommandError as error:
        # The values and their origins are what it takes to repair the configuration.
        report = _report(settings, secrets, changed=False)
        raise CommandError(
            error.code,
            error.message,
            error.hint,
            details=error.details,
            data=report.data,
            text=report.text,
        ) from error
    return _report(settings, secrets, changed=created)


def _report(settings: dict[str, Setting], secrets: list[str], changed: bool) -> CommandResult:
    data = {
        "settings": {
            key: {"value": s.value, "source": s.source, "variable": s.variable}
            for key, s in settings.items()
        },
        "secrets": [{"variable": name, "present": True} for name in secrets],
        "changed": changed,
    }
    lines = [
        f"{key}: {'sin valor' if s.value is None else s.value} ({s.source})"
        for key, s in settings.items()
    ]
    lines += [f"{name}: definida (no se muestra)" for name in secrets]
    return CommandResult(data=data, text="\n".join(lines))


@dataclass(frozen=True)
class StoreCheck:
    """The state of the store for `mcc doctor` (E02-REQ-04.4)."""

    workspace: Workspace
    install: InstallHint
    name: str = CONTENT_ROOT.replace("_", "-")
    profile: str = "core"
    # A machine that only develops has no store: it warns.
    required: bool = False

    def probe(self) -> Probe:
        try:
            settings = self.workspace.check(self.workspace.settings({}))
        except CommandError as error:
            return Probe(False, f"{error.code}: {error.message}")
        return Probe(True, f"almacén válido: {settings[CONTENT_ROOT].value}")
