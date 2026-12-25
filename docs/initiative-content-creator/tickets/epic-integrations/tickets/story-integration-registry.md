---
id: 2
type: story
title: "Una carpeta basta para añadir un servicio"
parent: epic-integrations
covers: ["E09-REQ-01", "E09-REQ-02", "E09-REQ-04"]
okrs: ["OKR-5"]
invariants: ["INV-2", "INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: ["1.9", "4.3"]
refined: true
hitl: false
risk: medium
---

# Una carpeta basta para añadir un servicio

## Description

Hoy el único servicio externo con adaptador es ElevenLabs, y está escrito dentro del núcleo. Para probar otro habría que tocar `src/mcc/`. Esta
historia crea el registro: cada servicio es una carpeta `integrations/<id>/` con un archivo que lo describe.

- **Declarar.** `integration.yaml` dice qué sabe hacer, qué credencial usa por su nombre, a qué sitios se conecta y si cobra.
- **Descubrir.** `mcc integrations list` lee las carpetas y dice cuáles se pueden usar en esta máquina, y por qué no las demás.
- **Comprobar.** `mcc doctor --integration <id> --online` dice si la red deja llegar a sus sitios. En la nube, muchos están cerrados hasta que
  Miguel los permite.

La primera carpeta es la de ElevenLabs. Describe lo que ya existe y no cambia cómo se pide una voz.

## Requirements

- **E09-REQ-01 — Declaración:** Cada integración debe declarar sus operaciones, credenciales, dominios y si cobra.
- **E09-REQ-01.1 — Declaración incompleta:** SI a `integration.yaml` le falta un campo obligatorio, le sobra uno o no cumple su esquema, ENTONCES
  `mcc` debe dejar fuera esa integración y nombrar el campo.
- **E09-REQ-01.2 — Dominios exactos:** SI un dominio lleva comodín, puerto, ruta, usuario o es una dirección IP, ENTONCES `mcc` debe rechazar la
  declaración.
- **E09-REQ-01.3 — ElevenLabs declarado:** La declaración de ElevenLabs debe coincidir con el servicio, la unidad, la credencial y el sitio que usa
  `mcc.voice`.
- **E09-REQ-02 (OKR-5) — Descubrimiento:** CUANDO se añade una carpeta de integración válida, `mcc` debe ofrecerla sin cambios
  en el núcleo.
- **E09-REQ-02.1 — Una rota no tapa a las demás:** SI una carpeta no es válida, ENTONCES `mcc integrations list` debe devolver las otras y un aviso
  con su ruta.
- **E09-REQ-02.2 — Listar no ejecuta:** `mcc integrations list` nunca debe cargar el código de una integración.
- **E09-REQ-02.3 — Solo del repositorio:** SI la carpeta es un enlace, o está fuera de un repositorio git o dentro del almacén, ENTONCES `mcc` no
  debe leerla.
- **E09-REQ-04 — Credencial ausente:** SI falta la credencial de una integración, ENTONCES `mcc` debe marcarla como no
  disponible sin afectar a las demás.
- **E09-REQ-04.1 — Clave del proxy:** DONDE el modo es `proxy` y no hay otra credencial, `mcc` debe marcar la credencial como `unknown` y la
  integración como disponible.
- **E09-REQ-04.2 — Otro sitio:** SI la integración no admite el papel de esta máquina, ENTONCES `mcc` debe marcarla como no disponible con el
  motivo `wrong_host`.
- **E09-REQ-04.3 — Sin red por defecto:** SI falta `--online`, ENTONCES `mcc doctor --integration` no debe usar la red.
- **E09-REQ-04.4 — Sitio cerrado:** CUANDO se usa `--online`, `mcc` debe decir de cada dominio si se alcanza, si lo cierra la red de la nube o si no
  contesta.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-2.10 — Nombre y no valor:** SI una declaración contiene algo con forma de credencial, ENTONCES `mcc` debe rechazarla sin repetirlo.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-11` — Todo por la CLI
- Must not change: `mcc voice take`, el puerto de voz, sus errores ni el libro de gasto.
- Must not change: `mcc doctor` sin las opciones nuevas.
- Reglas de seguridad: el código de una integración está en git y lo revisa otro agente. Nunca se carga del almacén ni de una carpeta de paso.
  La comprobación con red no llama a ninguna operación ni envía credenciales; en la nube el proxy puede añadir la suya.
- Fuera de alcance: rechazar en `gate` (historia 3), pedir algo a un servicio (historia 4), activar por proyecto y Higgsfield (historia 5), y los
  MCP (historia 6).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-01 | Carpeta de ejemplo con todos los campos | Sale con sus operaciones, credenciales, dominios y coste | Test de CLI en un repositorio temporal |
| E09-REQ-01.1 | Se quita cada campo obligatorio por turno; se añade uno con errata | Fuera de la lista, con el campo en el aviso | Test con tabla |
| E09-REQ-01.2 | `*.a.com`, `a.com:8080`, `a.com/x`, `u@a.com`, `10.0.0.1` | Rechazados | Test con tabla |
| E09-REQ-01.3 | Declaración real de ElevenLabs y constantes de la voz | Iguales; si cambia una, el test falla | Test sobre el repositorio |
| E09-REQ-02 | Copiar la carpeta de ejemplo en un repositorio limpio | Aparece; `git status` solo enseña esa carpeta | Test con git |
| E09-REQ-02.1 | Una carpeta con YAML roto y dos buenas | Dos en `items[]`, un aviso con la ruta; código 0 | Test de CLI |
| E09-REQ-02.2 | `adapter.py` que falla al importarse | La lista sale igual | Test de CLI |
| E09-REQ-02.3 | Carpeta enlazada; orden desde el almacén; orden sin repositorio | No se lee; `items[]` vacío o sin ella, con aviso | Test por caso |
| E09-REQ-04 | Dos integraciones, una sin credencial | `available: false`, `credential_missing`; la otra disponible | Test de CLI |
| E09-REQ-04.1 | Modo `proxy` sin variable ni llavero | `credential_status: unknown`, disponible | Test de CLI |
| E09-REQ-04.2 | `hosts: [local]` con `MCC_HOST_ROLE=cloud` | `wrong_host` | Test de CLI |
| E09-REQ-04.3 | `doctor --integration elevenlabs` | 0 conexiones | Test que cuenta conexiones |
| E09-REQ-04.4 | Servidor falso que da 404; proxy falso que rechaza el sitio; puerto cerrado | `reachable`; `blocked`, código 7 y pista para Miguel; `unreachable`, código 7 | Test por caso |
| INV-2, INV-2.10 | Clave inventada en `ref`, en `name` y en `license_note`; una variable con valor | Rechazadas sin repetirla; el valor no sale en stdout ni stderr | Test que busca el valor |
| INV-11 | `integrations list` y `doctor --integration` | Sobre válido y código de salida | Test de CLI común |

Verify: Añadir una carpeta de ejemplo hace que `mcc integrations list` la muestre, con el diff limitado a esa carpeta.

## References

- parent — docs/initiative-content-creator/tickets/epic-integrations/epic-integrations.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-23--extender-es-añadir-una-carpeta (AD-23)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#integraciones-e09
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#estructura-y-operación (carpeta `integrations/`)
- decisions — docs/decisions.md, «Historia 2.5» (forma de un nombre de credencial), «Historia 4.3» (orden de búsqueda) y SP-14
- docs — https://code.claude.com/docs/en/cloud-environments#allow-specific-domains (sitios permitidos, leído el 2026-12-25)

## Notes

- Risk: medio, porque es la base de la épica: un campo mal puesto aquí se arrastra a cada servicio nuevo.
- Tamaño: unas 900 líneas con tests, en dos PR. Orden de construcción:
  1. Esquema, lectura de carpetas, declaración de ElevenLabs y `integrations list`.
  2. `doctor --integration` y `--online`.
- Forma de `integration.yaml`:

  ```yaml
  schema_version: 1
  id: ejemplo                    # igual a la carpeta; es el servicio en los topes y en el libro de gasto
  name: Ejemplo
  kind: generation               # generation | speech | publishing | storage | trends | stock
  capabilities: [image.generate]
  adapter: "adapter.py:create"   # null si lo sirve el núcleo, como la voz
  credentials: [{ref: EJEMPLO, required: true}]
  domains: [api.ejemplo.com]
  download_domains: []           # sitios de donde baja resultados, sin credencial
  cost: {kind: metered, unit: usd, estimate: per_unit}   # free | metered; unknown si no se puede calcular
  hosts: [cloud, local]
  enabled_by_default: false
  license_note: "Qué se puede hacer con el resultado"
  terms_url: https://ejemplo.com/terms
  ```

- `mcc integrations list` devuelve `data.items[]` con lo declarado, `available`, `reasons[]` y `credential_status` (`present`, `missing`, `unknown`
  o `not_needed`). Los estados «disponible» y «no disponible» son los del PRD.
- `mcc doctor --integration <id> [--online]` hace un `GET` a la raíz de cada dominio, sin seguir redirecciones, sin leer el cuerpo y con 10 segundos.
  Cualquier respuesta del sitio es `reachable`. La pista para Miguel nombra el sitio y dice dónde se permite.
- **Sitios que necesita:** ninguno nuevo. `api.elevenlabs.io` ya se alcanza desde la nube (medido el 2026-12-25).
- Un sitio que tenga una credencial en **Network secrets** no hace falta añadirlo aparte a los permitidos. Los de descarga sí.
- Las carpetas que empiezan por `_` son plantillas y no se listan.
- `integrations/AGENTS.md` nace aquí, corto: qué va en la carpeta y qué no. La guía completa es de la historia 7.
- **Ruta protegida que esta historia pide:** `factory.yml`, para declarar el componente `integrations` con `make check`. Miguel da el sí en la PR.
- `ruff`, `mypy` y `pytest` deben mirar también `integrations/`. Dos carpetas tendrán un `adapter.py` cada una: hay que evitar que `mypy` los tome por
  el mismo módulo.
- Assumption: ElevenLabs lleva `adapter: null`. Su adaptador sigue en `mcc.voice`, como pide el límite de la épica.
- Assumption: el ejemplo `higgsfield-api` de los contratos pasa a `HIGGSFIELD`, con la forma que fijó la historia 2.5, y `proxy_injected` desaparece:
  lo decide la máquina, no la declaración. El arquitecto lo confirma.
- Assumption: `download_domains` y `terms_url` son campos nuevos. El arquitecto los confirma.
- Códigos nuevos: `HOST_UNREACHABLE` (7), `INTEGRATION_NOT_FOUND` (4) e `INTEGRATION_INVALID` (3; lo usa `doctor`, y `validate` en la historia 3).
  Aviso: `INTEGRATION_SKIPPED`.
- Ficheros que crea: `integrations/elevenlabs/`, `integrations/AGENTS.md` y `schemas/integration.schema.json`. Cambia `src/mcc/integrations/`,
  `src/mcc/cli/`, `Makefile`, `pyproject.toml` (sin tocar los contratos), `factory.yml`, su test, `AGENTS.md` (una línea),
  `schemas/error-codes.json` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
