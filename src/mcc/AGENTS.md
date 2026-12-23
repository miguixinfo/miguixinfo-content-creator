# Instrucciones para `src/mcc`

Lo común está en el [AGENTS.md](../../AGENTS.md) de la raíz. Aquí solo lo que cambia en el núcleo.

## Forma de un módulo

```text
mcc/<modulo>/
  domain/              # dataclasses y funciones puras; solo biblioteca estándar y mcc.shared.domain
  application/         # casos de uso y puertos (typing.Protocol)
  adapters/inbound/    # comandos Typer del módulo
  adapters/outbound/   # ficheros, HTTP, ffmpeg; aquí viven los modelos pydantic
  api.py               # fachada pública: lo único que otro módulo puede importar
  wiring.py            # construye los casos de uso con sus adaptadores; solo lo llama cli
```

## Reglas

- En la raíz de un módulo solo hay `domain/`, `application/`, `adapters/`, `api.py`, `wiring.py` e
  `__init__.py`, y todos son obligatorios; `tests/architecture` lo comprueba.
- `domain` es puro: ni terceros, ni ficheros, red o procesos.
- Un módulo solo importa módulos de una capa inferior, y solo su `mcc.<modulo>.api`. El orden está en la
  [regla de dependencias](../../docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#regla-de-dependencias).
- El núcleo nunca llama a un modelo de lenguaje.
- Cada comando escribe en stdout un único documento JSON con el sobre estándar; los registros van a stderr en
  NDJSON. `--human` cambia stdout a texto y ningún programa lo usa.
- Lo que publica, paga o escribe fuera devuelve el plan y solo actúa con `--execute`.
- Los procesos se lanzan con una lista de argumentos, sin *shell* y con límite de tiempo.
- `mypy` va en modo estricto. Los tests no usan red ni claves.
