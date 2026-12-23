---
id: 4
type: story
title: "El estado de un proyecto cambia sin perder datos"
parent: epic-projects-and-store
covers: ["E02-REQ-05", "E02-REQ-06", "E02-REQ-08", "E02-REQ-12"]
okrs: ["OKR-1"]
invariants: ["INV-8", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3]
refined: true
hitl: false
risk: medium
---

# El estado de un proyecto cambia sin perder datos

## Description

Miguel tiene que poder parar un proyecto en cualquier momento, y saber después qué pasó. Además, el agente de la nube, el
del Mac y el panel pueden cambiar el mismo proyecto a la vez.

- **Estados del proyecto.** `mcc project pause`, `resume` y `archive`. Archivar no borra nada.
- **Historial.** Cada cambio de estado añade una línea con la fecha, el autor y el estado anterior. Cada máquina escribe en
  su propio archivo.
- **Conflictos.** Si el archivo cambió desde que se leyó, la escritura se rechaza y quien la pidió decide.

El historial y la detección de conflictos sirven después para vídeos y publicaciones.

## Requirements

- **E02-REQ-06 (OKR-1) — Historial:** CUANDO cambia un estado, `mcc` debe añadir al historial la fecha, el autor y el estado
  anterior.
- **E02-REQ-06.1 — Un archivo por máquina:** `mcc` debe añadir los eventos solo al archivo del día de su propia máquina.
- **E02-REQ-06.2 — Orden de escritura:** SI el evento no se puede escribir tras cambiar el manifiesto, ENTONCES `mcc` debe
  avisar en `warnings` sin deshacer el cambio.
- **E02-REQ-08 — Conflicto de escritura:** SI el manifiesto cambió desde que se leyó, ENTONCES `mcc` debe rechazar la
  escritura con un error de conflicto.
- **E02-REQ-08.1 — Código del conflicto:** CUANDO rechaza una escritura por conflicto, `mcc` debe salir con código 5 y
  `REVISION_CONFLICT`.
- **E02-REQ-08.2 — Misma máquina:** MIENTRAS un proceso escribe un manifiesto, `mcc` debe hacer esperar a otro proceso de la
  misma máquina hasta un tiempo máximo.
- **E02-REQ-12 — Archivar:** CUANDO se archiva un proyecto, `mcc` debe conservar todos sus archivos.
- **E02-REQ-12.1 — Archivado fuera de la lista:** CUANDO se listan proyectos sin filtro, `mcc` debe mostrar también los
  archivados con su estado.
- **E02-REQ-05 — Transición prohibida:** SI se pide un cambio de estado no permitido, ENTONCES `mcc` debe
  rechazarlo e indicar los estados posibles.
- **E02-REQ-05.1 — Estados del proyecto:** `mcc` debe permitir solo los cambios `active` a `paused`, `paused` a `active`, y
  de cualquiera de los dos a `archived`.
- **INV-8.1 — Pausa consultable:** MIENTRAS un proyecto está en pausa o existe el archivo `PAUSE` en la raíz del almacén,
  `mcc.workspace.api` debe responder que el proyecto no puede enviar.

## Invariants & Boundaries

Binding invariants:

- `INV-8` — Pausa inmediata
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el contenido de un manifiesto cuando se rechaza la escritura.
- Fuera de alcance: rechazar envíos reales, que hace la cola en E05 con la respuesta de `mcc.workspace.api`; estados de los
  vídeos (historia 6).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-06, 06.1 | Pausar y reanudar | Dos líneas con fecha, autor, `from` y `to`, en el archivo de la máquina | Test de CLI |
| E02-REQ-06.2 | Carpeta de eventos de solo lectura | Estado cambiado y aviso | Test de integración |
| E02-REQ-08, 08.1 | Archivo cambiado entre leer y escribir | Código 5; el cambio ajeno sigue ahí | Test con dos lectores |
| E02-REQ-08.2 | Dos procesos a la vez | Los dos cambios constan, o uno sale con conflicto | Test con procesos reales |
| E02-REQ-12 | Archivar un proyecto con archivos | Mismas rutas y huellas | Test que compara el árbol |
| E02-REQ-12.1 | `mcc project list` | El archivado aparece con su estado | Test de CLI |
| E02-REQ-05, 05.1 | Reanudar un proyecto archivado | Código 5, `INVALID_TRANSITION` y destinos posibles | Test de la tabla completa |
| INV-8, INV-8.1 | Proyecto en pausa, y archivo `PAUSE` con proyecto activo | No puede enviar en ambos casos | Test unitario de la fachada |

Verify: Pausar y reanudar un proyecto deja dos líneas en el historial; tras archivarlo, sus archivos tienen las mismas huellas.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-7--escrituras-atómicas-con-revisión-sin-bloqueos-entre-máquinas (AD-7)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-15--cola-sin-demonio (AD-15, pausa y archivo `PAUSE`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`status` del proyecto y evento)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#nombres-compartidos-y-fronteras (estados del proyecto)

## Notes

- Assumption: `project.yaml` no lleva `revision`, así que el conflicto se detecta por la huella del archivo leído. Los
  manifiestos JSON usarán `revision` (historia 6). Ver la nota de la épica sobre AD-7.
- Assumption: un proyecto archivado no vuelve a activarse en v1. Ni el PRD ni la arquitectura lo prevén.
- Assumption: el autor se indica con una opción común, con valores `agent`, `owner`, `schedule` y `migration`, y `agent` por
  defecto.
- El bloqueo entre procesos vive en `MCC_STATE_DIR`, nunca en el almacén.
- Ficheros que crea: `schemas/event.schema.json` y el registro de eventos en `src/mcc/workspace/`. Cambia los casos de uso de
  proyecto y `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
