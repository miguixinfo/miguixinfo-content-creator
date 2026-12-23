# miguixinfo-content-creator

Ecosistema para crear y editar contenido multimedia con agentes de IA: un arnés que da a un agente
(Claude Code u otro) proyectos, cerebro, skills, herramientas de vídeo e integraciones.

Estado: en construcción. La planificación BMAD vive en `docs/`.

Reglas del proyecto: [AGENTS.md](AGENTS.md), [constitución](docs/constitution.md),
[factory.yml](factory.yml) y [decisiones](docs/decisions.md).

El contenido (vídeos, audio, imágenes, material en bruto) **nunca** se guarda en este repositorio:
vive en un almacén local fuera del repo, sincronizable con la nube.

## Instalación

Requisitos: [uv](https://docs.astral.sh/uv/) y `make`. uv descarga Python 3.13 si no está instalado.

```bash
git clone https://github.com/miguixinfo/miguixinfo-content-creator.git
cd miguixinfo-content-creator
uv sync --locked
uv run mcc --version
```

`mcc` escribe en stdout un único documento JSON y los registros van a stderr en NDJSON. Con `--human`
escribe texto:

```bash
uv run mcc --version --human
```

## Comprobaciones

```bash
make check
```

Ejecuta lo mismo que el trabajo `python` de la CI: formato, reglas, tipos y tests con un mínimo del 80 %
de cobertura. En cada PR, el resultado `gate` falla si algún trabajo falla, se cancela o no se ejecuta.
