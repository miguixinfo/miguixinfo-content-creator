---
id: 12
type: story
title: "Miguel recibe el final de su viaje"
parent: epic-footage-editing
covers: ["E07-REQ-10", "E07-REQ-11"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 8, 10, 11]
refined: true
hitl: true
risk: high
---

# Miguel recibe el final de su viaje

## Description

La vista previa gusta. Falta el vídeo bueno: el que sale de los clips originales, estabilizado, con el volumen justo y listo para
publicarse o guardarse. Es también la prueba de toda la épica con un viaje de Miguel.

- **Producir.** `mcc edl render --profile final` monta desde los originales, que solo se leen.
- **Estabilizar.** Los cortes que lo piden pasan antes por Gyroflow o por ffmpeg.
- **Controlar.** El resultado pasa el mismo control de calidad que un vídeo generado. Ese registro es lo que después permite publicarlo.
- **Negarse.** Una pista de música sin licencia registrada impide el render final.

Miguel hace la última parte, en menos de 15 minutos: señala la carpeta de un viaje, ve el montaje y lo aprueba. Sus pasos están en las
Notes.

## Requirements

- **E07-REQ-10 (OKR-4) — Vista previa y final:** `mcc` debe usar proxies en la vista previa y originales o sus derivados
  estabilizados en el render final.
- **E07-REQ-10.22 — Plan antes de producir:** SI el render final no se confirma con `--execute`, ENTONCES `mcc` debe decir qué originales
  leerá, qué estabilizará y cuánto disco necesita.
- **E07-REQ-10.23 — Original comprobado:** SI falta un original o su hash no es el registrado, ENTONCES `mcc` debe rechazar el render final
  y nombrarlo.
- **E07-REQ-10.24 — Mismo montaje:** El render final debe tener los mismos fotogramas y los mismos cortes que la vista previa del mismo
  montaje.
- **E07-REQ-10.25 — Montaje revisado:** SI el montaje actual no consta como revisado, ENTONCES `mcc` debe rechazar el render final.
- **E07-REQ-10.26 — Estabilizar:** DONDE una fuente pide estabilización, `mcc` debe usar en el render final su derivado estabilizado.
- **E07-REQ-10.27 — Estabilizador que falla:** SI el estabilizador falta o falla, ENTONCES `mcc` debe detener el render final sin usar el
  corte sin estabilizar.
- **E07-REQ-10.28 — Control de calidad:** CUANDO termina un render final, `mcc` debe comprobar duración, resolución, cadencia, códecs,
  volumen y pico frente al perfil.
- **E07-REQ-10.29 — A revisión:** CUANDO el control pasa, `mcc` debe registrar la versión con su procedencia y dejar el vídeo en `review`.
- **E07-REQ-10.30 — De vuelta:** SI el control falla, ENTONCES `mcc` debe dejar el vídeo en `production` e indicar cada fallo.
- **E07-REQ-10.31 — Calidad para publicar:** CUANDO Miguel aprueba un final que pasó el control, el permiso de envío no debe dar
  `quality_not_passed`.
- **E07-REQ-10.32 — Limpio:** El render final nunca debe llevar lugar, fecha de grabación, cámara, número de serie ni telemetría de sus
  clips.
- **E07-REQ-10.33 — Procedencia:** `renders/vNNN.json` debe guardar la huella de cada original, del montaje, de la música, de los LUT y de
  los títulos.
- **E07-REQ-11 — Música sin licencia:** SI una pista no tiene licencia registrada, ENTONCES `mcc` debe rechazar el
  render final.
- **E07-REQ-11.1 — Todas:** SI varias pistas no tienen licencia, ENTONCES `mcc` debe nombrarlas todas antes de renderizar.
- **E07-REQ-11.2 — Otra pista:** SI la licencia citada corresponde a otro archivo, ENTONCES `mcc` debe tratar la pista como sin licencia.
- **INV-4 (OKR-4) — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el control de calidad, los perfiles y los archivos que dejan los vídeos generados. Se comparten sin cambiar su
  resultado.
- Must not change: la aprobación (historia 2.7). Un final nuevo de un vídeo aprobado lo devuelve a `review`.
- Must not change: `ai_generated: false`. Un montaje de material real no lleva la etiqueta de IA.
- Reglas de seguridad: el render ocurre en el Mac. Los clips de Miguel no salen de él. Ningún fotograma suyo entra en git, en la PR ni en
  el chat sin su permiso.
- Fuera de alcance: publicar (E05), subir los originales (E06), igualar el color entre cámaras y salida en HDR o 4K.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-10, 10.24 | Clips 1080p con el número de fotograma dibujado | Final de 1080p con los mismos fotogramas que la vista previa | Test que lee los fotogramas |
| E07-REQ-10.22 | Sin `--execute` | Plan; sin archivos nuevos | Test de CLI |
| E07-REQ-10.23 | Original ausente y original con un byte cambiado | Código 4 y 5, con su nombre; sin render | Test por caso |
| E07-REQ-10.25 | Sin nota, con nota de otro montaje y con la suya | Rechazado dos veces; pasa | Test de CLI |
| E07-REQ-10.26 | Clip sacudido con `vidstab` | Menos temblor, misma duración y mismo inicio | Test con ffmpeg |
| E07-REQ-10.26 | Clip con `gyroflow` | Recibe el tramo y las opciones de la historia 1 | Test con programa falso |
| E07-REQ-10.27 | Gyroflow ausente, que falla y que no termina | Código 7, 3 y 3; sin versión nueva | Test por caso |
| E07-REQ-10.28, 10.30 | Montaje en silencio | Código 3 con el fallo; `production` y medidas en `qa/` | Test de integración |
| E07-REQ-10.29 | Final correcto a 30000/1001 | Vídeo en `review`; `vNNN.json` válido, con perfil | Test de integración |
| E07-REQ-10.28 | Montaje de 12 minutos con más de 100 MB | Pasa con el perfil largo | Test de reglas |
| E07-REQ-10.31 | Final aprobado de un vídeo de material real | La prueba de calidad que usa el permiso de envío responde que sí | Test con la fachada |
| E07-REQ-10.32 | Clips con lugar, fecha, cámara y título | Ninguno en el MP4 ni en `renders/vNNN.json` | Test que lo busca |
| E07-REQ-10.33 | Montaje con música, LUT y título | Cada huella es la de su archivo | Test de integración |
| E07-REQ-11, 11.1, 11.2 | Dos pistas sin licencia; licencia de otra pista | Código 6 con las dos; código 6 | Test de CLI |
| INV-4 | Final con éxito, con fallo y cortado | Originales iguales | Comprobación común de la historia 5 |
| INV-4, OKR-4 | Carpeta de un viaje de Miguel | `mcc media verify` sin cambios antes y después; vídeo aprobado | Prueba de aceptación en su Mac |
| INV-13 | Dos proyectos | El ajeno, con las mismas huellas | Test de integración |
| INV-11 | `edl render --profile final`, con y sin `--execute` | Sobre válido y código de salida | Test de CLI común |

Verify: Con material de Miguel, el final queda aprobado y los originales tienen el mismo hash; sin licencia de música, se rechaza.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (paso 10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-20--el-material-real-se-queda-en-el-mac-y-no-se-toca (AD-20)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (sonoridad)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`renders/vNNN.json` y `qa/quality.json`) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#okr (OKR-4) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana
- decisions — docs/decisions.md, SP-7 (lo escribe la historia 1), «Historia 2.7» e «Historia 4.8» (control, sonoridad y procedencia)

## Notes

- Risk: alto, porque es la única historia que produce con los originales y la que decide si la épica cumple. Comprobación adicional: la PR
  incluye la salida de `mcc media verify` antes y después del viaje real, sin rutas ni nombres.
- Tamaño: unas 1.150 líneas con tests, en dos PR, y una tercera solo con el resultado del viaje. Así la espera a Miguel no detiene el
  código. Orden de construcción:
  1. Control de calidad compartido, render desde originales, revisión exigida, licencias y procedencia.
  2. Estabilización con ffmpeg y Gyroflow.
- **Lo que hace Miguel (menos de 15 minutos de su tiempo).** El cálculo tarda más y no necesita que esté delante.
  1. Copiar en el Mac la carpeta de un viaje: entre 10 y 40 clips, con una copia de seguridad aparte.
  2. Contestar si el agente puede ver fotogramas y leer lo que se dice en ese viaje.
  3. Elegir una canción y decir de dónde sale, o pedir el montaje sin música.
  4. Ver la vista previa y pedir los cambios que quiera, con sus palabras.
  5. Ver el final y decir si lo aprueba.
- **Cómo gana su calidad un montaje.** El permiso de envío de la historia 5.3 mira que `renders/vNNN.json` del render aprobado sea un
  final con perfil, con su identificador y su huella. Esta historia escribe ese mismo archivo, y solo si el control pasó. No hace falta
  ninguna excepción para el material real. Los vídeos importados siguen aparte (E04).
- El control vive hoy en `mcc.studio`, que `editing` no puede importar. Baja a `mcc.media` sin cambiar nada: los tests de E04 pasan igual. Es
  el primer commit de la PR.
- Diferencias del perfil: la cadencia es una fracción y sale de `edl.json`; la duración prevista son los fotogramas del montaje, sin la cola de
  la voz; y un vídeo `largo` no tiene el tope de 100 MB, que es una regla de Instagram y la sigue comprobando E05.
- Sonoridad: -14 LUFS, limitador a -1,5 dBTP y máximo de -1,0 dBTP, con la función que ya existe en `mcc.media`.
- Se estabiliza solo el tramo usado, con 1 segundo de margen a cada lado, y no el clip entero. Los derivados van a
  `MCC_CACHE_DIR/stabilized/`, por huella, y se pueden borrar. Gyroflow recibe el original como entrada y nunca escribe a su lado.
- `stabilize` admite `null`, `gyroflow` y `vidstab`. La vista previa no estabiliza y avisa con `PREVIEW_NOT_STABILIZED`: el final recorta un
  poco más los bordes.
- Los originales se comprueban por su hash antes del render y otra vez al terminar. En un viaje grande son minutos; se dice en el plan.
- Espacio: el plan cuenta cortes, estabilizados y salida, con 5 GB de margen. Si no cabe, `NOT_ENOUGH_SPACE`.
- El final repite los fotogramas en la misma máquina con las mismas versiones, porque codifica con `libx264`. Los tramos que pasan por Gyroflow
  usan la GPU: se dice en la procedencia y no se promete igualdad.
- Un montaje sin ningún sonido no pasa el control. Hay que añadir música o dejar el sonido de algún clip.
- Límite conocido: si un montaje incluye algo hecho con IA (una voz o un clip generado), `ai_generated: false` sería falso. Hoy no se puede,
  porque solo se citan clips registrados; E09 debe tenerlo en cuenta (INV-10).
- Assumption: una sola canción con licencia vale para el vídeo. Si vale para la red donde se publique lo comprueba E05 con `networks[]`.
- Assumption: si Miguel no da permiso para ver fotogramas, la nota de revisión la pone él sobre la vista previa (historia 10).
- Assumption: `horizontal-long` y `vertical-long` son los perfiles nuevos, de 1080p. Lo confirma el arquitecto.
- Dependencia que no figura en `after`: la historia 5.3. El mapa de la iniciativa no declara que E07 necesite E05. Si aún no está integrada, el
  caso 10.31 se prueba sobre la prueba de calidad que esta historia ofrece.
- Códigos nuevos: `MUSIC_LICENSE_MISSING` (6) y `STABILIZER_FAILED` (3). Se reutilizan `QUALITY_FAILED`, `ORIGINAL_MISSING`,
  `ORIGINAL_CHANGED`, `EVIDENCE_MISSING` y `TOOL_MISSING`.
- Ficheros que cambia: `src/mcc/media/`, `src/mcc/studio/`, `src/mcc/editing/`, el cableado de `cli`, `schemas/render.schema.json`,
  `schemas/error-codes.json`, contracts-outline.md y `docs/decisions.md`.
- Definición de hecho: `make check`, `make render-tests` y `gate` en verde, y el viaje aprobado por Miguel anotado en `docs/decisions.md`.
