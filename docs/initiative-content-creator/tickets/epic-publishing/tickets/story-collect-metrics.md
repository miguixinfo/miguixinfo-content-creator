---
id: 6
type: story
title: "Cada vídeo publicado vuelve con sus resultados"
parent: epic-publishing
covers: ["E05-REQ-11"]
okrs: ["OKR-3"]
invariants: ["INV-2", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: [4, "3.4"]
refined: true
hitl: true
risk: medium
---

# Cada vídeo publicado vuelve con sus resultados

## Description

Sin resultados no se aprende nada: el cerebro compara vídeos por lo que consiguieron a la misma edad. Hoy lo anota
`medir.py`. Esta historia lo lleva a `mcc metrics collect` y crea el módulo `mcc.metrics`.

- **Ventanas fijas.** Cada publicación se mide a los 2, 7 y 28 días, con 3 días de margen. Una medición no se cambia
  nunca.
- **Huecos honrados.** Un dato que la red no da se guarda vacío, con su motivo. Nunca como 0.
- **Permiso de estadísticas.** Sin `instagram_manage_insights` solo hay me gusta y comentarios.

Miguel hace una parte: añadir ese permiso a la credencial de Meta (OQ-14). La historia funciona sin él, pero OKR-3 no se
cumple con visitas vacías.

## Requirements

- **E05-REQ-11 (OKR-3) — Mediciones:** CUANDO una publicación cumple 2, 7 y 28 días, `mcc` debe añadir una medición con
  su fecha sin cambiar las anteriores.
- **E05-REQ-11.1 — Margen:** CUANDO la edad está entre el día de la ventana y tres días después, `mcc metrics collect
  --execute` debe añadir la medición de esa ventana.
- **E05-REQ-11.2 — Una por ventana:** SI ya hay una medición de esa ventana, también importada, ENTONCES `mcc` no debe
  añadir otra.
- **E05-REQ-11.3 — Ventana perdida:** SI pasó el margen sin medir, ENTONCES `mcc` debe informar de la ventana perdida
  sin inventar una medición.
- **E05-REQ-11.4 — Dato no disponible:** SI la red no da un dato, ENTONCES `mcc` debe guardarlo como `null` y anotar el
  campo y el motivo en `missing`.
- **E05-REQ-11.5 — Cierre:** CUANDO se añade la medición del día 28, `mcc` debe pasar la publicación a `measured`.
- **E05-REQ-11.6 — Ensayo por defecto:** SI falta `--execute`, ENTONCES `mcc metrics collect` debe devolver qué mediría,
  sin usar la red ni escribir.
- **E05-REQ-11.7 — Fallo parcial:** SI falla la consulta de una publicación, ENTONCES `mcc` debe guardar las demás y
  nombrar la que falta.
- **E05-REQ-11.8 — Ejecutor:** SI `MCC_HOST_ROLE` no coincide con `publishing.runner`, ENTONCES `mcc metrics collect
  --execute` debe salir con código 5 y `NOT_THE_RUNNER`.
- **INV-2.4 — Permiso que falta:** SI la credencial no tiene permiso de estadísticas, ENTONCES `mcc` debe avisar con el
  nombre del permiso, sin mostrar ningún valor de la credencial.
- **INV-13.6 — Mediciones de su proyecto:** `mcc` debe guardar cada medición en el proyecto de su publicación.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: las mediciones existentes, byte a byte, ni el historial de publicaciones.
- Must not change: `credential_status` cuando solo falta el permiso de estadísticas.
- Fuera de alcance: comparar vídeos y cambiar el grado de un aprendizaje (E03), contestar comentarios, medir a 1 y 24
  horas y las estadísticas de YouTube (historia 9 deja la publicación lista para medirse).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-11, 11.1 | Edades de 1, 2, 5, 6, 7, 10, 11, 28, 31 y 32 días | Mide en 2, 5, 7, 10, 28 y 31 | Test con reloj fijo |
| E05-REQ-11 | Tres ventanas seguidas | Tres líneas; las anteriores conservan su huella | Test de integración |
| E05-REQ-11.2 | Dos ejecuciones el mismo día; ventana ya importada | `changed: false` | Test de CLI |
| E05-REQ-11.3 | Primera ejecución a los 15 días | Ventanas 2 y 7 perdidas en el informe; sin líneas | Test de CLI |
| E05-REQ-11.4, INV-2.4 | Permiso denegado; métrica que no llega | `null` con motivo; aviso con el permiso | Test con servidor falso |
| E05-REQ-11.4 | La red devuelve 0 visitas | Se guarda 0, sin `missing` | Test con servidor falso |
| E05-REQ-11.5 | Medición del día 28 | `measured` | Test de integración |
| E05-REQ-11.6 | Sin `--execute` | Plan; 0 peticiones | Test que cuenta peticiones |
| E05-REQ-11.7 | Una de tres consultas falla | Dos líneas y la tercera nombrada | Test con servidor falso |
| E05-REQ-11.8 | Máquina `local` con ejecutor `cloud` | Código 5; 0 peticiones | Test de CLI |
| INV-13.6 | Cuenta en dos proyectos | Cada medición en el suyo | Test que compara huellas |
| INV-11 | La orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: `mcc metrics collect` da los mismos valores que `medir.py` el mismo día, y un dato no disponible sale con su motivo.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-22--medición-en-ventanas-fijas-y-solo-añadiendo (AD-22)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-13--un-solo-ejecutor-por-cuenta (AD-13) (medir con la cuenta apagada)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (medición y `MetricsSource`)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`diario/medir.py`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-13 y OQ-14)
- research — docs/research/C-storage-publish-trends.md, sección 5

## Notes

- Decision: 2026-12-24. OQ-13: no se mide a 1 ni a 24 horas. Harían falta más ejecuciones diarias y más llamadas a Meta.
- Assumption: la edad son días de calendario en la zona de la cuenta. `medir.py` usa la fecha de la máquina, así que
  cerca de medianoche pueden diferir en un día; la comparación se hace a mediodía.
- Assumption: la comparación con `medir.py` se hace leyendo lo que imprime la rutina ese día. Esta historia no lo
  ejecuta ni toca su carpeta. Los valores pueden moverse entre dos lecturas: se acepta la diferencia si la segunda es
  mayor o igual.
- Assumption: si Miguel no añade el permiso, la historia se cierra con las visitas en `null` y el motivo, y OKR-3 queda
  señalado como pendiente de OQ-14 en `docs/decisions.md`.
- Assumption: el formato de las líneas es el que definió E03 para las importadas. Si no trae `publication_id`, la
  ventana se reconoce por vídeo y cuenta.
- Las métricas se piden en una sola llamada por publicación. `plays` e `impressions` están retiradas y hacen fallar la
  petición entera.
- La cuenta puede estar apagada: medir no publica, y durante la prueba en paralelo se mide con las dos herramientas.
- Quitar los paréntesis de `metrics` en los contratos de `import-linter` es el único cambio que esta historia pide en
  `pyproject.toml`.
- Ficheros que crea: `src/mcc/metrics/` con la forma estándar, sus tests y `schemas/metric-snapshot.schema.json`.
- Definición de hecho: `make check` y `gate` en verde, y la comparación real de un día en la PR, sin identificadores.
