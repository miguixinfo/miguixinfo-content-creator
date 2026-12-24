---
id: 8
type: story
title: "El render final solo llega a revisión si pasa el control de calidad"
parent: epic-generation-studio
covers: ["E04-REQ-10", "E04-REQ-11"]
okrs: ["OKR-2"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [7, "2.7"]
refined: true
hitl: false
risk: medium
---

# El render final solo llega a revisión si pasa el control de calidad

## Description

Con la hoja revisada, falta el vídeo. `mcc video render` lo produce en disco local, lo mide y solo entonces lo guarda como una
versión nueva. Lo que llega a `review` ya cumple lo que piden las redes y se puede enseñar a Miguel.

- **Producir.** Vista previa rápida o render final, con HyperFrames.
- **Medir.** Duración, resolución, cadencia, códecs, audio, volumen y tamaño, frente al perfil del proyecto.
- **Guardar con su origen.** Cada versión lleva un archivo que dice de qué entradas y herramientas salió.
- **Decir qué falla.** Si algo no cumple, el vídeo vuelve a producción con todos los motivos, no solo el primero.

## Requirements

- **E04-REQ-10 — Control de calidad:** CUANDO termina un render final, `mcc` debe comprobar su duración, resolución, audio y
  volumen frente al perfil del proyecto.
- **E04-REQ-10.1 — Duración:** SI la duración difiere de la prevista en más de un fotograma, ENTONCES `mcc` debe marcarlo
  como fallo.
- **E04-REQ-10.2 — Volumen:** SI el volumen del archivo final se aparta más de 1 LU del perfil o su pico pasa de -1,0
  dBTP, ENTONCES `mcc` debe marcarlo como fallo.
- **E04-REQ-10.3 — Procedencia:** CUANDO se guarda una versión, `mcc` debe guardar en `renders/vNNN.json` las huellas de sus
  entradas, el motor, las herramientas con su versión y la huella del vídeo.
- **E04-REQ-10.4 — Versión intacta:** `mcc` nunca debe sobrescribir una versión registrada.
- **E04-REQ-10.5 — Render cortado:** SI el proceso se interrumpe, ENTONCES `mcc` debe dejar el vídeo sin versión nueva y
  permitir repetir la orden.
- **E04-REQ-10.6 — Vista previa:** CUANDO se pide `--preview`, `mcc` debe registrar una vista previa sin exigir la hoja
  revisada ni cambiar el estado.
- **E04-REQ-10.7 — Entradas cambiadas:** SI la composición cambia mientras se renderiza, ENTONCES `mcc` debe descartar el
  resultado.
- **E04-REQ-10.8 — Paso a revisión:** CUANDO un render final cumple todo, `mcc` debe registrarlo y dejar el vídeo en `review`.
- **E04-REQ-10.9 — Herramienta que falla:** SI HyperFrames termina con error o agota su tiempo, ENTONCES `mcc` debe
  indicar la causa sin registrar ningún render.
- **E04-REQ-11 (OKR-2) — Render rechazado:** SI el control de calidad falla, ENTONCES `mcc` debe impedir el paso a `review` e
  indicar cada fallo.
- **E04-REQ-11.1 — De vuelta a producción:** SI el control de calidad falla, ENTONCES `mcc` debe dejar el vídeo en
  `production` y guardar las medidas en `qa/`.
- **E04-REQ-11.2 — Aprobación conservada:** SI falla el control de un render nuevo de un vídeo aprobado, ENTONCES `mcc` debe
  conservar la versión aprobada y su aprobación.
- **E04-REQ-11.3 — Sin atajos:** SI se pide pasar de `render` a `review` sin un control superado para la versión final
  vigente, ENTONCES `mcc` debe rechazarlo.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la hoja revisada se exige otra vez al renderizar, para esa misma composición (historia 7).
- Must not change: `register_render` y la regla de que un render final nuevo devuelve un vídeo aprobado a `review`
  (historia 2.7).
- Must not change: `ai_generated: true` en `video.json`. La etiqueta de IA de la red la exige E05 (INV-10).
- Reglas de seguridad: se renderiza en `MCC_SCRATCH_DIR` y se copia el archivo terminado. No se toca
  `/mnt/project-files/`. No hay gasto ni telemetría de HyperFrames. Ningún vídeo entra en git.
- Fuera de alcance: aprobar (historia 2.7), publicar (E05), recortar (`video trim`, E10) y material real (E07).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-10, 10.8 | Composición sintética de 2 s revisada | Un render `final` registrado y el vídeo en `review` | Test con HyperFrames en el trabajo `studio` |
| E04-REQ-10.1 | Vídeo de prueba con un fotograma de más y con dos | Pasa y falla | Test con ffmpeg |
| E04-REQ-10.2 | Audio mono y estéreo a -14 LUFS, a -11 LUFS y con pico de 0 dBTP | Pasan los dos primeros; fallan los otros | Test con ffmpeg por caso |
| E04-REQ-10.3 | Render registrado | `v001.json` válido; sus huellas son las de los archivos | Test de integración |
| E04-REQ-10.4 | Segundo render | `v002`; `v001` con la misma huella | Test de integración |
| E04-REQ-10.5 | Proceso cortado al renderizar, al copiar y antes de registrar | Sin versión nueva; repetir termina bien | Test por caso |
| E04-REQ-10.6 | `--preview` en `production` y en `approved` | Render `preview`; mismo estado y aprobación | Test de integración |
| E04-REQ-10.7 | Escena cambiada a mitad | Código 5; sin versión nueva | Test con renderizador falso |
| E04-REQ-10.9 | Renderizador que falla y que no termina | Error con la causa; sin versión nueva | Test por caso |
| E04-REQ-11, 11.1 | Render sin audio y de otra resolución | Código 3 con los dos fallos; `production` y medidas en `qa/` | Test de integración |
| E04-REQ-11.2 | Vídeo aprobado y render nuevo que falla | Sigue `approved` con su versión | Test de integración |
| E04-REQ-11.3 | `transition` a `review` sin control y con el de otra versión | `EVIDENCE_MISSING` en los dos | Test de CLI |
| INV-13 | Vídeo de A con `--project B` | Código 4, sin cambios | Test de CLI |
| INV-11 | `video render`, con y sin `--dry-run` | Sobre válido y código de salida | Test de CLI común |

Verify: Un render sin audio no pasa a `review` y el resultado nombra el fallo.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#vídeo-generado-e04 (paso 6)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (sonoridad) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`renders/vNNN.json` y `register_render`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-no-funcionales (NFR-4 y NFR-9)
- decisions — docs/decisions.md, «Historia 2.7» y SP-4

## Notes

- Los vídeos actuales no están a -14 LUFS: los MP4 de `diario/` miden entre -10,9 y -11,9. La voz se iguala en mono y al
  pasar a estéreo suma unos 3 LU. Aquí se mide y se corrige el archivo final, así que los vídeos nuevos sonarán unos 3 dB
  más bajos que los publicados hasta hoy.
- Assumption: manda la arquitectura (-14 LUFS y -1,5 dBTP). El medio decibelio hasta -1,0 es margen para la codificación
  de AAC.
- Assumption: `defaults.output_profile` vacío equivale al perfil del formato del vídeo: H.264 y AAC, 30 fps, 1080x1920 o
  1920x1080, y 100 MB como máximo. Los perfiles viven en el código.
- Assumption: la duración prevista es la de `timings.json` llevada al siguiente fotograma, como hace HyperFrames hoy.
- Assumption: el render final se admite en `production`, en `render` (repetir tras un corte) y en `approved`. En `review`
  o `rejected` primero se vuelve a `production`.
- Assumption: el control se hace antes de registrar. Un archivo que no pasa se queda en la carpeta de trabajo, con su ruta
  en el resultado, y no ocupa un número de versión.
- El número del archivo es el de la versión que registra `workspace`. Un archivo que dejó un corte y nadie registró no es una
  versión: se puede sustituir.
- Las órdenes de proceso actuales esperan 5 segundos, pensadas para `doctor`. El render necesita su propio límite de tiempo.
- Tiempo de referencia: de 30 a 75 segundos por Short en el contenedor. El progreso va a stderr.
- Tamaño: unas 700 líneas con tests. Orden de construcción: sondeo y medidas en `mcc.media`; control y perfiles; `mcc
  video render` con procedencia; pruebas `quality_passed` y `quality_failed` conectadas a los estados.
- Códigos nuevos: `QUALITY_FAILED` (3) y `RENDER_FAILED` (3).
- Ficheros que crea: `schemas/render.schema.json` y los casos de uso en `src/mcc/studio/`. Cambia `src/mcc/media/`, el
  cableado de `cli` y `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
