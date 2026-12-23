---
id: 5
type: story
title: "Un proyecto sabe en qué cuentas publica y qué tiene permitido"
parent: epic-projects-and-store
covers: ["E02-REQ-02", "E02-REQ-03"]
okrs: ["OKR-2"]
invariants: ["INV-2", "INV-5", "INV-6", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [4]
refined: true
hitl: false
risk: high
---

# Un proyecto sabe en qué cuentas publica y qué tiene permitido

## Description

Publicar y gastar dependen de permisos que da Miguel. Esta historia los guarda en el proyecto, con su fecha y su origen,
para que ninguna orden tenga que fiarse de la memoria del agente.

- **Cuentas.** Una cuenta es un perfil en una red. Un proyecto puede tener varias y una cuenta puede servir a varios
  proyectos. Solo se guarda el nombre de la credencial, nunca su valor.
- **Autorizaciones.** Por vídeo o permanente, para una cuenta. Se pueden retirar.
- **Topes.** Cuánto se puede gastar por servicio, al día y al mes.

Aquí solo se registran. Los hacen cumplir la cola (E05) y la puerta de presupuesto (E04).

## Requirements

- **E02-REQ-02 — Varias cuentas:** DONDE un proyecto publica, `mcc` debe permitir asociarle una o más cuentas.
- **E02-REQ-02.1 — Cuenta inexistente:** SI se asocia una cuenta que no existe, ENTONCES `mcc` debe salir con código 4 sin
  cambiar el proyecto.
- **E02-REQ-02.2 — Cuenta apagada al nacer:** CUANDO se crea una cuenta, `mcc` debe guardarla con `publishing.enabled: false`.
- **E02-REQ-02.3 — Zona horaria:** SI la zona horaria de una cuenta no existe, ENTONCES `mcc` debe salir con código 3.
- **E02-REQ-03 — Permisos y topes:** `mcc` debe guardar en cada proyecto sus autorizaciones y presupuestos, con
  fecha y origen de la decisión.
- **E02-REQ-03.1 — Origen obligatorio:** SI se registra una autorización o un tope sin `--source`, ENTONCES `mcc` debe salir
  con código 2 sin guardar nada.
- **E02-REQ-03.2 — Retirada:** CUANDO se retira una autorización, `mcc` debe conservarla con su fecha de retirada.
- **E02-REQ-03.3 — Historial de permisos:** CUANDO cambia una autorización o un tope, `mcc` debe añadir un evento con el autor
  y el origen.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-2.2 — Valor en lugar de nombre:** SI `credential_ref` no tiene forma de nombre de credencial, ENTONCES `mcc` debe
  rechazarlo sin repetir el valor recibido.
- **INV-6.1 — Autorización por vídeo:** CUANDO se asocia una cuenta a un proyecto sin autorización permanente,
  `mcc.workspace.api` debe responder que cada vídeo necesita aprobación.
- **INV-5.1 — Sin tope:** DONDE un proyecto no tiene tope para un servicio, `mcc.workspace.api` debe responder que no hay
  gasto permitido.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-5` — Gasto con presupuesto
- `INV-6` — Publicar con autorización
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: las órdenes de proyecto de las historias 3 y 4.
- Fuera de alcance: comprobar la credencial con la red, gastar, `mcc budget status` y `approve` (E04), publicar (E05).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-02 | Dos cuentas asociadas a un proyecto, y una cuenta a dos proyectos | Ambas relaciones en `project show` | Test de CLI |
| E02-REQ-02.1 | Cuenta desconocida | Código 4, archivo sin cambios | Test de CLI |
| E02-REQ-02.2, 02.3 | Cuenta nueva; zona `Europe/Madri` | `enabled: false`; código 3 | Test de CLI |
| E02-REQ-03 | Autorización y tope con origen | Fecha con desfase, quién y origen | Test de CLI |
| E02-REQ-03.1 | Sin `--source` | Código 2, archivo sin cambios | Test de CLI |
| E02-REQ-03.2 | Retirar una autorización | Sigue en la lista, con `revoked_at`; ya no está vigente | Test de CLI y de fachada |
| E02-REQ-03.3 | Cada cambio | Un evento | Test de integración |
| INV-2, INV-2.2 | Una cadena larga con forma de clave | Rechazo; la cadena no aparece en ninguna salida | Test que busca la cadena |
| INV-6.1, INV-5.1 | Proyecto recién creado con cuenta | Requiere aprobación; gasto 0 | Test de fachada |
| INV-13 | Autorizar en el proyecto A | El proyecto B no cambia | Test que compara huellas |

Verify: Asociar dos cuentas y registrar un tope y una autorización los muestra en `mcc project show` con fecha y origen.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`authorizations[]`, `budgets[]` y `account.yaml`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-13--un-solo-ejecutor-por-cuenta (AD-13)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#publicación-y-medición-e05 (autorización)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#invariantes (presupuesto confirmado y autorización)

## Notes

- Risk: alto, porque un permiso mal guardado permitiría publicar o gastar sin el sí de Miguel. Comprobación adicional: la PR
  incluye la salida de `mcc project show` de un proyecto recién creado, sin ningún permiso.
- Assumption: el contrato no nombra tres operaciones. Se proponen `mcc project add-account`, `mcc project set-budget` y
  `mcc project authorize --revoke`. El arquitecto debe confirmarlas en contracts-outline.md.
- `--source` es la referencia al mensaje de Miguel. Es un control de auditoría, no una barrera técnica, como dice la
  arquitectura.
- Los topes admiten cualquier servicio y unidad; no se crea ninguno por defecto.
- Ficheros que crea: `schemas/account.schema.json` y los casos de uso de cuentas y permisos en `src/mcc/workspace/`. Cambia
  `schemas/project.schema.json` y `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
