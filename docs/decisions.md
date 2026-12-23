# Decisiones

## Decisiones de partida (PO, 2026-12-23)

Copiadas del [brief](initiative-content-creator/brief-content-creator/brief-content-creator.md). Las precisiones
posteriores están en
[objeciones y matices](initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#objeciones-y-matices-a-d1-d11).

| # | Decisión | Motivo |
|---|---|---|
| D1 | La software factory no se aplica con Copier (su plantilla es Spring Boot + React), pero se adopta su método: constitución, `factory.yml`, una historia = una rama = una PR, check único `gate`, release-please, y sus flujos reutilizables de seguridad y de frontend. | Mismo control, pila distinta. |
| D2 | BMAD 7.3.0 fijado por etiqueta (módulos `core-tools`, `method`, `creative`), salida en `docs/`. | Es la versión vigente; fijarla evita cambios por sorpresa. |
| D3 | Núcleo en Python (uv) con arquitectura hexagonal comprobada por herramienta; panel en TypeScript (Hono + React/Vite); composiciones en Node (HyperFrames). | Las herramientas de medios son de Python y Node; el panel comparte lenguaje con el SDK del agente. |
| D4 | El almacén de contenido vive fuera del repositorio (`MCC_CONTENT_ROOT`); la herramienta se niega a arrancar si apunta dentro de un árbol de git. | Es la garantía principal de que los medios no llegan a GitHub. |
| D5 | Los archivos son la verdad; SQLite es un índice que se puede reconstruir. | Sincronizable, legible y sin servidor. |
| D6 | Sincronización con rclone, por proyecto, con `push` y `pull` que nunca borran. | Gratuito, y sirve para Drive, S3, OneDrive o un NAS. |
| D7 | Edición real con `edl.json` propio renderizado con ffmpeg; exportación de un solo sentido a OpenTimelineIO (Kdenlive). | Determinista y revisable; no hay formato estándar que además renderice. |
| D8 | Skills en `.agents/skills/` (estándar Agent Skills) enlazadas en `.claude/skills/`; lo específico de Claude queda en `.claude/`. | Portabilidad entre agentes. |
| D9 | El panel habla con el agente mediante el SDK de agentes de Claude, detrás de una interfaz, solo en `127.0.0.1`. | Uso personal y local; se puede cambiar de agente. |
| D10 | El sistema actual sigue publicando desde la carpeta compartida hasta que el nuevo lo releve con una prueba en paralelo. | No se rompe lo que funciona. |
| D11 | Documentación y textos para el usuario en español; identificadores de código en inglés. | Coherente con la factory y con las herramientas. |

## Decisiones posteriores

- 2026-12-23 — OQ-2 (Miguel): Claude integra cada PR cuando `gate` está en verde y otro agente la ha revisado;
  Miguel aprueba la especificación y los cambios de reglas.
- 2026-12-23 — Historia 2.2: `mcc config show` es, por ahora, la orden que usa el almacén: si no es válido sale con
  código 3, pero devuelve en `data` cada valor con su origen. Las carpetas de trabajo dentro de git dan también
  `CONTENT_ROOT_IN_GIT`, con la variable en `details`. Una carpeta sin bits de escritura no es escribible ni para
  root. En `doctor` el almacén no válido es un aviso, porque una máquina de desarrollo no tiene almacén.

## Resultados de spikes

Cada spike añade aquí su fecha, lo que se probó, el resultado y la decisión que sale de él. Todavía no hay
ninguno.
