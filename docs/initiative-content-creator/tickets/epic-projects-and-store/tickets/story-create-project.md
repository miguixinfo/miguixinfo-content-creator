---
id: 3
type: story
title: "Un proyecto nuevo se crea con una orden"
parent: epic-projects-and-store
covers: ["E02-REQ-01", "E02-REQ-07", "E02-REQ-09"]
okrs: ["OKR-2", "OKR-4"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 2]
refined: true
hitl: false
risk: medium
---

# Un proyecto nuevo se crea con una orden

## Description

Un proyecto es la unidad de trabajo del sistema: una cuenta, un viaje o una serie. Dar de alta otro debe ser una orden, no
un cambio de código (OKR-2).

- **Crear y consultar.** `mcc project create`, `list`, `show` y `validate`. La primera vez se crea también `store.json`, que
  identifica el almacén.
- **Escribir sin romper.** Un manifiesto se escribe entero en un temporal, se valida y sustituye al anterior. Si el proceso
  muere, queda el anterior.
- **Señalar sin tocar.** Un manifiesto que no cumple su esquema se señala por archivo y campo, y se deja como está.

El mecanismo de escritura (`ManifestStore`) lo usarán todos los manifiestos siguientes.

## Requirements

- **E02-REQ-01 (OKR-2, OKR-4) — Crear proyecto:** CUANDO se pide un proyecto nuevo, `mcc` debe crear su carpeta y una configuración
  válida en el almacén.
- **E02-REQ-01.1 — Tipo de proyecto:** CUANDO se crea un proyecto `footage`, `mcc` debe guardarlo con `location: local_only`.
- **E02-REQ-01.2 — Repetir:** CUANDO se repite la misma orden de creación, `mcc` debe responder con `data.changed: false`.
- **E02-REQ-01.3 — Nombre ocupado:** SI ya existe un proyecto con ese identificador y otros datos, ENTONCES `mcc` debe salir
  con código 5 sin cambiarlo.
- **E02-REQ-01.4 — Identificador no válido:** SI el identificador no está en `kebab-case`, ENTONCES `mcc` debe salir con
  código 3 y explicar el formato.
- **E02-REQ-01.5 — Ensayo:** DONDE se usa `--dry-run`, `mcc` debe mostrar lo que crearía sin escribir.
- **E02-REQ-07 — Escritura completa:** SI una escritura se interrumpe, ENTONCES `mcc` debe conservar íntegro el
  manifiesto anterior.
- **E02-REQ-09 — Manifiesto no válido:** SI un manifiesto no cumple su esquema, ENTONCES `mcc` debe señalar el archivo
  y el campo sin modificarlo.
- **E02-REQ-09.1 — Versión posterior:** SI un manifiesto tiene una versión de esquema más nueva que la conocida, ENTONCES
  `mcc` debe rechazarlo con `SCHEMA_TOO_NEW`.
- **E02-REQ-09.2 — Campos desconocidos:** CUANDO `mcc` reescribe un manifiesto, debe conservar los campos que no conoce.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.
- **INV-13.1 — Ruta fuera del proyecto:** SI una escritura apunta fuera de la carpeta del proyecto indicado, ENTONCES
  `ManifestStore` debe rechazarla.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la guarda del almacén de la historia 2 se ejecuta antes que cualquier escritura.
- Fuera de alcance: pausa, archivo, historial y conflicto de escritura (historia 4); cuentas, autorizaciones y topes
  (historia 5); vídeos (historia 6); índice (historia 8). `project list` lee las carpetas.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-01 | Crear dos proyectos en un almacén vacío | `store.json`, dos carpetas y dos `project.yaml` válidos | Test de CLI |
| E02-REQ-01.1 | `kind: footage` y `kind: generated` | `local_only` y `any` | Test de CLI |
| E02-REQ-01.2, 01.3 | Repetir igual y con otro nicho | `changed: false`; código 5 sin cambios | Test de CLI |
| E02-REQ-01.4 | `Mi Proyecto` | Código 3 con el formato | Test de CLI |
| E02-REQ-01.5 | `--dry-run` | Carpeta sin cambios | Test de CLI |
| E02-REQ-07 | Proceso cortado antes de sustituir el archivo | Manifiesto anterior legible y con la misma huella | Test que mata el proceso |
| E02-REQ-09 | Campo con un valor no válido | Código 3, archivo y campo; huella sin cambios | Test de CLI |
| E02-REQ-09.1 | `schema_version` mayor | `SCHEMA_TOO_NEW` | Test de CLI |
| E02-REQ-09.2 | Campo añadido a mano | Sigue tras reescribir | Test de integración |
| INV-13, INV-13.1 | Rutas con `..`, absolutas y con enlace al exterior | Rechazo sin escribir | Test unitario por caso |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Crear dos proyectos y listarlos los devuelve a los dos; romper un campo a mano hace que `mcc project validate` nombre el archivo y el campo.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-7--escrituras-atómicas-con-revisión-sin-bloqueos-entre-máquinas (AD-7)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-29--cada-orden-actúa-sobre-un-proyecto (AD-29) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-8--esquemas-generados-desde-el-código-y-versionados (AD-8)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#almacén-de-contenido (carpetas)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-20--el-material-real-se-queda-en-el-mac-y-no-se-toca (AD-20, `local_only`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`store.json` y `project.yaml`)

## Notes

- Assumption: `store.json` se crea al crear el primer proyecto. El contrato no nombra una orden para iniciarlo.
- Assumption: el nombre ocupado usa el código `ALREADY_EXISTS`.
- Assumption: un temporal abandonado por un corte no cuenta como manifiesto, y la siguiente escritura lo puede sustituir.
- El resultado de SP-13 (historia 1) manda sobre la forma de escribir. Si cambió AD-7, leer antes `docs/decisions.md`.
- `authorizations` y `budgets` nacen vacíos: un proyecto nuevo no publica ni gasta.
- Ficheros que crea: `schemas/store.schema.json`, `schemas/project.schema.json`, y casos de uso, puertos y adaptadores en
  `src/mcc/workspace/`. Cambia `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
