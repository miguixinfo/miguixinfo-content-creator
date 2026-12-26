---
type: epic
title: "Sincronización con la nube"
parent: initiative-content-creator
covers: ["CAP-3"]
okrs: []
invariants: ["INV-2", "INV-4", "INV-11", "INV-12", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: medium
---

# Sincronización con la nube

## Description

`push` y `pull` por proyecto entre el almacén y Google Drive, para quien lo active. Permite ver en el Mac los vídeos hechos en la nube. Es la épica E06 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

Miguel tiene el mismo proyecto en el Mac y en la nube sin que ninguna copia borre o pise nada en silencio.

## OKRs

Ningún OKR directo, según el PRD.

## Invariants

- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-12 — Sincronizar no borra:** `push` y `pull` nunca deben borrar un archivo en ningún extremo.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD.

- **E06-REQ-01 — Opcional por proyecto:** DONDE un proyecto no tiene nube configurada, `mcc` debe ofrecer las demás
  operaciones sin pedirla.
- **E06-REQ-02 — Diferencias:** CUANDO se consulta la sincronización, `mcc` debe listar lo que está solo en local, solo
  en la nube y lo que difiere.
- **E06-REQ-03 — Plan antes de copiar:** SI `push` o `pull` no se confirma, ENTONCES `mcc` debe mostrar el plan sin
  copiar archivos.
- **E06-REQ-04 — Conflicto:** SI un archivo difiere en los dos extremos, ENTONCES `mcc` debe conservar ambas versiones
  y marcar el conflicto.
- **E06-REQ-05 — Exclusiones:** `mcc` debe excluir de la sincronización el índice, los temporales y las credenciales.
- **E06-REQ-06 — Comprobación:** CUANDO termina una copia, `mcc` debe comparar el hash de cada archivo en los dos
  extremos.
- **E06-REQ-07 — Copia interrumpida:** CUANDO se repite una copia interrumpida, `mcc` debe transferir solo los archivos
  que faltan.
- **E06-REQ-08 — Proyecto ocupado:** MIENTRAS se escribe un render del proyecto, `mcc` debe rechazar su sincronización.
- **E06-REQ-09 — Límite de la nube:** SI la nube rechaza una copia por espacio o cuota, ENTONCES `mcc` debe detenerse y
  listar lo pendiente.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Mueve rclone varios GB con cliente propio, también desde la nube? | — | — | — |
| **S2** | Miguel ve qué falta en cada lado antes de copiar nada | E06-REQ-01, E06-REQ-02, E06-REQ-05 | INV-2, INV-11, INV-12, INV-13 | — |
| **S3** | Un proyecto pasa de una máquina a otra sin cambiar un byte | E06-REQ-03, E06-REQ-06 | INV-2, INV-4, INV-11, INV-12, INV-13 | — |
| **S4** | Dos cambios a la vez no se pisan | E06-REQ-04 | INV-4, INV-11, INV-12, INV-13 | — |
| **S5** | Una copia cortada sigue donde estaba | E06-REQ-07, E06-REQ-08, E06-REQ-09 | INV-2, INV-11, INV-12, INV-13 | — |

## Done when

- Un proyecto subido desde una máquina se baja en otra con los mismos hashes.
- Un archivo cambiado en los dos extremos queda como conflicto, con ambas versiones conservadas.
- Un proyecto sin nube configurada hace todo lo demás sin pedirla.

## Boundaries

- Non-goal: `bisync`, espejo con borrado y copia de seguridad cifrada.
- Non-goal: otros proveedores además de Google Drive en v1; el backend queda intercambiable (D6).

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e06-cap-3
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-10, AD-12, AD-13, AD-20)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. No mueve ningún objetivo de forma directa, según el PRD; habilita UJ-5 con vídeos hechos en la nube.
- Decision: 2026-12-25. SP-5: AD-12 se mantiene y Drive da SHA-256 sin bajar el archivo; en la nube `mcc` ve el remoto desde la PR 67; Miguel renueva el permiso cada semana; falta la lectura del día 8 ([SP-5](../../../decisions.md#sp-5--rclone-con-cliente-propio-y-google-drive-2026-12-25)).
- Open question: OQ-7, ¿cuánto espacio de Drive hay y qué se sube? Valor de trabajo: sin originales salvo petición. La cierra Miguel.
- Open question: OQ-8, ¿verá rclone todo Drive o solo lo que él cree? Valor de trabajo: solo lo que él cree. La cierra Miguel.
- Open question: ¿acepta Miguel que las sesiones de nube guarden el permiso de Drive en los secretos de su entorno? El agente que trabaja en ellas podría leerlo. Valor de trabajo: sí, con el ámbito `drive.file`, que solo alcanza a lo que crea ese cliente. La cierra Miguel en la historia 1.
- Open question: ¿debe `PAUSE` parar todas las máquinas? Hoy solo para la máquina donde está, y copiarlo no serviría para quitarlo, porque sincronizar no borra. Valor de trabajo: no se copia y `status` lo avisa; un proyecto se pausa en todas con `mcc project pause` y una sincronización. La cierra Miguel.
- Open question: OQ-10, ¿qué modelo de Mac usa Miguel? Aquí solo decide cuánto espacio local hay; se le pregunta en la historia 1. La cierra Miguel.
- Assumption: los archivos que solo crecen (historial, gasto y mediciones) no se tratan como los demás: gana el que continúa al otro y nunca se pierde una línea. El arquitecto lo añade a AD-12.
- Assumption: las voces pagadas solo se añaden. Si hay dos distintas con la misma clave, cada lado conserva la suya. El arquitecto lo añade a AD-12.
- Assumption: un conflicto deja aparte el vídeo entero y se resuelve por carpeta. AD-12 habla de archivos sueltos; el arquitecto lo confirma.
- Assumption: rclone lee su propia credencial y `mcc` nunca la ve. Es una excepción a AD-10 que el arquitecto confirma tras la historia 1.
- Assumption: las historias añaden órdenes u opciones que contracts-outline.md no nombra: `project set-sync`, `--common`, `pull --remote` y `resolve --plan`. El arquitecto las confirma.
- Assumption: la historia 5 pasa a `hitl: true` y va después de la 4: Miguel hace en su Mac el primer viaje real, y no conviene hacerlo sin saber resolver un conflicto.
