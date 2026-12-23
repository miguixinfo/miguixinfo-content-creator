---
id: 4
type: story
title: "Los errores y esquemas de la CLI son un contrato versionado"
parent: epic-repo-foundation
covers: ["E01-REQ-04"]
okrs: ["OKR-5"]
invariants: ["INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3]
refined: true
hitl: false
risk: low
---

# Los errores y esquemas de la CLI son un contrato versionado

## Description

La CLI la usan un agente, unas tareas programadas y, más adelante, un panel en TypeScript. Todos deben leer los mismos
campos y códigos sin mirar el código Python.

- **Los esquemas salen del código.** `mcc schema export` los genera en `schemas/` y se guardan en git.
- **La CI vigila.** El trabajo `contracts` los regenera y falla si hay diferencias.
- **Los errores son estables.** Un catálogo asocia cada código de error a su código de salida. El mensaje puede cambiar; el
  código, no.

Con esto las épicas siguientes añaden su esquema con el mismo mecanismo.

## Requirements

- **E01-REQ-04 (OKR-5) — Check único:** CUANDO se abre o actualiza una PR, la CI debe publicar un único resultado `gate` que
  agrupe estilo, tipos, tests, cobertura, arquitectura y guardas.
- **E01-REQ-04.11 — Generar:** CUANDO se ejecuta `mcc schema export`, `mcc` debe escribir en `schemas/` el esquema del sobre y
  el catálogo de errores.
- **E01-REQ-04.12 — Repetir:** CUANDO los archivos ya están al día, `mcc schema export` debe responder con
  `data.changed: false`.
- **E01-REQ-04.13 — Contrato desactualizado:** SI los archivos de `schemas/` difieren de los generados, ENTONCES el trabajo
  `contracts` debe fallar.
- **E01-REQ-04.14 — Error sin catalogar:** SI el código usa un error que no está en el catálogo, ENTONCES un test debe fallar
  y nombrarlo.
- **INV-11.6 — Código de salida:** Cada error del catálogo debe tener un único código de salida entre 1 y 9, con el
  significado de la tabla del contrato.
- **INV-11.7 — Éxito y salida:** `mcc` debe devolver `ok: true` si y solo si el código de salida es 0.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- Must not change: los nombres de campo del sobre que fija el contrato.
- Fuera de alcance: esquemas de proyecto, cuenta y vídeo (E02); `mcc skills lint` (historia 9) y
  `mcc integrations validate` (E09), que se sumarán al trabajo `contracts`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-04.11 | `mcc schema export` en una carpeta vacía | Dos archivos válidos | Test de CLI |
| E01-REQ-04.12 | Segunda ejecución | `data.changed: false`, mismos bytes | Test de CLI |
| E01-REQ-04.13 | Campo añadido al sobre sin regenerar | El objetivo de `make` de contratos falla | Test con una copia modificada |
| E01-REQ-04.14 | Error de prueba sin catalogar | El test falla y lo nombra | Test negativo |
| INV-11.6 | Catálogo completo | Códigos entre 1 y 9, sin repetir el nombre | Test unitario |
| INV-11.7 | Salidas de éxito y de error de la CLI | Validan contra el esquema y cumplen la regla | Test que valida cada salida |

Verify: Cambiar un campo del sobre sin regenerar `schemas/` hace fallar el trabajo `contracts`.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-8--esquemas-generados-desde-el-código-y-versionados (AD-8)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-3--contrato-de-la-cli (AD-3)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sobre-de-la-cli-e01 y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#códigos-de-salida-e01
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#índice-de-contratos (rutas canónicas)

## Notes

- Assumption: `mcc schema export` escribe en `schemas/` del repositorio y admite otra carpeta de destino para los tests. No
  usa el almacén, así que no exige `MCC_CONTENT_ROOT`.
- Assumption: el dominio usa dataclasses y los modelos pydantic viven en `adapters/outbound`, como fija AD-8.
- Ficheros que crea: `schemas/cli-envelope.schema.json`, `schemas/error-codes.json` y los modelos del sobre en
  `src/mcc/shared/adapters/outbound/`. Cambia `src/mcc/cli/`, `Makefile`, `factory.yml` y `.github/workflows/ci.yml`
  (trabajo `contracts`, añadido a `gate`).
- Dependencias que justifica: pydantic; en desarrollo, un validador de JSON Schema.
- Definición de hecho: `make check` y `gate` en verde.
