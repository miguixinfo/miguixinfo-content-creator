---
id: 3
type: story
title: "Miguel abre un vídeo y salta a cualquier instante"
parent: epic-dashboard
covers: ["E10-REQ-02"]
okrs: ["OKR-6"]
invariants: ["INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2, "4.8"]
refined: true
hitl: false
risk: medium
---

# Miguel abre un vídeo y salta a cualquier instante

## Description

Desde la biblioteca, Miguel abre un vídeo y lo ve. Puede saltar al final sin esperar a que cargue entero, pasar de una versión a otra y saber
de dónde sale cada una.

- **Ver.** La página reproduce la última versión y deja moverse por ella.
- **Servir sin abrir la puerta.** El servidor manda solo el trozo que pide el navegador, y solo de un render registrado. Nunca sirve una
  carpeta, ni recibe una ruta.
- **Situarse.** El segundo exacto está a la vista y se puede avanzar fotograma a fotograma. Las historias 5 y 6 lo usan para elegir un tramo.

## Requirements

- **E10-REQ-02 — Reproducción:** CUANDO Miguel abre un vídeo, el panel debe permitir saltar a cualquier instante.
- **E10-REQ-02.1 — Por trozos:** CUANDO el navegador pide un rango de bytes, el panel debe responder 206 con ese rango.
- **E10-REQ-02.2 — Rango imposible:** SI el rango empieza después del final, ENTONCES el panel debe responder 416.
- **E10-REQ-02.3 — Solo renders:** El panel debe servir solo el archivo que `mcc asset resolve` da para un render del proyecto pedido.
- **E10-REQ-02.4 — Fuera del sitio:** SI el archivo no está en la carpeta `renders/` de un vídeo o es un enlace, ENTONCES el panel debe rechazarlo.
- **E10-REQ-02.5 — Archivo cambiado:** SI el archivo cambia mientras se sirve, ENTONCES el panel debe cortar la respuesta.
- **E10-REQ-02.6 — Sin sesión:** SI la petición de un vídeo no trae el permiso de lectura de la sesión, ENTONCES el panel debe responder 401.
- **E10-REQ-02.7 — Versiones:** El panel debe listar las versiones del vídeo con su número, si son de prueba o finales, su duración y su fecha.
- **E10-REQ-02.8 — La aprobada:** El panel debe señalar qué versión está aprobada y cuál es la última final.
- **E10-REQ-02.9 — Segundo y fotograma:** El reproductor debe mostrar el segundo actual con tres decimales y avanzar o retroceder un fotograma.
- **E10-REQ-02.10 — No se puede ver:** SI el navegador no puede reproducir la versión, ENTONCES el panel debe decirlo y mantener lo demás.
- **E10-REQ-02.11 — Sin copia:** El panel nunca debe copiar un vídeo a su carpeta, a la página ni a la caché del navegador.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-13` — Proyectos aislados
- Must not change: la sesión y las comprobaciones de la historia 2, ni ningún archivo del almacén: esta historia solo lee.
- Reglas de seguridad: un render es un medio privado. No se guarda en el navegador, no aparece en registros con su ruta y nunca entra en git ni
  en el paquete de la página.
- Fuera de alcance: recortar (historia 5), originales, copias ligeras y hojas de fotogramas, y convertir un vídeo para el navegador.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-02 | Vídeo de 60 segundos con el segundo dibujado; saltar al 55 | Se ve el 55 sin haber bajado el archivo entero | Test de navegador que cuenta bytes |
| E10-REQ-02.1 | `bytes=0-99`, `bytes=500-` y `bytes=-100`; sin rango | 206 con los bytes exactos y `Content-Range`; 200 | Test por caso |
| E10-REQ-02.2 | Rango tras el final; varios rangos; rango mal escrito | 416; 416; 200 completo | Test por caso |
| E10-REQ-02.3 | Render de otro proyecto; identificador inventado | 404; ningún byte | Test por caso |
| E10-REQ-02.4 | `mcc` falso que da `project.yaml`, `library/raw/a.mp4`, un enlace y una carpeta | Rechazados | Test por caso |
| E10-REQ-02.5 | Archivo reemplazado y archivo recortado a mitad | La respuesta se corta; no mezcla bytes | Test de integración |
| E10-REQ-02.6 | Sin permiso; con el de otra sesión | 401 | Test por caso |
| E10-REQ-02.7, 02.8 | Tres versiones, la segunda aprobada | Tres filas; las dos marcas donde tocan | Test de navegador con `mcc` real |
| E10-REQ-02.9 | Vídeos a 30 y a 30000/1001; diez avances | El fotograma dibujado es el esperado | Test de navegador |
| E10-REQ-02.10 | Archivo que no es un vídeo; vídeo sin ningún render | Texto claro; el resto de la página funciona | Test de componente |
| E10-REQ-02.11 | Recorrido completo | `Cache-Control: no-store`; ningún medio en `dashboard/` | Test que lo busca |
| INV-13 | Dos proyectos | Huellas del almacén iguales | Comprobación común de la historia 2 |

Verify: Saltar al final de un vídeo de ejemplo empieza a reproducir desde ese punto.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- design — `docs/design/dashboard/` (historia 8: vídeo)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25: el navegador envía identificadores, nunca rutas)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10 (`GET /media/:render_id`) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`asset resolve` y `renders[]`)

## Notes

- Risk: medio, porque es el único sitio donde el servidor abre un archivo del almacén. La entrada decía bajo: sube por eso.
- Tamaño: unas 700 líneas con tests, en una PR.
- Cómo se sirve: el servidor pide la ruta a `mcc asset resolve`, comprueba que la ruta real esté en `projects/<p>/videos/<v>/renders/` bajo la raíz
  que dice `mcc config show`, abre una vez sin seguir enlaces y lee de ese descriptor. Guarda la respuesta por `render_id`, tamaño, fecha e
  inodo; si algo cambia, vuelve a preguntar.
- Un vídeo no puede mandar la cabecera de la sesión. Lleva una cookie aparte, `HttpOnly`, `SameSite=Strict` y con ruta `/media`, que solo sirve
  para leer. Si se filtra a otro servidor local, no permite cambiar nada.
- También comprueba `Host` y `Sec-Fetch-Site`. Una petición sin `Sec-Fetch-Site` se admite solo si trae la cookie.
- No se crea `vNNN-proxy.mp4`: los renders finales y de prueba salen en H.264, que los navegadores reproducen. contracts-outline.md
  nombraba ese proxy; el arquitecto confirma que sobra.
- Un fotograma son `1 / fps` segundos de esa versión. La cadencia exacta sale de `frame_rate` si existe y, si no, de `fps`.
- Assumption: la fecha y la cadencia de una versión están en `renders/vNNN.json`, que ninguna orden enseña. `mcc asset resolve` las devuelve como
  campos nuevos `created_at` y `frame_rate`, o `null` en un render importado. El arquitecto lo confirma.
- Códigos nuevos: ninguno.
- Ficheros que cambia: `dashboard/`, `src/mcc/workspace/` (`asset resolve`) y contracts-outline.md.
- Definición de hecho: `make check`, `make dashboard` y `gate` en verde.
