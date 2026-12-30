---
type: epic
title: "Publicación, cola y medición multi-cuenta"
parent: initiative-content-creator
covers: ["CAP-6"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-2", "INV-6", "INV-7", "INV-8", "INV-10", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: high
---

# Publicación, cola y medición multi-cuenta

## Description

Cola, publicación y medición para varias cuentas de Instagram y YouTube, y el relevo de la rutina actual. Al cerrarla ya hay un producto útil. Es la épica E05 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

Cada cuenta publica a su hora una sola vez, sin la carpeta antigua, y cada vídeo vuelve con sus resultados.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | **Relevo de la rutina**: Días seguidos en los que cada hueco previsto se publica una vez o se salta con motivo escrito, sin usar la carpeta antigua | 0 | 7 | 14 | 30 | Historial de publicaciones de `mcc`, cada domingo desde el relevo | S4, S5, S7, S8, S10 |
| OKR-2 | **Alta sin código**: Hasta dónde llega un segundo proyecto sin cambios en el repositorio | No hay proyectos | Vídeo aprobado | Publicado en su propia cuenta | Publicado en Instagram y en YouTube | `git diff` vacío y estado del proyecto, al cerrar E05 | S3, S4, S9 |
| OKR-3 | **Aprendizaje cerrado**: Qué parte del ciclo se cumple con vídeos propios | Hay hipótesis; el ciclo no se ha completado | Todo vídeo publicado con 7 días tiene hipótesis y medición del día 7 | Un aprendizaje cambia de estado con datos propios | Cada idea nueva cita los aprendizajes que usa | Consulta al cerebro, cada domingo | S6 |

## Invariants

- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la
  publicación, ENTONCES `mcc` debe rechazar el envío.
- **INV-7 — Una sola vez:** `mcc` nunca debe enviar de nuevo una publicación ya enviada mientras no conste que la
  red no la publicó.
- **INV-8 — Pausa inmediata:** MIENTRAS un proyecto está en pausa, `mcc` debe rechazar todos sus envíos.
- **INV-10 — Etiqueta de IA:** SI un vídeo generado va a publicarse sin la etiqueta de contenido de IA de la red,
  ENTONCES `mcc` debe rechazar el envío.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E05-REQ-01 — Traspaso:** CUANDO se migra la publicación, `mcc` debe importar la cola, los publicados y la
  autorización permanente de @gravedad.opcional.
- **E05-REQ-02 — Un solo publicador:** MIENTRAS dura la prueba en paralelo, `mcc` debe limitarse a ensayar las
  publicaciones de esa cuenta.
- **E05-REQ-03 (OKR-1) — Informe de la prueba:** CUANDO termina cada día de prueba, `mcc` debe listar las diferencias con la
  rutina actual en vídeo, texto y hora.
- **E05-REQ-04 (OKR-1, OKR-2) — Un envío por ejecución:** CUANDO se ejecuta la cola, `mcc` debe enviar como máximo una publicación
  vencida por cuenta.
- **E05-REQ-05 — Validación previa:** SI una publicación incumple los límites de la red o no indica privacidad en
  YouTube, ENTONCES `mcc` debe rechazarla antes de subir el vídeo.
- **E05-REQ-06 — Aprobación ligada al render:** SI el render cambia después de su aprobación, ENTONCES `mcc` debe
  devolver el vídeo a `review`.
- **E05-REQ-07 — Resultado dudoso:** SI la red no confirma el envío, ENTONCES `mcc` debe mantener la publicación en
  `publishing` hasta comprobar la cuenta.
- **E05-REQ-08 — Reintento de subida:** SI falla la subida antes de la orden de publicar, ENTONCES `mcc` debe
  repetirla hasta un máximo de 5 intentos.
- **E05-REQ-09 — Publicación caducada:** SI una publicación lleva más de 20 horas de retraso, ENTONCES `mcc` debe
  retirarla de la cola y pedir una hora nueva.
- **E05-REQ-10 — Reserva:** DONDE el proyecto tiene un vídeo de reserva autorizado, `mcc` debe usarlo cuando el hueco
  del día no tiene publicación.
- **E05-REQ-11 (OKR-3) — Mediciones:** CUANDO una publicación cumple 2, 7 y 28 días, `mcc` debe añadir una medición con su
  fecha sin cambiar las anteriores.
- **E05-REQ-12 — Credencial no válida:** SI la red rechaza la credencial, ENTONCES `mcc` debe detener los envíos de esa
  cuenta e indicar cómo renovarla.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Sirve una sola aplicación de Meta para dos cuentas? | — | — | — |
| **S2** (spike) | ¿Puede un proyecto nuevo de Google publicar en YouTube con etiqueta de IA? | — | — | — |
| **S3** | Una publicación se prepara y se programa solo si cumple las reglas | E05-REQ-05, E05-REQ-06 | INV-6, INV-10, INV-11, INV-13 | OKR-2 |
| **S4** | La cola publica una vez, aunque se corte la conexión | E05-REQ-04, E05-REQ-07, E05-REQ-08 | INV-2, INV-6, INV-7, INV-8, INV-11, INV-13 | OKR-1, OKR-2 |
| **S5** | La cola se recupera sola de retrasos, huecos y claves caducadas | E05-REQ-09, E05-REQ-10, E05-REQ-12 | INV-6, INV-7, INV-8, INV-11, INV-13 | OKR-1 |
| **S6** | Cada vídeo publicado vuelve con sus resultados | E05-REQ-11 | INV-2, INV-11, INV-13 | OKR-3 |
| **S7** | La cola y lo ya publicado entran sin duplicados | E05-REQ-01 | INV-6, INV-7, INV-11, INV-13 | OKR-1 |
| **S8** | El sistema nuevo ensaya cada día junto al antiguo | E05-REQ-02, E05-REQ-03 | INV-7, INV-8, INV-11, INV-13 | OKR-1 |
| **S9** | Un vídeo se publica en YouTube con privacidad explícita | E05-REQ-05 | INV-2, INV-6, INV-7, INV-10, INV-11, INV-13 | OKR-2 |
| **S10** | La cuenta pasa a publicarse desde `mcc` | E05-REQ-01, E05-REQ-02 | INV-6, INV-7, INV-8, INV-11, INV-13 | OKR-1 |

## Done when

- La prueba en paralelo acaba sin diferencias sin explicar y Miguel acepta el relevo.
- Se alcanza la banda aceptable de OKR-1: 7 días seguidos sin usar la carpeta antigua.
- Un segundo proyecto llega al menos a vídeo aprobado con `git diff` vacío (OKR-2).
- Todo vídeo publicado con 7 días tiene hipótesis y medición del día 7 (OKR-3).
- Un corte simulado tras la orden de publicar no produce una segunda publicación (INV-7).

## Boundaries

- Non-goal: TikTok, Facebook y Threads.
- Non-goal: contestar comentarios.
- Non-goal: buscar señales de tendencia; owner: epic-creative-agents. Hasta E08 se buscan en la web, como hoy.
- Touch point: tareas programadas de Claude — llaman a `mcc queue tick`; owner: el proyecto de Claude.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e05-cap-6
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-4, AD-9, AD-10, AD-13, AD-14, AD-15, AD-22, AD-28)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Resultado de la prueba 1: [SP-1](../../../decisions.md#sp-1--acceso-a-meta-con-la-cuenta-actual-2026-12-30). Queda abierta la segunda cuenta.
- Open question: OQ-4, ¿cuántos días dura la prueba en paralelo? Valor de trabajo: 7. La cierra Miguel antes del relevo.
- Open question: OQ-5, ¿está creado el canal de YouTube y con qué cuenta? Valor de trabajo: E05 se cierra con Instagram y deja YouTube probado en ensayo. La cierra Miguel.
- Open question: OQ-6, ¿qué segunda cuenta o nicho se prueba? Valor de trabajo: un proyecto de prueba sin publicar. La cierra Miguel.
- Decision: 2026-12-24. OQ-13: no se mide a 1 ni a 24 horas; se mantienen 2, 7 y 28 días.
- Open question: OQ-14, ¿puede Miguel añadir `instagram_manage_insights` a la credencial de Meta? Valor de trabajo: se miden me gusta y comentarios. La cierra Miguel, cuanto antes.
- Decision: 2026-12-24. Una cuenta solo se enciende con `mcc publish enable`, que nace en la historia 10 y se ejecuta con el sí de Miguel para esa cuenta. Ninguna otra historia activa `publishing.enabled`.
- Decision: 2026-12-24. La historia 8 pasa a `hitl: true`: Miguel da el sí para empezar la prueba en paralelo.
- Decision: 2026-12-24. En la prueba en paralelo el ensayo diario no usa la red. Contra la cuenta real se hace un solo ensayo de subida, porque Meta bloqueó la aplicación el 2026-12-23 tras unos 15 en dos días. La arquitectura (fase 3) pide `prepare` cada día; el arquitecto debe corregirla.
- Decision: 2026-12-24. Toda llamada real a una red pide `--execute`, también las de solo lectura.
- Assumption: las historias añaden órdenes que contracts-outline.md no nombra: `publish enable` y `disable`, `account set-limits`, `video set-reserve`, `migrate shadow-run` y `migrate relief-check`. El arquitecto las confirma.
