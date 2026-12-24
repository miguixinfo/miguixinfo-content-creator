---
id: 4
type: story
title: "La cola publica una vez, aunque se corte la conexión"
parent: epic-publishing
covers: ["E05-REQ-04", "E05-REQ-07", "E05-REQ-08"]
okrs: ["OKR-1", "OKR-2"]
invariants: ["INV-2", "INV-6", "INV-7", "INV-8", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 3, "4.3"]
refined: true
hitl: false
risk: high
---

# La cola publica una vez, aunque se corte la conexión

## Description

Publicar dos veces el mismo vídeo es el fallo que más daño hace a una cuenta, y el corte de red es la forma más fácil de
provocarlo. Esta historia envía de verdad por primera vez y está construida alrededor de ese caso.

- **Un paso cada vez.** `mcc queue tick --account <id> --execute` publica como mucho una publicación vencida y termina.
  Sin `--execute` enseña qué haría, sin red y sin escribir. `mcc queue list` enseña la cola.
- **Dos fases.** Subir se puede repetir. La orden de publicar se da una sola vez.
- **Ante la duda, parar.** Si la red no contesta, la publicación queda en `publishing` y solo `mcc publish reconcile` la
  cierra, mirando la cuenta.

La cuenta real sigue apagada: aquí todo se prueba con un servidor falso.

## Requirements

- **E05-REQ-04 (OKR-1, OKR-2) — Un envío por ejecución:** CUANDO se ejecuta la cola, `mcc` debe enviar como máximo una
  publicación vencida por cuenta.
- **E05-REQ-04.1 — Ensayo por defecto:** SI falta `--execute`, ENTONCES `mcc queue tick` debe devolver en `data.plan` la
  publicación elegida y sus impedimentos, sin usar la red ni escribir.
- **E05-REQ-04.2 — Orden:** CUANDO hay varias publicaciones vencidas, `mcc` debe elegir la de hora más antigua.
- **E05-REQ-04.3 — Nada que hacer:** CUANDO no hay ninguna vencida, `mcc` debe salir con código 0 y `data.changed:
  false`.
- **E05-REQ-04.4 — Límite diario:** SI la cuenta ya alcanzó `max_per_day` en su día local, contando los envíos dudosos,
  ENTONCES `mcc` no debe enviar.
- **E05-REQ-04.5 — Ejecutor:** SI `MCC_HOST_ROLE` no coincide con `publishing.runner`, ENTONCES `mcc queue tick
  --execute` debe salir con código 5 y `NOT_THE_RUNNER`.
- **E05-REQ-04.6 — Cuenta apagada:** SI la cuenta tiene `publishing.enabled: false`, ENTONCES `mcc queue tick --execute`
  debe terminar antes de usar la red.
- **E05-REQ-07 — Resultado dudoso:** SI la red no confirma el envío, ENTONCES `mcc` debe mantener la publicación en
  `publishing` hasta comprobar la cuenta.
- **E05-REQ-07.1 — Respuesta perdida:** SI la orden de publicar acaba en corte, tiempo agotado, 5xx o error transitorio,
  ENTONCES `mcc` debe anotar `outcome: unknown` y salir con código 9.
- **E05-REQ-07.2 — Conciliar:** CUANDO `mcc publish reconcile --execute` encuentra la publicación en la cuenta, `mcc`
  debe pasarla a `published` con su identificador y enlace.
- **E05-REQ-07.3 — No aparece:** SI `reconcile` no la encuentra, ENTONCES `mcc` debe dejarla en `publishing` hasta que
  una persona confirme con `--not-published --source` que no salió.
- **E05-REQ-07.4 — Proceso muerto:** SI un intento lleva más de 60 minutos abierto, ENTONCES `mcc` debe pasarlo a
  `failed` cuando no consta la orden de publicar, y a `outcome: unknown` cuando consta.
- **E05-REQ-07.5 — Intento en curso:** SI hay un intento con menos de 60 minutos, ENTONCES otro `tick` debe salir con
  código 5 sin tocarlo.
- **E05-REQ-08 — Reintento de subida:** SI falla la subida antes de la orden de publicar, ENTONCES `mcc` debe repetirla
  hasta un máximo de 5 intentos.
- **E05-REQ-08.1 — Sin insistir:** SI la red responde 401, 403 o que la aplicación está bloqueada, ENTONCES `mcc` debe
  parar en el primer intento.
- **E05-REQ-08.2 — Subida agotada:** SI falla el quinto intento, ENTONCES `mcc` debe pasar la publicación a `failed` sin
  dar la orden de publicar.
- **E05-REQ-08.3 — Ensayo de subida:** CUANDO se ejecuta `mcc publish preflight --upload --execute`, `mcc` debe subir el
  archivo sin publicarlo, también con la cuenta apagada.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-2.3 — Clave inyectada:** DONDE la credencial la pone el proxy, `mcc` debe enviar la petición sin cabecera de
  autenticación.
- **INV-6.7 — Permiso al enviar:** CUANDO acaba la subida, `mcc` debe volver a preguntar por el permiso, conciliado con
  el historial, antes de la orden de publicar.
- **INV-7 — Una sola vez:** `mcc` nunca debe enviar de nuevo una publicación ya enviada mientras no conste que la red no
  la publicó.
- **INV-7.2 — Los bytes comprobados:** CUANDO prepara un envío, `mcc` debe subir una copia local cuya huella ha
  calculado y coincide con la aprobada, sin volver a abrir la ruta del almacén.
- **INV-7.3 — Intento propio:** CUANDO han pasado al menos 360 s desde que escribió su intento, `mcc` debe releer la
  publicación y abandonar si el intento ya no es el suyo.
- **INV-7.4 — Mirar antes:** SI la publicación ya aparece entre las últimas de la cuenta, o no se pueden consultar,
  ENTONCES `mcc` no debe dar la orden de publicar.
- **INV-7.5 — Una sola orden:** `mcc` debe guardar `commit_started_at` antes de la orden de publicar y hacer esa
  petición una única vez.
- **INV-8 — Pausa inmediata:** MIENTRAS un proyecto está en pausa, `mcc` debe rechazar todos sus envíos.
- **INV-8.2 — Pausa al enviar:** SI el almacén o el proyecto se ponen en pausa durante la subida, ENTONCES `mcc` debe
  comprobarlo justo antes de la orden de publicar y no darla.
- **INV-13.5 — Cuenta compartida:** DONDE una cuenta sirve a varios proyectos, `mcc` debe contar los envíos de todos y
  escribir solo en el de la publicación elegida.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-6` — Publicar con autorización
- `INV-7` — Una sola vez
- `INV-8` — Pausa inmediata
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: `publishing.enabled` de ninguna cuenta real, ni la rutina actual, que sigue siendo la única que
  publica.
- Must not change: ningún test usa la red. Las direcciones del servidor falso se pasan al construir el adaptador; no hay
  variable de entorno que las cambie.
- Fuera de alcance: caducidad, reserva y marcar la credencial (historia 5); métricas (historia 6); YouTube (historia 9);
  activar una cuenta (historia 10).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-04, 04.2 | Tres vencidas y dos `tick` con límite 2 | Una por ejecución, la más antigua primero | Test con servidor falso |
| E05-REQ-04.1 | `tick` sin `--execute` | Plan completo; 0 peticiones y almacén sin cambios | Test que cuenta peticiones |
| E05-REQ-04.3 | Cola vacía | Código 0, `changed: false` | Test de CLI |
| E05-REQ-04.4 | Una publicada o dudosa hoy, con límite 1; 23:59 y 00:01 locales | No envía; al día siguiente, sí | Test con reloj fijo |
| E05-REQ-04.5, 04.6 | Máquina `local`; cuenta apagada | Código 5; código 6; 0 peticiones | Test de CLI |
| E05-REQ-07, 07.1, INV-7 | Corte, tiempo agotado y 500 tras la orden de publicar | `publishing`, `unknown`, código 9; otro `tick` no la envía | Test por caso |
| E05-REQ-07.2, 07.3 | La cuenta la tiene; no la tiene; confirmación con origen | `published`; sigue `publishing`; `failed` | Test con servidor falso |
| E05-REQ-07.4, 07.5 | Proceso matado antes y después de `commit_started_at`, a los 59 y 61 minutos | Código 5; `failed` o `unknown` | Test que mata el proceso |
| E05-REQ-08, 08.2 | Fallan 4 subidas y fallan 5 | Publica; `failed` con 0 órdenes de publicar | Test con servidor falso |
| E05-REQ-08.1 | 401, 403 y subcódigo 5258005 al subir | Una sola petición de subida, código 8 | Test por caso |
| E05-REQ-08.3 | Ensayo de subida con la cuenta apagada | Subida hecha, 0 órdenes de publicar, sigue en su estado | Test con servidor falso |
| INV-2, INV-2.3 | Modo proxy y modo con clave de prueba | Sin cabecera; la clave no sale en salida, registros ni almacén | Test que busca la cadena |
| INV-6, INV-6.7 | Autorización retirada durante la subida, en el manifiesto y solo en el historial | 0 órdenes de publicar, código 6 | Test por caso |
| INV-7.2 | Archivo del almacén sustituido después de comprobarlo | El servidor recibe los bytes aprobados | Test que compara huellas |
| INV-7.3 | Otra máquina reescribe el intento durante la espera | Abandona sin publicar ni tocar el intento ajeno | Test con reloj falso |
| INV-7.4 | Mismo texto ya publicado; consulta caída | 0 órdenes de publicar en los dos casos | Test con servidor falso |
| INV-7.5 | Escritura de `commit_started_at` fallida | 0 órdenes de publicar | Test de integración |
| INV-8, INV-8.2 | `PAUSE` y proyecto en pausa, antes de empezar y durante la subida | 0 órdenes de publicar | Test por caso |
| INV-13.5 | Cuenta en dos proyectos | El límite cuenta los dos; solo cambia uno | Test que compara huellas |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Con el servidor falso, cortar la respuesta tras la orden de publicar deja `publishing`; ejecutar la cola otra vez no envía nada.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-13--un-solo-ejecutor-por-cuenta (AD-13) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-14--publicar-en-dos-fases-y-sin-reintentar-la-segunda-adopted (AD-14)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-15--cola-sin-demonio (AD-15) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#publicación-y-medición-e05 (secuencia y tabla del puerto)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados (publicación e intento de 60 minutos)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (`attempts[]` y puerto) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#códigos-de-salida-e01 (8 y 9)
- decisions — docs/decisions.md, historia 2.7 (bytes verificados), «Para E05» y SP-13 (espera de 360 s)

## Notes

- Risk: alto, porque un error aquí publica dos veces o algo que Miguel no aprobó. Comprobación adicional: la PR incluye
  el registro de peticiones del servidor falso en el corte tras la orden de publicar.
- Si el diff pasa de unas 700 líneas, se entrega en este orden, con `main` siempre en verde: (a) `queue list` y `queue
  tick` sin `--execute`, con selección, límites e impedimentos; (b) adaptador de Instagram, servidor falso y `preflight
  --upload`; (c) `queue tick --execute` con los intentos y las comprobaciones previas a publicar; (d) `publish
  reconcile` y los intentos abandonados. Hasta (d) no se da por hecha.
- Orden de las comprobaciones finales: espera y relectura del intento, consulta a la cuenta, permiso, guardar
  `commit_started_at`, pausa, orden de publicar. Si la pausa llega en ese último momento, el intento queda `rejected`,
  porque consta que no salió, y la publicación pasa a `failed`.
- Assumption: la espera de 360 s es provisional, porque SP-13 no midió dos máquinas. Es una constante con nombre y la
  subida cuenta dentro de ella. Con la subida, `tick` puede pasar de 10 minutos: quien lo llame debe darle ese tiempo.
- Assumption: solo consta que la red rechazó la orden de publicar con un 4xx cuyo error no es transitorio. Lo demás es
  dudoso.
- Assumption: si la publicación ya aparece en la cuenta (INV-7.4), el intento queda `unknown` y lo cierra `reconcile`.
  Pudo subirla Miguel a mano. Si la consulta falla, pasa a `failed`.
- Assumption: `reconcile` busca por el estado del contenedor, el identificador y el texto exacto. El estado `PUBLISHED`
  del contenedor se comprueba en la documentación de Meta antes de usarlo.
- Assumption: si la elegida está bloqueada por algo suyo, como un render nuevo, `tick` sale con código 5 y no salta a la
  siguiente. Deja de estorbar cuando caduca (historia 5) o se retira.
- Assumption: `max_per_day` vacío vale 1 y `NOT_THE_RUNNER` no impide el ensayo sin `--execute`.
- Assumption: ninguna llamada real sale sin `--execute`, tampoco las de solo lectura como `reconcile`.
- Decision: 2026-12-24. Cada ensayo de subida gasta llamadas reales y Meta ya bloqueó la aplicación tras unos 15 en dos
  días. Contra la cuenta real solo se hace uno, en la historia 8 y con el sí de Miguel.
- Instagram se alcanza en `graph.facebook.com` y `rupload.facebook.com`, API v25.0, con la versión en un solo sitio. La
  credencial se nombra por `credential_ref`. SP-1 (historia 1) manda sobre cómo se elige la cuenta.
- Ficheros que crea: cola, casos de uso de envío y adaptador de Instagram en `src/mcc/publishing/`, y el servidor falso
  en `tests/support/`. Cambia `schemas/error-codes.json`; `NOT_THE_RUNNER` y los de salida 8 y 9 son nuevos.
- Definición de hecho: `make check` y `gate` en verde.
