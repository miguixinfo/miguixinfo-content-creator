---
id: 11
type: story
title: "El montaje lleva títulos y animaciones"
parent: epic-footage-editing
covers: ["E07-REQ-10"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [4, 9, 10]
refined: true
hitl: false
risk: low
---

# El montaje lleva títulos y animaciones

## Description

Un montaje de viaje pide un título al empezar y algún rótulo con el sitio. Esta historia los pone sobre el vídeo real, dibujados con el
mismo motor que los vídeos generados.

- **Dos piezas para empezar.** Un título centrado (`title-v1`) y un rótulo en la parte baja (`lower-third-v1`), los dos animados.
- **En su momento.** `edl.json` dice qué texto, entre qué segundos y con qué pieza.
- **Revisados.** La hoja de cortes enseña también el centro de cada título.

Un título se dibuja una vez y se guarda. Si solo cambia un corte, no se vuelve a dibujar.

## Requirements

- **E07-REQ-10 — Vista previa y final:** `mcc` debe usar proxies en la vista previa y originales o sus derivados
  estabilizados en el render final.
- **E07-REQ-10.11 — En su tramo:** `mcc` debe mostrar cada título solo entre los segundos que indica `edl.json`, con un fotograma de margen.
- **E07-REQ-10.12 — Transparencia:** `mcc` debe dejar intacta la imagen del vídeo donde el título no dibuja.
- **E07-REQ-10.13 — Pieza desconocida:** SI `edl.json` cita una pieza que no existe, ENTONCES `mcc` debe rechazarlo y listar las
  disponibles.
- **E07-REQ-10.14 — Datos de la pieza:** SI los datos de un título no cumplen lo que pide su pieza, ENTONCES `mcc` debe rechazarlo e
  indicar el campo.
- **E07-REQ-10.15 — Texto como dato:** `mcc` debe dibujar el texto tal como está escrito, sin interpretarlo como código.
- **E07-REQ-10.16 — Texto que no cabe:** SI el texto se sale de su zona, ENTONCES `mcc` debe rechazar el título e indicar su `id`.
- **E07-REQ-10.17 — Fuera de la línea:** SI un título acaba después del final del montaje, ENTONCES `mcc` debe rechazarlo.
- **E07-REQ-10.18 — Sin red:** SI una pieza pide algo a la red, ENTONCES `mcc` debe cortarlo y hacer fallar el render.
- **E07-REQ-10.19 — Título guardado:** CUANDO un título no cambia, `mcc` debe reutilizar el ya dibujado.
- **E07-REQ-10.20 — Formatos:** Cada pieza debe dibujarse dentro de los márgenes en `9:16` y en `16:9`.
- **E07-REQ-10.21 — Herramienta que falta:** SI falta Node, Chrome o HyperFrames, ENTONCES `mcc` debe salir con código 7 antes de renderizar
  ningún corte.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el motor `v1`, sus piezas ni la huella de las composiciones existentes. Los títulos son plantillas aparte.
- Must not change: la regla de dependencias. `editing` no importa `studio`, ni al revés: los une `cli`.
- Reglas de seguridad: el dibujo corre con el mismo corte de red que el render de E04. El texto entra como dato, nunca dentro de una orden
  ni de un filtro. No se usa ninguna tipografía de la máquina.
- Fuera de alcance: subtítulos automáticos, mapas animados, logotipos, piezas nuevas pedidas por Miguel y títulos que sigan a un objeto.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-10, 10.11 | Título entre 0,5 y 3 s, con una capa sintética | Se ve en 0,6 y en 2,9; no en 0,4 ni en 3,1 | Test con ffmpeg y dibujante falso |
| E07-REQ-10.12 | Capa con una zona opaca, una media y una vacía | Píxeles iguales al vídeo donde está vacía; mezcla exacta en la media | Test que compara píxeles |
| E07-REQ-10.13, 10.14 | `title-v9`; `text` vacío, de 81 caracteres y campo `color2` | Código 3 con las disponibles; código 3 con el campo | Test por caso |
| E07-REQ-10.15 | Texto `<img src=x>` y `'; $(id)` | Dibujado tal cual; ningún elemento nuevo en la página | Test con Chrome |
| E07-REQ-10.16 | Una palabra de 40 letras en vertical | Rechazo con el `id` | Test con Chrome |
| E07-REQ-10.17 | Título hasta 0,2 s más allá del final, y tras acortar un corte | Rechazados | Test de dominio |
| E07-REQ-10.18 | Pieza de prueba que pide una URL | Falla; el servidor local no recibe nada | Test con Chrome |
| E07-REQ-10.19 | Cambiar un corte; cambiar el texto | 0 dibujos; 1 dibujo | Test que cuenta |
| E07-REQ-10.20 | Las dos piezas en los dos formatos, texto corto y de 80 caracteres | Todo dentro de los márgenes; la misma imagen al repetir | Test con Chrome |
| E07-REQ-10.21 | Sin Chrome | Código 7; 0 cortes renderizados | Test de CLI |
| E07-REQ-10.11 | Título real sobre un clip sintético, de principio a fin | El de la primera fila | `make render-tests`, pegado en la PR |
| INV-4, INV-13 | Montaje con títulos, con dos proyectos | Originales y proyecto ajeno iguales | Comprobación común de la historia 5 |
| INV-11 | `edl validate` y `edl render` con títulos | Sobre válido y código de salida | Test de CLI común |

Verify: Un título entre los segundos 0,5 y 3 aparece solo en ese tramo de la vista previa.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (rótulos con transparencia)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#regla-de-dependencias y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-17--el-motor-va-en-git-las-escenas-de-cada-vídeo-en-el-almacén (AD-17)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 (`overlays[]`)
- decisions — docs/decisions.md, SP-15 (lo escribe la historia 4), SP-4, «Historia 4.6» e «Historia 4.8» (red durante el render)

## Notes

- Risk: bajo, porque un título malo se ve en la hoja y se corrige sin rehacer el montaje.
- Tamaño: unas 850 líneas con tests, en una PR. Orden: reglas de `overlays` y composición con una capa falsa; piezas y su prueba en
  Chrome; dibujo real unido desde `cli`.
- `editing` y `studio` están en la misma capa y no pueden importarse. `editing` declara un puerto («dame la capa de este título»),
  `mcc.studio.api` ofrece dibujar una pieza transparente y `cli` los une.
- La CI no tiene Chrome y ffmpeg en el mismo trabajo. Por eso la composición se prueba con capas hechas por ffmpeg en el trabajo `python` y las
  piezas con Chrome en `studio`. La prueba completa es local (`make render-tests`).
- El formato de la capa lo fija la historia 4. Las capas se guardan por huella en `MCC_CACHE_DIR/overlays/`: pieza, datos, formato,
  cadencia, tipografía y versiones.
- Las piezas viven en `studio/overlays/<nombre>/`, con su página y el esquema de sus datos. Un cambio visible es otra versión (`title-v2`),
  como con el motor.
- Datos de las dos piezas: `text` (hasta 80 caracteres), `subtitle` opcional (hasta 80), `position` y `accent`, un color de una lista corta. Nada
  más: el estilo es de la pieza.
- Los márgenes en vertical dejan libre lo que tapan los botones de Instagram: 14 % arriba y 20 % abajo.
- Assumption: esas dos piezas bastan para la primera versión. Miguel ve su aspecto en la vista previa y pide cambios.
- Assumption: el título se dibuja a la cadencia del montaje si HyperFrames la admite; si no, a la entera más cercana, y ffmpeg la ajusta.
- Códigos nuevos: `OVERLAY_INVALID` (3) y `OVERLAY_FAILED` (3). Se reutilizan `EDL_INVALID` y `TOOL_MISSING`.
- Ficheros que crea: `studio/overlays/` y sus pruebas. Cambia `src/mcc/studio/`, `src/mcc/editing/`, el cableado de `cli`,
  `studio/AGENTS.md`, `schemas/error-codes.json` y contracts-outline.md.
- Definición de hecho: `make check`, `make studio` y `gate` en verde.
