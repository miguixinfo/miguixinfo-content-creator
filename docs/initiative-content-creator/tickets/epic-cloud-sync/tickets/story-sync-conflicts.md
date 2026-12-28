---
id: 4
type: story
title: "Dos cambios a la vez no se pisan"
parent: epic-cloud-sync
covers: ["E06-REQ-04"]
okrs: []
invariants: ["INV-4", "INV-11", "INV-12", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3]
refined: true
hitl: false
risk: high
---

# Dos cambios a la vez no se pisan

## Description

Si el Mac y la nube cambian el mismo archivo antes de sincronizar, `mcc` no puede saber cuál vale. Esta historia lo dice y deja
elegir sin perder ninguna versión.

- **Señalar.** `push` y `pull` nombran cada conflicto, no lo tocan y salen con código 5. Lo demás se copia.
- **Enseñar.** `mcc sync resolve` muestra las dos versiones, para que el agente se las explique a Miguel en el chat.
- **Elegir.** Con `--keep local` o `--keep remote` y confirmación, una versión queda en los dos lados y la otra se guarda.

Hay elecciones que `mcc` no acepta sin más: las que harían olvidar que un vídeo ya se envió, devolverían un permiso retirado o
borrarían gasto anotado.

## Requirements

- **E06-REQ-04 — Conflicto:** SI un archivo difiere en los dos extremos, ENTONCES `mcc` debe conservar ambas versiones
  y marcar el conflicto.
- **E06-REQ-04.1 — Código y lista:** SI hay conflictos, ENTONCES `push` y `pull` deben salir con código 5 y nombrar cada uno, con y
  sin `--execute`.
- **E06-REQ-04.2 — Lo demás sigue:** CUANDO `push` o `pull` se confirma con conflictos, `mcc` debe copiar los archivos de los
  vídeos que no tienen ninguno.
- **E06-REQ-04.3 — Vídeo entero:** SI un archivo de un vídeo está en conflicto, ENTONCES `mcc` debe dejar sin copiar todos los
  archivos de ese vídeo.
- **E06-REQ-04.4 — Proyectos distintos:** SI `project.yaml` está en conflicto y no hay base, ENTONCES `mcc` debe rechazar toda la
  copia.
- **E06-REQ-04.5 — Mismo cambio:** SI los dos lados cambiaron al mismo contenido, ENTONCES `mcc` debe actualizar la base sin marcar
  conflicto.
- **E06-REQ-04.6 — Ver las dos:** CUANDO se ejecuta `mcc sync resolve` sin `--execute`, `mcc` debe dar de cada versión su huella,
  su tamaño y una ruta donde abrirla.
- **E06-REQ-04.7 — Lo que se vio:** SI una versión cambió desde el plan indicado en `--plan`, ENTONCES `mcc sync resolve` debe
  salir con código 5 sin cambiar nada.
- **E06-REQ-04.8 — Resolver:** CUANDO se confirma `--keep`, `mcc` debe dejar la versión elegida en los dos lados.
- **E06-REQ-04.9 — La otra se guarda:** CUANDO se resuelve un conflicto, `mcc` debe guardar antes la versión descartada en
  `_versions/` de su lado.
- **E06-REQ-04.10 — Por carpeta:** SI el conflicto está en `video.json` o en `renders/`, ENTONCES `mcc sync resolve` debe exigir la
  carpeta del vídeo entera.
- **E06-REQ-04.11 — Envíos:** SI la versión elegida pierde un envío que consta en la otra, ENTONCES `mcc` debe rechazar la
  elección con código 5.
- **E06-REQ-04.12 — Permisos:** SI el `project.yaml` elegido permite más que el descartado, ENTONCES `mcc` debe exigir `--source`
  con el mensaje de Miguel.
- **E06-REQ-04.13 — Registros:** SI el conflicto es de un archivo `.jsonl`, ENTONCES `mcc` debe rechazar `--keep` e indicar las
  líneas que faltan en cada lado.
- **E06-REQ-04.14 — Rastro:** CUANDO se resuelve un conflicto, `mcc` debe anotar un evento con autor, ruta, versión elegida y las
  dos huellas.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-12 — Sincronizar no borra:** `push` y `pull` nunca deben borrar un archivo en ningún extremo.
  SI Miguel no ha confirmado la lista exacta en esa ejecución, ENTONCES `mcc` debe rechazar quitar un archivo de la nube.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-12` — Sincronizar no borra
- `INV-13` — Proyectos aislados
- Must not change: cómo se decide que algo es un conflicto (historia 2) ni cómo se guarda una versión anterior (historia 3).
- Must not change: la aprobación ligada a la huella (historia 2.7). Resolver no aprueba ni conserva una aprobación que no
  corresponda al render que queda.
- Reglas de seguridad: `mcc` no elige nunca por su cuenta, tampoco por fecha o `revision`. Una entrada de
  `shared/voice-cache/` o un original de `library/raw/` no se resuelven: no se reemplazan.
- Fuera de alcance: mezclar dos versiones de un archivo, comparar vídeos y resolver desde el panel (E10).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E06-REQ-04, 04.1 | `video.json` cambiado en los dos lados; `push` y `pull`, con y sin `--execute` | Código 5 y su ruta; las dos huellas siguen | Test de CLI |
| E06-REQ-04.2, 04.3 | Dos vídeos nuevos y otro en conflicto con un render nuevo | Los dos copiados; del tercero, nada | Test de integración |
| E06-REQ-04.4 | Dos proyectos distintos con el mismo identificador, sin base | Código 5; 0 archivos copiados | Test de CLI |
| E06-REQ-04.5 | El mismo cambio en los dos lados | Código 0; base al día | Test de integración |
| E06-REQ-04.6 | `resolve` sin confirmar | Dos versiones que se abren; mismas huellas en los dos lados | Test de CLI |
| E06-REQ-04.7 | Cambio en cada lado después del plan; `--execute` sin `--plan` | Código 5, 5 y 2; sin cambios | Test por caso |
| E06-REQ-04.8, 04.9 | `--keep local` y `--keep remote` | Misma huella en los dos lados; la otra, en `_versions/` | Test de integración |
| E06-REQ-04.10 | `v002.mp4` distinto en cada lado; resolver solo el MP4 y la carpeta | Código 2; carpeta coherente y `mcc project validate` sin errores | Test de CLI |
| E06-REQ-04.11 | Publicación `published` frente a `scheduled`; intento sin confirmar frente a ninguno | Código 5, elija el lado que elija | Test por caso |
| E06-REQ-04.12 | Permiso retirado, tope menor o pausa en la versión descartada; sin y con `--source` | Código 6; resuelto con el origen anotado | Test por caso |
| E06-REQ-04.13 | Gasto con líneas distintas en cada lado | Código 5; las líneas de cada lado; mismos bytes | Test de CLI |
| E06-REQ-04.14 | Conflicto resuelto | Una línea en el historial | Test de CLI |
| INV-4 | `resolve` sobre un original y sobre una voz | Rechazo; mismas huellas | Test de CLI |
| INV-12 | Resolver una secuencia de conflictos al azar | Todo contenido previo sigue en su sitio o en `_versions/` | Test de propiedad con semilla fija |
| INV-13 | Ruta de otro proyecto, con `..` y a través de un enlace | Código 3; el otro proyecto no cambia | Test por caso |
| INV-11 | `sync resolve` | Sobre válido y código de salida | Test de CLI común |

Verify: Cambiar `video.json` en los dos lados hace que `push` salga con código 5 y lo nombre; ninguna versión se pierde.

## References

- parent — docs/initiative-content-creator/tickets/epic-cloud-sync/epic-cloud-sync.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-12--sincronizar-es-copiar-con-detección-de-conflictos (AD-12, `mcc sync resolve`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-9--dos-máquinas-de-estados-y-la-aprobación-va-ligada-a-una-huella (AD-9) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-14--publicar-en-dos-fases-y-sin-reintentar-la-segunda-adopted (AD-14)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sincronización-e06
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (`attempts[]` y `post_id`)
- decisions — docs/decisions.md, «Historia 2.5», «Historia 2.7» y «Historia 4.3»

## Notes

- Risk: alto, porque elegir mal puede volver a publicar un vídeo o recuperar un permiso retirado. Comprobación adicional: la PR
  incluye la salida de `resolve` en los tres casos que se rechazan.
- Tamaño: unas 700 líneas con tests. Orden de construcción: primero dejar aparte los vídeos en conflicto, después `resolve` y por
  último los rechazos. Si no se revisa en 15 minutos, la PO la divide antes de `resolve`.
- Con esta historia deja de valer E06-REQ-03.11 de la historia 3 (con un conflicto no se copiaba nada): lo sustituye E06-REQ-04.2, y
  su test cambia con ella.
- No hace falta guardar la marca de conflicto. Mientras nadie elija, la base no cambia y cada consulta vuelve a encontrarlo.
  Tampoco se crean copias dentro del proyecto: cada versión sigue en su lado, con su nombre.
- La versión de la nube se baja a `MCC_SCRATCH_DIR/sync/` para poder abrirla. En `project.yaml` y `video.json` el plan añade qué campos
  cambian.
- `data.plan.plan_id` sale de la ruta y de las dos huellas. `--execute` lo exige con `--plan`: así se elige sobre lo que se vio, como
  con `--render` al aprobar un vídeo.
- Un envío consta si la publicación tiene `post_id`, está en `publishing`, `published` o `measured`, o tiene un intento con
  `commit_started_at`. También cuenta `legacy.publication` con `published` o `sent_unknown`. Se leen como datos del contrato, sin
  importar `mcc.publishing`, que está en una capa superior. La salida es `mcc publish reconcile`.
- Permitir más es tener una autorización vigente que la otra no tiene, un tope nuevo o mayor, o estar `active` cuando la otra está en
  pausa o archivada. La misma exigencia vale en `account.yaml` para `publishing.enabled`, `runner` y los límites.
- Un registro solo diverge si dos máquinas comparten identificador o alguien lo editó. Lo arregla una persona, juntando las líneas en
  el lado local hasta que continúe al de la nube; después, `push` funciona.
- Dos cambios en archivos distintos del mismo vídeo no son un conflicto. No hay peligro: la revisión de fotogramas, el control de
  calidad y la aprobación van ligados a huellas y dejan de valer solos.
- Assumption: un conflicto deja aparte su vídeo entero, y no solo el archivo como dice AD-12. Así no viaja un `video.json` sin su
  render. El arquitecto lo confirma.
- Assumption: `resolve` admite una carpeta de vídeo además de un archivo. Reemplazar un render conserva el anterior en
  `_versions/`, y es la única excepción a «una versión nunca se sobrescribe» (AD-18). El arquitecto la confirma.
- Assumption: `--source` es la referencia al mensaje de Miguel. Es un control de auditoría, no una barrera técnica, igual que en
  la historia 2.5.
- Códigos nuevos: `RESOLVE_REFUSED` (5). Se reutilizan `SYNC_CONFLICT` y `REVISION_CONFLICT` (5) y `AUTHORIZATION_REQUIRED` (6).
  Evento nuevo: `sync.conflict_resolved`.
- Ficheros que cambia: `src/mcc/storage/`, la fachada de `src/mcc/workspace/`, el cableado de `cli`,
  `schemas/error-codes.json` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
