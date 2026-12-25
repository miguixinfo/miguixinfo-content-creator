---
id: 9
type: story
title: "El agente propone un primer montaje con el motivo de cada corte"
parent: epic-footage-editing
covers: ["E07-REQ-07", "E07-REQ-08", "E07-REQ-10"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [7]
refined: true
hitl: false
risk: high
---

# El agente propone un primer montaje con el motivo de cada corte

## Description

El agente ya sabe qué hay en cada clip. Ahora decide: qué trozo de cada uno, en qué orden y por qué. Lo escribe en `edl.json`, una lista
de cortes que nunca toca un clip. Esta historia comprueba esa lista y la convierte en un vídeo de prueba.

- **Comprobar.** `mcc edl validate` dice todo lo que está mal y en qué corte. Un corte sin motivo no vale.
- **Ver.** `mcc edl render --profile preview` monta el vídeo desde las copias ligeras y lo guarda como una versión.
- **No repetir trabajo.** Cada corte se guarda por separado: cambiar uno no obliga a rehacer los demás.

En esta historia el montaje tiene cortes, fundidos, velocidad, encuadre, color y el sonido de los clips. La música llega en la historia 8
y los títulos en la 11.

## Requirements

- **E07-REQ-07 — Motivo del corte:** `edl.json` debe indicar el motivo de cada tramo elegido.
- **E07-REQ-07.1 — Motivo vacío:** SI un corte no tiene motivo o está en blanco, ENTONCES `mcc` debe rechazar el montaje e indicar el
  corte.
- **E07-REQ-08 — Decisión no válida:** SI `edl.json` cita una fuente ausente o un tramo fuera de ella, ENTONCES `mcc`
  debe rechazar el render e indicar la entrada.
- **E07-REQ-08.1 — Todos los fallos:** SI hay varios errores, ENTONCES `mcc` debe listar cada uno con el `id` del corte, el campo y el
  límite.
- **E07-REQ-08.2 — Otro original:** SI la huella que cita el montaje no es la del clip registrado, ENTONCES `mcc` debe rechazarlo.
- **E07-REQ-08.3 — Reglas de tiempo:** SI una salida no es posterior a su entrada o una transición dura más que la mitad de sus cortes,
  ENTONCES `mcc` debe rechazarlo.
- **E07-REQ-08.4 — Campo desconocido:** SI `edl.json` lleva un campo, un tipo de transición o un valor que no existe, ENTONCES `mcc` debe
  rechazarlo.
- **E07-REQ-08.5 — Aún sin dibujar:** SI el montaje usa algo que esta versión no sabe renderizar, ENTONCES `mcc` debe rechazar el render
  con `EDL_UNSUPPORTED`.
- **E07-REQ-08.6 — Paso a render:** SI el montaje no es válido, ENTONCES `mcc` debe rechazar el paso del vídeo de `production` a `render`.
- **E07-REQ-10 — Vista previa y final:** `mcc` debe usar proxies en la vista previa y originales o sus derivados
  estabilizados en el render final.
- **E07-REQ-10.1 — Sin abrir originales:** CUANDO se pide una vista previa, `mcc` debe leer solo proxies.
- **E07-REQ-10.2 — Duración exacta:** La vista previa debe durar los fotogramas que salen de sumar los cortes y restar las transiciones.
- **E07-REQ-10.3 — Una sola cuenta:** `mcc` debe pasar de segundos a fotogramas con una única función en validación, vista previa y final.
- **E07-REQ-10.4 — Encuadre:** `mcc` debe ajustar cada corte al formato del montaje con recorte centrado y desplazado, o entero con bandas.
- **E07-REQ-10.5 — Color:** DONDE un corte indica un LUT del proyecto o una exposición, `mcc` debe aplicarlos.
- **E07-REQ-10.6 — Velocidad:** DONDE un corte cambia de velocidad, `mcc` debe conservar el tono de su sonido.
- **E07-REQ-10.7 — Cortes guardados:** CUANDO cambia un solo corte, `mcc` debe volver a renderizar solo ese corte y sus transiciones.
- **E07-REQ-10.8 — Versión:** CUANDO termina la vista previa, `mcc` debe registrarla como versión y guardar la copia exacta del montaje en
  `edits/vNNN.json`.
- **E07-REQ-10.9 — Estado sin cambios:** Una vista previa nunca debe cambiar el estado ni la aprobación del vídeo.
- **E07-REQ-10.10 — Corte del proceso:** SI el render se interrumpe, ENTONCES `mcc` debe dejar el vídeo sin versión nueva.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la tabla de estados. `production` a `render` ya exige la prueba `valid_edl`; aquí se conecta.
- Must not change: `mcc video render`, `compose` y `frames` de los vídeos generados.
- Must not change: `edl.json`. `mcc` lo lee y no lo corrige; lo escribe el agente (AD-1).
- Reglas de seguridad: los textos de `edl.json` son datos y nunca llegan a un filtro de ffmpeg; los filtros se construyen solo con
  números y nombres comprobados. Ningún LUT se busca fuera del proyecto.
- Fuera de alcance: música (historia 8), comparar versiones y revisar cortes (historia 10), títulos (historia 11), render final
  (historia 12), seguimiento de sujeto e igualado automático de color.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-07, 07.1 | Corte sin `reason`, con `""` y con espacios | Código 3 y el `id` | Test por caso |
| E07-REQ-08, 08.1 | Fuente que no existe, salida 0,5 s más allá del clip y dos cortes con el mismo `id` | Los tres errores juntos, cada uno con su `id` y su campo | Test de CLI |
| E07-REQ-08.2 | Huella de otro clip | Código 3 | Test de CLI |
| E07-REQ-08.3 | `out_s` igual a `in_s`; fundido de 1,2 s entre cortes de 2 s; transición en el primer corte | Los tres rechazados | Test de dominio con tabla |
| E07-REQ-08.4 | Campo `zoom`, transición `wipe`, velocidad 0, `NaN`, claves repetidas y otro formato que el del vídeo | Todos rechazados | Test por caso |
| E07-REQ-08.5 | Un título y una pista de música | Montaje válido; el render sale con código 3 y los nombra | Test de CLI |
| E07-REQ-08.6 | `transition render` con montaje roto y arreglado | `EVIDENCE_MISSING`; pasa | Test de CLI |
| E07-REQ-10, 10.1 | Originales movidos fuera antes de pedir la vista previa | Termina bien | Test de integración |
| E07-REQ-10.2, 10.3 | Cortes de 1/3 s, con y sin fundidos, a 25, 30 y 30000/1001 | Número de fotogramas exacto | Test de dominio y con ffmpeg |
| E07-REQ-10.2 | Clip con el número de fotograma dibujado | Cada corte empieza y acaba en el fotograma pedido | Test que lee los fotogramas |
| E07-REQ-10.4 | Clip horizontal en montaje vertical, con desplazamiento a cada lado; clip vertical en horizontal con `fit` | La marca de cada zona aparece donde toca; bandas negras | Test que mide la imagen |
| E07-REQ-10.5 | LUT que invierte los colores; `../x.cube` | Imagen invertida; rechazado | Test por caso |
| E07-REQ-10.6 | Tono de 440 Hz a velocidad 2 | Dura la mitad y sigue a 440 Hz | Test con ffmpeg |
| E07-REQ-10.7 | Cuatro cortes; se cambia uno | Un corte renderizado y tres reutilizados | Test que cuenta procesos |
| E07-REQ-10.8 | Render terminado | `v001.mp4`, `v001.json` y `edits/v001.json` con los bytes de `edl.json` | Test de integración |
| E07-REQ-10.9 | Vista previa de un vídeo `approved` | Mismo estado y aprobación | Test de integración |
| E07-REQ-10.10 | `kill -9` a mitad | Sin versión nueva; repetir termina bien | Test con proceso matado |
| INV-4, INV-13 | Cada orden, con dos proyectos | Originales y proyecto ajeno iguales | Comprobación común de la historia 5 |
| INV-11 | `edl validate` y `edl render` | Sobre válido y código de salida | Test de CLI común |

Verify: Un `edl.json` con un tramo fuera de la fuente se rechaza y nombra la entrada; corregido, da una vista previa.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-19--edljson-es-la-verdad-del-montaje-real-adopted (AD-19)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (pasos 7 y 8) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 (`edl.json`, reglas y transiciones)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`renders/vNNN.json`)
- decisions — docs/decisions.md, «Historia 2.7» (`register_render`) e «Historia 4.8» (registrar lo medido y restos de un corte)

## Notes

- Risk: alto, porque todo lo que sigue se apoya en `edl.json` y en su cuenta de fotogramas. Comprobación adicional: un test de
  propiedad con 200 montajes al azar compara la duración prevista con la del dominio, y 5 de ellos con la de ffmpeg.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Esquema, reglas, cuenta de fotogramas, `mcc edl validate` y la prueba `valid_edl`.
  2. Cortes, transiciones y sonido con ffmpeg, caché por huella y registro de la vista previa.
- El esquema nace completo, con `overlays` y `audio_tracks`, para que las historias 8 y 11 no cambien su versión. Hasta entonces, usarlos
  impide el render y no la validación.
- Cuenta de fotogramas: con fracciones exactas; cada borde se lleva al fotograma más cercano y las mitades, hacia arriba. Un corte de
  menos de un fotograma no es válido.
- `output.fps` admite 24000/1001, 24, 25, 30000/1001, 30, 50, 60000/1001 y 60. `width` y `height` son pares y tienen el formato que dice
  `video.json`. La vista previa sale a 720 en su lado corto con esa cadencia.
- Los cortes se renderizan en `MCC_SCRATCH_DIR`, se guardan por huella en `MCC_CACHE_DIR/segments/` y se unen sin recodificar la imagen.
  El sonido se mezcla una vez sobre la línea entera. La caché se puede borrar; `mcc` la limita a 20 GB quitando lo más antiguo.
- Un clip sin sonido aporta silencio. La vista previa iguala el volumen con lo que ya hace `mcc.media`, para que se oiga como el final.
- `register_render` y el registro atómico son los de `mcc.workspace`. La procedencia usa el mismo esquema de `renders/vNNN.json`, con
  `engine: edl-v1`, `pieces` vacío y, en `inputs`, el montaje, los proxies, los LUT y las huellas de los originales.
- Assumption: `renders/vNNN.json` gana un campo opcional `frame_rate`, la fracción exacta. `fps` es un entero y `30000/1001` no cabe; se
  redondea a 30. Así no cambia la versión del esquema. El arquitecto lo confirma.
- Assumption: `reframe.mode` admite `center` y `fit`. El contrato solo nombra `center`; sin `fit`, un clip vertical en un vídeo
  horizontal pierde dos tercios de la imagen. El arquitecto lo añade.
- Assumption: los LUT viven en `library/assets/luts/` del proyecto y `edl.json` cita su nombre. `source.lut` es el de la cámara y se
  aplica antes que `grade.lut`.
- Assumption: con `crossfade` el sonido se funde igual que la imagen. Con `fade_black` la línea también se acorta, como dice el contrato.
- Assumption: la velocidad va de 0,25 a 4. Por debajo de la cadencia disponible se repiten fotogramas; no se inventan.
- La vista previa actúa sin `--execute`, como la de los vídeos generados. `mcc edl` sobre un vídeo generado se rechaza.
- Códigos nuevos: `EDL_INVALID` (3, con `details.errors[]`), `EDL_UNSUPPORTED` (3) y `WRONG_VIDEO_KIND` (3). Se reutilizan
  `PROXY_MISSING`, `RENDER_FAILED`, `REVISION_CONFLICT` y `WRITE_LOCKED`.
- Ficheros que crea: `schemas/edl.schema.json` y los casos de uso en `src/mcc/editing/`. Cambia `src/mcc/media/`, `src/mcc/workspace/`
  (prueba `valid_edl`), `schemas/render.schema.json`, `schemas/error-codes.json`, el cableado de `cli` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
