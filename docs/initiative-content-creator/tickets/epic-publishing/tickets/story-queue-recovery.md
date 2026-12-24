---
id: 5
type: story
title: "La cola se recupera sola de retrasos, huecos y claves caducadas"
parent: epic-publishing
covers: ["E05-REQ-09", "E05-REQ-10", "E05-REQ-12"]
okrs: ["OKR-1"]
invariants: ["INV-6", "INV-7", "INV-8", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [4]
refined: true
hitl: false
risk: medium
---

# La cola se recupera sola de retrasos, huecos y claves caducadas

## Description

La cola funciona sin nadie delante, así que debe saber qué hacer cuando algo se tuerce. Esta historia cubre los tres
casos que hoy resuelve el agente leyendo `RUTINA.md`.

- **Retraso.** Una publicación vieja no sale sola a deshora: vuelve a `draft` y pide otra hora.
- **Hueco vacío.** Si llega la hora de reserva y ese día no hay nada, sale el vídeo de reserva que Miguel ya autorizó.
- **Clave rechazada.** La cuenta se detiene y el mensaje dice cómo renovarla. Las demás siguen.

## Requirements

- **E05-REQ-09 — Publicación caducada:** SI una publicación lleva más de 20 horas de retraso, ENTONCES `mcc` debe
  retirarla de la cola y pedir una hora nueva.
- **E05-REQ-09.1 — Límite de la cuenta:** DONDE la cuenta define `stale_after_h`, `mcc` debe usar ese valor en lugar de
  20.
- **E05-REQ-09.2 — Seguir con la siguiente:** CUANDO retira una publicación caducada, `mcc` debe continuar en la misma
  ejecución con la siguiente vencida.
- **E05-REQ-09.3 — Aviso:** CUANDO retira una publicación, `mcc` debe anotar un evento con el motivo y avisar en
  `warnings`.
- **E05-REQ-10 — Reserva:** DONDE el proyecto tiene un vídeo de reserva autorizado, `mcc` debe usarlo cuando el hueco
  del día no tiene publicación.
- **E05-REQ-10.1 — Cuándo:** CUANDO pasa `reserve_after` en la zona de la cuenta y ese día no hay publicación enviada,
  dudosa ni pendiente, `mcc queue tick` debe elegir la reserva.
- **E05-REQ-10.2 — Reserva lista:** SI la reserva no tiene un borrador válido para esa cuenta o no está autorizada,
  ENTONCES `mcc` no debe enviarla y decir qué le falta.
- **E05-REQ-10.3 — Un solo uso:** CUANDO la reserva sale, `mcc` debe dejar de contarla como reserva y avisar de que hay
  que reponerla.
- **E05-REQ-10.4 — Marcar y activar:** CUANDO se pide, `mcc` debe marcar un vídeo como reserva y fijar la hora de
  reserva de una cuenta.
- **E05-REQ-12 — Credencial no válida:** SI la red rechaza la credencial, ENTONCES `mcc` debe detener los envíos de esa
  cuenta e indicar cómo renovarla.
- **E05-REQ-12.1 — Qué cuenta como rechazo:** SI la red responde 401, un 403 de la cuenta o el error 190 de Meta,
  ENTONCES `mcc` debe guardar `credential_status: invalid` y salir con código 8 y `AUTH_REJECTED`.
- **E05-REQ-12.2 — Permiso concreto:** SI la red niega solo un permiso opcional, como las estadísticas, ENTONCES `mcc`
  debe conservar el estado de la credencial.
- **E05-REQ-12.3 — Aplicación bloqueada:** SI Meta responde con el subcódigo 5258005, ENTONCES `mcc` debe detener la
  cuenta y explicar que Miguel debe revisar su aplicación, sin proponer otra clave ni otra aplicación.
- **E05-REQ-12.4 — Cuenta detenida:** MIENTRAS la credencial no es válida, `mcc queue tick` debe terminar antes de usar
  la red.
- **E05-REQ-12.5 — Volver a activar:** CUANDO `mcc doctor --online --account <id> --execute` comprueba la credencial con
  éxito, `mcc` debe guardar `credential_status: valid`.
- **INV-6.8 — La reserva también pide permiso:** SI ninguna autorización vigente cubre la reserva en esa cuenta,
  ENTONCES `mcc` debe rechazar su envío.
- **INV-7.6 — Dudosa no es hueco:** MIENTRAS haya un envío dudoso ese día, `mcc` no debe usar la reserva.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-7` — Una sola vez
- `INV-8` — Pausa inmediata
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el camino de envío de la historia 4. La reserva pasa por las mismas comprobaciones que cualquier
  otra.
- Must not change: `publishing.enabled`. Una credencial válida de nuevo no enciende una cuenta apagada.
- Fuera de alcance: crear o elegir el vídeo de reserva (E04 y la rutina); traer la reserva antigua (historia 7); renovar
  la clave, que solo puede hacer Miguel.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-09 | Retraso de 20 h justas y de 20 h y 1 min | Sale; vuelve a `draft` sin hora | Test con reloj fijo |
| E05-REQ-09.1 | `stale_after_h: 6` y vacío | 6 h; 20 h | Test con reloj fijo |
| E05-REQ-09.2, 09.3 | Una caducada y una vencida | Sale la segunda; evento y aviso de la primera | Test con servidor falso |
| E05-REQ-09 | Cambio de hora de marzo y de octubre | El retraso cuenta horas reales | Test con reloj fijo |
| E05-REQ-10, 10.1 | Un minuto antes y después de `reserve_after`, con y sin publicación ese día | Solo sale después y con el día vacío | Test con reloj fijo |
| E05-REQ-10.2, INV-6.8 | Reserva sin borrador; con autorización retirada | No envía y nombra lo que falta | Test por caso |
| E05-REQ-10.3 | Dos días seguidos con hueco | Sale una vez; el segundo día, aviso | Test con servidor falso |
| E05-REQ-10.4 | Marcar, desmarcar y fijar la hora, y repetir | Cambios con evento; `changed: false` al repetir | Test de CLI |
| E05-REQ-12, 12.1 | 401, 403 y error 190, en la subida y al publicar | `invalid`, código 8 y pasos para renovar | Test por caso |
| E05-REQ-12.2 | Permiso de estadísticas denegado | La credencial no cambia | Test con servidor falso |
| E05-REQ-12.3 | Subcódigo 5258005 | Cuenta detenida; mensaje propio | Test con servidor falso |
| E05-REQ-12.4 | `tick` siguiente en esa cuenta y en otra | 0 peticiones; la otra publica | Test con servidor falso |
| E05-REQ-12.5 | Comprobación con éxito, con fallo y sin `--execute` | `valid`; `invalid`; plan sin red | Test de CLI |
| INV-7.6 | Envío dudoso y hora de reserva pasada | No sale nada | Test con servidor falso |
| INV-8 | Proyecto en pausa con la reserva lista | No sale nada | Test con servidor falso |
| INV-13 | Reserva lista en el proyecto A | El proyecto B conserva sus huellas | Test que compara huellas |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Un 401 simulado marca la cuenta como no válida y explica cómo renovarla; la otra cuenta sigue publicando.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-15--cola-sin-demonio (AD-15) (caducidad y límites)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10) (credencial rechazada)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#publicación-y-medición-e05 (reserva y credencial rechazada)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`stale_after_h`, `reserve_after`, `credential_status` y `reserve`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana (renovar claves)

## Notes

- Assumption: faltan órdenes para tres datos que ya existen en los manifiestos. Se proponen `mcc video set-reserve
  <video_id> [--off]` y `mcc account set-limits <account_id>`, con `--max-per-day`, `--stale-after-h` y
  `--reserve-after`. El arquitecto las confirma en contracts-outline.md. Ninguna concede permiso para publicar.
- Assumption: `reserve_after` vacío desactiva la reserva, como dice el contrato. Hoy la rutina la usa sobre las 20:48.
- Assumption: con varias reservas listas sale la más antigua.
- Assumption: retirar lo caducado solo escribe con `--execute` y en la máquina ejecutora. Sin él, el plan lo anuncia.
- Assumption: la aplicación bloqueada también guarda `credential_status: invalid`, porque el efecto es el mismo; el
  motivo queda en el evento.
- Assumption: `doctor --online` hace una sola lectura por cuenta y pide `--execute`, como toda llamada real de esta
  épica.
- Una credencial compartida por dos cuentas detiene cada cuenta cuando esta recibe su propio rechazo.
- El texto para renovar la clave nombra `credential_ref` y el panel de la red, nunca un valor.
- Si el diff pasa de unas 700 líneas, se entrega en este orden: (a) credencial y `doctor --online`; (b) caducidad; (c)
  reserva y sus órdenes.
- Ficheros que cambia: `src/mcc/publishing/`, órdenes de cuenta y vídeo en `src/mcc/workspace/`, `doctor` en
  `src/mcc/cli/` y `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
