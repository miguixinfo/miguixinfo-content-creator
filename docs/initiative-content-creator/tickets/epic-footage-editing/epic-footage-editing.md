---
type: epic
title: "Sala de edición de material real"
parent: initiative-content-creator
covers: ["CAP-7"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: high
---

# Sala de edición de material real

## Description

El paso de una carpeta de clips de GoPro y móvil a un montaje revisable y corregible en lenguaje natural. Se ejecuta en el Mac de Miguel. Es la épica E07 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

Miguel obtiene un primer montaje de su viaje y pide cambios con sus palabras, sin saber editar y sin riesgo para los originales.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-4 | **Del viaje al montaje**: Hasta dónde llega una carpeta real de clips | No existe | Primer montaje completo y originales con el mismo hash | Además, 5 cambios pedidos en lenguaje natural, cada uno en su versión | Miguel aprueba el final sin abrir otro editor | Prueba de aceptación con material de Miguel, al cerrar E07 | S5, S6, S7, S8, S9, S10, S11, S12 |

## Invariants

- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E07-REQ-01 (OKR-4) — Ingesta:** CUANDO se registra una carpeta de clips, `mcc` debe guardar el hash y los datos técnicos de
  cada original.
- **E07-REQ-02 — Archivo ilegible:** SI un clip no se puede leer, ENTONCES `mcc` debe registrar el fallo y continuar con
  los demás.
- **E07-REQ-03 — Capítulos de GoPro:** CUANDO una grabación está partida en capítulos, `mcc` debe tratarlos como un
  clip continuo en su orden.
- **E07-REQ-04 — Proxies:** CUANDO se registra un original, `mcc` debe crear un proxy SDR de fotogramas constantes.
- **E07-REQ-05 — Análisis legible:** CUANDO se analiza un clip, `mcc` debe producir puntuaciones por tramo, hojas de
  fotogramas y transcripción si hay voz.
- **E07-REQ-06 — Ritmo:** DONDE el montaje lleva música, `mcc` debe calcular sus pulsos para que el agente coloque los
  cortes.
- **E07-REQ-07 — Motivo del corte:** `edl.json` debe indicar el motivo de cada tramo elegido.
- **E07-REQ-08 — Decisión no válida:** SI `edl.json` cita una fuente ausente o un tramo fuera de ella, ENTONCES `mcc`
  debe rechazar el render e indicar la entrada.
- **E07-REQ-09 (OKR-4) — Versiones:** CUANDO se aplica un cambio, `mcc` debe crear una versión nueva de `edl.json` y de su
  render.
- **E07-REQ-10 — Vista previa y final:** `mcc` debe usar proxies en la vista previa y originales o sus derivados
  estabilizados en el render final.
- **E07-REQ-11 — Música sin licencia:** SI una pista no tiene licencia registrada, ENTONCES `mcc` debe rechazar el
  render final.
- **E07-REQ-12 — Exportación:** CUANDO se pide retocar a mano, `mcc` debe exportar el montaje a OpenTimelineIO e
  indicar qué efectos no se trasladan.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Funcionan Gyroflow y la conversión de HDR en el Mac de Miguel? | — | — | — |
| **S2** (spike) | ¿Transcribe bien faster-whisper en español con viento? | — | — | — |
| **S3** (spike) | ¿Llega un montaje mezclado de `edl.json` a Kdenlive? | — | — | — |
| **S4** (spike) | ¿Se ven bien las capas de HyperFrames sobre material real? | — | — | — |
| **S5** | Una carpeta de clips entra sin tocar los originales | E07-REQ-01, E07-REQ-02, E07-REQ-03 | INV-4, INV-11, INV-13 | OKR-4 |
| **S6** | Cada clip tiene una copia ligera para trabajar | E07-REQ-04 | INV-4, INV-11, INV-13 | OKR-4 |
| **S7** | El agente sabe qué hay en cada clip sin ver el vídeo entero | E07-REQ-05 | INV-4, INV-11, INV-13 | OKR-4 |
| **S8** | El montaje puede seguir la voz y la música | E07-REQ-05, E07-REQ-06 | INV-4, INV-11, INV-13 | OKR-4 |
| **S9** | El agente propone un primer montaje con el motivo de cada corte | E07-REQ-07, E07-REQ-08, E07-REQ-10 | INV-4, INV-11, INV-13 | OKR-4 |
| **S10** | Cada cambio pedido crea una versión nueva | E07-REQ-09 | INV-4, INV-11, INV-13 | OKR-4 |
| **S11** | El montaje lleva títulos y animaciones | E07-REQ-10 | INV-4, INV-11, INV-13 | OKR-4 |
| **S12** | Miguel recibe el final de su viaje | E07-REQ-10, E07-REQ-11 | INV-4, INV-11, INV-13 | OKR-4 |
| **S13** | El montaje se puede retocar a mano en Kdenlive | E07-REQ-12 | INV-4, INV-11, INV-13 | — |

## Done when

- Se alcanza la banda aceptable de OKR-4 con material de Miguel: primer montaje completo y originales con el mismo hash.
- Un cambio pedido en lenguaje natural crea otra versión de `edl.json` y de su render.
- El montaje exportado se abre en Kdenlive y la lista de efectos no trasladados es correcta.

## Boundaries

- Non-goal: reencuadre con seguimiento de sujeto e igualado automático de color.
- Non-goal: volver a importar lo retocado en Kdenlive (D7).
- Non-goal: ejecutar la edición en la nube (AD-20).
- Touch point: motor de composiciones de `studio/` — se usa para títulos; owner: epic-generation-studio.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e07-cap-7
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-18, AD-19, AD-20)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. Cuatro spikes y nueve historias: es la épica con más incógnitas del PRD. Al refinarla se revisa si conviene partirla.
- Open question: OQ-10, ¿qué modelos de GoPro, móvil y Mac usa Miguel? Valor de trabajo: ninguno supuesto. La cierra Miguel.
- Open question: OQ-15, ¿acepta Miguel que el modelo del agente reciba hojas de fotogramas y transcripciones de sus viajes? Valor de trabajo: no se envían hasta que lo diga, por proyecto. La cierra Miguel.
