"""Whether the engine and the pieces a script declares exist (E04-REQ-07.3).

A name is only ever looked up among the available ones, never turned into a path: a name
with `..`, a `/`, another case or a link simply is not one of them.
"""

from collections.abc import Sequence

from mcc.shared.domain.errors import COMPOSITION_INVALID, CommandError
from mcc.shared.domain.secrets import shown


def check_declaration(
    path: str,
    engine: object,
    pieces: object,
    engines: Sequence[str],
    available: Sequence[str],
    incompatible: Sequence[Sequence[str]] = (),
) -> None:
    """`engine` and `pieces` as written in the file; what is not a name or a list of names is
    left for the validation of the script."""
    unknown_engine = isinstance(engine, str) and engine not in engines
    names = [name for name in pieces if isinstance(name, str)] if isinstance(pieces, list) else []
    unknown = [name for name in names if name not in available]
    if not unknown_engine and not unknown:
        repeated = sorted({name for name in names if names.count(name) > 1})
        if not repeated:
            _check_together(path, names, incompatible, engines, available)
            return
        raise _error(path, f"declara dos veces la pieza {_listed(repeated)}", engines, available)
    wrong = []
    if unknown_engine:
        wrong.append(f"el motor {_listed([str(engine)])}")
    if unknown:
        wrong.append(f"la pieza {_listed(unknown)}")
    raise _error(path, f"declara {' y '.join(wrong)}, que no existe", engines, available)


def _check_together(
    path: str,
    names: Sequence[str],
    incompatible: Sequence[Sequence[str]],
    engines: Sequence[str],
    available: Sequence[str],
) -> None:
    """The pieces share one scope: some define the same names and the page would not run."""
    for group in incompatible:
        if set(group) <= set(names):
            listed = " y ".join(f"«{name}»" for name in group)
            raise _error(
                path, f"declara juntas {listed}, que no pueden ir juntas", engines, available
            )


def _listed(names: Sequence[str]) -> str:
    # Written by the agent: shortened, without control characters or anything secret.
    safe = ("".join(c if c.isprintable() else "?" for c in shown(name)[:64]) for name in names)
    return ", ".join(f"«{name}»" for name in safe)


def _error(
    path: str, reason: str, engines: Sequence[str], available: Sequence[str]
) -> CommandError:
    return CommandError(
        COMPOSITION_INVALID,
        f"No se puede montar la composición: «{path}» {reason}. Motores disponibles: "
        f"{', '.join(engines) or 'ninguno'}; piezas: {', '.join(available) or 'ninguna'}.",
        "Corrige `engine` y `pieces` en el guion.",
        details={"path": path, "engines": list(engines), "pieces": list(available)},
    )
