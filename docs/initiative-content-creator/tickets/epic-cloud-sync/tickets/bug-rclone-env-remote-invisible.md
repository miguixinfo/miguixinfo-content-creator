---
id: 6
type: bug
title: "`mcc` no ve el remoto definido solo con variables de entorno"
parent: epic-cloud-sync
covers: ["E06-REQ-01"]
invariants: ["INV-2"]
context:
  - docs/decisions.md
  - docs/initiative-content-creator/tickets/epic-cloud-sync/tickets/spike-rclone-own-client.md
after: [4]
refined: false
hitl: false
risk: medium
severity: P1
---

# `mcc` no ve el remoto definido solo con variables de entorno

## Description

En una sesión de nube el remoto `mccdrive` no tiene archivo de rclone: se define con variables
`RCLONE_CONFIG_MCCDRIVE_*`. `mcc` las quitaba del entorno de rclone, así que no veía el remoto y la sincronización no
funcionaba en la nube.

## Reproduction

En una sesión de nube, sin archivo de rclone y con `_TYPE`, `_SCOPE`, `_CLIENT_ID`, `_CLIENT_SECRET` y `_TOKEN`
definidas (visto en la prueba con Drive real del 2026-12-25):

- `mcc sync status --project <p>` sale con `SYNC_REMOTE_INVALID`.
- `mcc doctor --profile sync` da la configuración por ausente.

## Cause Hypothesis

El adaptador de rclone deja pasar una lista fija de variables y ninguna define un remoto.

## Requirements

- **BUG-01 — El remoto se ve:** CUANDO el remoto de un proyecto está definido solo con variables, `status`, `push`,
  `pull`, `resolve` y `doctor --profile sync` deben usarlo.
- **BUG-02 — Solo ese remoto:** `mcc` solo debe pasar a rclone `_TYPE`, `_SCOPE`, `_CLIENT_ID`, `_CLIENT_SECRET` y `_TOKEN` de
  `RCLONE_CONFIG_<REMOTO>`, y solo si está `_TYPE`; ninguna otra `RCLONE_*` nueva. Las que deja fuera las nombra.
- **BUG-03 — La misma validación:** un remoto definido con variables que no sea de tipo `drive` debe rechazarse.
- **BUG-04 — Sin valores:** `mcc` nunca debe mostrar ni guardar el valor de esas variables (INV-2).
- **BUG-05 — Dónde está:** `doctor` debe decir, por nombre, si el remoto está en variables de entorno o en archivo.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| BUG-01 | Remoto solo en variables | Las órdenes copian como con archivo | `tests/integration/test_sync_env_remote.py` |
| BUG-02 | Otras `RCLONE_*` en el entorno | No llegan a rclone | Nombres que anota el rclone de prueba |
| BUG-03 | `_TYPE` `alias`, `union`, `crypt` o `local` | Código `SYNC_REMOTE_INVALID` | El mismo archivo |
| BUG-04 | Un rclone que repite las claves en stderr | Ningún valor en la salida ni en disco | El mismo archivo |
| BUG-05 | Un remoto en variables y otro en archivo | `doctor` lo dice | El mismo archivo |

## Notes

- Las pruebas usan el rclone de mentira: falta repetirlo con rclone y Drive reales en una sesión de nube.
