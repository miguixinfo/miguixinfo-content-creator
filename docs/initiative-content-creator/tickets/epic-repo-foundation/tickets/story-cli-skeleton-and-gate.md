---
id: 1
type: story
title: "`mcc` arranca y un único `gate` comprueba cada PR"
parent: epic-repo-foundation
covers: ["E01-REQ-04", "E01-REQ-05"]
okrs: ["OKR-5"]
invariants: ["INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: true
hitl: false
risk: medium
---

# `mcc` arranca y un único `gate` comprueba cada PR

## Description

Primera historia del repositorio: hoy solo hay documentación, BMAD, `README.md` y `.gitignore`. Al integrarla existe un
paquete Python instalable y una CI que decide si una PR se puede integrar.

- **La orden `mcc`.** Es la única puerta del sistema (AD-1). Aquí solo sabe decir su versión, pero ya responde con el
  sobre JSON que usarán todas las órdenes (AD-3).
- **`make check`.** Una sola orden ejecuta en local lo mismo que la CI: formato, reglas, tipos y tests con cobertura.
- **`gate`.** Un único resultado agrupa los trabajos de la CI. Falla si alguno falla, se cancela o no se ejecuta.

Las reglas de arquitectura, los esquemas y las guardas de medios llegan en las historias 3, 4 y 5, y se suman al mismo
`gate`.

## Requirements

- **E01-REQ-04 (OKR-5) — Check único:** CUANDO se abre o actualiza una PR, la CI debe publicar un único resultado `gate` que
  agrupe estilo, tipos, tests, cobertura, arquitectura y guardas.
- **E01-REQ-04.1 — Alcance de esta historia:** CUANDO se abre o actualiza una PR, el trabajo `python` debe comprobar
  estilo, tipos, tests y cobertura mínima del 80 %.
- **E01-REQ-04.2 — Misma orden en local:** `make check` debe ejecutar las mismas comprobaciones que el trabajo `python`.
- **E01-REQ-04.3 — Código propio:** Las comprobaciones deben limitarse a `src/`, `tests/` y `scripts/`, sin analizar
  `_bmad/` ni `.agents/`.
- **E01-REQ-05 — Fallo cerrado:** SI una comprobación obligatoria falla, se cancela o no se ejecuta, ENTONCES `gate`
  debe fallar.
- **E01-REQ-05.1 — Trabajo sin declarar:** SI `ci.yml` contiene un trabajo que no figura en `gate`, ENTONCES un test debe
  fallar y nombrarlo.
- **INV-11.1 — Versión:** CUANDO se ejecuta `mcc --version`, `mcc` debe escribir en stdout un único documento JSON con el
  sobre estándar y la versión instalada en `data.version` y en `meta.version`.
- **INV-11.2 — Texto para personas:** DONDE se usa `--human`, `mcc` debe escribir texto en stdout en lugar del sobre.
- **INV-11.3 — Uso incorrecto:** SI la orden no existe o le falta un argumento, ENTONCES `mcc` debe salir con código 2 y un
  sobre con `ok: false`.
- **INV-11.4 — Error interno:** SI se produce un error no previsto, ENTONCES `mcc` debe salir con código 1 y un sobre con
  `ok: false`, sin traza en stdout.
- **INV-11.5 — Registros aparte:** `mcc` debe escribir los registros solo en stderr, en NDJSON y con el `request_id` del
  sobre.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- Must not change: `docs/`, `_bmad/`, `.agents/` y `.claude/skills/`.
- Fuera de alcance: `import-linter` y cobertura por ramas (historia 3), `schemas/` (historia 4), `media-guard` y
  `security` (historia 5), hooks (historia 6), `pr-policy` y versiones (historia 7), `doctor` (historia 8).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| INV-11.1 | `mcc --version` | Un documento JSON, `ok: true`, código 0 | Test de CLI que lanza el proceso |
| INV-11.2 | `mcc --version --human` | Texto, sin JSON | Test de CLI |
| INV-11.3 | `mcc no-existe` | Sobre con `ok: false`, código 2 | Test de CLI negativo |
| INV-11.4 | Orden de prueba que lanza una excepción | Código 1, sin traza en stdout | Test de CLI negativo |
| INV-11.5 | Orden de prueba que registra un aviso | Una línea NDJSON en stderr con el mismo `request_id` | Test de CLI |
| E01-REQ-04.1, 04.2 | `make check` en un clon limpio | Código 0 | Ejecución local y trabajo `python` |
| E01-REQ-04.3 | Archivo mal formateado en `_bmad/` | `make check` no lo menciona | Comprobación de la configuración |
| E01-REQ-05 | Resultados `failure`, `cancelled` y `skipped` | El programa de `gate` sale con código distinto de 0 | Test unitario por cada resultado |
| E01-REQ-05.1 | `ci.yml` de prueba con un trabajo sin declarar | El test falla y lo nombra | Test sobre el YAML |

Verify: En un clon limpio, `uv sync --locked`, `uv run mcc --version` y `make check` terminan con código 0, y la PR muestra `gate` en verde.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-3--contrato-de-la-cli (AD-3) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-1--una-sola-puerta-la-cli-mcc-adopted (AD-1)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#módulos-del-núcleo y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#regla-de-dependencias (forma de cada módulo)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (trabajos de `ci.yml` y fallo cerrado)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pila (versiones observadas)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sobre-de-la-cli-e01 y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#códigos-de-salida-e01

## Notes

- Decision: 2026-12-23. La lógica de `gate` vive en un programa con tests y no en una expresión del flujo: el `gate` de la
  factory acepta trabajos omitidos y este no.
- Assumption: los códigos de error se llaman `USAGE_ERROR` (2) e `INTERNAL_ERROR` (1). La arquitectura fija el número, no
  el nombre. La historia 4 los pasa al catálogo.
- Assumption: el mensaje de error interno va a stderr con su traza, porque sin ella el fallo no se puede investigar.
- Ficheros que crea: `pyproject.toml` (`requires-python >=3.13`, orden `mcc`), `uv.lock`, `Makefile`,
  `src/mcc/__init__.py`, `src/mcc/shared/` y `src/mcc/cli/` con la forma estándar (`domain/`, `application/`,
  `adapters/inbound/`, `adapters/outbound/`, `api.py`, `wiring.py`), `tests/unit/`, `tests/integration/`,
  `scripts/check_gate.py` y `.github/workflows/ci.yml` con los trabajos `python` y `gate`. Cambia `README.md` con los
  pasos de instalación.
- Dependencias que justifica: Typer; en desarrollo, ruff, mypy, pytest y pytest-cov. Comprobar versión y licencia.
- Definición de hecho: `uv sync --locked`, `make check` y `gate` en verde, con su salida pegada en la PR.
