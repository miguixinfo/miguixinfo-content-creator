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
| **S9** | El agente propone un primer montaje con el motivo de cada corte | E07-REQ-07, E07-REQ-08, E07-REQ-10 | INV-4, INV-11, INV-13 | OKR-4 |
| **S8** | El montaje puede seguir la voz y la música | E07-REQ-05, E07-REQ-06 | INV-4, INV-11, INV-13 | OKR-4 |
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
- Decision: 2026-12-25. La épica no se parte: las trece historias acaban en un mismo resultado, el viaje montado. Se entrega en tres tramos que ya sirven por separado: registrar y analizar (5 a 7), montar y corregir (9, 8, 10 y 11) y terminar (12 y 13).
- Decision: 2026-12-25. La historia 8 se construye después de la 9, porque la música necesita un montaje donde sonar. La 11 va después de la 10, que hace la hoja donde se revisan los títulos.
- Decision: 2026-12-25. Un montaje gana su calidad igual que un vídeo generado: la historia 12 escribe `renders/vNNN.json` con el control superado, que es lo que mira el permiso de envío de la historia 5.3. No hay excepción para el material real.
- Decision: 2026-12-25. SP-15: las capas de HyperFrames sirven como serie de PNG con alfa recta, a la cadencia del montaje; falta verlo en el Mac ([SP-15](../../../decisions.md#sp-15--capas-de-hyperframes-con-transparencia-sobre-material-real-2026-12-25)).
- Open question: ¿cuánto duran y ocupan los clips de un viaje normal, y cuánto disco libre hay en el Mac? Decide si se copian los originales o se registran donde están. Valor de trabajo: se copian (AD-20). La cierra Miguel en la historia 1.
- Open question: ¿tiene Miguel otra copia de sus originales? `mcc` no hace copias de seguridad. Valor de trabajo: ninguno supuesto; la historia 12 le pide una antes del primer viaje. La cierra Miguel.
- Open question: ¿para qué redes son los montajes, y en vertical, en horizontal o los dos? Valor de trabajo: se elige por vídeo, y un vídeo tiene un solo formato. La cierra Miguel antes de la historia 9.
- Open question: ¿de dónde sacará la música? Valor de trabajo: pistas que él descarga con su licencia; `mcc` no busca ni compra. La cierra Miguel antes de la historia 8.
- Assumption: las órdenes que mueven muchos GB o tardan minutos piden `--execute`: `media ingest`, `proxies`, `analyze`, `transcribe` y `edl render --profile final`. AD-4 lo reserva a lo que sale al exterior; el arquitecto confirma la excepción.
- Assumption: sin el permiso de OQ-15 no se crean hojas ni se enseña texto, y la revisión la anota Miguel. El permiso es un campo nuevo de `project.yaml`, `model_access`. El arquitecto lo confirma.
- Assumption: no se lee la telemetría de la GoPro en esta versión: no nace `tools/gopro-telemetry/`, ni `mcc media telemetry`, ni el trabajo `telemetry` de la CI. El temblor se mide en la imagen. El arquitecto lo confirma.
- Assumption: PySceneDetect no hace falta y faster-whisper depende de la historia 2, que lo compara con sherpa-onnx. El arquitecto ajusta la pila.
- Assumption: un clip partido en capítulos es un solo clip con varios archivos, y no varios clips con un grupo. El arquitecto lo lleva a contracts-outline.md.
- Assumption: ningún archivo que produce `mcc` lleva lugar, fecha de grabación, cámara ni número de serie. El inventario solo dice si un clip los tenía.
- Assumption: el control de calidad baja de `mcc.studio` a `mcc.media`, y `cli` une los títulos de `studio` con el montaje de `editing`, porque esos dos módulos no pueden importarse. El arquitecto lo confirma.
- Assumption: las historias añaden órdenes que contracts-outline.md no nombra: `media verify`, `media transcribe`, `media beats`, `music add`, `project set-model-access`, `edl diff` y `edl restore`. El arquitecto las confirma.
- Dato: leído el 2026-12-25, la fórmula `ffmpeg` de Homebrew no trae los filtros de color ni de estabilización que usa esta épica; los trae `ffmpeg-full` (historia 1).

### Preguntas para Miguel

Se pueden contestar desde el móvil. Las tres primeras desbloquean la historia 1.

1. ¿Qué modelo de GoPro, de móvil y de Mac tienes? (OQ-10)
2. ¿Puede el agente ver fotogramas y leer lo que se dice en tus viajes? Salen hacia el proveedor del modelo. Se decide por proyecto y se puede retirar. (OQ-15)
3. ¿Cuánto suelen durar y ocupar tus clips, y cuánto disco libre tiene el Mac?
4. ¿Tienes otra copia de tus originales, además de la tarjeta?
5. ¿Tus montajes de viaje serán verticales, horizontales o de los dos tipos, y para qué cuentas?
6. ¿Usarás música? ¿De qué biblioteca?
