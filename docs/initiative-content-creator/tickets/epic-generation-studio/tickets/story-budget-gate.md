---
id: 3
type: story
title: "Nada de pago sale sin caber en un tope"
parent: epic-generation-studio
covers: ["E04-REQ-03"]
okrs: ["OKR-1"]
invariants: ["INV-2", "INV-5", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

after: [2, "2.5"]
refined: true
hitl: false
risk: high
---

# Nada de pago sale sin caber en un tope

## Description

Miguel fijó un tope de gasto y el proyecto ya lo guarda (`spending_limit`), pero todavía nada lo hace cumplir. Esta historia
pone la puerta: ninguna llamada de pago sale sin una concesión, y la concesión solo existe si el gasto cabe.

- **Estimar y conceder.** Antes de llamar se calcula el coste, se reserva y se obtiene una concesión de un solo uso.
- **Contar.** Cada reserva y cada cierre quedan en el libro de gasto del proyecto. `mcc budget status` enseña el saldo.
- **Ampliar una vez.** Si no cabe, la orden devuelve un presupuesto con número. `mcc budget approve` lo autoriza con el origen
  de la decisión de Miguel.
- **Llamar sin ver la clave.** El adaptador de ElevenLabs recibe la credencial por su nombre, o nada si la pone el proxy.

Nacen los módulos `mcc.integrations` y `mcc.voice`. La orden `mcc voice take` llega en la historia 4.

## Requirements

- **E04-REQ-03 — Gasto previo:** CUANDO se pide una voz, `mcc` debe calcular los créditos estimados antes de la primera
  llamada.
- **E04-REQ-03.1 — Saldo:** CUANDO se ejecuta `mcc budget status --project <p>`, `mcc` debe mostrar por servicio y unidad el
  tope, lo gastado, lo reservado y lo que queda, del día y del mes.
- **E04-REQ-03.2 — Cierre con el coste real:** CUANDO el proveedor responde con su coste, `mcc` debe cerrar la reserva con esa
  cifra.
- **E04-REQ-03.3 — Coste desconocido:** SI la respuesta no trae el coste o no llega respuesta, ENTONCES `mcc` debe contar como
  gastada la cantidad reservada.
- **E04-REQ-03.4 — Sin cargo:** SI consta que el proveedor no recibió o rechazó la petición, ENTONCES `mcc` debe liberar la
  reserva.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente, ENTONCES `mcc`
  debe rechazarla antes de contactar con el proveedor.
- **INV-5.2 — Rechazo útil:** SI el gasto no cabe, ENTONCES `mcc` debe salir con código 6, `BUDGET_REQUIRED` y un `quote_id`.
- **INV-5.3 — Concesión obligatoria:** El adaptador de pago debe exigir una concesión del mismo proyecto, servicio y
  cantidad.
- **INV-5.4 — Un solo uso:** SI se presenta una concesión ya usada, ENTONCES `mcc` debe rechazarla sin llamar.
- **INV-5.5 — Aprobación puntual:** CUANDO se ejecuta `mcc budget approve <quote_id> --project <p> --source <origen>`, `mcc`
  debe permitir una sola operación de ese presupuesto durante 24 horas.
- **INV-5.6 — Dos órdenes a la vez:** SI dos órdenes de la misma máquina piden un gasto que solo cabe una vez, ENTONCES `mcc`
  debe conceder solo una.
- **INV-5.7 — Libro ilegible:** SI una línea del libro de gasto no se puede leer, ENTONCES `mcc` debe denegar el gasto y
  nombrar el archivo.
- **INV-5.8 — Proyecto parado:** MIENTRAS el proyecto está en pausa o archivado, o existe `PAUSE`, `mcc` debe denegar el
  gasto, también con una aprobación puntual.
- **INV-2.4 — Credencial por su nombre:** `mcc` debe registrar solo el nombre de la credencial, nunca su valor.
- **INV-2.5 — Clave del proxy:** DONDE `MCC_CREDENTIALS_MODE` es `proxy` y no hay otra credencial, el adaptador debe enviar la
  petición sin cabecera de autenticación.
- **INV-2.6 — Sin credencial:** SI el modo es `keychain` y la credencial no existe, ENTONCES `mcc` debe salir con código 3
  antes de reservar.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-5` — Gasto con presupuesto
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: los topes de `project.yaml` y la orden `project set-budget`. Aquí solo se leen.
- Reglas de seguridad: ningún test llama a la red; usan un servidor HTTP falso local. No se toca `/mnt/project-files/`. Los
  errores del proveedor se muestran recortados y sin cabeceras.
- Fuera de alcance: guion, caché y tomas (historia 4); revisión de voz (historia 5); registro general de integraciones y su
  `integration.yaml` (E09).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-03 | Pedir la voz de 100 caracteres | Estimación hecha antes de que el servidor falso reciba nada | Test de integración |
| E04-REQ-03.1 | Tope 1.000 y 15.000; 300 gastados y 100 reservados | Quedan 600 hoy y 14.600 este mes | Test de CLI |
| E04-REQ-03.2 | Reserva de 100 y `character-cost: 52` | 52 gastados y nada reservado | Test de integración |
| E04-REQ-03.3 | Respuesta sin cabecera, 500 y tiempo agotado | 100 gastados en los tres | Test por caso |
| E04-REQ-03.4 | 401, 429 y conexión rechazada | Nada gastado | Test por caso |
| INV-5, 5.2 | Tope diario agotado; tope mensual agotado; sin tope | Código 6 con `quote_id`; 0 peticiones en el servidor falso | Test de integración |
| INV-5.3, 5.4 | Concesión de otro proyecto, por menos cantidad y repetida | Rechazo; 0 peticiones | Test unitario por caso |
| INV-5.5 | Aprobar y pedir dos veces; pedir a las 25 horas | Pasa solo la primera; caducada | Test de CLI con reloj fijo |
| INV-5.6 | Dos procesos y saldo para uno | Una concesión y un código 6 | Test con dos procesos |
| INV-5.7 | Línea cortada en el libro | Rechazo con la ruta; libro sin cambios | Test de integración |
| INV-5.8 | Pausa, archivo y `PAUSE`, con aprobación puntual | Rechazo en los tres | Test por caso |
| INV-2.4, 2.5 | Modo `proxy` y modo `keychain` con una clave de prueba | Sin cabecera; con cabecera; la clave no sale en stdout, stderr ni almacén | Test que busca el valor |
| INV-2.6 | `keychain` sin credencial | Código 3; ninguna reserva | Test de CLI |
| INV-13 | Gasto en el proyecto A | Proyecto B con las mismas huellas | Test de integración |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Con el tope diario agotado, pedir una voz sale con código 6 y el servidor falso no recibe ninguna petición.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (errores HTTP y registros)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#vídeo-generado-e04 (gasto) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sobre-de-la-cli-e01 (`BUDGET_REQUIRED`)
- decisions — docs/decisions.md, «Historia 2.5» (topes que fallan en cerrado) y SP-14

## Notes

- Risk: alto, porque un fallo aquí gasta dinero. Comprobación adicional: la PR incluye el libro de gasto de una petición
  aceptada, una rechazada y una con la respuesta perdida.
- Tamaño: es la historia más grande de la épica, por encima de 700 líneas con sus tests. Se construye en este orden, y
  cada paso deja `make check` en verde. Si el diff total no se revisa en 15 minutos, la PO la divide por estos pasos antes
  de empezar:
  1. En `workspace`, la forma de añadir líneas a un proyecto con su turno, expuesta en `mcc.workspace.api`.
  2. `mcc.integrations`: estimación, concesión, libro de gasto y `mcc budget status` y `approve`.
  3. Credenciales: variable `MCC_SECRET_<REF>`, llavero y modo proxy.
  4. `mcc.voice`: puerto `SpeechSynthesizer` y adaptador de ElevenLabs con httpx, con su test de contrato.
- Assumption: hasta medir otra cosa, un carácter se estima como un crédito. SP-14 da la cifra; se estima por exceso.
- Assumption: el día y el mes del gasto son los de Europe/Madrid, como la fecha de los vídeos.
- Assumption: el presupuesto con número y su aprobación se guardan en el mismo libro, con dos valores nuevos de `kind`:
  `quoted` y `approved`. El arquitecto los confirma en contracts-outline.md.
- Assumption: la credencial se llama `ELEVENLABS`, según la convención de la historia 2.5. No se guarda en `project.yaml`.
- Assumption: códigos nuevos: `BUDGET_REQUIRED` (6), `CREDENTIAL_MISSING` (3), `AUTH_REJECTED` (8), `PROVIDER_UNAVAILABLE`
  (8) y `QUOTE_NOT_FOUND` (4).
- Límite conocido: el gasto de la rutina antigua no pasa por este libro. Mientras convivan, antes de una llamada real se
  mira el gasto anotado en `RUTINA.md`; el tope de Miguel es la suma de los dos.
- Límite conocido, pendiente de que Miguel lo acepte: mientras dos máquinas no sincronicen, cada una
  dispone del tope entero (docs/decisions.md, «Historia 4.3»).
- Una llamada de pago ya enviada no se repite sola, tampoco con 429 o 5xx.
- Dependencias nuevas: httpx y keyring. Su versión y licencia se comprueban en la PR.
- Ficheros que crea: `src/mcc/integrations/`, `src/mcc/voice/` y `schemas/spend-entry.schema.json`. Cambia
  `src/mcc/workspace/api.py`, el cableado de `cli`, `pyproject.toml` (dependencias, no contratos) y
  `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
