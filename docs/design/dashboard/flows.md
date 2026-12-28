# Recorrido del panel

UJ-5 entero, con lo que pasa en cada pantalla y la orden de `mcc` que hay detrás. Lo que dice «por construir» no existe todavía en `mcc`; su
forma exacta la fija la historia que se cita.

`<p>` es el proyecto. La interfaz nunca pide a Miguel un identificador: los pone el servidor.

## UJ-5: revisar, corregir y aprobar un vídeo

| Paso | Pantalla | Qué hace Miguel | Qué ve | Orden de `mcc` |
| --- | --- | --- | --- | --- |
| 1 | Por decidir | Abre el panel | «3 vídeos esperan tu decisión», por proyecto | `mcc video list --project <p> --status review` |
| 2 | Vídeo | Pulsa «Ver» | El vídeo, sus versiones y un aviso: «Los últimos segundos no tienen imagen» | `mcc asset resolve <render_id> --project <p>` |
| 3 | Vídeo | Mueve la salida a 0:22 y pulsa «Recortar a 0:22» | El avance, y al acabar «Versión 4 lista. La 3 se conserva.» | `mcc video trim <video_id>`, por construir (historia 5) |
| 4 | Vídeo | Marca de 0:08 a 0:16 y pulsa «Pedir un cambio» | «¿Qué cambiamos?», con la versión y el tramo | Ninguna |
| 5 | Conversación | Escribe «Aquí el texto tapa el planeta» y lo envía | Su petición con el tramo; el vídeo pasa a «Cambiándose» | `mcc inbox add <video_id>`, por construir (historia 6), y `mcc video transition <video_id> production --project <p>` |
| 6 | Conversación | Pulsa «Permitir esta vez» | Lo que el agente va a hacer, tal cual, y el avance del montaje | Ninguna: `AgentRunner.resolvePermission` |
| 7 | Vídeo | Pulsa «Ver» en «Versión 5 lista para revisar» | La versión 5, en el tramo que pidió cambiar | `mcc asset resolve <render_id> --project <p>` |
| 8 | Vídeo | Pulsa «Aprobar la v5» | La cuenta, la versión y la huella de lo que aprueba | Ninguna |
| 9 | Vídeo | Pulsa «Aprobar para @ejemplo.uno» y confirma con el dedo o la cara | «Aprobado para @ejemplo.uno» | `mcc video approve <video_id> --project <p> --render <render_id> --by owner --source <origen>` |
| 10 | Por decidir | Pulsa «Seguir con lo pendiente» | Lo que queda; el vídeo aprobado ya no está | `mcc video list --project <p> --status review` |

Un permiso vale una sola vez. Sin respuesta en 10 minutos, o si Miguel para al agente, cuenta como no.

En material real, el recorte cambia el EDL en lugar de usar `mcc video trim`; también está por construir (épica E07).

## Otros caminos

| Desde | Qué hace Miguel | Qué pasa | Orden de `mcc` |
| --- | --- | --- | --- |
| Vídeo | «Rechazar» y escribe el motivo, que es obligatorio | Vuelve a Por decidir con «Rechazado. No se publicará en @ejemplo.uno.» | `mcc video reject <video_id> --project <p> --reason <motivo>` |
| Vídeo | Cancela la aprobación | «No se ha aprobado nada. El vídeo sigue en revisión.» | Ninguna |
| Conversación | «No permitir» | El agente sigue sin tocar el archivo compartido | Ninguna: `AgentRunner.resolvePermission` |
| Conversación | «Parar» y después «Seguir con la petición» | No se crea ninguna versión y la petición se guarda | Ninguna: `AgentRunner.interrupt` |
| Por decidir | «Aprobar el gasto» | «Gasto aprobado: 1.200 créditos para proyecto-a.» | `mcc budget approve <quote_id> --project <p> --source <origen>` |
| Por decidir | «Ver las ideas», quita las que no quiere y aprueba | «5 ideas aprobadas para proyecto-a.» | `mcc calendar approve`, por construir (épica E08) |
| Por decidir | «Traer a este ordenador» | El avance, y al acabar «Los 3 vídeos de proyecto-b ya están aquí.» | `mcc sync pull --project <p> --execute` |
| Por decidir | «Elegir cuáles», marca y borra de Drive | Lo marcado va a la papelera de Drive | `mcc sync cleanup --project <p>` da la lista; el borrado está por construir (historia 6.6, parte B) |
| Biblioteca | «Reanudar el proyecto» | «proyecto-b vuelve a estar en marcha.» | `mcc project resume <p>` |
