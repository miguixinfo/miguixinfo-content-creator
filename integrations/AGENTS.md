# Instrucciones para `integrations/`

Cada servicio externo es una carpeta `integrations/<id>/`; `mcc integrations list` la descubre sin tocar el núcleo.

## Qué va en la carpeta

- `integration.yaml`, con todos los campos de [su esquema](../schemas/integration.schema.json). `id` es el nombre de la
  carpeta y el del servicio en los topes y en el libro de gasto. Copia la de [ElevenLabs](elevenlabs/integration.yaml).
- Si el servicio necesita código propio, `adapter.py`, y sus tests (`test_*.py`).
- Un generador de pago implementa `MediaGenerator` de `mcc.integrations.api`: `estimate` sin red ni ficheros, por exceso
  y con la fecha en que se leyó el precio; `submit` arma la petición de pago, `submitted` saca el número de la respuesta
  y `charged` dice lo que un rechazo cobró (o `None`). Para seguir el trabajo, `status` arma la consulta gratuita (un
  `GET` sin cuerpo; el número del proveedor es un dato y se codifica) y `progress` la entiende: `Progress` con
  `running`, `succeeded` o `failed` y el coste, `None` solo si la respuesta no lo nombra; ante una respuesta que no
  entiende, lanza. Nunca abre conexiones: enviar y consultar es del núcleo. Su test de contrato es una subclase de
  `GeneratorContract` (`tests/support/generation.py`).

- Si tiene servidor MCP o cobra, `guard.json` con todos los campos de [su esquema](../schemas/guard.schema.json):
  `mcp_url` o `mcp_command` (la dirección, o la orden entera con la que se lanza; `null` si no hay), `mcp_servers`
  (nombres con los que se conoce), `mcp_env` (nombres de las variables que se le pueden dar), `free_tools`,
  `paid_hosts` y `unit`. Si cobra, `paid_hosts` lleva todos sus
  `domains` y el sitio de `mcp_url`, y `unit` no es `null`; si es gratuito, van vacío y `null`, y el sitio de
  `mcp_url` está en `domains`. Copia el de [ElevenLabs](elevenlabs/guard.json).

## Qué no va

- Ningún valor de credencial: solo su nombre (`ref`, el `<REF>` de `MCC_SECRET_<REF>`).
- Comodines, puertos, rutas o direcciones IP en `domains` y `download_domains`: solo nombres de sitio exactos y públicos,
  como máximo 20 en cada lista.
- Medios, enlaces simbólicos ni código del núcleo.

Las carpetas que empiezan por `_` son plantillas y no se listan.

## Comprobación

`uv run mcc integrations validate` (parte de `make contracts`) lee cada carpeta sin ejecutarla:

- Un adaptador (todo `.py` salvo `test_*.py` y `conftest.py`) solo importa las fachadas `mcc.<módulo>.api` y la
  biblioteca estándar de `ALLOWED_STDLIB` (`mcc.integrations.domain.adapter_rules`): sin red, procesos, entorno ni
  ficheros (`open`), y sin tomar de un módulo admitido otro que no lo esté.
- Con `adapter`, un `test_*.py` de la carpeta importa de `tests/support/` la clase `…Contract` de su puerto y una
  clase `Test…` la hereda (en `conftest.py` no cuenta).

La misma orden revisa `.mcp.json` sin conectar ni lanzar nada. Solo admite servidores de integraciones gratuitas,
declarados en su `guard.json` con el mismo nombre y la misma dirección u orden, y no los de `publishing` o `storage`.
Las credenciales van como `${VAR}` (sin valor por defecto) u OAuth; en `env`, argumentos y cabeceras solo se escribe
`${VAR}` o un literal inofensivo (ver [decisiones](../docs/decisions.md)). Una orden solo puede ser `npx`, `uvx` o
`docker` con versión o `sha256` exactos; `guard.json` cumple las mismas reglas.
Un MCP de pago no va nunca en ese archivo.
