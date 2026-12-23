---
id: 8
type: story
title: "`mcc doctor` dice qué falta y cómo instalarlo"
parent: epic-repo-foundation
covers: ["E01-REQ-12"]
okrs: []
invariants: ["INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [4, 6]
refined: true
hitl: false
risk: low
---

# `mcc doctor` dice qué falta y cómo instalarlo

## Description

El sistema se ejecuta en contenedores que nacen vacíos y en el Mac de Miguel. Cuando falta algo, el agente debe saber qué
y cómo instalarlo sin probar a ciegas.

- **`mcc doctor`.** Reúne las comprobaciones de cada módulo y las agrupa en perfiles. Esta historia entrega el mecanismo y
  el perfil `core`, que cubre lo que hace falta para desarrollar.
- **Preparar una máquina.** `scripts/bootstrap.sh` deja lista una máquina nueva y termina con `mcc doctor`.
- **macOS.** Un flujo semanal ejecuta la suite en macOS, fuera de `gate` porque esos minutos cuestan más.

## Requirements

- **E01-REQ-12 — Entorno incompleto:** SI falta una herramienta necesaria, ENTONCES la comprobación de entorno debe
  indicar cuál y cómo instalarla en ese sistema.
- **E01-REQ-12.1 — Informe:** CUANDO se ejecuta `mcc doctor`, `mcc` debe listar cada comprobación con su nombre, su estado y,
  si falla, la orden de instalación para Linux o para macOS según el sistema.
- **E01-REQ-12.2 — Código de salida:** SI falta una herramienta obligatoria del perfil, ENTONCES `mcc doctor` debe salir con
  código 7.
- **E01-REQ-12.3 — Todo de una vez:** SI fallan varias comprobaciones, ENTONCES `mcc doctor` debe informar de todas en la
  misma ejecución.
- **E01-REQ-12.4 — Perfiles:** DONDE se indica `--profile`, `mcc doctor` debe ejecutar solo las comprobaciones de ese perfil.
- **E01-REQ-12.5 — Sin red:** `mcc doctor` debe funcionar sin conexión.
- **E01-REQ-12.6 — Hooks:** SI los hooks locales no están instalados, ENTONCES `mcc doctor` debe indicarlo con la orden
  `make hooks`.
- **E01-REQ-12.7 — Máquina nueva:** CUANDO termina `scripts/bootstrap.sh`, `mcc doctor` debe salir con código 0.
- **E01-REQ-12.8 — macOS:** CUANDO llega la hora semanal prevista, un flujo de GitHub debe ejecutar la suite de Python en
  macOS.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- Must not change: `gate` no espera al flujo de macOS.
- Fuera de alcance: los perfiles `studio`, `publish`, `edit` y `dashboard`, que llenan sus épicas; el almacén (E02);
  `--online` y credenciales (E04 y E05); enlaces de skills (historia 9).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-12, 12.1 | Sistema simulado Linux y macOS, sin una herramienta | Nombre y orden de instalación de ese sistema | Test unitario con puertos en memoria |
| E01-REQ-12.2 | `PATH` sin `gitleaks` | Código 7, sobre con `ok: false` | Test de CLI |
| E01-REQ-12.3 | Dos herramientas ausentes | Las dos en el informe | Test unitario |
| E01-REQ-12.4 | `--profile core` y un perfil inexistente | Solo `core`; código 2 | Test de CLI |
| E01-REQ-12.5 | Red cortada | Mismo resultado | Test que impide abrir conexiones |
| E01-REQ-12.6 | Repositorio temporal sin hooks | Aviso con `make hooks` | Test de integración |
| E01-REQ-12.7 | Contenedor limpio | Código 0 | Ejecución manual, con la salida en la PR |
| E01-REQ-12.8 | Lanzamiento manual del flujo | Suite en verde en macOS | Enlace a la ejecución en la PR |

Verify: Con `gitleaks` fuera del `PATH`, `mcc doctor` sale con código 7 y muestra cómo instalarlo en Linux y en macOS según el sistema.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#módulos-del-núcleo (`HealthCheck` y `doctor`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#entornos (nube y Mac)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (suite semanal en macOS)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#alta-y-comprobaciones (qué comprueba `mcc doctor`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-no-funcionales (NFR-1 y NFR-3)

## Notes

- Assumption: el perfil `core` comprueba uv, Python 3.13, git, lefthook, gitleaks y los hooks instalados. Node y ffmpeg
  entran con el perfil `studio` en E04.
- Assumption: sin `--profile` se ejecuta `core`. El error se llama `TOOL_MISSING`.
- El puerto `HealthCheck` vive en `mcc.shared`, y `mcc.cli` reúne los de cada módulo, como fija la arquitectura.
- Ficheros que crea: `scripts/bootstrap.sh`, `.github/workflows/macos-weekly.yml` y el puerto y las comprobaciones en
  `src/mcc/shared/` y `src/mcc/cli/`. Cambia `schemas/error-codes.json`, `README.md` y `AGENTS.md`.
- Definición de hecho: `make check` y `gate` en verde.
