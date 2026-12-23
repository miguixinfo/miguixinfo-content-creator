---
type: epic
title: "Integraciones y extensibilidad"
parent: initiative-content-creator
covers: ["CAP-9"]
okrs: ["OKR-5"]
invariants: ["INV-2", "INV-5", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: medium
---

# Integraciones y extensibilidad

## Description

Un registro donde se añaden servicios, MCP y skills sin tocar el núcleo, con el gasto controlado. Generaliza lo que E04 hace para ElevenLabs. Es la épica E09 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

Miguel pide probar un servicio nuevo y el agente lo añade con una carpeta, sin poder gastar más de lo permitido.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-5 | **Ampliación por carpeta**: Qué se puede añadir solo con una carpeta que pasa `gate` | Cada herramienta se añade a mano | Una skill | Una skill y una integración | Las dos, y las usa un agente distinto de Claude Code | PR de prueba sin archivos del núcleo, al cerrar E09 | S2, S3, S5, S7 |

## Invariants

- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E09-REQ-01 — Declaración:** Cada integración debe declarar sus operaciones, credenciales, dominios y si cobra.
- **E09-REQ-02 (OKR-5) — Descubrimiento:** CUANDO se añade una carpeta de integración válida, `mcc` debe ofrecerla sin cambios
  en el núcleo.
- **E09-REQ-03 — Contrato incumplido:** SI una skill o integración no cumple su contrato, ENTONCES `gate` debe fallar e
  indicar el campo.
- **E09-REQ-04 — Credencial ausente:** SI falta la credencial de una integración, ENTONCES `mcc` debe marcarla como no
  disponible sin afectar a las demás.
- **E09-REQ-05 — Coste antes de gastar:** CUANDO se pide una operación de pago, `mcc` debe mostrar su coste estimado y
  el saldo del presupuesto.
- **E09-REQ-06 — Coste desconocido:** SI el proveedor no permite estimar el coste, ENTONCES `mcc` debe pedir un tope
  confirmado para esa operación.
- **E09-REQ-07 — Procedencia:** CUANDO una integración genera un archivo, `mcc` debe registrar proveedor, modelo,
  petición y coste.
- **E09-REQ-08 — Fallo con cargo:** SI una operación de pago falla con resultado desconocido, ENTONCES `mcc` debe anotar
  el gasto posible y no repetirla sola.
- **E09-REQ-09 — MCP sin claves:** La configuración de MCP del repositorio debe usar variables de entorno u OAuth para
  las credenciales.
- **E09-REQ-10 — Terceros fijados:** SI una skill de terceros no está fijada a una versión o commit, ENTONCES `gate`
  debe fallar.
- **E09-REQ-11 — Higgsfield desactivado:** `mcc` debe entregar la integración de Higgsfield desactivada en cada
  proyecto.
- **E09-REQ-12 — Guía de ampliación:** El repositorio debe incluir una plantilla y una guía comprobada en CI para añadir
  una skill y una integración.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** (spike) | ¿Cuánto cuesta Higgsfield y por dónde se usa hoy? | — | — | — |
| **S2** | Una carpeta basta para añadir un servicio | E09-REQ-01, E09-REQ-02, E09-REQ-04 | INV-2, INV-11 | OKR-5 |
| **S3** | `gate` rechaza una ampliación mal declarada | E09-REQ-03, E09-REQ-10 | INV-2, INV-11 | OKR-5 |
| **S4** | El agente ve lo que cuesta algo antes de pedirlo | E09-REQ-05, E09-REQ-06, E09-REQ-08 | INV-5, INV-11, INV-13 | — |
| **S5** | Lo generado fuera llega con su procedencia, y Higgsfield nace apagado | E09-REQ-07, E09-REQ-11 | INV-2, INV-5, INV-11, INV-13 | OKR-5 |
| **S6** | Los MCP se configuran sin claves ni gastos por la puerta de atrás | E09-REQ-09 | INV-2, INV-5 | — |
| **S7** | Ampliar la herramienta se aprende con una guía que funciona | E09-REQ-12 | INV-11 | OKR-5 |

## Done when

- Se añade una integración de ejemplo solo con una carpeta que pasa `gate` (OKR-5).
- Una petición a Higgsfield sin presupuesto se rechaza sin contactar con el proveedor (INV-5).
- La guía de ampliación se comprueba en CI.

## Boundaries

- Non-goal: contratar Higgsfield u otro servicio; lo decide Miguel.
- Non-goal: cargar código de integraciones desde el almacén.
- Touch point: adaptador de voz de ElevenLabs — se declara en el registro sin cambiar su puerto; owner: epic-generation-studio.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e09-cap-9
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-10, AD-11, AD-23)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
