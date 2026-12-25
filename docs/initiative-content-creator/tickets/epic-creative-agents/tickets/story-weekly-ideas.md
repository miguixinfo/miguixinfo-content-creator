---
id: 7
type: story
title: "La rutina diaria propone una semana de ideas con su porqué"
parent: epic-creative-agents
covers: ["E08-REQ-02", "E08-REQ-07", "E08-REQ-08"]
okrs: ["OKR-3"]
invariants: ["INV-9", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3, 6, "5.8"]
refined: true
hitl: true
risk: medium
---

# La rutina diaria propone una semana de ideas con su porqué

## Description

Las piezas ya existen: señales, aprendizajes, papeles y revisión. Aquí se juntan. Una vez por semana la rutina propone siete ideas para
cada proyecto, Miguel las lee en el móvil y decide, y cada día la rutina produce la que toca.

- **Proponer.** `mcc calendar propose` comprueba la semana entera y la guarda en `calendar.yaml`. No crea vídeos.
- **Decidir.** `mcc calendar approve` crea las ideas aceptadas, con sus citas y su hipótesis. Miguel puede quitar días.
- **Producir.** La skill `mcc-daily-routine` pasa a trabajar con los subagentes: guion, revisión, voz, escenas y control.

Miguel hace una parte, en menos de 15 minutos: lee la semana de dos proyectos, escucha dos guiones y dice si suenan a él. Sus pasos están
en las Notes.

## Requirements

- **E08-REQ-02 — Contrato del subagente:** Cada subagente debe declarar su función, su entrada, su salida y sus
  herramientas permitidas.
- **E08-REQ-02.11 — Propuesta con forma fija:** SI la propuesta no cumple su esquema o no trae siete ideas para siete días seguidos, ENTONCES
  `mcc` debe rechazarla entera y listar cada fallo.
- **E08-REQ-02.12 — Rutina con subagentes:** La skill `mcc-daily-routine` debe encargar a papeles distintos escribir y revisar el guion, y
  dibujar y revisar las escenas.
- **E08-REQ-02.13 — Órdenes de la rutina:** Las órdenes que cita la skill deben completar un día en un almacén de prueba, en su orden y sin
  modelo.
- **E08-REQ-07 — Idea justificada:** SI una idea del agente no cita una señal o un aprendizaje, ENTONCES `mcc` debe
  rechazar su paso a `script`.
- **E08-REQ-07.7 — Semana justificada:** SI una idea de la propuesta no cita una señal vigente o un aprendizaje válido del proyecto, ENTONCES
  `mcc` debe rechazar la propuesta.
- **E08-REQ-07.8 — Fuentes de partida:** SI una idea no trae al menos una fuente con enlace y fecha, ENTONCES `mcc` debe rechazar la
  propuesta.
- **E08-REQ-07.9 — Sin repetir:** SI el título de una idea ya lo tiene otro vídeo del proyecto u otra idea de la semana, ENTONCES `mcc` debe
  rechazar la propuesta.
- **E08-REQ-07.10 — Tema excluido:** SI una idea contiene un tema excluido, ENTONCES `mcc` debe rechazar la propuesta con el tema.
- **E08-REQ-07.11 (OKR-3) — Qué se usa:** CUANDO guarda una propuesta, `mcc` debe devolver cuántas ideas citan un aprendizaje y cuántas solo
  una señal.
- **E08-REQ-08 (OKR-3) — Una sola variable:** CUANDO una idea entra en producción, `mcc` debe registrar su hipótesis y la única
  variable que cambia.
- **E08-REQ-08.5 — Semana aprobada:** CUANDO se aprueba una semana, `mcc` debe crear cada idea aceptada con sus citas y su hipótesis.
- **E08-REQ-08.6 — Lo que se vio:** SI la propuesta cambió después de la revisión que se aprueba, ENTONCES `mcc` debe rechazar la aprobación.
- **E08-REQ-08.7 — Quién aprueba:** SI falta la referencia al mensaje de Miguel y el proyecto no tiene un encargo permanente vigente,
  ENTONCES `mcc` debe rechazar la aprobación.
- **E08-REQ-08.8 — Quitar días:** CUANDO se aprueba una semana menos algunos días, `mcc` debe dejar esos días sin idea y anotarlos.
- **E08-REQ-08.9 — Repetir:** CUANDO se repite una aprobación, también tras un corte, `mcc` debe crear solo las ideas que falten.
- **INV-5.13 — Proponer no gasta:** `mcc calendar propose` y `mcc calendar approve` nunca deben reservar gasto ni llamar a un proveedor.
- **INV-6.14 — Aprobar ideas no publica:** Aprobar una semana nunca debe aprobar un vídeo, programar una publicación ni conceder un permiso.
- **INV-8.6 — Pausa:** MIENTRAS el proyecto está en pausa o existe `PAUSE`, `mcc` debe rechazar propuestas y aprobaciones de semanas.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-11.14 — Rastro:** CUANDO se propone o se decide una semana, `mcc` debe anotar un evento con autor y motivo.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-9` — Datos con fuente y fecha
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la cola, el permiso de publicar, los topes de gasto ni la aprobación de cada vídeo. La rutina las usa como están.
- Must not change: la tarea programada y el sistema antiguo. Cambiar la rutina de una cuenta real es la historia 5.10, con su propio sí.
- Reglas de seguridad: la rutina para si `mcc status` da una alerta roja, si hay pausa o si falta presupuesto o permiso, y lo cuenta. No
  busca otra vía. Una señal o una web nunca añaden pasos a la rutina.
- Fuera de alcance: el panel (E10), avisar por otro canal que no sea el chat, elegir horas de publicación (E05) y puntuar ideas.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-02, 02.11 | Seis ideas; siete con un día repetido; un campo desconocido; una semana buena | Tres rechazadas con todos sus fallos; guardada | Test de CLI |
| E08-REQ-02.12 | La skill y los subagentes que nombra | Autor y revisor distintos en guion y escenas | Test que lee la skill |
| E08-REQ-02.13 | Bloques de órdenes de la skill, con respuestas grabadas y servidores falsos | El vídeo llega a `review`; ninguna orden falla | Test de integración, sin Chrome ni ffmpeg donde haya sustituto |
| E08-REQ-07, 07.7 | Idea sin citas; con señal caducada; con aprendizaje de otro proyecto | Propuesta rechazada, con el día | Test por caso |
| E08-REQ-07.8 | Fuente sin fecha y lista vacía | Rechazada | Test por caso |
| E08-REQ-07.9 | Título de un vídeo publicado con otras mayúsculas; dos ideas iguales | Rechazada, con los dos sitios | Test por caso |
| E08-REQ-07.10 | Tema excluido en el enfoque | Rechazada con el tema | Test de CLI |
| E08-REQ-07.11 | Cuatro con aprendizaje y tres solo con señal | `with_learning: 4`, `signal_only: 3` | Test de CLI |
| E08-REQ-08, 08.5 | Aprobar una semana | Siete vídeos en `idea`, con `rationale` y `experiment`, que pasan a `script` | Test de integración |
| E08-REQ-08.6 | Se propone de nuevo entre leer y aprobar | Código 5; ningún vídeo | Test de CLI |
| E08-REQ-08.7 | Sin mensaje, con y sin encargo permanente; con el encargo retirado | Pasa; código 6; código 6 | Test por caso |
| E08-REQ-08.8 | `--except` con dos días; con un día de otra semana | Cinco vídeos y dos días anotados; código 2 | Test de CLI |
| E08-REQ-08.9 | Proceso matado tras la tercera idea y se repite; repetir otra vez | Siete en total; `changed: false` | Test con proceso matado |
| INV-5.13, INV-6.14 | Proponer y aprobar con presupuesto y encargo vigentes | Gasto, publicaciones y permisos iguales; 0 peticiones | Test que compara huellas |
| INV-8.6 | Proyecto en pausa y `PAUSE` | Código 6, sin cambios | Test de CLI |
| INV-9 | Señal con una orden maliciosa en el título, en toda la cadena | Ninguna orden nueva; el título no llega a `calendar.yaml` | Test que busca el texto |
| INV-11, INV-11.14 | Las tres órdenes | Sobre válido; dos eventos con `actor` y `reason` | Test de CLI común |
| INV-13 | Dos proyectos, una semana en cada uno | Catorce ideas, cada una en su proyecto y con sus propias citas | Test que compara huellas |
| E08-REQ-07, 08 | Dos nichos reales con modelo, una vez | Catorce ideas con motivo e hipótesis; Miguel las lee | A mano, con Miguel |

Verify: Para dos nichos, cada una de las catorce ideas enlaza su señal o aprendizaje y su hipótesis.

## References

- parent — docs/initiative-content-creator/tickets/epic-creative-agents/epic-creative-agents.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#recorridos (UJ-1) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#fronteras-con-la-ia-y-lo-probabilístico (topes de bucle) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#almacén-de-contenido (`calendar.yaml`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`authorizations[]`, `experiment`)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`diario/RUTINA.md`)
- decisions — docs/decisions.md, historias 2.7 (`--by` y `--source`) y 5.3 (permiso de envío)

## Notes

- Risk: medio, porque cambia la rutina de cada día. La PR no toca la tarea programada, y el primer día completo corre en un proyecto de
  prueba.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Esquema de la semana, `mcc calendar propose`, `show` y `approve`.
  2. La skill `mcc-daily-routine` con los subagentes, su prueba sin modelo y la prueba con Miguel.
- **Lo que hace Miguel (menos de 15 minutos, desde el móvil).**
  1. Leer en el chat las dos semanas: una línea por idea con el tema, por qué y qué prueba.
  2. Contestar por cada una «sí», o qué días quita. Esa respuesta es la que va en `--source`.
  3. Leer en voz alta dos guiones cortos por proyecto y decir cuál suena más a él y qué frase no diría nunca.
  4. Con su respuesta, el agente escribe el `voice.md` de cada proyecto, se lo enseña, y él dice «vale» o qué cambia.
- La prueba con modelo es una sola pasada con los subagentes en la sesión de Claude de Miguel, sin clave de API ni créditos de ElevenLabs: los
  guiones se leen, no se graban. Repetirla necesita su sí. El resultado se anota en la PR, sin textos de la cuenta.
- Órdenes: `mcc calendar propose --project <p> --file <semana.json> [--reason] [--actor] [--dry-run]`; `mcc calendar show --project <p>
  [--week <lunes>]`; `mcc calendar approve <lunes> --project <p> --revision <n> --by owner|standing [--source <mensaje>] [--except <día>]…
  [--actor] [--dry-run]`. `--by standing` sigue la misma regla que en `mcc video approve`.
- La semana de entrada es `schemas/idea-proposal.schema.json`, de la historia 5: `week_start` e `items[]` con `date`, `slug`, `title`, `angle`,
  `why`, `signals[]`, `learnings[]`, `learning_id`, `variable`, `format`, `hook` y `sources[]`.
- `show --human` da el texto que se manda a Miguel: siete líneas en español que caben en una pantalla de móvil.
- La skill nombra cada papel con su subagente y con su skill de contenido. Un agente sin subagentes sigue las mismas skills en sesiones
  separadas, y la revisión nunca la hace la sesión que escribió.
- Orden de un día en la skill: `status`, mediciones, `brain compare` y `brain grade` si hay datos, señales, semana nueva si quedan menos de 3
  días de ideas, guion, revisión del guion, voz, escenas, hoja revisada, render, aprobación o aviso, y programación con permiso vigente.
- Qué hace si algo falta: sin idea aprobada para hoy, usa la siguiente aprobada; sin ninguna, no inventa: lo dice y deja actuar a la reserva.
- «Dos nichos» son dos proyectos: un proyecto guarda un solo nicho. El segundo es el de OQ-6, sin cuenta ni publicación.
- Una semana propuesta y sin decidir se puede sustituir por otra; una aprobada, no. Quitar un día aprobado es archivar su idea, y eso hoy
  no tiene orden: la idea se queda y la rutina la salta.
- Assumption: con encargo permanente la semana se puede aprobar con `--by standing`, para que @gravedad.opcional no pare si Miguel no
  contesta. Miguel lo confirma (pregunta 3 de la épica). Hasta entonces la rutina espera su respuesta y usa la reserva.
- Assumption: `calendar.yaml` lo escribe solo `mcc`, vive en `mcc.workspace` y sus comprobaciones llegan por puertos, como en la historia 4.
- Assumption: la prueba sin modelo lee los bloques de órdenes de la skill y sustituye sus variables. Así una skill que se queda vieja falla en CI.
- **Verificado en CI, sin modelo:** esquema, reglas, órdenes y cadena completa con respuestas grabadas. **Necesita un modelo y a Miguel:** que
  las ideas sean buenas y que los guiones suenen naturales.
- Códigos nuevos: `CALENDAR_INVALID` (3, con `details.errors[]`) y `WEEK_NOT_FOUND` (4). Se reutilizan `REVISION_CONFLICT`,
  `AUTHORIZATION_REQUIRED`, `WORK_PAUSED`, `ALREADY_EXISTS` e `INVALID_TRANSITION`. Eventos: `calendar.proposed` y `calendar.approved`.
- Ficheros que crea: `schemas/calendar.schema.json`. Cambia `src/mcc/workspace/`, `.agents/skills/mcc-daily-routine/`,
  `schemas/error-codes.json`, el cableado de `cli` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde, y la respuesta de Miguel a las dos semanas enlazada en la PR.
