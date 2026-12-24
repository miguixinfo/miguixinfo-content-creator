---
id: 10
type: story
title: "La cuenta pasa a publicarse desde `mcc`"
parent: epic-publishing
covers: ["E05-REQ-01", "E05-REQ-02"]
okrs: ["OKR-1"]
invariants: ["INV-6", "INV-7", "INV-8", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: [8]
refined: true
hitl: true
risk: high
---

# La cuenta pasa a publicarse desde `mcc`

## Description

Es el momento en que @gravedad.opcional deja de publicarse con los guiones antiguos y pasa a `mcc`. Solo puede haber un
publicador, así que el cambio es corto, comprobado y reversible. **Lo decide Miguel, y nadie más.**

- **Comprobar.** `mcc migrate relief-check` dice, criterio a criterio, si se puede cambiar.
- **Encender y apagar.** `mcc publish enable` es la única orden que activa la publicación de una cuenta. `mcc publish
  disable` la apaga.
- **Volver atrás.** `mcc migrate export-registry` genera el registro antiguo con lo que publicó `mcc`, para que la
  rutina de antes no repita nada.

La carpeta antigua queda como archivo. No se borra.

## Requirements

- **E05-REQ-01 — Traspaso:** CUANDO se migra la publicación, `mcc` debe importar la cola, los publicados y la
  autorización permanente de @gravedad.opcional.
- **E05-REQ-01.12 — Última importación:** CUANDO se ejecuta `mcc migrate relief-check`, `mcc` debe comparar el origen
  con el almacén y dar por no listo el relevo si falta una publicación, una huella o una hora.
- **E05-REQ-01.13 — Vuelta atrás:** CUANDO se ejecuta `mcc migrate export-registry`, `mcc` debe escribir, en el formato
  antiguo, todas las publicaciones enviadas o dudosas de la cuenta.
- **E05-REQ-01.14 — Destino de la exportación:** SI el destino está dentro de la carpeta antigua, ENTONCES `mcc` debe
  rechazarlo.
- **E05-REQ-02 — Un solo publicador:** MIENTRAS dura la prueba en paralelo, `mcc` debe limitarse a ensayar las
  publicaciones de esa cuenta.
- **E05-REQ-02.5 — Criterios:** CUANDO comprueba el relevo, `mcc migrate relief-check` debe devolver cada criterio con
  su estado y no estar listo mientras falte uno.
- **E05-REQ-02.6 — Rutina parada:** SI no existe `PAUSA` en la carpeta antigua, ENTONCES `mcc migrate relief-check` debe
  dar el relevo por no listo.
- **E05-REQ-02.7 — Hueco libre:** SI hay una publicación prevista en las 4 horas siguientes, ENTONCES `mcc migrate
  relief-check` debe dar el relevo por no listo.
- **INV-6.10 — Decisión de Miguel:** SI falta `--source` con la referencia al mensaje de Miguel, ENTONCES `mcc publish
  enable` debe salir con código 2 sin activar nada.
- **INV-6.11 — Encender no autoriza:** SI la cuenta no tiene permiso vigente o su credencial no es válida, ENTONCES `mcc
  publish enable` debe rechazar la orden.
- **INV-6.12 — Rastro:** CUANDO se enciende o apaga una cuenta, `mcc` debe anotar un evento con autor, fecha y origen.
- **INV-7 — Una sola vez:** `mcc` nunca debe enviar de nuevo una publicación ya enviada mientras no conste que la red no
  la publicó.
- **INV-7.12 — Cuenta relevada:** SI la cuenta tiene publicaciones del sistema antiguo y no consta un relevo listo en
  los últimos 60 minutos, ENTONCES `mcc publish enable` debe rechazar la orden.
- **INV-7.13 — Sin dudas pendientes:** SI la cuenta tiene un envío dudoso, ENTONCES `mcc publish enable` debe rechazar
  la orden.
- **INV-8.4 — Apagar siempre:** CUANDO se ejecuta `mcc publish disable`, `mcc` debe apagar la cuenta sin pedir origen ni
  comprobar nada más.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-7` — Una sola vez
- `INV-8` — Pausa inmediata
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Nadie ejecuta `mcc publish enable` sobre una cuenta real, crea `PAUSA` ni cambia la tarea programada sin un mensaje de
  Miguel que lo diga para esa cuenta. Terminar los 7 días de prueba no equivale a ese mensaje.
- Must not change: `mcc` nunca escribe en la carpeta antigua. `PAUSA` la crea el agente a mano, después del sí.
- Must not change: el encargo permanente. Cubre solo @gravedad.opcional y encender otra cuenta necesita otra decisión.
- Fuera de alcance: borrar la carpeta antigua o el módulo `mcc.migration`, y encender YouTube.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-01, 01.12 | El sistema antiguo publica tras la última importación | No listo, con la huella que falta | Test de CLI |
| E05-REQ-01.13 | Exportar y volver a importar en un almacén vacío | Las mismas huellas y estados | Test de ida y vuelta |
| E05-REQ-01.14 | Destino en la carpeta antigua, directo y por un enlace | Rechazo; mismas huellas | Test de CLI |
| E05-REQ-02, 02.5 | Cada criterio incumplido por separado, y todos cumplidos | No listo y el criterio; listo | Test por caso |
| E05-REQ-02.6, 02.7 | Sin `PAUSA`; publicación dentro de 3 h 59 min y de 4 h 1 min | No listo; no listo; listo | Test con reloj fijo |
| INV-6, INV-6.10 | `enable` sin `--source`, y con él sin `--execute` | Código 2; plan sin cambios | Test de CLI |
| INV-6.11 | Autorización retirada; credencial `invalid` | Código 6; sigue apagada | Test por caso |
| INV-6.12 | Encender y apagar | Dos eventos con autor y origen | Test de integración |
| INV-7, INV-7.12 | Sin comprobación, con una de 61 minutos y con una de 59 | Rechazo; rechazo; encendida | Test con reloj fijo |
| INV-7.13 | Un envío dudoso | Rechazo, con `mcc publish reconcile` como ayuda | Test de CLI |
| INV-8, INV-8.4 | Apagar durante una subida | 0 órdenes de publicar | Test con servidor falso |
| INV-13 | Encender una cuenta con otras en el almacén | Solo cambia la indicada | Test que compara huellas |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |
| E05-REQ-02 | Relevo real | Publica `mcc`, y la cola antigua responde que está en pausa | Miguel y la PO, primera publicación |

Verify: Siete días después del relevo, el historial de `mcc` muestra cada hueco publicado una vez o saltado con motivo.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#migración-sin-parar-la-publicación (criterios, pasos y vuelta atrás)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-13--un-solo-ejecutor-por-cuenta (AD-13)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`publishing.enabled`) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#órdenes-principales (`migrate export-registry`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana (relevo y retirada de la carpeta antigua)
- decisions — docs/decisions.md, historia 2.9 («Obligatorio para E05») y preguntas abiertas de la historia 2.7

## Notes

- Risk: alto, porque es la única historia que cambia quién publica en la cuenta real. Comprobación adicional: la vuelta
  atrás se ensaya entera sobre una copia sintética antes de pedir el sí.
- La PR se integra con las órdenes probadas y la cuenta apagada. Integrarla no autoriza el relevo.
- Pasos del relevo, con quién los da:
1. La PO entrega a Miguel el informe de 7 días y los criterios, y pide el sí. Sin respuesta, sigue la rutina actual.
2. Con el sí, el agente crea `diario/PAUSA` en un hueco de 4 horas y repite `mcc migrate legacy`.
3. El agente ejecuta `mcc migrate relief-check` y, si está listo, `mcc publish enable --source <mensaje> --execute`.
4. El agente cambia la tarea programada a la skill `mcc-daily-routine` y vigila la primera publicación con Miguel
   avisado.
- Vuelta atrás, en este orden: `mcc publish disable`, copiar al registro antiguo lo exportado y borrar `PAUSA`. Deshacer
  también lo decide Miguel; apagar la cuenta puede hacerlo el agente en cualquier momento.
- La historia se cierra 7 días después del relevo, con el historial de `mcc` revisado (OKR-1).
- Decision: 2026-12-24. `--source` es un control de auditoría, no una barrera técnica: un agente podría inventarlo. El
  control real es el mensaje de Miguel, que la PO comprueba y enlaza antes de ejecutar la orden.
- Assumption: contracts-outline.md no nombra `publish enable`, `publish disable` ni `migrate relief-check`. El
  arquitecto los confirma. `enable` vive en `publishing` porque debe ver los envíos dudosos y no puede importar
  `migration`.
- Assumption: `relief-check` anota su resultado en el historial cuando está listo, y `enable` lo lee de ahí.
- Assumption: los criterios que no puede medir `mcc` (dos vídeos rehechos, corte simulado y ensayo de subida) se dan por
  cumplidos con una referencia a su prueba, que queda en el informe.
- Assumption: la exportación usa `publicado` y `enviado`, como el registro antiguo, y se guarda fuera de esa carpeta.
- Si el diff pasa de unas 700 líneas, se entrega en este orden: (a) `export-registry`; (b) `relief-check`; (c) `enable`
  y `disable`.
- Ficheros que cambia: `src/mcc/migration/`, `src/mcc/publishing/`, la fachada de `src/mcc/workspace/` y
  `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde, el sí de Miguel enlazado y 7 días de historial sin huecos sin
  explicar.
