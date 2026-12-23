---
id: 2
type: story
title: "`mcc` solo trabaja con un almacén válido y fuera de git"
parent: epic-projects-and-store
covers: ["E02-REQ-04"]
okrs: []
invariants: ["INV-2", "INV-3", "INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: ["1.4", "1.8"]
refined: true
hitl: false
risk: high
---

# `mcc` solo trabaja con un almacén válido y fuera de git

## Description

Los vídeos de Miguel son privados y viven fuera del repositorio, en una carpeta que señala `MCC_CONTENT_ROOT`. Si esa
variable apunta por error dentro de un árbol de git, el siguiente commit los publicaría. Esta historia lo hace imposible.

- **La guarda.** Antes de cualquier orden que use el almacén, `mcc` comprueba dónde está. No hay opción para saltársela.
- **Los errores.** Cada causa tiene su código y su explicación.
- **La configuración.** `mcc config show` dice qué valor se usa y de dónde sale: opción, variable, archivo o valor por
  defecto.

Con esta historia nace el módulo `mcc.workspace`.

## Requirements

- **E02-REQ-04 — Almacén no válido:** SI `MCC_CONTENT_ROOT` falta, no existe o no admite escritura, ENTONCES `mcc`
  debe terminar con un error que indique la causa.
- **E02-REQ-04.1 — Sin escritura previa:** SI el almacén no es válido, ENTONCES `mcc` debe salir con código 3 sin crear ni
  cambiar ningún archivo.
- **E02-REQ-04.2 — Sin valor por defecto:** `mcc` no debe suponer una ruta cuando falta `MCC_CONTENT_ROOT`.
- **INV-3 — Almacén fuera de git:** SI `MCC_CONTENT_ROOT` apunta dentro de un árbol de git, ENTONCES `mcc` debe
  terminar con error antes de escribir nada.
- **INV-3.1 — Rutas indirectas:** SI la ruta llega a un árbol de git a través de un enlace simbólico, ENTONCES `mcc` debe
  rechazarla con `CONTENT_ROOT_IN_GIT`.
- **INV-3.2 — Carpeta o archivo `.git`:** SI la ruta o un antecesor contiene `.git`, sea carpeta o archivo, ENTONCES `mcc`
  debe rechazarla y nombrar el antecesor.
- **INV-3.3 — Repositorio dentro del almacén:** SI la ruta contiene este repositorio, ENTONCES `mcc` debe rechazarla.
- **INV-3.4 — Carpetas de trabajo:** SI `MCC_STATE_DIR`, `MCC_CACHE_DIR` o `MCC_SCRATCH_DIR` están dentro de un árbol de git,
  ENTONCES `mcc` debe rechazarlas igual que el almacén.
- **INV-11.8 — Origen de cada valor:** CUANDO se ejecuta `mcc config show`, `mcc` debe devolver cada valor de configuración
  con su origen.
- **INV-2.1 — Sin secretos:** SI una variable `MCC_SECRET_*` está definida, ENTONCES `mcc config show` debe indicar que
  existe sin mostrar su valor.
- **E02-REQ-04.3 — Máquina identificada:** CUANDO `mcc` necesita `MCC_HOST_ID` y no existe, debe generarlo una vez y guardarlo
  en `MCC_STATE_DIR`.
- **E02-REQ-04.4 — Diagnóstico:** CUANDO se ejecuta `mcc doctor`, el informe debe incluir el estado del almacén sin detener
  las demás comprobaciones.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-3` — Almacén fuera de git
- `INV-11` — Todo por la CLI
- Must not change: las órdenes que no usan el almacén (`--version`, `schema export`, `skills lint`) funcionan sin
  `MCC_CONTENT_ROOT`.
- Fuera de alcance: crear `store.json` y proyectos (historia 3), leer `project.yaml` y `account.yaml` (historias 3 y 5) y
  resolver credenciales (E04).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-04, 04.1, 04.2 | Variable ausente, carpeta inexistente y carpeta de solo lectura | Código 3 y una causa distinta en cada caso | Test de CLI por caso |
| INV-3, INV-3.2 | Subcarpeta de un repositorio; árbol con `.git` como archivo | `CONTENT_ROOT_IN_GIT` con el antecesor; carpeta sin cambios | Test con un repositorio temporal |
| INV-3.1 | Enlace simbólico hacia un repositorio | Rechazo | Test |
| INV-3.3 | Carpeta que contiene el repositorio | Rechazo | Test |
| INV-3.4 | Cada carpeta de trabajo dentro de git | Rechazo que nombra la variable | Test por variable |
| INV-11.8 | Mismo valor en opción, entorno y archivo | Gana la opción y se dice su origen | Test de precedencia |
| INV-2.1 | `MCC_SECRET_X` definida | Aparece como presente; el valor no está en stdout ni en stderr | Test que busca el valor |
| E02-REQ-04.3 | Dos ejecuciones seguidas | Mismo identificador | Test |
| E02-REQ-04.4 | `mcc doctor` sin almacén | Informe completo con el fallo del almacén | Test de CLI |

Verify: Con `MCC_CONTENT_ROOT` apuntando a una carpeta del repositorio, la orden sale con código 3 y `CONTENT_ROOT_IN_GIT`, y no se crea ningún archivo.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-5--el-almacén-nunca-está-dentro-de-git-adopted (AD-5)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (orden de la configuración)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#entornos (nube y Mac)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#entorno-y-configuración-e01-e02 y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#códigos-de-salida-e01

## Notes

- Risk: alto, porque es la garantía principal de que los medios no llegan a GitHub. Comprobación adicional: probar a mano la
  guarda con la ruta real de la nube y con una carpeta de este repositorio, y pegar las dos salidas en la PR.
- Decision: 2026-12-23. `CONTENT_ROOT_IN_GIT` y el código 3 los fija AD-5.
- Assumption: las otras causas se llaman `CONTENT_ROOT_MISSING`, `CONTENT_ROOT_NOT_FOUND` y `CONTENT_ROOT_NOT_WRITABLE`.
- Si Miguel guarda su carpeta personal en git, el rechazo le afectará: por eso el error nombra el antecesor.
- Ficheros que crea: `src/mcc/workspace/` con la forma estándar y sus tests. Cambia `src/mcc/cli/`,
  `schemas/error-codes.json`, los contratos de `import-linter` y `README.md` con las variables de entorno.
- Definición de hecho: `make check` y `gate` en verde.
