# Estados del panel

Una fila por pantalla y estado, con el texto exacto. La columna «Dibujo» lleva al estado en `index.html`; si dice «igual que», no se ha
dibujado aparte y se hace con la misma pieza.

Los textos cambian solo en lo que es dato: proyecto, cuenta, versión, duración y cantidades. Donde sale un código, va precedido de
«Código para el agente:».

`WRITE_LOCKED` ya existe en `schemas/error-codes.json`. `AGENT_LIMIT_REACHED`, `JOB_INTERRUPTED`, `CONNECTION_LOST` y `SESSION_EXPIRED` son
propuestas de este diseño para fallos del propio panel; los confirma la historia que los construya. Son del panel: no entran en `schemas/`.

## Comunes a todas las pantallas

| Estado | Texto | Botón | Código | Dibujo |
| --- | --- | --- | --- | --- |
| Error de una orden | «No se ha podido leer la biblioteca». «Otro programa está guardando cambios en este momento. Espera un minuto y vuelve a intentarlo. Tus vídeos están bien.» El título dice qué ha fallado; la frase sale de la pista del error | Volver a intentar | El de la orden; en el ejemplo, `WRITE_LOCKED` | [error](index.html#e-error) |
| El panel no responde | «Puede que se haya cerrado o que el ordenador esté dormido. Lo vuelvo a intentar cada pocos segundos. Mientras tanto no se puede decidir.» | Probar ahora | `CONNECTION_LOST` | [sinConexion](index.html#e-sinConexion) |
| Sesión caducada | «La sesión ha caducado». «El panel cierra la sesión a las 12 horas para que nadie más pueda usarlo. No se ha perdido nada: tus recortes, cambios y aprobaciones están guardados.» «Para volver a entrar, abre otra vez el icono del panel en este ordenador.» | Ninguno | `SESSION_EXPIRED` | [caducada](index.html#e-caducada) |
| Permiso pendiente, desde otra pantalla | «El agente espera tu permiso», y un 1 en Conversación | Contestar | Ninguno | [permisoFuera](index.html#e-permisoFuera) |

## Por decidir

| Estado | Texto | Botón | Dibujo |
| --- | --- | --- | --- |
| Normal | «3 vídeos esperan tu decisión». «Y 4 avisos más, debajo de los vídeos.» | Ver, en cada vídeo | [decidir](index.html#decidir) |
| Vacío | «No hay nada por decidir». «Cuando el agente termine un vídeo o necesite una respuesta tuya, aparecerá aquí.» | Ver la biblioteca | [vacio](index.html#e-vacio) |
| Solo avisos | «Ningún vídeo por decidir». «Y 4 avisos más, debajo de los vídeos.» | Los de cada aviso | Igual que Normal |
| Cargando | «Cargando lo que tienes por decidir…» | Ninguno | [cargando](index.html#e-cargando) |
| Gasto pendiente | «Gastar 600 créditos de voz». «Para la voz de un vídeo. Hoy van 700 de los 1.000 que pusiste de tope, y con esto te pasas. Tu sí vale 24 horas y solo para este gasto.» Dentro del tope no se pregunta | Aprobar el gasto; Ahora no | [decidir](index.html#decidir) |
| Ideas de la semana | «Ideas para la semana». «Quita las que no te convenzan. El agente solo hará las marcadas.» | Cancelar; Aprobar 5 ideas | [semana](index.html#e-semana) |
| Vídeos sin traer | «3 vídeos en Drive sin traer». «Ocupan 412 MB. Hasta que los traigas no se pueden ver aquí.» | Traer a este ordenador | [decidir](index.html#decidir) |
| Trabajo en curso | «Trayendo 3 vídeos de Drive». «52 % de 412 MB. Puedes seguir con otra cosa.» | Ninguno | Igual que Trabajo en curso de Vídeo |

## Biblioteca

| Estado | Texto | Botón | Dibujo |
| --- | --- | --- | --- |
| Normal | Los vídeos con su estado; «Todos (8)» en el filtro | Abrir, en cada vídeo | [biblioteca](index.html#biblioteca) |
| Vacío | «Este proyecto todavía no tiene vídeos». «Pídele uno al agente en la conversación. Cuando empiece, lo verás aquí como borrador.» | Ninguno | [bibVacia](index.html#e-bibVacia) |
| Cargando | «Cargando la biblioteca…» | Ninguno | Igual que Cargando de Por decidir |
| Proyecto en pausa | «proyecto-b está en pausa». «No se publica nada en @ejemplo.dos hasta que lo reanudes. Puedes ver, recortar y aprobar vídeos.» La franja dice «En pausa» | Reanudar el proyecto | [pausa](index.html#e-pausa) |
| Proyecto sin nube | «proyecto-b no tiene nube». «Sus vídeos solo están en este ordenador. Si se estropea, se pierden. Para tener una copia en Drive, pídeselo al agente.» | Pedírselo al agente | [sinNube](index.html#e-sinNube) |

## Vídeo

| Estado | Texto | Botón | Código | Dibujo |
| --- | --- | --- | --- | --- |
| Normal | «Versión 3». «Final, la última» | Recortar; Pedir un cambio; Rechazar; Aprobar la v3 | Ninguno | [video](index.html#video) |
| Cargando | «Cargando el vídeo…» | Ninguno | Ninguno | Igual que Cargando de Por decidir |
| Título de 200 caracteres | Dos líneas y puntos suspensivos | Ver el título entero; Acortar el título | Ninguno | [videoB](index.html#e-videoB) |
| Trabajo en curso | «Recortando el vídeo», «62 %»; al final, «Comprobando la calidad» | Cancelar el recorte | Ninguno | [enCurso](index.html#e-enCurso) |
| Trabajo cancelado | «Recorte cancelado. No se ha creado ninguna versión.» | Ninguno | Ninguno | Igual que Aprobación cancelada |
| Trabajo cortado | «El recorte se quedó a medias». «El panel se cerró antes de terminar. No se ha creado ninguna versión y la 3 sigue igual. No lo repito solo.» | Recortar otra vez | `JOB_INTERRUPTED` | [cortado](index.html#e-cortado) |
| Cambiado mientras se miraba | «Este vídeo ha cambiado mientras lo mirabas». «Acaba de llegar la versión 4. Mírala antes de decidir.» | Ver la versión 4 | Ninguno | [cambiado](index.html#e-cambiado) |
| Salida antes de la entrada | «La salida tiene que ir después de la entrada.» | Recortar, apagado | Ninguno | [tramoMal](index.html#e-tramoMal) |
| Salida fuera del vídeo | «La salida está fuera del vídeo. Dura 0:24.» | Recortar, apagado | Ninguno | Igual que la anterior |
| Tramo demasiado corto | «El tramo tiene que durar al menos 1 segundo.» | Recortar, apagado | Ninguno | Igual que la anterior |
| Pedir un cambio | «¿Qué cambiamos?». «Versión 3, de 0:08,000 a 0:16,000». «Dilo con tus palabras». «Mientras el agente lo cambia no podrás aprobarlo. La versión 3 se conserva.» Sin texto: «Escribe qué quieres cambiar.» | Cancelar; Enviar al agente | Ninguno | [cambio](index.html#e-cambio) |
| Rechazar | «¿Por qué lo rechazas?». «El agente leerá el motivo para no repetirlo. Si solo quieres arreglar algo, pide un cambio.» Sin motivo: «Escribe el motivo, aunque sea corto.» | Cancelar; Rechazar la v3 | Ninguno | [rechazo](index.html#e-rechazo) |
| Confirmación pendiente | «¿Apruebas este vídeo para @ejemplo.uno?». «Versión 5 · 0:22». «Huella del vídeo a3f9…c21». «Con tu sí, esta versión y ninguna otra se podrá publicar en @ejemplo.uno. Aprobar no la publica ni le pone fecha.» Al pulsar, el botón dice «Confirma con tu dedo o tu cara…» | Cancelar; Aprobar para @ejemplo.uno | Ninguno | [confPend](index.html#e-confPend) |
| Confirmación aceptada | «Aprobado para @ejemplo.uno». «Versión 5, huella a3f9…c21. Ya se puede publicar. Todavía no tiene fecha.» | Seguir con lo pendiente | Ninguno | [confSi](index.html#e-confSi) |
| Confirmación cancelada | «No se ha aprobado nada. El vídeo sigue en revisión.» | Los normales | Ninguno | [confNo](index.html#e-confNo) |

Un vídeo que no está en revisión cambia los botones de decidir por una nota:

| Estado del vídeo | Texto |
| --- | --- |
| Borrador | «Borrador». «El agente aún no lo ha terminado.» |
| Cambiándose | «El agente lo está cambiando». «Te avisará cuando haya versión nueva.» Botón «Conversación» |
| Aprobado | «Aprobado para @ejemplo.uno». «Versión 5, huella a3f9…c21. Sin fecha todavía.» |
| Programado | «Programado». «Saldrá en @ejemplo.uno el 30 de diciembre a las 19:00.» |
| Publicado | «Publicado en @ejemplo.uno». «Ya no se puede recortar ni cambiar.» |
| Rechazado | «Rechazado». «Motivo: demasiado largo y sin un hilo claro.» |
| Archivado | «Archivado». «Se conserva, pero no se va a publicar.» |

## Conversación

| Estado | Texto | Botón | Código | Dibujo |
| --- | --- | --- | --- | --- |
| Permiso pendiente | «¿Le dejas cambiar un archivo compartido?». Qué quiere hacer, en una frase, y «Lo que va a hacer, tal cual» con la acción literal. «Vale solo para esta vez. Si no contestas en 10 minutos, cuenta como no.» | No permitir; Permitir esta vez | Ninguno | [conversacion](index.html#conversacion) |
| Permiso contestado | «Permitido por ti, solo esta vez.», «No permitido.» o «Sin contestar: cuenta como no.» | Ninguno | Ninguno | Igual que la anterior, sin botones |
| Vacío | «Todavía no has hablado de este vídeo». «Escribe abajo qué quieres, o marca un tramo en el vídeo y pide el cambio desde allí.» | Enviar | Ninguno | Igual que Normal, sin mensajes |
| Cargando | «Cargando la conversación…» | Ninguno | Ninguno | Igual que Cargando de Por decidir |
| Trabajo en curso | «El agente está trabajando». En el hilo, «Montando el vídeo» y su avance | Parar | Ninguno | [conversacion](index.html#conversacion) |
| Trabajo parado | «Has parado al agente. No se ha creado ninguna versión y tu petición sigue guardada.» | Seguir con la petición | Ninguno | Igual que Agente parado, sin aviso arriba |
| Agente parado | «El agente está parado». «Se ha llegado al límite de uso del plan de Claude. Puedes seguir viendo, recortando y aprobando vídeos. Tienes 1 petición guardada.» En el hilo: «Guardado. Se entregará cuando el agente vuelva.» | Entregar la petición | `AGENT_LIMIT_REACHED` | [agenteParado](index.html#e-agenteParado) |

## Liberar espacio en Drive

| Estado | Texto | Botón | Dibujo |
| --- | --- | --- | --- |
| Normal | «Estos vídeos llevan más de dos semanas publicados. Marca los que quieras quitar de Drive. La copia de este ordenador no se toca. Drive no gana espacio hasta que vacíes su papelera.» Ninguno viene marcado: «0 marcados», «0,0 MB» | Borrar de Drive, apagado hasta marcar uno | [limpieza](index.html#e-limpieza) |
| Confirmación | «¿Borro 2 vídeos de Drive?». «De proyecto-a, la cuenta @ejemplo.uno:» y la lista de los marcados, con título y tamaño. «Van a la papelera de Drive y ocupan 85,1 MB. Ese espacio queda libre cuando la vacíes.» «La copia de este ordenador no se toca, y lo publicado sigue publicado.» | Cancelar; Borrar de Drive | [limpiezaConf](index.html#e-limpiezaConf) |
| Hecho | «Hecho: 85,1 MB en la papelera de Drive. Vacíala para liberar el espacio.» | Ninguno | Igual que Aprobación cancelada |
| Un vídeo ya no se puede quitar (`CLEANUP_NOT_ALLOWED`) | «No se ha borrado nada». «Al menos uno de los vídeos marcados ya no se puede quitar de Drive. Mira la lista otra vez: solo salen los que sí se pueden.» | Volver a la lista | Igual que Error de una orden |
| La lista ha cambiado (`REVISION_CONFLICT`) | «No se ha borrado nada». «Los vídeos han cambiado desde que los marcaste. Mira la lista otra vez antes de confirmar.» | Volver a la lista | Igual que Error de una orden |
| Vacío | «No hay nada que borrar». «Un vídeo aparece aquí cuando lleva dos semanas publicado y su copia sigue en Drive.» | Volver a Por decidir | [limpiezaNada](index.html#e-limpiezaNada) |
