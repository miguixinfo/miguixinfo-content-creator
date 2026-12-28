---
id: 9
type: bug
title: "Se pierde el número de un trabajo pagado si parece una clave"
parent: epic-integrations
covers: []
invariants: [INV-2, INV-5]
context:
  - docs/constitution.md
  - docs/initiative-content-creator/tickets/epic-integrations/tickets/story-paid-operations.md
after: []
refined: true
hitl: false
risk: medium
severity: P2
---

# Se pierde el número de un trabajo pagado si parece una clave

## Description

Tras aceptar el proveedor una petición de pago, `mcc` validaba su número de trabajo con el detector de secretos. Un
número legítimo con forma de clave daba `GENERATION_UNKNOWN` (9), con la petición enviada, el gasto contado y el número
perdido: se pagaba y no se podía retomar.

## Requirements

- **BUG-01 — Guardado:** CUANDO el proveedor contesta 2xx con un número de forma válida, `mcc` debe guardarlo entero en
  `job.json` aunque parezca una clave, y permitir retomarlo.
- **BUG-02 — Oculto:** SI el número parece una clave, ENTONCES ninguna salida debe mostrarlo y `mcc` debe avisar con
  `REMOTE_ID_HIDDEN`, salvo en el error de E09-REQ-08.10, que es su única copia.
- **BUG-03 — Sin enviar otra cosa:** SI el número leído de `job.json` parece una clave y no es el anotado al aceptar,
  ENTONCES `mcc` no debe enviarlo ni ofrecer `resume`. Al recién recibido en la propia orden no se le exige la
  anotación.
- **BUG-04 — La credencial no es un número:** SI el número contiene la credencial enviada, o 12 caracteres seguidos de
  ella, ENTONCES no se guarda.
- **BUG-05 — El libro viaja:** el `request_id` pasa por el detector como cualquier otro valor, y un identificador de
  `mcc` que empieza por `eaa` no hace que `sync` retenga el libro.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| BUG-01, 02 | Cuatro números con forma de clave | `submitted`, número en `job.json`, `resume` y `jobs` funcionan, una sola petición, número en ninguna salida | Test de CLI |
| BUG-02 | `job.json` sin poder escribirse | El error da el número | Test con disco falso |
| BUG-03 | `job.json` editado, o evento perdido | `MANIFEST_INVALID`, ninguna consulta y nadie ofrece `resume` | Test de CLI |
| BUG-03 | Evento perdido y `--wait` | El trabajo se sigue y el gasto se cierra | Test de CLI |
| BUG-04 | El proveedor devuelve la clave | `GENERATION_UNKNOWN` y la clave en ningún sitio | Test de CLI |
| BUG-05 | `allow-mcp` y `generate` con identificadores `eaa…` | La orden funciona y `sync` no retiene nada | Test de CLI |

## Notes

- La decisión sobre dónde se guarda el número, y que su `job.json` puede no sincronizarse, está en
  [decisiones](../../../../decisions.md), pendiente de confirmar.
- **Pendiente:** el `request_id` de voz `<hex>-<clave>` y el `subject_id` `gen:<sha256>` siguen pasando por el detector;
  solo fallaría con formas en mayúsculas que el programa no genera.
