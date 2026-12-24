---
id: 4
type: story
title: "Comparar vídeos da la misma respuesta que hoy, y avisa si hay pocos"
parent: epic-brain
covers: ["E03-REQ-07", "E03-REQ-08", "E03-REQ-09"]
okrs: ["OKR-3"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: [2]
refined: true
hitl: false
risk: medium
---

# Comparar vídeos da la misma respuesta que hoy, y avisa si hay pocos

## Description

Para saber si un gancho funciona mejor que otro hay que comparar vídeos parecidos y de la misma edad. Hoy lo hace
`cerebro.py comparar`; aquí pasa a `mcc brain compare` con el mismo cálculo.

- **Traer las mediciones.** `mcc migrate legacy` importa las de `cerebro/videos/` a la carpeta de cada vídeo.
- **Comparar.** Por formato o gancho, dentro de un proyecto, una red y un tipo (`short` o `largo`), con la medición más
  cercana al día 7.
- **No concluir de más.** Con menos de 5 vídeos en una opción, la comparación sale como insuficiente.

E05 añadirá mediciones nuevas en el mismo formato, sin cambiar la comparación.

## Requirements

- **E03-REQ-07 — Comparación justa:** CUANDO se comparan vídeos, `mcc` debe agrupar solo los de igual nicho, red, tipo
  y día de medición.
- **E03-REQ-07.1 — Día 7:** `mcc` debe usar de cada vídeo la medición más cercana al día 7 entre los días 5 y 10 que tenga la
  métrica pedida.
- **E03-REQ-07.2 — Sin medición:** SI un vídeo no tiene esa medición, ENTONCES `mcc` debe contarlo en `unmeasured` y dejarlo
  fuera del cálculo.
- **E03-REQ-07.3 — Importar mediciones:** CUANDO se ejecuta `mcc migrate legacy`, `mcc` debe añadir al vídeo cada medición de su
  ficha que aún no tenga.
- **E03-REQ-07.4 — Medición distinta:** SI una medición ya importada cambia en el origen, ENTONCES `mcc` debe conservar la
  guardada y nombrarla en el informe.
- **E03-REQ-07.5 — Dato ausente:** SI un dato de una medición falta, ENTONCES `mcc` debe guardarlo como `null` con su motivo.
- **E03-REQ-07.6 — Otro nicho:** SI la ficha antigua es de un nicho distinto del del proyecto, ENTONCES `mcc` debe excluir sus
  mediciones con el motivo `other_niche`.
- **E03-REQ-08 — Resultado de la comparación:** CUANDO se comparan vídeos, `mcc` debe devolver la mediana y el número
  de vídeos de cada opción.
- **E03-REQ-08.1 — Mismo resultado:** Con los mismos datos y filtros, `mcc brain compare` debe dar las medianas, los recuentos,
  los mínimos y los máximos de `cerebro.py comparar`.
- **E03-REQ-08.2 — Vídeos usados:** `mcc` debe devolver el identificador de los vídeos de cada opción.
- **E03-REQ-08.3 — Datos ilegibles:** SI un vídeo o sus mediciones no se pueden leer, ENTONCES `mcc` debe nombrarlo en
  `warnings` y devolver `data.incomplete: true`.
- **E03-REQ-09 — Muestra corta:** SI una opción tiene menos de 5 vídeos, ENTONCES `mcc` debe marcar la comparación
  como insuficiente.
- **E03-REQ-09.1 — Una sola opción:** SI un grupo tiene menos de dos opciones, ENTONCES `mcc` debe marcarlo como
  insuficiente.
- **INV-13.4 — Un proyecto:** `mcc brain compare` debe usar solo vídeos del proyecto indicado.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: `video.json` y lo que importa la historia 2.9. Una medición guardada nunca se reescribe (AD-22). Comparar no
  escribe nada.
- Seguridad:
  - `/mnt/project-files/` solo se lee, nunca se recorre entera y no se ejecuta nada de ella; tampoco `cerebro.py`.
  - No se copian notas ni identificadores de la red.
  - Los tests usan fichas y mediciones inventadas.
- Fuera de alcance: medir en la red (E05), decidir el grado de un aprendizaje (historia 5) y gráficos (E10).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E03-REQ-07 | Vídeos de dos redes y dos tipos, sin filtros | Un grupo por red y tipo; nunca mezclados | Test de CLI |
| E03-REQ-07.1 | Mediciones en los días 4, 5, 6, 8, 10 y 11 | Usa la del día 6, la primera de las dos más cercanas | Test unitario por caso |
| E03-REQ-07.2 | Vistas en `null` y vídeo sin mediciones | `unmeasured: 2`; ningún 0 | Test de CLI |
| E03-REQ-07.3 | Importar dos veces y añadir una medición | Sin duplicados; la nueva se añade | Test de integración |
| E03-REQ-07.4 | Cambiar en origen una medición importada | Se conserva y sale en el informe | Test de integración |
| E03-REQ-07.5, 07.6 | Ficha sin alcance; ficha de otro nicho | `null` con motivo; `other_niche` | Test de CLI |
| E03-REQ-08, 08.1 | Conjuntos sintéticos, pares, impares y con empates | Igual que la referencia de `cerebro.py` | Test de caracterización |
| E03-REQ-08.2 | Una comparación | Los identificadores suman el recuento | Test de CLI |
| E03-REQ-08.3 | Una línea de mediciones rota | Aviso e `incomplete: true` | Test de CLI |
| E03-REQ-09, 09.1 | Opciones de 5 y 5, de 5 y 4, y una sola de 9 | Suficiente; insuficiente en las otras dos | Test por caso |
| INV-13.4 | Segundo proyecto con el mismo gancho | No cuenta | Test de CLI |

Verify: Con los mismos datos, `mcc brain compare` y `cerebro.py comparar` dan las mismas medianas y recuentos.

## References

- parent — docs/initiative-content-creator/tickets/epic-brain/epic-brain.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-22--medición-en-ventanas-fijas-y-solo-añadiendo (AD-22)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-28--absorber-primero-mejorar-después-adopted (AD-28) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#mapa-de-capacidades (dependencia con E05)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (medición)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`cerebro/videos/`)

## Notes

- Tamaño: son dos piezas. Orden de trabajo, un commit por paso:
  1. Lectura de mediciones y `brain compare`, con archivos de prueba.
  2. Importación de las mediciones antiguas.

  El objetivo son unas 700 líneas como mucho. Si al terminar el paso 1 se ve que no cabe, el agente para y avisa a la PO, que
  separa el paso 2: una historia es una PR.
- Orden: `mcc brain compare <format|hook> --project <p> [--platform] [--length-class] [--metric]`. La métrica es `views` si no se
  indica. Las opciones salen de mayor a menor mediana, como hoy.
- Assumption: el nicho es el del proyecto, porque un proyecto tiene uno. Por eso no hay filtro de nicho y E03-REQ-07.6 deja
  fuera lo ajeno.
- Assumption: el formato y el gancho salen de `experiment` y, si allí están vacíos, de `legacy`. Un vídeo sin ellos forma la
  opción sin anotar, como hoy. E05 pondrá por delante la copia congelada de la publicación.
- Assumption: las mediciones van en `metrics/<account_id>.jsonl` de cada vídeo, con los campos del contrato. `dia` pasa a
  `age_days`; `window_day` es 2, 7 o 28 si cae en su margen de 3 días y, si no, `null`; `fetched_at` es el día de publicación
  más `dia`, a las 00:00 de Madrid; `publication_id` es `null` hasta que E05 importe las publicaciones.
- Assumption: traducción de métricas: `vistas` `views`, `alcance` `reach`, `me_gusta` `likes`, `comentarios` `comments`,
  `compartidos` `shares`, `guardados` `saves`, `segundos_medios` `avg_watch_s`, `retencion_pct` igual, `seguidores` `followers`.
- `mcc.metrics` no existe hasta E05. `mcc.brain` define el puerto de lectura; escribir las mediciones antiguas va por
  `mcc.workspace.adoption_api`, que solo usa la migración.
- La referencia de E03-REQ-08.1 es una copia, en `tests/support/`, de las dos funciones puras de `cerebro.py` que eligen la
  medición y calculan la mediana. No lleva datos reales.
- El 2026-12-24 dos fichas reales tienen una medición del día 2 cada una, con las vistas en `null`, y la credencial actual
  no lee visitas (OQ-14). La comparación con datos reales se repite en E05, cuando haya cifras del día 7; hasta entonces
  solo se demuestra con datos sintéticos.
- Ficheros que crea: el caso de uso, el puerto y su adaptador en `src/mcc/brain/`. Cambia `src/mcc/migration/`, las fachadas de
  `mcc.workspace`, `contracts-outline.md` y `docs/decisions.md`. `schemas/metric-snapshot.schema.json` es de E05.
- Definición de hecho: `make check` y `gate` en verde.
