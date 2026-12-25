---
id: 7
type: story
title: "El agente sabe qué hay en cada clip sin ver el vídeo entero"
parent: epic-footage-editing
covers: ["E07-REQ-05"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [6]
refined: true
hitl: false
risk: medium
---

# El agente sabe qué hay en cada clip sin ver el vídeo entero

## Description

El agente que propone el montaje no ve vídeo. Necesita leer qué tiene cada clip y dónde merece la pena. Esta historia se lo da en
números, en imágenes pequeñas y en una página de texto.

- **Puntuar.** `mcc media analyze` mide cada 2 segundos la nitidez, la luz, el temblor y el sonido. Todo ocurre en el Mac.
- **Enseñar.** `mcc media sheets` junta fotogramas con su segundo impreso y escribe `digest.md`, el resumen que lee el agente.
- **Pedir permiso.** Los fotogramas salen hacia el proveedor del modelo cuando el agente los mira. Sin el sí de Miguel para ese
  proyecto, no se crean.

Sin permiso el agente sigue teniendo los números, y con ellos puede proponer un montaje peor informado.

## Requirements

- **E07-REQ-05 (OKR-4) — Análisis legible:** CUANDO se analiza un clip, `mcc` debe producir puntuaciones por tramo, hojas de
  fotogramas y transcripción si hay voz.
- **E07-REQ-05.1 — Medidas por tramo:** `mcc` debe guardar en `scores.json` la nitidez, la exposición, el temblor y la energía del sonido
  de cada tramo de 2 segundos.
- **E07-REQ-05.2 — Peor tramo:** SI un tramo está desenfocado, ENTONCES su nitidez debe ser la más baja del clip.
- **E07-REQ-05.3 — Temblor:** SI un tramo tiembla más que otro, ENTONCES su medida de temblor debe ser mayor.
- **E07-REQ-05.4 — Planos:** `mcc` debe guardar en `shots.json` los segundos en que la imagen cambia de golpe.
- **E07-REQ-05.5 — Hojas:** CUANDO hay permiso, `mcc media sheets` debe crear hojas de hasta 30 fotogramas con el segundo del original en
  cada uno.
- **E07-REQ-05.6 — Resumen:** CUANDO hay permiso, `mcc media sheets` debe escribir `digest.md` con una línea por clip y sus tramos mejores
  y peores.
- **E07-REQ-05.7 — Repetir:** CUANDO se repite el análisis de un clip sin cambios, `mcc` debe responder con `data.changed: false`.
- **E07-REQ-05.8 — Uno que falla:** SI un clip no se puede analizar, ENTONCES `mcc` debe registrar el fallo y continuar con los demás.
- **E07-REQ-05.9 — Sin permiso:** SI el proyecto no tiene permiso vigente, ENTONCES `mcc media sheets` debe salir con código 6 sin crear
  imágenes.
- **E07-REQ-05.10 — Dar permiso:** CUANDO se ejecuta `mcc project set-model-access` con `--source`, `mcc` debe guardar quién lo dio, cuándo
  y su origen.
- **E07-REQ-05.11 — Retirar permiso:** CUANDO se retira el permiso, `mcc` debe rechazar las hojas nuevas desde ese momento.
- **E07-REQ-05.12 — Lo que no se dice:** `mcc` nunca debe escribir en el resumen el lugar, la ruta absoluta ni el número de serie de un
  clip.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: las hojas de los vídeos generados (historia 4.7), que no muestran material de nadie y no piden permiso.
- Must not change: el permiso para publicar. Dejar que el modelo mire no autoriza a publicar nada.
- Reglas de seguridad: ningún servicio externo interviene; `mcc` no envía nada. Las hojas son medios: nunca entran en git ni en la PR.
- Fuera de alcance: voz, transcripción y música (historia 8), reconocer caras, y elegir los mejores momentos, que es del agente.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-05, 05.1 | Clip sintético de 9 s | Cinco tramos con las cuatro medidas; el último, más corto | Test con ffmpeg |
| E07-REQ-05.2 | Desenfoque entre los segundos 4 y 6 | La nitidez más baja, justo en ese tramo | Test con ffmpeg |
| E07-REQ-05.3 | Imagen quieta y luego sacudida | Temblor mayor en la segunda mitad | Test con ffmpeg |
| E07-REQ-05.1 | Tramo negro, tramo quemado y tramo en silencio | Los tres distinguibles en sus medidas | Test con ffmpeg |
| E07-REQ-05.4 | Dos imágenes distintas unidas en el segundo 3 | Un cambio en el segundo 3, con un fotograma de margen | Test con ffmpeg |
| E07-REQ-05.5 | Clip con un número de fotograma dibujado, con permiso | Cada celda muestra el segundo que dice; 2 hojas si hay más de 30 | Test que compara píxeles |
| E07-REQ-05.6 | Tanda de tres clips | `digest.md` de menos de 200 líneas, con los tres | Test de CLI |
| E07-REQ-05.7 | Repetir; borrar un proxy y repetir | `changed: false`; ese clip pide su proxy | Test de CLI |
| E07-REQ-05.8 | Un proxy dañado entre dos | Dos análisis y un fallo | Test de CLI |
| E07-REQ-05.9 | Proyecto nuevo | Código 6; ninguna imagen en el proyecto ni en la carpeta de trabajo | Test de CLI |
| E07-REQ-05.10, 05.11 | Dar sin `--source`; dar; retirar | Código 2; hojas creadas; código 6 | Test de CLI |
| E07-REQ-05.12 | Clip con lugar en una carpeta con nombre propio | Nada de eso en `library/analysis/` | Test que lo busca |
| INV-4 | Cada orden | Originales iguales | Comprobación común de la historia 5 |
| INV-13 | Permiso en el proyecto A | B sigue sin permiso y sin cambios | Test de integración |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Un clip con un tramo desenfocado muestra la peor nitidez justo en ese tramo.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (pasos 5 y 6)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#fronteras-con-la-ia-y-lo-probabilístico (privacidad) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#preguntas-abiertas (OQ-15)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 (`scores.json` y `shots.json`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana (material privado hacia un servicio externo)
- decisions — docs/decisions.md, «Historia 4.7» (hojas sin tipografía de la máquina) e «Historia 2.5» (`--source`)
- research — docs/research/B-video-tools.md, sección 2

## Notes

- Risk: medio, porque una medida floja da peores propuestas, que Miguel corrige; enseñar fotogramas sin permiso no se corrige, y por eso
  se niega por defecto. Comprobación adicional: un test recorre el almacén y la carpeta de trabajo sin permiso y no encuentra ninguna
  imagen.
- Tamaño: unas 900 líneas con tests, en dos PR. Orden de construcción:
  1. Medidas, planos y `mcc media analyze`.
  2. Permiso en `project.yaml`, hojas y resumen.
- Todo se mide sobre el proxy, que ya está limpio y a ritmo constante. Los segundos son los del original (historia 6).
- Medidas, con filtros de ffmpeg: `blurdetect` para la nitidez, `signalstats` para la luz, `vidstabdetect` con `vidstabtransform=debug=1`
  para el movimiento y `scdet` para los planos. Probado el 2026-12-25 con ffmpeg 6.1.1: un tramo desenfocado pasa de 4,8 a 19 en
  `blurdetect`, y el movimiento sale fotograma a fotograma. La orden que lo escribe se lanza con la carpeta de trabajo como carpeta actual.
- Se guarda la medida cruda y su puesto dentro del clip. No se comparan crudas entre cámaras: una GoPro es más nítida que un móvil.
- `library/analysis/<asset_id>/scores.json`, `shots.json` y `sheet-NN.jpg`; `library/analysis/<tanda>/digest.md`. Los dos JSON llevan la
  huella del clip y la versión de la receta.
- Los segundos de la hoja se dibujan sin usar ninguna tipografía de la máquina, como en la historia 4.7.
- El campo nuevo de `project.yaml` es `model_access` (`granted_by`, `granted_at`, `source`, `revoked_at`), opcional. Sin él, no hay permiso.
- Límite conocido: `mcc` no puede impedir que un agente con acceso al disco abra un clip por su cuenta. La regla va también en la
  skill de la historia 10, y las hojas ya vistas no se pueden retirar del proveedor.
- `library/analysis/` se sincroniza si Miguel conecta la nube de ese proyecto (E06): sus hojas irían a su Drive. `status` las lista antes.
- Assumption: no se lee la telemetría en esta versión. El temblor sale de la imagen, igual para GoPro y móvil, y Gyroflow lee el
  giroscopio del original por su cuenta. No nace `tools/gopro-telemetry/` ni `mcc media telemetry`. El arquitecto lo confirma.
- Assumption: los planos se detectan con ffmpeg y no hace falta PySceneDetect. El arquitecto lo quita de la pila.
- Assumption: `mcc project set-model-access <proyecto> --allow --source <mensaje> | --revoke` es una orden nueva. El arquitecto la
  confirma.
- Códigos nuevos: `MODEL_ACCESS_REQUIRED` (6) y `PROXY_MISSING` (4, con la orden que lo crea).
- Ficheros que crea: `schemas/analysis.schema.json` y los casos de uso en `src/mcc/editing/`. Cambia `src/mcc/media/`,
  `src/mcc/workspace/`, `schemas/project.schema.json`, `schemas/error-codes.json`, el cableado de `cli` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
