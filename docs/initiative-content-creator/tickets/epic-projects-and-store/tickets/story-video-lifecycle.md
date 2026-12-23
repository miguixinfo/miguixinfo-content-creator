---
id: 6
type: story
title: "Cada vídeo recorre sus estados sin saltarse ninguno"
parent: epic-projects-and-store
covers: ["E02-REQ-05", "E02-REQ-06", "E02-REQ-08"]
okrs: ["OKR-1", "OKR-4"]
invariants: ["INV-9", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [5]
refined: true
hitl: false
risk: medium
---

# Cada vídeo recorre sus estados sin saltarse ninguno

## Description

Un vídeo pasa por guion, producción, render, revisión y aprobación. Si alguien pudiera saltarse un paso, acabaría publicado
algo que nadie ha visto. `mcc` guarda el estado de cada vídeo y solo acepta los pasos del PRD.

- **Crear y consultar.** `mcc video create` y `show`. Cada vídeo tiene su carpeta y su manifiesto, `video.json`.
- **Mover.** `mcc video transition` y `archive` aplican la tabla de estados. Un paso no permitido se rechaza con los
  destinos posibles.
- **Condiciones.** Algunos pasos piden una prueba, como una hoja de fotogramas revisada. Mientras la épica que la aporta no
  exista, el paso se rechaza.

Los datos del guion se guardan con su fuente y su fecha, o no se guardan.

## Requirements

- **E02-REQ-05 — Transición prohibida:** SI se pide un cambio de estado no permitido, ENTONCES `mcc` debe
  rechazarlo e indicar los estados posibles.
- **E02-REQ-05.2 — Respuesta:** CUANDO rechaza un cambio de estado, `mcc` debe salir con código 5, `INVALID_TRANSITION` y la
  lista de destinos posibles.
- **E02-REQ-05.3 — Material real:** DONDE el vídeo es `footage`, `mcc` debe permitir el paso de `idea` a `production` sin
  guion.
- **E02-REQ-05.4 — Falta la prueba:** SI un paso permitido exige una prueba que no consta, ENTONCES `mcc` debe salir con
  código 3 y decir qué falta.
- **E02-REQ-05.5 — Aprobación aparte:** SI se pide llegar a `approved` o `rejected` con `mcc video transition`, ENTONCES
  `mcc` debe remitir a la orden de aprobación.
- **E02-REQ-06 (OKR-1) — Historial:** CUANDO cambia un estado, `mcc` debe añadir al historial la fecha, el autor y el estado
  anterior.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **E02-REQ-08 — Conflicto de escritura:** SI el manifiesto cambió desde que se leyó, ENTONCES `mcc` debe rechazar la
  escritura con un error de conflicto.
- **E02-REQ-08.3 — Revisión:** CUANDO `mcc` escribe `video.json`, debe aumentar `revision` en uno.
- **E02-REQ-08.4 — Revisión vieja:** SI la revisión en disco no es la leída, ENTONCES `mcc` debe salir con código 5 y
  `REVISION_CONFLICT`.
- **INV-13.2 — Dueño único:** SI el identificador de un vídeo no pertenece al proyecto indicado, ENTONCES `mcc` debe salir con
  código 4.

## Invariants & Boundaries

Binding invariants:

- `INV-9` — Datos con fuente y fecha
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: los estados y pasos del PRD. Un cambio en la tabla es una PR de especificación.
- Fuera de alcance: aprobar y rechazar (historia 7), listar y filtrar (historia 8), validar guiones (E04), exigir una señal o
  un aprendizaje citado (E08) y los estados de una publicación (E05).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-05, 05.2 | Todas las parejas de estados, para `generated` y `footage` | Solo pasan las de la tabla | Test que recorre la matriz completa |
| E02-REQ-05.3 | `footage` y `generated` de `idea` a `production` | Permitido y rechazado | Test de CLI |
| E02-REQ-05.4 | `idea` a `script` sin hipótesis; `production` a `render` sin hoja revisada | Código 3 con lo que falta | Test de CLI |
| E02-REQ-05.5 | `review` a `approved` con `transition` | Rechazo que nombra la orden correcta | Test de CLI |
| E02-REQ-06 | Tres pasos seguidos | Tres eventos con fecha, autor y estado anterior | Test de CLI |
| INV-9 | Dato sin URL y dato sin fecha | Código 3 con el campo; `video.json` sin cambios | Test de CLI |
| E02-REQ-08.3, 08.4 | Dos escrituras desde la misma revisión | Una entra; la otra, código 5 | Test de integración |
| INV-13, INV-13.2 | Vídeo de A con `--project B` | Código 4, sin cambios | Test de CLI |

Verify: Pedir `idea` a `approved` sale con código 5 y lista los destinos permitidos; `video.json` no cambia.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados (tabla de vídeo y condiciones)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-9--dos-máquinas-de-estados-y-la-aprobación-va-ligada-a-una-huella (AD-9)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (identificadores, carpetas y fechas)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`video.json`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#nombres-compartidos-y-fronteras (diagrama de estados)

## Notes

- Decision: 2026-12-23. Un paso cuya prueba aún no se puede comprobar se rechaza. Es la opción segura y no bloquea E02: nada
  se publica todavía.
- Assumption: la condición de cada paso es un puerto que la épica dueña conecta: guion válido, hoja revisada y control de
  calidad en E04; `edl.json` válido en E07.
- Assumption: la falta de prueba usa el código `EVIDENCE_MISSING`.
- Assumption: `mcc video create` recibe la fecha de la carpeta o usa la del día en Europe/Madrid. Dos vídeos con igual fecha y
  nombre corto son el mismo vídeo.
- E02-REQ-08 nace en la historia 4 con huella; aquí se aplica a los manifiestos con `revision`.
- Ficheros que crea: `schemas/video.schema.json` y la máquina de estados y casos de uso de vídeo en `src/mcc/workspace/`.
  Cambia `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
