---
id: 8
type: story
title: "Las consultas son rápidas y el índice se puede borrar"
parent: epic-projects-and-store
covers: ["E02-REQ-10", "E02-REQ-11"]
okrs: ["OKR-1"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [7]
refined: true
hitl: false
risk: medium
---

# Las consultas son rápidas y el índice se puede borrar

## Description

Con varias cuentas y un vídeo al día, abrir todos los manifiestos en cada consulta será lento, sobre todo en la carpeta
montada de la nube. Un índice SQLite acelera las consultas sin convertirse en la fuente de los datos.

- **Consultar.** `mcc video list` filtra por proyecto, cuenta y estado.
- **Desechable.** El índice vive en el disco local de cada máquina, nunca en el almacén. Si falta, está dañado o es de otra
  versión, se rehace solo.
- **Los archivos mandan.** Si un manifiesto cambia por fuera, la consulta devuelve lo que dice el archivo.

## Requirements

- **E02-REQ-10 — Índice reconstruible:** CUANDO se pide rehacer el índice, `mcc` debe reconstruirlo solo a partir de
  los archivos del almacén.
- **E02-REQ-10.1 — Sitio del índice:** `mcc` debe guardar el índice en `MCC_STATE_DIR` y nunca en el almacén.
- **E02-REQ-10.2 — Reconstrucción automática:** SI el índice falta, está dañado o es de otra versión, ENTONCES `mcc` debe
  rehacerlo antes de contestar.
- **E02-REQ-10.3 — Cambio externo:** CUANDO un manifiesto cambió desde que se indexó, `mcc` debe contestar con los datos del
  archivo.
- **E02-REQ-10.4 — Manifiesto roto:** SI un manifiesto no se puede leer al rehacer el índice, ENTONCES `mcc` debe indexar los
  demás y nombrarlo en `warnings`.
- **E02-REQ-10.5 — Dos almacenes:** DONDE una máquina usa dos almacenes, `mcc` debe mantener un índice distinto para cada
  `store_id`.
- **E02-REQ-11 — Consulta:** CUANDO se listan vídeos, `mcc` debe permitir filtrarlos por proyecto, cuenta y estado.
- **E02-REQ-11.1 — Filtros combinados:** CUANDO se indican varios filtros, `mcc` debe devolver solo los vídeos que los cumplen
  todos.
- **E02-REQ-11.2 — Listas largas:** CUANDO hay más resultados que el límite, `mcc` debe devolver `data.next_cursor` para
  continuar.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: ningún archivo del almacén. Consultar y rehacer el índice son operaciones de lectura.
- Fuera de alcance: `mcc status`, y consultas de publicaciones, gasto o mediciones (E05).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-10 | Dos proyectos con vídeos; borrar el índice y rehacerlo | Misma respuesta que antes | Test que compara las dos salidas |
| E02-REQ-10.1 | Tras indexar | Ningún archivo SQLite en el almacén; árbol con las mismas huellas | Test de integración |
| E02-REQ-10.2 | Índice borrado, con bytes al azar y de otra versión | Respuesta correcta en los tres | Test por caso |
| E02-REQ-10.3 | Cambiar `video.json` por fuera | La consulta da el valor nuevo | Test de integración |
| E02-REQ-10.4 | Un manifiesto roto entre tres | Dos resultados y un aviso | Test de CLI |
| E02-REQ-10.5 | Dos almacenes alternados | Sin mezclar resultados | Test de integración |
| E02-REQ-11, 11.1 | Filtros sueltos y combinados | Solo los que cumplen todos | Test de CLI |
| E02-REQ-11.2 | Más vídeos que el límite | Recorrer los cursores da cada vídeo una vez | Test de CLI |

Verify: Borrar el archivo SQLite y repetir `mcc video list` da el mismo resultado que antes.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-6--el-índice-sqlite-es-local-y-desechable (AD-6)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sobre-de-la-cli-e01 (listas con cursor) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#entorno-y-configuración-e01-e02
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e02-cap-2

## Notes

- Assumption: un vídeo pertenece a una cuenta si tiene un archivo `publications/<account_id>.json`. `video.json` no guarda la
  cuenta. Hasta E05, los tests crean ese archivo a mano.
- Assumption: la consulta detecta los cambios externos por fecha y tamaño de cada manifiesto. Si SP-13 muestra que el montaje
  no los da bien, se compara la huella.
- Solo `mcc.workspace` abre el índice (AD-6).
- Con esta historia se cumple la prueba de cierre de la épica: borrar el índice y obtener los mismos datos.
- Ficheros que crea: el puerto `Index` y su adaptador en `src/mcc/workspace/`, con las órdenes `video list` e
  `index rebuild`.
- Definición de hecho: `make check` y `gate` en verde.
