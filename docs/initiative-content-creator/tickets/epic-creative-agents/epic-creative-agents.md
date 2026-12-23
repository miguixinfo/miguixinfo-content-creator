---
type: epic
title: "Suite de agentes creativos y tendencias"
parent: initiative-content-creator
covers: ["CAP-8"]
okrs: ["OKR-3", "OKR-5"]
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

# Suite de agentes creativos y tendencias

## Description

Subagentes y skills con método creativo, y señales de tendencias, para proponer ideas con motivo y revisar guiones antes de producirlos. Es la épica E08 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

El agente propone ideas que dicen de dónde salen y qué prueban, y nadie revisa su propio guion.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-3 | **Aprendizaje cerrado**: Qué parte del ciclo se cumple con vídeos propios | Hay hipótesis; el ciclo no se ha completado | Todo vídeo publicado con 7 días tiene hipótesis y medición del día 7 | Un aprendizaje cambia de estado con datos propios | Cada idea nueva cita los aprendizajes que usa | Consulta al cerebro, cada domingo | S2, S3, S4, S6, S7 |
| OKR-5 | **Ampliación por carpeta**: Qué se puede añadir solo con una carpeta que pasa `gate` | Cada herramienta se añade a mano | Una skill | Una skill y una integración | Las dos, y las usa un agente distinto de Claude Code | PR de prueba sin archivos del núcleo, al cerrar E09 | S5 |

## Invariants

- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E08-REQ-01 (OKR-5) — Skills portables:** Cada skill de contenido debe usar solo los campos del estándar Agent Skills.
- **E08-REQ-02 — Contrato del subagente:** Cada subagente debe declarar su función, su entrada, su salida y sus
  herramientas permitidas.
- **E08-REQ-03 — Señales:** CUANDO se buscan tendencias, `mcc` debe guardar cada señal con su enlace, fuente y fecha.
- **E08-REQ-04 — Caché diaria:** CUANDO una consulta se repite el mismo día, `mcc` debe devolver las señales guardadas.
- **E08-REQ-05 — Fuente caída:** SI una fuente falla, ENTONCES `mcc` debe usar las demás e indicar la que falta.
- **E08-REQ-06 — Fuentes sin API permitida:** DONDE una red no permite la consulta automática, `mcc` debe aceptar como
  señal un enlace aportado por Miguel.
- **E08-REQ-07 — Idea justificada:** SI una idea del agente no cita una señal o un aprendizaje, ENTONCES `mcc` debe
  rechazar su paso a `script`.
- **E08-REQ-08 (OKR-3) — Una sola variable:** CUANDO una idea entra en producción, `mcc` debe registrar su hipótesis y la única
  variable que cambia.
- **E08-REQ-09 — Doble fuente:** SI un dato del guion no tiene dos fuentes, una oficial o calculada, ENTONCES la
  revisión debe rechazar el guion.
- **E08-REQ-10 — Revisión separada:** CUANDO se termina un guion, debe revisarlo un subagente distinto del que lo
  escribió.
- **E08-REQ-11 — Temas excluidos:** SI una idea trata un tema excluido por el proyecto, ENTONCES la revisión debe
  rechazarla.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Qué límites reales tiene cada fuente de tendencias? | — | — | — |
| **S2** | El agente encuentra señales con enlace, fuente y fecha | E08-REQ-03, E08-REQ-04, E08-REQ-05 | INV-9, INV-11, INV-13 | OKR-3 |
| **S3** | Las tendencias de YouTube y los enlaces de Miguel también cuentan | E08-REQ-03, E08-REQ-06 | INV-9, INV-11, INV-13 | OKR-3 |
| **S4** | Una idea sin motivo no llega a guion | E08-REQ-07, E08-REQ-08 | INV-9, INV-11, INV-13 | OKR-3 |
| **S5** | Cada papel creativo tiene su subagente y sus límites | E08-REQ-01, E08-REQ-02 | INV-11 | OKR-5 |
| **S6** | Otro agente revisa cada guion antes de producirlo | E08-REQ-09, E08-REQ-10, E08-REQ-11 | INV-9, INV-11, INV-13 | OKR-3 |
| **S7** | La rutina diaria propone una semana de ideas con su porqué | E08-REQ-02, E08-REQ-07, E08-REQ-08 | INV-9, INV-11, INV-13 | OKR-3 |

## Done when

- El agente propone una semana de ideas para dos nichos y cada una enlaza su señal o aprendizaje, su hipótesis y sus fuentes (OKR-3).
- Todas las skills de contenido pasan `mcc skills lint` (OKR-5).
- Un guion con un dato de una sola fuente se rechaza.

## Boundaries

- Non-goal: consultar TikTok o Instagram de forma automática.
- Non-goal: evaluación automática de guiones y skills; se aplaza hasta tener 20 vídeos medidos.
- Touch point: módulo `creative` de BMAD — se usa como método; owner: BMAD.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e08-cap-8
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-11, AD-21, AD-23, AD-24)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. Se añaden E01 y E05 a las dependencias del PRD (E03 y E04): las skills se validan con `mcc skills lint` (E01) y la arquitectura dice que los subagentes de E08 mejoran `mcc-daily-routine`, que nace en E05. No cambia el orden.
