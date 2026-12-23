---
type: epic
title: "Cerebro"
parent: initiative-content-creator
covers: ["CAP-4"]
okrs: ["OKR-3"]
invariants: ["INV-9", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: medium
---

# Cerebro

## Description

Conocimiento general en el repositorio, conocimiento de cada proyecto en el almacén y un ciclo de aprendizaje que el agente consulta antes de trabajar. Es la épica E03 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

El agente trabaja con lo que ya se sabe de cada nicho, y sabe qué está probado y qué es solo una hipótesis.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-3 | **Aprendizaje cerrado**: Qué parte del ciclo se cumple con vídeos propios | Hay hipótesis; el ciclo no se ha completado | Todo vídeo publicado con 7 días tiene hipótesis y medición del día 7 | Un aprendizaje cambia de estado con datos propios | Cada idea nueva cita los aprendizajes que usa | Consulta al cerebro, cada domingo | S2, S3, S4, S5 |

## Invariants

- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E03-REQ-01 — Migración completa:** CUANDO se migra el cerebro actual, `mcc` debe conservar el texto, la fuente, la
  fecha y el estado de cada documento.
- **E03-REQ-02 — Informe de migración:** CUANDO termina la migración, `mcc` debe listar cada archivo de origen con su
  destino o el motivo de su exclusión.
- **E03-REQ-03 — Dos ámbitos:** El cerebro debe guardar el conocimiento de un proyecto en su almacén y el general en
  el repositorio.
- **E03-REQ-04 — Contexto de trabajo:** CUANDO el agente pide contexto para un proyecto, `mcc` debe devolver el
  conocimiento aplicable con su estado y su ruta.
- **E03-REQ-05 — Estimaciones:** SI una cifra no tiene fuente externa, ENTONCES el cerebro debe marcarla como
  `estimación`.
- **E03-REQ-06 — Caducidad:** SI un dato de requisitos, precios o normas tiene más de 90 días, ENTONCES `mcc` debe
  marcarlo para revisión.
- **E03-REQ-07 — Comparación justa:** CUANDO se comparan vídeos, `mcc` debe agrupar solo los de igual nicho, red, tipo
  y día de medición.
- **E03-REQ-08 — Resultado de la comparación:** CUANDO se comparan vídeos, `mcc` debe devolver la mediana y el número
  de vídeos de cada opción.
- **E03-REQ-09 — Muestra corta:** SI una opción tiene menos de 5 vídeos, ENTONCES `mcc` debe marcar la comparación
  como insuficiente.
- **E03-REQ-10 (OKR-3) — Cambio de certeza:** SI los datos no alcanzan el umbral de un estado, ENTONCES `mcc` debe rechazar el
  paso del aprendizaje a ese estado.
- **E03-REQ-11 — Otro nicho:** CUANDO un aprendizaje se aplica a otro nicho o red, `mcc` debe tratarlo ahí como
  `hipotesis`.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** | El conocimiento vive en dos ámbitos y avisa cuando caduca | E03-REQ-03, E03-REQ-05, E03-REQ-06 | INV-9, INV-11, INV-13 | — |
| **S2** | El cerebro actual entra completo y con informe | E03-REQ-01, E03-REQ-02 | INV-9, INV-11, INV-13 | OKR-3 |
| **S3** | El agente recibe el contexto de un proyecto antes de trabajar | E03-REQ-04, E03-REQ-11 | INV-11, INV-13 | OKR-3 |
| **S4** | Comparar vídeos da la misma respuesta que hoy, y avisa si hay pocos | E03-REQ-07, E03-REQ-08, E03-REQ-09 | INV-11, INV-13 | OKR-3 |
| **S5** | Un aprendizaje solo sube de grado con datos | E03-REQ-10 | INV-11, INV-13 | OKR-3 |

## Done when

- Todo el contenido de `/mnt/project-files/cerebro` está migrado.
- La comparación da el mismo resultado que `cerebro.py` con los mismos datos.
- `mcc brain grade` rechaza un ascenso sin muestra suficiente: es la garantía de la banda buena de OKR-3.

## Boundaries

- Non-goal: tomar mediciones nuevas; owner: epic-publishing. Aquí se comparan las importadas y se define la interfaz de lectura.
- Non-goal: proponer ideas o buscar tendencias; owner: epic-creative-agents.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e03-cap-4
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-21, AD-22, AD-28)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Assumption: las mediciones antiguas de `cerebro/videos/` se importan con la historia de comparación, porque es quien primero las lee.
