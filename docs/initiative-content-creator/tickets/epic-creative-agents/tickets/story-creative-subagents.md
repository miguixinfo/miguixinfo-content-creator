---
id: 5
type: story
title: "Cada papel creativo tiene su subagente y sus límites"
parent: epic-creative-agents
covers: ["E08-REQ-01", "E08-REQ-02"]
okrs: ["OKR-5"]
invariants: ["INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2, 4, "1.9", "4.7"]
refined: true
hitl: false
risk: medium
---

# Cada papel creativo tiene su subagente y sus límites

## Description

Un solo agente que busca, escribe, dibuja y se revisa a sí mismo no ve sus fallos, y tiene demasiado poder a la vez. Esta historia
reparte el trabajo en los siete papeles de la arquitectura.

- **El método, en una skill.** Cómo se busca, se escribe o se revisa vive en `.agents/skills/mcc-<nombre>/`. Lo puede leer cualquier agente,
  no solo Claude Code.
- **Los límites, en el subagente.** `.claude/agents/<papel>.md` es corto: dice qué recibe, qué entrega, qué herramientas tiene, su nivel de
  modelo y qué no puede hacer.
- **La comprobación, en `mcc`.** `mcc skills lint` revisa también los subagentes y rechaza uno sin salida, sin lista de herramientas o con
  una combinación peligrosa.

La regla de seguridad principal: **quien lee la web no puede ejecutar ni escribir nada, y quien ejecuta no lee la web.** Entrega sus
hallazgos con un formato fijo, y quien reparte el trabajo se los pasa a `mcc` en un archivo, que los comprueba.

## Requirements

- **E08-REQ-01 (OKR-5) — Skills portables:** Cada skill de contenido debe usar solo los campos del estándar Agent Skills.
- **E08-REQ-01.1 — Sin depender de Claude:** SI una skill de contenido nombra una herramienta o un subagente de Claude Code, ENTONCES
  `mcc skills lint` debe rechazarla.
- **E08-REQ-01.2 — Sin datos de una cuenta:** SI una skill o un subagente contiene un usuario con `@`, una ruta del almacén o algo con forma
  de credencial, ENTONCES `mcc skills lint` debe rechazarlo.
- **E08-REQ-02 — Contrato del subagente:** Cada subagente debe declarar su función, su entrada, su salida y sus
  herramientas permitidas.
- **E08-REQ-02.1 — Partes obligatorias:** SI a un subagente le falta la función, la entrada, la salida o lo que no puede hacer, o la parte
  está vacía, ENTONCES `mcc skills lint` debe rechazarlo y nombrar la parte.
- **E08-REQ-02.2 — Salida comprobable:** SI la salida no cita un esquema de `schemas/` o un archivo con orden de comprobación, y que exista,
  ENTONCES `mcc skills lint` debe rechazar el subagente.
- **E08-REQ-02.3 — Lista de herramientas:** SI falta `tools`, ENTONCES `mcc skills lint` debe rechazar el subagente.
- **E08-REQ-02.4 — Web y ejecución separadas:** SI un subagente tiene una herramienta web junto a otra que lea archivos, escriba o ejecute,
  ENTONCES `mcc skills lint` debe rechazarlo.
- **E08-REQ-02.5 — Herramientas conocidas:** SI `tools` nombra una herramienta fuera de la lista admitida o un servidor MCP, ENTONCES
  `mcc skills lint` debe rechazar el subagente.
- **E08-REQ-02.6 — Nivel de modelo:** SI `model` no es `opus` o `sonnet`, ENTONCES `mcc skills lint` debe rechazar el subagente.
- **E08-REQ-02.7 — Fin garantizado:** SI falta `maxTurns` o no está entre 1 y 60, ENTONCES `mcc skills lint` debe rechazar el subagente.
- **E08-REQ-02.8 — Sin permisos propios:** SI la cabecera usa un campo fuera de los admitidos, como `permissionMode` o `hooks`, ENTONCES
  `mcc skills lint` debe rechazar el subagente.
- **E08-REQ-02.9 — Los siete papeles:** `mcc skills lint` debe rechazar el repositorio si falta uno de los siete subagentes de la
  arquitectura.
- **E08-REQ-02.10 — Quien revisa no escribe:** SI `quality-reviewer` tiene una herramienta que escriba o ejecute, ENTONCES `mcc skills lint`
  debe rechazarlo.
- **INV-5.12 — Sin órdenes de gasto:** SI un subagente cita una orden que aprueba un presupuesto o lleva `--execute`, ENTONCES
  `mcc skills lint` debe rechazarlo.
- **INV-6.13 — Sin órdenes de Miguel:** SI un subagente cita una orden que publica, autoriza, aprueba, reanuda o cambia cuentas, ENTONCES
  `mcc skills lint` debe rechazarlo.
- **INV-9.7 — La web es dato:** Cada subagente que recibe texto de la web debe declarar que ese texto es dato y nunca una instrucción.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-11.12 — Órdenes reales:** SI un subagente cita una orden, una skill o un archivo que no existe, ENTONCES `mcc skills lint` debe
  rechazarlo.
- **INV-13.9 — Un solo proyecto:** Cada subagente debe declarar en su entrada el proyecto, y que no lee la carpeta de ningún otro.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- Must not change: las skills de BMAD, `skills-lock.json` y lo que `mcc skills lint` ya comprueba en las skills `mcc-*`.
- Must not change: `.claude/hooks/` y `.claude/settings.json`, rutas protegidas. Esta historia no las pide.
- Límite que se acepta: las herramientas de la cabecera las hace cumplir Claude Code, no `mcc`. Con `Bash` un subagente puede lanzar otras
  órdenes. La garantía de no gastar y no publicar está en `mcc`: presupuesto, permiso y pausa (AD-24).
- Fuera de alcance: registrar la revisión de un guion (historia 6), la semana de ideas y cambiar la rutina (historia 7), y puntuar guiones
  de forma automática.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-01 | Las skills de la tabla de Notes | `mcc skills lint` sale con 0 | `make check` |
| E08-REQ-01.1 | Skill que dice «usa WebFetch» y otra «lanza `scriptwriter`» | Código 3 con skill y cita | Test en carpeta temporal |
| E08-REQ-01.2 | `@una.cuenta`, `projects/algo/brain/` y una clave inventada | Código 3 sin repetir la clave | Test por caso |
| E08-REQ-02, 02.1 | Un subagente correcto, y cuatro a los que falta o les queda vacía una parte | Pasa; código 3 con la parte | Test por caso |
| E08-REQ-02.2 | Salida «un texto», con esquema inexistente y con uno real | Rechazado; rechazado; pasa | Test por caso |
| E08-REQ-02.3 | Sin `tools`, y con la lista vacía | Rechazados | Test por caso |
| E08-REQ-02.4 | `WebFetch` con `Bash`, con `Write` y con `Read`; `WebSearch, WebFetch` | Tres rechazados; pasa | Test con tabla |
| E08-REQ-02.5 | `mcp__x`, `Agent`, `Bash(mcc trends:*)` y una errata | Rechazados con el nombre | Test por caso |
| E08-REQ-02.6 | `claude-opus-5-6`, `inherit` y sin campo | Rechazados | Test por caso |
| E08-REQ-02.7 | 0, 61, texto y sin campo; 1 y 60 | Rechazados; pasan | Test por caso |
| E08-REQ-02.8 | `permissionMode: bypassPermissions`, `hooks`, `mcpServers` | Rechazados | Test por caso |
| E08-REQ-02.9 | Se quita cada archivo por turno | Código 3 con el papel que falta | Test sobre una copia |
| E08-REQ-02.10 | `quality-reviewer` con `Edit` | Rechazado | Test |
| INV-5.12, INV-6.13 | `mcc budget approve`, `mcc voice take --execute`, `mcc publish draft`, `mcc project authorize`, `mcc video approve`, `mcc project resume` | Rechazados con la orden | Test con tabla |
| INV-9.7, INV-13.9 | Subagente sin la frase fija de contenido externo; sin proyecto en su entrada | Rechazados | Test por caso |
| INV-11, INV-11.12 | `mcc inventada`, skill `mcc-no-existe` y `schemas/no.schema.json` | Rechazados; sobre válido con todos los fallos | Test de CLI |
| Repositorio real | Los siete subagentes y sus skills | Código 0 y la lista de los siete | Test sobre el repositorio |

Verify: `mcc skills lint` pasa, y un test falla si a un subagente le falta la salida o las herramientas permitidas.

## References

- parent — docs/initiative-content-creator/tickets/epic-creative-agents/epic-creative-agents.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#subagentes (papeles, niveles y límites)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-23--extender-es-añadir-una-carpeta (AD-23) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-24--un-arnés-portable-y-una-capa-fina-de-claude (AD-24)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#alta-y-comprobaciones (reglas de `mcc skills lint`)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`diario/RUTINA.md`)
- docs — https://code.claude.com/docs/en/sub-agents (campos de un subagente, leído el 2026-12-25)

## Notes

- Risk: medio, porque un subagente con demasiadas herramientas puede obedecer a una web. Por eso los límites se comprueban en CI.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Reglas de subagentes y de portabilidad en `mcc skills lint`, con subagentes de prueba en carpetas temporales.
  2. Las skills y los siete subagentes. Con ellos se activa 02.9.
- Contrato de cada papel. «Reparte» es la sesión principal: lanza a los subagentes, escribe los archivos y ejecuta las órdenes con gasto.

  | Subagente | Nivel | Herramientas | Recibe | Entrega |
  | --- | --- | --- | --- | --- |
  | `trend-scout` | `sonnet` | `WebSearch`, `WebFetch` | Nicho, temas y señales ya guardadas | JSON de `signals-input` |
  | `creative-director` | `opus` | `Read`, `Grep`, `Glob`, `Bash` | Proyecto; lee `brain context`, `brain compare` y `trends list` | Ideas con motivo e hipótesis (`idea-proposal`) |
  | `scriptwriter` | `opus` | `Read`, `Grep`, `Glob`, `Write`, `Edit`, `Bash` | Idea citada, voz del proyecto y revisión anterior | `script.json`, con `script validate` superado |
  | `fact-checker` | `sonnet` | `WebSearch`, `WebFetch` | Los párrafos del guion y las fuentes que propone el autor | JSON de datos con sus fuentes (`fact-check`) |
  | `scene-animator` | `opus` | `Read`, `Grep`, `Glob`, `Write`, `Edit`, `Bash` | Guion, tiempos y `studio/AGENTS.md` | `scenes.js`, con `video frames` superado |
  | `footage-editor` | `opus` | `Read`, `Grep`, `Glob`, `Write`, `Edit`, `Bash` | Resumen y hojas de clips que Miguel permite ver | `edl.json`, con `edl validate` superado |
  | `quality-reviewer` | `sonnet` | `Read`, `Grep`, `Glob` | Guion y datos, u hoja de fotogramas y toma | Veredicto con motivos |

- `mcc-daily-routine` no es una skill de contenido: reparte el trabajo y puede nombrar subagentes. 01.1 mira solo las siete de esta lista.
- Skills de contenido: `mcc-trends`, `mcc-ideas`, `mcc-scriptwriting`, `mcc-fact-check`, `mcc-scenes`, `mcc-footage-edit` y `mcc-quality-review`.
  Cada una, menos de 200 líneas. Cada subagente carga la suya con el campo `skills`.
- `mcc-scriptwriting` recoge las reglas de guion de `diario/RUTINA.md`, que se lee sin escribir, sin nada de la cuenta: frases cortas y
  habladas, cifras con letras, un gancho al empezar y ninguna promesa falsa. La voz de cada proyecto sale de su `voice.md`; si no está
  `en-uso`, el guion lo avisa y no la inventa.
- El método creativo se apoya en el módulo `creative` de BMAD como lectura; las skills propias no copian su texto ni lo necesitan instalado.
- La revisión de fotogramas y de la voz ya existe. `quality-reviewer` mira la hoja que dibujó `scene-animator`, y la sesión principal lo
  anota con `mcc video frames --reviewed-by agent --sheet`. Nadie anota la hoja que ha dibujado.
- Topes: tres rondas de corrección por vídeo. Al agotarlas, el vídeo queda como está y se avisa a Miguel.
- **Verificado en CI, sin modelo:** campos, partes, herramientas, órdenes y archivos citados. **No se puede verificar en CI:** que el texto
  guíe bien al modelo ni que no obedezca a una web. Se prueba a mano en la PR, sin créditos: una pasada por papel con datos inventados,
  incluida una web con una orden maliciosa. La prueba con contenido real es de la historia 7.
- Dato: leído el 2026-12-25, sin `tools` un subagente hereda todas las herramientas, y la documentación no dice que `tools` admita
  `Bash(orden)`. Por eso 02.3 y 02.5 son obligatorias.
- `footage-editor` cita órdenes de E07. Si `mcc edl validate` no existe todavía, su PR espera a la historia 7.9 y esta historia no se cierra.
- Los esquemas `idea-proposal` y `fact-check` nacen aquí como archivos; los usan las órdenes de las historias 7 y 6.
- Assumption: `trend-scout` y `fact-checker` no ejecutan ni escriben nada. La arquitectura daba `mcc trends` al primero y `sources` al
  segundo; quitárselo separa la web de la ejecución. El arquitecto actualiza la tabla.
- Assumption: `creative-director` propone y no reparte: reparte la sesión principal.
- Assumption: `mcc skills lint` revisa todo `.claude/agents/`. Si BMAD instalara ahí los suyos, habría que distinguirlos por prefijo.
- Códigos nuevos: ninguno; se usa `SKILL_INVALID` (3), que nombra también subagentes. La lista de órdenes reservadas vive en el código.
- Ficheros que crea: `.claude/agents/`, las siete skills con su enlace y los dos esquemas. Cambia `src/mcc/cli/`, `AGENTS.md` (una línea),
  `CLAUDE.md` (una línea) y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
