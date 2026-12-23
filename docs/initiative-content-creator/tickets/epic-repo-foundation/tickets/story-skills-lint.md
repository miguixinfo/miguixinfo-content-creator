---
id: 9
type: story
title: "Una skill nueva se valida con solo añadir su carpeta"
parent: epic-repo-foundation
covers: ["E01-REQ-04"]
okrs: ["OKR-5"]
invariants: ["INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/research/A-bmad-harness.md
after: [4, 7, 8]
refined: true
hitl: false
risk: low
---

# Una skill nueva se valida con solo añadir su carpeta

## Description

El sistema crece con skills: carpetas con instrucciones que un agente carga cuando las necesita. Para que añadir una sea
seguro sin tocar el núcleo, una orden comprueba que cumple el estándar y que lo que cita existe.

- **Dónde viven.** Una skill propia es `.agents/skills/mcc-<nombre>/`, con un enlace en `.claude/skills/`. El prefijo la
  separa de las de BMAD, que comparten carpeta.
- **Qué se comprueba.** La cabecera, el tamaño, el enlace, las referencias internas y las órdenes `mcc` que cita.
- **Cuándo.** En `make check` y en el trabajo `contracts` de la CI.

## Requirements

- **E01-REQ-04 (OKR-5) — Check único:** CUANDO se abre o actualiza una PR, la CI debe publicar un único resultado `gate` que
  agrupe estilo, tipos, tests, cobertura, arquitectura y guardas.
- **E01-REQ-04.15 — Cabecera:** SI `name` no coincide con la carpeta, tiene mayúsculas o supera 64 caracteres, ENTONCES
  `mcc skills lint` debe salir con código 3 y nombrar la skill y el campo.
- **E01-REQ-04.16 — Descripción:** SI falta `description` o supera 1.024 caracteres, ENTONCES `mcc skills lint` debe salir con
  código 3 y nombrar la skill y el campo.
- **E01-REQ-04.17 — Solo el estándar:** SI la cabecera usa un campo ajeno al estándar Agent Skills, ENTONCES
  `mcc skills lint` debe salir con código 3 y nombrar el campo.
- **E01-REQ-04.18 — Tamaño:** SI `SKILL.md` llega a 500 líneas, ENTONCES `mcc skills lint` debe salir con código 3.
- **E01-REQ-04.19 — Enlace:** SI falta el enlace en `.claude/skills/` o apunta a otro sitio, ENTONCES `mcc skills lint` debe
  salir con código 3 e indicar cómo crearlo.
- **E01-REQ-04.20 — Citas rotas:** SI la skill cita un archivo interno o una orden `mcc` que no existe, ENTONCES
  `mcc skills lint` debe salir con código 3 y nombrar la cita.
- **E01-REQ-04.21 — Skills ajenas:** `mcc skills lint` debe revisar solo las carpetas `mcc-*`.
- **E01-REQ-04.22 (OKR-5) — Solo una carpeta:** CUANDO se añade una skill correcta con su enlace, `gate` debe pasar sin
  cambios en `src/`.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- Must not change: las skills de BMAD ni `skills-lock.json`.
- Fuera de alcance: escribir skills de contenido (E08), la plantilla y la guía de ampliación (E09), y exigir versión fijada a
  las skills de terceros (E09).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-04.15 a 04.18 | Una skill de prueba por cada incumplimiento, y los valores justo en el límite | Código 3 con skill y campo; los límites pasan | Test en carpeta temporal |
| E01-REQ-04.19 | Sin enlace, y con un enlace a otra carpeta | Código 3 con la orden para crearlo | Test en carpeta temporal |
| E01-REQ-04.20 | Cita a `references/no.md` y a `mcc inventada` | Código 3 con cada cita | Test en carpeta temporal |
| E01-REQ-04.21 | Carpeta `bmad-*` con campos propios | Se ignora | Test sobre el repositorio real |
| E01-REQ-04.22 | Skill `mcc-demo` correcta | Código 0, lista la skill | Test en carpeta temporal |
| Sin skills propias | Repositorio actual | Código 0, lista vacía | Test de CLI |

Verify: Una carpeta `mcc-demo` correcta pasa; al quitarle `description`, `mcc skills lint` sale con código 3 y nombra el campo.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-23--extender-es-añadir-una-carpeta (AD-23)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#alta-y-comprobaciones (reglas de `mcc skills lint`)
- research — docs/research/A-bmad-harness.md#cross-agent-standard-yes-agent-skills

## Notes

- Assumption: `mcc skills lint` vive en `mcc.cli`, con sus reglas en `domain`. La arquitectura asigna la orden a E01 y no
  nombra módulo.
- Assumption: se siguen los campos del estándar que recoge la investigación A. Hay que contrastarlos con la especificación
  de Agent Skills al construir.
- No se integra ninguna skill de ejemplo: las pruebas la crean en una carpeta temporal.
- Ficheros que crea: las reglas y la orden en `src/mcc/cli/` y sus tests. Cambia `Makefile`,
  `.github/workflows/ci.yml` (trabajo `contracts`), `schemas/error-codes.json`, `AGENTS.md` y la comprobación de enlaces en
  `mcc doctor`.
- Definición de hecho: `make check` y `gate` en verde.
