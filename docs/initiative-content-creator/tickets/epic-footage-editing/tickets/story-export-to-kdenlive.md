---
id: 13
type: story
title: "El montaje se puede retocar a mano en Kdenlive"
parent: epic-footage-editing
covers: ["E07-REQ-12"]
okrs: []
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3, 9]
refined: true
hitl: false
risk: low
---

# El montaje se puede retocar a mano en Kdenlive

## Description

A veces Miguel querrá mover un corte con el ratón. Esta historia le da el montaje en un archivo que Kdenlive abre, con cada clip en su
sitio, y le dice qué tendrá que rehacer allí a mano.

- **Exportar.** `mcc edl export --to <carpeta>` escribe un archivo de OpenTimelineIO a partir de cualquier versión.
- **Avisar.** La respuesta nombra cada efecto que no se traslada y en qué corte estaba.

Es un camino de ida: lo que se cambie en Kdenlive no vuelve a `mcc`.

## Requirements

- **E07-REQ-12 — Exportación:** CUANDO se pide retocar a mano, `mcc` debe exportar el montaje a OpenTimelineIO e
  indicar qué efectos no se trasladan.
- **E07-REQ-12.1 — Cortes en su sitio:** El archivo exportado debe conservar el orden, la entrada y la salida de cada corte, con un
  fotograma de margen.
- **E07-REQ-12.2 — Lista de pérdidas:** `mcc` debe dar en `data.not_transferred` el `id` del corte, el efecto y su valor.
- **E07-REQ-12.3 — Nada en silencio:** SI el montaje usa algo que el exportador no conoce, ENTONCES `mcc` debe listarlo como no trasladado.
- **E07-REQ-12.4 — Capítulos:** CUANDO un corte cruza dos capítulos, `mcc` debe exportarlo como dos trozos seguidos.
- **E07-REQ-12.5 — Fuera del almacén:** SI la carpeta de destino está en el almacén, en un repositorio de git o junto a los originales,
  ENTONCES `mcc` debe rechazarla.
- **E07-REQ-12.6 — Sin pisar:** SI ya hay un archivo con ese nombre y otro contenido, ENTONCES `mcc` debe rechazar la exportación.
- **E07-REQ-12.7 — Originales o copias:** DONDE se usa `--media proxy`, `mcc` debe citar las copias ligeras en lugar de los originales.
- **E07-REQ-12.8 — Clip ausente:** SI falta un archivo citado, ENTONCES `mcc` debe rechazar la exportación y nombrarlo.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: `edl.json` sigue siendo la verdad del montaje. Exportar no crea versión ni cambia el estado.
- Reglas de seguridad: el archivo lleva rutas absolutas del Mac de Miguel. Por eso no se guarda en el almacén, no se sincroniza y no entra en
  git. Los tests usan rutas de prueba.
- Fuera de alcance: volver a importar (D7), proyectos propios de Kdenlive, DaVinci Resolve y otros programas.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-12, 12.2 | Montaje con un LUT | Archivo creado; la respuesta nombra el LUT y su corte | Test de CLI |
| E07-REQ-12.1 | Cortes de clips de 30 y de 59,94, con velocidad y fundido | Al releerlo con la biblioteca, los mismos tiempos con un fotograma de margen | Test de ida y lectura |
| E07-REQ-12.2 | Un montaje con cada efecto del esquema | Todos trasladados o en la lista | Test por efecto |
| E07-REQ-12.3 | Un campo nuevo añadido al esquema en el test | Sale como no trasladado | Test de dominio |
| E07-REQ-12.4 | Corte de 0,5 s sobre la unión de dos capítulos | Dos trozos que suman lo mismo | Test de dominio |
| E07-REQ-12.5 | Destino en el almacén, en un repositorio y en la carpeta de un clip referenciado | Código 3 en los tres | Test por caso |
| E07-REQ-12.6 | Repetir; repetir con otro montaje | `changed: false`; código 5 | Test de CLI |
| E07-REQ-12.7, 12.8 | `--media proxy`; proxy borrado | Cita los proxies; código 4 | Test de CLI |
| INV-4, INV-13 | Cada caso | Originales, `edl.json` y proyecto ajeno iguales | Comprobación común de la historia 5 |
| INV-11 | `edl export`, con y sin `--dry-run` | Sobre válido y código de salida | Test de CLI común |

Verify: Un montaje con un LUT se exporta y la respuesta nombra el LUT como no trasladado.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-19--edljson-es-la-verdad-del-montaje-real-adopted (AD-19: un solo sentido)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (paso 11) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (rutas guardadas)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 (`edl.json`)
- decisions — docs/decisions.md, SP-6 (lo escribe la historia 3)

## Notes

- Risk: bajo, porque no cambia nada del proyecto y es opcional.
- Tamaño: unas 450 líneas con tests, en una PR.
- Qué se espera trasladar: cortes, orden, velocidad, fundido encadenado y pistas de música. Qué se espera perder: LUT, exposición, volumen,
  bajada con la voz, encuadre, estabilización, títulos, fundido a negro y conversión de HDR. La historia 3 lo confirma y su tabla manda.
- La lista sale de recorrer el montaje entero y descontar lo que el exportador marca como trasladado. Así un efecto futuro aparece solo en la
  lista.
- La biblioteca OpenTimelineIO (Apache 2.0) entra en el extra `edit` y en el grupo de desarrollo, para probarla en la CI. Si la historia 3
  encuentra que no hace falta, el archivo se escribe como JSON y se valida en los tests con ella.
- Exporta la última versión, o la que diga `--version`. El nombre del archivo lleva el del vídeo y su versión.
- Con originales HDR, Kdenlive los enseñará con otro color; `--media proxy` lo evita y va más fluido, a cambio de resolución.
- Kdenlive no debería escribir junto a los clips. Si la historia 3 ve que lo hace, `--media proxy` pasa a ser lo normal.
- Comprobación con Kdenlive abierto: no va en la CI. La hizo la historia 3; aquí la PR incluye el mismo montaje exportado por `mcc` y
  abierto otra vez en la nube, si allí funcionó. Si no, queda para cuando Miguel lo use.
- Assumption: `--to <carpeta>` es obligatorio y nada se guarda en el almacén, porque las rutas guardadas son siempre relativas. El arquitecto
  lo confirma.
- Códigos nuevos: `EXPORT_PATH_INVALID` (3) y, si la historia 10 no lo trajo antes, `EDIT_NOT_FOUND` (4). Se reutilizan `EDL_INVALID`,
  `ALREADY_EXISTS`, `ORIGINAL_MISSING` y `PROXY_MISSING`.
- Ficheros que cambia: `src/mcc/editing/`, `pyproject.toml`, `uv.lock`, `schemas/error-codes.json`, el cableado de `cli` y
  contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
