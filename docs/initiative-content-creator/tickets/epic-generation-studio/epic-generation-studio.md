---
type: epic
title: "Estudio de creación de vídeo generado"
parent: initiative-content-creator
covers: ["CAP-5"]
okrs: ["OKR-1", "OKR-2"]
invariants: ["INV-2", "INV-5", "INV-9", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: high
---

# Estudio de creación de vídeo generado

## Description

El camino de un guion a un render revisado, con voz, animación, subtítulos y control de calidad. Absorbe el estudio actual sin cambiar cómo se ve ni volver a pagar voces. Es la épica E04 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

El agente convierte un guion en un vídeo listo para revisar, con un gasto que nunca pasa del tope confirmado.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | **Relevo de la rutina**: Días seguidos en los que cada hueco previsto se publica una vez o se salta con motivo escrito, sin usar la carpeta antigua | 0 | 7 | 14 | 30 | Historial de publicaciones de `mcc`, cada domingo desde el relevo | S3, S4, S5, S9 |
| OKR-2 | **Alta sin código**: Hasta dónde llega un segundo proyecto sin cambios en el repositorio | No hay proyectos | Vídeo aprobado | Publicado en su propia cuenta | Publicado en Instagram y en YouTube | `git diff` vacío y estado del proyecto, al cerrar E05 | S6, S7, S8 |

## Invariants

- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E04-REQ-01 (OKR-1) — Migración del estudio:** CUANDO se migra el estudio actual, `mcc` debe listar cada guion, escena,
  recurso y audio guardado con su destino o el motivo de su exclusión.
- **E04-REQ-02 — Caché de voz:** CUANDO un párrafo tiene el mismo texto, voz y ajustes que uno guardado, `mcc` debe
  usar el audio guardado sin llamar a ElevenLabs.
- **E04-REQ-03 — Gasto previo:** CUANDO se pide una voz, `mcc` debe calcular los créditos estimados antes de la primera
  llamada.
- **E04-REQ-04 — Revisión de voz:** CUANDO se genera una toma, `mcc` debe marcar las repeticiones, los añadidos y las
  pausas que no estén en el guion.
- **E04-REQ-05 — Tope de tomas:** SI tres tomas no pasan la revisión, ENTONCES `mcc` debe detener la generación e
  indicar las frases que fallan.
- **E04-REQ-06 — Subtítulos sincronizados:** DONDE la voz incluye tiempos por palabra, el estudio debe usarlos en los
  subtítulos.
- **E04-REQ-07 — Formatos:** El estudio debe producir vídeo vertical de 1080x1920 y horizontal de 1920x1080.
- **E04-REQ-08 — Hoja de fotogramas:** CUANDO una composición está lista, `mcc` debe generar una hoja de fotogramas con
  la marca de tiempo de cada uno.
- **E04-REQ-09 — Revisión visual obligatoria:** SI la hoja de fotogramas no consta como revisada, ENTONCES `mcc` debe
  rechazar el render final.
- **E04-REQ-10 — Control de calidad:** CUANDO termina un render final, `mcc` debe comprobar su duración, resolución,
  audio y volumen frente al perfil del proyecto.
- **E04-REQ-11 (OKR-2) — Render rechazado:** SI el control de calidad falla, ENTONCES `mcc` debe impedir el paso a `review` e
  indicar cada fallo.
- **E04-REQ-12 — Sin servicio de voz:** SI ElevenLabs no responde o rechaza la clave, ENTONCES `mcc` debe conservar los
  párrafos ya generados.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Da HyperFrames los mismos fotogramas en dos renders? | — | — | — |
| **S2** (spike) | ¿Funciona ElevenLabs con httpx a través del proxy de la nube? | — | — | — |
| **S3** | Nada de pago sale sin caber en un tope | E04-REQ-03 | INV-2, INV-5, INV-11, INV-13 | OKR-1 |
| **S4** | Un guion validado obtiene su voz, y lo ya pagado no se paga otra vez | E04-REQ-02, E04-REQ-12 | INV-2, INV-5, INV-11, INV-13 | OKR-1 |
| **S5** | Una toma con titubeos no pasa y las repeticiones tienen tope | E04-REQ-04, E04-REQ-05 | INV-5, INV-11 | OKR-1 |
| **S6** | Un guion se convierte en una composición vertical u horizontal | E04-REQ-06, E04-REQ-07 | INV-11, INV-13 | OKR-2 |
| **S7** | Nadie renderiza un vídeo sin haber mirado sus fotogramas | E04-REQ-08, E04-REQ-09 | INV-11, INV-13 | OKR-2 |
| **S8** | El render final solo llega a revisión si pasa el control de calidad | E04-REQ-10, E04-REQ-11 | INV-11, INV-13 | OKR-2 |
| **S9** | El estudio actual entra completo y rehace dos vídeos sin gastar | E04-REQ-01 | INV-2, INV-11, INV-13 | OKR-1 |

## Done when

- Un guion ya publicado se vuelve a producir desde el repositorio, sin gasto de voz, y pasa el control de calidad.
- Dos vídeos rehechos duran lo mismo que los originales, con un fotograma de margen (criterio 2 del relevo, OKR-1).
- Un segundo proyecto produce un vídeo que llega a `review` sin cambios en el repositorio (OKR-2).
- El informe de migración del estudio no deja ningún archivo sin destino o motivo.

## Boundaries

- Non-goal: registro general de integraciones; owner: epic-integrations. Aquí nacen credenciales y gasto, solo para la voz.
- Non-goal: material real; owner: epic-footage-editing.
- Non-goal: recorte de un vídeo generado; owner: epic-dashboard, que es quien lo pide.
- Touch point: cuentas y topes de `project.yaml` — se leen; owner: epic-projects-and-store.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e04-cap-5
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-10, AD-11, AD-16, AD-17, AD-18, AD-28)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. `mcc video trim` se construye en E10 con el recorte del panel: ningún requisito de E04 lo pide.
- Decision: 2026-12-24. OQ-16, cerrada por el agente: la cabecera de `estudio/assets/f.woff2` dice Bricolage Grotesque, con licencia SIL Open Font 1.1. No se versiona: por defecto sale de npm y, si el proyecto trae la suya, del almacén ([historia 6](tickets/story-script-to-composition.md)).
- Decision: 2026-12-24. SP-14: httpx funciona a través del proxy sin clave; 1 carácter = 1 crédito queda como estimación por exceso ([SP-14](../../../decisions.md#sp-14--elevenlabs-con-httpx-a-través-del-proxy-de-la-nube-2026-12-24)).
- Decision: 2026-12-24. SP-4 (provisional, falta el Mac): en el contenedor HyperFrames repite los mismos fotogramas; NFR-4 y AD-18 se mantienen ([SP-4](../../../decisions.md#sp-4--determinismo-de-hyperframes-2026-12-24)).
