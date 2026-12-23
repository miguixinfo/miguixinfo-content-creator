---
id: 7
type: story
title: "Una aprobación vale solo para la versión que se vio"
parent: epic-projects-and-store
covers: ["E02-REQ-05", "E02-REQ-06"]
okrs: ["OKR-2"]
invariants: ["INV-6", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [6]
refined: true
hitl: false
risk: high
---

# Una aprobación vale solo para la versión que se vio

## Description

Cuando Miguel aprueba un vídeo, aprueba lo que ha visto. Si después el agente lo vuelve a renderizar, esa aprobación ya no
vale.

- **Aprobar y rechazar.** `mcc video approve` guarda la huella del render, quién lo aprobó, cuándo y de dónde sale el
  permiso. `mcc video reject` guarda el motivo.
- **Render nuevo.** Registrar otro render final devuelve el vídeo a revisión.
- **Localizar el archivo.** `mcc asset resolve` da la ruta de un render a quien necesite abrirlo, como el panel, sin que
  tenga que conocer las carpetas.

E05 comprobará esta huella justo antes de publicar.

## Requirements

- **E02-REQ-05 — Transición prohibida:** SI se pide un cambio de estado no permitido, ENTONCES `mcc` debe
  rechazarlo e indicar los estados posibles.
- **E02-REQ-05.6 — Aprobar lo revisado:** SI el vídeo no está en `review`, ENTONCES `mcc video approve` debe salir con código 5
  y los destinos posibles.
- **E02-REQ-05.7 — Huella real:** CUANDO se aprueba un render, `mcc` debe calcular su huella a partir del archivo y guardarla
  en la aprobación.
- **E02-REQ-05.8 — Archivo alterado:** SI la huella del archivo no coincide con la registrada en el render, ENTONCES `mcc`
  debe rechazar la aprobación con código 5.
- **E02-REQ-05.9 — Render final nuevo:** CUANDO se registra un render final en un vídeo aprobado, `mcc` debe devolverlo a
  `review` y retirar la aprobación.
- **E02-REQ-05.10 — Vista previa:** CUANDO se registra una vista previa, `mcc` debe conservar el estado y la aprobación.
- **E02-REQ-06 (OKR-1) — Historial:** CUANDO cambia un estado, `mcc` debe añadir al historial la fecha, el autor y el estado
  anterior.
- **E02-REQ-06.3 — Motivo del rechazo:** SI se rechaza un vídeo sin motivo, ENTONCES `mcc` debe salir con código 2.
- **INV-6.2 — Aprobación permanente:** SI se aprueba con `standing` sin una autorización permanente vigente, ENTONCES `mcc`
  debe salir con código 6.
- **INV-6.3 — Origen:** SI se aprueba como `owner` sin `--source`, ENTONCES `mcc` debe salir con código 2.
- **INV-13.3 — Archivo dentro del almacén:** SI la ruta de un render sale del almacén, ENTONCES `mcc asset resolve` debe
  rechazarla.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: un render registrado. Una versión nueva es otro registro con otro número.
- Fuera de alcance: producir renders y su procedencia completa (E04 y E07), publicar (E05) y servir el vídeo (E10).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-05, 05.6 | Aprobar en cada estado | Solo pasa en `review` | Test de la tabla |
| E02-REQ-05.7 | Aprobar un render | `render_id`, huella, quién, cuándo y origen | Test de CLI |
| E02-REQ-05.8 | Un byte cambiado en el archivo | Código 5, sigue en `review` | Test de CLI |
| E02-REQ-05.9 | Segundo render final | `review`, sin aprobación, dos eventos | Test de integración |
| E02-REQ-05.10 | Vista previa en un vídeo aprobado | Sigue aprobado | Test de integración |
| E02-REQ-06, 06.3 | Rechazar sin motivo y con él | Código 2; evento con el motivo | Test de CLI |
| INV-6.2 | `standing` sin autorización, con una retirada y con una vigente | Código 6, código 6 y aprobado | Test de CLI |
| INV-6.3 | `owner` sin `--source` | Código 2 | Test de CLI |
| INV-13.3 | Ruta con `..` y enlace al exterior en el manifiesto | Rechazo | Test de CLI |

Verify: En un almacén de prueba con un render registrado: aprobarlo deja `approved` en `mcc video show`; registrar otro render final lo deja en `review`, sin aprobación y con ambos cambios en el historial.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-9--dos-máquinas-de-estados-y-la-aprobación-va-ligada-a-una-huella (AD-9)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`renders[]` y `approval`) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10 (`mcc asset resolve`)

## Notes

- Risk: alto, porque de aquí depende no publicar algo que Miguel no ha visto. Comprobación adicional: la PR incluye el
  historial completo de un vídeo aprobado, renderizado de nuevo y devuelto a `review`.
- Assumption: registrar un render es una operación de `mcc.workspace.api`, sin orden propia: la llamarán E04 y E07. Los tests
  usan un archivo cualquiera, porque aquí no se comprueba que sea un vídeo.
- Assumption: una autorización permanente sirve para aprobar si cubre alguna cuenta del proyecto. Que cubra la cuenta
  concreta se comprueba al publicar (E05).
- E05-REQ-06 vuelve a exigir este comportamiento con renders reales.
- Ficheros que crea: los casos de uso de aprobación y render en `src/mcc/workspace/`. Cambia `schemas/video.schema.json` y
  `schemas/error-codes.json`. El esquema de `renders/vNNN.json` es de E04.
- Definición de hecho: `make check` y `gate` en verde.
