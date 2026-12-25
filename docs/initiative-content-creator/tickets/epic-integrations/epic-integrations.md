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

## Notes

- Decision: 2026-12-25. Las historias 1 y 5 pasan a `hitl: true`: abrir sitios en la nube, crear una cuenta, recargar saldo y poner una clave solo lo hace Miguel. Las dos se pueden cerrar sin gastar.
- Decision: 2026-12-25. La historia 6 se construye después de la 3, que crea `mcc integrations validate`, además de después de la 4.
- Decision: 2026-12-25. Un adaptador no abre conexiones: arma la petición y entiende la respuesta. Conectar, exigir la concesión, limitar y clasificar el fallo lo hace el núcleo, igual para todos los servicios.
- Decision: 2026-12-25. Un trabajo de generación se guarda antes de enviarlo y se retoma por su número. Ninguna orden vuelve a comprar por su cuenta.
- Decision: 2026-12-25. El repositorio no ofrece ningún servidor MCP y `.mcp.json` nace vacío. Los de pago nunca van ahí.
- Dato: medido el 2026-12-25, la red del entorno de nube rechaza los sitios de Higgsfield probados. `api.elevenlabs.io` se alcanza. Todo lo que esta épica dice de la API, los precios y las condiciones de Higgsfield y de la música está por verificar en la historia 1.
- Dato: leído el 2026-12-25, el entorno de nube puede añadir una clave en la cabecera y con el prefijo que se le diga, y deja llegar a los sitios que tienen una. Por eso una orden `curl` a un servicio de pago también saldría con la clave: la historia 6 la bloquea.
- Límite conocido, pendiente de que Miguel lo acepte: dos máquinas sin sincronizar disponen cada una del tope entero (docs/decisions.md, «Historia 4.3»). Con generación de vídeo el importe puede ser mayor que con la voz.
- Open question: ¿quiere Miguel usar Higgsfield, y con qué tope? Valor de trabajo: apagado y sin tope. La cierra Miguel en la historia 5.
- Open question: ¿quiere música generada? Si SP-11 da el visto bueno, se añade una historia con otra carpeta. Valor de trabajo: no entra en esta épica. La cierra Miguel tras la historia 1.
- Open question: ¿se podrá enviar material de Miguel como referencia a un generador? Valor de trabajo: no; solo se envía texto. La cierra Miguel, junto con OQ-15.
- Pendiente, sin historia: usar un clip o una imagen generados dentro de una escena o de un montaje. Aquí se guardan con su procedencia, y Miguel los recibe como archivo.
- Assumption: `integration.yaml` gana `download_domains` y `terms_url`, pierde `proxy_injected`, y su bloque `mcp` pasa a `guard.json`. El arquitecto lo lleva a contracts-outline.md.
- Assumption: el puerto de generación tiene tres operaciones (estimar, enviar y consultar) en vez de una, y lo generado vive en `library/generated/`. El arquitecto lo confirma.
- Assumption: las historias añaden órdenes que contracts-outline.md no nombra: `integrations generate`, `resume`, `jobs` y `allow-mcp`, y `project set-integration`. El arquitecto las confirma.
- Assumption: la historia 2 pide cambiar `factory.yml` y la 6 `.claude/hooks/` y `.claude/settings.json`. Son rutas protegidas y Miguel da el sí en cada PR.

### Preguntas para Miguel

Se pueden contestar desde el móvil. La primera desbloquea la historia 1.

1. ¿Añades `higgsfield.ai`, `*.higgsfield.ai` y `elevenlabs.io` a los sitios permitidos del entorno de la nube? Son 5 minutos y no cuesta nada.
2. ¿Quieres una prueba real de Higgsfield? Tendrías que crear la cuenta y recargar el mínimo, 10 € como mucho. Se gastarían 2 € como máximo. Si no, queda apagado.
3. ¿Puedo gastar hasta 500 créditos de ElevenLabs en probar 30 segundos de música, un día que quepa en tu tope?
4. Si Higgsfield te convence, ¿qué tope al día y al mes le pones? Mientras no lo digas, es cero.
5. ¿Para qué lo quieres: planos sueltos para tus vídeos diarios, vídeos enteros o imágenes? Decide qué modelos se prueban.
6. Si trabajas a la vez en la nube y en el Mac sin sincronizar, cada uno podría gastar el tope entero. ¿Lo aceptas, o prefieres que la generación solo funcione en uno de los dos?
7. ¿Das el sí a cambiar las tres rutas protegidas: `factory.yml`, los hooks de Claude y sus ajustes? Te lo recordaré en cada PR.
