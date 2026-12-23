---
type: epic
title: "Panel de control"
parent: initiative-content-creator
covers: ["CAP-10"]
okrs: ["OKR-6"]
invariants: ["INV-6", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: high
---

# Panel de control

## Description

Una interfaz local para que Miguel revise, recorte y hable con el agente. Todo lo que hace pasa por `mcc`. Es la épica E10 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

Miguel revisa, recorta y pide cambios desde el navegador de su Mac, sin abrir una terminal.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-6 | **Dirección desde el panel**: Qué hace Miguel sin terminal | No hay panel | Ver y aprobar | Ver, aprobar, recortar y pedir un cambio | Una semana de revisión solo con el panel | Guion de aceptación hecho por Miguel, al cerrar E10 | S2, S3, S4, S5, S6, S7 |

## Invariants

- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la
  publicación, ENTONCES `mcc` debe rechazar el envío.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E10-REQ-01 — Biblioteca:** El panel debe mostrar los vídeos de cada proyecto con su estado y su última versión.
- **E10-REQ-02 — Reproducción:** CUANDO Miguel abre un vídeo, el panel debe permitir saltar a cualquier instante.
- **E10-REQ-03 (OKR-6) — Misma puerta:** CUANDO Miguel aprueba, rechaza o recorta, el panel debe ejecutar la operación con
  `mcc`.
- **E10-REQ-04 (OKR-6) — Recorte:** CUANDO Miguel fija una entrada y una salida, el panel debe pedir una versión nueva con ese
  tramo.
- **E10-REQ-05 — Recorte no válido:** SI la salida no es posterior a la entrada, ENTONCES el panel debe rechazar el
  recorte.
- **E10-REQ-06 — Cambio sobre un tramo:** CUANDO Miguel pide un cambio, el panel debe enviar al agente el proyecto, el
  vídeo, la versión y el tramo.
- **E10-REQ-07 — Progreso:** MIENTRAS el agente trabaja, el panel debe mostrar sus mensajes y la operación en curso.
- **E10-REQ-08 — Permisos:** SI el agente pide un permiso, ENTONCES el panel debe esperar la respuesta de Miguel.
- **E10-REQ-09 — Solo local:** El panel debe escuchar solo en `127.0.0.1`.
- **E10-REQ-10 — Petición ajena:** SI una petición no trae una sesión válida o viene de otro origen, ENTONCES el panel
  debe rechazarla.
- **E10-REQ-11 — Agente no disponible:** SI el agente no responde, ENTONCES el panel debe mantener la revisión y el
  recorte.
- **E10-REQ-12 — Cambios externos:** CUANDO un vídeo cambia fuera del panel, el panel debe mostrar su estado nuevo sin
  reiniciarse.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Puede el panel usar el agente con la sesión de Miguel? | — | — | — |
| **S2** | Miguel ve todos sus vídeos en una página que solo existe en su Mac | E10-REQ-01, E10-REQ-09, E10-REQ-10 | INV-11, INV-13 | OKR-6 |
| **S3** | Miguel abre un vídeo y salta a cualquier instante | E10-REQ-02 | INV-13 | OKR-6 |
| **S4** | Miguel aprueba o rechaza desde la cola de revisión | E10-REQ-03, E10-REQ-12 | INV-6, INV-11, INV-13 | OKR-6 |
| **S5** | Miguel recorta un vídeo y obtiene otra versión | E10-REQ-03, E10-REQ-04, E10-REQ-05 | INV-11, INV-13 | OKR-6 |
| **S6** | Miguel pide un cambio con sus palabras sobre un tramo | E10-REQ-06, E10-REQ-07, E10-REQ-11 | INV-11, INV-13 | OKR-6 |
| **S7** | El agente pide permiso en pantalla y Miguel completa una revisión entera | E10-REQ-03, E10-REQ-08 | INV-6, INV-11, INV-13 | OKR-6 |

## Done when

- Miguel completa UJ-5 sin terminal.
- Se alcanza al menos la banda aceptable de OKR-6: ver y aprobar.
- Una petición de otro origen o sin sesión se rechaza.

## Boundaries

- Non-goal: acceso desde el móvil o desde internet.
- Non-goal: edición avanzada en el navegador; el recorte es de entrada y salida.
- Touch point: paquete de Claude Design en `docs/design/` — es especificación, no código; owner: Miguel.
- Touch point: `mcc sync pull` — trae los vídeos hechos en la nube; owner: epic-cloud-sync.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e10-cap-10
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-1, AD-9, AD-18, AD-19, AD-25, AD-26)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. `mcc video trim` se construye aquí, con el recorte del panel.
- Open question: OQ-11, ¿necesita Miguel el panel en el móvil? Valor de trabajo: no; en el móvil decide por el chat. La cierra Miguel.
- Open question: falta el diseño de las cuatro pantallas. Miguel lo hace en Claude Design; conviene pedirlo al empezar E07 y cerrar flujos y estados con Sally (`bmad-agent-ux-designer`) antes de refinar esta épica.
