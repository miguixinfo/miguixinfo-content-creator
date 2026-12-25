---
id: 6
type: story
title: "Los MCP se configuran sin claves ni gastos por la puerta de atrás"
parent: epic-integrations
covers: ["E09-REQ-09"]
okrs: []
invariants: ["INV-2", "INV-5"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3, 4]
refined: true
hitl: false
risk: medium
---

# Los MCP se configuran sin claves ni gastos por la puerta de atrás

## Description

Un MCP es un servidor que da herramientas nuevas al agente. Dos riesgos vienen con él: una clave escrita en `.mcp.json`, que está en git, y un
servidor que gasta dinero sin pasar por la puerta de presupuesto. En la nube, los servidores de `.mcp.json` se cargan sin preguntar.

Esta historia fija qué hace el repositorio con los MCP:

- **Qué ofrece:** ninguno. La herramienta se usa con la CLI `mcc`, desde cualquier agente.
- **Qué usa:** `.mcp.json` nace vacío. Solo admite servidores gratuitos, sin escritura externa y declarados en `integrations/`.
- **Los de pago:** los de ElevenLabs y Higgsfield nunca van en `.mcp.json`. Si Miguel conecta uno por su cuenta, un hook para cada llamada que no tenga
  permiso de gasto.

El mismo hook para las llamadas directas con `curl` a un servicio de pago: en la nube el proxy les pondría la clave.

## Requirements

- **E09-REQ-09 — MCP sin claves:** La configuración de MCP del repositorio debe usar variables de entorno u OAuth para
  las credenciales.
- **E09-REQ-09.1 — Clave escrita:** SI una cabecera, una variable, un argumento o la dirección de un servidor lleva una credencial escrita, ENTONCES
  `mcc integrations validate` debe fallar y nombrar el servidor y el campo sin repetir el valor.
- **E09-REQ-09.2 — Valor por defecto:** SI una credencial se escribe como `${VAR:-valor}`, ENTONCES `mcc integrations validate` debe fallar.
- **E09-REQ-09.3 — Servidor declarado:** SI un servidor de `.mcp.json` no corresponde a una integración que lo declare con la misma dirección, ENTONCES
  `mcc integrations validate` debe fallar.
- **E09-REQ-09.4 — Programa fijado:** SI un servidor se lanza con una orden sin versión exacta, ENTONCES `mcc integrations validate` debe fallar.
- **E09-REQ-09.5 — Sin red:** `mcc integrations validate` debe revisar los MCP sin conectarse a ninguno ni lanzarlo.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-5.16 — De pago fuera:** SI `.mcp.json` nombra un servidor de una integración que cobra, ENTONCES `mcc integrations validate` debe fallar.
- **INV-5.17 — MCP de pago sin permiso:** SI el agente llama a un MCP de pago declarado sin un permiso vigente, ENTONCES el hook debe bloquear la llamada.
- **INV-5.18 — Permiso de una llamada:** CUANDO `mcc integrations allow-mcp` concede un permiso, `mcc` debe contar antes el tope entero como gastado.
- **INV-5.19 — Un solo uso:** SI un permiso ya se usó o tiene más de 15 minutos, ENTONCES el hook debe bloquear la llamada.
- **INV-5.20 — Consulta gratuita:** DONDE una herramienta está en la lista de gratuitas de su integración, el hook debe dejarla pasar.
- **INV-5.21 — Llamada directa:** SI una orden de la terminal nombra un sitio de una integración que cobra y no es una orden de `mcc`, ENTONCES el hook debe
  bloquearla.
- **INV-5.22 — Lista ilegible:** SI el hook no puede leer la lista de una integración, ENTONCES debe bloquear las llamadas a un MCP con su nombre.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-5` — Gasto con presupuesto
- Must not change: lo que bloquea hoy el hook de git, ni los MCP que Miguel usa y no están declarados aquí: siguen pasando.
- Límite que se acepta: un hook solo lo ejecuta Claude Code, y un MCP de pago con un nombre no declarado pasa. La garantía es que `.mcp.json` no los
  lleva y que `mcc` solo paga por su puerta (AD-24).
- Fuera de alcance: crear un servidor MCP propio, conectar el de ElevenLabs o el de Higgsfield, y controlar los conectores personales de Miguel.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-09 | Servidor gratuito declarado, con `Bearer ${EJEMPLO_TOKEN}`; otro sin cabeceras, con OAuth | Pasan | Test sobre una copia |
| E09-REQ-09.1 | Clave inventada en `headers`, `env`, `args` y en la dirección | Código 3 con servidor y campo; la clave no sale | Test por caso |
| E09-REQ-09.2 | `${EJEMPLO_TOKEN:-abc123}` | Código 3 | Test |
| E09-REQ-09.3 | Servidor sin declarar, y declarado con otra dirección | Código 3 | Test por caso |
| E09-REQ-09.4 | `npx paquete`, `paquete@latest`, `paquete@^1.2`, `paquete@1.2.3` | Tres rechazados; pasa | Test con tabla |
| E09-REQ-09.5 | Servidor cuyo programa crea un archivo | El archivo no aparece; 0 conexiones | Test |
| INV-2 | `.mcp.json` real del repositorio | Vacío y válido | `make check` |
| INV-5, INV-5.16 | Dirección del MCP de ElevenLabs o de Higgsfield en `.mcp.json` | Código 3 | Test por caso |
| INV-5.17 | Evento con `mcp__higgsfield__generate_video`, y con `mcp__trello__read` | Código 2 con el motivo; código 0 | Test que lanza el hook |
| INV-5.18 | `allow-mcp --max-cost 1`, sin tope y con tope | Código 6; 1 contado como gastado y permiso creado | Test de CLI |
| INV-5.19 | Dos llamadas con un permiso; a los 16 minutos; dos a la vez | Pasa solo una; bloqueada; pasa solo una | Test con reloj fijo |
| INV-5.20 | Herramienta de saldo declarada como gratuita | Código 0 sin permiso | Test |
| INV-5.21 | `curl https://api.elevenlabs.io/…`, dentro de `bash -c`, `mcc voice take`, y un `git commit` que cita el sitio | Bloqueadas las dos primeras; pasan las otras | Test con tabla |
| INV-5.22 | `guard.json` roto y llamada a ese servidor y a otro | Bloqueada; pasa | Test |

Verify: Una clave escrita en `.mcp.json` hace fallar `gate`; el hook bloquea un MCP de pago sin concesión.

## References

- parent — docs/initiative-content-creator/tickets/epic-integrations/epic-integrations.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-24--un-arnés-portable-y-una-capa-fina-de-claude (AD-24)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#integraciones-e09
- research — docs/research/B-video-tools.md, secciones 7 y 8 (no crear un MCP propio; MCP de ElevenLabs y Higgsfield)
- stories — docs/initiative-content-creator/tickets/epic-repo-foundation/tickets/story-local-hooks.md (hook actual)
- docs — https://code.claude.com/docs/en/mcp (variables en `.mcp.json` y carga sin preguntar en la nube, leído el 2026-12-25)

## Notes

- Risk: medio, porque un hook demasiado estricto bloquea herramientas legítimas y uno flojo deja gastar. Comprobación adicional: la PR incluye la salida
  del hook con seis llamadas reales de una sesión, permitidas y bloqueadas.
- Tamaño: unas 900 líneas con tests, en dos PR: primero `.mcp.json` y su comprobación; después el hook y `allow-mcp`.
- **Rutas protegidas que esta historia pide:** `.claude/hooks/` (un programa nuevo) y `.claude/settings.json` (su registro para `mcp__.*` y para `Bash`).
  Miguel da el sí en la PR: un minuto y sin gasto.
- Cada integración con MCP o que cobra lleva `integrations/<id>/guard.json`: `mcp_url`, `mcp_servers[]` (nombres con los que se conoce), `free_tools[]` y
  `paid_hosts[]`. Es JSON porque el hook solo usa la biblioteca estándar y no puede leer YAML. `mcc integrations validate` comprueba que coincida con
  `integration.yaml`. Así, añadir un servicio sigue siendo añadir una carpeta.
- El nombre del servidor se compara sin mirar mayúsculas ni signos.
- `mcc integrations allow-mcp <id> --project <p> --tool <herramienta> --max-cost <n> [--execute]` pasa por la puerta de presupuesto, usa y cierra la
  concesión por el tope entero, y deja el permiso en `MCC_STATE_DIR`. Se cuenta entero porque nadie dice a `mcc` lo que costó. El hook lo consume con
  un renombrado, que solo gana uno.
- La unidad del MCP puede no ser la de la API: el de Higgsfield gasta créditos del plan (por verificar en el spike). Va declarada en `guard.json`.
- El hook tarda lo mismo que el de git: no lanza `mcc` ni `uv`.
- La CI no se conecta a ningún MCP. Se prueba con archivos y con los eventos que Claude Code entrega al hook, copiados sin datos personales.
- **Sitios que necesita:** ninguno. `api.elevenlabs.io` y `mcp.higgsfield.ai` solo se nombran.
- Dato: leído el 2026-12-25, una variable sin definir en `.mcp.json` se envía tal cual, `${VAR}`, con un aviso. Un servidor con `url` necesita `type`.
- Assumption: se rechaza toda cabecera de autenticación que no sea una variable, aunque no parezca una clave.
- Assumption: el bloque `mcp:` de `integration.yaml` pasa a `guard.json`. El arquitecto lo confirma.
- Assumption: la historia va también después de la 3, que crea `mcc integrations validate`.
- Códigos nuevos: ninguno. Se usan `INTEGRATION_INVALID` (3), `BUDGET_REQUIRED` (6) y los de la puerta.
- Ficheros que crea: `.mcp.json`, `.claude/hooks/paid_guard.py`, `integrations/{elevenlabs,higgsfield}/guard.json` y sus tests. Si la carpeta de
  Higgsfield no existe todavía, su archivo lo añade la historia 5. Cambia `.claude/settings.json`, `src/mcc/integrations/`, `pyproject.toml` (`mypy`),
  `CLAUDE.md` (una línea) y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
