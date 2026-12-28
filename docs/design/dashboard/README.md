# Diseño del panel de control

Es la especificación visual del panel (épica E10). La hizo Claude en Claude Design con datos inventados y Miguel la aprobó el
2026-12-28. Las historias 2 a 7 y la 9 construyen cada pantalla a partir de ella, en React. El HTML de esta carpeta no se copia: solo
enseña cómo tiene que quedar.

| Archivo | Qué tiene |
| --- | --- |
| [index.html](index.html) | Las cuatro pantallas a 390 y a 1.280 px y 25 estados a 390 px, en claro y en oscuro |
| [flows.md](flows.md) | El recorrido UJ-5 paso a paso, con la orden de `mcc` de cada paso |
| [states.md](states.md) | Cada estado con su texto exacto |
| [tokens.css](tokens.css) | Colores, letra, espacios y tamaños con nombre y valor |

`index.html` se abre con doble clic, sin red. Son pantallas quietas: los botones no hacen nada. Arriba se elige el tema.

## Pantallas

- **Por decidir** es la primera que se ve. Junta lo que espera a Miguel, por proyecto: primero los vídeos y debajo los avisos de gasto,
  ideas de la semana, espacio en Drive y vídeos sin traer.
- **Biblioteca** enseña los vídeos de un proyecto, con su estado y su última versión, y un filtro por estado.
- **Vídeo** tiene el reproductor, la entrada y la salida, las versiones y las comprobaciones. Recortar, pedir un cambio, rechazar y
  aprobar están siempre en la barra de abajo, sin desplazarse.
- **Conversación** es el hilo con el agente sobre un vídeo: mensajes, avance, permisos y parar.
- **Liberar espacio en Drive** se abre desde su aviso en Por decidir. No está en el menú.

Con menos de 900 px el menú va abajo y no sale en Vídeo, donde ese sitio es de los botones de decidir. Desde 900 px va a la izquierda.

## Reglas que no se ven en el dibujo

- «Aprobar» solo funciona con la última versión y si es final. Con una versión de prueba, una antigua, un trabajo en curso o un vídeo que ha
  cambiado, el botón está apagado.
- «Recortar» está apagado mientras el tramo sea el vídeo entero o esté mal puesto. Con un tramo válido dice cuánto durará:
  «Recortar a 0:22».
- Recortar crea una versión nueva y conserva la anterior.
- Para borrar de Drive, ningún vídeo viene marcado y la confirmación los nombra. Nunca dice que el espacio ya está libre: lo borrado
  sigue ocupando en la papelera.
- En Por decidir solo sale el gasto que pasa de un tope. Se aprueba ahí y nunca es un permiso de la conversación (E10-REQ-08.4).
- Los avisos cortos de abajo duran 4 segundos y desaparecen al cambiar de pantalla. No tapan los botones.

## Proyecto y cuenta

Cada cuenta tiene un color fijo, el mismo en claro y en oscuro. Lo llevan la franja de arriba y el botón de aprobar. El color nunca va solo:
siempre están también la letra, el proyecto y la cuenta.

| Pantalla | Dónde lo dice |
| --- | --- |
| Por decidir | Franja neutra «Todos los proyectos, @ejemplo.uno y @ejemplo.dos», y cada grupo con la franja de su cuenta |
| Biblioteca | Franja de la cuenta, y el selector con las dos cuentas |
| Vídeo | Franja de la cuenta, y el botón «Aprobar» en su color |
| Conversación | Franja de la cuenta, y la letra del proyecto en la lista de vídeos |
| Liberar espacio en Drive | Franja de la cuenta |
| Confirmar una aprobación | Franja de la cuenta, «¿Apruebas este vídeo para @ejemplo.uno?» y el botón «Aprobar para @ejemplo.uno» |
| Los demás diálogos | Franja de la cuenta |
| Cargando la primera vez y sesión caducada | Franja neutra con las dos cuentas |

## Estados de un vídeo

| En el panel | En `mcc` |
| --- | --- |
| Borrador | `idea`, `script` |
| Cambiándose | `production`, `render` |
| En revisión | `review` |
| Aprobado, Rechazado, Archivado | `approved`, `rejected`, `archived` |
| Programado, Publicado | No son estados de `mcc video list`: salen de las publicaciones del vídeo |

Esta correspondencia es una propuesta del diseño. La confirma la historia de la biblioteca.

## Accesibilidad

- Todo lo que se pulsa mide 44 px o más (`--toque`); los botones de decidir, 50 px (`--decidir`).
- El foco es un contorno de 3 px separado 2 px, visible en claro y en oscuro. En las filas de una lista va por dentro, y en la barra «El agente espera tu permiso»
  cambia de color para que se vea sobre su fondo.
- Los botones son botones y cada campo tiene su etiqueta. Los iconos del menú llevan texto.
- Un diálogo recibe el foco al abrirse y se cierra con Escape. Cerrar así el de aprobar no aprueba nada.
- El estado se lee en palabras; el color solo lo acompaña.
- Con «reducir movimiento» activado no hay animaciones.
- A 390 y a 1.280 px no hay desplazamiento horizontal.

Se midió en Chromium, con el prototipo y con `index.html`. No se ha probado en un teléfono de verdad.

Contraste de cada texto con su fondo. El mínimo es 4,5:1.

| Texto | Fondo | Claro | Oscuro |
| --- | --- | --- | --- |
| `--tx` | `--fondo` | 15,7:1 | 16,2:1 |
| `--tx` | `--sup` | 17,6:1 | 14,6:1 |
| `--tx` | `--sup2` | 14,2:1 | 11,8:1 |
| `--tx2` | `--fondo` | 7,0:1 | 9,3:1 |
| `--tx2` | `--sup` | 7,8:1 | 8,3:1 |
| `--tx2` | `--sup2` | 6,3:1 | 6,7:1 |
| `--bien` | `--fondo` | 6,5:1 | 10,6:1 |
| `--bien` | `--sup` | 7,2:1 | 9,5:1 |
| `--bien` | `--sup2` | 5,8:1 | 7,7:1 |
| `--ojo` | `--fondo` | 6,7:1 | 10,6:1 |
| `--ojo` | `--sup` | 7,4:1 | 9,6:1 |
| `--ojo` | `--sup2` | 6,0:1 | 7,7:1 |
| `--mal` | `--fondo` | 6,6:1 | 9,4:1 |
| `--mal` | `--sup` | 7,4:1 | 8,4:1 |
| `--mal` | `--sup2` | 6,0:1 | 6,8:1 |
| `--fondo` | `--tx` | 15,7:1 | 16,2:1 |
| `--cuenta-1-texto` | `--cuenta-1` | 8,2:1 | igual |
| `--cuenta-2-texto` | `--cuenta-2` | 9,1:1 | igual |

## Letra

El panel usa Atkinson Hyperlegible Next, y la variante Mono para huellas y códigos. El panel tiene que llevar los archivos
consigo, porque la página no pide nada a la red. El control de medios rechaza hoy `.woff2` en git y es una ruta protegida: la historia que
la use decide de dónde salen. `index.html` no los trae: si no están instalados, se ve con la letra del sistema.
