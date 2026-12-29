---
title: "miguixinfo-content-creator"
template: prd
label: "Initiative PRD"
version: 1.5.0
status: final
created: "2026-12-23"
updated: "2026-12-23"
sources:
  - docs/initiative-content-creator/brief-content-creator/brief-content-creator.md
  - docs/research/A-bmad-harness.md
  - docs/research/B-video-tools.md
  - docs/research/C-storage-publish-trends.md
  - /mnt/project-files/estudio/LEEME.md
  - /mnt/project-files/cerebro/LEEME.md
  - /mnt/project-files/diario/RUTINA.md
  - /mnt/project-files/publicacion/LEEME.md
---

# miguixinfo-content-creator

## Índice

1. [Problema y usuarios](#problema-y-usuarios)
2. [OKR](#okr)
3. [Alcance y no objetivos](#alcance-y-no-objetivos)
4. [Invariantes](#invariantes)
5. [Nombres compartidos y fronteras](#nombres-compartidos-y-fronteras)
6. [Recorridos](#recorridos)
7. [Matriz de capacidades](#matriz-de-capacidades)
8. [Mapa de épicas](#mapa-de-épicas)
9. [Requisitos funcionales por épica](#requisitos-funcionales-por-épica)
10. [Requisitos no funcionales](#requisitos-no-funcionales)
11. [Intervención humana](#intervención-humana)
12. [Decisiones aplazadas, spikes y riesgos](#decisiones-aplazadas-spikes-y-riesgos)

## Problema y usuarios

**Quién lee esto:** Miguel, la PO, el arquitecto y los agentes que construyen cada épica. Parte del
[brief aprobado](../brief-content-creator/brief-content-creator.md), cuyas decisiones D1 a D11 son vinculantes,
y de la investigación de `docs/research/`.

**Problema.** Miguel quiere crear contenido con IA para varias cuentas y nichos, y editar sus vídeos de viaje,
pero no es editor ni creador de contenido. Desde el 22 de diciembre de 2026 un sistema de guiones sueltos
publica en Instagram (@gravedad.opcional). Funciona para una cuenta y un formato, vive en una carpeta
compartida sin control de versiones ni tests, y no sabe tratar material real.

**Qué es.** Un repositorio que da a un agente de programación proyectos separados, un cerebro, skills,
herramientas de creación y edición, publicación y un panel local. El código está en GitHub; los medios, nunca.

**A quién sirve.**

| Usuario | Qué necesita hacer | Dónde |
|---|---|---|
| Miguel | Dirigir: abrir proyectos, aprobar, pedir cambios y contestar decisiones | Mac; desde el móvil, solo por el chat del agente |
| El agente en la nube | Rutina diaria y vídeo generado | Contenedor Linux sin GPU, con la carpeta compartida del proyecto |
| El agente en el Mac | Edición de material real, que es grande y privado | Mac de Miguel |

**No son usuarios:** otras personas, equipos o clientes. No hay cuentas de usuario ni servicio alojado.

## OKR

Los resultados salen de los criterios de éxito del brief. **Las tres bandas son propuesta del PM** y Miguel las
confirma al aprobar este documento. Aceptable es el mínimo para dar la iniciativa por entregada.

**Objetivo 1. El sistema nuevo sustituye al actual y sirve para más de una cuenta.**

| ID | Medida | Hoy | Aceptable | Bueno | Excelente | Cómo y cuándo se mide | Épicas |
|---|---|---|---|---|---|---|---|
| OKR-1 **Relevo de la rutina** | Días seguidos en los que cada hueco previsto se publica una vez o se salta con motivo escrito, sin usar la carpeta antigua | 0 | 7 | 14 | 30 | Historial de publicaciones de `mcc`, cada domingo desde el relevo | E01, E02, E04, E05 |
| OKR-2 **Alta sin código** | Hasta dónde llega un segundo proyecto sin cambios en el repositorio | No hay proyectos | Vídeo aprobado | Publicado en su propia cuenta | Publicado en Instagram y en YouTube | `git diff` vacío y estado del proyecto, al cerrar E05 | E02, E04, E05 |
| OKR-3 **Aprendizaje cerrado** | Qué parte del ciclo se cumple con vídeos propios | Hay hipótesis; el ciclo no se ha completado | Todo vídeo publicado con 7 días tiene hipótesis y medición del día 7 | Un aprendizaje cambia de estado con datos propios | Cada idea nueva cita los aprendizajes que usa | Consulta al cerebro, cada domingo | E03, E05, E08 |

**Objetivo 2. Miguel obtiene un vídeo de viaje sin saber editar.**

| ID | Medida | Hoy | Aceptable | Bueno | Excelente | Cómo y cuándo se mide | Épicas |
|---|---|---|---|---|---|---|---|
| OKR-4 **Del viaje al montaje** | Hasta dónde llega una carpeta real de clips | No existe | Primer montaje completo y originales con el mismo hash | Además, 5 cambios pedidos en lenguaje natural, cada uno en su versión | Miguel aprueba el final sin abrir otro editor | Prueba de aceptación con material de Miguel, al cerrar E07 | E02, E07 |

**Objetivo 3. El sistema se amplía y se dirige sin programar en su núcleo.**

| ID | Medida | Hoy | Aceptable | Bueno | Excelente | Cómo y cuándo se mide | Épicas |
|---|---|---|---|---|---|---|---|
| OKR-5 **Ampliación por carpeta** | Qué se puede añadir solo con una carpeta que pasa `gate` | Cada herramienta se añade a mano | Una skill | Una skill y una integración | Las dos, y las usa un agente distinto de Claude Code | PR de prueba sin archivos del núcleo, al cerrar E09 | E01, E08, E09 |
| OKR-6 **Dirección desde el panel** | Qué hace Miguel sin terminal | No hay panel | Ver y aprobar | Ver, aprobar, recortar y pedir un cambio | Una semana de revisión solo con el panel | Guion de aceptación hecho por Miguel, al cerrar E10 | E10 |

**Contramedidas.**

- **CM-1, vigila OKR-1:** el gasto de ElevenLabs sigue dentro del tope del proyecto. Hoy son 1.000 créditos al
  día y 15.000 al mes (`RUTINA.md`).
- **CM-2, vigila OKR-1:** vídeos publicados que Miguel retira o corrige. Cada uno se anota con su causa.
- **CM-3, vigila OKR-4:** cambios que hay que pedir dos veces porque el agente no los aplicó como se pidió.

## Alcance y no objetivos

**Dentro de v1**

- Las diez capacidades de la [matriz](#matriz-de-capacidades).
- Redes: Instagram y YouTube. Nube: Google Drive. Voz: ElevenLabs. Motores: HyperFrames y ffmpeg.
- Migración del estudio, el cerebro, la cola y la publicación actuales.

**Más adelante**

| Qué | Qué lo traería |
|---|---|
| TikTok como borrador en el móvil | Que Miguel abra cuenta y el spike SP-9 confirme la vía |
| Reencuadre con seguimiento de sujeto | Que el recorte centrado con ajuste manual obligue a corregir la mayoría de los planos |
| Igualado automático de color | Que un LUT manual por cámara no baste con el material de Miguel |
| Postiz como publicador | Que haya más redes que las que compensa mantener con adaptadores propios |
| Espejo con borrado o `bisync` | Que dos máquinas editen a la vez el mismo proyecto |

**Nunca**

- Servicio alojado, multiusuario o abierto a internet.
- Medios en GitHub, tampoco con Git LFS.
- Publicación o consulta de redes por vías no oficiales.
- Vídeo generado de pago activado por defecto.
- Ida y vuelta con editores gráficos: la exportación es de un solo sentido (D7).

**Cambios sobre el sistema actual**

| Se mantiene | Cambia | Se añade | No debe cambiar |
|---|---|---|---|
| Ciclo de aprendizaje, umbrales, voces y reglas de guion | Guiones sueltos pasan a `mcc`; las fichas pasan a manifiestos | Proyectos, varias cuentas, YouTube, material real y panel | La cuenta sigue publicando durante la migración (D10) |

## Invariantes

Valen para todas las épicas y son de pasa o no pasa. Los requisitos siguen EARS en español:
`CUANDO` = WHEN, `MIENTRAS` = WHILE, `SI … ENTONCES` = IF … THEN, `DONDE` = WHERE, `debe` = shall.

- **INV-1 — Medios fuera de git:** SI un commit o una PR contiene un archivo de medios fuera de la carpeta de
  fixtures permitida, ENTONCES las guardas del repositorio deben rechazarlo.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-3 — Almacén fuera de git:** SI `MCC_CONTENT_ROOT` apunta dentro de un árbol de git, ENTONCES `mcc` debe
  terminar con error antes de escribir nada.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la
  publicación, ENTONCES `mcc` debe rechazar el envío.
- **INV-7 — Una sola vez:** `mcc` nunca debe enviar de nuevo una publicación ya enviada mientras no conste que la
  red no la publicó.
- **INV-8 — Pausa inmediata:** MIENTRAS un proyecto está en pausa, `mcc` debe rechazar todos sus envíos.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-10 — Etiqueta de IA:** SI un vídeo generado va a publicarse sin la etiqueta de contenido de IA de la red,
  ENTONCES `mcc` debe rechazar el envío.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-12 — Sincronizar no borra:** `push` y `pull` nunca deben borrar un archivo en ningún extremo.
  SI Miguel no ha confirmado la lista exacta en esa ejecución, ENTONCES `mcc` debe rechazar quitar un archivo de la nube.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

**Presupuesto confirmado** es un tope por servicio y periodo que Miguel aprueba una vez y queda en el proyecto.
Dentro del tope, el agente no vuelve a preguntar. **Autorización** puede ser por vídeo o un encargo permanente
para una cuenta; en un proyecto nuevo es por vídeo.

## Nombres compartidos y fronteras

| Nombre | Qué es | Estados | Dónde está su registro |
|---|---|---|---|
| Almacén | Carpeta de contenido señalada por `MCC_CONTENT_ROOT` | — | Disco local o carpeta compartida |
| Proyecto | Unidad de trabajo: una cuenta, un viaje o una serie | activo, en pausa, archivado | `project.yaml` |
| Cuenta | Perfil en una red, con referencia a su credencial | activa, sin credencial válida | `account.yaml` |
| Vídeo | Pieza con guion, montaje y versiones | Ver diagrama | `video.json` (el manifiesto) |
| Original | Archivo de cámara o recurso aportado | Inmutable | Almacén, con hash en el manifiesto |
| Render | Versión numerada de un vídeo | preview o final | Manifiesto |
| `edl.json` | Lista de decisiones de edición de material real | Versionada | Carpeta del vídeo |
| Publicación | Envío de un render a una cuenta | Ver diagrama | Un archivo por vídeo y cuenta |
| Autorización | Permiso de Miguel para publicar | vigente, retirada | `project.yaml` |
| Presupuesto | Tope de gasto por servicio y periodo | vigente, agotado, retirado | `project.yaml` |
| Aprendizaje | Afirmación comprobable | `hipotesis`, `indicio`, `probado`, `descartado` | Cerebro |
| Señal | Indicio de tendencia con fuente y fecha | reciente, caducada | Almacén del proyecto |
| Integración | Conexión declarada con un servicio externo | disponible, no disponible | Registro de integraciones |

Los nombres de archivo siguen la propuesta de la investigación C. La arquitectura fija la forma definitiva de
los esquemas; si cambia un nombre, se actualiza esta tabla.

```mermaid
erDiagram
    PROYECTO ||--o{ VIDEO : contiene
    PROYECTO }o--o{ CUENTA : "publica en"
    PROYECTO ||--o{ AUTORIZACION : registra
    PROYECTO ||--o{ PRESUPUESTO : limita
    VIDEO }o--o{ ORIGINAL : usa
    VIDEO ||--o{ RENDER : produce
    RENDER ||--o{ PUBLICACION : "se envia como"
    CUENTA ||--o{ PUBLICACION : recibe
    VIDEO }o--o| APRENDIZAJE : "pone a prueba"
```

**Estados de un vídeo**

```mermaid
stateDiagram-v2
    [*] --> idea
    idea --> script
    script --> production
    production --> render
    render --> review
    review --> approved
    review --> rejected
    review --> production: cambios
    rejected --> production
    approved --> review: render nuevo
    approved --> archived
    rejected --> archived
```

Un proyecto de material real puede pasar de `idea` a `production` sin guion.

**Estados de una publicación**

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> scheduled
    scheduled --> publishing
    scheduled --> draft: caducada o retirada
    publishing --> published: la red confirma
    publishing --> failed: consta que no salio
    failed --> scheduled
    published --> measured
```

**Fronteras**

| Sistema externo | Qué cruza | Quién manda al otro lado |
|---|---|---|
| Instagram (API de Meta) | Vídeo, texto, etiqueta de IA, métricas | Meta; la aplicación es de Miguel |
| YouTube (Data y Analytics) | Vídeo, privacidad, métricas | Google; proyecto y canal de Miguel |
| ElevenLabs | Texto, audio, tiempos y gasto | ElevenLabs; plan de Miguel |
| Google Drive, con rclone | Archivos de un proyecto | Google; cliente OAuth de Miguel |
| Sistema actual (`/mnt/project-files`) | Guiones, escenas, caché de voz, cerebro, cola y registro de publicados | La rutina actual hasta el relevo |
| Tareas programadas de Claude | Llamadas a `mcc` a la hora prevista | El proyecto de Claude |
| Claude Design | Diseño del panel | Miguel |
| Kdenlive | Exportación OTIO, solo de salida | Miguel |
| Agente (Claude Agent SDK) | Peticiones, permisos y respuestas | Anthropic; sesión de Miguel |
| Higgsfield y otros generadores | Petición, archivo y coste | El proveedor; cuenta de Miguel |

## Recorridos

**UJ-1: la rutina diaria (el agente en la nube, @gravedad.opcional)**

```mermaid
flowchart LR
    A[Medir lo publicado<br/>E05] --> B[Buscar señales<br/>E08]
    B --> C[Consultar cerebro<br/>E03]
    C --> D[Guion y datos<br/>E04, E08]
    D --> E[Voz, montaje y control<br/>E04]
    E --> F{¿Autorización<br/>vigente?}
    F -- sí --> G[Cola y publicación<br/>E05]
    F -- no --> H[Pedir a Miguel]
    H --> G
    G --> I[Actualizar aprendizajes<br/>E03]
```

Empieza a la hora programada y termina con un enlace publicado o un motivo escrito. Hasta E08, las señales se
buscan como hoy, en la web.

**UJ-2: Miguel abre una segunda cuenta.** Miguel dice qué nicho quiere probar. El agente crea el proyecto y la
cuenta (E02), prepara su conocimiento inicial como hipótesis (E03), produce un vídeo (E04) y pide aprobación.
Miguel conecta la cuenta y aprueba; el sistema publica y mide (E05).

**UJ-3: Miguel monta un viaje.** Miguel señala en el Mac una carpeta de GoPro y móvil. El agente registra los
originales, crea proxies, analiza y propone un primer montaje con el motivo de cada corte (E07). Miguel pide
«quita el trozo del coche y acaba con la playa»; el agente crea otra versión. Miguel aprueba, y el sistema
hace el render final. Si quiere, lo sincroniza con Drive (E06) o lo abre en Kdenlive.

**UJ-4: el sistema gana una herramienta.** Miguel pide probar un servicio. El agente añade una carpeta con la
integración y su skill, `gate` la valida (E01, E09), y Miguel crea la credencial y confirma el presupuesto.

**UJ-5: Miguel revisa desde el panel.** Miguel abre el panel en su Mac, ve lo pendiente, recorta el final de un
vídeo y escribe un cambio sobre un tramo. El agente entrega otra versión y Miguel la aprueba (E10). Para ver ahí
un vídeo hecho en la nube, antes se trae con `pull` (E06).

## Matriz de capacidades

| ID | Capacidad | Épica | OKR que mueve |
|---|---|---|---|
| CAP-1 | Gobierno y base del repositorio | E01 | OKR-1, OKR-5 |
| CAP-2 | Proyectos y almacén de contenido | E02 | OKR-1, OKR-2, OKR-4 |
| CAP-3 | Sincronización con la nube | E06 | Ninguno directo; permite UJ-5 con vídeos hechos en la nube |
| CAP-4 | Cerebro | E03 | OKR-3 |
| CAP-5 | Estudio de creación de vídeo generado | E04 | OKR-1, OKR-2 |
| CAP-6 | Publicación, cola y medición multi-cuenta | E05 | OKR-1, OKR-2, OKR-3 |
| CAP-7 | Sala de edición de material real | E07 | OKR-4 |
| CAP-8 | Suite de agentes creativos y tendencias | E08 | OKR-3, OKR-5 |
| CAP-9 | Integraciones y extensibilidad | E09 | OKR-5 |
| CAP-10 | Panel de control | E10 | OKR-6 |

## Mapa de épicas

El número es el orden de construcción. **Primera épica: E01**, porque las guardas deben existir antes de que
entre código que maneje medios o claves. Al cerrar E05 ya hay un producto útil: la rutina actual, relevada.

### E01: Gobierno y base del repositorio

- **Capacidad:** CAP-1. **Mueve:** OKR-1, OKR-5. **Necesita:** nada.
- **Entrega:** las reglas, la CI y las guardas que permiten a varios agentes trabajar sin romper los invariantes.
- **Terminada cuando:** una PR con un vídeo renombrado a `.txt` o una clave falsa no pasa `gate`, y una PR
  correcta genera una propuesta de versión.
- **Reservado para esta épica:** flujos reutilizables de seguridad y frontend de la factory (D1); BMAD 7.3.0 fijado
  por etiqueta (D2); `.agents/skills/` enlazado en `.claude/skills/` (D8).

### E02: Proyectos y almacén de contenido

- **Capacidad:** CAP-2. **Mueve:** OKR-1, OKR-2, OKR-4. **Necesita:** E01.
- **Entrega:** la CLI `mcc` con la que el agente crea proyectos y cuentas, y lleva el estado de cada vídeo.
- **Terminada cuando:** se crean dos proyectos, se borra el índice y `mcc` devuelve los mismos datos tras rehacerlo.
- **Reservado para esta épica:** manifiestos con `schema_version`; SQLite como índice (D5); el índice no debe
  depender de que la carpeta compartida admita bloqueos de SQLite.

### E03: Cerebro

- **Capacidad:** CAP-4. **Mueve:** OKR-3. **Necesita:** E02.
- **Entrega:** conocimiento general en el repositorio, conocimiento de cada proyecto en el almacén y un ciclo de
  aprendizaje que el agente consulta antes de trabajar.
- **Terminada cuando:** todo el contenido de `/mnt/project-files/cerebro` está migrado y la comparación da el mismo
  resultado que `cerebro.py` con los mismos datos.
- **Reservado para esta épica:** carpetas `nichos`, `plataformas`, `herramientas`, `aprendizajes` y `videos`;
  umbrales 5, 10 y 1,5; caducidad de 90 días.

### E04: Estudio de creación de vídeo generado

- **Capacidad:** CAP-5. **Mueve:** OKR-1, OKR-2. **Necesita:** E02 y E03.
- **Entrega:** el camino de un guion a un render revisado, con voz, animación, subtítulos y control de calidad.
- **Terminada cuando:** un guion ya publicado se vuelve a producir desde el repositorio, sin gasto de voz, y pasa
  el control de calidad.
- **Reservado para esta épica:** los ajustes de Fernando y Tony que ya funcionan; vídeo vertical y horizontal
  1920x1080; piezas reutilizables (planetas, lotería, noche); la clave puede inyectarla la red del entorno y no
  estar en una variable; fuera de ese entorno, ElevenLabs responde 401.

### E05: Publicación, cola y medición multi-cuenta

- **Capacidad:** CAP-6. **Mueve:** OKR-1, OKR-2, OKR-3. **Necesita:** E02, E03 y E04.
- **Entrega:** cola, publicación y medición para varias cuentas de Instagram y YouTube, y el relevo de la rutina.
- **Terminada cuando:** la prueba en paralelo acaba sin diferencias sin explicar, Miguel acepta el relevo y se
  alcanza la banda aceptable de OKR-1.
- **Reservado para esta épica:** límites actuales (un vídeo al día, un tope de 20 horas de retraso, 5 intentos de
  subida); vídeo de reserva; tareas de las 09:39 y 20:48 en Madrid; comparación semanal del domingo; no contestar
  comentarios sin permiso.

### E06: Sincronización con la nube

- **Capacidad:** CAP-3. **Mueve:** ningún OKR directo. **Necesita:** E02.
- **Entrega:** `push` y `pull` por proyecto entre el almacén y Google Drive, para quien lo active.
- **Terminada cuando:** un proyecto subido desde una máquina se baja en otra con los mismos hashes.
- **Reservado para esta épica:** rclone detrás de un backend intercambiable (D6); cliente OAuth propio, porque el
  compartido de rclone se retira en 2026; ámbito `drive` si se quiere ver lo subido desde el móvil.

### E07: Sala de edición de material real

- **Capacidad:** CAP-7. **Mueve:** OKR-4. **Necesita:** E02, y E04 para títulos y animaciones.
- **Entrega:** el paso de una carpeta de clips a un montaje revisable y corregible en lenguaje natural.
- **Terminada cuando:** se alcanza la banda aceptable de OKR-4 con material de Miguel.
- **Reservado para esta épica:** HDR a SDR; LUT manual por cámara; estabilización con Gyroflow en el Mac y `vidstab`
  como alternativa; recorte vertical centrado con ajuste manual; títulos y animaciones con transparencia en
  HyperFrames; `video-use` como referencia, con faster-whisper en lugar del servicio de pago.

### E08: Suite de agentes creativos y tendencias

- **Capacidad:** CAP-8. **Mueve:** OKR-3, OKR-5. **Necesita:** E03 y E04.
- **Entrega:** subagentes y skills con método creativo, y señales de tendencias para proponer ideas con motivo.
- **Terminada cuando:** el agente propone una semana de ideas para dos nichos y cada una enlaza su señal o
  aprendizaje, su hipótesis y sus fuentes.
- **Reservado para esta épica:** roles de estrategia, documentación, guion, dirección visual, edición y revisión;
  fuentes de v1: YouTube, Wikipedia, GDELT, RSS y RSS de Google Trends; el módulo `creative` de BMAD; reglas de
  guion de `RUTINA.md`.

### E09: Integraciones y extensibilidad

- **Capacidad:** CAP-9. **Mueve:** OKR-5. **Necesita:** E01, E02 y E04.
- **Entrega:** un registro donde se añaden servicios, MCP y skills sin tocar el núcleo, con gasto controlado.
- **Terminada cuando:** se añade una integración de ejemplo solo con una carpeta, y una petición a Higgsfield sin
  presupuesto se rechaza sin contactar con el proveedor.
- **Reservado para esta épica:** generaliza el control de gasto que E04 ya aplica a ElevenLabs; interfaz única
  `generate(kind, prompt, refs, budget)`; MCP oficial alojado de ElevenLabs, porque el local está archivado; CLI o
  MCP de Higgsfield.

### E10: Panel de control

- **Capacidad:** CAP-10. **Mueve:** OKR-6. **Necesita:** E02, E04, E05 y E07; E06 para vídeos hechos en la nube.
- **Entrega:** una interfaz local para que Miguel revise, recorte y hable con el agente.
- **Terminada cuando:** Miguel completa UJ-5 sin terminal.
- **Reservado para esta épica:** cuatro pantallas (biblioteca, detalle con recorte, cola de revisión y chat); Hono y
  React/Vite (D3); el paquete de Claude Design se guarda en `docs/design/` como especificación visual.

## Requisitos funcionales por épica

Cada requisito es una condición comprobable. El refinamiento de cada épica puede añadir detalle, pero no
contradecir estos requisitos. Los invariantes se aplican siempre y no se repiten aquí. La sintaxis de los
subcomandos la decide la arquitectura.

### Requisitos de E01 (CAP-1)

- **E01-REQ-01 — Instrucciones únicas:** El repositorio debe tener en `AGENTS.md` las reglas comunes para cualquier
  agente.
- **E01-REQ-02 — Constitución:** El repositorio debe tener una constitución que recoja INV-1 a INV-13.
- **E01-REQ-03 — Contrato de la factory:** `factory.yml` debe declarar los componentes, sus órdenes de comprobación
  y sus rutas.
- **E01-REQ-04 — Check único:** CUANDO se abre o actualiza una PR, la CI debe publicar un único resultado `gate` que
  agrupe estilo, tipos, tests, cobertura, arquitectura y guardas.
- **E01-REQ-05 — Fallo cerrado:** SI una comprobación obligatoria falla, se cancela o no se ejecuta, ENTONCES `gate`
  debe fallar. Solo admite un trabajo saltado si es `python`, `studio`, `contracts`, `docs`, `dashboard` o
  `dashboard-e2e`, y `changes` terminó bien y declaró que no hacía falta.
- **E01-REQ-06 — Medios por contenido:** CUANDO la CI revisa una PR, la guarda de medios debe identificar los
  archivos por su contenido, no solo por su extensión.
- **E01-REQ-07 — Historial completo:** CUANDO la CI revisa una PR, las guardas de medios y secretos deben examinar
  todos sus commits.
- **E01-REQ-08 — Guardas locales:** CUANDO se crea un commit, los hooks locales deben ejecutar las guardas de medios
  y secretos.
- **E01-REQ-09 — Atajos prohibidos:** SI Claude Code intenta usar `git add -f` o `--no-verify`, ENTONCES el hook del
  agente debe bloquear la orden.
- **E01-REQ-10 — Una historia por PR:** SI una PR no identifica su historia y no es de versión ni de dependencias,
  ENTONCES `gate` debe fallar.
- **E01-REQ-11 — Versiones:** CUANDO se integra un cambio en `main`, release-please debe actualizar la propuesta de
  versión y su registro de cambios.
- **E01-REQ-12 — Entorno incompleto:** SI falta una herramienta necesaria, ENTONCES la comprobación de entorno debe
  indicar cuál y cómo instalarla en ese sistema.

### Requisitos de E02 (CAP-2)

- **E02-REQ-01 — Crear proyecto:** CUANDO se pide un proyecto nuevo, `mcc` debe crear su carpeta y una configuración
  válida en el almacén.
- **E02-REQ-02 — Varias cuentas:** DONDE un proyecto publica, `mcc` debe permitir asociarle una o más cuentas.
- **E02-REQ-03 — Permisos y topes:** `mcc` debe guardar en cada proyecto sus autorizaciones y presupuestos, con
  fecha y origen de la decisión.
- **E02-REQ-04 — Almacén no válido:** SI `MCC_CONTENT_ROOT` falta, no existe o no admite escritura, ENTONCES `mcc`
  debe terminar con un error que indique la causa.
- **E02-REQ-05 — Transición prohibida:** SI se pide un cambio de estado no permitido, ENTONCES `mcc` debe
  rechazarlo e indicar los estados posibles.
- **E02-REQ-06 — Historial:** CUANDO cambia un estado, `mcc` debe añadir al historial la fecha, el autor y el estado
  anterior.
- **E02-REQ-07 — Escritura completa:** SI una escritura se interrumpe, ENTONCES `mcc` debe conservar íntegro el
  manifiesto anterior.
- **E02-REQ-08 — Conflicto de escritura:** SI el manifiesto cambió desde que se leyó, ENTONCES `mcc` debe rechazar la
  escritura con un error de conflicto.
- **E02-REQ-09 — Manifiesto no válido:** SI un manifiesto no cumple su esquema, ENTONCES `mcc` debe señalar el archivo
  y el campo sin modificarlo.
- **E02-REQ-10 — Índice reconstruible:** CUANDO se pide rehacer el índice, `mcc` debe reconstruirlo solo a partir de
  los archivos del almacén.
- **E02-REQ-11 — Consulta:** CUANDO se listan vídeos, `mcc` debe permitir filtrarlos por proyecto, cuenta y estado.
- **E02-REQ-12 — Archivar:** CUANDO se archiva un proyecto, `mcc` debe conservar todos sus archivos.

### Requisitos de E03 (CAP-4)

- **E03-REQ-01 — Migración completa:** CUANDO se migra el cerebro actual, `mcc` debe conservar el texto, la fuente, la
  fecha y el estado de cada documento.
- **E03-REQ-02 — Informe de migración:** CUANDO termina la migración, `mcc` debe listar cada archivo de origen con su
  destino o el motivo de su exclusión.
- **E03-REQ-03 — Dos ámbitos:** El cerebro debe guardar el conocimiento de un proyecto en su almacén y el general en
  el repositorio.
- **E03-REQ-04 — Contexto de trabajo:** CUANDO el agente pide contexto para un proyecto, `mcc` debe devolver el
  conocimiento aplicable con su estado y su ruta.
- **E03-REQ-05 — Estimaciones:** SI una cifra no tiene fuente externa, ENTONCES el cerebro debe marcarla como
  `estimación`.
- **E03-REQ-06 — Caducidad:** SI un dato de requisitos, precios o normas tiene más de 90 días, ENTONCES `mcc` debe
  marcarlo para revisión.
- **E03-REQ-07 — Comparación justa:** CUANDO se comparan vídeos, `mcc` debe agrupar solo los de igual nicho, red, tipo
  y día de medición.
- **E03-REQ-08 — Resultado de la comparación:** CUANDO se comparan vídeos, `mcc` debe devolver la mediana y el número
  de vídeos de cada opción.
- **E03-REQ-09 — Muestra corta:** SI una opción tiene menos de 5 vídeos, ENTONCES `mcc` debe marcar la comparación
  como insuficiente.
- **E03-REQ-10 — Cambio de certeza:** SI los datos no alcanzan el umbral de un estado, ENTONCES `mcc` debe rechazar el
  paso del aprendizaje a ese estado.
- **E03-REQ-11 — Otro nicho:** CUANDO un aprendizaje se aplica a otro nicho o red, `mcc` debe tratarlo ahí como
  `hipotesis`.

### Requisitos de E04 (CAP-5)

- **E04-REQ-01 — Migración del estudio:** CUANDO se migra el estudio actual, `mcc` debe listar cada guion, escena,
  recurso y audio guardado con su destino o el motivo de su exclusión.
- **E04-REQ-02 — Caché de voz:** CUANDO un párrafo tiene el mismo texto, voz y ajustes que uno guardado, `mcc` debe
  usar el audio guardado sin llamar a ElevenLabs.
- **E04-REQ-03 — Gasto previo:** CUANDO se pide una voz, `mcc` debe calcular los créditos estimados antes de la primera
  llamada.
- **E04-REQ-04 — Revisión de voz:** CUANDO se genera una toma, `mcc` debe marcar las repeticiones, los añadidos y las
  pausas que no estén en el guion.
- **E04-REQ-05 — Tope de tomas:** SI tres tomas no pasan la revisión, ENTONCES `mcc` debe detener la generación e
  indicar las frases que fallan.
- **E04-REQ-06 — Subtítulos sincronizados:** DONDE la voz incluye tiempos por palabra, el estudio debe usarlos en los
  subtítulos.
- **E04-REQ-07 — Formatos:** El estudio debe producir vídeo vertical de 1080x1920 y horizontal de 1920x1080.
- **E04-REQ-08 — Hoja de fotogramas:** CUANDO una composición está lista, `mcc` debe generar una hoja de fotogramas con
  la marca de tiempo de cada uno.
- **E04-REQ-09 — Revisión visual obligatoria:** SI la hoja de fotogramas no consta como revisada, ENTONCES `mcc` debe
  rechazar el render final.
- **E04-REQ-10 — Control de calidad:** CUANDO termina un render final, `mcc` debe comprobar su duración, resolución,
  audio y volumen frente al perfil del proyecto.
- **E04-REQ-11 — Render rechazado:** SI el control de calidad falla, ENTONCES `mcc` debe impedir el paso a `review` e
  indicar cada fallo.
- **E04-REQ-12 — Sin servicio de voz:** SI ElevenLabs no responde o rechaza la clave, ENTONCES `mcc` debe conservar los
  párrafos ya generados.

El perfil inicial de volumen es −14 LUFS, el que ya usa el estudio. No es una norma oficial de las redes.

### Requisitos de E05 (CAP-6)

- **E05-REQ-01 — Traspaso:** CUANDO se migra la publicación, `mcc` debe importar la cola, los publicados y la
  autorización permanente de @gravedad.opcional.
- **E05-REQ-02 — Un solo publicador:** MIENTRAS dura la prueba en paralelo, `mcc` debe limitarse a ensayar las
  publicaciones de esa cuenta.
- **E05-REQ-03 — Informe de la prueba:** CUANDO termina cada día de prueba, `mcc` debe listar las diferencias con la
  rutina actual en vídeo, texto y hora.
- **E05-REQ-04 — Un envío por ejecución:** CUANDO se ejecuta la cola, `mcc` debe enviar como máximo una publicación
  vencida por cuenta.
- **E05-REQ-05 — Validación previa:** SI una publicación incumple los límites de la red o no indica privacidad en
  YouTube, ENTONCES `mcc` debe rechazarla antes de subir el vídeo.
- **E05-REQ-06 — Aprobación ligada al render:** SI el render cambia después de su aprobación, ENTONCES `mcc` debe
  devolver el vídeo a `review`.
- **E05-REQ-07 — Resultado dudoso:** SI la red no confirma el envío, ENTONCES `mcc` debe mantener la publicación en
  `publishing` hasta comprobar la cuenta.
- **E05-REQ-08 — Reintento de subida:** SI falla la subida antes de la orden de publicar, ENTONCES `mcc` debe
  repetirla hasta un máximo de 5 intentos.
- **E05-REQ-09 — Publicación caducada:** SI una publicación lleva más de 20 horas de retraso, ENTONCES `mcc` debe
  retirarla de la cola y pedir una hora nueva.
- **E05-REQ-10 — Reserva:** DONDE el proyecto tiene un vídeo de reserva autorizado, `mcc` debe usarlo cuando el hueco
  del día no tiene publicación.
- **E05-REQ-11 — Mediciones:** CUANDO una publicación cumple 2, 7 y 28 días, `mcc` debe añadir una medición con su
  fecha sin cambiar las anteriores.
- **E05-REQ-12 — Credencial no válida:** SI la red rechaza la credencial, ENTONCES `mcc` debe detener los envíos de esa
  cuenta e indicar cómo renovarla.

### Requisitos de E06 (CAP-3)

- **E06-REQ-01 — Opcional por proyecto:** DONDE un proyecto no tiene nube configurada, `mcc` debe ofrecer las demás
  operaciones sin pedirla.
- **E06-REQ-02 — Diferencias:** CUANDO se consulta la sincronización, `mcc` debe listar lo que está solo en local, solo
  en la nube y lo que difiere.
- **E06-REQ-03 — Plan antes de copiar:** SI `push` o `pull` no se confirma, ENTONCES `mcc` debe mostrar el plan sin
  copiar archivos.
- **E06-REQ-04 — Conflicto:** SI un archivo difiere en los dos extremos, ENTONCES `mcc` debe conservar ambas versiones
  y marcar el conflicto.
- **E06-REQ-05 — Exclusiones:** `mcc` debe excluir de la sincronización el índice, los temporales y las credenciales.
- **E06-REQ-06 — Comprobación:** CUANDO termina una copia, `mcc` debe comparar el hash de cada archivo en los dos
  extremos.
- **E06-REQ-07 — Copia interrumpida:** CUANDO se repite una copia interrumpida, `mcc` debe transferir solo los archivos
  que faltan.
- **E06-REQ-08 — Proyecto ocupado:** MIENTRAS se escribe un render del proyecto, `mcc` debe rechazar su sincronización.
- **E06-REQ-09 — Límite de la nube:** SI la nube rechaza una copia por espacio o cuota, ENTONCES `mcc` debe detenerse y
  listar lo pendiente.
- **E06-REQ-10 — Recomendar limpieza:** CUANDO se consulta la limpieza de la nube, `mcc` debe listar los vídeos
  publicados hace 14 días o más cuya copia en la nube es idéntica a la local.
- **E06-REQ-11 — Limpiar con confirmación:** CUANDO Miguel confirma
  una lista de vídeos recomendados, `mcc` debe llevar su copia de la nube a la papelera sin tocar la local.

### Requisitos de E07 (CAP-7)

- **E07-REQ-01 — Ingesta:** CUANDO se registra una carpeta de clips, `mcc` debe guardar el hash y los datos técnicos de
  cada original.
- **E07-REQ-02 — Archivo ilegible:** SI un clip no se puede leer, ENTONCES `mcc` debe registrar el fallo y continuar con
  los demás.
- **E07-REQ-03 — Capítulos de GoPro:** CUANDO una grabación está partida en capítulos, `mcc` debe tratarlos como un
  clip continuo en su orden.
- **E07-REQ-04 — Proxies:** CUANDO se registra un original, `mcc` debe crear un proxy SDR de fotogramas constantes.
- **E07-REQ-05 — Análisis legible:** CUANDO se analiza un clip, `mcc` debe producir puntuaciones por tramo, hojas de
  fotogramas y transcripción si hay voz.
- **E07-REQ-06 — Ritmo:** DONDE el montaje lleva música, `mcc` debe calcular sus pulsos para que el agente coloque los
  cortes.
- **E07-REQ-07 — Motivo del corte:** `edl.json` debe indicar el motivo de cada tramo elegido.
- **E07-REQ-08 — Decisión no válida:** SI `edl.json` cita una fuente ausente o un tramo fuera de ella, ENTONCES `mcc`
  debe rechazar el render e indicar la entrada.
- **E07-REQ-09 — Versiones:** CUANDO se aplica un cambio, `mcc` debe crear una versión nueva de `edl.json` y de su
  render.
- **E07-REQ-10 — Vista previa y final:** `mcc` debe usar proxies en la vista previa y originales o sus derivados
  estabilizados en el render final.
- **E07-REQ-11 — Música sin licencia:** SI una pista no tiene licencia registrada, ENTONCES `mcc` debe rechazar el
  render final.
- **E07-REQ-12 — Exportación:** CUANDO se pide retocar a mano, `mcc` debe exportar el montaje a OpenTimelineIO e
  indicar qué efectos no se trasladan.

### Requisitos de E08 (CAP-8)

- **E08-REQ-01 — Skills portables:** Cada skill de contenido debe usar solo los campos del estándar Agent Skills.
- **E08-REQ-02 — Contrato del subagente:** Cada subagente debe declarar su función, su entrada, su salida y sus
  herramientas permitidas.
- **E08-REQ-03 — Señales:** CUANDO se buscan tendencias, `mcc` debe guardar cada señal con su enlace, fuente y fecha.
- **E08-REQ-04 — Caché diaria:** CUANDO una consulta se repite el mismo día, `mcc` debe devolver las señales guardadas.
- **E08-REQ-05 — Fuente caída:** SI una fuente falla, ENTONCES `mcc` debe usar las demás e indicar la que falta.
- **E08-REQ-06 — Fuentes sin API permitida:** DONDE una red no permite la consulta automática, `mcc` debe aceptar como
  señal un enlace aportado por Miguel.
- **E08-REQ-07 — Idea justificada:** SI una idea del agente no cita una señal o un aprendizaje, ENTONCES `mcc` debe
  rechazar su paso a `script`.
- **E08-REQ-08 — Una sola variable:** CUANDO una idea entra en producción, `mcc` debe registrar su hipótesis y la única
  variable que cambia.
- **E08-REQ-09 — Doble fuente:** SI un dato del guion no tiene dos fuentes, una oficial o calculada, ENTONCES la
  revisión debe rechazar el guion.
- **E08-REQ-10 — Revisión separada:** CUANDO se termina un guion, debe revisarlo un subagente distinto del que lo
  escribió.
- **E08-REQ-11 — Temas excluidos:** SI una idea trata un tema excluido por el proyecto, ENTONCES la revisión debe
  rechazarla.

### Requisitos de E09 (CAP-9)

- **E09-REQ-01 — Declaración:** Cada integración debe declarar sus operaciones, credenciales, dominios y si cobra.
- **E09-REQ-02 — Descubrimiento:** CUANDO se añade una carpeta de integración válida, `mcc` debe ofrecerla sin cambios
  en el núcleo.
- **E09-REQ-03 — Contrato incumplido:** SI una skill o integración no cumple su contrato, ENTONCES `gate` debe fallar e
  indicar el campo.
- **E09-REQ-04 — Credencial ausente:** SI falta la credencial de una integración, ENTONCES `mcc` debe marcarla como no
  disponible sin afectar a las demás.
- **E09-REQ-05 — Coste antes de gastar:** CUANDO se pide una operación de pago, `mcc` debe mostrar su coste estimado y
  el saldo del presupuesto.
- **E09-REQ-06 — Coste desconocido:** SI el proveedor no permite estimar el coste, ENTONCES `mcc` debe pedir un tope
  confirmado para esa operación.
- **E09-REQ-07 — Procedencia:** CUANDO una integración genera un archivo, `mcc` debe registrar proveedor, modelo,
  petición y coste.
- **E09-REQ-08 — Fallo con cargo:** SI una operación de pago falla con resultado desconocido, ENTONCES `mcc` debe anotar
  el gasto posible y no repetirla sola.
- **E09-REQ-09 — MCP sin claves:** La configuración de MCP del repositorio debe usar variables de entorno u OAuth para
  las credenciales.
- **E09-REQ-10 — Terceros fijados:** SI una skill de terceros no está fijada a una versión o commit, ENTONCES `gate`
  debe fallar.
- **E09-REQ-11 — Higgsfield desactivado:** `mcc` debe entregar la integración de Higgsfield desactivada en cada
  proyecto.
- **E09-REQ-12 — Guía de ampliación:** El repositorio debe incluir una plantilla y una guía comprobada en CI para añadir
  una skill y una integración.

### Requisitos de E10 (CAP-10)

- **E10-REQ-01 — Biblioteca:** El panel debe mostrar los vídeos de cada proyecto con su estado y su última versión.
- **E10-REQ-02 — Reproducción:** CUANDO Miguel abre un vídeo, el panel debe permitir saltar a cualquier instante.
- **E10-REQ-03 — Misma puerta:** CUANDO Miguel aprueba, rechaza o recorta, el panel debe ejecutar la operación con
  `mcc`.
- **E10-REQ-04 — Recorte:** CUANDO Miguel fija una entrada y una salida, el panel debe pedir una versión nueva con ese
  tramo.
- **E10-REQ-05 — Recorte no válido:** SI la salida no es posterior a la entrada, ENTONCES el panel debe rechazar el
  recorte.
- **E10-REQ-06 — Cambio sobre un tramo:** CUANDO Miguel pide un cambio, el panel debe enviar al agente el proyecto, el
  vídeo, la versión y el tramo.
- **E10-REQ-07 — Progreso:** MIENTRAS el agente trabaja, el panel debe mostrar sus mensajes y la operación en curso.
- **E10-REQ-08 — Permisos:** SI el agente pide un permiso, ENTONCES el panel debe esperar la respuesta de Miguel.
- **E10-REQ-09 — Solo local:** El panel debe escuchar solo en `127.0.0.1`.
- **E10-REQ-10 — Petición ajena:** SI una petición no trae una sesión válida o viene de otro origen, ENTONCES el panel
  debe rechazarla.
- **E10-REQ-11 — Agente no disponible:** SI el agente no responde, ENTONCES el panel debe mantener la revisión y el
  recorte.
- **E10-REQ-12 — Cambios externos:** CUANDO un vídeo cambia fuera del panel, el panel debe mostrar su estado nuevo sin
  reiniciarse.

## Requisitos no funcionales

| ID | Requisito | Comprobación |
|---|---|---|
| NFR-1 **Plataformas** | El sistema debe funcionar en macOS y en Linux | Suite de tests en ambos |
| NFR-2 **Sin GPU** | E01 a E06, E08 y E09 deben funcionar en el contenedor de la nube sin GPU | Producción completa de un vídeo de prueba en el contenedor |
| NFR-3 **Sin conexión** | Todo lo que no llame a un servicio externo debe funcionar sin red | Suite de tests con la red cortada |
| NFR-4 **Render repetible** | Con las mismas entradas, versiones y máquina, dos renders deben dar los mismos fotogramas y el mismo audio decodificados | Comparación de hashes; HyperFrames, sujeto a SP-4 |
| NFR-5 **Cobertura** | El código propio de cada componente debe tener al menos un 80 % de cobertura de líneas | `gate` |
| NFR-6 **Límites del núcleo** | El dominio no debe depender de proveedores, de la CLI ni del panel | Herramienta de arquitectura en `gate` (D3) |
| NFR-7 **Ampliación** | Añadir una skill, integración, red o nube no debe exigir cambios en las existentes | Test de contrato con un ejemplo de cada una |
| NFR-8 **Coste cero** | Los tests y el camino básico no deben necesitar servicios de pago | CI sin credenciales de pago |
| NFR-9 **Trabajos reanudables** | Un trabajo de medios interrumpido no debe dejar un archivo parcial como válido | Test que corta el proceso |
| NFR-10 **Fixtures** | Los tests deben usar medios sintéticos generados al ejecutarse o los de la carpeta permitida | Guarda de medios |
| NFR-11 **Idioma** | La documentación y los mensajes deben estar en español; los identificadores, en inglés | Revisión de la PR (D11) |

La igualdad de NFR-4 no se exige entre macOS y Linux. ElevenLabs y los generadores externos no son repetibles:
se guarda su resultado y se reutiliza.

## Intervención humana

**El agente se detiene y pregunta a Miguel**

| Momento | Qué decide Miguel | Si no contesta |
|---|---|---|
| Aprobación de este PRD y de la arquitectura | Alcance, bandas y preguntas abiertas | No empieza la construcción de las épicas afectadas |
| Primer envío de una cuenta | Aprobación por vídeo o encargo permanente | No se publica |
| Gasto nuevo o ampliación | Tope por servicio y periodo | No se gasta |
| Relevo de la rutina | Pasar la cuenta a `mcc` | Sigue la rutina actual |
| Retirada de la carpeta antigua | Archivarla o borrarla | Se conserva |
| Primer montaje y final de un viaje | Cambios o aprobación | El vídeo queda en `review` |
| Material privado hacia un servicio externo | Permitirlo o no en ese proyecto | No se envía |

El encargo permanente de @gravedad.opcional (`RUTINA.md`, 2026-12-22) cubre solo esa cuenta. No pasa a otras.

**Solo lo puede hacer Miguel**

| Qué | Para |
|---|---|
| Autorizar cada cuenta de Instagram en su aplicación de Meta y renovar claves | E05 |
| Crear el canal de YouTube, el proyecto de Google Cloud y su cliente OAuth | E05 |
| Crear el cliente OAuth de Google Drive y dar el permiso a rclone | E06 |
| Aportar una carpeta de clips de prueba, y los modelos de GoPro, móvil y Mac | E07 |
| Escuchar y dar el visto bueno a una voz o una marca nueva | E04 |
| Contratar Higgsfield u otro servicio, si quiere usarlo | E09 |
| Diseñar el panel en Claude Design y entregar el paquete | E10 |
| Iniciar sesión en Claude Code en su Mac | E10 |

El agente prepara los pasos y los textos de cada punto. Ninguna credencial se envía por el chat.

## Decisiones aplazadas, spikes y riesgos

### Preguntas abiertas

Miguel aprobó la especificación el 2026-12-23.

| ID | Pregunta | Valor de trabajo hasta decidir | Quién la cierra | Cuándo |
|---|---|---|---|---|
| OQ-1 | ¿Son correctas las bandas de los OKR? | Las propuestas | Miguel | Aprobación del PRD |
| OQ-2 | ¿Quién integra las PR en `main`, la PO o Miguel? | **Cerrada:** Claude fusiona cada PR con `gate` en verde y revisión de otro agente; Miguel aprueba la especificación y los cambios de reglas | Miguel | Cerrada el 2026-12-23 |
| OQ-3 | ¿Permite su plan de GitHub exigir `gate` y bloquear archivos en un repositorio privado? | CI y hooks, sin bloqueo del servidor | Miguel, con la comprobación de E01 | E01 |
| OQ-4 | ¿Cuántos días dura la prueba en paralelo? | 7 días | Miguel | Antes del relevo, E05 |
| OQ-5 | ¿Está creado el canal de YouTube y con qué cuenta de Google? | E05 se cierra con Instagram y deja YouTube probado en ensayo | Miguel | Antes de E05 |
| OQ-6 | ¿Qué segunda cuenta o nicho se prueba? | Un proyecto de prueba sin publicar | Miguel | Antes de cerrar E05 |
| OQ-7 | ¿Cuánto espacio de Drive hay y qué se sube: todo, o solo proyectos y renders? | Sin originales salvo petición | Miguel | Antes de E06 |
| OQ-8 | ¿Verá rclone todo Drive o solo lo que él cree? Lo segundo impide ver clips subidos desde el móvil. | Solo lo que él cree | Miguel | Antes de E06 |
| OQ-9 | ¿Se copian los originales al almacén o se enlazan donde estén? | **Cerrada por AD-20:** la ingesta los copia; con `--reference` los registra donde están. INV-4 se cumple en ambos casos | Arquitecto | Cerrada el 2026-12-23 |
| OQ-10 | ¿Qué modelos de GoPro, móvil y Mac usa Miguel? | Ninguno supuesto | Miguel | Antes de E07 |
| OQ-11 | ¿Necesita Miguel el panel en el móvil? Con D9 solo se abre en el Mac. | No; en el móvil decide por el chat | Miguel | Diseño de E10 |
| OQ-12 | ¿Puede esperar algo tras una primera versión? Candidatas: E06, E09 y E10. | **Cerrada:** Miguel: todo de corrido, sin recortar; después se prueba y se afina | Miguel | Cerrada el 2026-12-23 |
| OQ-13 | ¿Se mide también a 1 y 24 horas, como propone la investigación? | No; 2, 7 y 28 días, como hoy | PO | Refinamiento de E05 |
| OQ-14 | ¿Puede añadir Miguel `instagram_manage_insights` a la credencial de Meta? Sin él no hay visitas y no se cumple OKR-3. | Se miden me gusta y comentarios | Miguel | Antes de E05, cuanto antes |
| OQ-15 | ¿Acepta que el modelo del agente reciba hojas de fotogramas y transcripciones de sus viajes? | No se envían hasta que lo diga, por proyecto | Miguel | Antes de E07 |
| OQ-16 | ¿Qué licencia tiene la tipografía `estudio/assets/f.woff2`? | No se versiona; se lee del almacén | Agente | Antes de E04 |

### Spikes

Cada uno contesta algo que la investigación dejó sin verificar. Se hace antes de refinar las historias afectadas.

| ID | Qué hay que comprobar | Épica |
|---|---|---|
| SP-1 | Una misma aplicación de Meta publica en dos cuentas propias, con qué nivel de acceso y con qué caducidad de clave. La subida reanudable ya funciona en la cuenta actual. | E05 |
| SP-2 | Un proyecto nuevo de Google sube un vídeo público a YouTube, y su permiso no caduca a los 7 días | E05 |
| SP-3 | Cómo se declara contenido de IA por la API de YouTube, exigido por INV-10 | E05 |
| SP-4 | HyperFrames da fotogramas idénticos en dos renders, en Mac y en el contenedor | E04 |
| SP-5 | rclone con cliente propio sube y baja varios GB, y puede usarse también desde la nube | E06 |
| SP-6 | `edl.json` a OTIO y a Kdenlive, con clips mezclados de GoPro y móvil | E07 |
| SP-7 | Gyroflow por línea de órdenes y conversión HDR a SDR con el material y el Mac de Miguel | E07 |
| SP-8 | Velocidad y calidad de faster-whisper en español con viento | E07 |
| SP-9 | Normas de TikTok y envío de un borrador; solo si se activa esa red | Más adelante |
| SP-10 | Límites y condiciones reales de cada fuente de tendencias; los RSS de Google están sin verificar | E08 |
| SP-11 | Coste y vía de acceso vigentes de Higgsfield | E09 |
| SP-12 | Uso del SDK del agente con la suscripción Max en un panel personal y local | E10 |
| SP-13 | En el montaje de la nube: si `os.replace` es atómico, cuánto tarda otra máquina en ver un cambio y si se conservan los añadidos | E02 |
| SP-14 | httpx a través del proxy de la nube, sin clave, con una voz real corta | E04 |
| SP-15 | Capas de HyperFrames con transparencia sobre material real | E07 |

### Riesgos

| Riesgo | Qué se hace |
|---|---|
| Los dos sistemas publican lo mismo durante el relevo | INV-7, E05-REQ-01 y E05-REQ-02; solo un sistema tiene permiso de envío |
| Una red limita o suspende cuentas por contenido repetitivo o automatizado | Solo API oficiales, etiqueta de IA y sin copiar el mismo archivo entre cuentas. Las normas se revisan cada 90 días |
| La nube y el Mac tienen almacenes distintos y Miguel no ve lo que espera | Cada proyecto indica dónde se trabaja; hasta E06 no se promete verlo en ambos |
| La CI detecta un medio cuando ya se ha subido | La primera barrera es local: INV-3 y E01-REQ-08. La CI impide integrarlo |
| Drive se confunde con una copia de seguridad | La guía de E06 lo advierte; los originales de Miguel necesitan otra copia |
| BMAD, HyperFrames o el SDK del agente cambian sin avisar | Versiones fijadas y actualización en una PR propia |
| Las condiciones de Claude Max no cubren un uso futuro del panel | Uso local y personal, agente detrás de una interfaz (D9) y opción de clave de API |
| Diez épicas para un solo usuario acaban en trabajo a medias | Cada épica se cierra con algo utilizable; tras E05 se revisa el orden con Miguel |
| El diseño del panel retrasa E10 | Se pide a Miguel al empezar E07, con datos reales de ejemplo |
