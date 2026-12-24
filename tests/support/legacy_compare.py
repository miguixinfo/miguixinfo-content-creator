"""Reference for E03-REQ-08.1: the two pure functions of the legacy `cerebro.py comparar`.

Copied logic (no data): `valor_dia7` as is, and the computation of `comparar`, which returns
the figures it printed instead of printing them.
"""

import statistics
from collections.abc import Sequence
from typing import Any


def valor_dia7(video: dict[str, Any], metrica: str) -> Any:
    validas = [m for m in video["mediciones"] if 5 <= m["dia"] <= 10 and m.get(metrica) is not None]
    return min(validas, key=lambda m: abs(m["dia"] - 7))[metrica] if validas else None


def comparar(
    videos: Sequence[dict[str, Any]], campo: str, metrica: str, red: str, tipo: str
) -> tuple[list[tuple[str, float, int, float, float]], int]:
    grupos: dict[str, list[Any]] = {}
    sin_medir = 0
    for v in videos:
        if v["red"] != red or v["tipo"] != tipo:
            continue
        x = valor_dia7(v, metrica)
        if x is None:
            sin_medir += 1
        else:
            grupos.setdefault(str(v.get(campo) or "(sin anotar)"), []).append(x)
    orden = sorted(grupos.items(), key=lambda g: -statistics.median(g[1]))
    return [(n, statistics.median(xs), len(xs), min(xs), max(xs)) for n, xs in orden], sin_medir
