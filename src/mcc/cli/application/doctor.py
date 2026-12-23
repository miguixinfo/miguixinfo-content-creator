"""Run the health checks of one profile and report all of them at once (E01-REQ-12)."""

from collections.abc import Sequence

from mcc.shared.api import (
    TOOL_MISSING,
    USAGE_ERROR,
    CommandError,
    CommandResult,
    HealthCheck,
    Probe,
)

DEFAULT_PROFILE = "core"
MARKS = {"ok": "OK", "missing": "FALTA", "warning": "AVISO"}


def run_doctor(checks: Sequence[HealthCheck], profile: str, system: str) -> CommandResult:
    selected = [check for check in checks if check.profile == profile]
    if not selected:
        known = ", ".join(sorted({check.profile for check in checks}))
        raise CommandError(
            USAGE_ERROR,
            f"No existe el perfil «{profile}».",
            f"Perfiles disponibles: {known}.",
            details={"reason": f"perfil desconocido: {profile}"},
        )
    report = [_report(check, system) for check in selected]
    data = {"profile": profile, "checks": report}
    text = _text(profile, report)
    missing = [entry for entry in report if entry["status"] == "missing"]
    if missing:
        names = [str(entry["name"]) for entry in missing]
        orders = "; ".join(f"`{entry['install']}`" for entry in missing)
        raise CommandError(
            TOOL_MISSING,
            f"Faltan herramientas obligatorias: {', '.join(names)}.",
            f"Instala lo que falta con {orders} y repite `mcc doctor`.",
            details={"missing": names},
            data=data,
            text=text,
        )
    return CommandResult(data=data, text=text)


def _report(check: HealthCheck, system: str) -> dict[str, object]:
    try:
        probe = check.probe()
    except Exception as error:  # one broken check must not hide the others
        probe = Probe(False, f"la comprobación ha fallado: {type(error).__name__}: {error}")
    status = "ok" if probe.ok else "missing" if check.required else "warning"
    return {
        "name": check.name,
        "status": status,
        "required": check.required,
        "detail": probe.detail,
        "install": None if probe.ok else check.install.for_system(system),
    }


def _text(profile: str, report: Sequence[dict[str, object]]) -> str:
    lines = [f"Perfil {profile}:"]
    for entry in report:
        line = f"  {MARKS[str(entry['status'])]:<6}{entry['name']}: {entry['detail']}"
        if entry["install"]:
            line += f" -> {entry['install']}"
        lines.append(line)
    return "\n".join(lines)
