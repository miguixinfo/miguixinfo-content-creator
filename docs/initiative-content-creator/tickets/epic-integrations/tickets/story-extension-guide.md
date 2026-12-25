---
id: 7
type: story
title: "Ampliar la herramienta se aprende con una guía que funciona"
parent: epic-integrations
covers: ["E09-REQ-12"]
okrs: ["OKR-5"]
invariants: ["INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3, 5]
refined: true
hitl: false
risk: low
---

# Ampliar la herramienta se aprende con una guía que funciona

## Description

Las piezas para ampliar ya existen, pero están repartidas en varias historias. Un agente nuevo, sea de Claude o de otro, necesita un solo
sitio donde empezar.

- **La guía.** `docs/extend/README.md` lleva de cero a una skill y a una integración válidas, con órdenes que se copian y se pegan.
- **Las plantillas.** Una carpeta de integración y una de skill, con los huecos marcados.
- **La prueba.** La CI sigue la guía al pie de la letra en una copia del repositorio. Si la guía miente, `gate` falla.

Al cerrarla se mide el objetivo de la épica: una PR de prueba que añade una skill y una integración sin tocar el núcleo.

## Requirements

- **E09-REQ-12 — Guía de ampliación:** El repositorio debe incluir una plantilla y una guía comprobada en CI para añadir
  una skill y una integración.
- **E09-REQ-12.1 — Las órdenes de la guía:** CUANDO se ejecuta `make check`, un test debe ejecutar en una copia limpia los bloques de órdenes de la guía, en
  su orden y sin cambiarlos.
- **E09-REQ-12.2 — Resultado válido:** CUANDO acaban los pasos, `mcc integrations validate` y `mcc skills lint` deben pasar en esa copia.
- **E09-REQ-12.3 — Solo carpetas nuevas:** CUANDO acaban los pasos, los cambios de la copia deben estar solo en la carpeta de la integración, la de la skill
  y su enlace.
- **E09-REQ-12.4 — Hueco sin rellenar:** SI queda en una carpeta un hueco de la plantilla, ENTONCES la comprobación correspondiente debe fallar y nombrar el
  campo.
- **E09-REQ-12.5 — Sin red ni gasto:** Los pasos de la guía no deben usar la red, pedir una credencial ni gastar.
- **E09-REQ-12.6 — De pago:** La guía debe decir qué añade un servicio que cobra: precio con fuente, tope, credencial, sitios permitidos y qué hace Miguel.
- **E09-REQ-12.7 — Cualquier agente:** SI la guía o las plantillas nombran una herramienta propia de Claude Code en un paso obligatorio, ENTONCES un test debe
  fallar.
- **E09-REQ-02.4 (OKR-5) — Medida:** CUANDO se cierra la épica, una PR de prueba con una skill y una integración debe pasar `gate` sin archivos del núcleo.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- Must not change: ninguna comprobación. Si la guía no pasa, se corrige la guía o la plantilla.
- Reglas de seguridad: las plantillas no llevan nombres de cuentas, claves ni un servicio real. El ejemplo es gratuito e inventado.
- Fuera de alcance: una orden que cree carpetas, empaquetar como plugin de Claude y añadir servicios reales.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-12, 12.1, 12.2 | Copia limpia del repositorio y los bloques de la guía | Todas las órdenes salen con 0; las dos carpetas pasan | Test que lee la guía |
| E09-REQ-12.1 | Guía alterada con una orden que no existe | El test falla con el número de bloque | Test del propio lector |
| E09-REQ-12.3 | `git status` de la copia al terminar | Solo la carpeta de cada una y el enlace | Test con git |
| E09-REQ-12.4 | Plantilla copiada sin rellenar | Las dos comprobaciones fallan con el campo | Test por caso |
| E09-REQ-12.5 | Pasos con la red cortada y sin credenciales | Pasan; 0 conexiones | Test |
| E09-REQ-12.6 | Sección «Si cobra» | Nombra las cinco cosas y enlaza la orden de cada una | Test que busca las órdenes, y revisión |
| E09-REQ-12.7 | Plantilla que dice «usa WebFetch» | El test falla | Test por caso |
| E09-REQ-02.4 | PR de prueba con dos carpetas | `gate` en verde; enlace en el resultado; se cierra sin integrar | Comprobación a mano |
| INV-11 | Órdenes `mcc` citadas en la guía | Todas existen | Test |

Verify: La CI crea una skill y una integración desde la plantilla y ambas pasan las comprobaciones.

## References

- parent — docs/initiative-content-creator/tickets/epic-integrations/epic-integrations.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-23--extender-es-añadir-una-carpeta (AD-23)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#alta-y-comprobaciones
- initiative — docs/initiative-content-creator/initiative-content-creator.md, OKR-5
- rules — AGENTS.md, sección «Skills propias»

## Notes

- Risk: bajo, porque es documentación y un test. Si falla, se ve en la CI.
- Tamaño: unas 600 líneas con tests, en una PR.
- La guía, de unas 150 líneas, sigue este orden: qué es una skill y qué una integración; una skill en cinco pasos; una integración gratuita en seis; si
  cobra; si usa un MCP; qué comprueba `gate` y cómo leer sus fallos; y qué no se puede hacer con una carpeta (un puerto o una dependencia nuevos son una
  historia del núcleo).
- Solo se ejecutan los bloques marcados como `bash` con la señal que fije el test. Los demás son ejemplos.
- Plantillas: `integrations/_template/` (declaración, adaptador, `guard.json`, test de contrato y `README.md`) y `docs/extend/skill-template/`. La de skill no
  vive en `.agents/skills/`, porque ahí contaría como una skill.
- Los huecos se escriben de forma que ninguna comprobación los acepte por descuido.
- `integrations/AGENTS.md` y el `AGENTS.md` de la raíz enlazan la guía y dejan de repetir pasos.
- La nota excelente de OKR-5 pide que lo use un agente distinto de Claude Code. Se intenta a mano, si hay otro a mano y sin gasto, y se anota el
  resultado. No es condición para cerrar.
- **Sitios que necesita:** ninguno.
- Assumption: la guía vive en `docs/extend/`. El arquitecto lo confirma.
- Assumption: la PR de prueba se cierra sin integrar. Necesita citar esta historia para pasar `pr-policy`.
- Códigos nuevos: ninguno.
- Ficheros que crea: `docs/extend/`, `integrations/_template/` y su test. Cambia `integrations/AGENTS.md`, `AGENTS.md` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
