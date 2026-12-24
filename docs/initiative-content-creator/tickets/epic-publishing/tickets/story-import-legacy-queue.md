---
id: 7
type: story
title: "La cola y lo ya publicado entran sin duplicados"
parent: epic-publishing
covers: ["E05-REQ-01"]
okrs: ["OKR-1"]
invariants: ["INV-6", "INV-7", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: [3, "2.9"]
refined: true
hitl: false
risk: high
---

# La cola y lo ya publicado entran sin duplicados

## Description

`mcc migrate legacy` ya trae los vídeos de @gravedad.opcional, pero solo sabe si uno se publicó. Antes del relevo, el
sistema nuevo tiene que conocer cada envío y cada hora pendiente, o podría repetir un vídeo.

- **Qué entra.** Los publicados con su huella, enlace y fecha; la cola pendiente con su texto y su hora; y el vídeo de
  reserva.
- **Lo dudoso sigue dudoso.** Un envío antiguo sin confirmar entra en `publishing`, y nadie lo reenvía.
- **Se repite cada día.** La rutina actual sigue publicando, así que reimportar pone al día lo que cambió.

Desde aquí, el registro `publications/` manda sobre la nota `legacy.publication` de cada vídeo.

## Requirements

- **E05-REQ-01 — Traspaso:** CUANDO se migra la publicación, `mcc` debe importar la cola, los publicados y la
  autorización permanente de @gravedad.opcional.
- **E05-REQ-01.1 — Publicado:** CUANDO se importa un vídeo ya publicado, `mcc migrate legacy` debe crear su publicación
  en `published` con la huella, el identificador, el enlace y la fecha del registro antiguo.
- **E05-REQ-01.2 — Dudoso:** CUANDO el registro antiguo dice `enviado`, `mcc` debe crear la publicación en `publishing`
  con `outcome: unknown`.
- **E05-REQ-01.3 — Pendiente:** CUANDO una entrada de la cola no ha salido, `mcc` debe crear su publicación en
  `scheduled` con el texto y la hora en la zona de la cuenta.
- **E05-REQ-01.4 — Pendiente no válida:** SI a una entrada le falta el texto o el vídeo, incumple un límite o ha
  caducado, ENTONCES `mcc` debe dejarla en `draft` con el motivo.
- **E05-REQ-01.5 — Repetible:** CUANDO se repite la importación sin cambios en el origen, `mcc` debe responder con
  `data.changed: false`.
- **E05-REQ-01.6 — Al día:** CUANDO el sistema antiguo publica algo que `mcc` tenía programado, la importación siguiente
  debe pasarlo a `published`.
- **E05-REQ-01.7 — Sin retroceso:** SI el origen contradice un envío ya anotado como publicado o dudoso, ENTONCES `mcc`
  debe conservar lo anotado y avisar.
- **E05-REQ-01.8 — Respeto a lo nuevo:** SI `mcc` cambió una publicación pendiente después de importarla, ENTONCES la
  importación debe conservarla y nombrarla en el informe.
- **E05-REQ-01.9 — Huella sin vídeo:** SI una línea del registro antiguo no encuentra su vídeo, ENTONCES `mcc` debe
  nombrarla y marcar la importación como no lista para el relevo.
- **E05-REQ-01.10 — Reserva:** CUANDO hay un vídeo `reserva-*.mp4` con su texto, `mcc` debe importarlo con `reserve:
  true` y un borrador de publicación.
- **E05-REQ-01.11 — Solo lectura:** `mcc migrate legacy` nunca debe escribir en la carpeta de origen.
- **INV-6.9 — Permiso retirado:** SI la autorización permanente se retiró en `mcc`, ENTONCES la importación no debe
  concederla de nuevo.
- **INV-7 — Una sola vez:** `mcc` nunca debe enviar de nuevo una publicación ya enviada mientras no conste que la red no
  la publicó.
- **INV-7.7 — El registro manda:** DONDE un vídeo importado tiene su publicación en la cuenta antigua, `mcc` debe
  decidir si ya salió por esa publicación y no por `legacy.publication`.
- **INV-7.8 — Sin registro, prudencia:** SI un vídeo importado no tiene esa publicación, ENTONCES `mcc` debe seguir la
  regla actual y rechazarlo si pudo publicarse.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-7` — Una sola vez
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: ningún archivo de `/mnt/project-files/` ajeno al almacén nuevo, ni las tareas programadas actuales.
  La rutina actual sigue siendo la única que publica.
- Must not change: `enabled: false` en la cuenta importada.
- Fuera de alcance: llamadas a la red, conciliar lo dudoso (historia 4), mediciones (E03), el informe diario (historia
  8) y exportar el registro para la vuelta atrás (historia 10).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-01, 01.1 | Carpeta sintética con dos publicados | Dos `published`; mismas huellas, enlaces y fechas | Test de CLI |
| E05-REQ-01.2 | Línea `enviado` | `publishing` con `unknown`; `tick` no la elige | Test de integración |
| E05-REQ-01.3 | Horas en invierno y en verano | Desfase `+01:00` y `+02:00` | Test de CLI |
| E05-REQ-01.4 | Texto ausente, texto de 2.201 caracteres, retraso de 21 h | `draft` con cada motivo | Test por caso |
| E05-REQ-01.5 | Segunda ejecución | `changed: false`; almacén sin cambios | Test de CLI |
| E05-REQ-01.6 | La cola antigua publica entre dos importaciones | `scheduled` pasa a `published` | Test de integración |
| E05-REQ-01.7 | Una línea publicada desaparece del origen | Se conserva, con aviso | Test de integración |
| E05-REQ-01.8 | Hora cambiada con `mcc` entre dos importaciones | Se conserva y sale en el informe | Test de integración |
| E05-REQ-01.9 | Huella que ningún vídeo tiene | Nombrada; `data.ready: false` | Test de CLI |
| E05-REQ-01.10 | Reserva con texto y sin él | Reserva con borrador; aviso | Test de CLI |
| E05-REQ-01.11 | Origen de solo lectura | Termina bien; mismas huellas | Test de integración |
| INV-6, INV-6.9 | Autorización retirada y nueva importación | Sigue retirada | Test de CLI |
| INV-7, INV-7.7 | Publicado antiguo programado de nuevo | Código 5, `ALREADY_PUBLISHED` | Test de CLI |
| INV-7.8 | Vídeo con `legacy.publication: published` y sin publicación | Rechazado | Test de fachada |
| INV-13 | Otro proyecto en el almacén | Sus huellas no cambian | Test que compara huellas |
| INV-11 | La orden ampliada | Sobre válido y código de salida | Test de CLI común |

Verify: Todas las huellas del registro antiguo están en `mcc`, y reimportar da `changed: false`.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#migración-sin-parar-la-publicación (fases 1 y 3)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-28--absorber-primero-mejorar-después-adopted (AD-28)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (cola, registro de publicados y textos)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`migrate legacy`, `legacy` y sus avisos)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05
- decisions — docs/decisions.md, historia 2.9 («Obligatorio para E05»)

## Notes

- Risk: alto, porque una huella que falte es un vídeo que puede salir dos veces. Comprobación adicional: ejecutar antes
  con `--dry-run` sobre la carpeta real y poner en la PR los recuentos, sin textos, identificadores ni enlaces.
- El encargo permanente ya lo importa la historia 2.9 con su origen. Aquí solo se comprueba que sigue vigente y no se
  repite.
- Se amplía la misma orden, sin crear otra: repetir `mcc migrate legacy` antes del relevo basta para ponerlo todo al
  día.
- Assumption: un publicado sin entrada en la cola no dice qué texto llevó. Entra con `caption: null`, que el esquema
  solo admite en publicaciones importadas ya enviadas.
- Assumption: un publicado sin línea en el registro, porque Miguel lo subió a mano, entra con el enlace de su ficha. Su
  huella es la del MP4 local, si lo hay.
- Assumption: si solo consta el día de publicación, se guarda a las 00:00 de la cuenta y se marca que la hora no se
  conoce.
- Assumption: una hora repetida por el cambio de octubre se lee como la primera de las dos.
- Assumption: la reserva no tiene ficha. Su nombre sale del archivo y su fecha, de la última modificación; al repetir se
  la reconoce por su ruta de origen. Queda aprobada con `standing`, porque la rutina ya la publica con el encargo de
  Miguel.
- Assumption: la regla de INV-7.7 se aplica solo en la cuenta de la que vino el vídeo. En otra cuenta decide el registro
  de esa cuenta y la confirmación de archivo repetido (historia 3).
- Los textos de publicación entran en el almacén, nunca en el repositorio. Los tests usan una carpeta sintética.
- Ficheros que cambia: `src/mcc/migration/`, la fachada de `src/mcc/publishing/` para importar, y la regla de lo ya
  publicado en `src/mcc/workspace/`.
- Definición de hecho: `make check` y `gate` en verde, y recuentos de la importación real en la PR.
