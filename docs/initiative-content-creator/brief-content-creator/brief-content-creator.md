---
title: "miguixinfo-content-creator"
template: brief
label: "Product Brief"
version: 1.4.0
status: final
created: "2026-12-23"
updated: "2026-12-23"
sources:
  - docs/research/A-bmad-harness.md
  - docs/research/B-video-tools.md
  - docs/research/C-storage-publish-trends.md
---

# miguixinfo-content-creator

## Resumen ejecutivo

Un repositorio que convierte a un agente de programación (Claude Code primero, cualquier otro después) en un
estudio de contenido: le da proyectos separados, un cerebro que aprende, skills y subagentes creativos,
herramientas deterministas para crear y editar vídeo, conexiones con servicios externos y un pequeño panel
visual para revisar y pedir cambios. El código vive en GitHub; los medios nunca.

Nace de un sistema que ya funciona: desde el 22 de diciembre de 2026 publica a diario vídeos generados en
la cuenta de Instagram @gravedad.opcional (guion, voz de ElevenLabs, animación con HyperFrames, subida por
la API de Meta, cerebro con aprendizajes). Ese sistema está hecho de guiones sueltos en una carpeta
compartida. Este producto lo ordena, lo generaliza a varias cuentas y nichos, y añade el segundo gran caso
de uso: editar material real grabado con GoPro y móvil.

## Problema

- Miguel quiere crear contenido con IA para varias cuentas y nichos, y editar sus vídeos de viajes, pero no
  es editor ni creador de contenido: necesita que el conocimiento lo ponga el agente.
- Lo que hay hoy funciona para una cuenta y un formato. No distingue proyectos, vive en una carpeta sin
  control de versiones, no tiene tests, y cada herramienta nueva se añade a mano.
- Un agente sin arnés improvisa: repite errores, no recuerda lo aprendido, no verifica su trabajo y no tiene
  una forma segura de tocar material original ni de gastar dinero en servicios de pago.

## Solución

Un monorepo con seis piezas, todas extensibles sin tocar las demás:

1. **Núcleo y CLI (`mcc`)**: proyectos, cuentas, manifiestos de cada vídeo, estados, cola de publicación y
   medición. Es la única puerta: el agente, las tareas programadas y el panel llaman a la misma CLI.
2. **Almacén de contenido** fuera del repositorio, separado por proyecto, con sincronización opcional con la
   nube (Google Drive primero) mediante un backend intercambiable.
3. **Cerebro**: conocimiento general versionado en el repositorio (métodos, normas de cada red,
   herramientas) y conocimiento de cada proyecto en su almacén (nicho, voz, aprendizajes, resultados).
4. **Estudio de creación**: guion, voz, animación y montaje de vídeo generado, con revisión automática.
5. **Sala de edición**: ingesta de material real, proxies, análisis, lista de decisiones de edición
   (`edl.json`) que el agente escribe y un render determinista que la ejecuta; exportación para retocar a
   mano en un editor gratuito.
6. **Arnés de agentes**: skills estándar (Agent Skills), subagentes creativos, MCP, integraciones (ElevenLabs,
   Higgsfield y las que vengan) y un panel local para revisar, retocar y hablar con el agente.

## Qué lo hace distinto

- **Hecho para un agente, no para una persona con ratón.** Todo se puede hacer por CLI con salida JSON, y
  cada paso deja algo que el agente puede comprobar (hojas de fotogramas, tiempos, puntuaciones).
- **Aprende.** Cada vídeo publicado prueba una hipótesis y sus resultados vuelven al cerebro.
- **Coste cero primero.** Herramientas libres; lo de pago es opcional, pasa por un adaptador y exige un
  presupuesto confirmado.
- **No ata a un agente ni a un proveedor.** `AGENTS.md` y skills estándar; Claude Code es el primero.

## A quién sirve

- **Miguel**, desarrollador backend, único usuario. Trabaja desde su Mac y contesta decisiones desde el
  móvil. Quiere dirigir, no editar.
- **El agente** que opera el sistema, en dos sitios: en la nube (proyecto de Claude, contenido generado,
  tareas diarias) y en el Mac de Miguel (material real, que es grande y privado).

## Criterios de éxito

1. La rutina diaria de @gravedad.opcional funciona desde este repositorio y la carpeta antigua deja de usarse.
2. Dar de alta una segunda cuenta o un segundo nicho es crear un proyecto, sin tocar código.
3. Con una carpeta de clips de un viaje, el agente entrega un primer montaje revisable y aplica cambios
   pedidos en lenguaje natural sin tocar los originales.
4. Añadir una skill o una integración nueva es añadir una carpeta que pasa las comprobaciones.
5. Ningún archivo de medios ni secreto llega nunca a GitHub.
6. Miguel revisa, recorta y pide cambios desde el panel sin abrir una terminal.

## Alcance

**Dentro de v1**: las seis piezas anteriores con Instagram y YouTube como redes, Google Drive como nube,
ElevenLabs como voz, HyperFrames y ffmpeg como motores, y la migración de lo que ya existe.

**Fuera de v1**: TikTok automático (su API no lo permite para cuentas propias; como mucho borradores),
reencuadre con seguimiento de sujeto, igualado automático de color, ida y vuelta con editores gráficos,
servicio alojado o multiusuario, y cualquier generación de vídeo de pago activada por defecto.

## Decisiones de partida (PO, 2026-12-23)

Tomadas a partir de la investigación; cualquiera se puede revisar en la aprobación de la especificación.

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

## Visión

Un estudio personal en el que abrir un proyecto nuevo (una cuenta, un viaje, una serie) y decir qué se
quiere sea suficiente, y en el que cada vídeo deje al sistema un poco más listo que el anterior.
