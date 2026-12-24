---
id: 5
type: story
title: "Un aprendizaje solo sube de grado con datos"
parent: epic-brain
covers: ["E03-REQ-10"]
okrs: ["OKR-3"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3, 4]
refined: true
hitl: false
risk: low
---

# Un aprendizaje solo sube de grado con datos

## Description

Un aprendizaje dice qué opción funciona mejor. Su grado indica cuánto se puede confiar en él, así que no puede depender de
una impresión. `mcc brain grade` lo cambia solo si los vídeos del proyecto lo justifican.

- **Umbrales de hoy.** `indicio` pide 5 vídeos por opción y una mediana 1,5 veces mejor. `probado` pide que se repita en otra
  tanda y 10 vídeos por opción en total.
- **Con pruebas.** El cambio guarda en la ficha qué vídeos y qué medianas se usaron. Si no llega, la orden dice cuántos
  vídeos faltan.
- **Sin atajos.** Un grado escrito a mano sin pruebas se trata como `hipotesis`.

## Requirements

- **E03-REQ-10 (OKR-3) — Cambio de certeza:** SI los datos no alcanzan el umbral de un estado, ENTONCES `mcc` debe rechazar el
  paso del aprendizaje a ese estado.
- **E03-REQ-10.1 — Indicio:** CUANDO cada opción tiene al menos 5 vídeos y la mediana de la opción defendida es al menos 1,5
  veces la otra, `mcc` debe aceptar el paso de `hipotesis` a `indicio`.
- **E03-REQ-10.2 — Probado:** CUANDO un `indicio` se repite en al menos 5 vídeos nuevos por opción y el total llega a 10 por
  opción con la misma ventaja, `mcc` debe aceptar el paso a `probado`.
- **E03-REQ-10.3 — Descartado:** CUANDO cada opción tiene al menos 5 vídeos y la ventaja no llega a 1,5, `mcc` debe aceptar el
  paso a `descartado`.
- **E03-REQ-10.4 — Vuelta atrás:** CUANDO se pide volver a `hipotesis` con un motivo, `mcc` debe aceptarlo sin exigir datos.
- **E03-REQ-10.5 — Salto:** SI se pide pasar de `hipotesis` o `descartado` a `probado`, ENTONCES `mcc` debe salir con código 5 y
  los destinos posibles.
- **E03-REQ-10.6 — Lo que falta:** CUANDO se rechaza un cambio por muestra corta, `mcc` debe devolver cuántos vídeos faltan en
  cada opción.
- **E03-REQ-10.7 — Datos incompletos:** SI la comparación tiene datos ilegibles, ENTONCES `mcc` debe rechazar el cambio.
- **E03-REQ-10.8 — Pruebas (OKR-3):** CUANDO se acepta un cambio, `mcc` debe añadir a la ficha la fecha, los dos estados, la
  métrica, y la mediana y los vídeos de cada opción.
- **E03-REQ-10.9 — Grado sin pruebas:** SI un aprendizaje declara un estado distinto de `hipotesis` que su última prueba no
  recoge, ENTONCES `mcc brain context` debe tratarlo como `hipotesis` y avisar.
- **E03-REQ-10.10 — Cambio simultáneo:** SI la ficha cambió desde que se leyó, ENTONCES `mcc` debe salir con código 5 sin
  escribir.
- **INV-13.5 — Pruebas propias:** `mcc brain grade` debe usar solo vídeos del proyecto y de la red del aprendizaje.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el cuerpo de la ficha, las pruebas anteriores, los vídeos y sus mediciones.
- Seguridad:
  - Solo se escribe la ficha del proyecto indicado y su historial.
  - Las pruebas guardan identificadores de vídeo y cifras; ningún dato de la red ni secreto.
  - Los tests usan vídeos y mediciones inventados. Esta historia no lee `/mnt/project-files/`.
- Fuera de alcance: decidir qué aprendizaje probar (E08), cambiar los umbrales y llevar un aprendizaje a `brain/`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E03-REQ-10, 10.6 | 4 vídeos por opción, pedir `indicio` | Código 3; falta 1 en cada opción; ficha sin cambios | Test de CLI |
| E03-REQ-10.1 | 5 por opción con ventaja de 1,5 y de 1,49 | Aceptado; rechazado | Test unitario por caso |
| E03-REQ-10.2 | 5 nuevos con ventaja, 4 nuevos, y 5 nuevos sin ventaja | Aceptado; rechazado en los otros dos | Test unitario por caso |
| E03-REQ-10.3 | 5 por opción con ventaja de 1 y de 2 | Aceptado; rechazado | Test unitario |
| E03-REQ-10.4 | Con motivo y sin él | Aceptado; código 2 | Test de CLI |
| E03-REQ-10.5 | `hipotesis` a `probado` con 20 vídeos | Código 5 y destinos | Test de la tabla |
| E03-REQ-10.7 | Una medición ilegible | Rechazado con el motivo | Test de CLI |
| E03-REQ-10.8 | Cambio aceptado | Prueba en la cabecera; cuerpo con la misma huella; evento | Test de integración |
| E03-REQ-10.9 | `probado` escrito a mano | `hipotesis` en el contexto, con aviso | Test de CLI |
| E03-REQ-10.10 | Editar la ficha durante la orden | Código 5; se conserva la edición | Test de integración |
| INV-13.5 | Vídeos suficientes solo sumando otro proyecto u otra red | Rechazado | Test de CLI |

Verify: Con 4 vídeos por opción, pedir `indicio` se rechaza y dice cuántos faltan.

## References

- parent — docs/initiative-content-creator/tickets/epic-brain/epic-brain.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-21--cerebro-de-dos-niveles-con-ascenso-explícito (AD-21, umbrales)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-7--escrituras-atómicas-con-revisión-sin-bloqueos-entre-máquinas (AD-7)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#cerebro-e03 y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#códigos-de-salida-e01
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e03-cap-4

## Notes

- Orden: `mcc brain grade <learning_id> --project <p> --to <estado> --field <format|hook> --better <opción> --than <opción>
  --length-class <tipo> [--metric] [--reason] [--actor] [--dry-run]`. Para volver a `hipotesis` bastan `--to` y `--reason`.
- Assumption: la orden escribe el cambio y `--dry-run` solo lo muestra, como toda orden que escribe en el almacén (AD-4). El
  agente propone; el código comprueba. No hace falta que Miguel lo apruebe.
- Assumption: destinos posibles: `hipotesis` → `indicio` o `descartado`; `indicio` → `probado`, `descartado` o `hipotesis`;
  `probado` → `descartado` o `hipotesis`; `descartado` → `hipotesis`.
- Assumption: «otra tanda» son vídeos que no están en la prueba del `indicio`. Se piden 5 por opción porque menos es una
  muestra insuficiente (E03-REQ-09), y esos vídeos por sí solos deben mantener la ventaja de 1,5.
- Assumption: `probado` compara los mismos campo, opciones, tipo y métrica que el `indicio`.
- Assumption: si la mediana de la otra opción es 0, hay ventaja solo si la defendida es mayor que 0.
- Assumption: un umbral no alcanzado sale con código 3 y un código de error nuevo, con el motivo y las opciones en `details`.
- Assumption: las pruebas van en la cabecera de la ficha, en una lista `evidence` que solo crece, y el cambio se anota también
  como evento `learning.graded`. Queda pendiente de que el arquitecto lo confirme.
- E03-REQ-10.9 cambia lo que devuelve la historia 3 para un grado sin pruebas; sus tests pasan a crear la prueba. También
  afecta a una ficha importada con otro grado: conserva su estado declarado, pero cuenta como `hipotesis`. Hoy no hay ninguna.
- Límite conocido: quien escriba a mano el estado y una prueba inventada a la vez no se detecta.
- Con esta historia se cumple la garantía de la banda buena de OKR-3. Que un aprendizaje cambie de verdad depende de tener
  mediciones propias (E05).
- Ficheros que crea: el caso de uso y sus reglas en `src/mcc/brain/`. Cambia `schemas/knowledge-card.schema.json`,
  `schemas/error-codes.json`, `contracts-outline.md` y `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde.
