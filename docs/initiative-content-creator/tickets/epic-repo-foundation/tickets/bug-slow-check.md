---
id: 10
type: bug
title: "`make check` tarda más de diez minutos"
parent: epic-repo-foundation
covers: []
invariants: []
context:
  - docs/constitution.md
after: []
refined: true
hitl: false
risk: low
severity: P2
---

# `make check` tarda más de diez minutos

## Description

`make check` ejecuta los tests uno tras otro y muchos lanzan procesos `mcc` medidos con cobertura. En una máquina de
4 núcleos, solo el paso de `pytest --cov` tarda 12 min 30 s con 1952 tests, y frena cada push y cada PR. Los mismos
tests, con la misma medición y los mismos umbrales, deben terminar en mucho menos tiempo.

## Requirements

- **BUG-01 — En paralelo:** CUANDO se ejecuta `make check`, `pytest` debe repartir los tests entre los núcleos de la
  máquina.
- **BUG-02 — Los mismos tests:** `make check` debe ejecutar la suite entera, sin tests quitados, saltados ni debilitados.
- **BUG-03 — La misma cobertura:** la cobertura debe medir `src` y `scripts`, incluidos los subprocesos, y
  `scripts/check_coverage.py` debe comprobarla con los mismos umbrales.
- **BUG-04 — Sin fallos intermitentes:** CUANDO la suite se ejecuta tres veces seguidas en paralelo, no debe fallar
  ningún test.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| BUG-01 | Máquina de 4 núcleos | El paso de `pytest` baja a menos de la mitad | `time` antes y después |
| BUG-02 | Suite entera | El mismo número de tests pasados | Resumen de `pytest` |
| BUG-03 | Informe JSON antes y después | Total dentro de ±0,3 puntos | Comparar `totals` de los dos informes |
| BUG-04 | Tres ejecuciones | Tres en verde | Ejecución manual |

## Notes

- Se usa `pytest-xdist` (dependencia de desarrollo) con `-n auto --dist worksteal`, solo en `make check`. `uv run
  pytest` sigue siendo en serie, para depurar.
- `pytest-cov` une los datos de los trabajadores, y `patch = ["subprocess"]` sigue midiendo los procesos `mcc`.
- El flujo semanal de macOS llama a `pytest` sin `make` y queda como estaba: `.github/workflows/` es ruta protegida.
