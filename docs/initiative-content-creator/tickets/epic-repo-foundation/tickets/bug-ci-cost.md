---
id: 11
type: bug
title: "Cada fusión repite todos los controles en main y agota los minutos de GitHub"
parent: epic-repo-foundation
covers: []
invariants: []
context:
  - docs/constitution.md
after: []
refined: true
hitl: true
risk: low
severity: P2
---

# Cada fusión repite todos los controles en main y agota los minutos de GitHub

## Description

En diciembre de 2026 el flujo `ci` se ejecutó 231 veces en seis días, 134 de ellas por la subida a `main` que hace cada
fusión. El trabajo `python` tarda de 35 a 50 minutos por ejecución. El 2026-12-28 GitHub dejó de arrancar trabajos por el
límite de gasto de la cuenta. La ejecución en `main` repite lo que la PR ya pasó: la PO trae `main` a la rama antes de la
última subida, así que el árbol que se fusiona es el que se comprobó.

## Requirements

- **BUG-01 — Sin repetir en main:** CUANDO se fusiona una PR, el flujo `ci` no debe ejecutarse otra vez en `main`.
- **BUG-02 — Ningún control debilitado:** `gate` debe seguir fallando si un trabajo necesario falla, se cancela o no se
  ejecuta. Solo perdona un trabajo saltado en los casos de BUG-06.
- **BUG-03 — A mano:** CUANDO Miguel o la PO lo piden, el flujo `ci` debe poder ejecutarse entero en cualquier rama. Esa
  ejecución no informa el check `gate`, porque no revisa la PR: no puede tapar su resultado.
- **BUG-04 — Cada parte cuando cambia:** el trabajo `changes` debe declarar innecesarios `python`, `studio` y
  `contracts` solo si la PR no toca lo suyo, según las reglas de `scripts/ci_changes.py`. `media-guard`, `security` y
  `pr-policy` se ejecutan siempre.
- **BUG-05 — Ante la duda, todo:** una ruta que ninguna regla conoce, un commit que no es una fusión de dos padres,
  un error de git, una lista vacía, una base que no es exactamente `main` o un evento que no es de PR ejecutan todos
  los trabajos. Los checks son por commit: un `gate` barato contra otra rama valdría después contra `main`.
- **BUG-06 — `gate` cerrado:** un trabajo saltado solo vale si es `python`, `studio`, `contracts` o `docs`, `changes`
  terminó en `success` y su salida es exactamente `"false"`. `python` y `docs` no pueden saltarse a la vez.
- **BUG-07 — La documentación se sigue comprobando:** una PR que solo cambia `docs/**/*.md`, `docs/**/*.toml`,
  `README.md`, `AGENTS.md` o `CLAUDE.md` ejecuta en `docs` los tests que leen esos archivos y `make contracts`.
- **BUG-08 — Lo que se fusiona:** `changes` compara el commit de fusión de prueba de la PR con su primer padre, la
  base, y no `base.sha...head`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| BUG-01 | Disparadores de `ci.yml` | No hay `push` ni `schedule` | Test unitario |
| BUG-02 | Fallo o cancelación de cualquier trabajo | `gate` falla | Tests de `check_gate` |
| BUG-03 | `ci` lanzado a mano | Se ejecuta todo; el check se llama `gate-manual` | Tests unitarios |
| BUG-04 | Una ruta de cada regla | Las salidas de su regla | Tabla en `test_ci_changes.py` |
| BUG-05 | Ruta nueva, commit sin dos padres, error de git, sin cambios, otra base, otro evento | Todas las salidas `true` | Tests unitarios |
| BUG-06 | `skipped` con salida distinta de `"false"`, `changes` no `success`, guarda saltada | `gate` falla | Tests de `check_gate` |
| BUG-07 | PR solo de documentación; test nuevo que lee `docs/` | `docs` ejecuta sus tests; el test sin añadir falla | Tests unitarios |
| BUG-08 | La rama trae `main` y al resolver pierde código | `python` es `true` | Test con un repositorio git |

## Notes

- `.github/workflows/` y `factory.yml` son rutas protegidas y esto cambia una regla: la PR la fusiona Miguel, que es
  quien aprueba los cambios de `factory.yml`. Añade a `protected_paths` los dos programas que deciden,
  `scripts/ci_changes.py` y `scripts/check_gate.py`.
- **Pendiente de aprobación expresa de Miguel.** La constitución dice: «Ningún gate se desactiva, se salta ni se marca
  como opcional para conseguir verde». Este cambio no la contradice: un trabajo se salta porque la PR no toca lo que
  comprueba, no para lograr verde; `gate` sigue fallando ante cualquier fallo y los guardas nunca se saltan. No se toca
  `docs/constitution.md`; si Miguel quiere que lo diga, se aclara allí en otra PR.
- **Pendiente:** validar `tickets.toml` en la CI.
- **Pendiente:** el test que vigila quién lee `docs/` es una búsqueda de texto; no ve una ruta construida de otra forma.
- El flujo `release` sigue ejecutándose en `main`; dura segundos.
- Lo que se pierde: si dos PR que no chocan en git se rompen entre sí, ya no lo avisa `main` al momento. Lo cubren
  traer `main` a la rama antes de la última subida y la ejecución a mano antes de cada versión.
- **Pendiente: editar el texto de una PR sigue repitiendo todo.** Los checks son por commit: si al editar se saltaran
  `python`, `studio` y `contracts`, un `gate` en verde taparía un fallo anterior del mismo commit. Consultar por la API
  los checks anteriores no da una garantía demostrable (ejecuciones en curso o canceladas por `concurrency`, saltos
  anteriores legítimos o no, cambios de rama base que también son `edited`), así que no se ha hecho.
- Fuera de este cambio: subir cada PR una sola vez, después de la revisión; el flujo semanal de macOS; y acelerar los
  tests.
