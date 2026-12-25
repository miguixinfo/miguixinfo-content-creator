---
id: 4
type: story
title: "El agente ve lo que cuesta algo antes de pedirlo"
parent: epic-integrations
covers: ["E09-REQ-05", "E09-REQ-06", "E09-REQ-08"]
okrs: []
invariants: ["INV-5", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2, "2.5"]
refined: true
hitl: false
risk: high
---

# El agente ve lo que cuesta algo antes de pedirlo

## Description

Generar un vídeo puede tardar minutos y cuesta dinero desde que se pide. Si la sesión se corta a mitad, lo fácil es volver a pedirlo y pagar dos
veces. Esta historia crea el camino único para cualquier operación de pago de una integración.

- **Ver el coste.** Sin `--execute`, `mcc integrations generate` responde cuánto costaría y cuánto queda del presupuesto.
- **Pedir una vez.** Con `--execute` y presupuesto, envía la petición una sola vez y guarda su número en un archivo del proyecto.
- **Seguir.** `mcc integrations resume` pregunta cómo va ese trabajo, sin volver a pagarlo, desde esta sesión o desde otra.
- **Ante la duda, gastado.** Si no se sabe si la petición llegó, el gasto cuenta y nadie la repite.

Se prueba con un servicio inventado. El primer servicio real y la descarga del archivo llegan en la historia 5.

## Requirements

- **E09-REQ-05 — Coste antes de gastar:** CUANDO se pide una operación de pago, `mcc` debe mostrar su coste estimado y
  el saldo del presupuesto.
- **E09-REQ-05.1 — Ensayo por defecto:** SI falta `--execute`, ENTONCES `mcc integrations generate` debe devolver el plan sin usar la red ni escribir.
- **E09-REQ-05.2 — También la voz:** CUANDO `mcc voice take` devuelve su plan, `mcc` debe incluir el saldo de hoy y del mes.
- **E09-REQ-05.3 — Precio viejo:** SI el precio declarado se leyó hace más de 90 días, ENTONCES `mcc` debe añadir el aviso `PRICE_STALE`.
- **E09-REQ-06 — Coste desconocido:** SI el proveedor no permite estimar el coste, ENTONCES `mcc` debe pedir un tope
  confirmado para esa operación.
- **E09-REQ-06.1 — Tope con el sí de Miguel:** SI el coste es desconocido, ENTONCES `mcc` debe exigir la aprobación puntual de ese tope aunque quepa en el
  presupuesto del proyecto.
- **E09-REQ-08 — Fallo con cargo:** SI una operación de pago falla con resultado desconocido, ENTONCES `mcc` debe anotar
  el gasto posible y no repetirla sola.
- **E09-REQ-08.1 — Rastro antes de enviar:** CUANDO va a enviar una petición de pago, `mcc` debe haber escrito antes el trabajo con su reserva.
- **E09-REQ-08.2 — Corte al enviar:** SI un trabajo quedó en `submitting` sin número del proveedor, ENTONCES `mcc` debe tratarlo como `unknown` y salir con
  código 9.
- **E09-REQ-08.3 — Seguir sin pagar:** CUANDO se retoma un trabajo enviado, `mcc` debe consultar su estado sin enviar otra petición de pago.
- **E09-REQ-08.4 — Misma petición:** SI ya hay un trabajo con la misma petición en el proyecto, ENTONCES `mcc` debe devolver ese trabajo sin pagar, salvo
  con `--again`.
- **E09-REQ-08.5 — Dos a la vez:** SI dos órdenes de la misma máquina hacen la misma petición, ENTONCES `mcc` debe enviar una sola.
- **E09-REQ-08.6 — Rechazo sin cargo:** SI consta que el proveedor no recibió o rechazó la petición, ENTONCES `mcc` debe liberar la reserva.
- **E09-REQ-08.7 — Falla después de aceptada:** SI el proveedor da por fallido un trabajo aceptado y no dice su coste, ENTONCES `mcc` debe contar lo
  reservado.
- **E09-REQ-08.8 — Nunca reintentable:** SI una petición pudo cobrarse, ENTONCES el error debe llevar `retryable: false`.
- **E09-REQ-08.9 — Espera acabada:** SI el trabajo no ha terminado al agotarse la espera, ENTONCES `mcc` debe salir con código 0, el estado del trabajo y
  la orden para retomarlo.
- **E09-REQ-08.10 — Pagado sin guardar:** SI el proveedor acepta y no se puede escribir el trabajo, ENTONCES el error debe decir que se ha pagado y dar el
  número del proveedor.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-5.14 — Única salida:** `mcc` debe enviar toda petición de pago de una integración por una función del núcleo que exige la concesión.
- **INV-5.15 — Solo sitios declarados:** SI un adaptador pide un sitio fuera de sus dominios, sin `https`, o el sitio redirige, ENTONCES `mcc` debe
  cortar.
- **INV-2.11 — Petición sin secretos:** SI el texto de una petición tiene forma de credencial, ENTONCES `mcc` debe rechazarla antes de reservar.
- **INV-11.15 — Rastro:** CUANDO cambia el estado de un trabajo, `mcc` debe anotar un evento con la huella de la petición, sin su texto.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-5` — Gasto con presupuesto
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: los topes, `mcc budget approve` ni el formato del libro de gasto.
- Must not change: cómo pide, guarda y cobra `mcc.voice`. Solo se añade el saldo a su plan.
- Reglas de seguridad: ningún test usa la red. Los textos del proveedor no se repiten en mensajes; de un error solo salen el código HTTP y palabras
  conocidas. Ni direcciones firmadas ni cabeceras se guardan o se registran.
- Fuera de alcance: descargar y registrar el archivo, activar una integración y Higgsfield (historia 5); enviar imágenes o vídeos de referencia.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-05, 05.1 | Vídeo de 5 s a 0,10 por segundo, tope diario 2 y 0,50 gastado; sin `--execute` | Estimado 0,50; quedan 1,50 hoy; cabe; 0 peticiones; almacén igual | Test de CLI |
| E09-REQ-05.2 | `voice take` sin `--execute` | `data.plan.budget` con el saldo; lo demás igual | Test de CLI |
| E09-REQ-05.3 | Precio leído hace 89 y 91 días | Sin aviso; con aviso | Test con reloj fijo |
| E09-REQ-06 | Coste `unknown` sin `--max-cost` | Código 6, `COST_CAP_REQUIRED`; 0 peticiones | Test de CLI |
| E09-REQ-06.1 | `--max-cost 1` con tope holgado; se aprueba; se repite | Código 6 con `quote_id`; pasa una vez y reserva 1 | Test de CLI |
| E09-REQ-08 | El servidor recibe la petición y corta | Reserva contada, trabajo `unknown`, código 9; al repetir la orden, 0 peticiones más | Test con servidor falso |
| E09-REQ-08.1, 08.2 | Proceso muerto antes de enviar, y justo después | `prepared`: no se envió nada, la petición se puede hacer; `submitting`: `unknown` y código 9 | Test con proceso cortado |
| E09-REQ-08.3 | Trabajo enviado; otro proceso, y otra máquina, ejecutan `resume` | Solo consultas; una petición de pago en total | Test que cuenta peticiones |
| E09-REQ-08.4 | La misma petición dos veces, y con `--again` | `changed: false` y el mismo trabajo; otro trabajo con otra reserva | Test de CLI |
| E09-REQ-08.5 | Dos procesos a la vez | Una petición de pago | Test con dos procesos |
| E09-REQ-08.6 | Conexión rechazada, 401 y 422 | Reserva liberada; `failed` | Test por caso |
| E09-REQ-08.7 | Aceptada y luego `failed`, sin coste y con coste 0 | Cuenta lo reservado; cuenta 0 | Test por caso |
| E09-REQ-08.8 | Los fallos de las filas anteriores y 429, 500 y 503 | `retryable: true` solo sin conexión o con 429 sin cargo | Test con tabla |
| E09-REQ-08.9 | Trabajo que tarda más que `--wait` | Código 0, `running`, orden de `resume` | Test con reloj falso |
| E09-REQ-08.10 | La escritura falla tras aceptar | Error con el número del proveedor; el gasto cuenta | Test con disco falso |
| INV-5 | Sin tope, tope agotado, pausa y `PAUSE` | Código 6; 0 peticiones | Test por caso |
| INV-5.14 | Llamar a la función de envío sin concesión, con otra y con una usada | Rechazo; 0 peticiones | Test unitario |
| INV-5.15 | Dominio ajeno, `http://`, redirección a otro sitio, respuesta de 6 MB y respuesta que no acaba | Corte en todos; la credencial no llega al otro sitio | Test por caso |
| INV-2.11 | Clave inventada en el texto | Código 3 sin repetirla; ninguna reserva | Test de CLI |
| INV-11, INV-11.15 | Cada orden; un trabajo completo | Sobre válido; eventos con huella y sin texto | Test de CLI común |
| INV-13 | Dos proyectos con trabajos | Solo cambia y solo se lista el indicado | Test que compara huellas |

Verify: Un corte simulado tras enviar la petición deja el gasto anotado y no se repite.

## References

- parent — docs/initiative-content-creator/tickets/epic-integrations/epic-integrations.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-4--lo-que-sale-al-exterior-se-planifica-por-defecto (AD-4)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (errores HTTP)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#vídeo-generado-e04 (libro de gasto) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#códigos-de-salida-e01 (código 9)
- decisions — docs/decisions.md, «Historia 4.3» (qué libera, qué cuenta y el tope por máquina) y SP-13

## Notes

- Risk: alto, porque un fallo aquí paga dos veces. Comprobación adicional: la PR incluye el libro de gasto y el archivo del trabajo de cinco casos:
  aceptado, rechazado, cortado al enviar, retomado y fallido después de aceptado.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Plan con coste y saldo, tope para un coste desconocido, función de envío y saldo en `voice take`.
  2. Trabajo guardado, envío único, consulta, `resume` y `jobs`.
- Órdenes: `mcc integrations generate <id> --project <p> --capability <c> --model <m> --prompt-file <f> [--param clave=valor]… [--max-cost <n>] [--again]
  [--wait <s>] [--execute]`; `mcc integrations resume <job_id> --project <p> [--wait <s>] [--execute]`; `mcc integrations jobs --project <p>`.
- El trabajo vive en `library/generated/<job_id>/job.json`, con `revision` (AD-7): `job_id` (`gen_` y un ULID), integración, operación, modelo,
  huella y texto de la petición, estado, `reservation_id`, número del proveedor, costes, `host_id` y fechas.
- Estados: `prepared` → `submitting` → `submitted` → `succeeded` o `failed`. `submitting` sin respuesta es `unknown`. Se escribe `prepared`, se reserva,
  se escribe `submitting` con la reserva, se usa la concesión y se envía.
- La huella de la petición la forman integración, operación, modelo, texto y parámetros. El `subject_id` del gasto sale de esa huella y no del
  `job_id`: si no, la aprobación de Miguel no valdría para la orden repetida.
- La concesión vive en un proceso. Para cerrar después se añade a `mcc.integrations` el cierre por `reservation_id`, solo desde la máquina que
  reservó. Desde otra máquina el resultado se recoge igual, cuenta lo reservado y sale `SPEND_NOT_SETTLED`: dos cierres dejarían el libro incoherente.
- Puerto `MediaGenerator`: `estimate(request)`, puro y sin red, `submit(request, credential, grant)` y `status(remote_id, credential)`. El adaptador
  arma la petición y entiende la respuesta; conectar, limitar y clasificar el fallo es del núcleo.
- Límites: 10 s para conectar, 60 s por petición, 5 MB por respuesta. Espera de 600 s por defecto y 1.800 como mucho; entre consultas, de 5 a 30 s.
  Las consultas son gratuitas y sí se reintentan con 429 y 5xx.
- Retomar un trabajo ya pagado vale con el proyecto en pausa, porque no gasta ni publica. En uno archivado, no.
- Las credenciales se resuelven como en `mcc.voice`: con cabecera en el Mac y sin ella cuando la pone el proxy.
- Límite conocido, pendiente de que Miguel lo acepte: dos máquinas sin sincronizar disponen cada una del tope entero, y no ven sus trabajos. La misma
  petición podría pagarse una vez en cada una.
- Límite conocido: un `unknown` no se resuelve solo. Miguel mira la cuenta del proveedor; repetirlo exige `--again` y otra reserva.
- **Sitios que necesita:** ninguno; todo se prueba con un servicio inventado. No hay prueba `live` en esta historia.
- Assumption: `integrations generate`, `resume` y `jobs` son órdenes nuevas, y `library/generated/`, una carpeta nueva. El arquitecto las confirma.
- Assumption: solo se envía texto. Mandar una imagen o un clip de Miguel a un proveedor necesita su permiso, como OQ-15, y queda para otra historia.
- Assumption: el puerto de los contratos era una sola función, `generate`. Se parte en tres porque los trabajos son largos. El arquitecto lo confirma.
- Códigos nuevos: `COST_CAP_REQUIRED` (6), `GENERATION_UNKNOWN` (9), `GENERATION_FAILED` (8) y `JOB_NOT_FOUND` (4). `BUDGET_REQUIRED` admite el motivo
  `cost_unknown`. Avisos: `PRICE_STALE` y `JOB_RUNNING`. Eventos: `generation.submitted`, `generation.succeeded`, `generation.failed` y
  `generation.unknown`.
- Ficheros que crea: `schemas/generation-job.schema.json`, el servicio inventado y el contrato del puerto en `tests/support/`. Cambia
  `src/mcc/integrations/`, `src/mcc/workspace/` (carpeta del trabajo), el plan de `src/mcc/voice/`, `schemas/error-codes.json`, el cableado de `cli` y
  contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
