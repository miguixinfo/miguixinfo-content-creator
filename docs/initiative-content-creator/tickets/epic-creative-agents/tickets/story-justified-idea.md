---
id: 4
type: story
title: "Una idea sin motivo no llega a guion"
parent: epic-creative-agents
covers: ["E08-REQ-07", "E08-REQ-08"]
okrs: ["OKR-3"]
invariants: ["INV-9", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2, "4.4"]
refined: true
hitl: false
risk: medium
---

# Una idea sin motivo no llega a guion

## Description

Hoy una idea pasa a guion con solo escribir una hipótesis, y `mcc` no comprueba que el aprendizaje exista. Así no se aprende: al cabo de
un mes nadie sabe por qué se hizo un vídeo ni qué probaba.

- **Citar.** `mcc video cite` anota en la idea las señales y los aprendizajes de los que sale, y una frase con el porqué.
- **Probar una cosa.** La hipótesis dice qué aprendizaje se pone a prueba, la única variable que cambia, y el formato y el gancho del
  vídeo, que es lo que luego compara `mcc brain compare`.
- **Cerrar el paso.** Sin motivo o sin hipótesis completa, `mcc` no deja pasar la idea a `script`.

## Requirements

- **E08-REQ-07 — Idea justificada:** SI una idea del agente no cita una señal o un aprendizaje, ENTONCES `mcc` debe
  rechazar su paso a `script`.
- **E08-REQ-07.1 — Señal real:** SI se cita una señal que no existe en el proyecto o ha caducado, ENTONCES `mcc` debe rechazar la cita.
- **E08-REQ-07.2 — Aprendizaje real:** SI se cita un aprendizaje que no existe en el proyecto, no es válido o está `descartado`, ENTONCES
  `mcc` debe rechazar la cita.
- **E08-REQ-07.3 — Porqué escrito:** SI falta la frase que explica el motivo, ENTONCES `mcc` debe rechazar la cita.
- **E08-REQ-07.4 — Comprobación al pasar:** CUANDO una idea pide pasar a `script`, `mcc` debe comprobar otra vez que cada cita existe.
- **E08-REQ-07.5 — Señal caducada después:** SI una señal caduca después de citarla, ENTONCES `mcc` debe seguir dándola por buena.
- **E08-REQ-07.6 — Solo en idea:** SI el vídeo ya no es una idea, ENTONCES `mcc` debe rechazar cambios en sus citas.
- **E08-REQ-08 (OKR-3) — Una sola variable:** CUANDO una idea entra en producción, `mcc` debe registrar su hipótesis y la única
  variable que cambia.
- **E08-REQ-08.1 — Aprendizaje de la hipótesis:** SI la hipótesis nombra un aprendizaje que no existe en el proyecto, ENTONCES `mcc` debe
  rechazarla.
- **E08-REQ-08.2 — Formato y gancho:** SI a la hipótesis le falta el formato o el gancho, ENTONCES `mcc` debe rechazar el paso a `script`.
- **E08-REQ-08.3 — Variable comparable:** SI la variable no es `format` ni `hook`, ENTONCES `mcc` debe avisar de que `mcc brain compare` no
  podrá medirla.
- **E08-REQ-08.4 — Una variable:** SI se dan dos variables, ENTONCES `mcc` debe rechazar la orden.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-9.6 — Sin copiar texto ajeno:** CUANDO cita una señal, `mcc` debe guardar su identificador y no su título.
- **INV-11.11 — Rastro:** CUANDO se cita o cambia un motivo, `mcc` debe anotar un evento con autor y porqué.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.
- **INV-13.8 — Citas propias:** SI la señal o el aprendizaje es de otro proyecto, ENTONCES `mcc` debe responder igual que si no existiera.

## Invariants & Boundaries

Binding invariants:

- `INV-9` — Datos con fuente y fecha
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: los estados de un vídeo y sus destinos. Solo se añade una condición a `idea` → `script`, la que prevé la arquitectura.
- Must not change: los vídeos importados y los que ya pasaron de `idea`. Ninguno vuelve atrás ni pide citas.
- Must not change: `idea` → `production` del material real, que no lleva guion ni experimento.
- Fuera de alcance: decidir si el motivo es bueno (agente y Miguel), proponer ideas (historia 7), revisar el guion (historia 6) y cambiar
  el grado de un aprendizaje (E03).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-07 | Idea con hipótesis y sin citas; después con una señal; otra con un aprendizaje | `EVIDENCE_MISSING` con `cited_reason`; pasa; pasa | Test de CLI |
| E08-REQ-07.1 | Señal inventada y señal caducada ayer | Código 4; código 3 | Test con reloj fijo |
| E08-REQ-07.2 | Aprendizaje inexistente, con cabecera rota y `descartado` | Código 4; código 3 en los otros dos | Test por caso |
| E08-REQ-07.3 | Sin `--why`, y con espacios | Código 2; código 3 | Test de CLI |
| E08-REQ-07.4 | Se borra la ficha citada antes de pasar | `EVIDENCE_MISSING` y nombra la cita | Test de integración |
| E08-REQ-07.5 | La señal caduca entre la cita y el paso | Pasa | Test con reloj fijo |
| E08-REQ-07.6 | Citar en un vídeo en `script` | Código 5 | Test de CLI |
| E08-REQ-08 | Idea completa hasta `production` | `experiment` completo en `video.json` y el evento lo nombra | Test de integración |
| E08-REQ-08.1 | `--learning-id` inventado al crear y al fijar la hipótesis | Código 4 en los dos | Test de CLI |
| E08-REQ-08.2 | Sin formato; sin gancho; con los dos | `EVIDENCE_MISSING` con `details.missing`; igual; pasa | Test por caso |
| E08-REQ-08.3 | `--variable duracion` | Se guarda, con aviso | Test de CLI |
| E08-REQ-08.4 | `--variable` dos veces | Código 2, sin cambios | Test de CLI |
| INV-9, INV-9.6 | Señal con un título malicioso | El título no está en `video.json` ni en `events/` | Test que busca el texto |
| INV-11.11 | Cita y cambio de cita | Dos eventos con `actor` y `reason` | Test de integración |
| INV-13, INV-13.8 | Señal y aprendizaje del proyecto B citados desde A | Código 4, sin decir que existen en B; B igual | Test que compara huellas |
| Sin cambios | Vídeo importado en `script` y viaje en `idea` | Avanzan como antes | Tests existentes |
| INV-11 | `video cite` y las opciones nuevas | Sobre válido y código de salida | Test de CLI común |

Verify: Pasar a `script` una idea sin señal ni aprendizaje se rechaza; con una señal, avanza.

## References

- parent — docs/initiative-content-creator/tickets/epic-creative-agents/epic-creative-agents.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados (`idea` → `script`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-21--cerebro-de-dos-niveles-con-ascenso-explícito (AD-21)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`rationale[]`, `experiment` y `video set-hypothesis`)
- decisions — docs/decisions.md, historias 2.6 (pruebas de cada paso) y 3.5 (grado de un aprendizaje)

## Notes

- Risk: medio, porque añade una condición a un paso que usa la rutina diaria. Una idea en marcha al integrarla necesita su cita antes de
  seguir: la PR dice cuántas hay en el proyecto y la rutina las completa.
- Tamaño: unas 650 líneas con tests, en una PR.
- Órdenes: `mcc video cite <video_id> --project <p> [--signal <id>]… [--learning <id>]… --why <texto> [--actor] [--dry-run]`, que sustituye
  las citas anteriores y exige al menos una. `video set-hypothesis` y `video create` ganan `--format` y `--hook`.
- `rationale[]` sigue siendo una lista de textos: `signal:<signal_id>`, `learning:<learning_id>` y `why: <frase>`. No cambia la versión del
  esquema, y un texto antiguo sin prefijo se conserva, pero no cuenta como cita.
- `workspace` no puede importar `trends` ni `brain`: la comprobación es un puerto, y `cli` lo une, como con el guion válido.
- La señal se busca en los archivos de `trends/`, también las que ya perdieron su título (historia 3).
- `--why` admite hasta 300 caracteres y pasa por el detector de credenciales.
- Assumption: un aprendizaje de otro proyecto que enseña `mcc brain context` no se puede citar: se crea uno propio como `hipotesis` con
  `mcc brain new`, sin copiar la ficha (AD-21).
- Assumption: la hipótesis es obligatoria para todo vídeo generado con motor, no para el material real.
- Assumption: que solo cambie una cosa respecto a otros vídeos lo juzga quien revisa. `mcc` solo garantiza que se declara una.
- Los códigos `EVIDENCE_MISSING`, `INVALID_TRANSITION` y `LEARNING_NOT_FOUND` se reutilizan; `details.evidence` gana `cited_reason`. Códigos
  nuevos: `SIGNAL_NOT_FOUND` (4) y `REASON_INVALID` (3, con `details.field`). Aviso: `VARIABLE_NOT_COMPARABLE`. Evento: `video.reason_cited`.
- Ficheros que cambia: `src/mcc/workspace/`, las fachadas de `src/mcc/trends/` y `src/mcc/brain/`, `schemas/error-codes.json`, el cableado de
  `cli` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
