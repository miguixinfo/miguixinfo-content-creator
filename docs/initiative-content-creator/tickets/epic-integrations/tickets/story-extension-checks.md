---
id: 3
type: story
title: "`gate` rechaza una ampliación mal declarada"
parent: epic-integrations
covers: ["E09-REQ-03", "E09-REQ-10"]
okrs: ["OKR-5"]
invariants: ["INV-2", "INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2]
refined: true
hitl: false
risk: medium
---

# `gate` rechaza una ampliación mal declarada

## Description

Añadir una carpeta es fácil, y por eso también lo es añadirla mal: sin decir que cobra, con código que se conecta a otro sitio o con una skill
de un desconocido que mañana puede cambiar. Esta historia hace que `gate` lo pare.

- **Integraciones.** `mcc integrations validate` revisa la declaración, el adaptador, los tests y la documentación de cada carpeta.
- **Skills.** `mcc skills lint` revisa además que toda skill de terceros esté fijada a un commit en `skills-lock.json`.
- **En cada PR.** Las dos órdenes forman parte de `make contracts`, que ya ejecutan `make check` y la CI.

El mensaje dice siempre la carpeta y el campo, para que el agente lo arregle sin adivinar.

## Requirements

- **E09-REQ-03 — Contrato incumplido:** SI una skill o integración no cumple su contrato, ENTONCES `gate` debe fallar e
  indicar el campo.
- **E09-REQ-03.1 — Todos los fallos:** CUANDO hay varias faltas, `mcc integrations validate` debe devolverlas todas en `data.problems[]`.
- **E09-REQ-03.2 — Nombre de la carpeta:** SI `id` no coincide con la carpeta, ENTONCES `mcc integrations validate` debe fallar.
- **E09-REQ-03.3 — Adaptador ausente:** SI `adapter` nombra un archivo o una función que no existe, ENTONCES `mcc integrations validate` debe fallar.
- **E09-REQ-03.4 — Importaciones permitidas:** SI un adaptador importa algo que no sea la biblioteca estándar permitida o una fachada
  `mcc.<modulo>.api`, ENTONCES `mcc integrations validate` debe fallar.
- **E09-REQ-03.5 — Red por el núcleo:** SI un adaptador importa un cliente de red, lanza procesos o lee variables de entorno, ENTONCES
  `mcc integrations validate` debe fallar.
- **E09-REQ-03.6 — Coste coherente:** SI una integración de pago no dice su unidad o su forma de calcular el coste, ENTONCES
  `mcc integrations validate` debe fallar.
- **E09-REQ-03.7 — Test de contrato:** SI una carpeta con adaptador no tiene un test que pase el contrato de su puerto, ENTONCES
  `mcc integrations validate` debe fallar.
- **E09-REQ-03.8 — Nunca se ejecuta:** `mcc integrations validate` nunca debe ejecutar el código que revisa.
- **E09-REQ-03.9 — Entrada inesperada:** SI hay en `integrations/` un archivo suelto no previsto o un enlace, ENTONCES `mcc integrations validate`
  debe fallar.
- **E09-REQ-10 — Terceros fijados:** SI una skill de terceros no está fijada a una versión o commit, ENTONCES `gate`
  debe fallar.
- **E09-REQ-10.1 — Commit completo:** SI la entrada de una skill en `skills-lock.json` no lleva origen y un commit de 40 cifras hexadecimales, ENTONCES
  `mcc skills lint` debe fallar.
- **E09-REQ-10.2 — Lista al día:** SI `skills-lock.json` nombra una skill que no está instalada, ENTONCES `mcc skills lint` debe fallar.
- **E09-REQ-10.3 — Sin atajos:** SI hay en `.claude/skills/` una entrada que no es el enlace a una skill de `.agents/skills/`, ENTONCES `mcc skills lint`
  debe fallar.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-11` — Todo por la CLI
- Must not change: lo que `mcc skills lint` ya comprueba en las skills `mcc-*`, ni el contenido de las skills de BMAD y su lista.
- Must not change: `.github/workflows/`. La comprobación entra por `make contracts`.
- Límite que se acepta: mirar las importaciones frena descuidos, no a quien quiera saltárselas. La defensa es la revisión de otro agente.
- Fuera de alcance: `.mcp.json` (historia 6), actualizar skills de terceros y juzgar si una skill es buena.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-03 | Se quita `cost` de una integración | `make contracts` falla; el mensaje nombra la carpeta y `cost` | Test que ejecuta la orden sobre una copia |
| E09-REQ-03.1 | Tres faltas en dos carpetas | Tres entradas con carpeta, campo y ruta | Test de CLI |
| E09-REQ-03.2 | `id: otro` | Código 3 con `id` | Test por caso |
| E09-REQ-03.3 | Archivo que falta; función que falta; ruta con `..` | Código 3 con `adapter` | Test por caso |
| E09-REQ-03.4 | `import requests`, `from mcc.voice.adapters…`, `from mcc.integrations.api import …` | Rechazado; rechazado; pasa | Test con tabla |
| E09-REQ-03.5 | `httpx`, `urllib.request`, `socket`, `subprocess`, `os`, `importlib`, `__import__(…)` | Rechazados con la línea | Test con tabla |
| E09-REQ-03.6 | `metered` sin `unit`, sin `estimate`, y `free` con precio | Código 3 con el campo | Test por caso |
| E09-REQ-03.7 | Carpeta sin tests, y con un test que no usa el contrato | Rechazadas | Test por caso |
| E09-REQ-03.8 | Adaptador que crea un archivo al importarse | El archivo no aparece | Test |
| E09-REQ-03.9 | `integrations/notas.txt` y una carpeta enlazada | Código 3 con la ruta | Test por caso |
| E09-REQ-10 | Skill nueva sin entrada en la lista | Código 3 con su nombre | Test sobre una copia |
| E09-REQ-10.1 | `commit: main`, commit corto y sin origen | Rechazados con el campo | Test por caso |
| E09-REQ-10.2, 10.3 | Entrada sobrante; carpeta real en `.claude/skills/` | Código 3 con la ruta | Test por caso |
| INV-2 | Clave inventada en un adaptador y en una declaración | Rechazada sin repetirla | Test que busca el valor |
| INV-11 | `integrations validate` y `skills lint` | Sobre válido y código de salida | Test de CLI común |
| Repositorio real | Las integraciones y las 26 skills de terceros de hoy | Código 0 | `make check` |

Verify: Quitar `cost` de una integración hace fallar `gate` y el mensaje nombra ese campo.

## References

- parent — docs/initiative-content-creator/tickets/epic-integrations/epic-integrations.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-23--extender-es-añadir-una-carpeta (AD-23)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#alta-y-comprobaciones
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (trabajo `contracts`)
- stories — docs/initiative-content-creator/tickets/epic-repo-foundation/tickets/story-skills-lint.md (reglas actuales de `mcc skills lint`)

## Notes

- Risk: medio, porque si deja pasar un adaptador que se conecta por su cuenta, el gasto se escapa de la puerta.
- Tamaño: unas 800 líneas con tests, en una o dos PR: primero integraciones, después skills.
- El adaptador se lee como texto y se mira su árbol de importaciones; no se importa. La lista de biblioteca estándar permitida es cerrada y vive en el
  código: datos, fechas, texto, `json`, `base64` y `hashlib`.
- La red la da `mcc.integrations.api` (historia 4), que solo deja llegar a los dominios declarados. Hasta que esa historia se integre, ninguna carpeta
  real tiene adaptador; los casos de esta historia son inventados.
- El contrato del puerto es una clase de tests común en `tests/support/`; «lo usa» se comprueba porque el test de la carpeta la importa y la hereda.
- En `skills-lock.json`, `computedHash` lo calcula el instalador de BMAD con un método que el repositorio no documenta. Se exige que conste y no se
  recalcula. Límite conocido: una skill de terceros editada a mano no se detecta aquí, solo en la revisión de la PR.
- `mcc integrations validate` no necesita almacén, red ni credenciales.
- Assumption: `mcc skills lint` sigue siendo una sola orden para skills propias y de terceros. Si la historia 8.5 ya está integrada, sus reglas de
  subagentes no cambian.
- Assumption: la prohibición de importar clientes de red concreta AD-23, que solo decía «dependencias ya presentes». El arquitecto la confirma.
- Códigos nuevos: ninguno. Integraciones: `INTEGRATION_INVALID` (3). Skills: `SKILL_INVALID` (3).
- Ficheros que cambia: `src/mcc/integrations/`, `src/mcc/cli/`, `Makefile` (`contracts`), `AGENTS.md` (una línea) y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
