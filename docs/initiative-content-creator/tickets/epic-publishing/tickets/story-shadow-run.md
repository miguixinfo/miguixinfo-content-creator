---
id: 8
type: story
title: "El sistema nuevo ensaya cada día junto al antiguo"
parent: epic-publishing
covers: ["E05-REQ-02", "E05-REQ-03"]
okrs: ["OKR-1"]
invariants: ["INV-7", "INV-8", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: [5, 6, 7, "4.9"]
refined: true
hitl: true
risk: high
---

# El sistema nuevo ensaya cada día junto al antiguo

## Description

Antes de cambiar de publicador hay que ver a los dos decidir lo mismo durante 7 días. En esta historia `mcc` ensaya cada
día qué publicaría, sin publicar nada, y un informe lo compara con lo que hizo la rutina actual.

- **Ensayo.** `mcc migrate shadow-run` pone al día la importación y anota qué publicación saldría a la hora indicada.
- **Informe.** `mcc migrate shadow-report` lista las diferencias en vídeo, texto y hora, y cuenta los días limpios.
- **Rutina.** La skill `mcc-daily-routine` describe el día completo, y `mcc status` resume lo pendiente y lo que está en
  rojo.

Miguel hace dos cosas: dar el sí para empezar la prueba y dar el sí al único ensayo de subida contra la cuenta real.

## Requirements

- **E05-REQ-02 — Un solo publicador:** MIENTRAS dura la prueba en paralelo, `mcc` debe limitarse a ensayar las
  publicaciones de esa cuenta.
- **E05-REQ-02.1 — Cuenta apagada:** MIENTRAS dura la prueba, `mcc migrate shadow-run` debe exigir `publishing.enabled:
  false` y terminar con error si la cuenta está activa.
- **E05-REQ-02.2 — Sin red:** `mcc migrate shadow-run` nunca debe contactar con la red de la cuenta.
- **E05-REQ-02.3 — Hora de la rutina:** CUANDO se indica la hora a la que actúa la rutina, `mcc migrate shadow-run` debe
  decidir como si fuera esa hora y guardar la decisión.
- **E05-REQ-02.4 — Origen intacto:** `mcc migrate shadow-run` nunca debe escribir en la carpeta antigua.
- **E05-REQ-03 (OKR-1) — Informe de la prueba:** CUANDO termina cada día de prueba, `mcc` debe listar las diferencias
  con la rutina actual en vídeo, texto y hora.
- **E05-REQ-03.1 — Tipos de diferencia:** CUANDO compara un día, `mcc migrate shadow-report` debe señalar lo que publicó
  uno solo de los sistemas y lo que publicaron los dos con otro vídeo, otro texto u otra hora.
- **E05-REQ-03.2 — Día sin datos:** SI falta el ensayo de un día o no se pudo importar, ENTONCES el informe debe marcar
  ese día como incompleto y no como limpio.
- **E05-REQ-03.3 — Explicación:** CUANDO se explica una diferencia con su motivo, `mcc` debe guardarlo con autor y fecha
  sin borrar la diferencia.
- **E05-REQ-03.4 (OKR-1) — Días limpios:** `mcc migrate shadow-report` debe contar los días seguidos sin diferencias sin
  explicar.
- **INV-7.9 — Ensayar no envía:** `mcc` no debe crear intentos ni cambiar el estado de una publicación al ensayar.
- **INV-8.3 — Pausa en el ensayo:** MIENTRAS el almacén o el proyecto están en pausa, el ensayo debe anotar que no
  saldría nada.
- **INV-11.9 — Resumen:** CUANDO se ejecuta `mcc status --project <id>`, `mcc` debe devolver la cola, los retrasos, los
  envíos dudosos, las mediciones pendientes, las cuentas detenidas y el gasto.

## Invariants & Boundaries

Binding invariants:

- `INV-7` — Una sola vez
- `INV-8` — Pausa inmediata
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la carpeta antigua, sus guiones y las tareas programadas actuales. El ensayo se programa aparte.
- Must not change: `publishing.enabled`. Terminar los 7 días no enciende la cuenta.
- La skill, durante la prueba, no genera voces ni vídeos ni gasta créditos: ese trabajo lo hace ya la rutina actual.
- Fuera de alcance: el relevo y la vuelta atrás (historia 10); los subagentes creativos (E08).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-02, 02.2 | Publicación vencida y servidor falso | Decisión guardada; 0 peticiones | Test que cuenta peticiones |
| E05-REQ-02.1 | Cuenta con `enabled: true` | Código 5, sin decisión | Test de CLI |
| E05-REQ-02.3 | Publicación de las 20:45, a las 20:40 y a las 20:48 | No sale; sale | Test con hora indicada |
| E05-REQ-02.4 | Origen de solo lectura | Termina bien; mismas huellas | Test de integración |
| E05-REQ-03, 03.1 | Un día por cada tipo de diferencia y uno igual | Cada diferencia con los dos valores; ninguna en el igual | Test por caso |
| E05-REQ-03.2 | Día sin ensayo | `incomplete`; la cuenta de días limpios se corta | Test de CLI |
| E05-REQ-03.3, 03.4 | Seis días limpios y el séptimo con diferencia, sin explicar y explicada | 0; 7 | Test de CLI |
| INV-7.9 | Ensayo completo de un día | Las publicaciones conservan estado y huella | Test que compara huellas |
| INV-8, INV-8.3 | `PAUSE` y proyecto en pausa | Decisión «no sale», con el motivo | Test de CLI |
| INV-11, INV-11.9 | Proyecto con un retraso, un dudoso y una cuenta detenida | Los tres en `data.alerts` | Test de CLI |
| INV-13 | Ensayo con dos proyectos en el almacén | Solo cambia el indicado | Test que compara huellas |
| INV-11 | La skill nueva | `mcc skills lint` sin errores | `make check` |

Verify: El informe de un día muestra vídeo, texto y hora de ambos sistemas, y `mcc` no ha publicado nada.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#migración-sin-parar-la-publicación (fase 3 y criterios 1 y 3)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-13--un-solo-ejecutor-por-cuenta (AD-13) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-24--un-arnés-portable-y-una-capa-fina-de-claude (AD-24)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#entornos (rutina en la nube)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#órdenes-principales (`status` y `migrate shadow-report`)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`diario/cola.py` y `diario/RUTINA.md`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-4)

## Notes

- Risk: alto, porque corre junto a un sistema que publica cada día en la misma cuenta. Comprobación adicional: el
  recuento de publicaciones de la cuenta coincide cada día con el registro antiguo.
- Decision: 2026-12-24. La arquitectura pide ensayar `prepare` cada día. La rutina actual lo prohíbe desde que Meta
  bloqueó la aplicación tras unos 15 ensayos en dos días. Se hace **un** ensayo de subida en toda la prueba, con el sí
  de Miguel, y basta para el criterio 3 del relevo. El arquitecto debe recogerlo.
- Decision: 2026-12-24. La historia pasa a `hitl: true`: empezar la prueba en paralelo es decisión de Miguel.
- Pasos con persona: (1) la PO enseña a Miguel el primer informe y pide el sí; (2) con el sí, crea la tarea programada
  del ensayo; (3) pide el sí al ensayo de subida, lejos de las 09:39 y las 20:48; (4) al séptimo día le entrega el
  informe.
- La PR se integra con las órdenes probadas y un primer día real. Los 7 días los exige la historia 10.
- Assumption: la tarea del ensayo se lanza unos minutos antes que la rutina e indica la hora de esta. Si corriera
  después, la importación ya traería el vídeo como publicado y no habría nada que comparar.
- Assumption: se señala como diferencia de hora la que pasa de 15 minutos entre la decisión y la publicación real. El
  informe enseña siempre las dos horas.
- Assumption: un vídeo que la rutina añade y publica entre el ensayo y su hora sale como diferencia y se explica a mano.
- Assumption: la orden `mcc migrate shadow-run` no está en contracts-outline.md. Las decisiones van a
  `projects/<project_id>/shadow/`, un archivo por máquina. El arquitecto confirma las dos cosas.
- OQ-4 sigue en 7 días. Miguel puede cambiarlo antes del relevo.
- Si el diff pasa de unas 700 líneas, se entrega en este orden: (a) `shadow-run`; (b) `shadow-report` y sus
  explicaciones; (c) `mcc status`; (d) la skill.
- Ficheros que crea: `.agents/skills/mcc-daily-routine/` con su enlace, y los casos de uso en `src/mcc/migration/`.
  `status` va en `src/mcc/cli/`, que ve todos los módulos.
- Definición de hecho: `make check` y `gate` en verde, y el informe del primer día en la PR, sin textos ni
  identificadores.
