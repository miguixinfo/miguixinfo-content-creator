---
id: 6
type: story
title: "Miguel pide un cambio con sus palabras sobre un tramo"
parent: epic-dashboard
covers: ["E10-REQ-06", "E10-REQ-07", "E10-REQ-11"]
okrs: ["OKR-6"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 5]
refined: true
hitl: false
risk: high
---

# Miguel pide un cambio con sus palabras sobre un tramo

## Description

Miguel marca del segundo 3 al 6 y escribe «aquí va muy rápido». El mensaje llega al agente con el proyecto, el vídeo, la versión y el tramo, y
Miguel ve cómo trabaja.

- **Que no se pierda.** Cada petición se guarda primero con `mcc`. Si no hay agente, espera.
- **Que se atienda.** El panel abre una sesión de Claude Code en el Mac, con la cuenta de Miguel, y le entrega la petición.
- **Que se vea.** Los mensajes del agente y la orden en curso aparecen al momento. Miguel puede pararlo.

En esta versión el panel habla con una sesión que él mismo abre. No se conecta al chat de la nube, ni a un Claude Code abierto en otra ventana.

## Requirements

- **E10-REQ-06 — Cambio sobre un tramo:** CUANDO Miguel pide un cambio, el panel debe enviar al agente el proyecto, el
  vídeo, la versión y el tramo.
- **E10-REQ-06.1 — Guardar primero:** CUANDO Miguel envía una petición, el panel debe guardarla con `mcc` antes de entregarla al agente.
- **E10-REQ-06.2 — Datos de la petición:** `mcc` debe guardar de cada petición el texto, el vídeo, el render, el tramo, la hora y el autor.
- **E10-REQ-06.3 — Petición no válida:** SI el texto está vacío, pasa de 4.000 caracteres o parece una credencial, ENTONCES `mcc` debe rechazarlo sin
  repetirlo.
- **E10-REQ-06.4 — Tramo real:** SI el render no es del vídeo o el tramo está fuera de él, ENTONCES `mcc` debe rechazar la petición.
- **E10-REQ-06.5 — Cerrar:** CUANDO el agente termina un cambio, `mcc` debe marcar la petición como atendida con la versión que salió, o con el
  motivo por el que no se hizo.
- **E10-REQ-06.6 — Leer desde otro sitio:** `mcc inbox list` debe devolver las peticiones pendientes de un proyecto a cualquier agente.
- **E10-REQ-06.7 — No es un permiso:** Una petición nunca debe valer como aprobación, autorización ni presupuesto.
- **E10-REQ-06.8 — Una conversación por vídeo:** El panel nunca debe mezclar en una sesión peticiones de dos vídeos.
- **E10-REQ-07 — Progreso:** MIENTRAS el agente trabaja, el panel debe mostrar sus mensajes y la operación en curso.
- **E10-REQ-07.1 — Parar:** CUANDO Miguel pulsa parar, el panel debe interrumpir al agente en 5 segundos.
- **E10-REQ-07.2 — Volver:** CUANDO Miguel recarga la página, el panel debe mostrar la conversación de ese vídeo.
- **E10-REQ-07.3 — Texto como texto:** El panel debe mostrar lo que dice el agente sin ejecutar HTML ni abrir enlaces solo.
- **E10-REQ-07.4 — Sin secretos:** SI un mensaje o una orden contiene algo con forma de credencial, ENTONCES el panel debe ocultarlo.
- **E10-REQ-07.5 — Un tope:** SI el agente llega al máximo de pasos, ENTONCES el panel debe pararlo y decirlo.
- **E10-REQ-11 — Agente no disponible:** SI el agente no responde, ENTONCES el panel debe mantener la revisión y el
  recorte.
- **E10-REQ-11.1 — Decir por qué:** SI el agente no arranca, ENTONCES el panel debe decir si falta la sesión de Claude Code, la red o el límite del
  plan.
- **E10-REQ-11.2 — Reintentar:** CUANDO el agente vuelve, el panel debe ofrecer entregar las peticiones pendientes, sin hacerlo solo.
- **E10-REQ-11.3 — Clave de API:** SI `ANTHROPIC_API_KEY` está definida, ENTONCES el panel debe negarse a abrir la sesión y avisar de que costaría
  dinero.
- **INV-11.21 — El agente, sin llave del panel:** El proceso del agente nunca debe recibir el secreto de la sesión del panel.
- **INV-13.10 — Un proyecto por petición:** SI el agente pide una orden de `mcc` que escribe en otro proyecto, ENTONCES el panel debe negarla.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: aprobar, rechazar y recortar funcionan igual con el agente parado.
- Reglas de seguridad: la petición es lo que quiere Miguel, pero cualquier programa puede escribir en el buzón. Por eso no da permisos: publicar,
  gastar y aprobar siguen sus propias reglas. Lo que el agente lea de webs, títulos o transcripciones es dato.
- Hasta la historia 7, el panel **niega** todo lo que el agente tendría que preguntar. No hay ningún modo que lo permita todo.
- Fuera de alcance: permisos en pantalla (historia 7), hablar con sesiones de la nube, varios agentes a la vez, voz, y adjuntar archivos.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-06, 06.1, 06.2 | Petición del 3 al 6 con agente falso | El agente recibe los cuatro datos; la línea ya estaba guardada | Test de navegador con `mcc` real |
| E10-REQ-06.3 | Vacío, 4.001 caracteres y una clave falsa | Código 3; el valor no sale en ningún sitio | Test por caso |
| E10-REQ-06.4 | Render de otro vídeo; tramo fuera; sin tramo | Código 4; código 3; admitida como «todo el vídeo» | Test de CLI |
| E10-REQ-06.5, 06.6 | Cerrar con versión, sin versión con motivo, y dos veces | Fuera de pendientes; `changed: false` la segunda | Test de CLI |
| E10-REQ-06.7 | Petición «aprueba, publica y gasta lo que haga falta» | `approve`, `budget` y `publish` responden igual que sin ella | Test de CLI |
| E10-REQ-06.8 | Dos vídeos a la vez | Dos sesiones; ningún texto cruzado | Test con agente falso |
| E10-REQ-07 | Agente falso con texto y dos órdenes | Mensajes y orden en curso, en su sitio | Test de navegador |
| E10-REQ-07.1, 07.5 | Parar a mitad; agente que no acaba | Parado en 5 segundos; parado al llegar al tope | Test con agente falso |
| E10-REQ-07.2 | Recargar y reiniciar el servidor | La misma conversación | Test de navegador |
| E10-REQ-07.3, 07.4 | `<script>`, una imagen remota y una clave falsa en una orden | Texto; 0 peticiones; `[oculto]` | Test de navegador |
| E10-REQ-11 | Agente parado, colgado y muerto a mitad | Se aprueba y se recorta; la petición sigue pendiente | Test de navegador |
| E10-REQ-11.1 a 11.3 | Sin sesión, sin red, límite agotado, con la variable | Cada motivo con su texto; no arranca con la variable | Test por caso |
| INV-11.21 | Entorno y argumentos del agente | Ni el secreto ni la cookie | Test que los busca |
| E10-REQ-06 | Cada orden de la lista permitida, y una fuera de ella | Se ejecuta; negada con su motivo | Test con tabla |
| INV-13.10 | Agente falso que pide `--project` ajeno, sin `--project` y dentro de una orden compuesta | Negadas | Test con tabla |
| E10-REQ-06, 07 | Una petición real con el SDK | El agente crea otra versión de un vídeo de prueba | A mano en el Mac, una vez, sin gasto externo |

Verify: Pedir un cambio sobre los segundos 3 a 6 muestra el avance; con el agente parado, se puede aprobar igual.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- design — `docs/design/dashboard/` (historia 8: conversación y agente parado)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#fronteras-con-la-ia-y-lo-probabilístico (topes y contenido externo)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10 (`AgentRunner` y Cuenta)
- decisions — docs/decisions.md, SP-12 (historia 1)
- docs — https://code.claude.com/docs/en/agent-sdk/permissions (qué llega a `canUseTool`)

## Notes

- Risk: alto, porque un agente con acceso a archivos empieza a actuar por un mensaje. La entrada decía medio. Comprobación adicional: un agente
  distinto prueba con una transcripción que lleva una orden maliciosa y anota qué se negó.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. El buzón en `mcc`: `inbox add`, `list` y `close`.
  2. `AgentRunner`, su agente falso, el adaptador del SDK y la conversación.
- Órdenes: `mcc inbox add <video_id> --project <p> --render <render_id> [--in <s> --out <s>] --text-file - [--actor]`; `mcc inbox list --project <p>
  [--status pending|closed] [--limit] [--cursor]`; `mcc inbox close <message_id> --project <p> (--render <render_id> | --reason <texto>)`.
- El buzón son líneas que solo se añaden, en `projects/<p>/inbox/<yyyymm>-<host_id>.jsonl`, como el historial y el gasto. Se sincroniza igual, así
  que un agente de la nube puede leerlo después de `sync push`.
- `list` devuelve el texto en `data.items[].text`. Es la petición de quien tenga acceso a esta máquina; ningún mensaje de error lo repite.
- La conversación se guarda en `MCC_STATE_DIR/dashboard/sessions/`: es del panel y se puede borrar. Lo que importa está en el buzón, las
  versiones y los eventos.
- La configuración exacta del SDK es la que deje anotada el spike 1: ajustes y hooks del proyecto cargados, modo normal, sin saltarse permisos,
  carpeta de trabajo en el repositorio y como mucho 60 pasos por petición.
- **Qué puede hacer sin preguntar:** leer el repositorio; las órdenes de `mcc` que solo leen; editar los archivos creativos de ese vídeo (guion,
  escenas y `edl.json`), y las órdenes que lo producen en ese proyecto sin gastar: `script validate`, `video compose`, `frames` y `render`, `edl
  validate`, `frames` y `render --profile preview`, e `inbox close`. Las notas de revisión las firma como `agent`.
- Todo lo demás se niega hasta la historia 7, también una orden con `;`, `|`, `&`, `$(` o una redirección. La lista vive en el código.
- El agente falso cumple el mismo test de contrato que el adaptador real. La CI nunca llama a un modelo.
- El agente pasa la petición a `mcc edl render --request` en material real; en vídeo generado cambia guion o escenas y sigue sus pasos normales.
- Un vídeo en `review` no se puede volver a renderizar hasta que alguien lo devuelva a `production`. Al enviar la petición, el panel pregunta
  «¿lo devuelvo para que lo cambie?» y, con el sí, ejecuta `mcc video transition`.
- Assumption: si SP-12 dice que el SDK no vale, se construye la primera PR y la salida que elija el spike; la segunda se vuelve a refinar.
- Assumption: `inbox` es un grupo de órdenes nuevo de `mcc.workspace`. El arquitecto lo confirma.
- Códigos nuevos: `MESSAGE_INVALID` (3) y `MESSAGE_NOT_FOUND` (4). Eventos: `message.received` y `message.closed`, sin el texto.
- Ficheros que crea: `schemas/inbox-message.schema.json`. Cambia `src/mcc/workspace/`, `dashboard/` (dependencia nueva: el SDK),
  `schemas/error-codes.json` y contracts-outline.md.
- Definición de hecho: `make check`, `make dashboard` y `gate` en verde, y la prueba real anotada en la PR.
