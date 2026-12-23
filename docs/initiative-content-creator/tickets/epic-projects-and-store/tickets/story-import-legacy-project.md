---
id: 9
type: story
title: "@gravedad.opcional entra en el almacén sin tocar la carpeta antigua"
parent: epic-projects-and-store
covers: ["E02-REQ-01", "E02-REQ-02", "E02-REQ-03"]
okrs: ["OKR-1"]
invariants: ["INV-2", "INV-6", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: [5, 8]
refined: true
hitl: false
risk: high
---

# @gravedad.opcional entra en el almacén sin tocar la carpeta antigua

## Description

@gravedad.opcional publica a diario desde guiones sueltos en `/mnt/project-files/`. Para relevarla sin parar, el sistema
nuevo empieza por conocerla. Esta historia importa lo básico y deja la publicación apagada.

- **Qué entra.** El proyecto `gravedad-opcional`, su cuenta de Instagram, el encargo permanente de Miguel, los topes de
  ElevenLabs y la ficha de cada vídeo.
- **Qué no cambia.** La carpeta antigua solo se lee, y la rutina actual sigue siendo la única que publica (D10).
- **Se puede repetir.** Importar otra vez añade lo nuevo, no duplica y respeta lo que `mcc` ya haya cambiado.

Nace el módulo `mcc.migration`, que se borra tras el relevo.

## Requirements

- **E02-REQ-01 (OKR-2, OKR-4) — Crear proyecto:** CUANDO se pide un proyecto nuevo, `mcc` debe crear su carpeta y una configuración
  válida en el almacén.
- **E02-REQ-01.6 — Importar:** CUANDO se ejecuta `mcc migrate legacy --from <carpeta>`, `mcc` debe crear el proyecto, la cuenta,
  la autorización, los topes y un `video.json` por cada ficha de vídeo.
- **E02-REQ-01.7 — Solo lectura:** `mcc migrate legacy` nunca debe escribir en la carpeta de origen.
- **E02-REQ-01.8 — Repetible:** CUANDO se repite la importación sin cambios en el origen, `mcc` debe responder con
  `data.changed: false`.
- **E02-REQ-01.9 — Respeto a lo nuevo:** SI `mcc` cambió un vídeo después de importarlo, ENTONCES la importación debe dejarlo
  como está y nombrarlo en el informe.
- **E02-REQ-01.10 — Informe:** CUANDO termina la importación, `mcc` debe listar cada ficha de vídeo con su destino o el motivo
  de su exclusión.
- **E02-REQ-02 — Varias cuentas:** DONDE un proyecto publica, `mcc` debe permitir asociarle una o más cuentas.
- **E02-REQ-02.4 — Cuenta apagada:** CUANDO se importa la cuenta, `mcc` debe guardarla con `runner: cloud` y
  `enabled: false`.
- **E02-REQ-03 — Permisos y topes:** `mcc` debe guardar en cada proyecto sus autorizaciones y presupuestos, con
  fecha y origen de la decisión.
- **E02-REQ-03.4 — Origen del permiso:** CUANDO se importan la autorización y los topes, `mcc` debe guardar como origen el
  encargo de Miguel del 2026-12-22 que cita `RUTINA.md`.
- **E02-REQ-03.5 — Alcance del permiso:** La autorización importada debe cubrir solo la cuenta de Instagram de
  @gravedad.opcional.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-6` — Publicar con autorización
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: ningún archivo de `/mnt/project-files/` ajeno al almacén nuevo, ni las tareas programadas actuales.
- Fuera de alcance: cola, publicados y textos (E05); mediciones y cerebro (E03); guiones, escenas, caché de voz y recursos
  (E04).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-01.6 | Carpeta antigua sintética con tres fichas | Proyecto, cuenta y tres vídeos | Test de CLI |
| E02-REQ-01.7 | Origen de solo lectura | Termina bien; mismas huellas | Test de integración |
| E02-REQ-01.8 | Segunda ejecución | `changed: false`; almacén sin cambios | Test de CLI |
| E02-REQ-01.9 | Vídeo cambiado con `mcc` entre dos importaciones | Se conserva y sale en el informe | Test de integración |
| E02-REQ-01.10 | Una ficha con JSON roto | Las demás entran; la rota sale con su motivo | Test de CLI |
| E02-REQ-02.4 | Cuenta importada | `cloud`, `false` y zona `Europe/Madrid` | Test de CLI |
| E02-REQ-03.4, 03.5 | Autorización y topes | Origen y fecha; una sola cuenta; 1.000 al día y 15.000 al mes | Test de CLI |
| INV-2 | Todo el almacén importado | Ningún valor de credencial | Test que revisa los archivos |

Verify: Importar dos veces da `changed: false` la segunda, y las huellas de `/mnt/project-files/` son las mismas antes y después.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-28--absorber-primero-mejorar-después-adopted (AD-28)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#migración-sin-parar-la-publicación (fase 1)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (fichas de vídeo y `RUTINA.md`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`legacy`, autorizaciones y topes)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana (encargo permanente)

## Notes

- Risk: alto, porque se ejecuta junto a un sistema que publica cada día. Comprobación adicional: ejecutar antes con
  `--dry-run` sobre la carpeta real y revisar el informe en la PR.
- La importación real se hace en la nube, con el almacén en una subcarpeta nueva del montaje, por ejemplo
  `/mnt/project-files/mcc-content/`. La comparación de huellas excluye esa subcarpeta y lo que la rutina actual cambie
  mientras tanto.
- Assumption: un vídeo publicado cuyo MP4 se encuentra entra como `approved`, con ese archivo como primera versión y
  aprobación `standing`. Si el MP4 no se encuentra, entra como `archived` y el informe lo dice. La migración fija el estado
  directamente, con autor `migration`.
- Assumption: un vídeo de la cola aún sin publicar entra también como `approved`, porque el encargo permanente lo cubre.
- Assumption: los temas excluidos de `RUTINA.md` pasan a `excluded_topics`: salud, finanzas, política, personas reales
  reconocibles e imágenes ajenas.
- Los límites de la rutina pasan a la cuenta: un vídeo al día y 20 horas de retraso como máximo.
- Los tests usan una carpeta antigua sintética, sin copiar datos reales de la cuenta al repositorio.
- Ficheros que crea: `src/mcc/migration/` con la forma estándar y sus tests. Cambia los contratos de `import-linter`.
- Definición de hecho: `make check` y `gate` en verde, e informe de la importación real en la PR.
