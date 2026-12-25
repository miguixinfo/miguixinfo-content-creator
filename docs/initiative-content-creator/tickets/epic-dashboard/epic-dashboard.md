---
type: epic
title: "Panel de control"
parent: initiative-content-creator
covers: ["CAP-10"]
okrs: ["OKR-6"]
invariants: ["INV-6", "INV-11", "INV-13"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: false
risk: high
---

# Panel de control

## Description

Una interfaz local para que Miguel revise, recorte y hable con el agente. Todo lo que hace pasa por `mcc`. Es la épica E10 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

Miguel revisa, recorta y pide cambios desde el navegador de su Mac, sin abrir una terminal.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-6 | **Dirección desde el panel**: Qué hace Miguel sin terminal | No hay panel | Ver y aprobar | Ver, aprobar, recortar y pedir un cambio | Una semana de revisión solo con el panel | Guion de aceptación hecho por Miguel, al cerrar E10 | S2, S3, S4, S5, S6, S7, S9 |

## Invariants

- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la
  publicación, ENTONCES `mcc` debe rechazar el envío.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E10-REQ-01 — Biblioteca:** El panel debe mostrar los vídeos de cada proyecto con su estado y su última versión.
- **E10-REQ-02 — Reproducción:** CUANDO Miguel abre un vídeo, el panel debe permitir saltar a cualquier instante.
- **E10-REQ-03 (OKR-6) — Misma puerta:** CUANDO Miguel aprueba, rechaza o recorta, el panel debe ejecutar la operación con
  `mcc`.
- **E10-REQ-04 (OKR-6) — Recorte:** CUANDO Miguel fija una entrada y una salida, el panel debe pedir una versión nueva con ese
  tramo.
- **E10-REQ-05 — Recorte no válido:** SI la salida no es posterior a la entrada, ENTONCES el panel debe rechazar el
  recorte.
- **E10-REQ-06 — Cambio sobre un tramo:** CUANDO Miguel pide un cambio, el panel debe enviar al agente el proyecto, el
  vídeo, la versión y el tramo.
- **E10-REQ-07 — Progreso:** MIENTRAS el agente trabaja, el panel debe mostrar sus mensajes y la operación en curso.
- **E10-REQ-08 — Permisos:** SI el agente pide un permiso, ENTONCES el panel debe esperar la respuesta de Miguel.
- **E10-REQ-09 — Solo local:** El panel debe escuchar solo en `127.0.0.1`.
- **E10-REQ-10 — Petición ajena:** SI una petición no trae una sesión válida o viene de otro origen, ENTONCES el panel
  debe rechazarla.
- **E10-REQ-11 — Agente no disponible:** SI el agente no responde, ENTONCES el panel debe mantener la revisión y el
  recorte.
- **E10-REQ-12 — Cambios externos:** CUANDO un vídeo cambia fuera del panel, el panel debe mostrar su estado nuevo sin
  reiniciarse.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S8** (spike) | ¿Qué pantallas, estados y pasos tendrá el panel? | — | — | — |
| **S1** (spike) | ¿Puede el panel usar el agente con la sesión de Miguel? | — | — | — |
| **S2** | Miguel ve todos sus vídeos en una página que solo existe en su Mac | E10-REQ-01, E10-REQ-09, E10-REQ-10 | INV-11, INV-13 | OKR-6 |
| **S3** | Miguel abre un vídeo y salta a cualquier instante | E10-REQ-02 | INV-13 | OKR-6 |
| **S4** | Miguel aprueba o rechaza desde la cola de revisión | E10-REQ-03, E10-REQ-12 | INV-6, INV-11, INV-13 | OKR-6 |
| **S5** | Miguel recorta un vídeo y obtiene otra versión | E10-REQ-03, E10-REQ-04, E10-REQ-05 | INV-11, INV-13 | OKR-6 |
| **S6** | Miguel pide un cambio con sus palabras sobre un tramo | E10-REQ-06, E10-REQ-07, E10-REQ-11 | INV-11, INV-13 | OKR-6 |
| **S7** | El agente pide permiso en pantalla y Miguel completa una revisión entera | E10-REQ-03, E10-REQ-08 | INV-6, INV-11, INV-13 | OKR-6 |
| **S9** | Miguel abre el panel en su móvil sin exponerlo a internet | E10-REQ-09, E10-REQ-10 | INV-6, INV-13 | OKR-6 |

## Done when

- Miguel completa UJ-5 sin terminal.
- Se alcanza al menos la banda aceptable de OKR-6: ver y aprobar.
- Una petición de otro origen o sin sesión se rechaza.
- En un proyecto que lo exige, ninguna orden escrita por un agente aprueba un vídeo sin la firma de Miguel.

## Boundaries

- Non-goal: acceso desde internet. El móvil queda fuera hasta que Miguel conteste a OQ-11; entonces, solo por red privada (historia 9).
- Non-goal: edición avanzada en el navegador; el recorte es de entrada y salida.
- Touch point: paquete de Claude Design en `docs/design/` — es especificación, no código; owner: Miguel.
- Touch point: `mcc sync pull` — trae los vídeos hechos en la nube; owner: epic-cloud-sync.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e10-cap-10
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-1, AD-9, AD-18, AD-19, AD-25, AD-26)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. `mcc video trim` se construye aquí, con el recorte del panel.
- Decision: 2026-12-25. El diseño es la primera pieza de la épica: nace la historia 8, un spike que va antes que todo el código. Sustituye a la entrega de Claude Design que esperaba la historia 2.
- Decision: 2026-12-25. El móvil va aparte, en la historia 9, para que las demás no esperen a OQ-11. Todas las pantallas se diseñan y se prueban también a 390 píxeles.
- Decision: 2026-12-25. La historia 4 pasa a `hitl: true` y la 7 lo conserva: Miguel registra su huella y hace la revisión completa. Suben a riesgo alto la 4, la 6 y la 7; a medio, la 3.
- Source conflict: Miguel quiere abrir el panel desde el móvil en su red; el PRD (E10-REQ-09, UJ-5 y OQ-11) lo deja solo en el Mac. La historia 9 cumple E10-REQ-09 al pie de la letra, porque el panel sigue escuchando en `127.0.0.1`, pero sigue `refined: false` hasta que Miguel cambie el límite.
- Open question: OQ-11, ¿necesita Miguel el panel en el móvil? Valor de trabajo: sí, después de la primera versión, solo por red privada y nunca público. La cierra Miguel.
- Open question: ¿en qué proyectos exige Miguel su huella para aprobar? Encenderla impide aprobar por el chat en ese proyecto. Valor de trabajo: en ninguno hasta que él lo diga. La cierra Miguel en la historia 4.
- Open question: ¿deja Miguel que el agente del panel use su plan de Claude? Valor de trabajo: sí, solo en su Mac y para él. La cierra Miguel en la historia 1, con las condiciones delante.
- Assumption: **la confirmación que un agente no puede fingir es una firma con clave de acceso** (Touch ID), ligada a la acción, el proyecto, el vídeo y la huella del render, de un solo uso y comprobada por `mcc`. La sesión del panel nunca basta. Responde a la pregunta (a) de la historia 2.7. No protege de quien reescriba el almacén o el propio `mcc`. El arquitecto la confirma.
- Assumption: la conversación usa el SDK de agentes, como dice AD-25, y cada petición se guarda antes en un buzón de `mcc` que cualquier agente puede leer. No se conecta a sesiones de la nube. La historia 1 dice si se mantiene.
- Assumption: el panel guarda sus trabajos y conversaciones en `MCC_STATE_DIR/dashboard/`. Es estado desechable del panel; el almacén solo lo escribe `mcc`. El arquitecto lo confirma.
- Assumption: se entra por `http://localhost`, porque una clave de acceso no admite una dirección IP. El servidor escucha en `127.0.0.1`.
- Assumption: las historias añaden órdenes que contracts-outline.md no nombra: `owner keys`, `register`, `remove`, `show`, `sign`, `list` y `discard`, `project set-owner-proof`, `edl trim`, `inbox add`, `list` y `close`; y campos nuevos en `video list` y `asset resolve`. El arquitecto las confirma.
- Assumption: Playwright, `axe-core`, ESLint, Prettier y `json-schema-to-typescript` son dependencias de desarrollo del panel. El arquitecto las añade a la pila.
- Dato: los trabajos `dashboard` y `dashboard-e2e` de la CI y el componente en `factory.yml` son rutas protegidas. Miguel los autoriza en la historia 2.
- Dato: el 2026-12-25 no se pudo leer `frontend-ci.yml@v1` desde la sesión que refinó la épica. La historia 2 lo comprueba antes de escribir sus órdenes.

### Preguntas para Miguel

Se pueden contestar desde el móvil. La primera desbloquea la historia 8; la segunda, la 9.

1. ¿Prefieres que el agente prepare el diseño en Claude Design y tú lo apruebes, o hacerlo tú con el encargo que te pase?
2. ¿Quieres el panel también en el móvil? Si es que sí: ¿te vale instalar una red privada, como Tailscale, en el Mac y en el teléfono? ¿Solo en casa o también fuera? Nunca quedaría público. (OQ-11)
3. ¿Lo pensamos primero para el móvil o para la pantalla del Mac? Mientras no lo digas, primero el móvil.
4. ¿En qué proyectos quieres que aprobar pida tu huella? Ahí ya no valdría aprobar por el chat.
5. ¿Tu Mac tiene Touch ID, y qué navegador usas?
6. ¿Te parece bien que el panel use tu plan de Claude en tu Mac para hablar con el agente?
7. La interfaz irá en español. ¿Hay algún panel o aplicación que te guste cómo se ve?
