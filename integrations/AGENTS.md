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
