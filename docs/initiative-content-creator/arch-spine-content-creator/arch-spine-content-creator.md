---
title: "Arquitectura de miguixinfo-content-creator"
template: arch-spine
label: "Architecture Spine"
version: 1.0.0
status: final
created: "2026-12-23"
updated: "2026-12-23"
sources:
  - docs/initiative-content-creator/brief-content-creator/brief-content-creator.md
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
  - docs/research/A-bmad-harness.md
  - docs/research/B-video-tools.md
  - docs/research/C-storage-publish-trends.md
companions:
  - contracts-outline.md
  - migration-map.md
---

# Arquitectura de miguixinfo-content-creator

## Table of Contents

1. [Contexto e invariantes heredadas](#contexto-e-invariantes-heredadas)
2. [Paradigma y fronteras](#paradigma-y-fronteras)
3. [Fronteras con la IA y lo probabilístico](#fronteras-con-la-ia-y-lo-probabilístico)
4. [Invariantes y decisiones](#invariantes-y-decisiones)
5. [Convenciones de consistencia](#convenciones-de-consistencia)
6. [Pila](#pila)
7. [Estructura y operación](#estructura-y-operación)
8. [Flujos principales](#flujos-principales)
9. [Calidad, CI/CD y verificación](#calidad-cicd-y-verificación)
10. [Migración sin parar la publicación](#migración-sin-parar-la-publicación)
11. [Índice de contratos](#índice-de-contratos)
12. [Mapa de capacidades](#mapa-de-capacidades)
13. [Riesgos y pruebas previas](#riesgos-y-pruebas-previas)
14. [Decisiones aplazadas](#decisiones-aplazadas)
15. [Objeciones y matices a D1-D11](#objeciones-y-matices-a-d1-d11)
16. [Preguntas abiertas](#preguntas-abiertas)

## Contexto e invariantes heredadas

Este documento fija lo que dos historias construidas por separado podrían resolver de forma incompatible. El
detalle de cada épica va en su `arch-epic`. Parte del [brief](../brief-content-creator/brief-content-creator.md),
cuyas decisiones D1 a D11 son vinculantes, del [PRD](../prd-content-creator/prd-content-creator.md) (borrador del
2026-12-23) y de la investigación [A](../../research/A-bmad-harness.md), [B](../../research/B-video-tools.md) y
[C](../../research/C-storage-publish-trends.md). Los esquemas y contratos están esbozados en
[contracts-outline.md](contracts-outline.md).

**Fuentes de cada dato.** `[I]`: investigación. `[S]`: observado en el sistema actual, en producción. `[R]`:
consultado en PyPI, npm o la máquina de nube el 2026-12-23. `[M]`: de memoria, sin comprobar; la historia que
lo use debe comprobarlo antes.

### Lo que impone la realidad

| Hecho | Consecuencia | Fuente |
|---|---|---|
| El sistema actual publica a diario en @gravedad.opcional con API v25.0, usuario del sistema y subida directa a `rupload.facebook.com` | Se conserva ese flujo. No hace falta alojar el vídeo en una URL pública | [S] |
| La carpeta compartida de la nube es un montaje `fuse.rclone` | Los bloqueos de fichero, la creación exclusiva y los *append* entre máquinas no son fiables hasta probarlos (SP-13) | [R] |
| La nube tiene 4 núcleos, sin GPU, Python 3.13, Node 22, ffmpeg 6.1 con zimg, vidstab y libass; rclone no viene instalado | Generar vídeo cabe en la nube. Editar material real, no | [R] |
| La nube inyecta las claves de ElevenLabs y Meta en la petición, por destino | El programa nunca ve la clave: no puede exigir que exista ni validarla sin llamar | [S] |
| Los contenedores de nube son efímeros | Nada que deba perdurar vive fuera del almacén o de git | [S] |
| La credencial de Meta actual no tiene permiso `instagram_manage_insights` | Hoy solo se miden me gusta y comentarios; las visitas quedan vacías | [S] |
| Cada voz pagada está en `cache-voz/` con una clave derivada del texto y los ajustes | Cambiar la fórmula de la clave obliga a pagar de nuevo | [S] |

### Decisiones heredadas

D1 (método de la factory), D2 (BMAD 7.3.0), D3 (Python, TypeScript, Node), D4 (almacén fuera de git), D5
(ficheros como verdad), D6 (rclone sin borrar), D7 (`edl.json`), D8 (Agent Skills), D9 (panel local), D10
(relevo en paralelo) y D11 (idioma). Cada AD de abajo las concreta. Los matices están en
[su sección](#objeciones-y-matices-a-d1-d11).

### Objetivos e invariantes del PRD

| Del PRD | Límite que condiciona el diseño | Lo sostienen |
|---|---|---|
| Relevo de la rutina (OKR-1) | Aceptable 7 días, bueno 14 | AD-13, 14, 15, 28 |
| Alta sin código (OKR-2) | Aceptable vídeo aprobado, bueno publicado en su cuenta; `git diff` vacío | AD-10, 13, 17 |
| Aprendizaje cerrado (OKR-3) | Hipótesis y medición del día 7 en todo vídeo | AD-21, 22 (depende de OQ-14) |
| Del viaje al montaje (OKR-4) | Aceptable primer montaje; bueno 5 cambios, cada uno en su versión | AD-18, 19, 20 |
| Ampliación por carpeta (OKR-5) | Aceptable una skill; bueno skill e integración, sin tocar el núcleo | AD-23, 24 |
| Dirección desde el panel (OKR-6) | Aceptable ver y aprobar; bueno recortar y pedir un cambio | AD-1, 18, 25 |
| Medios, secretos y almacén fuera de git (INV-1, 2, 3) | Pasa o no pasa | AD-5, 10, 27 |
| Originales intactos (INV-4) | Pasa o no pasa | AD-20 |
| Gasto y publicación autorizados, pausa (INV-5, 6, 8) | Pasa o no pasa | AD-11, 15 |
| Una sola vez (INV-7) | Pasa o no pasa | AD-13, 14 |
| Fuente, fecha y etiqueta de IA (INV-9, 10) | Pasa o no pasa | AD-9, 14 |
| Todo por la CLI, sincronizar no borra, aislamiento (INV-11, 12, 13) | Pasa o no pasa | AD-1, 3, 12, 29 |

## Paradigma y fronteras

**Monolito modular con arquitectura hexagonal por módulo, accionado por una CLI sin demonio.** Todo cambio de
estado pasa por `mcc`. El agente, las tareas programadas y el panel son clientes del mismo binario. No hay
servidor, cola externa ni base de datos: hay ficheros, un índice desechable y procesos que empiezan y acaban.

```mermaid
flowchart TB
  subgraph clientes["Clientes"]
    AG["Agente (skills y subagentes)"]
    CRON["Tarea programada (nube o Mac)"]
    PANEL["Panel (Hono + React)"]
  end
  CLI["mcc: única puerta (JSON)"]
  subgraph nucleo["Núcleo Python: src/mcc"]
    MODS["Módulos hexagonales"]
  end
  STUDIO["studio/ (Node, HyperFrames)"]
  TEL["tools/gopro-telemetry (Node)"]
  STORE[("Almacén de contenido<br/>MCC_CONTENT_ROOT")]
  IDX[("Índice SQLite<br/>desechable, en disco local")]
  EXT["ElevenLabs, Meta, YouTube,<br/>rclone, ffmpeg, Gyroflow"]
  AG --> CLI
  CRON --> CLI
  PANEL --> CLI
  PANEL -. "AgentRunner (SDK)" .-> AG
  CLI --> MODS
  MODS --> STORE
  MODS --> IDX
  MODS --> STUDIO
  MODS --> TEL
  MODS --> EXT
```

### Módulos del núcleo

| Módulo (`mcc.<nombre>`) | Es dueño de | Puertos de salida principales | Épica |
|---|---|---|---|
| `shared` | Identificadores, reloj, errores, sobre JSON, tipos de evento, cliente HTTP, ejecución de procesos | `Clock`, `HttpClient`, `ProcessRunner`, `HealthCheck` | E01 |
| `workspace` | Proyectos, cuentas, vídeos, máquina de estados del vídeo, eventos, configuración, índice | `ManifestStore`, `EventLog`, `Index` | E02 |
| `media` | Sondeo, transcodificación básica, sonoridad, hojas de fotogramas | `MediaProbe`, `MediaTranscoder` | E02 (sondeo), E04 |
| `integrations` | Registro de integraciones, credenciales, puerta de presupuesto, libro de gasto | `CredentialResolver`, `SpendLedger`, `MediaGenerator` | E04 (credenciales y gasto), E09 (registro completo) |
| `storage` | Estado, subida y bajada con la nube | `StorageBackend` | E06 |
| `voice` | Voz, tomas, caché, tiempos y revisión de titubeos | `SpeechSynthesizer`, `TakeReviewer`, `VoiceCache` | E04 |
| `studio` | Guion, composición, revisión de fotogramas y versiones renderizadas de vídeo generado | `CompositionRenderer`, `FrameSampler` | E04 |
| `editing` | Ingesta, análisis, `edl.json`, render de material real y exportación OTIO | `TelemetryExtractor`, `Transcriber`, `Stabilizer`, `TimelineExporter` | E07 |
| `publishing` | Publicaciones, su máquina de estados, cola y adaptadores de red | `Publisher` | E05 |
| `metrics` | Mediciones de cada publicación | `MetricsSource` | E05 |
| `brain` | Conocimiento de dos niveles, índice, comparación y grado de certeza | `KnowledgeStore` | E03 |
| `trends` | Señales de tendencia con fuente y fecha | `TrendSource` | E08 |
| `migration` | Importador del sistema antiguo. Se borra tras el relevo | (lee ficheros) | E02 a E05 |
| `cli` | Cableado de adaptadores (raíz de composición) y `doctor`, que reúne los `HealthCheck` de cada módulo | ninguno | E01 |

El ejecutor del agente (`AgentRunner`) vive en el panel, en TypeScript, y no en el núcleo: el núcleo nunca
llama a un modelo de lenguaje.

### Regla de dependencias

Un módulo puede importar solo módulos de una fila inferior, y solo su fachada `mcc.<modulo>.api`:

```text
cli
migration
brain | trends
metrics
publishing
studio | editing
voice
integrations | storage | media
workspace
shared
```

Dentro de cada módulo:

```text
mcc/<modulo>/
  domain/              # dataclasses y funciones puras; solo biblioteca estándar y mcc.shared.domain
  application/         # casos de uso y puertos (typing.Protocol)
  adapters/inbound/    # comandos Typer del módulo ("in" es palabra reservada en Python)
  adapters/outbound/   # ficheros, HTTP, ffmpeg; aquí viven los modelos pydantic
  api.py               # fachada pública: lo único que otro módulo puede importar
  wiring.py            # construye los casos de uso con sus adaptadores; solo lo llama cli
```

## Fronteras con la IA y lo probabilístico

El agente decide qué contar y cómo se ve. El código decide si es válido, si se paga y si se publica.

| Paso | Quién | Comprobación determinista | Si falla |
|---|---|---|---|
| Tema, guion, texto | Agente | Esquema del guion, longitud, fuentes anotadas | Se corrige; el vídeo no avanza |
| Escenas animadas | Agente | Composición carga sin errores JS, duración exacta, hoja de fotogramas | Se corrige; no se renderiza |
| Voz | ElevenLabs | Revisión con el modelo CTC, tope de 3 tomas | Cambiar la frase o la voz |
| Decisiones de montaje | Agente (`edl.json`) | Esquema, rangos dentro de la fuente, sin huecos | Se rechaza el EDL completo |
| Aprobar | Miguel, o autorización permanente registrada | Huella de la versión aprobada | No se programa |
| Publicar | Código | Reglas de la red, duplicados, límites, pausa | Sin reintento ciego |
| Aprender | Código compara, agente interpreta | Umbrales de muestra del cerebro | Queda en `hipotesis` |

- **Contenido externo es dato, no instrucción.** Webs, comentarios, tendencias y transcripciones entran como
  JSON con campo `source`. El subagente que lee la web no tiene herramientas para publicar, pagar ni escribir
  fuera de `trends/`.
- **Modelos.** Los subagentes declaran un nivel (`opus`, `sonnet`), nunca un identificador con fecha.
- **Topes de bucle.** Tres tomas por voz, tres rondas de corrección por vídeo y `maxTurns` en cada subagente. Al
  agotarse, el vídeo queda como está y se avisa a Miguel.
- **Sin IA disponible.** `mcc queue tick` publica lo ya programado y, si la cuenta lo permite, un vídeo de
  reserva aprobado. No necesita agente.
- **Privacidad.** Las hojas de fotogramas y transcripciones de material real que mira el agente salen hacia el
  proveedor del modelo. Los originales y los proxies no salen del Mac. Requiere la conformidad de Miguel (OQ-15).

### Subagentes

Viven en `.claude/agents/`. Cada uno recibe las herramientas mínimas.

| Subagente | Nivel | Hace | No puede |
|---|---|---|---|
| `creative-director` | opus | Elige tema, formato e hipótesis; reparte el trabajo | Publicar |
| `scriptwriter` | opus | Escribe guion y texto de la publicación | Pagar, publicar |
| `scene-animator` | opus | Escribe escenas y las corrige con la hoja de fotogramas | Publicar |
| `footage-editor` | opus | Escribe `edl.json` a partir de hojas, transcripción y puntuaciones | Tocar `raw/` |
| `fact-checker` | sonnet | Contrasta cada dato en dos fuentes | Escribir en el almacén salvo `sources` |
| `trend-scout` | sonnet | Busca tendencias y devuelve señales | Ejecutar comandos salvo `mcc trends` |
| `quality-reviewer` | sonnet | Revisa hojas, tomas y texto contra una lista | Modificar lo que revisa |

Publicar no es un subagente: es `mcc queue tick`.

## Invariantes y decisiones

Formato: a quién obliga, qué divergencia evita, la regla y el motivo. `[ADOPTED]` indica que viene del brief o
del sistema actual.

### AD-1 — Una sola puerta: la CLI `mcc` [ADOPTED]
- **Binds:** all
- **Prevents:** que agente, panel y tareas escriban estados distintos.
- **Rule:** Solo `mcc` escribe manifiestos, estados, eventos, gasto y publicaciones. El agente edita
  directamente solo los ficheros creativos: guion, escenas, `edl.json` y fichas Markdown del cerebro. Tras
  editarlos ejecuta el comando `validate` de ese fichero. El panel no abre SQLite ni manifiestos.
- **Why:** un solo sitio con validación, y clientes intercambiables. Descartado: biblioteca importable por
  cada cliente (el panel es TypeScript) y servidor HTTP permanente (otro proceso que mantener vivo).

### AD-2 — Hexagonal por módulo, comprobada en CI [ADOPTED]
- **Binds:** all
- **Prevents:** dependencias circulares y lógica de negocio dentro de adaptadores.
- **Rule:** Se cumple la [regla de dependencias](#regla-de-dependencias). `import-linter` la comprueba con tres
  grupos de contratos: capas entre módulos, capas dentro de cada módulo e importaciones prohibidas (nada de
  terceros en `domain`; nada de `typer`, `httpx` ni `subprocess` en `application`; `adapters.inbound` y
  `adapters.outbound` no se importan entre sí). Un test, `tests/architecture/test_modules.py`, comprueba que
  todo módulo tiene la forma estándar y que solo se importa su `api`. Es el equivalente de
  `HexagonalArchitectureTest`.
- **Why:** las reglas las hace cumplir el build. Descartado: revisión manual; un único hexágono global (los
  puertos de vídeo y publicación acabarían mezclados).

### AD-3 — Contrato de la CLI
- **Binds:** all
- **Prevents:** que cada comando invente su salida.
- **Rule:** `mcc` está hecha con Typer. Cada comando escribe en stdout **un solo documento JSON** con el sobre
  estándar. Los registros y el progreso van a stderr, en NDJSON. `--human` cambia stdout a texto y ningún
  programa lo usa. Los códigos de salida están en
  [contracts-outline.md](contracts-outline.md#códigos-de-salida-e01). El sobre no cambia según haya terminal o
  no.
- **Why:** el agente y el panel analizan siempre lo mismo. Descartado: Cyclopts (menos conocido), argparse
  (más código por comando), detectar terminal (el mismo comando daría dos formatos).

### AD-4 — Lo que sale al exterior se planifica por defecto
- **Binds:** E04, E05, E06, E08, E09
- **Prevents:** que unos comandos actúen por defecto y otros simulen.
- **Rule:** Un comando que publica, paga, escribe en un servicio externo o cambia ficheros por `pull` devuelve el
  plan y no actúa, salvo con `--execute`. Un comando que solo escribe en el almacén actúa por defecto y admite
  `--dry-run`. Repetir un comando ya completado devuelve `ok: true` y `data.changed: false`.
- **Why:** una regla que el agente puede recordar, y repetir es seguro.

### AD-5 — El almacén nunca está dentro de git [ADOPTED]
- **Binds:** all
- **Prevents:** medios o datos privados en GitHub.
- **Rule:** `MCC_CONTENT_ROOT` es obligatoria y no tiene valor por defecto. Antes de cualquier comando que use
  el almacén, `workspace` resuelve los enlaces simbólicos y sale con código 3 y `CONTENT_ROOT_IN_GIT` si la
  ruta o un antecesor contiene `.git` (carpeta o fichero), o si la ruta contiene el propio repositorio. La
  misma guarda se aplica a `MCC_STATE_DIR`, `MCC_CACHE_DIR` y `MCC_SCRATCH_DIR`. No existe opción para saltarla.
- **Why:** es la garantía principal; `.gitignore`, hooks y CI son la segunda línea.

### AD-6 — El índice SQLite es local y desechable
- **Binds:** E02, E03, E05, E10
- **Prevents:** corrupción por SQLite sobre un montaje de red, y datos que solo existen en el índice.
- **Rule:** El índice vive en `MCC_STATE_DIR/index-<store_id>.sqlite`, en disco local y **nunca en el almacén**.
  `mcc index rebuild` lo recrea entero desde los ficheros. Si falta o su versión no coincide, se reconstruye
  solo. Borrarlo nunca pierde información. Solo `workspace` lo abre.
- **Why:** la investigación ya avisa de no sincronizar la base viva, y el almacén de la nube es un montaje rclone.

### AD-7 — Escrituras atómicas con revisión; sin bloqueos entre máquinas
- **Binds:** all
- **Prevents:** manifiestos a medias y cambios pisados en silencio.
- **Rule:** Todo manifiesto que escribe `mcc` lleva `schema_version` y `revision`. Los ficheros creativos (AD-1)
  no llevan `revision`: se identifican por su huella. `ManifestStore` escribe un temporal en la misma carpeta, lo
  valida y lo renombra con `os.replace`. Si la `revision` en disco no es la leída, sale con código 5 y
  `REVISION_CONFLICT`. Dentro de una máquina se serializa con un bloqueo en `MCC_STATE_DIR`. Entre máquinas
  **ninguna regla de corrección depende de un bloqueo de ficheros**: se usa ejecutor único (AD-13) y conflicto
  explícito (AD-12). Cada cambio de estado añade una línea a `events/<yyyymmdd>-<host_id>.jsonl`; cada máquina
  escribe solo su fichero. El manifiesto manda; los eventos explican.
- **Why:** `os.replace` ya se usa sobre ese montaje; la exclusión mutua no está demostrada. Descartado: event
  sourcing (reconstruir estado desde ficheros sincronizados es frágil).

### AD-8 — Esquemas generados desde el código y versionados
- **Binds:** all
- **Prevents:** que Python, TypeScript y las skills entiendan campos distintos.
- **Rule:** Los modelos pydantic de `adapters/outbound` son la fuente. `mcc schema export` genera
  `schemas/*.schema.json`, que se versiona. El panel genera sus tipos desde ahí. CI regenera y falla si hay
  diferencias. Un campo nuevo opcional no cambia `schema_version`; cualquier otro cambio la sube y añade un
  migrador `vN → vN+1` con test. Un lector acepta versiones anteriores y rechaza posteriores con
  `SCHEMA_TOO_NEW`. Los campos desconocidos se conservan al reescribir.
- **Why:** es el patrón code-first con contrato versionado de la factory. El dominio usa dataclasses, no pydantic.

### AD-9 — Dos máquinas de estados, y la aprobación va ligada a una huella
- **Binds:** E02, E04, E05, E07, E10
- **Prevents:** publicar una versión distinta de la aprobada, y mezclar el estado del vídeo con el de cada red.
- **Rule:** Vídeo y publicación tienen máquinas separadas ([tablas](#máquinas-de-estados)). Una aprobación
  guarda `render_id`, `sha256`, quién y cuándo. `publishing` compara la huella justo antes de publicar y sale
  con código 5 si no coincide. Un render final nuevo devuelve el vídeo a `review`. Un vídeo generado no se puede
  programar sin etiqueta de IA (INV-10), ni un dato entra en `facts[]` sin fuente y fecha (INV-9).
- **Why:** un vídeo puede ir a varias cuentas, y el panel crea versiones nuevas al recortar.

### AD-10 — Las credenciales se resuelven, no se leen
- **Binds:** E04, E05, E06, E08, E09
- **Prevents:** claves en ficheros, y código que falla en la nube porque no ve la clave.
- **Rule:** `account.yaml` y los manifiestos de integración guardan solo un `credential_ref`. El
  `CredentialResolver` lo busca en orden: variable `MCC_SECRET_<REF>`, llavero del sistema, modo proxy. El modo
  se activa con `MCC_CREDENTIALS_MODE=proxy`, que solo se define en la nube. Devuelve `Secret` o
  `ProxyInjected`. Con `ProxyInjected` el adaptador **envía la petición sin cabecera de autenticación**. La
  ausencia de clave en modo proxy es un aviso, no un error; un 401 o 403 real da código 8 y `AUTH_REJECTED`.
  Los adaptadores usan HTTP directo, no SDK que exijan una clave. `Secret` no se serializa ni se registra.
- **Why:** es lo que ya funciona. Límite conocido: el proxy inyecta por destino, así que dos cuentas de Meta
  deben colgar del mismo usuario del sistema (SP-1).

### AD-11 — Nada de pago sin pasar por la puerta de presupuesto
- **Binds:** E04, E08, E09
- **Prevents:** gasto por bucles del agente, y dos formas de contar el gasto.
- **Rule:** Todo adaptador con `cost.kind: metered` recibe un `BudgetGrant` como argumento obligatorio; sin él no
  hay método que llamar. `integrations` lo concede tras estimar el coste y comprobar los topes diario y mensual
  del proyecto. Reserva antes de llamar y liquida después con el coste real. Un tope es permanente
  (`standing`, en `project.yaml`) o puntual (`mcc budget approve <quote_id>`). Sin tope vigente sale con código
  6 y el `quote_id`. Un resultado de caché cuesta 0 y no pide concesión. Un MCP de pago **no** va en `.mcp.json`:
  se saltaría esta puerta. Se activa a mano en el ámbito de usuario y un hook lo filtra (AD-24).
- **Why:** `.mcp.json` se carga sin preguntar en la nube y en el SDK. Topes iniciales heredados de la rutina:
  1.000 créditos al día y 15.000 al mes de ElevenLabs.

### AD-12 — Sincronizar es copiar con detección de conflictos
- **Binds:** E06, E10
- **Prevents:** que `push` pise en la nube un manifiesto más nuevo.
- **Rule:** `StorageBackend` compara tres estados: local, remoto y base (lo visto en la última sincronización,
  en `.mcc/sync/` de cada réplica). `push` y `pull` transfieren solo ficheros nuevos o cambiados en un único
  lado. Un fichero cambiado en ambos es un conflicto: no se transfiere, se lista y la orden sale con código 5.
  `mcc sync resolve <ruta> --keep local|remote` lo cierra. Sin base, un contenido distinto es conflicto. Todo
  fichero reemplazado se guarda antes en `_versions/<fecha>/` del destino. `push` y `pull` nunca borran.
  `mcc sync cleanup` puede llevar a la papelera de la nube renders ya publicados, solo con la lista exacta
  confirmada por Miguel en esa ejecución y con la copia local comprobada. `library/raw/` usa `--immutable`. No se sincroniza con un render en curso en ese proyecto.
- **Why:** `rclone copy` no borra, pero sí sobrescribe. Descartado: `bisync` por defecto ("úsese con cuidado").

### AD-13 — Un solo ejecutor por cuenta
- **Binds:** E05, E06, E10
- **Prevents:** publicar dos veces desde la nube y el Mac.
- **Rule:** `account.yaml` declara `publishing.runner: cloud | local` y `publishing.enabled`. `mcc` ejecuta
  publicaciones y mediciones solo si `MCC_HOST_ROLE` coincide con `runner`; si no, sale con código 5 y
  `NOT_THE_RUNNER`. Además, `commit` exige `enabled: true`. Con `enabled: false` se puede ensayar `prepare` y
  medir. Otra máquina puede aprobar y programar, pero esos cambios llegan al ejecutor por la sincronización.
- **Why:** es la exclusión más simple que no depende del montaje. El relevo del sistema antiguo usa el mismo
  interruptor.

### AD-14 — Publicar en dos fases y sin reintentar la segunda [ADOPTED]
- **Binds:** E05
- **Prevents:** publicaciones dobles tras un corte.
- **Rule:** El puerto `Publisher` separa `prepare` (sube; reversible; se repite hasta 5 veces) de `commit` (hace
  público; **nunca se reintenta solo**). Antes de `commit`, `publishing` escribe `publishing` con `attempt_id`,
  vuelve a leer el fichero tras la espera medida en SP-13, comprueba que el intento es suyo y consulta las
  últimas publicaciones de la cuenta. Si la respuesta de `commit` se pierde, la publicación **sigue en
  `publishing`** con `outcome: unknown` en ese intento, y la orden sale con código 9. Mientras exista un intento
  así, nadie la reenvía. Solo `mcc publish reconcile` lo cierra, mirando la red. La misma huella de
  vídeo no se publica dos veces en la misma cuenta.
- **Why:** generaliza lo que hace hoy `publicar_instagram.py` con `enviado`.

### AD-15 — Cola sin demonio
- **Binds:** E05
- **Prevents:** un planificador distinto en la nube y en el Mac.
- **Rule:** La cola son las publicaciones en estado `scheduled`; no existe un fichero de cola. `mcc queue tick
  --account <id> --execute` publica como mucho una vencida y termina. Es seguro ejecutarla en cualquier momento.
  No publica si el proyecto está en pausa, si existe el fichero `PAUSE` de la raíz, si no hay autorización
  vigente, o si se alcanza `max_per_day`. Una publicación con más retraso que `stale_after_h` (20 por defecto)
  vuelve a `draft` y pide hora nueva. Quién la llama es externo: tarea programada de Claude en la nube, `launchd`
  en el Mac.
- **Why:** conserva las reglas de `cola.py`. Descartado: APScheduler o un servicio (los contenedores mueren).

### AD-16 — La caché de voz y los tiempos son contratos congelados
- **Binds:** E04
- **Prevents:** volver a pagar voces y descolocar escenas existentes.
- **Rule:** La clave de caché conserva la fórmula actual byte a byte: `<voz>-` y los 16 primeros caracteres del
  SHA-256 de `[voice_id, cuerpo]` serializado con claves ordenadas, sin el texto vecino. Un test la comprueba
  con valores reales. El corte de frases `[^.?!:,]+[.?!:,]+` se llama `phrase_split: v1` y no cambia; otro
  corte es `v2`. La caché vive en `shared/voice-cache/`, se sincroniza y ningún comando la borra.
- **Why:** las escenas usan el número de frase, y la caché es contenido pagado, no un temporal.

### AD-17 — El motor va en git; las escenas de cada vídeo, en el almacén
- **Binds:** E04
- **Prevents:** una PR por cada vídeo diario, o motores distintos por vídeo.
- **Rule:** `studio/` contiene el motor, las piezas reutilizables y las plantillas, con versión
  (`engine: "v1"`). Las escenas y el guion de un vídeo viven en su carpeta. Las escenas no importan rutas del
  repositorio: declaran `engine` y `pieces`, y `studio` los ensambla. Un motor publicado no cambia de forma
  visible; un cambio visible es `v2`. Subir una pieza al repositorio sí es una PR.
- **Why:** el repositorio guarda herramientas; el almacén, contenido. La reproducibilidad la da la procedencia
  de cada versión (AD-18).

### AD-18 — Renderizar en disco local; versiones inmutables con procedencia
- **Binds:** E04, E07, E10
- **Prevents:** renders lentos o rotos sobre el montaje, y versiones sin origen conocido.
- **Rule:** Todo render trabaja en `MCC_SCRATCH_DIR`, valida el resultado y lo copia terminado a
  `renders/vNNN.mp4`. Una versión nunca se sobrescribe. Un render final exige que conste revisada la hoja de
  fotogramas de esa misma composición, por huella. Su `vNNN.json` guarda las huellas de las entradas, el
  motor, las versiones de las herramientas y el `sha256` de salida. Recortar en el panel crea otra versión.
- **Why:** es lo que hace hoy `/tmp/est`, con trazabilidad.

### AD-19 — `edl.json` es la verdad del montaje real [ADOPTED]
- **Binds:** E07, E10
- **Prevents:** dos representaciones del mismo montaje.
- **Rule:** Todo cambio de montaje es un cambio de `edl.json`: el agente lo edita y el panel lo cambia con `mcc`.
  Cada render guarda su copia en `edits/vNNN.json`. El render es función del EDL, las fuentes y el perfil. Los
  tiempos van en segundos con 3 decimales y el renderizador los ajusta al fotograma con una única función. Cada
  segmento se guarda en caché por huella; las transiciones se renderizan como segmentos propios. El audio se
  mezcla una vez sobre la línea completa. OTIO es una exportación de un solo sentido.
- **Why:** cambiar un corte rehace un segmento, no el vídeo. Descartado: OTIO o MLT como fuente; un único
  filtergraph gigante.

### AD-20 — El material real se queda en el Mac y no se toca
- **Binds:** E06, E07, E08, E10
- **Prevents:** originales alterados y material privado subido sin querer.
- **Rule:** La ingesta **copia** a `library/raw/`, comprueba el SHA-256 y quita el permiso de escritura a la
  copia; no toca ni borra el origen. `library/raw/` solo admite añadir. Con `--reference <volumen>` registra el
  original donde está: el manifiesto guarda volumen y ruta relativa, y cada máquina traduce el volumen en su
  configuración. Todo lector trata igual los dos casos. Esto cierra OQ-9. Un proyecto `kind: footage` nace con
  `location: local_only`: sus comandos de ingesta, análisis y render salen con código 7 y `LOCAL_ONLY` si
  `MCC_HOST_ROLE` es `cloud`. `sync.include_raw` es `false` salvo que Miguel lo cambie.
- **Why:** tamaño, privacidad y GPU. Copiar protege frente a tarjetas reutilizadas; referenciar evita duplicar
  cientos de GB.

### AD-21 — Cerebro de dos niveles con ascenso explícito
- **Binds:** E03, E05, E08
- **Prevents:** que lo aprendido en un nicho se aplique a otro como si estuviera probado.
- **Rule:** `brain/` en git guarda métodos, redes, herramientas y el catálogo de nichos; cambia por PR.
  `projects/<p>/brain/` guarda nicho activo, voz y aprendizajes; cambia en el día a día. Los estados y umbrales
  actuales se conservan (`hipotesis`, `indicio` con 5 vídeos por opción y mediana 1,5 veces mejor, `probado`
  con 10, `descartado`). Un aprendizaje que asciende a `brain/`, o que se copia a otro proyecto, vuelve a
  `hipotesis`. Solo `mcc brain grade` propone un cambio de estado, con los vídeos usados. `INDEX.md` se genera.
- **Why:** es el modelo que ya funciona, separado por ámbito.

### AD-22 — Medición en ventanas fijas y solo añadiendo
- **Binds:** E03, E05
- **Prevents:** comparar vídeos de edades distintas.
- **Rule:** `metrics` toma instantáneas a los 2, 7 y 28 días, con 3 días de margen, y las añade a
  `metrics/<account_id>.jsonl`. Un dato no disponible es `null` con motivo, nunca 0. La comparación usa la
  medición más cercana al día 7, entre los días 5 y 10. Los nombres de métrica son propios y el adaptador
  traduce los de cada red. Los datos de YouTube guardan `fetched_at` para cumplir su límite de 30 días.
- **Why:** conserva la serie actual. La ventana de 1 hora y 24 horas de la investigación exige más ejecuciones
  diarias y se aplaza.

### AD-23 — Extender es añadir una carpeta
- **Binds:** E08, E09
- **Prevents:** tocar el núcleo por cada skill o servicio.
- **Rule:** Una skill propia es `.agents/skills/mcc-<nombre>/` con enlace en `.claude/skills/`. Una integración es
  `integrations/<id>/` con `integration.yaml` y, si hace falta, `adapter.py` y sus tests. `mcc` descubre las
  carpetas del repositorio al arrancar y carga el adaptador por ruta, nunca desde el almacén. El adaptador
  implementa un puerto existente, importa solo `mcc.<modulo>.api` y usa dependencias ya presentes.
  `mcc skills lint` y `mcc integrations validate` deben pasar. Una skill describe cuándo y cómo; el trabajo
  repetible va en `mcc` o en `scripts/`. Las skills de terceros se fijan por *commit* y se leen antes.
- **Why:** el prefijo `mcc-` las separa de las de BMAD, que comparten carpeta. Un puerto o una dependencia
  nuevos sí son una historia del núcleo. Descartado: *entry points*, porque obligan a editar `pyproject.toml`.

### AD-24 — Un arnés portable y una capa fina de Claude
- **Binds:** E01, E08, E09, E10
- **Prevents:** instrucciones distintas por agente, y reglas que solo existen en texto.
- **Rule:** `AGENTS.md` es la única fuente y ocupa menos de 200 líneas. `CLAUDE.md` contiene `@AGENTS.md` y las
  notas de Claude. Hay un `AGENTS.md` por área (`src/mcc/`, `studio/`, `dashboard/`, `integrations/`, `brain/`)
  con solo lo que cambia. Los hooks `PreToolUse` de `.claude/hooks/` bloquean con código 2: `git add -f`,
  `--no-verify`, `push --force`, `rclone` directo con `sync`, `bisync`, `delete` o `purge`, escritura en
  `library/raw/`, llamadas directas a las API de publicación y MCP de pago sin concesión. El hook ayuda; la
  garantía está en el código y en CI.
- **Why:** otros agentes no ejecutan estos hooks, así que ninguna invariante puede depender solo de ellos.

### AD-25 — Panel fino y solo local [ADOPTED]
- **Binds:** E10
- **Prevents:** reglas de negocio duplicadas en TypeScript y un agente expuesto a la red.
- **Rule:** El servidor Hono escucha solo en `127.0.0.1`, comprueba `Host` y `Origin` y exige un token de sesión
  creado al arrancar. Lanza `mcc` con una lista de argumentos, sin *shell*. El navegador envía identificadores,
  nunca rutas. El chat usa la interfaz `AgentRunner` y pide permiso en pantalla para lo que no esté permitido.
- **Why:** el chat controla un agente con acceso a ficheros. Descartado: Next.js y FastAPI (ver investigación C).

### AD-26 — Paquetes Node independientes
- **Binds:** E04, E07, E10
- **Prevents:** romper el flujo reutilizable de frontend y mezclar versiones.
- **Rule:** `studio/`, `dashboard/` y `tools/gopro-telemetry/` tienen cada uno su `package.json` y su
  `package-lock.json`. No hay *workspaces* de npm ni `package.json` en la raíz. `dashboard/` contiene servidor y
  web en un solo paquete.
- **Why:** `frontend-ci.yml` ejecuta `npm ci` y lee el *lock* dentro de `working-directory`.

### AD-27 — CI sin medios, sin red y sin claves
- **Binds:** all
- **Prevents:** tests que dependen de servicios o de ficheros que no pueden estar en git.
- **Rule:** Los tests generan sus vídeos y audios con ffmpeg (`lavfi`). Los servicios se sustituyen por un
  servidor HTTP falso local y por adaptadores falsos que cumplen el mismo test de contrato del puerto. La única
  carpeta con medios permitidos es `tests/fixtures/media/`, vacía al empezar. Los tests
  con marca `live` se ejecutan a mano y nunca en CI. Todo se agrupa en el check `gate`.
- **Why:** verificación barata y repetible para agentes que construyen historia a historia.

### AD-28 — Absorber primero, mejorar después [ADOPTED]
- **Binds:** E02, E03, E04, E05
- **Prevents:** cambiar comportamiento y estructura a la vez mientras se publica a diario.
- **Rule:** Cada pieza antigua entra con el mismo comportamiento, demostrado por un test de caracterización, y se
  mejora en otra PR. `mcc migrate legacy` solo lee la carpeta antigua, se puede repetir, no duplica y no pisa lo
  que `mcc` ya haya cambiado. El sistema antiguo es el único que publica hasta el relevo.
- **Why:** D10. HyperFrames entra en la versión 0.10.59 actual y se actualiza después.

### AD-29 — Cada orden actúa sobre un proyecto
- **Binds:** all
- **Prevents:** escribir en el proyecto equivocado y mezclar cuentas.
- **Rule:** Toda orden que escribe recibe `--project`, o un identificador que pertenece a uno solo; no hay
  proyecto "actual" implícito. `ManifestStore` se abre para un proyecto y rechaza rutas fuera de él. Las
  autorizaciones y presupuestos viven en `project.yaml`. Los únicos recursos comunes son `accounts/` y `shared/`,
  con órdenes propias.
- **Why:** INV-13 se cumple por construcción. Descartado: un contexto guardado, que un segundo agente cambiaría.

## Convenciones de consistencia

| Asunto | Convención |
|---|---|
| Idioma | Identificadores, claves JSON, estados y códigos de error en inglés. `message`, `hint`, documentación y textos para Miguel en español. Los estados del cerebro siguen en español porque son contenido (AD-21) |
| Identificador interno | ULID con prefijo: `vid_`, `pub_`, `rnd_`, `evt_`, `quo_` |
| Carpetas | `project_id` y `account_id` en `kebab-case`, inmutables. Vídeo: `<yyyymmdd>-<slug>`. Cuenta: `<red>-<nombre>`, por ejemplo `instagram-gravedad-opcional` |
| Rutas guardadas | Relativas al almacén, con `/`. Nunca absolutas, con `..` ni a través de enlaces que salgan del almacén |
| Fechas | RFC 3339 con desfase. La hora de publicación se interpreta en `account.yaml: timezone`. Prohibidas las fechas sin zona |
| Duraciones y tiempos | Segundos, campo `_s`, 3 decimales. Cadencia como fracción: `"30000/1001"` |
| Sonoridad | -14 LUFS y -1,5 dBTP; los fija el perfil de salida, no cada script |
| Formatos | YAML para lo que edita Miguel, JSON para manifiestos, JSONL para lo que solo crece, Markdown con cabecera para conocimiento |
| Texto | UTF-8, sin escapar acentos, fin de línea `\n` |
| Huellas | SHA-256 completo en hexadecimal (salvo la clave de voz, AD-16) |
| Procesos | Lista de argumentos, nunca *shell*; límite de tiempo obligatorio; cancelación con SIGTERM |
| Registros | NDJSON en stderr con `request_id`; sin secretos ni cabeceras de autenticación |
| Configuración | Opción de línea de órdenes, variable de entorno, `project.yaml`, `account.yaml`, `~/.config/mcc/config.toml`, valor por defecto. `mcc config show` dice de dónde sale cada valor |
| Errores HTTP | 429 y 5xx: reintento con espera, salvo `commit` y llamadas de pago ya enviadas |
| Ramas y commits | `<tipo>/<issue>-<slug>`, Conventional Commits, squash |

### Máquinas de estados

Los estados son los del PRD. Cualquier transición que no esté aquí sale con código 5, `INVALID_TRANSITION` y la
lista de destinos posibles.

**Vídeo** (`video.json: status`), en `mcc.workspace.domain`:

| Desde | Hacia | Condición |
|---|---|---|
| `idea` | `script` | Hay hipótesis; desde E08, también señal o aprendizaje citado |
| `idea` | `production` | Solo `kind: footage` |
| `script` | `production` | Guion válido |
| `production` | `render` | Hoja de fotogramas revisada (generado) o EDL válido (real) |
| `render` | `review` | El control de calidad pasa |
| `render` | `production` | El control de calidad falla |
| `review` | `approved`, `rejected`, `production` | Miguel o autorización vigente aprueba; o pide cambios |
| `rejected` | `production`, `archived` | |
| `approved` | `review` | Render final nuevo |
| `approved` | `archived` | |

**Publicación** (`publications/<account_id>.json: status`), en `mcc.publishing.domain`:

| Desde | Hacia | Condición |
|---|---|---|
| `draft` | `scheduled` | Vídeo aprobado, texto y privacidad válidos, hora |
| `scheduled` | `draft` | Retirada o caducada |
| `scheduled` | `publishing` | `tick`, con autorización vigente |
| `publishing` | `published` | La red confirma, o `reconcile` la encuentra |
| `publishing` | `failed` | Consta que no salió: fallo antes de `commit`, rechazo de la red, o `reconcile` no la encuentra y una persona lo confirma |
| `failed` | `scheduled` | Corregida |
| `published` | `measured` | Medición del día 28 |

Un proceso muerto deja `publishing`. Mientras el intento tenga menos de 60 minutos se considera en curso: otro
`tick` no lo toca y sale con código 5. Pasado ese tiempo, sin `commit_started_at` pasa a `failed`; con él, marca
`outcome: unknown` y espera a `reconcile`. Un proceso que descubre antes de `commit` que su intento ya no está en
curso abandona sin publicar.

## Pila

El fichero de bloqueo (`uv.lock`, `package-lock.json`) fija las versiones exactas. La columna dice la versión
**observada** el 2026-12-23. La historia que añada cada dependencia comprueba compatibilidad y licencia.

| Nombre | Versión observada | Uso |
|---|---|---|
| Python | 3.13 en la nube; `requires-python >=3.13` [R] | Núcleo. librosa 1.1.0 exige 3.13 |
| uv | instalado en la nube [R] | Entorno, bloqueo y ejecución |
| Typer | 0.29.5 [R] | CLI |
| pydantic | 2.14.4 [R] | Modelos de adaptadores y JSON Schema |
| PyYAML | 6.0.5 [R] | Configuración, solo `safe_load` |
| httpx | 0.29.0 [R] | HTTP. Debe respetar proxy y certificados de la nube (SP-14) |
| keyring | 25.7.0 [R] | Llavero de macOS |
| import-linter, ruff, mypy, pytest, pytest-cov | 2.18, 0.17.8, 2.5.0, 9.2.0, 7.1.0 [R] | Calidad; mypy en modo estricto |
| sherpa-onnx | 2.0.4 [R] | Revisión de tomas. Extra `review` |
| PySceneDetect, faster-whisper, librosa, OpenTimelineIO | 0.7.4, 1.2.1, 1.1.0, 0.18.1 [I] | Material real. Extra `edit` |
| ffmpeg | 6.1.1 en la nube [R] | `doctor` comprueba filtros, no solo la versión |
| Node | 22.24 en la nube [R] | HyperFrames exige >= 22.19 [I] |
| HyperFrames | **0.10.59** en uso [S]; última 0.10.65 [I] | Render de vídeo generado |
| gpmf-extract, gopro-telemetry | 0.3.5, 1.2.11 [I] | Telemetría GoPro |
| Gyroflow | sin fijar [I] | Estabilización, solo en el Mac |
| rclone | 1.76.1 [I] | Sincronización |
| Hono, React, Vite, Vitest, TypeScript | 5.0.5, 19.3.1, 8.4.5, 5.1.2, 7.1.2 [R] | Panel |
| Claude Agent SDK (TypeScript) | 0.3.357 [I] | `AgentRunner` |
| BMAD | 7.3.0 [I] | Método (D2) |
| lefthook | 2.3.3 [R] | Hooks locales |

Los extras separan peso: la nube instala `mcc[review]`; el Mac, `mcc[review,edit]`.

## Estructura y operación

### Repositorio

```text
miguixinfo-content-creator/
  AGENTS.md  CLAUDE.md  README.md  Makefile  pyproject.toml  uv.lock
  factory.yml  lefthook.yml  release-please-config.json  .mcp.json
  .agents/skills/mcc-*/        # skills propias (y bmad-*, instaladas)
  .claude/                     # skills (enlaces), agents, hooks, settings.json
  .github/workflows/           # ci.yml, release.yml
  src/mcc/<modulo>/            # núcleo
  tests/                       # unit, integration, contract, architecture, support
  schemas/                     # JSON Schema generados
  studio/                      # Node: engine/v1, pieces, templates, scripts, assets
  dashboard/                   # TypeScript: src/server, src/web, src/shared
  tools/gopro-telemetry/       # Node: CLI mínima, JSON por stdout
  integrations/<id>/           # integration.yaml, adapter.py, tests, README.md
  brain/                       # methods, platforms, tools, niches, templates, INDEX.md
  scripts/                     # media_guard.py, bootstrap.sh
  docs/                        # constitution.md, decisions.md, design/, research/, initiative-*/
```

| Carpeta | Contiene | No contiene |
|---|---|---|
| `src/mcc` | Reglas, casos de uso, adaptadores | Prompts, texto creativo |
| `studio` | Motor, piezas comunes, muestreo de fotogramas | Escenas de un vídeo concreto |
| `dashboard` | Interfaz, transmisión de vídeo, chat | Reglas de estado |
| `brain` | Texto con fuente y fecha | Datos de una cuenta, medios |
| `integrations` | Declaración de capacidades, secretos y coste | Código del núcleo |

El destino de cada fichero del sistema actual está en [migration-map.md](migration-map.md).

### Almacén de contenido

```text
$MCC_CONTENT_ROOT/
  store.json                         # store_id, schema_version
  PAUSE                              # si existe, nadie publica en ninguna cuenta
  .mcc/                              # de esta réplica; no se sincroniza
    sync/<project_id>.json           # base de la última sincronización
  shared/voice-cache/                # voz pagada
  shared/music/                      # pistas y licenses.json
  accounts/<account_id>/
    account.yaml
  projects/<project_id>/
    project.yaml  calendar.yaml      # estado, autorizaciones y presupuestos
    brain/                           # INDEX.md, niche.md, voice.md, learnings/
    library/raw/<batch>/             # inmutable
    library/ingest/<batch>.json      # inventario y huellas
    library/analysis/<asset_id>/     # telemetría, transcripción, puntuaciones, hojas
    library/proxies/                 # regenerable
    library/assets/                  # logos, tipografías
    trends/<yyyymmdd>.json
    spend/<yyyymm>-<host_id>.jsonl
    events/<yyyymmdd>-<host_id>.jsonl
    videos/<yyyymmdd>-<slug>/
      video.json                     # manifiesto
      script.json  scenes.js         # vídeo generado
      edl.json  edits/vNNN.json      # material real: actual y copia de cada render
      voice/                         # take-NN.wav, timings.json, review.json
      qa/                            # sheet-vNNN.jpg, frames-review.json, checks-vNNN.json
      renders/                       # vNNN.mp4, vNNN.json, vNNN-proxy.mp4
      publications/<account_id>.json
      metrics/<account_id>.jsonl
```

- `mcc` solo lee lo que está bajo la raíz. Un nombre de carpeta que no cumpla la convención es un aviso de `doctor`.
- Se sincroniza todo salvo `.mcc/`, `library/raw/` (si `include_raw` es `false`), `library/proxies/` y temporales.
- Copias: sincronizar no es una copia de seguridad. `_versions/` cubre cambios erróneos. Una copia cifrada de
  `raw/` se aplaza.

### Propiedad de las entidades

El diagrama de entidades está en el
[PRD](../prd-content-creator/prd-content-creator.md#nombres-compartidos-y-fronteras). `workspace` es dueño de
proyecto, cuenta, autorización, vídeo, render y aprobación. `publishing` lo es de publicación; `metrics`, de
medición; `brain`, de aprendizaje; `trends`, de señal; `editing`, de los originales; `integrations`, de
integración, presupuesto y gasto.

### Entornos

| | Nube | Mac |
|---|---|---|
| `MCC_HOST_ROLE` | `cloud` | `local` |
| Almacén | Subcarpeta nueva del montaje, por ejemplo `/mnt/project-files/mcc-content/` | Disco local |
| Credenciales | Proxy | Llavero |
| Ejecuta | Vídeo generado, rutina diaria, cola, mediciones, tendencias | Material real, panel, revisión |
| Arranque | `scripts/bootstrap.sh` y `mcc doctor --profile publish` | Lo mismo con `edit` y `dashboard` |
| Puente | `mcc sync push` a Drive (SP-5) | `mcc sync pull` |

Hasta E06 los dos almacenes no se ven: la nube publica sola y Miguel recibe el vídeo en el chat, como hoy.

### Envolvente operativa

- **Coste fijo:** 0 € nuevos. ElevenLabs ya está contratado. Todo gasto pasa por la puerta de AD-11.
- **Topes:** 1.000 créditos al día y 15.000 al mes de ElevenLabs; 1 vídeo al día por cuenta; 3 tomas por voz.
- **Observación:** no hay servidor de métricas. `mcc status --project <p>` resume cola, retrasos, envíos
  sin confirmar, gasto, mediciones pendientes y conflictos, a partir de eventos y manifiestos. La rutina diaria
  lo ejecuta al empezar y avisa a Miguel si hay algo rojo.
- **Recuperación:** contenedor nuevo, `bootstrap.sh`, y el estado está en el almacén. Una publicación
  interrumpida la resuelve el siguiente `tick` o `reconcile`.

## Flujos principales

### Vídeo generado (E04)

```mermaid
flowchart LR
  A["script.json<br/>mcc script validate"] --> B["mcc voice take<br/>caché, presupuesto, revisión"]
  B --> C["timings.json"]
  C --> D["scenes.js<br/>(agente)"]
  D --> E["mcc video frames<br/>hoja y comprobaciones"]
  E -->|"se ve mal"| D
  E -->|"revisada"| F["mcc video render<br/>HyperFrames en scratch"]
  F --> G["sonoridad y faststart"]
  G --> H["vNNN.mp4 + procedencia<br/>review"]
```

1. `script.json` guarda párrafos, voz, ajustes, `engine`, `pieces`, `sources` y formato (`1080x1920` o `1920x1080`).
2. `mcc voice take` calcula la clave, usa la caché o pide concesión, iguala el volumen, revisa la toma y repite
   con otra semilla hasta `--max-takes`. Si ninguna pasa, sale con código 3 y las frases dudosas. Las tomas
   pagadas se conservan.
3. `timings.json` usa claves con nombre. El ensamblador lo traduce a las tuplas `T` y `FIN` que espera el motor v1.
4. Una composición es válida si expone `window.__timelines.main`, da la misma imagen para el mismo segundo y no
   usa red, reloj ni azar sin semilla.
5. `mcc video frames` muestrea un fotograma por frase y falla con errores JS, tipografía sin cargar o fotogramas
   vacíos. Cada fotograma lleva su segundo. Si algo está cortado o solapado lo juzga el agente mirando la hoja, y
   `mcc video frames --reviewed-by <quien>` lo anota con la huella de la composición. Sin esa nota no hay render.
6. `mcc video render` comprueba dimensiones, duración (margen de un fotograma), audio, sonoridad y tamaño.
   Tiempo de referencia: 30 a 75 segundos para un Short a 30 fps [S].

### Material real (E07)

| Paso | Orden | Produce | Nota |
|---|---|---|---|
| 1. Ingesta | `mcc media ingest <carpeta>` | `raw/`, inventario con huellas | Agrupa capítulos GoPro por los 4 últimos dígitos (comprobar). Un clip ilegible se anota y se sigue |
| 2. Sondeo | `mcc media probe` | Códec, bits, transferencia, cadencia, rotación, pista `gpmd` | La pista se busca, no se supone |
| 3. Telemetría | `mcc media telemetry` | `telemetry.json` | Desde los originales. `tools/gopro-telemetry` |
| 4. Proxies | `mcc media proxies` | H.264 SDR, 720p, cadencia constante | HLG y PQ con `zscale` y `tonemap`; 10 bits log pide LUT |
| 5. Análisis | `mcc media analyze` | `scores.json` por ventana de 1 a 3 s, planos, `transcript.json`, `beats.json` | Nitidez, exposición, temblor, voz, sonido |
| 6. Vistas | `mcc media sheets` | Hojas con tiempo impreso y `digest.md` | Lo único que lee el agente |
| 7. Decisión | El agente escribe `edl.json` | Cada corte con `reason` | `mcc edl validate` |
| 8. Prueba | `mcc edl render --profile preview` | Versión rápida desde proxies | |
| 9. Revisión | `mcc edl frames` | Fotogramas a ambos lados de cada corte | |
| 10. Final | `mcc edl render --profile final` | `vNNN.mp4` desde originales o intermedios estabilizados | Gyroflow, con vidstab como alternativa |
| 11. Salida manual | `mcc edl export --format otio` | `.otio` para Kdenlive | Un solo sentido. Lista los efectos que no se trasladan |

Los 11 pasos se ejecutan solo en el Mac (AD-20). Los rótulos y subtítulos se generan con HyperFrames como capas
con transparencia y se componen con ffmpeg. En v1 el paso a vertical es recorte central con desplazamiento
manual por plano. Un cambio pedido en lenguaje natural es una edición del EDL, nunca del vídeo.

### Publicación y medición (E05)

```mermaid
sequenceDiagram
  participant T as Tarea programada
  participant M as mcc queue tick
  participant S as Almacén
  participant R as Red (Instagram o YouTube)
  T->>M: --account X --execute
  M->>S: ejecutor, pausa, autorización, límites, vencida
  M->>S: huella aprobada = huella del fichero
  M->>S: estado publishing + attempt_id
  M->>R: prepare (subida, hasta 5 intentos)
  M->>S: guarda remote_handle y relee attempt_id
  M->>R: ¿ya está entre las últimas publicaciones?
  M->>S: commit_started_at
  M->>R: commit (una vez)
  alt respuesta correcta
    M->>S: published + post_id + url
  else respuesta perdida
    M->>S: outcome unknown, sigue en publishing (código 9)
  end
```

| Puerto `Publisher` | Instagram | YouTube (a confirmar en SP-2 y SP-3) |
|---|---|---|
| `validate` | 9:16, 3 a 90 s, 100 MB, sonido, H.264 o HEVC; texto hasta 2.200 caracteres y 30 etiquetas | Título, descripción, privacidad explícita, proyecto con permisos |
| `prepare` | Contenedor `REELS`, subida directa, espera a `FINISHED` | `videos.insert` como `private` |
| `commit` | `media_publish` | `videos.update` a `public` |
| `find_recent` | Últimas 10, por texto e identificador | Subidas recientes del canal |
| `metrics` | `insights` si hay permiso; si no, me gusta y comentarios | YouTube Analytics |
| Etiqueta de IA | `is_ai_generated`, obligatoria en vídeo generado | Por comprobar en SP-3; sin ella no se publica vídeo generado (INV-10) |

- **Autorización.** `project.yaml: authorizations[]` guarda, por cuenta, si es por vídeo o permanente, qué formatos
  cubre, quién la dio, cuándo y su fuente. Sin una vigente, `tick` sale con código 6. Un proyecto nuevo nace con
  aprobación por vídeo. El agente no puede ampliarla por su cuenta: `mcc project authorize` pide `--source` con la
  referencia al mensaje de Miguel, y queda en eventos. Es un control de auditoría, no una barrera técnica.
- **Credencial rechazada.** Un 401 o 403 marca la cuenta como `credential_status: invalid` y detiene sus envíos
  hasta que `mcc doctor --online` la valide.
- **Reserva.** Un vídeo aprobado con `reserve: true` sale si a la hora `reserve_after` no se ha publicado nada ese
  día y la cuenta lo permite.
- **Aprender.** Al programar, la publicación copia `experiment` (`learning_id`, `format`, `hook`). `brain compare`
  agrupa por esos campos, dentro del mismo proyecto, red y duración (`short` o `largo`).
- **Varias cuentas.** El mismo fichero no se publica idéntico en dos cuentas propias salvo confirmación explícita:
  la investigación señala riesgo de penalización.

### Integraciones (E09) y panel (E10)

El alta de una integración o skill, lo que comprueban `skills lint` y `doctor`, las rutas del panel, el recorte y
`AgentRunner` están en [contracts-outline.md](contracts-outline.md#integraciones-e09). Dos reglas afectan a otras
épicas: `.mcp.json` empieza vacío y solo admite servidores gratuitos sin escritura externa (AD-11), y todo recorte
crea un render nuevo y devuelve el vídeo a `review` (AD-9, AD-18).

## Calidad, CI/CD y verificación

`ci.yml` se ejecuta en cada PR, y a mano (`workflow_dispatch`) en cualquier rama. Ya no se ejecuta al fusionar en
`main`:

| Trabajo | Contenido | Origen |
|---|---|---|
| `changes` | `scripts/ci_changes.py` compara la fusión de prueba de la PR con su base y declara qué hacen falta de `python`, `studio`, `contracts`, `docs` y `dashboard` (que decide también `dashboard-e2e`). Ante la duda, o si la base no es `main`, todos | Propio |
| `docs` | Los tests que leen la documentación y `make contracts`, solo cuando no hace falta `python` | Propio |
| `python` | `uv sync --locked`, ruff (formato y reglas), mypy estricto, `lint-imports`, pytest con cobertura >= 80 % en líneas **y** en ramas | Propio |
| `contracts` | Regenera `schemas/` y falla si cambia; valida ejemplos; `mcc skills lint`; `mcc integrations validate` | Propio |
| `studio` | `npm ci`, lint, muestreo de una composición sintética de 2 s con Chrome y render corto | Propio |
| `dashboard` | `frontend-ci.yml@v1` con `working-directory: dashboard` y `node-version: "22"` | Factory |
| `dashboard-e2e` | uv y Node 22; `make dashboard`, con los tests de contrato contra el `mcc` real y el arranque del panel compilado | Propio |
| `telemetry` | Tests de `tools/gopro-telemetry`, desde E07 | Propio |
| `media-guard` | `scripts/media_guard.py` sobre todos los objetos de la historia de la PR | Propio |
| `security` | `security.yml@v1`: gitleaks, Semgrep y Trivy | Factory |
| `pr-policy` | La PR cita su historia, salvo las de versión y dependencias; título en Conventional Commits | Propio |
| `gate` | Exige `success` en todos; solo acepta saltado un trabajo que `changes` declaró innecesario. Único check requerido. A mano se llama `gate-manual` y no lo sustituye | Patrón de la factory, más estricto |

- **Cobertura.** La opción de mínimo de pytest-cov mezcla líneas y ramas en una cifra [M]. Un paso lee el informe
  JSON y exige 80 % a cada una por separado; el PRD pide líneas (NFR-5) y la factory, ambas. No se excluyen
  adaptadores; sí los modelos descargados y los tests.
- **`media-guard`.** Lee los primeros bytes de cada objeto nuevo, no su extensión, y revisa la historia completa:
  un fichero añadido y luego borrado también falla. Límite de 1 MB. Medios solo en
  `tests/fixtures/media/`. La tipografía de `studio/assets/` va en una lista cerrada de binarios permitidos.
- **Fallo cerrado.** El `gate` de la factory acepta trabajos omitidos sin más. Este solo acepta saltado `python`,
  `studio`, `contracts`, `docs`, `dashboard` o `dashboard-e2e` si `changes` terminó bien y declaró `false` para ese trabajo; `python` y `docs` no
  pueden saltarse a la vez. `changes`, `media-guard`, `security` y `pr-policy` nunca se saltan. No se usan filtros
  `paths` en los disparadores. Un trabajo aparece en `ci.yml` en la misma PR que crea su carpeta.
- **macOS.** La suite de Python se ejecuta en macOS cada semana y antes de cada versión, fuera de `gate`: los
  minutos de macOS en repositorios privados cuestan más [M]. En el Mac se ejecuta `make check`.
- **Sonar.** No se usa: `sonar.yml` de la factory espera las rutas `backend/` y `frontend/`.
- **Hooks locales (lefthook).** `pre-commit`: ruff, prettier, media-guard y gitleaks. `commit-msg`: Conventional
  Commits. `pre-push`: `make check`.
- **`make check`** ejecuta lo mismo que CI salvo `security`. Es la orden que cita `AGENTS.md`.
- **Entrega.** `release-please` con una sola versión para el monorepo. No se publica ningún paquete: la nube y el
  Mac usan el repositorio en una etiqueta.
- **`factory.yml`** declara componentes, sus órdenes de comprobación, controles humanos y rutas protegidas:
  `.github/workflows/`, `factory.yml`, `docs/constitution.md`,
  `lefthook.yml`, `.claude/hooks/`, `.claude/settings.json`, `scripts/media_guard.py`, `scripts/ci_changes.py`,
  `scripts/check_gate.py`, `studio/engine/v1/` tras publicarse, y los contratos de `import-linter` en
  `pyproject.toml`.

### Tipos de test

| Tipo | Qué demuestra | Coste |
|---|---|---|
| Unitario | Dominio y casos de uso con puertos en memoria | Milisegundos |
| Arquitectura | AD-2 | Segundos |
| Contrato de puerto | Adaptador real y falso cumplen lo mismo | Segundos, servidor HTTP local |
| Medios (marca `media`) | ffmpeg con vídeo `testsrc2` y audio `sine` | Segundos por caso |
| Caracterización | Misma clave de caché, mismos tiempos y mismas decisiones de cola que el sistema antiguo | Segundos, datos de texto |
| CLI | Sobre, código de salida, `--execute` y repetición de cada orden | Segundos |
| `live` | Servicios reales | Manual, con presupuesto |

## Migración sin parar la publicación

El sistema antiguo sigue en `/mnt/project-files/` y nadie lo reordena. El nuevo usa una subcarpeta aparte.

| Fase | Cuándo | Qué ocurre | Quién publica |
|---|---|---|---|
| 0. Convivencia | E01 | Repositorio y puertas de calidad | Antiguo |
| 1. Importar | E02, E03 | `mcc migrate legacy --from <ruta>` crea el proyecto, la cuenta (`runner: cloud`, `enabled: false`), la autorización, vídeos, publicaciones y cerebro | Antiguo |
| 2. Producir en paralelo | E04 | Se rehacen 2 vídeos existentes y se comparan. La rutina puede crear con `mcc` y exportar el MP4 a la cola antigua | Antiguo |
| 3. Sombra | E05 | Cada día: importar de nuevo, `queue tick` sin `--execute`, ensayo de `prepare` y `mcc migrate shadow-report` con las diferencias de vídeo, texto y hora | Antiguo |
| 4. Relevo | Final de E05 | Pasos de abajo, en un hueco sin publicación en las 4 horas siguientes | Nuevo |
| 5. Cierre | Tras 7 días sin fallos (OKR-1 aceptable) | Se retiran las órdenes antiguas; la carpeta queda como archivo de solo lectura | Nuevo |

**Criterios para el relevo (todos):**

1. Siete días de prueba (OQ-4) sin diferencias sin explicar entre `mcc` y `cola.py` en vídeo, texto y hora.
2. Dos vídeos rehechos con 0 créditos (todo desde la caché), igual duración con un fotograma de margen, y hoja de
   fotogramas aprobada.
3. `prepare` correcto contra la cuenta real, sin publicar.
4. Todas las huellas del registro antiguo presentes; reimportar da `changed: false`.
5. `metrics collect` da los mismos valores que `medir.py` el mismo día.
6. Corte simulado tras `commit` probado con el servidor falso: queda en `publishing` y no se repite.
7. Miguel acepta el relevo.

**Pasos del relevo:** crear `diario/PAUSA`; importar lo pendiente; comprobar que no hay envíos sin confirmar; poner
`enabled: true`; cambiar la tarea programada a la skill `mcc-daily-routine`; vigilar la primera
publicación. **Vuelta atrás:** `enabled: false`, copiar al registro antiguo lo publicado por `mcc` y borrar
`PAUSA`, en ese orden. `mcc migrate export-registry` genera ese registro.

La orden de importar nunca escribe en la carpeta antigua. `PAUSA` la crea el agente en el relevo, tras
el sí de Miguel. La carpeta antigua no se borra sin su decisión.

## Índice de contratos

El contenido está esbozado en [contracts-outline.md](contracts-outline.md). La épica dueña lo concreta en su
`arch-epic` y publica el esquema generado.

| Contrato | Estado | Épica | Ruta canónica |
|---|---|---|---|
| Sobre de la CLI y errores | Esbozado | E01 | `schemas/cli-envelope.schema.json` |
| `store.json`, `project.yaml`, `account.yaml` | Esbozado | E02 (publicación: E05) | `schemas/{store,project,account}.schema.json` |
| `video.json`, `vNNN.json`, evento | Esbozado | E02 (versión: E04) | `schemas/{video,render,event}.schema.json` |
| Ficha del cerebro | Esbozado | E03 | `schemas/knowledge-card.schema.json` |
| `script.json`, `timings.json`, `review.json` | Esbozado | E04 | `schemas/{script,timings,take-review}.schema.json` |
| Composición del estudio | Definido en AD-17 y E04 | E04 | `studio/AGENTS.md` |
| Concesión y gasto | Esbozado | E04 | `schemas/spend-entry.schema.json` |
| Publicación y medición | Esbozado | E05 | `schemas/{publication,metric-snapshot}.schema.json` |
| Base de sincronización | Esbozado | E06 | `schemas/sync-base.schema.json` |
| Inventario, análisis y `edl.json` | Esbozado | E07 | `schemas/{ingest,analysis,edl}.schema.json` |
| Señal de tendencia | Esbozado | E08 | `schemas/trend-signal.schema.json` |
| `integration.yaml` | Esbozado | E09 | `schemas/integration.schema.json` |
| `AgentRunner` y eventos SSE | Descrito | E10 | `dashboard/src/shared/agent-events.ts` |

## Mapa de capacidades

| Épica | Capacidad | Dónde vive | Decisiones que la gobiernan |
|---|---|---|---|
| E01 | CAP-1 Gobierno y base | raíz, `.github/`, `src/mcc/{shared,cli}`, `scripts/` | AD-1, 2, 3, 5, 8, 24, 27 |
| E02 | CAP-2 Proyectos, almacén y CLI | `mcc.workspace`, `mcc.media` (sondeo) | AD-4 a 9, 28, 29 |
| E03 | CAP-4 Cerebro | `mcc.brain`, `brain/` | AD-21, 22, 28 |
| E04 | CAP-5 Vídeo generado | `mcc.voice`, `mcc.studio`, `mcc.media`, `studio/` | AD-10, 11, 16, 17, 18, 28 |
| E05 | CAP-6 Publicación y medición | `mcc.publishing`, `mcc.metrics` | AD-4, 9, 10, 13, 14, 15, 22, 28 |
| E06 | CAP-3 Sincronización | `mcc.storage` | AD-10, 12, 13, 20 |
| E07 | CAP-7 Sala de edición | `mcc.editing`, `tools/gopro-telemetry` | AD-18, 19, 20 |
| E08 | CAP-8 Agentes creativos y tendencias | `.claude/agents`, `.agents/skills`, `mcc.trends` | AD-11, 21, 23, 24 |
| E09 | CAP-9 Integraciones | `mcc.integrations`, `integrations/` | AD-10, 11, 23 |
| E10 | CAP-10 Panel | `dashboard/` | AD-1, 9, 18, 19, 25, 26 |

**Dependencias que cruzan épicas.** `brain compare` necesita mediciones: E03 entrega la comparación sobre las
mediciones importadas y define la interfaz de lectura; E05 aporta las nuevas. Credenciales y presupuesto nacen en
E04 porque la voz ya cuesta dinero; E09 los generaliza sin cambiar el puerto. Los subagentes de E08 mejoran la
skill `mcc-daily-routine`, que nace en E05 con un solo agente.

## Riesgos y pruebas previas

| Riesgo | Efecto | Mitigación |
|---|---|---|
| Dos ejecuciones de nube a la vez sobre el montaje | Publicación doble | Intento propio, relectura y consulta a la red antes de `commit`. Queda un riesgo pequeño; SP-13 lo mide |
| Suspensión por contenido repetitivo o varias cuentas | Pérdida de la cuenta | API oficiales, etiqueta de IA, 1 vídeo al día, sin duplicados entre cuentas |
| HyperFrames, anterior a 1.0, cambia rápido | Vídeos distintos | Versión fijada, actualización en PR propia con hoja comparada |
| Meta cambia versión o permisos | Se para la publicación | Versión de API en un solo sitio, `doctor --online` diario, reserva |
| Condiciones de uso de la suscripción en automatización | Límite o corte | Uso personal; `AgentRunner` admite clave de API |
| Skills o webs con instrucciones maliciosas | Acciones no deseadas | Herramientas mínimas, datos con `source`, hooks, revisión de terceros |
| Falsas alarmas del revisor de voz | Créditos perdidos | Segunda comprobación con contexto (ya existe) y tope de 3 |
| `gate` no bloquea en un repositorio privado con GitHub Free | Fusión con fallos | GitHub Pro, o que el agente nunca fusione en rojo (OQ-3) |

### Pruebas previas (spikes)

Los identificadores SP-1 a SP-12 son los del [PRD](../prd-content-creator/prd-content-creator.md#spikes); aquí se
añade qué deben resolver para la arquitectura. SP-13 a SP-15 son nuevos. Medio día cada uno como máximo. El
resultado va a `docs/decisions.md`. Una prueba fallida cambia el AD indicado antes de seguir.

| ID | Pregunta para la arquitectura | Antes de | Afecta a |
|---|---|---|---|
| SP-1 | Dos cuentas de Instagram con una sola credencial inyectada; permiso de estadísticas | E05 | AD-10, 22 |
| SP-2, SP-3 | YouTube: subir en privado y pasar a público; caducidad; etiqueta de IA; credencial en la nube | YouTube en E05 | AD-14 |
| SP-4 | HyperFrames repite los mismos fotogramas en la misma máquina | E04 | AD-18 |
| SP-5 | rclone con cliente propio, `copy` con `--backup-dir` [M], y acceso desde la nube | E06 | AD-12 |
| SP-6 | `edl.json` a OTIO a Kdenlive | E07 | AD-19 |
| SP-7 | Gyroflow por línea de órdenes; HDR a SDR; filtros del ffmpeg del Mac | E07 | Paso 4 y 10 de E07 |
| SP-8 | faster-whisper en español con viento, y su instalación con Python 3.13 | E07 | Pila |
| SP-12 | Agent SDK con la sesión de Miguel: permisos, interrupción y carga de skills | E10 | AD-25 |
| SP-13 | En el montaje de la nube: ¿`os.replace` es atómico, cuánto tarda otra máquina en ver un cambio, se conservan los *append*? | E02 | AD-7, 14 |
| SP-14 | httpx a través del proxy de la nube, sin clave, con una voz real corta | E04 | AD-10 |
| SP-15 | Capas de HyperFrames con transparencia sobre material real | E07 | Rótulos de E07 |

## Decisiones aplazadas

| Decisión | Dueña | Cuándo retomarla |
|---|---|---|
| Campos exactos de cada esquema y columnas del índice | `arch-epic` de cada épica | Al preparar la épica |
| Reencuadre con seguimiento, igualado de color, modelos de calidad | E07 | Si más de la mitad de los planos piden ajuste manual |
| Sincronización con borrado, `bisync` y copia cifrada con restic | E06 | Si dos máquinas editan el mismo proyecto cada semana |
| Backend con URL pública (R2 o S3) | E05 | Si una red deja de aceptar subida directa |
| TikTok (borradores), Facebook, Threads, Postiz | E09 | Cuando Miguel tenga la cuenta y pida la red |
| Mediciones a 1 hora y 24 horas (OQ-13) | E05 | Cuando haya más de dos ejecuciones diarias |
| Evaluación automática de guiones y skills | E08 | Con 20 vídeos medidos al día 7 |
| Voz local de respaldo | E09 | Si ElevenLabs falla o cambia de precio |
| Acceso al panel desde el móvil | E10 | Si aprobar por chat no basta; solo por red privada |
| Empaquetar como plugin de Claude | E09 | Si otro repositorio necesita las skills |
| `python-ci.yml` reutilizable en la factory | E01 | Cuando un segundo proyecto use Python |

## Objeciones y matices a D1-D11

Ninguna decisión es errónea ni se reabre. Cuatro necesitan una precisión para ser seguras:

1. **D6, "nunca borran", no basta.** `rclone copy` no borra, pero sobrescribe un destino distinto. Con Mac y nube
   escribiendo manifiestos se perderían cambios sin aviso. AD-12 añade conflicto explícito y copia de lo
   reemplazado.
2. **D5, sitio del índice.** La investigación lo dibuja dentro del almacén (`.index/`). En la nube el almacén es un
   montaje rclone, mal sitio para SQLite. AD-6 lo lleva a disco local.
3. **D1, alcance de lo reutilizable.** Seguridad y frontend sirven tal cual. Los flujos de backend, contrato y
   Sonar no: esperan otra estructura. El trabajo de Python es propio.
4. **D2, salida en `docs/`.** El módulo `creative` conserva `record_folder = "{project-root}/creative"`. Conviene
   redirigirlo en `_bmad/custom/config.toml` a `docs/creative`, y guardar el material de cada cuenta en el almacén.

## Preguntas abiertas

Las preguntas OQ-1 a OQ-13 están en el [PRD](../prd-content-creator/prd-content-creator.md#preguntas-abiertas).
OQ-9 queda cerrada en AD-20. Este documento usa los valores de trabajo del PRD para OQ-2, 3, 4, 5, 7, 8 y 13, y
añade:

| ID | Pregunta | Valor de trabajo | Responde | La necesita |
|---|---|---|---|---|
| OQ-14 | ¿Puede añadir `instagram_manage_insights` a la credencial de Meta? Sin él no hay visitas y no se cumple OKR-3 | Se miden me gusta y comentarios | Miguel | E05, cuanto antes |
| OQ-15 | ¿Acepta que el modelo del agente reciba hojas de fotogramas y transcripciones de sus viajes? | No se envían hasta que lo diga, por proyecto | Miguel | E07 |
| OQ-16 | ¿Qué licencia tiene la tipografía `estudio/assets/f.woff2`? | No se versiona; se lee del almacén | Agente | E04 |
