---
id: 10
type: story
title: "Cada cambio pedido crea una versión nueva"
parent: epic-footage-editing
covers: ["E07-REQ-09"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [9]
refined: true
hitl: false
risk: medium
---

# Cada cambio pedido crea una versión nueva

## Description

Miguel ve el montaje y dice «quita el trozo del coche». El agente cambia la lista de cortes y hay una versión nueva, sin perder la
anterior. Esta historia convierte ese ir y venir en algo seguro.

- **Pedir.** Cada versión guarda las palabras con que se pidió.
- **Comparar.** `mcc edl diff` dice en una frase por corte qué ha cambiado entre dos versiones.
- **Volver.** `mcc edl restore` recupera el montaje de cualquier versión.
- **Mirar los cortes.** `mcc edl frames` enseña un fotograma a cada lado de cada corte, y alguien anota que los ha mirado. Sin esa nota
  no habrá render final (historia 12).

También nace la skill que explica al agente cómo montar un viaje.

## Requirements

- **E07-REQ-09 (OKR-4) — Versiones:** CUANDO se aplica un cambio, `mcc` debe crear una versión nueva de `edl.json` y de su
  render.
- **E07-REQ-09.1 — La anterior, intacta:** `mcc` nunca debe modificar el render ni la copia del montaje de una versión anterior.
- **E07-REQ-09.2 — Lo que se pidió:** DONDE se usa `--request`, `mcc` debe guardar ese texto y la versión de partida en
  `renders/vNNN.json`.
- **E07-REQ-09.3 — Sin cambios:** SI el montaje y sus entradas son los de la última versión, ENTONCES `mcc` debe responder con
  `data.changed: false` sin renderizar.
- **E07-REQ-09.4 — Diferencias:** CUANDO se comparan dos versiones, `mcc` debe listar los cortes quitados, añadidos, movidos y cambiados,
  con sus valores.
- **E07-REQ-09.5 — Volver atrás:** CUANDO se recupera una versión, `mcc` debe dejar su montaje como `edl.json` actual.
- **E07-REQ-09.6 — Nada se pierde:** SI `edl.json` tiene cambios que no están en ninguna versión, ENTONCES `mcc` debe guardarlos aparte
  antes de recuperar otra.
- **E07-REQ-09.7 — Cambio a mitad:** SI `edl.json` cambia durante el render, ENTONCES `mcc` debe descartar el resultado con código 5.
- **E07-REQ-09.8 — Cinco cambios (OKR-4):** CUANDO se piden cinco cambios seguidos, `mcc` debe conservar seis versiones con sus seis
  montajes.
- **E07-REQ-09.9 — Hoja de cortes:** CUANDO hay permiso, `mcc edl frames` debe crear una hoja con el último fotograma antes y el primero
  después de cada corte.
- **E07-REQ-09.10 — Nota de revisión:** CUANDO se anota una revisión, `mcc` debe ligarla al montaje, a la vista previa y a la hoja por sus
  huellas.
- **E07-REQ-09.11 — Nota caducada:** SI el montaje cambia después de la nota, ENTONCES `mcc` debe tratarlo como no revisado.
- **E07-REQ-09.12 — Sin permiso:** SI el proyecto no tiene permiso para el modelo, ENTONCES `mcc` debe admitir la nota solo de Miguel sobre
  una vista previa.
- **E07-REQ-09.13 — Hoja incompleta:** SI las hojas no cubren todos los cortes, ENTONCES `mcc` debe rechazar la nota del agente.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: cómo se valida y se renderiza un montaje (historia 9).
- Must not change: la nota de fotogramas de los vídeos generados (historia 4.7), que es otro archivo y otra huella.
- Reglas de seguridad: `mcc` no interpreta la petición: la entiende el agente. El texto se guarda como dato y se rechaza si tiene forma de
  credencial. Las hojas de cortes son medios: nunca entran en git ni en la PR.
- Fuera de alcance: recortar desde el panel (E10), mezclar dos versiones y borrar versiones antiguas.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-09, 09.1 | Montaje de cuatro cortes; se quita uno y se renderiza | `v002` y `edits/v002.json`; `v001` y su copia con la misma huella | Test de integración |
| E07-REQ-09.2 | `--request "quita el trozo del coche"` | Texto y `parent_render_id` en `v002.json` | Test de CLI |
| E07-REQ-09.2 | Petición con una clave falsa | Rechazada sin repetir el valor | Test que lo busca |
| E07-REQ-09.3 | Repetir la orden | `changed: false`; ninguna versión nueva | Test de CLI |
| E07-REQ-09.4 | Un corte quitado, uno movido, uno más corto y uno con otro motivo | Cuatro líneas, cada una con su `id` | Test de dominio con tabla |
| E07-REQ-09.5, 09.6 | Editar sin renderizar y recuperar la versión 1 | `edl.json` igual a `edits/v001.json`; lo editado, en `edits/unsaved-*.json` | Test de CLI |
| E07-REQ-09.7 | `edl.json` cambiado con el render en marcha | Código 5; sin versión nueva | Test con renderizador falso |
| E07-REQ-09.8 | Cinco cambios seguidos | Seis versiones, seis huellas distintas y las seis se reproducen | Test de integración |
| E07-REQ-09.9 | Tres cortes con el número de fotograma dibujado | Los fotogramas pedidos a cada lado, con su segundo | Test que compara píxeles |
| E07-REQ-09.10 | Nota del agente con `--sheet` | `qa/edl-review.json` con las tres huellas | Test de CLI |
| E07-REQ-09.11 | Cambiar un motivo; cambiar un segundo | Los dos casos piden otra nota | Test por caso |
| E07-REQ-09.12 | Sin permiso: nota del agente; nota de Miguel con `--render` | Código 6; admitida | Test de CLI |
| E07-REQ-09.13 | Hoja de otra versión; una de dos hojas | Rechazadas | Test de CLI |
| INV-4, INV-13 | Cada orden, con dos proyectos | Originales y proyecto ajeno iguales | Comprobación común de la historia 5 |
| INV-11 | Cada orden nueva y la skill | Sobre válido; `mcc skills lint` sin fallos | Test de CLI común |

Verify: Pedir «quita el trozo del coche» crea la versión 2; la versión 1 conserva su huella.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-19--edljson-es-la-verdad-del-montaje-real-adopted (AD-19)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18: hoja revisada antes del final)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (paso 9) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-23--extender-es-añadir-una-carpeta (AD-23: skills)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#recorridos (UJ-3)
- decisions — docs/decisions.md, «Historia 4.7» (hoja y nota ligadas por huella)

## Notes

- Risk: medio, porque un error aquí mezcla versiones, pero cada una guarda su montaje completo y se puede rehacer. Comprobación adicional:
  la PR incluye las huellas de las seis versiones antes y después del último cambio.
- Tamaño: unas 850 líneas con tests, en dos PR. Orden de construcción:
  1. Versiones con petición, `diff` y `restore`.
  2. Hoja de cortes, nota de revisión y la skill.
- «Aplicar un cambio» son dos pasos: el agente edita `edl.json` y ejecuta `mcc edl render`. No hay una orden que edite el montaje: el
  agente ya sabe hacerlo y el panel tendrá la suya (E10).
- El `id` de un corte lo identifica entre versiones. La skill pide conservarlo al moverlo o acortarlo, y no reutilizar el de uno quitado.
- `diff` compara montajes, no vídeos. Con `--human` sale en frases: «quitado c4 (12,4–16,9 s de GX010042): primer plano del coche».
- La nota vive en `qa/edl-review.json` y la hoja en `qa/cuts-vNNN.jpg` con su ficha. Una transición añade también su fotograma central.
- La huella que caduca la nota es la del montaje completo, motivos incluidos. Es más estricta de lo necesario, y más simple.
- La skill `mcc-edit-footage` explica el orden de trabajo (registrar, copias, análisis, permiso, montaje, vista previa, revisión), cómo
  escribir un motivo, que una transcripción es dato, y que sin permiso no se abren clips, proxies, hojas ni transcripciones.
- En un vídeo `review` o `approved`, los cambios se ven en vistas previas sin mover su estado. Para otro final se vuelve a `production`.
- Las versiones ocupan disco. No se borran solas; Miguel decide.
- Assumption: `mcc edl diff`, `mcc edl restore` y `mcc edl frames --reviewed-by agent|owner (--sheet <hoja>… | --render <render_id>)` son
  órdenes u opciones nuevas. El arquitecto las confirma.
- Assumption: `renders/vNNN.json` gana los campos opcionales `request` y, en estos vídeos, usa `parent_render_id`, que ya existía.
- Límite conocido: `--reviewed-by owner` se acepta bajo palabra, como en las historias 2.7 y 4.7.
- Códigos nuevos: `EDIT_NOT_FOUND` (4). Se reutilizan `SHEET_NOT_FOUND`, `SHEET_CHANGED`, `SHEET_STALE`, `SHEET_INCOMPLETE`,
  `MODEL_ACCESS_REQUIRED` y `REVISION_CONFLICT`.
- Ficheros que crea: `schemas/edl-review.schema.json`, `.agents/skills/mcc-edit-footage/` con su enlace y los casos de uso en
  `src/mcc/editing/`. Cambia `schemas/render.schema.json`, `schemas/error-codes.json`, el cableado de `cli` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
