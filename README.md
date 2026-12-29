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

## Preparar una máquina y comprobar el entorno

```bash
scripts/bootstrap.sh
```

Instala lo que falte (Python, dependencias, gitleaks, hooks y, si hay Node, las de `studio/`) y termina con `mcc doctor`. `git`, `make` y uv
deben estar ya en el sistema: si falta uv, el script se detiene y dice cómo instalar la versión fijada.

```bash
uv run mcc doctor --human
```

`mcc doctor` no usa la red. Lista cada comprobación del perfil (`--profile`, por defecto `core`: uv,
Python 3.13, git, lefthook, gitleaks y hooks; `studio`: ffmpeg, sus filtros, Node ≥ 22.19, Chrome —`MCC_CHROME_PATH` o los sitios habituales—,
`studio/node_modules` y, como aviso, el modelo que revisa la voz) y, si algo falla, la orden para instalarlo en tu
sistema. `make studio` prueba las composiciones en Chrome. Los tests de audio necesitan ffmpeg.
Si falta una herramienta obligatoria sale con código 7 (`TOOL_MISSING`). Los hooks sin instalar son solo un
aviso (`make hooks`).

El modelo de `mcc voice review` (unos 430 MB de las versiones de `k2-fsa/sherpa-onnx`) y el extra `review` los
instala `scripts/bootstrap.sh`. `make check` y `make hooks` lo conservan; un `uv sync` sin `--inexact` lo quita, y `uv sync --locked --extra review` lo recupera. La prueba
con el modelo real queda fuera de la CI: `MCC_LIVE_VOICE=<voz.json de la caché> uv run pytest -m live -s`.

La suite de Python se ejecuta además en macOS cada semana (flujo `macos-weekly`, también a mano), fuera de
`gate`.

## Comprobaciones

```bash
make check
```

Ejecuta lo mismo que el trabajo `python` de la CI: arquitectura, formato, reglas, tipos, esquemas
(`make contracts`), guarda de medios y tests con un mínimo del 80 % de cobertura en líneas y en ramas. En cada PR, el resultado `gate` falla si algún trabajo falla, se cancela o no se ejecuta, salvo `python`, `studio`,
`contracts`, `docs`, `dashboard` o `dashboard-e2e` saltados porque la PR no toca lo suyo (`scripts/ci_changes.py`). Fusionar no repite la CI en
`main`; el flujo `ci` se puede lanzar entero a mano.

## Guardas locales

```bash
make hooks
```

Instala gitleaks (versión fijada, con su suma comprobada, en `.venv/bin`) y los hooks de git de lefthook:

- `pre-commit`: formato de Python, guarda de medios (la misma de la CI) y secretos de lo preparado.
  Sin gitleaks el commit falla.
- `commit-msg`: Conventional Commits.
- `pre-push`: `make check`.

Claude Code tiene además un hook (`.claude/hooks/git_guard.py`) que bloquea `git add -f`,
`--no-verify` y `git push --force`. Solo ayuda: otros agentes no lo ejecutan y la garantía está en la CI.

## Almacén y configuración

Define `MCC_CONTENT_ROOT` con una carpeta que exista, admita escritura y esté **fuera de cualquier repositorio
git**. No tiene valor por defecto. `mcc` la rechaza con código 3 (`CONTENT_ROOT_MISSING`,
`CONTENT_ROOT_NOT_FOUND`, `CONTENT_ROOT_NOT_WRITABLE` o `CONTENT_ROOT_IN_GIT`) antes de escribir nada, y no
hay opción para saltarse la guarda. Las carpetas de trabajo siguen la misma regla de git, así que si guardas tu
carpeta personal en git tendrás que sacarlas de ella.

```bash
export MCC_CONTENT_ROOT="$HOME/mcc-content"
uv run mcc config show --human
```

`mcc config show` dice qué valor se usa y de dónde sale. Gana el primero de: opción (`--content-root`),
variable de entorno, `~/.config/mcc/config.toml` (claves `content_root`, `host_role`…) y valor por defecto.

| Variable | Uso | Por defecto |
|---|---|---|
| `MCC_CONTENT_ROOT` | Almacén de contenido | ninguno: obligatoria |
| `MCC_HOST_ROLE` | `cloud` o `local` | `local` |
| `MCC_HOST_ID` | Nombre de la máquina en eventos y gasto | se genera una vez y se guarda en `MCC_STATE_DIR` |
| `MCC_CREDENTIALS_MODE` | `proxy` en la nube | `keychain` |
| `MCC_STATE_DIR` | Índice y bloqueos | carpeta del sistema para la aplicación |
| `MCC_CACHE_DIR` | Modelos y segmentos | carpeta del sistema para la aplicación |
| `MCC_SCRATCH_DIR` | Trabajo temporal | carpeta temporal del sistema |
| `MCC_CHROME_PATH` | Navegador para revisar fotogramas | detección automática |
| `MCC_SECRET_<REF>` | Credencial en una máquina sin llavero; `config show` solo dice que existe | ninguno |

## Proyectos

```bash
uv run mcc project create viajes --kind footage --niche viajes --dry-run
uv run mcc project create viajes --kind footage --niche viajes
uv run mcc project list
uv run mcc project show viajes
uv run mcc project validate
```

El identificador va en `kebab-case` y `--kind` es `generated`, `footage` o `mixed`; el material `footage` queda como
`local_only`. Repetir la misma orden no cambia nada; el mismo identificador con otros datos sale con código 5.
`validate` nombra el archivo y el campo de cada manifiesto no válido, sin tocarlo.
