---
id: 5
type: story
title: "Miguel recorta un vídeo y obtiene otra versión"
parent: epic-dashboard
covers: ["E10-REQ-03", "E10-REQ-04", "E10-REQ-05"]
okrs: ["OKR-6"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [4, "7.10"]
refined: true
hitl: false
risk: medium
---

# Miguel recorta un vídeo y obtiene otra versión

## Description

A un vídeo le sobran los dos últimos segundos. Miguel marca dónde empieza y dónde acaba, pulsa recortar y tiene otra versión. La anterior
sigue ahí.

- **Vídeo generado.** `mcc video trim`, que nace aquí, crea un final nuevo y lo pasa por el mismo control de calidad.
- **Material real.** `mcc edl trim` cambia la lista de cortes y monta una vista previa. El vídeo nunca se corta por su cuenta.
- **Esperar sin bloquear.** Un recorte tarda. El panel guarda cada trabajo, enseña su avance y deja seguir usando lo demás.

## Requirements

- **E10-REQ-03 (OKR-6) — Misma puerta:** CUANDO Miguel aprueba, rechaza o recorta, el panel debe ejecutar la operación con
  `mcc`.
- **E10-REQ-03.20 — Trabajo en segundo plano:** CUANDO se pide un recorte, el panel debe responder antes de 1 segundo con un identificador de
  trabajo.
- **E10-REQ-03.21 — Avance:** MIENTRAS un trabajo corre, el panel debe mostrar su etapa y su porcentaje.
- **E10-REQ-03.22 — Volver a la página:** CUANDO Miguel recarga o vuelve más tarde, el panel debe mostrar los trabajos en curso y los terminados.
- **E10-REQ-03.23 — Trabajo cortado:** SI el panel se cierra con un trabajo a medias, ENTONCES al volver debe marcarlo como cortado y no
  repetirlo solo.
- **E10-REQ-03.24 — Cancelar:** CUANDO Miguel cancela un trabajo, el panel debe parar su proceso sin dejar una versión nueva.
- **E10-REQ-04 (OKR-6) — Recorte:** CUANDO Miguel fija una entrada y una salida, el panel debe pedir una versión nueva con ese
  tramo.
- **E10-REQ-04.1 — Marcar:** El panel debe permitir fijar entrada y salida con el segundo actual y escribiéndolas.
- **E10-REQ-04.2 — Ver antes:** CUANDO hay entrada y salida, el reproductor debe poder repetir solo ese tramo.
- **E10-REQ-04.3 — La anterior, intacta:** Recortar nunca debe modificar el archivo ni el registro de una versión anterior.
- **E10-REQ-04.4 — Exacto:** La versión recortada debe durar el tramo pedido, con un fotograma de margen.
- **E10-REQ-04.5 — Vídeo generado:** CUANDO se recorta un vídeo generado, `mcc video trim` debe registrar un render final con su versión de origen
  y dejar el vídeo en `review`.
- **E10-REQ-04.6 — Control de calidad:** SI la versión recortada no pasa el control, ENTONCES `mcc` debe rechazarla sin registrar una versión.
- **E10-REQ-04.7 — Sin perder calidad:** CUANDO se recorta un recorte, `mcc` debe partir de la versión sin recortar.
- **E10-REQ-04.8 — Material real:** CUANDO se recorta material real, `mcc edl trim` debe cambiar `edl.json` y registrar una vista previa.
- **E10-REQ-04.9 — Cortes conservados:** `mcc edl trim` debe conservar el `id` y el motivo de cada corte que queda.
- **E10-REQ-04.10 — Aprobación retirada:** CUANDO se recorta un vídeo generado aprobado, `mcc` debe retirar la aprobación.
- **E10-REQ-04.11 — Qué ha cambiado:** El panel debe mostrar de qué versión sale cada recorte y qué cambió en su montaje.
- **E10-REQ-05 — Recorte no válido:** SI la salida no es posterior a la entrada, ENTONCES el panel debe rechazar el
  recorte.
- **E10-REQ-05.1 — También en `mcc`:** SI el tramo está fuera del vídeo, dura menos de 1 segundo o es el vídeo entero, ENTONCES `mcc` debe
  rechazarlo con código 3.
- **E10-REQ-05.2 — Versión vieja:** SI el render indicado no es la última versión de su clase, ENTONCES `mcc` debe rechazar el recorte con
  código 5.
- **E10-REQ-05.3 — Estado que no lo admite:** SI un vídeo generado no está en `review` ni en `approved`, ENTONCES `mcc` debe rechazar el recorte con
  código 5.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la composición, el guion y la voz de un vídeo generado; los originales; los perfiles de calidad.
- Must not change: cómo se valida y se monta un `edl.json` (historia 7.9) ni cómo se guardan sus versiones (7.10).
- Reglas de seguridad: el panel manda identificadores y dos números. El trabajo se guarda sin rutas del almacén ni textos de la cuenta.
- Fuera de alcance: quitar un trozo de en medio, unir vídeos, efectos y el render final del material real (historia 7).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-03, 04, 04.5 | Generado de 10 segundos; salida en el 8 | Final nuevo de 8 segundos, con `parent_render_id`, en `review` | Test de navegador con `mcc` real |
| E10-REQ-03.20, 03.21 | `mcc` falso que tarda y manda avances | Respuesta inmediata; el porcentaje sube | Test de navegador |
| E10-REQ-03.22, 03.23 | Recargar; matar el servidor a mitad | El trabajo sigue ahí; «cortado», sin orden nueva | Test con proceso matado |
| E10-REQ-03.24 | Cancelar durante la codificación | Proceso terminado; ninguna versión ni resto | Test de integración |
| E10-REQ-04.1, 04.2 | Marcar con teclado y escribir `3.500` | Los mismos valores; el tramo se repite | Test de navegador |
| E10-REQ-04.3 | Tres recortes seguidos | Las huellas anteriores no cambian | Test que compara huellas |
| E10-REQ-04.4 | Tramos a 30 y a 30000/1001 con el fotograma dibujado | Primer y último fotograma pedidos; sonido a la vez | Test de medios |
| E10-REQ-04.6 | Control que falla | `QUALITY_FAILED`; mismo estado y mismas versiones | Test de CLI |
| E10-REQ-04.7 | Recortar 2 a 8 y, de eso, 1 a 4 | Una sola recodificación, del 3 al 6 del original | Test de CLI que lee la procedencia |
| E10-REQ-04.8, 04.9 | Montaje de cuatro cortes con fundido, título y música; quitar 2 segundos por cada lado | `edl.json` válido con los mismos `id`; vista previa que dura lo pedido | Test de dominio con tabla y de integración |
| E10-REQ-04.8 | `edl.json` con cambios sin versión | Guardados aparte antes del recorte | Test de CLI |
| E10-REQ-04.10 | Recortar un aprobado | `review`, sin aprobación | Test de CLI |
| E10-REQ-04.11 | Dos versiones de un montaje | Las líneas de `mcc edl diff` | Test de componente |
| E10-REQ-05 | Salida igual y anterior a la entrada | Rechazado en la página; `mcc` no se lanza | Test de componente |
| E10-REQ-05.1 | -1, más del final, 0,5 segundos, todo el vídeo y `NaN` | Código 3 | Test con tabla |
| E10-REQ-05.2, 05.3 | Versión anterior; vídeo en `production`; archivado | Código 5 | Test de CLI |
| INV-11, INV-13 | Las dos órdenes, con dos proyectos | Sobre válido; proyecto ajeno igual | Test de CLI común |

Verify: Recortar los dos últimos segundos crea otra versión en `review`; una salida anterior a la entrada se rechaza.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- design — `docs/design/dashboard/` (historia 8: recorte y trabajo en curso)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-19--edljson-es-la-verdad-del-montaje-real-adopted (AD-19)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados (`approved` a `review`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10 (Recorte), docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sobre-de-la-cli-e01 (progreso)
- decisions — docs/decisions.md, historia 4.8 (control de calidad y sonoridad)

## Notes

- Risk: medio, porque un recorte malo se ve y la versión anterior sigue ahí. Comprobación adicional: la PR lleva los
  fotogramas inicial y final medidos en los dos tipos de vídeo.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. `mcc video trim` y `mcc edl trim`.
  2. Trabajos en el panel, marcas de entrada y salida, y comparación de versiones.
- Órdenes: `mcc video trim <video_id> --project <p> --render <render_id> --in <s> --out <s> [--actor] [--dry-run]` y `mcc edl trim`, con los mismos
  argumentos. Actúan sin `--execute`, como `video render`: solo escriben en el almacén.
- Entrada y salida se llevan al fotograma más cercano con la única función de la historia 7.9. La salida no se incluye.
- `video trim` recodifica imagen y sonido con los ajustes del render final, iguala otra vez el volumen y pasa el control con la duración del
  tramo. Los mínimos de cada red no los mira: los dice `publish preflight`.
- `edl trim` traduce el tramo a la línea ya acortada por las transiciones, recorta el primer y el último corte, quita los de fuera y ajusta
  títulos y pistas. Un borde que cae dentro de un fundido lo convierte en corte. Guarda aparte lo no versionado, como `edl restore`.
- En material real, la vista previa no cambia el estado del vídeo: uno en `review` sigue en `review`. Para aprobarlo hace falta el final, que se
  pide en la historia 7. El panel lo dice así.
- **Trabajos.** `mcc` ya manda el progreso por stderr; no hay un documento de trabajo en el almacén. El servidor lo escribe en
  `MCC_STATE_DIR/dashboard/jobs/<job_id>.json`: orden, proyecto, vídeo, etapa, porcentaje, estado, código de salida y sobre final. Es estado del
  panel, no del sistema: borrarlo no pierde nada. Se guardan 30 días.
- Corre un trabajo por vídeo y dos en total; los demás esperan. Cancelar manda SIGTERM y, a los 10 segundos, SIGKILL.
- Un render que lanza el agente o la rutina no aparece como trabajo, porque nadie más lo anota. Su resultado sí, por el aviso de cambios. Sus
  bloqueos salen como `WRITE_LOCKED`.
- Assumption: `mcc edl trim` es una orden nueva; el contrato solo decía que `mcc` cambia el EDL. El arquitecto confirma el nombre.
- Assumption: los trabajos viven en la carpeta de estado y los escribe el panel. AD-1 habla del almacén, que no se toca; el arquitecto lo confirma.
- Assumption: el mínimo de 1 segundo evita un recorte por error. No es una regla de ninguna red.
- Códigos nuevos: `TRIM_INVALID` (3). Se reutilizan `RENDER_SUPERSEDED`, `INVALID_TRANSITION`, `QUALITY_FAILED`, `RENDER_FAILED`,
  `WRONG_VIDEO_KIND`, `EDL_INVALID` y `WRITE_LOCKED`.
- Ficheros que cambia: `src/mcc/studio/`, `src/mcc/editing/`, `src/mcc/media/`, el cableado de `cli`, `dashboard/`, `schemas/render.schema.json` (campo
  opcional `trim`), `schemas/error-codes.json` y contracts-outline.md.
- Definición de hecho: `make check`, `make dashboard` y `gate` en verde.
