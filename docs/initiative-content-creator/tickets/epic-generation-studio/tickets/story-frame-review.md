---
id: 7
type: story
title: "Nadie renderiza un vídeo sin haber mirado sus fotogramas"
parent: epic-generation-studio
covers: ["E04-REQ-08", "E04-REQ-09"]
okrs: ["OKR-2"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [6]
refined: true
hitl: false
risk: medium
---

# Nadie renderiza un vídeo sin haber mirado sus fotogramas

## Description

Un render tarda y un texto cortado se ve en un segundo si alguien mira. El agente no ve el vídeo, pero sí una imagen con un
fotograma de cada frase.

- **Hoja.** `mcc video frames` toma un fotograma por frase, con su segundo impreso, y los junta en una imagen.
- **Fallos que ve el código.** Errores de JavaScript, tipografía sin cargar y fotogramas vacíos detienen la orden.
- **Fallos que ve el agente.** Tras mirar la hoja, anota que la ha revisado. La nota vale solo para esa composición: si cambia
  una escena, hay que mirar otra vez.

## Requirements

- **E04-REQ-08 — Hoja de fotogramas:** CUANDO una composición está lista, `mcc` debe generar una hoja de fotogramas con la
  marca de tiempo de cada uno.
- **E04-REQ-08.1 — Uno por frase:** CUANDO no se indican segundos, `mcc` debe tomar un fotograma de cada frase.
- **E04-REQ-08.2 — Segundos elegidos:** DONDE se usa `--at`, `mcc` debe tomar los fotogramas de esos segundos.
- **E04-REQ-08.3 — Composición con fallos:** SI hay un error de JavaScript, la tipografía no carga o un fotograma está vacío,
  ENTONCES `mcc` debe salir con código 3 e indicar cada fallo con su segundo.
- **E04-REQ-08.4 — Imagen repetible:** SI el mismo segundo da dos imágenes distintas, ENTONCES `mcc` debe rechazar la
  composición.
- **E04-REQ-08.5 — Sin red:** SI la composición pide algo a la red, ENTONCES `mcc` debe bloquearlo y señalarlo como fallo.
- **E04-REQ-08.6 — Hojas conservadas:** CUANDO se genera otra hoja, `mcc` debe conservar las anteriores.
- **E04-REQ-09 — Revisión visual obligatoria:** SI la hoja de fotogramas no consta como revisada, ENTONCES `mcc` debe rechazar
  el render final.
- **E04-REQ-09.1 — Anotar la revisión:** CUANDO se ejecuta `mcc video frames <id> --reviewed-by <quien> --sheet <hoja>`,
  `mcc` debe guardar quién la revisó, cuándo y la huella de la composición.
- **E04-REQ-09.2 — Composición cambiada:** SI la composición cambió después de la hoja, ENTONCES `mcc` debe rechazar la
  nota con código 5.
- **E04-REQ-09.3 — Nota caducada:** SI la composición cambió después de la nota, ENTONCES `mcc` debe tratar la hoja como no
  revisada.
- **E04-REQ-09.4 — Segundos elegidos no bastan:** SI la hoja no incluye un fotograma de cada frase, ENTONCES `mcc` debe
  rechazar la nota.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la tabla de estados. `production` a `render` ya exige la prueba `reviewed_frames`; aquí se conecta.
- Reglas de seguridad: se trabaja en `MCC_SCRATCH_DIR` y se copia a `qa/` la hoja terminada. No se toca
  `/mnt/project-files/`. No hay gasto. Las hojas son medios: nunca entran en git ni en la PR.
- Fuera de alcance: decidir si la imagen es buena, que es del agente; el render (historia 8); hojas de material real (E07).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-08, 08.1 | Composición sintética de tres frases | Hoja con tres fotogramas; `data` da el segundo de cada uno | Test con Chrome |
| E04-REQ-08.2 | `--at 0.5 --at 1.5` | Dos fotogramas en esos segundos | Test con Chrome |
| E04-REQ-08.3 | Escena que lanza un error; tipografía rota; lienzo de un solo color | Código 3 con cada fallo | Test por caso |
| E04-REQ-08.4 | Escena que usa `Math.random` | Rechazo con el segundo | Test con Chrome |
| E04-REQ-08.5 | Escena que pide una URL | Rechazo; el servidor local no recibe nada | Test con Chrome |
| E04-REQ-08.6 | Dos hojas seguidas | `sheet-v001.jpg` con la misma huella y `sheet-v002.jpg` | Test de CLI |
| E04-REQ-09 | Pasar a `render` sin nota | Código 3, `EVIDENCE_MISSING`; sigue en `production` | Test de CLI |
| E04-REQ-09.1 | Revisar y pasar a `render` | `frames-review.json` con quién, cuándo y huella; pasa | Test de CLI |
| E04-REQ-09.2 | Cambiar una escena entre la hoja y la nota | Código 5; sin nota | Test de CLI |
| E04-REQ-09.3 | Cambiar escena, guion, audio y pieza tras la nota | No pasa a `render` en ningún caso | Test por caso |
| E04-REQ-09.4 | Nota sobre una hoja hecha con `--at` | Rechazo | Test de CLI |
| INV-13 | Vídeo de A con `--project B` | Código 4, sin cambios | Test de CLI |
| INV-11 | `video frames`, con y sin `--reviewed-by` | Sobre válido y código de salida | Test de CLI común |

Verify: Cambiar una escena después de revisar la hoja hace que el render final se rechace.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#vídeo-generado-e04 (pasos 4 y 5)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados (`production` a `render`)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`fotos.sh` y `fotos.mjs`)
- decisions — docs/decisions.md, «Historia 2.6» (pruebas de cada paso) y «Historia 2.7» (aprobar lo que se ha visto)

## Notes

- Assumption: `--sheet` es obligatorio al anotar la revisión, igual que `--render` al aprobar. Así no se da por vista una
  hoja que se generó después. El arquitecto lo añade a contracts-outline.md.
- Assumption: el fotograma de una frase se toma a dos tercios de su duración, como hoy. Con esto el agente ve el texto ya
  escrito.
- Assumption: un fotograma está vacío si todos sus píxeles tienen el mismo color.
- Assumption: `--reviewed-by` admite `agent` y `owner`. Es una nota de quién miró, no un permiso; aprobar sigue siendo
  otro paso.
- El render llega en la historia 8. Aquí el rechazo se comprueba en el único camino hacia él: pasar de `production` a
  `render`.
- Límite conocido: quien edite a mano `frames-review.json` puede fingir la nota, igual que en la historia 2.7.
- La prueba se entrega desde `cli`, como la del guion en la historia 4. `mcc doctor --profile studio` ya comprueba Chrome
  y ffmpeg.
- Tamaño: unas 600 líneas con tests. Primero el muestreo en `studio/scripts/`, después la hoja y por último la nota.
- Ficheros que crea: `studio/scripts/sample-frames.mjs`, `schemas/frames-review.schema.json` y los casos de uso en
  `src/mcc/studio/`. Cambia el cableado de `cli` y `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
