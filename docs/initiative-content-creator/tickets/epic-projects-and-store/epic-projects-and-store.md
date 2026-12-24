---
type: epic
title: "Proyectos y almacén de contenido"
parent: initiative-content-creator
covers: ["CAP-2"]
okrs: ["OKR-1", "OKR-2", "OKR-4"]
invariants: ["INV-2", "INV-3", "INV-5", "INV-6", "INV-8", "INV-9", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: true
risk: high
---

# Proyectos y almacén de contenido

## Description

La CLI `mcc` con la que el agente crea proyectos y cuentas y lleva el estado de cada vídeo, sobre archivos que viven fuera del repositorio. Todas las épicas siguientes escriben a través de esta. Es la épica E02 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

El agente abre un proyecto nuevo con una orden y siempre sabe en qué estado está cada vídeo, sin tocar código.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | **Relevo de la rutina**: Días seguidos en los que cada hueco previsto se publica una vez o se salta con motivo escrito, sin usar la carpeta antigua | 0 | 7 | 14 | 30 | Historial de publicaciones de `mcc`, cada domingo desde el relevo | S4, S6, S8, S9 |
| OKR-2 | **Alta sin código**: Hasta dónde llega un segundo proyecto sin cambios en el repositorio | No hay proyectos | Vídeo aprobado | Publicado en su propia cuenta | Publicado en Instagram y en YouTube | `git diff` vacío y estado del proyecto, al cerrar E05 | S3, S5, S7 |
| OKR-4 | **Del viaje al montaje**: Hasta dónde llega una carpeta real de clips | No existe | Primer montaje completo y originales con el mismo hash | Además, 5 cambios pedidos en lenguaje natural, cada uno en su versión | Miguel aprueba el final sin abrir otro editor | Prueba de aceptación con material de Miguel, al cerrar E07 | S3, S6 |

## Invariants

- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-3 — Almacén fuera de git:** SI `MCC_CONTENT_ROOT` apunta dentro de un árbol de git, ENTONCES `mcc` debe
  terminar con error antes de escribir nada.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la
  publicación, ENTONCES `mcc` debe rechazar el envío.
- **INV-8 — Pausa inmediata:** MIENTRAS un proyecto está en pausa, `mcc` debe rechazar todos sus envíos.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E02-REQ-01 (OKR-2, OKR-4) — Crear proyecto:** CUANDO se pide un proyecto nuevo, `mcc` debe crear su carpeta y una configuración
  válida en el almacén.
- **E02-REQ-02 — Varias cuentas:** DONDE un proyecto publica, `mcc` debe permitir asociarle una o más cuentas.
- **E02-REQ-03 — Permisos y topes:** `mcc` debe guardar en cada proyecto sus autorizaciones y presupuestos, con
  fecha y origen de la decisión.
- **E02-REQ-04 — Almacén no válido:** SI `MCC_CONTENT_ROOT` falta, no existe o no admite escritura, ENTONCES `mcc`
  debe terminar con un error que indique la causa.
- **E02-REQ-05 — Transición prohibida:** SI se pide un cambio de estado no permitido, ENTONCES `mcc` debe
  rechazarlo e indicar los estados posibles.
- **E02-REQ-06 (OKR-1) — Historial:** CUANDO cambia un estado, `mcc` debe añadir al historial la fecha, el autor y el estado
  anterior.
- **E02-REQ-07 — Escritura completa:** SI una escritura se interrumpe, ENTONCES `mcc` debe conservar íntegro el
  manifiesto anterior.
- **E02-REQ-08 — Conflicto de escritura:** SI el manifiesto cambió desde que se leyó, ENTONCES `mcc` debe rechazar la
  escritura con un error de conflicto.
- **E02-REQ-09 — Manifiesto no válido:** SI un manifiesto no cumple su esquema, ENTONCES `mcc` debe señalar el archivo
  y el campo sin modificarlo.
- **E02-REQ-10 — Índice reconstruible:** CUANDO se pide rehacer el índice, `mcc` debe reconstruirlo solo a partir de
  los archivos del almacén.
- **E02-REQ-11 — Consulta:** CUANDO se listan vídeos, `mcc` debe permitir filtrarlos por proyecto, cuenta y estado.
- **E02-REQ-12 — Archivar:** CUANDO se archiva un proyecto, `mcc` debe conservar todos sus archivos.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Qué garantiza el montaje de la nube al escribir? | — | — | — |
| **S2** | `mcc` solo trabaja con un almacén válido y fuera de git | E02-REQ-04 | INV-2, INV-3, INV-11 | — |
| **S3** | Un proyecto nuevo se crea con una orden | E02-REQ-01, E02-REQ-07, E02-REQ-09 | INV-11, INV-13 | OKR-2, OKR-4 |
| **S4** | El estado de un proyecto cambia sin perder datos | E02-REQ-05, E02-REQ-06, E02-REQ-08, E02-REQ-12 | INV-8, INV-11, INV-13 | OKR-1 |
| **S5** | Un proyecto sabe en qué cuentas publica y qué tiene permitido | E02-REQ-02, E02-REQ-03 | INV-2, INV-5, INV-6, INV-11, INV-13 | OKR-2 |
| **S6** | Cada vídeo recorre sus estados sin saltarse ninguno | E02-REQ-05, E02-REQ-06, E02-REQ-08 | INV-9, INV-11, INV-13 | OKR-1, OKR-4 |
| **S7** | Una aprobación vale solo para la versión que se vio | E02-REQ-05, E02-REQ-06 | INV-6, INV-11, INV-13 | OKR-2 |
| **S8** | Las consultas son rápidas y el índice se puede borrar | E02-REQ-10, E02-REQ-11 | INV-11, INV-13 | OKR-1 |
| **S9** | @gravedad.opcional entra en el almacén sin tocar la carpeta antigua | E02-REQ-01, E02-REQ-02, E02-REQ-03 | INV-2, INV-6, INV-11, INV-13 | OKR-1 |

## Done when

- Se crean dos proyectos, se borra el índice y `mcc` devuelve los mismos datos tras rehacerlo.
- Crear el segundo proyecto deja `git diff` vacío (OKR-2).
- Un proceso cortado a mitad de escritura deja legible el manifiesto anterior.
- El proyecto `gravedad-opcional` está en el almacén de la nube, con publicación desactivada, y reimportarlo no cambia nada (OKR-1).
- `MCC_CONTENT_ROOT` dentro de un árbol de git detiene `mcc` antes de escribir (INV-3).

## Boundaries

- Non-goal: publicaciones, cola y envío; owner: epic-publishing. Aquí solo se guardan cuentas, autorizaciones y pausa.
- Non-goal: puerta de presupuesto y gasto; owner: epic-generation-studio. Aquí solo se guarda el tope.
- Non-goal: sincronización con la nube; owner: epic-cloud-sync.
- Touch point: `/mnt/project-files/` — solo lectura; owner: la rutina actual hasta el relevo.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e02-cap-2
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-4, AD-5, AD-6, AD-7, AD-8, AD-9, AD-28, AD-29)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. Un spike y ocho historias, cada una en una PR revisable en 15 minutos. El módulo `workspace` es un carril: las historias van encadenadas por `after`.
- Decision: 2026-12-23. El sondeo de medios (`mcc.media`), que la arquitectura sitúa en E02, se construye en E04 con su primer consumidor: ningún requisito de E02 lo necesita.
- Decision: 2026-12-23. `mcc status` se construye en E05, que aporta la cola, los envíos y las mediciones que resume.
- Decision: 2026-12-23. El importador de E02 trae proyecto, cuenta, autorización, topes y vídeos. El cerebro entra en E03, el estudio en E04 y las publicaciones en E05.
- Assumption: AD-7 pide `revision` en todo manifiesto que escribe `mcc`, y contracts-outline.md exime a los YAML. Se sigue contracts-outline.md, más concreto: en `project.yaml` y `account.yaml` el conflicto se detecta por huella del archivo. El arquitecto debe confirmarlo.
- Assumption: contracts-outline.md no nombra la orden que asocia una cuenta a un proyecto ni la que fija un tope permanente. La historia 5 propone nombres; el arquitecto los confirma.
- Decision: 2026-12-23. SP-13 ([resultado](../../../decisions.md#sp-13--montaje-de-la-nube-2026-12-23)): AD-7 y AD-14 siguen igual; AD-14 espera 360 s, provisional hasta medir con dos máquinas.
