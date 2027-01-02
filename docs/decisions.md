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
- 2026-12-23 — `pr-policy` no admite «sin historia»: también las PR `chore:` y `docs:` citan una (E01-REQ-10). Solo
  se libran las de release-please y Dependabot, por rama y autor a la vez.
- 2026-12-23 — release-please usa la acción `v5` y no la `v4` de la factory, que corre sobre Node 20. El tipo
  `python` no toca `uv.lock`, así que se actualiza con `extra-files`.
- 2026-12-23 — Historia 2.2: `mcc config show` es, por ahora, la orden que usa el almacén: si no es válido sale con
  código 3, pero devuelve en `data` cada valor con su origen. Las carpetas de trabajo dentro de git dan también
  `CONTENT_ROOT_IN_GIT`, con la variable en `details`. Una carpeta sin bits de escritura no es escribible ni para
  root. En `doctor` el almacén no válido es un aviso, porque una máquina de desarrollo no tiene almacén.
- 2026-12-24 — Historia 2.3, proyectos:
  - La orden es `mcc project create <project_id> --kind …`, con `--name` (por defecto, el identificador), `--niche`,
    `--language` (`es-ES`) y `--dry-run`. «Los mismos datos» son nombre, tipo, nicho e idioma: lo que cambie después en
    el manifiesto (estado, temas, ubicación) no convierte la repetición en conflicto. `--dry-run` no escribe nada, ni
    siquiera el identificador de la máquina, y devuelve `data.plan.creates`.
  - `store.json` lleva `schema_version`, `store_id` (`sto_` y un ULID), `revision` y `created_at`.
  - Códigos nuevos: `INVALID_IDENTIFIER`, `MANIFEST_INVALID`, `SCHEMA_TOO_NEW` y `PATH_OUTSIDE_PROJECT` (salida 3),
    `PROJECT_NOT_FOUND` (4) y `ALREADY_EXISTS` (5). Si el almacén no deja escribir un manifiesto se usa
    `CONTENT_ROOT_NOT_WRITABLE`.
  - `ManifestStore` trabaja con el documento leído, no con un objeto reconstruido: así conserva los campos que no
    conoce. No conserva los comentarios YAML al reescribir. Al leer YAML, una fecha sigue siendo texto (cargador
    derivado de `SafeLoader`).
  - La carpeta de un proyecto no puede ser un enlace, ni siquiera a otra carpeta del almacén.
  - Cada escritura usa un temporal de nombre único; el que abandone un proceso muerto se queda y nadie lo lee.
  - `list` y `validate` salen con error si algún manifiesto no es válido, con lo que sí se pudo leer en `data`.
  - Dos `create` simultáneos del mismo identificador no se detectan todavía: la serialización entre procesos es
    E02-REQ-08.2 (historia 4). No se usa `os.link` porque un montaje rclone puede no admitirlo.

- 2026-12-24 — Historia 2.4, estado e historial:
  - `project pause`, `resume` y `archive` admiten `--actor` (`agent` por defecto) y `--dry-run`, que devuelve
    `data.plan` con `from` y `to`. Pedir el estado que ya tiene no es un cambio (AD-4): sale bien, con
    `data.changed: false` y sin evento. `create` no anota evento, porque no hay estado anterior.
  - Cada línea del historial lleva `schema_version` y los campos de contracts-outline.md; `reason` va a `null`. El
    día del nombre del archivo es el de `at`, en UTC.
  - El conflicto se detecta por la huella SHA-256 del archivo leído, comprobada justo antes de sustituirlo. Entre
    máquinas queda una ventana mínima que no se puede cerrar (SP-13).
  - Los turnos entre procesos son `flock` sobre `MCC_STATE_DIR/locks/`, con una espera de 10 s y después
    `WRITE_LOCKED` (salida 5, `retryable`). Solo valen entre procesos que comparten `MCC_STATE_DIR`. `create`
    también los toma, así que dos altas simultáneas ya no se pisan. `--dry-run` no los toma.
  - Códigos nuevos, todos de salida 5: `INVALID_TRANSITION`, `REVISION_CONFLICT` y `WRITE_LOCKED`. El aviso de un
    evento perdido es `EVENT_NOT_RECORDED`.
  - `mcc.workspace.api.can_send` responde si un proyecto puede enviar; si no lo puede leer, lanza el error en vez
    de permitirlo. Cualquier cosa llamada `PAUSE` en la raíz pausa, y también no poder comprobarlo.

- 2026-12-24 — Historia 2.5, cuentas y permisos:
  - Órdenes: `mcc account create <account_id> --platform --handle --timezone --credential-ref [--runner]` y
    `account show`; `mcc project add-account`, `authorize <proyecto> <cuenta> --mode … [--format …] --source` (o
    `--revoke --source`) y `set-budget --provider --unit --daily --monthly --source`. Todas admiten `--dry-run`.
    `add-account`, `set-budget` y `authorize --revoke` están pendientes de que el arquitecto las confirme en
    contracts-outline.md. No hay orden para desasociar una cuenta ni para activar la publicación.
  - Una cuenta nace con `runner: local` (salvo `--runner`), `credential_status: unknown` y sin límites ni horas.
    `account show` solo devuelve los campos que conoce.
  - Un nombre de credencial es el `<REF>` de `MCC_SECRET_<REF>`: mayúsculas, cifras y `_`, empezando por letra
    (`INSTAGRAM_PRINCIPAL`). Un servicio o una unidad de un tope van en minúsculas, cifras, `-` y `_`. Los dos
    admiten palabras de hasta 16 caracteres, 48 en total y como mucho 8 cifras, y no empiezan como una clave
    (`sk-`, `ghp_`…). Lo rechazado no se repite en ninguna salida, y ningún error de uso repite lo tecleado.
    Pendiente para E09: el ejemplo `ref: higgsfield-api` de contracts-outline.md aún está en kebab-case.
  - `granted_by` y `authorized_by` son siempre `owner`; quién dio la orden queda en el `actor` del evento, y el
    origen en un campo nuevo y opcional `source` del evento. Tipos: `authorization.granted`,
    `authorization.revoked` y `budget.approved`. Asociar una cuenta no anota evento: no concede nada.
  - Hay una sola autorización vigente por cuenta: una nueva retira la anterior, que se conserva. `--revoke` retira
    la de la cuenta entera. `scope` son los formatos que cubre; sin `--format` es `["*"]`, y vacío no vale. Si a
    mano quedan dos vigentes y discrepan, se pide aprobación.
  - Un tope exige `--daily` y `--monthly` (cero o más) y sustituye al anterior del mismo servicio y unidad.
  - Las entradas de `authorizations[]` y `budgets[]` no admiten campos desconocidos, al contrario que el resto del
    manifiesto: uno de una versión futura podría restringir el permiso. `schema_version` sigue en 1 porque hasta
    ahora ninguna orden escribía entradas.
  - La fachada ofrece `publishing_approval` y `spending_limit`. Ante cualquier manifiesto ilegible o no válido, o
    una cuenta no asociada, lanzan el error en vez de permitir. Sin tope, el gasto es 0.
  - Códigos nuevos: `INVALID_TIMEZONE` e `INVALID_CREDENTIAL_REF` (salida 3), `ACCOUNT_NOT_FOUND` y
    `ACCOUNT_NOT_LINKED` (4).

- 2026-12-24 — Historia 2.5, tras la revisión: los permisos fallan en cerrado.
  - Una autorización permanente solo cuenta si el proyecto está activo y el almacén sin `PAUSE`, la cuenta está
    asociada y tiene `publishing.enabled: true`, su credencial no es `invalid` y su zona horaria existe. Si no,
    `publishing_approval` responde `allowed: false` con `reason`: `store_paused`, `project_paused`,
    `project_archived`, `account_disabled`, `credential_invalid`, `timezone_invalid` o
    `no_standing_authorization`. Como aún no hay orden que active la publicación, hoy ninguna cuenta la tiene.
  - `spending_limit` deniega en un proyecto en pausa o archivado y con `PAUSE`; sin tope, `reason: no_budget`.
  - Un proyecto archivado no admite `authorize --mode` ni `set-budget` (`INVALID_TRANSITION`); retirar sí.
  - El modelo rechaza un `source` en blanco, una fecha que no existe, una concesión o un tope fechados más de
    5 minutos en el futuro, y nombres de servicio o unidad no canónicos: el manifiesto deja de ser válido y las
    consultas fallan.
  - `add-account` retira las autorizaciones que siguieran vigentes para esa cuenta y anota
    `authorization.revoked` con `source: relink`.

- 2026-12-24 — Para E05: las escrituras simultáneas desde dos máquinas todavía pueden perder un cambio en la
  ventana entre la comprobación de la huella y la sustitución (medido: 4 retiradas perdidas de 150). Antes de
  publicar, E05 debe conciliar el manifiesto con los eventos `authorization.revoked`: cualquier retirada más nueva
  que la concesión obliga.

- 2026-12-24 — Historia 2.6, vídeos:
  - Las órdenes reciben el `id` del vídeo (`vid_` y un ULID) y `--project`. La carpeta `<aaaammdd>-<slug>` es lo que
    hace que dos altas sean el mismo vídeo. Para buscar un `id` se leen todos los `video.json` del proyecto: uno
    ilegible, una carpeta que no sigue la convención o dos con el mismo `id` detienen la orden, en vez de dar el
    vídeo por inexistente. La historia 8 traerá el índice.
  - La tabla se comprueba antes que la prueba. Cada prueba es un puerto (`EvidenceCheck`); hoy solo se puede
    comprobar la hipótesis, que es `experiment` en `video.json` y se anota al crear con `--learning-id` y
    `--variable`. No se comprueba que el aprendizaje exista (E03 y E08). `render` → `production` pide el control de
    calidad fallado, y `approved` → `review`, un render final nuevo (historia 7): hoy se rechazan.
  - `review` → `production` y las salidas de `rejected` y `approved` hacia `archived` no piden prueba. Pedir el
    estado que ya tiene no cambia nada.
  - Los datos del guion se registran con `mcc video add-fact`, que no estaba en contracts-outline.md: pendiente de
    que el arquitecto lo confirme. La fecha de una fuente lleva hora y zona, como el resto de fechas. Repetir el
    mismo dato no cambia nada.
  - Crear no anota evento, como en los proyectos. `add-fact` anota `video.fact_added`.
  - Un proyecto archivado no admite altas, pasos ni datos; uno en pausa sí, porque pausar solo impide enviar. Un
    vídeo archivado no admite datos. Entre máquinas, un archivado simultáneo del proyecto no se detecta.
  - El tipo de un vídeo es el del proyecto; en un proyecto `mixed` hay que decirlo con `--kind`. Se vuelve a
    comprobar en cada lectura, y `ai_generated` debe coincidir con él. En un proyecto `mixed`, cambiar a mano `kind`
    y `ai_generated` a la vez no se puede detectar.
  - La hipótesis de una idea ya creada se registra o cambia con `mcc video set-hypothesis`; después de `idea`, no.
  - El filtro de credenciales en las URL mira el nombre del parámetro por fragmentos, así que rechaza también
    nombres inocentes como `author` o `keyword`: se prefiere rechazar de más.
  - Códigos nuevos: `VIDEO_NOT_FOUND` (salida 4), `EVIDENCE_MISSING` e `INVALID_FACT` (salida 3).

- 2026-12-24 — Historia 2.7, aprobación ligada a la huella (pendiente de que el arquitecto confirme lo que añade a
  contracts-outline.md):
  - `video approve` exige `--render` con el render final que se ha visto. Sin él, un render registrado entre la
    revisión y la orden quedaría aprobado sin que nadie lo viera. `--by` (`owner` o `standing`) también es
    obligatorio.
  - La huella la calcula `mcc` del archivo al aprobar y otra vez en cada `video_approval`. Los archivos solo se
    abren para leer, por trozos, y nunca a través de un enlace.
  - `renders[]` gana `kind` (obligatorio: hasta ahora ninguna orden escribía entradas) y `video.json` gana
    `decisions[]` (opcional). `schema_version` sigue en 1. El historial de decisiones va en el manifiesto porque un
    evento puede perderse.
  - Aprobar o rechazar lo que no está en `review` sale con código 5, también al repetir la orden: E02-REQ-05.6 se
    antepone a la repetición sin cambios de AD-4. Registrar otra vez el mismo render sí es repetir.
  - `standing` usa la misma regla que `publishing_approval` (decisión de la historia 2.5) sobre alguna cuenta del
    proyecto. Como aún no hay orden que active la publicación, hoy solo pasa con una cuenta activada a mano. Retirar
    la autorización invalida la aprobación que salió de ella, y volver a concederla no la recupera: la aprobación
    guarda qué autorización usó (`authorization`).
  - En un proyecto en pausa Miguel puede aprobar y rechazar, pero `video_approval` responde que no hasta que se
    reanude. Uno archivado no admite decisiones ni renders.
  - Un render final nuevo solo cambia el estado de un vídeo `approved`; en los demás se registra sin moverlo, para
    no saltarse el control de calidad. `transition approved review` sigue rechazado.
  - Códigos nuevos: `AUTHORIZATION_REQUIRED` (salida 6), `RENDER_NOT_FOUND` (4), `RENDER_UNREADABLE` (3),
    `RENDER_CHANGED` y `RENDER_SUPERSEDED` (5).
  - Una aprobación solo vale si la última entrada de `decisions[]` la recoge con el mismo render, huella, quién,
    origen, fecha y autorización.
  - La huella sale de una sola apertura del archivo: si al terminar ha cambiado o su ruta ya no lo nombra, no vale.
    Después se vuelven a leer los manifiestos y `PAUSE` (`state_changed` si algo cambió).
  - Ventana que queda, para E05: la respuesta vale para el momento de la comprobación. El publicador debe subir los
    mismos bytes verificados (un descriptor abierto o una copia verificada) y nunca reabrir la ruta.
  - Límite conocido: quien edite a mano el archivo, `renders[]`, `approval` y `decisions[]` a la vez no se detecta.
- Preguntas abiertas para Miguel (historia 2.7):
  - (a) `--by owner` se acepta bajo palabra: un agente puede pasar `--actor agent --by owner`. El control real tiene
    que venir de donde se da la orden (panel o mensaje del propietario), en E10/E05.
  - (b) `publishing.enabled` hoy solo se puede poner a mano.

- 2026-12-24 — Historia 2.8, índice y consultas (lo añadido a contracts-outline.md está pendiente de que el
  arquitecto lo confirme):
  - Cada consulta recorre el almacén y solo vuelve a leer los `video.json` cuya huella de fichero ha cambiado: fecha y
    tamaño, como pide la historia, más la fecha de cambio y el número de fichero, que delatan una reescritura que
    conserve los otros dos. Un archivo escrito hace menos de 2 s (o con fecha futura) se vuelve a leer siempre. Los
    `project.yaml` y las carpetas `publications/` se miran cada vez. Límite conocido: un montaje que sirva de su
    caché una fecha y un tamaño viejos retrasa el cambio lo que dure esa caché; SP-13 no lo midió entre máquinas.
  - Un manifiesto que no se puede leer no se guarda en el índice: se intenta y se avisa en cada orden.
  - Todo acceso al índice va con el bloqueo de su archivo y sin WAL; una versión nueva se construye aparte y se
    sustituye entera. Se rehace si falta, si no pasa `PRAGMA quick_check`, si cambian sus tablas o su versión, o si
    una fila no tiene sentido. `INDEX_VERSION` sube cuando cambie lo que guarda o qué hace válido un manifiesto.
    No se detecta una fila alterada a mano que siga teniendo sentido: `index rebuild` la corrige.
  - El índice solo lo leen `video list` e `index rebuild`: aprobar, publicar, pausar y gastar leen los archivos.
  - La cuenta de un vídeo es el nombre de cada `publications/<account_id>.json`; no se abre ni se comprueba que la
    cuenta exista. Si la carpeta `publications/` es un enlace, el vídeo sale sin cuentas y con aviso.
  - Un `store_id` que no sirva como nombre de archivo, o un almacén con proyectos y sin `store.json`, dan
    `MANIFEST_INVALID`.

- 2026-12-24 — Historia 2.9, importar el sistema antiguo:
  - La importación solo añade lo que falta. De un vídeo que ya existe solo se reescribe lo publicado (abajo): si `mcc`
    lo cambió (`revision` mayor que 1 más `legacy.refreshes`) sale como `kept_changed`; si cambió el origen, como `source_changed`. Una autorización
    retirada no se vuelve a conceder, un tope o un límite que ya estén no se sustituyen y una cuenta desasociada a mano
    no se vuelve a asociar. Consecuencia: un vídeo que entró como `archived` porque faltaba su MP4 no se recupera al
    repetir.
  - El MP4 se copia (por trozos) a `renders/v001.mp4`: la aprobación solo vale sobre un archivo del vídeo. Se busca en
    la ruta de la cola, en `diario/` y en la raíz con el nombre del registro de publicados, sin recorrer carpetas. Si
    el registro tiene su huella y no coincide, no se toma (`mp4_differs_from_published`).
  - Publicado o en cola y con MP4: `approved` con `standing`. Con MP4 pero ni publicado ni en cola, o sin autorización
    vigente, o con el proyecto en pausa: `review`. Sin MP4: `archived`.
  - La autorización y los topes llevan como fecha el día del encargo (00:00 en Madrid). Sin la frase del encargo en
    `RUTINA.md` no se concede nada; sin las cifras no hay topes. El límite de 20 h sale de `cola.py` y es una
    constante; la credencial de la cuenta se llama `INSTAGRAM_PRINCIPAL`.
  - No se copian textos de publicación, identificadores de la red, contenedores ni notas de las fichas. Un título
    con forma de credencial excluye la ficha; un formato, gancho, nicho, tema excluido o carpeta de la ruta del MP4 con
    esa forma no se copia, y el informe nombra solo el campo.
  - El almacén puede estar dentro de `--from` solo en una carpeta vacía o que ya sea un almacén, fuera de `cerebro/`,
    `diario/`, `estudio/` y `publicacion/`.
  - Lo publicado es un hecho de fuera, no un cambio de `mcc`: al repetir, `legacy.publication`, `url` y `published_on`
    se ponen al día en cualquier vídeo importado, lo haya cambiado `mcc` o no, aunque su ficha ya no se pueda leer.
    Nada más cambia. `published` y `sent_unknown` nunca se retroceden. Cada cambio en el origen avisa
    (`PUBLICATION_CHANGED`).
  - `video_approval` responde `already_published` para un vídeo importado cuya publicación antigua no sea `none` ni
    `queued` (INV-7). Cuando E05 tenga su registro `publications/`, ese registro sustituye a esta regla.
  - Un registro de publicados encuentra su ficha por el enlace, el nombre del MP4 de la cola o `<ficha>.mp4`, o el
    SHA-256 del archivo. El que no encuentra ninguna sale en el informe.
  - Lo que concede permisos o aprueba sin revisión está en `mcc.workspace.adoption_api`, que solo `mcc.migration`
    puede importar.
  - **Obligatorio para E05, antes de activar la publicación:** los vídeos ya publicados entran como `approved` y todavía
    sin `publications/`. Hay que importar las publicaciones (`legacy.publication` dice cuáles) antes de poner
    `publishing.enabled` (INV-7). Lo que se publique después de la última importación no consta: hay que repetirla
    justo antes del relevo.
  - Pendiente: la reserva (`reserva-*.mp4`) no tiene ficha y no entra; el informe la nombra.

- 2026-12-24 — Historia 3.1, cerebro, pasos 1 a 3 (lo añadido a contracts-outline.md está pendiente de que el
  arquitecto lo confirme).
  - `name` es el nombre visible y el identificador es el del archivo. «La misma orden» son `name`, `summary` y
    `scope`: lo que se cambie después a mano (texto, estado, fecha) no convierte la repetición en conflicto. Nicho y
    voz de un proyecto tienen un solo archivo, así que otro nombre es un nombre ocupado.
  - La cabecera no admite campos desconocidos: una errata como `expires_after_day` no puede pasar en silencio.
  - Un aprendizaje nunca caduca aunque declare plazo; un método o una voz solo si lo declaran.
  - El plazo se cuenta en días UTC: con 90 todavía vale y con 91 pide revisión. «Futura» es posterior a hoy en UTC.
  - Cifras: cada fila de una tabla cuenta por separado. Un número pegado a letras (`v2`, `MP4`) no es una cifra, ni
    un año de 2010 a 2039 tras «en», «desde», «del» o «año».
  - Credenciales: además de lo que dice la historia, JWT y claves privadas PEM. Se mira el archivo entero.
  - En un proyecto archivado no se crean fichas (`INVALID_TRANSITION`), como los vídeos.
  - `mcc.workspace.api` ofrece `brain_folder`, `repository_brain`, `read_yaml` y `write_yaml`. En `brain/` no se
    sigue ningún enlace, ni siquiera dentro de la misma carpeta. El ámbito general exige un repositorio con `.git`,
    para que la carpeta actual de otro sitio (por ejemplo, un proyecto del almacén) no pase por `brain/` general;
    sus turnos usan `MCC_STATE_DIR` y no necesita almacén.
  - Códigos nuevos, de salida 3: `CARD_INVALID` y `BRAIN_NOT_FOUND`.
  - `pyproject.toml` no cambia: el contrato de capas ya incluía `brain`.
  - `brain index`: es ficha todo `.md` de `brain/` y de sus carpetas de fichas salvo `AGENTS.md` e `INDEX.md`
    (`templates/` no se mira). Uno en el sitio de otro ámbito o sin nombre en kebab-case es no válido, para que no
    se pierda en silencio.
  - Un archivo o carpeta que es un enlace, una tubería o un directorio se informa sin seguirlo y el resto se lista.
    Un `brain/` o un `INDEX.md` enlazados rechazan la orden entera.
  - Con fichas no válidas el índice se escribe con las demás y la orden sale con código 3.
  - En un proyecto archivado `brain index` nunca escribe y no falla por tener el índice atrasado: lista con código 0
    (3 si hay fichas no válidas), `changed: false` y el aviso `INDEX_NOT_REFRESHED`. Antes salía con
    `INVALID_TRANSITION`, y la marca «revisar» bastaba para que fallara con el paso del tiempo.
  - Ningún `.md` se pierde en silencio: la extensión cuenta en cualquier caja (pero solo vale en minúsculas) y una
    carpeta o un enlace desconocidos se informan sin entrar en ellos, así que basta mirar `brain/` y un nivel.
  - Una carpeta o un archivo sin permiso de lectura es `CARD_INVALID`, con la pista de revisar los permisos.
  - La marca de caducidad en `INDEX.md` depende del día: la orden puede cambiarlo sin que cambie ninguna ficha.
  - En las celdas se escapan `&`, `<`, `\`, `|`, la comilla invertida, los corchetes, `*`, `_` y `~`, y el `:` de
    `://` y el punto de `www.` para que un enlace suelto no se active.

- 2026-12-24 — Historia 3.2, importar el cerebro antiguo (lo añadido a contracts-outline.md está pendiente de que el
  arquitecto lo confirme):
  - «Nombra la cuenta o la carpeta antigua» es: el usuario, el nombre guardado o el identificador del proyecto (con
    o sin `@`, y con hasta cinco signos o espacios entre palabras: saltos de línea, Markdown), el enlace de una
    publicación suya, el `slug` de uno de sus vídeos, la ruta de `--from` (como se escribió o resuelta),
    `/mnt/project-files` o una ruta de `cerebro/`, `diario/`, `estudio/` o `publicacion/`, también con `./`, `../`,
    `~/` o `/` delante. Se miran el texto y el nombre del archivo. En la duda, la ficha va al proyecto.
  - Una ficha nunca tiene copia en los dos ámbitos: si ya está en el otro, no se escribe y decide una persona.
    Tampoco se borra la importada cuyo origen desaparece. Un campo repetido en la cabecera excluye la ficha, y la
    marca BOM no cuenta como parte de ella.
  - El nicho activo es `project.yaml: niche`; si el proyecto no dice ninguno, el de sus vídeos. Otro nicho que nombre
    la cuenta no tiene sitio (un proyecto guarda un solo nicho) y queda fuera como `no_place_in_scope`.
  - Un campo de cabecera que no se conoce, o una línea sin dos puntos, excluye la ficha: importarla perdería texto.
    Sin fecha o sin estado no se inventa ninguno. La fuente son los enlaces del cuerpo, que no se toca.
  - El detector de credenciales es el de las fichas (`looks_secret`), no el estricto de los vídeos, que tomaría por
    claves los enlaces y los identificadores de voz. Los nombres de archivo sí se miran con el estricto.
  - `brain index` no se ejecuta al importar: la historia no lo pide.
  - Solo las fichas de proyecto dejan evento (`knowledge.imported`); las generales las revisa y guarda git.
  - El origen se distingue por `legacy.sha256`. Si cambia, `source_changed`; si solo cambió el destino,
    `kept_changed`; en ningún caso se escribe.
- 2026-12-24 — Historia 4.6, pasos 1 y 2 (`studio/` y `mcc video compose`). El paso 3 (Chrome, trabajo `studio` de CI y
  `doctor`) va en otra PR.
  - `mcc video compose` es nueva en el contrato: **pendiente de que el arquitecto y Miguel confirmen el nombre**.
  - `factory.yml` gana el componente `studio`, con permiso de Miguel (2026-12-24). Su comprobación es `make check`.
  - El motor y las piezas son copia byte a byte; `_noche.js` y `_loteria.js` pasan a llamarse `noche` y `loteria`. La
    plantilla es el HTML de `montar.sh`. `.gitattributes` impide convertir finales de línea en `studio/`.
  - La tipografía `latin-wght` de `@fontsource-variable/bricolage-grotesque` 5.3.2 y `gsap.min.js` 3.15.0 de npm tienen
    los mismos bytes que `estudio/assets/`.
  - Paridad local: con guion, escenas y voz guardada de los vídeos 20, 22 y 10, `index.html` sale idéntico byte a byte
    al que escribe `montar.sh`. Diferencias deliberadas: un `<` del guion entra como `\u003c` (E04-REQ-06.2), y el audio
    es la toma tal cual, sin el `loudnorm` a 48 kHz de `montar.sh`: **la historia 8 decide la sonoridad final**.
  - Los tiempos corresponden al guion si sus frases y párrafos son los del texto actual. Cambiar solo la voz, el modelo
    o la velocidad tras `voice take` no se detecta: la composición lleva la voz que se generó.
  - El motor y las piezas se comprueban antes que el resto del guion, para listar los disponibles; el esquema del guion
    sigue admitiendo solo `v1`.
  - `noche` y `loteria` no pueden declararse juntas (las dos definen `mil`); hoy tampoco se unían.
- 2026-12-24 — Historia 4.6, paso 3 (pruebas en Chrome, trabajo `studio` de la CI y `doctor`).
  - **Las escenas (`scenes.js`) y las piezas son código de confianza:** lo escribe el agente o está en git, se ejecuta en
    el navegador y podría cargar recursos remotos. `mcc` no lo analiza. La barrera es el bloqueo de red del navegador:
    lo hacen las pruebas en Chrome y **debe hacerlo el render (historia 8)**. El guion, en cambio, entra como dato.
  - El trabajo `studio` de `ci.yml`, también en `gate`, lo autorizó Miguel (2026-12-24). Usa el Chrome de la imagen del
    ejecutor (`MCC_CHROME_PATH`), Node 22.24.0 y `uv`, porque las composiciones las monta `mcc`. No descarga navegadores
    (desde el 2026-12-26 sí, para los renders reales: ver la historia 4.8).
  - Las pruebas son `pytest` (marca `chrome`, `make studio`) con un guion de Node que usa el `puppeteer-core` que
    HyperFrames fija en el lock. `make check` las excluye. `factory.yml` no cambia: añadir `studio` a sus `make_targets`
    necesita a Miguel.
  - **E04-REQ-06.1:** `mcc` solo monta voces con tiempos por palabra (`timings.json` los exige). El reparto por longitud
    es del motor y se prueba quitando esos tiempos a una página montada.
  - El guion no admite U+2028 (`SCRIPT_INVALID`); el texto de la página se prueba también con él.
  - `studio/pieces.json` declara las piezas incompatibles. No entra en la huella: no cambia lo que se dibuja.
  - Las composiciones de un mismo vídeo se escriben de una en una (`flock` sobre su carpeta).
  - `doctor --profile studio` exige Node ≥ 22.19, Chrome y `studio/node_modules` igual al lock (código 7). Si
    `MCC_CHROME_PATH` no sirve, no se busca otro navegador.
  - E04-REQ-07.7, comprobación local con el vídeo 20 y la voz de la caché (sin llamadas al proveedor): `index.html` es
    idéntico byte a byte al de `montar.sh` y los fotogramas de 1,5, 7, 13, 21 y 27 s coinciden. Los tiempos de ambas
    páginas son los de `mcc`; `voz.py` no se ejecutó.

- 2026-12-24 — Historia 4.7: hoja de fotogramas y revisión (`mcc video frames`).
  - **Pendiente del arquitecto y de Miguel:** `--sheet` obligatorio al anotar, los códigos nuevos y
    `qa/sheet-vNNN.json`, una ficha junto a cada hoja (huella, SHA-256 de la hoja y segundos) que la historia no nombraba.
    Sin ella no se sabe de qué composición es una hoja.
  - La orden monta la composición en una carpeta temporal de la carpeta de trabajo, con los mismos bytes que
    `video compose`, y la borra al acabar. No depende de que se haya ejecutado `compose`.
  - **E04-REQ-08.4:** cada segundo se dibuja en orden y, en otra página, en orden inverso. Detecta el azar, el reloj y
    también el estado del lienzo que una escena hereda de la anterior (`lineCap`, `setLineDash`), que en un render por
    tramos saldría distinto. **Consecuencia:** con la voz guardada, los vídeos 21 y 23 pasan; el 20 (18,32 s) y el 22
    (32,97 s) se rechazan. En el 20 basta fijar `g.lineCap` en una escena. Miguel decide si se corrigen al rehacerlos.
  - El motor dibuja los subtítulos encima de cada escena, así que `EMPTY_FRAME` solo salta si no se ve nada en absoluto.
    Una escena que no dibuja lo suyo la ve quien mira la hoja.
  - La hoja se une en una página de Chrome aparte, sin ffmpeg, y los segundos se dibujan con rectángulos: ninguna fuente
    de la máquina interviene (SP-4). Con la misma composición, máquina y Chrome salen los mismos bytes; entre máquinas
    no se promete.
  - La red se corta en tres sitios, iguales para el muestreo y las pruebas (`studio/scripts/offline.mjs`):
    - Se interceptan las peticiones de la página y se anotan los WebSocket y las ventanas que pide abrir. Todo ello sale
      como `NETWORK_REQUEST`.
    - Proxy muerto, sin DNS y `--webrtc-ip-handling-policy=disable_non_proxied_udp` (WebRTC manda UDP por fuera del
      proxy; la grafía `--force-…` no lo paraba). Esto para también lo que la página no ve, como un *worker*, que se
      bloquea pero no se señala.
    - Antes del código de las escenas, `RTCPeerConnection`, `webkitRTCPeerConnection` y `WebTransport` lanzan y
      `window.open` devuelve `null`; el intento sale como `NETWORK_REQUEST` aunque la escena capture el error.
    - Probado en Chrome: `sendBeacon`, `EventSource`, navegación, enlaces con `target=_blank` o `ping`, `preconnect`,
      `dns-prefetch` y el registro de un *service worker* no llegan a un socket local (los tres últimos no se señalan).
  - Más de 200 frases dan varias hojas de rangos contiguos; la nota las nombra todas con su SHA-256.
  - De disco solo se lee la carpeta de la composición. Chrome va con `--no-sandbox`
    porque en la nube se ejecuta como root; las escenas son código de confianza (historia 4.6).
  - La nota y la hoja van ligadas al proyecto, al vídeo, a la huella y a los bytes de la hoja. **Límite conocido:** quien
    escriba a mano en `qa/` puede fingir la nota, como en la historia 2.7.
- 2026-12-24 — Dependencias de `studio/`: `scripts/bootstrap.sh` usa `npm ci --ignore-scripts`. El único guion de
  instalación del lock es el de `esbuild`, que no hace falta: el muestreo y un render corto de HyperFrames funcionan sin
  él. **El trabajo `studio` de `ci.yml` sigue con `npm ci` a secas**: es ruta protegida y alinearlo necesita a Miguel.
- 2026-12-24 — `doctor --profile studio`: un paquete opcional solo puede faltar si el lock dice que es de otra
  plataforma (`os`, `cpu`, `libc`), y comprueba que estén `gsap.min.js` y la tipografía.
- 2026-12-24 — La arquitectura pone en el trabajo `studio` de la CI `lint` y un render corto, y hoy no hay ninguno. El
  render corto es de la historia 8. El `lint` queda **pendiente de decidir**.

- 2026-12-24 — Historia 4.8: render final y control de calidad (`mcc video render`).
  - **Sonoridad del archivo final (cierra la decisión abierta de 4.4 para lo que se publica):** se mide el MP4 y se
    corrige su audio a -14 LUFS con el limitador a -1,5 dBTP a cuatro veces la frecuencia; la imagen se copia sin
    recodificar. Falla si queda a más de 1 LU o con un pico real sobre -1,0 dBTP. El WAV de cada voz no cambia. Los
    vídeos nuevos suenan unos 3 dB más bajos que los publicados hasta hoy.
  - **Pico real del archivo final (cierra la pregunta abierta en 4.4):** el límite duro de la historia es **-1,0 dBTP**,
    medido sobre el MP4 ya codificado en AAC. **-1,5 dBTP** es el objetivo del limitador, no un umbral del control.
  - **Duración:** además de los fotogramas se miden contenedor, imagen y sonido. Falla si el archivo dura más de un
    fotograma por encima de lo previsto (`CONTAINER_DURATION`), o si el audio es más de un fotograma más corto que la
    voz (`duration_s` de los tiempos menos la cola de 0,3 s) o más largo que la imagen (`AUDIO_DURATION`). Un render sin
    imagen falla como `VIDEO_STREAM` y vuelve a `production`.
  - **Lo registrado es lo medido:** la huella se toma antes de medir, en una carpeta que solo escribe su dueño, se
    comprueba al acabar y se exige al registrar (`RENDER_CHANGED`, sin consumir número de versión).
  - **Restos de un render matado (`kill -9`):** el siguiente render del mismo vídeo, con su turno, borra sus `renders/.vNNN.*`
    a medio copiar y sus carpetas `/tmp/mcc-<vídeo>-*`, sin seguir enlaces.
  - **Red durante el render:** donde el sistema lo permite (Linux con `unshare`, modo `namespace`), HyperFrames y todo
    lo que lanza corren en un espacio de red propio que solo tiene su *loopback*. Si no (modo `proxy`: macOS o Linux sin
    `unshare`), el resultado avisa con `ISOLATION_PROXY_ONLY`, `settings.network_warning` lo guarda y
    `mcc doctor --profile studio` lo dice. En los dos modos Chrome arranca con las opciones de
    `studio/scripts/offline.mjs` y un *proxy* de `mcc` por el que pasan también *loopback* y *link-local*: solo deja
    llegar al puerto desde el que HyperFrames sirve la composición (`studio/scripts/offline-ports.mjs` lo anota). La
    página lleva la vigilancia del muestreo. Lo que se anota hace fallar el render (`RENDER_FAILED`).

    | Lo que intenta una escena | `namespace` | `proxy` |
    | --- | --- | --- |
    | HTTP, HTTPS o WebSocket a internet | cortado y señalado | cortado y señalado |
    | *Loopback* de la máquina | cortado y señalado | cortado y señalado |
    | *Link-local* (169.254.169.254) | cortado y señalado | cortado y señalado |
    | WebRTC o WebTransport desde la página | cortado y señalado | cortado y señalado |
    | WebRTC desde un marco creado por la escena | cortado, sin señalar | sin UDP directo por la opción de Chrome, sin señalar; sin comprobar |
    | WebTransport desde un marco o un *worker* | cortado, sin señalar | **puede no cortarse** y no se señala; sin comprobar |
    | `dns-prefetch` | cortado, sin señalar | sin resolución por `--host-resolver-rules`, sin señalar; sin comprobar |

  - **Riesgo abierto (modo `proxy`):** un proceso que no respete el *proxy* no se corta, y el Node de HyperFrames llega
    al *loopback* de la máquina (ahí no se ejecuta código de la composición).
  - **Las pruebas con un render real corren en el trabajo `studio` de la CI.** Necesitan Chrome, Node y ffmpeg a la
    vez. Llevan la marca `render` y se ejecutan con `make render-tests` (fallan, no se saltan, si falta algo). Miguel
    aprobó el 2026-12-25 instalar ffmpeg en ese trabajo (ruta protegida): «puedes añadir ffmpeg a las comprobaciones
    de github». Con ello el «render corto» de la arquitectura está en la CI.
  - **El navegador admitido para renderizar es el `chrome-headless-shell` de HyperFrames** (2026-12-26). Un Google
    Chrome completo pide cosas por su cuenta: en la CI falló por la hora de red, `www.google.com`, `accounts.google.com`
    y, ya con las opciones de `studio/scripts/offline-flags.mjs`, todavía por `www.gstatic.com`. El vigilante no cambia
    ni admite ningún sitio. Las opciones se quedan porque callan parte de esas peticiones, pero no garantizan un Chrome
    completo: el render falla y el error dice qué navegador era.
  - Por eso las pruebas con un render real descargan en la CI el navegador que fija el HyperFrames del lock
    (`browser ensure`); `make studio` sigue con el Chrome de la imagen. **Pendiente:** `mcc` no busca ese navegador; sin
    `MCC_CHROME_PATH` usa el Chrome o Chromium del sistema.
  - Perfiles en el código: `vertical-1080p` y `horizontal-1080p`; `defaults.output_profile` vacío es el del formato.
  - Si HyperFrames falla o se corta, el vídeo se queda en `render` y repetir la orden vale. A mano solo vuelve a
    `production` si consta un control fallado (tabla de estados): **pendiente de que el arquitecto lo confirme**.
  - Un archivo que no pasa queda en `<MCC_SCRATCH_DIR>/studio/<p>/<v>/render/failed.mp4` hasta el siguiente render.
  - Se añade `schemas/quality.schema.json`; una composición que cambia a mitad responde `REVISION_CONFLICT`.

- 2026-12-24 — Historia 4.9, importar el estudio antiguo (**el nombre de la orden y lo añadido a
  contracts-outline.md están pendientes de que el arquitecto los confirme**):
  - La orden es `mcc migrate studio --from <carpeta estudio> --project <p> [--dry-run]`. `--from` es la propia
    carpeta `estudio/` y `--project` es obligatorio: todo entra en ese proyecto (y las voces, en la caché común).
  - `--from` no puede estar dentro del almacén, de las carpetas de trabajo ni del repositorio, ni contenerlos.
  - Un guion se une a la ficha importada por el título sin mayúsculas, acentos ni signos, con la tabla fija para
    dos. Si dos guiones reclaman un vídeo, o un título es de dos vídeos, no se elige (`ambiguous_title`).
  - El vídeo nuevo (guion sin ficha) lleva `legacy.publication: unknown`: nada dice que no se publicara, así que
    `video approve` responde `already_published` hasta que se aclare (INV-7). **Pendiente de la PO**: si consta que
    2, 3, 21 y `venus-largo` no han salido, pasa a `none`.
  - Un guion sin `voz` se importa sin bloque `voice`: no se elige por nadie. Un guion que no valida se importa tal
    cual y el informe dice por qué. Los textos y las escenas nunca se corrigen.
  - Las piezas de un cuerpo (`N.body.js`) son las que definen las funciones que llama y no define él.
  - Medido sobre la carpeta real (solo leyendo): 92 archivos, 74 se copian y 18 se excluyen; 53 voces y 10 guiones
    (el 23 es posterior a la historia). `2`, `3` y `venus-largo` no validan: les falta la voz. Ninguno tiene cifras.
  - Rehechos en el almacén de prueba con 0 créditos: 20 dura 28,333 s (850 fotogramas) y 11 dura 21,733 s (652);
    los dos pasan el control de calidad.
  - `video frames` rechazó las dos escenas rehechas con `NOT_REPEATABLE` (18,324 s y 20,635 s): heredan `lineCap` de
    la escena anterior. La importación las copia sin cambios; solo en la copia de prueba se fijó
    `g.lineCap="round"` al empezar la escena.
  - **Decisión de la PO: lo importado no compra voz sin pedirlo.**
    - `voice take`, con y sin `--execute`, responde `INVALID_TRANSITION` (5) en un vídeo de un estado sin salida
      (hoy solo `archived`), antes de reservar nada. `rejected` y `approved` tienen salida y no cambian.
    - En un vídeo con `legacy.source` se cuenta **una toma** si no se dice `--max-takes`: su dueño ya aceptó y publicó
      esa voz. El plan lo dice (`plan.max_takes_reason: imported_video`). Si la toma guardada no pasa la revisión, la
      orden acaba en `TAKE_REJECTED` con los hallazgos y no compra otra; para pagarla hay que pasar `--max-takes N`.
      Una voz que no esté guardada sí se pide con `--execute`: es la primera toma.
    - Motivo: con tres tomas por defecto, `--execute` sobre el guion 10 pedía una llamada de pago. El revisor, medido
      sobre las seis tomas guardadas: la del **10 falla** (`slow_word`, frase 2); las de 11, 12, 20, 21 y 22 salen
      limpias.
    - Con esto, E04-REQ-01.3 (0 créditos al pedir la voz de un guion importado) no alcanza a los vídeos `archived`,
      que no admiten voz: su guion se comprueba en un vídeo nuevo.
  - **Abierto, para la PO y el arquitecto:**
    1. `archived` no tiene salida: los guiones 10 y 11, cuyos vídeos quedaron archivados al importar los publicados
       (historia 2.9, `mp4_not_found`), no se pueden rehacer bajo sus propias fichas. Reciben guion y escenas; en el
       almacén de prueba, el 11 se rehízo en un vídeo nuevo.
    2. Los vídeos nuevos importados llevan `publication: unknown`, que impide aprobarlos, y ninguna orden lo aclara
       todavía.
    3. Las escenas se copian tal cual: los vídeos cuyas escenas fallan con `NOT_REPEATABLE` (20, 11 y 22) necesitan un
       arreglo de una línea en la escena del almacén para que pase `video frames`.

    Los puntos 1 y 2 se siguen en `bug-imported-videos-stuck.md`.

- 2026-12-25 — Historia 7.5 (ingesta de clips), primera parte: inspección, capítulos, exclusiones, esquema del
  inventario y plan sin copiar (pendiente de que el arquitecto confirme lo añadido a contracts-outline.md):
  - La orden aún no tiene `--execute`, `--reference` ni `media verify`: sin ellas solo lee. Los repetidos por
    contenido (01.7) se sabrán al copiar, que es cuando se lee cada clip entero: el plan no calcula huellas.
  - INV-4: cada carpeta y archivo del origen se abre con `O_RDONLY | O_NOFOLLOW`, por su nombre dentro de la
    carpeta ya abierta. `ffprobe` recibe ese descriptor (`file:/dev/fd/N`), no la ruta. Leer puede mover la fecha de
    acceso; nada más cambia. La carpeta que se indica sí puede ser un enlace; nada de dentro.
  - El formato lo dice el contenido (`-format_whitelist mov,matroska,webm,avi,mpegts`), sin listas ni *playlists*.
    Los acompañantes se apartan por el nombre (`.LRV`, `.THM`, `.WAV`, fotos, `.360`, `.icloud`, ocultos), porque un
    `.LRV` es un vídeo para quien lo lee.
  - Capítulos: solo `.MP4` con los nombres de GoPro. Falta uno si hay un hueco desde el primero (`01`, o `GOPR`);
    un capítulo ilegible también deja hueco. Con datos técnicos distintos son clips aparte, sin aviso.
  - `rotation` son los grados que dice `ffprobe` en la matriz de visualización, de 0 a 359; la etiqueta antigua
    `rotate` gira al revés y se convierte. `device` es `GoPro`, o marca y modelo; ninguna otra etiqueta se lee.
  - Cada campo de `ffprobe` se valida: si uno no se entiende o no es finito, el archivo sale como `unreadable`. Ningún
    archivo corta el plan: cualquier fallo al inspeccionarlo es solo suyo. `ffprobe` tiene 30 s por archivo (`timeout`)
    y se detiene en cuanto su respuesta pasa de 1 MiB.
  - `completeness` sale de los tamaños que declara el contenedor, sin decodificar: cajas de primer nivel en MP4/MOV
    (con `moov` y `mdat`), trozos `RIFF` en AVI y el tamaño del segmento en MKV/WebM. MPEG-TS no declara tamaño y
    queda `unverified`, como lo que no lo dice. Un `truncated` se lista con el aviso `CLIP_TRUNCATED`. No comprueba el
    contenido; un MP4 fragmentado cortado justo entre dos cajas pasaría por completo.
  - Una pista de datos que no sea `gpmd`, `camm` ni `tmcd` (`rtmd`, `djmd`, `dbgi`, `mebx`...) da
    `has_location: "unknown"`. No está comprobado cuáles llevan GPS. Las pistas de subtítulos no se examinan.
  - Notas para la segunda parte (sin construir): apuntar dispositivo, inodo, tamaño, `mtime` y `ctime` al abrir y
    compararlos tras leer; reabrir por descriptores de carpeta con `O_NOFOLLOW`, nunca por la ruta unida; llevar el
    descriptor al principio (`lseek` a 0) antes de calcular la huella, porque `ffprobe` puede haber movido su posición
    a través de `/dev/fd`; renombrar sin pisar, porque en un disco de Mac pueden chocar nombres que solo difieren en
    mayúsculas o en NFC/NFD.
- 2026-12-25 — Historia 6.2, primera PR: reglas puras, esquema de la base y `mcc project set-sync` (pendiente de que el
  arquitecto confirme lo añadido a contracts-outline.md). `mcc sync status` llega con la segunda.
  - La carpeta del remoto no admite partes llamadas `projects`, `accounts`, `shared` ni `_versions`: con ellas, la carpeta de un
    proyecto podría quedar dentro de la que sincroniza otro (INV-13). Tampoco partes que empiecen por `.`.
  - `set-sync` todavía no comprueba que el remoto exista ni que sea de tipo `drive` (E06-REQ-01.4): hace falta rclone. La
    segunda PR lo comprueba antes de usarlo y vuelve a validar la forma, porque `project.yaml` puede editarse a mano.
  - `set-sync` sin `--include-raw` deja de incluir los originales. Cada cambio se anota en el historial como
    `project.sync_changed`, con el `--source` de los originales. El remoto solo se anota al cambiar de uno a otro; si el
    anterior no tiene la forma válida, se anota un resumen `sha256:` en su lugar.
  - Un proyecto archivado solo admite `--off`.
  - Una ruta excluida en un lado lo está en los dos, con todo lo que cuelga de ella: un enlace o un archivo con clave en
    local no se toma por «solo en la nube».
  - La regla de los `.jsonl` va antes que la base: si ninguna versión continúa a la otra, es conflicto, también con el mismo
    tamaño.
  - Dos nombres que solo cambian en mayúsculas o en la forma de los acentos (NFC o NFD) son el mismo archivo: conflicto con
    las dos grafías. Igual un archivo frente a una carpeta, o una base que lo conoce con otra grafía. Las exclusiones usan la
    misma clave.
  - «Borrado aquí y cambiado allí» es conflicto, según E06-REQ-02.7; la tabla del contrato decía «Cualquiera». **Para el
    arquitecto y la PO:** la nota de la historia 3 dice que en ese caso se copia, y hay que alinearla. Las voces pagadas
    siguen como borradas (E06-REQ-03.16).
  - Una carpeta `videos/<aaaammdd>-<slug>` no cuenta como nombre con forma de clave, ni su slug dentro de sus propios
    archivos: `hf-escenas-noruega` es un título.
  - Exclusiones que la historia no listaba (**decisión de la PO pendiente**): `Thumbs.db`, `desktop.ini`, `.DS_Store`, `._*`,
    `id_rsa*`, `*.p12` y las copias `nombre (N).ext` de `spend/` y `events/`, con motivo `conflict_copy`: un archivo de más en
    `spend/` bloquea el gasto y hay que mirarlo.
  - Las exclusiones por nombre no miran mayúsculas. Una ruta cuyo nombre parece una clave se excluye y se muestra como
    `[oculto]`.

- 2026-12-25 — Bug 6.6: remoto definido solo con variables (E06, **para el arquitecto**).
  - **Lista permitida.** rclone recibe, además de la lista fija, solo `RCLONE_CONFIG_<REMOTO>_` seguido de `TYPE`,
    `SCOPE`, `CLIENT_ID`, `CLIENT_SECRET` o `TOKEN` (nombre en mayúsculas) del remoto configurado. Ninguna otra opción
    del backend (`_ROOT_FOLDER_ID`, `_TOKEN_URL`, `_USE_TRASH`, `_GLOBAL.*`...): podrían apuntar a otra cuenta o
    carpeta, enviar el token a otro sitio o falsear los listados. Las demás de ese remoto se avisan por su nombre, sin
    valor (`RCLONE_VARIABLES_IGNORED` y en `doctor`).
  - Sin `_TYPE` en el entorno no pasa ninguna: cambiarían un remoto definido en archivo.
  - Con `_TYPE` en el entorno se valida ese, que es el que usa rclone, aunque el archivo diga `drive`, y debe ser
    exactamente `drive`: otro (también `alias`, `union`, `crypt` o con espacios) sale con `SYNC_REMOTE_INVALID`.
  - `doctor --profile sync` dice si cada remoto está en variables de entorno o en archivo, avisa si las variables tapan
    al archivo y no pide archivo si todos los que hacen falta están en variables. Sin ningún proyecto conectado, mira
    los que definen las variables.
  - Con `AUTH_REJECTED` en un remoto de variables, la sugerencia es volver a dar el permiso y actualizar
    `RCLONE_CONFIG_<REMOTO>_TOKEN`, no `rclone config reconnect`.
  - Probado con el rclone de prueba, que lista y resuelve estos remotos como se espera de rclone. Repetido con
    rclone y Drive reales el 2026-12-26: `sync status` y `doctor` ven el remoto. Resultados de `listremotes --long` y de la
    renovación del token, en la tabla de [SP-5](#sp-5--rclone-con-cliente-propio-y-google-drive-2026-12-25).
  - **Sin medir:** qué pesa más si el remoto está en archivo y en variables.
  - **Riesgos abiertos, medidos por el spike 6.1 en Drive real y sin arreglar aquí:**
    - Dos creaciones simultáneas del mismo nombre salen las dos con 0 y dejan dos archivos, a pesar de `--immutable`.
    - Reemplazar un nombre repetido con `--backup-dir` guarda una copia y sobrescribe la otra sin copia. `mcc` ya lo
      congela todo ante `remote_duplicate`, pero no se han probado dos `mcc push` simultáneos en Drive real.

- 2026-12-25 — Historia 9.2, primera parte: registro y `integrations list` (pendiente de la PO; campos y esquema,
  del arquitecto):
  - La historia se entrega en dos PR, como pide. Esta no trae `mcc doctor --integration` ni `--online`
    (E09-REQ-04.3 y 04.4) ni los códigos `HOST_UNREACHABLE`, `INTEGRATION_NOT_FOUND` e `INTEGRATION_INVALID`.
  - Todos los campos de `integration.yaml` son obligatorios, también `download_domains` y `terms_url` (`https://`).
    `cost.estimate` admite `per_unit`, `per_second` y `unknown`. No se comprueba que exista el archivo de `adapter`.
  - ElevenLabs va con `enabled_by_default: true`, porque la voz ya se usa en todos los proyectos. Su `terms_url` y su
    `license_note` no se han verificado contra la web: **confirmar**.
  - `credential_status` resume solo las credenciales con `required: true`; sin ninguna es `not_needed`.
  - No se lee nada si no hay repositorio git o está dentro del almacén. Un enlace, sea `integrations/`, la carpeta o
    el YAML, se deja fuera con aviso. Un `MCC_CONTENT_ROOT` relativo detiene la orden, como en las demás.
  - `mcc.workspace.api` gana `host_role()`.
  - En una declaración se usa el detector estricto de credenciales: en la duda se rechaza. `terms_url` se mira por
    partes, entre `/`. Un sitio con una etiqueta larga de letras y cifras tampoco entra.
- 2026-12-25 — Limpieza de Drive, historia 6.6 (E06-REQ-10 y E06-REQ-11). Miguel pide: «no tengo un límite de espacio, desde la
  herramienta podremos ir eliminando los que vayan quedando atrás con el tiempo en drive para liberar espacio, de hecho, dile al
  desarrollador que añada esa feature, que en la herramienta, los diferentes proyectos tengan recomendaciones de borrados tras 2
  semanas de haberse subido un vídeo (borrado en drive)».
  - **Lectura adoptada por la PO, que Miguel puede corregir:** dos semanas después de publicarse un vídeo en su red, cada proyecto
    recomienda quitar su copia de Drive. Es una recomendación: nada se borra solo y la copia local no se toca.
  - La historia va en dos partes. La A solo recomienda y se puede construir ya. La B quita de Drive y espera a Miguel: E06-REQ-11
    figura en el PRD y en la épica como pendiente de que apruebe el cambio de AD-12.
  - **Tras la revisión, no se recomienda** un vídeo con un render final más nuevo que el publicado, fuera de `approved` o `archived`,
    o sin `post_id` y huella que prueben la publicación. Con un nombre repetido en la nube (SP-5 vio que Drive lo permite), ninguno.
  - **Tras la revisión, al quitar:** solo en una máquina declarada `local` de forma explícita; `resolve` respeta la marca igual que
    `push`; y `status` avisa si esta máquina tampoco tiene copia.
  - **Vuelta atrás:** Miguel puede pedir que se vuelva a subir un vídeo quitado, y queda anotado. Se prefiere a bloquear la
    programación, que tocaría E05 y dejaría el vídeo sin poder salir desde la nube.
  - `--source` es solo un rastro: `mcc` no comprueba que el mensaje exista. Se le dice a Miguel en la pregunta 2.
  - **Abierto, para Miguel:** si «subido» es publicado o subido a Drive; si acepta cambiar AD-12 («Nunca se borra») y completar
    INV-12; si le basta la papelera de 30 días; si los originales de sus grabaciones entran alguna vez; y si se limpia solo desde
    sus ordenadores. Las preguntas están en la épica E06 y el texto propuesto, en la historia.
  - **2026-12-27 — Cambio de regla propuesto a Miguel en una PR propia.** Miguel dijo «estoy de acuerdo con todo lo que
    comentas» tras fusionar la historia. La PR aplica el texto propuesto en la historia: AD-12 deja de decir «Nunca se borra» y
    permite que `mcc sync cleanup` lleve a la papelera de la nube renders ya publicados con la lista exacta confirmada; INV-12
    añade que sin esa confirmación `mcc` rechaza quitar un archivo de la nube. Solo vale si la fusiona Miguel. La parte B sigue
    esperando además la prueba de la papelera en `mcc-spike-sp5`.
  - **Antes de la parte B:** probar la papelera en la carpeta `mcc-spike-sp5` con un archivo sintético: que rclone lleva a ella con
    `drive.file` y si lo que contiene ocupa espacio. SP-5 no lo probó y la historia 6.1 hoy prohíbe `delete`; hay que ampliarla.
    **Hecho el 2026-12-28:** [papelera de Drive](#papelera-de-drive-ampliación-de-sp-5-2026-12-28).

- 2026-12-26 — Historia 9.2, segunda parte: `mcc doctor --integration` y `--online` (**pendiente de la PO**):
  - `--online` sin `--integration`, o `--profile` con `--integration`, es `USAGE_ERROR`. `--integration` no ejecuta las
    comprobaciones de los perfiles.
  - Que falte una credencial o que la máquina no sea la admitida se informa (`available`, `reasons[]`) con código 0.
    Solo un sitio al que no se llega hace fallar la orden.
  - Se prueban `domains` y `download_domains`, una vez cada sitio, también si la integración no está disponible.
  - `blocked` es un 403 del proxy al `CONNECT`, o un 403 con la cabecera `x-deny-reason`. Cualquier otro fallo del
    proxy es `unreachable` con `reason: proxy`, salvo el 407, que es `proxy_auth`. `HOST_UNREACHABLE` es reintentable
    solo si no hay ningún sitio `blocked` ni con `proxy_auth`.
  - Los 10 segundos son el límite total por sitio, con la consulta del nombre.
  - E09: `domains` y `download_domains` admiten como máximo 20 sitios cada una. Más es `INTEGRATION_INVALID`.
  - E09: `--online` tiene 60 segundos en total. Un sitio al que no da tiempo sale `not_checked` con
    `reason: deadline`, y la orden falla con `HOST_UNREACHABLE` y `details.not_probed[]`: no se da por bueno lo que no
    se ha probado.
  - Un manifiesto no admite nombres `*.internal`, `*.local`, `*.localdomain` ni `localhost.*`, ni `nip.io` o
    `sslip.io`: nunca son un servicio público.
  - Si no se lee ninguna carpeta (sin repositorio git, en el almacén o `integrations/` enlazada), la respuesta es
    `INTEGRATION_NOT_FOUND` con el motivo. Una carpeta enlazada es `INTEGRATION_INVALID`. El `id` escrito no se repite.
- 2026-12-26 — Historia 9.4, primera parte: coste y saldo antes de pedir y función de envío (**todo pendiente de la PO**;
  órdenes y puerto, del arquitecto).
  - Entra el paso 1 de la historia: `integrations generate` (solo el plan), tope para un coste desconocido, envío único
    contra una concesión y saldo en `voice take`. **No hay `--execute`, trabajos, `resume` ni `jobs`**: hasta la segunda
    PR ninguna orden envía una petición de pago de una integración.
  - **Precio declarado.** `integration.yaml` no cambia: el adaptador devuelve `Estimate(amount, priced_on)` y la fecha
    es la de su precio. Sin fecha, la estimación se rechaza. Con `cost.estimate: unknown` en la declaración se ignora la
    cifra del adaptador.
  - `--max-cost` con un coste estimado también limita: si el estimado lo pasa, el plan dice `over_max_cost`.
  - Un coste desconocido sin `--max-cost` sale con `COST_CAP_REQUIRED` también en el plan, con el saldo en `data.plan`.
  - El tope de un coste desconocido necesita su aprobación aunque no haya tope de proyecto; motivo `cost_unknown`
    (`reserve_budget(..., approval_required=True)`). La prueba de CLI de E09-REQ-06.1 llega con `--execute`.
  - Códigos nuevos que la historia no listaba: `INTEGRATION_NOT_FOUND` (4, el que la historia 9.2 ya preveía) e
    `INTEGRATION_NOT_RUNNABLE` (7, el que la historia 9.5 preveía): sin adaptador, sin cobro, adaptador que no carga o
    no estima, o que pide un sitio no declarado.
  - El plan no mira la credencial, la máquina (`hosts`) ni si la integración está activada (historia 9.5).
  - `voice take`: `data.plan.budget` va con y sin `--execute` (leído antes de pedir nada); si el libro no se puede leer
    es `null` y la orden sigue como antes. Lo mismo en `integrations generate`, y las dos añaden el aviso
    `LEDGER_UNREADABLE`, que nombra `ledger_unreadable`: un saldo desconocido nunca se muestra con cifras.
  - `plan.reasons[]` lleva todos los motivos por los que no cabe (`reason` es el primero), y el texto de `--human` dice
    lo mismo, con si hace falta el sí y la fecha del precio.
  - Un precio con fecha posterior a hoy se rechaza (`INTEGRATION_NOT_RUNNABLE`): nunca llegaría a ser viejo.
  - **Para la PO, a decidir en la segunda parte:** qué cantidad se reserva cuando hay estimación y además `--max-cost`
    (el plan comprueba hoy la estimación contra los topes y `--max-cost` solo la limita); y que el saldo es por proyecto
    y servicio, no por la cuenta del proveedor, que pueden compartir varios proyectos.
  - El límite total de un intercambio (`SocketDeadline`) pasa de `mcc.voice` a `mcc.shared` para que lo usen los dos
    envíos. La voz no cambia.

- 2026-12-26 — Historia 9.3: `mcc integrations validate` y skills de terceros fijadas (**pendiente de la PO**):
  - La «documentación» que la historia dice revisar son `license_note` y `terms_url`: no se exige ningún archivo más.
  - Las reglas de importación se aplican a todo `.py` de la carpeta, no solo al adaptador, salvo `test_*.py` y
    `conftest.py`. También se rechazan `eval`, `exec`, `compile` y `__builtins__`. La biblioteca estándar admitida
    incluye `urllib.parse`; no incluye `pathlib`, `logging` ni `time`. Tampoco se admiten `open`, ningún `urllib.*`
    que no sea `parse`, ni importar desde un módulo admitido otro módulo (`from uuid import os`).
  - El contrato de un puerto es una clase `…Contract` de `tests/support/`. Todavía no se comprueba que sea la del
    puerto de esa integración (**del arquitecto**). El de `MediaGenerator` es `GeneratorContract` (historia 9.4): una
    carpeta de generador pasa esta regla con un `test_*.py` que la herede.
  - En el código, un texto de una sola palabra se mira con el detector estricto, salvo un identificador en
    minúsculas y cifras (un nombre de modelo) que no sea hexadecimal ni tenga 32 o más caracteres seguidos; la
    prosa y los comentarios, solo por formas conocidas, para no rechazar código corriente.
  - En los mensajes, los nombres de skills, carpetas y campos se muestran salvo que tengan la forma de una
    credencial conocida o parezcan aleatorios (hexadecimal o mezcla de letras y cifras que no sea un identificador en
    minúsculas como los de arriba). Los valores de `integration.yaml` se siguen ocultando ante la duda.
  - Sin carpeta `integrations/` no hay nada que comprobar (código 0). Si existe y no se puede leer (enlace, sin
    repositorio git o en el almacén), falla. Las carpetas `_*` no se revisan, salvo que sean un enlace.
  - Solo se ignora un archivo corriente llamado exactamente `.DS_Store`. `.agents`, `.agents/skills`, `.claude` y
    `.claude/skills` no pueden ser enlaces, y `.claude/skills/<nombre>` debe decir `../../.agents/skills/<nombre>`.
  - E09-REQ-10 sustituye a E01-REQ-04.21 (`mcc skills lint` revisaba solo las `mcc-*`). La PO debe actualizar el
    texto de E01.
  - Límite conocido: una skill de terceros llamada `mcc-*` cuenta como propia y no se le exige estar fijada.
  - Una carpeta de skill de terceros en `.agents/skills/` sin enlace en `.claude/skills/` pasa:
    E09-REQ-10 no lo pide.
  - El test de E01-REQ-04.21 añade ahora la skill ajena a `skills-lock.json`: sin fijar ya no pasa.

- 2026-12-26 — Historia 9.4, segunda parte, primer trozo: `generate --execute` y `job.json` (**pendiente de la PO**;
  puerto y formato, del arquitecto).
  - **Corte.** Entra pedir una vez y anotar lo que pudo gastarse. **Quedan para una tercera PR:** consultar el estado,
    `resume`, `jobs`, `--wait` y el cierre por `reservation_id` (E09-REQ-08.3, 08.7 y 08.9). Hasta entonces un trabajo
    `submitted` deja su reserva abierta: cuenta contra el tope y, a las 24 horas, como gastada.
  - **Para la PO: cuánto se reserva.** El tope de `--max-cost` si se da, y si no la estimación; nunca menos que la
    estimación. Si la estimación pasa de `--max-cost` no se pide (`COST_CAP_REQUIRED`). El plan lo dice en
    `plan.reserve`.
  - **Para la PO:** el saldo y «ya pedido» son por proyecto. La misma petición en dos proyectos se paga dos veces,
    aunque compartan cuenta del proveedor.
  - **Una vez.** La huella manda: un trabajo de esa huella, o una reserva de ella con línea `used` sin liberar, impide
    pagar otra sin `--again`. No lo impiden un `prepared` (no envió nada) ni uno cuya reserva se liberó (no se cobró,
    y un `retryable: true` se puede repetir). El libro manda sobre `job.json`: `request_id` de la reserva es el `job_id`
    y sus cifras no se leen del trabajo. Si el libro la tiene y el trabajo no se lee, `ALREADY_EXISTS`.
  - Dos órdenes iguales a la vez en una máquina se turnan; la que tiene que esperar devuelve el trabajo de la otra,
    también con `--again`. Entre máquinas sigue el límite conocido de la historia.
  - **Qué libera.** Sin conexión, sitio no declarado y 400, 401, 402, 403, 404, 413, 422 o 429 sin coste
    (`AUTH_REJECTED` para 401 y 403; `PROVIDER_UNAVAILABLE` para 429 y sin conexión, los únicos `retryable`;
    `GENERATION_FAILED` el resto). Cualquier otra respuesta, o una aceptación sin número legible, es
    `GENERATION_UNKNOWN` y la reserva queda **abierta** (no se liquida: cuenta igual).
  - Un proceso que muere entre reservar y escribir `submitting` deja el trabajo `prepared`: se puede volver a pedir,
    con otro trabajo, y su reserva **sigue contando** hasta que la tercera parte la libere.
  - **Para el arquitecto, el puerto:** el adaptador no recibe la concesión ni envía: `submit(request, credential)`
    arma la petición, `submitted(answer)` da el número y `charged(answer)` lo que un rechazo cobró. Recibe la primera
    credencial declarada. Su contrato es la clase `GeneratorContract` de `tests/support/generation.py`, para que la
    comprobación de la historia 9.3 («un test `…Contract` por carpeta») valga para un generador.
  - El trabajo guarda el texto y los parámetros (ya rechazados si parecen credenciales) y nunca cabeceras ni
    respuestas. Del proveedor solo el número: hasta 512 caracteres ASCII visibles (vale `operations/abc`), sin espacios ni
    caracteres de control. Es un dato y nunca forma una ruta de archivo; quien lo ponga en una dirección (tercera PR)
    debe codificarlo. Los eventos llevan `reason: sha256:<huella>`.
  - Un coste de rechazo que no sea `None` ni una cantidad válida cuenta como quizá cobrado (`GENERATION_UNKNOWN`).
    Si el libro no se puede leer tras la aceptación, el trabajo se devuelve con el gasto `unconfirmed` y el aviso
    `LEDGER_UNREADABLE`. `--execute` avisa `PRICE_STALE` como el plan.
  - `--execute` no mira `hosts` ni si la integración está activada (historia 9.5). Aviso nuevo: `JOB_UNREADABLE`.
- 2026-12-26 — Historia 9.6, primera parte: `.mcp.json` y su comprobación (**pendiente de la PO y del arquitecto**).
  - La historia va en dos PR. Quedan para la segunda, que necesita el sí de Miguel: el hook `paid_guard.py`,
    `.claude/settings.json`, `integrations allow-mcp`, INV-5.17 a 5.22 y la línea de `CLAUDE.md`.
  - **Para el arquitecto:** `integration.yaml` no tiene bloque `mcp:` y su esquema no cambia; lo del MCP va en
    `guard.json`. A los campos de la historia se añaden `schema_version`, `unit` y `mcp_command` (la orden entera de
    un servidor que se lanza, que no tiene dirección). La dirección y la orden se comparan exactas.
  - Lleva `guard.json` toda integración que cobra, también si no tiene MCP. El test de la historia 9.3 lo crea ahora
    para sus integraciones de pago. `paid_hosts` puede llevar sitios de más: solo bloquean más.
  - **Credenciales: lista de lo admitido.** En una posición que puede llevar una clave no se busca «algo con forma de
    clave»: el valor es una referencia `${VAR}` o un literal inofensivo (`true`, `false`, hasta cinco cifras, un nivel
    de registro, `stdio`, `http`, `sse`, `serve`, `start`, `mcp` o vacío).
    - Cabeceras: nombre válido (sin espacios ni `:`) y valor `${VAR}`, con `Bearer`, `Basic`, `Token` o `ApiKey`
      delante si hace falta. `Accept`, `Content-Type` y `User-Agent` admiten además su forma habitual.
    - `env`: cada nombre está en `mcp_env` del `guard.json`; con nombre de credencial, solo `${VAR}`.
    - Argumentos del programa: opciones (`--letras` o `-x`), literales inofensivos, cabeceras como las de arriba y
      direcciones `https://` sin usuario y con parámetros `${VAR}` o inofensivos. `${VAR}` solo detrás de una opción
      con nombre de credencial, y lo que sigue a esa opción es `${VAR}` aunque parezca otra opción.
    - `oauth`: `clientId` (identificador sin forma de clave, o `${VAR}`) y `callbackPort` (número de puerto).
    - Además, nada puede tener forma de clave (tampoco de UUID), se rechaza `${VAR:-…}` en cualquier sitio y un texto
      de más de 4096 caracteres. Límite: un valor de hasta cinco cifras en un nombre neutro, o una clave en la ruta de
      una dirección sin forma conocida, pasa.
  - `guard.json` está en git: su `mcp_command` pasa las mismas comprobaciones, y sus direcciones deben ser de
    `domains`. **Para el arquitecto:** campo nuevo y obligatorio `mcp_env` (nombres de variables admitidas).
  - **Versión exacta.** Solo `npx [-y] paquete@X.Y.Z` (semver estricto, cifras ASCII), `uvx paquete@X.Y.Z` o
    `uvx --from paquete==X.Y.Z orden`, y `docker run [-i --rm --init -e] imagen@sha256:…`. Se rechazan etiquetas,
    direcciones git, otras opciones del lanzador, rutas y, como paquete u orden, los lanzadores e intérpretes (`npm`,
    `npx`, `node`, `python*`, `uv`, `pip*`, `sh`, `bash`, `env`, `docker`…). Con `mcp-remote`, el destino va escrito.
    Las variables que cambian qué se ejecuta o de dónde baja (`npm_config_*`, `UV_*`, `PIP_*`, `DOCKER_*`, `LD_*`,
    `DYLD_*`, `NODE_*`, `PYTHON*`, `XDG_*`, `SSL_CERT_*`, `*_PROXY`, `PATH`, `HOME`, `APPDATA`, `ENV`…) se rechazan
    sin mirar mayúsculas, aunque estén en `mcp_env`. Límite: la versión fija el paquete, no sus dependencias, y la
    lista de intérpretes no es completa.
  - **Sin escritura externa:** se rechaza el MCP de una integración `publishing` o `storage`. Límite: el manifiesto no
    dice si las de otro `kind` escriben fuera.
  - **Lo que se admite en el archivo:** solo `mcpServers`, hasta 20 servidores y 64 KiB; en un servidor `stdio`,
    `type`, `command`, `args` y `env`; en uno `http` o `sse`, `type`, `url`, `headers` y `oauth` (`clientId`,
    `callbackPort`). `headersHelper` y cualquier otro campo o tipo se rechazan.
  - **De pago:** un servidor con nombre de un servicio que cobra, o que nombre uno de sus sitios en cualquier campo,
    se rechaza aunque otra integración lo declare. Higgsfield aún no tiene carpeta: hoy se rechaza por no declarado.
    Antes de buscar el sitio se deshacen los `%XX`, las formas Unicode equivalentes, los puntos IDNA y lo invisible.
  - ElevenLabs: `mcp_url` `https://api.elevenlabs.io/v1/mcp` (docs/research/B-video-tools.md); `free_tools` queda
    vacío hasta verificar los nombres de sus herramientas y `unit` `credits` está **sin verificar** para el MCP.
  - Límite conocido: solo se revisa `.mcp.json` de la raíz, no uno en una subcarpeta.

- 2026-12-26 — Historia 9.4, tercera parte: consulta, `resume`, `jobs`, `--wait` y cierre (**pendiente de la PO**;
  puerto, del arquitecto).
  - **Puerto.** `status(remote_id, credential)` arma la consulta y `progress(answer)` la entiende. El núcleo solo la
    envía si es un `GET` sin cuerpo a un sitio declarado. Un adaptador sin las dos no se paga
    (`INTEGRATION_NOT_RUNNABLE`): no se podría seguir.
  - **Para la PO:** «running» de E09-REQ-08.9 es el aviso `JOB_RUNNING`; `job.status` sigue en `submitted`, que es el
    estado de la historia.
  - Dentro de `generate`, un fallo al seguir no es un error: ya está pagado. Solo `failed` sale como
    `GENERATION_FAILED`. Un `resume` posterior de un trabajo ya cerrado devuelve 0 con su estado, también si falló.
  - El cierre usa la reserva que el libro liga al trabajo (`request_id`, servicio y huella); nunca el
    `reservation_id`, las cifras ni el estado de `job.json`. Un `job.json` que dice haber acabado con la reserva
    abierta se vuelve a consultar. Si dos trabajos del proyecto tienen el mismo número del proveedor, no se cierra.
  - Desde otra máquina se anota el resultado y la reserva sigue abierta; la cierra un `resume` en la que reservó.
  - `resume --execute` libera la reserva de un trabajo `prepared` sin línea `used` (un proceso muerto antes de enviar),
    y solo con el libro entero: con cualquier línea en duda responde `GENERATION_UNKNOWN` (9) y no libera, porque la
    línea perdida podría ser esa.
  - **Número del proveedor.** El libro no lo guarda (su formato no cambia). Al aceptar, `generation.submitted` lleva en
    `source` su huella (`remote_sha256:<huella>`). El coste del proveedor solo cierra la reserva si esa huella coincide
    con el `remote_id` de `job.json` y todos los trabajos del proyecto se leen. Si no, o si falta (también los
    aceptados antes de este cambio, o si el evento no se pudo escribir), la reserva queda abierta con
    `SPEND_NOT_SETTLED`: cuenta lo reservado.
  - **Límite conocido, para el arquitecto:** quien pueda editar a la vez `job.json` y los eventos (o el libro) del
    proyecto todavía puede hacer cerrar con el coste de otro trabajo de la cuenta del proveedor.

- 2026-12-28 — Bug 9: un número de trabajo que parece una clave (**pendiente de confirmar por la PO y el
  arquitecto**).
  - Tras un 2xx, del número solo se valida la forma y se guarda entero en `job.json`: es un identificador del proveedor,
    no una credencial, y sin él no se puede retomar lo pagado. Antes se perdía (unas 3 a 5 de cada 10.000 veces, según
    su formato).
  - Toda salida lo oculta (`[oculto]`, aviso `REMOTE_ID_HIDDEN`). `httpx` deja de registrar direcciones en INFO (se
    ajusta en `ndjson_logging`), que llevaban el número de cada consulta.
  - **INV-2 y `sync`.** `job.json` queda en el almacén con un valor que el detector puede tomar por clave. `sync` no
    cambia: entonces ese archivo no viaja (`SYNC_FILE_WITHHELD`) y lo demás sí. En otra máquina no se puede retomar ese trabajo; el
    libro viaja y repetir la orden da `ALREADY_EXISTS`, sin pagar. Descartado: eximirlo del detector (relaja un
    control) y guardar el número en `MCC_STATE_DIR` (parte el trabajo en dos sitios).
  - `job.json` se puede editar: un número así, leído del disco, solo se envía si su huella es la de
    `generation.submitted`. Al recién recibido del proveedor, `generate` (también con `--wait`) no se la exige. El evento
    se intenta escribir aunque `job.json` falle. Sin evento, `resume` se niega (`MANIFEST_INVALID`) y ni `jobs` ni los
    avisos lo ofrecen: dicen que se mire en la cuenta del proveedor con el número de `job.json`.
  - **Límite, para la PO:** en ese caso no hay ninguna orden que cierre la reserva; sigue contando lo reservado.
  - **Para la PO:** si `job.json` no se puede escribir (E09-REQ-08.10), el error da el número entero aunque parezca una
    clave: es la única copia.
  - Un número que contiene la credencial enviada, o 12 caracteres seguidos de ella, sin mirar mayúsculas, no se guarda
    (`GENERATION_UNKNOWN`). Con la credencial puesta por el proxy no se puede comprobar.
  - El libro no tiene excepciones al detector: admitir sin él un identificador propio dejaría escribir un valor por el
    que `sync` retiene el libro entero del mes (otra máquina no vería el gasto, INV-5). Desde que la forma de Meta exige
    `EAA` en mayúsculas, lo que genera `mcc` no se toma por clave.
  - **Pendiente:** el `request_id` de voz (`<hex>-<clave>`) y el `subject_id` `gen:<sha256>` pasan también por el
    detector; solo fallaría con formas en mayúsculas que el programa no genera.
- 2026-12-30 — Historia 5.4, entrega (a): `queue list` y el plan de `queue tick`. Sin red y sin escribir. **Pendiente de
  que el arquitecto confirme** lo añadido a contracts-outline.md.
  - `--execute` no existe todavía: pedirlo es un error de uso (2). Llega con la entrega (c).
  - El plan usa las mismas comprobaciones que `preflight` y sale con 0 aunque algo impida enviar.
  - Solo se elige lo que está en `<account_id>.json`. Las copias en conflicto no se eligen, pero sí cuentan para el
    límite diario, una vez por publicación.
  - Día de un envío: el de `published_at` en la zona de la cuenta; si no consta, el de sus intentos no rechazados. En una
    importada de la que solo consta el día, ese día tal como está escrito. Un `publishing` sin ninguna fecha cuenta como
    de hoy; lo demás enviado sin fecha no cuenta, porque bloquearía la cuenta para siempre, y sale en `sent_undated`.
  - Un intento que aún no ha dado la orden de publicar cuenta también hoy, aunque empezara ayer.
  - Una máquina que no declara `MCC_HOST_ROLE` (ni en `config.toml`) no es la que publica: el valor por defecto `local`
    no basta (AD-13).
  - Si la zona de la cuenta no existe, `sent_today` es `null` y el plan lo señala con `timezone_invalid`.
  - Una publicación ilegible, de cualquier cuenta, detiene la cola con `MANIFEST_INVALID`: podría ser de esta (INV-7).
  - Una vencida que lleva más de `stale_after_h` se elige y sale con `schedule_expired`. Retirarla es de la historia 5.5.
- 2026-12-30 — Historia 5.4, entrega (b): adaptador de Instagram y `publish preflight --upload`. Probado solo contra un
  servidor falso. **Pendiente de que el arquitecto confirme** lo añadido a contracts-outline.md.
  - Sin `--execute` enseña el plan y no usa la red. Con él sube el archivo y no lo publica; no escribe nada en el almacén.
  - Solo lo toleran `account_disabled`, `not_scheduled` y `schedule_expired`. En pausa no se ensaya (INV-8).
  - `NOT_THE_RUNNER` (5) es nuevo. También vale para el ensayo: AD-13 deja `prepare` a la máquina que publica.
  - La cuenta se elige por `handle` entre las asignadas a la credencial.
  - Se repite, hasta 5 intentos con 10 s entre ellos, un archivo rechazado sin motivo conocido, una respuesta perdida, un
    5xx o un error transitorio. Cada intento crea un contenedor nuevo y vuelve a comprobar la pausa y los permisos.
  - No se repite lo que Meta rechaza al crear el contenedor (un texto no válido, por ejemplo), un límite de llamadas (429
    o códigos 4, 17, 32, 368 y 613) ni un vídeo que sigue procesándose a los 5 minutos: solo añadiría llamadas.
  - Ningún intento empieza pasada media hora, para que la subida entera quede dentro de los 60 minutos de E05-REQ-07.4.
  - 401, 403, los errores 10, 102, 190 y 200 a 299 y el subcódigo 5258005 paran en el primer intento con `AUTH_REJECTED`
    (8). El mensaje distingue clave rechazada, permiso que falta y aplicación bloqueada. Un 403 con código de límite no
    culpa a la clave. Guardar `credential_status` es de la historia 5.5.
  - Los códigos 10 y 5258005 se han visto en esta aplicación. Los demás salen de lo que se sabe de la documentación de
    Meta, que no se ha podido abrir desde la nube: **por contrastar**.
  - Los bytes se leen una vez a memoria (100 MB como mucho) y se suben esos, si su huella es la aprobada (INV-7.2).
  - De lo que responde Meta solo se repiten los números de error.
- 2026-12-30 — Historia 5.4, entrega (c): `queue tick --execute`. Probado solo contra un servidor falso. **Pendiente de que
  el arquitecto confirme** lo añadido a contracts-outline.md.
  - Con el límite diario alcanzado sale con 0 y `changed: false`: no es un fallo, otro día saldrá. Con la cuenta apagada
    sale con 6; con otro impedimento, con el código que da `preflight`.
  - Un intento abierto, de cualquier edad, detiene la cola de su cuenta con `SEND_IN_PROGRESS` (5). Cerrar los de más de
    60 minutos llega con la entrega (d). Uno dudoso (`unknown`) no detiene a las demás, pero cuenta en el límite de su día.
  - Lo que falla antes de la orden de publicar deja la publicación en `failed` y el intento en `rejected`, también una
    pausa o una retirada del permiso: la tabla de estados no permite volver a `scheduled`.
  - Mientras envía, las comprobaciones juzgan la publicación como estaba antes de su propio intento. Que su hora caduque
    durante la espera no la detiene.
  - Ya está en la cuenta si alguna de las 10 últimas tiene el mismo texto, sin contar diferencias de espacios ni de forma
    de los acentos. Dos vídeos con el mismo texto se frenan: queda `unknown` (9) y lo cierra una persona.
  - Consta que Meta rechazó la orden de publicar solo con un 4xx no transitorio cuyo código está en una lista cerrada (10,
    100, 102, 190, 200 a 299, 9007 y el subcódigo 5258005). Todo lo demás es dudoso, también un código desconocido o un
    límite de llamadas. La lista está **por contrastar** con la documentación de Meta.
  - Entre el intento y `commit_started_at` no se escribe nada: taparía el intento de otra máquina que aún no se ve. Por eso
    `remote_handle` se guarda con `commit_started_at`, y no antes como dice la secuencia de la arquitectura.
  - Antes de la orden se vuelven a mirar la máquina que publica, la cuenta de destino, el límite del día y los demás envíos
    abiertos. De dos a la vez sigue el que empezó antes.
  - Si `commit_started_at` no queda asegurado en disco, no se publica.
  - La espera es de 480 s: los 360 s de INV-7.3 más dos minutos para que una publicación se vea en la cuenta. Dos máquinas
    solo podrían publicar las dos si el almacén tarda en verse más que la espera menos ese tiempo (simulado, no medido).
    **Hay que medir dos máquinas de verdad antes de encender una cuenta** (historia 10).
  - No se da la orden si el intento lleva más de 50 minutos, para que siga vivo al recibir la respuesta. Entre
    anotarla y darla pasan 15 s, para que el almacén se lleve la nota.
  - Si se publica y no se puede anotar, sale con `PUBLICATION_UNKNOWN` (9) y el identificador en `error.details`.
  - `published_at` es la hora en que contesta Meta. Si no da el enlace, `url` queda en `null`. El enlace se pide
    después de anotar la publicación.
- 2026-12-30 — Historia 5.4, entrega (d): `publish reconcile` y los intentos abandonados. Probado solo contra un servidor
  falso. **Pendiente de que el arquitecto confirme** lo añadido a contracts-outline.md.
  - Un intento abierto más de 60 minutos lo cierra `queue tick --execute`, sin red, y después sigue con lo que toque. Sin
    orden de publicar pasa a `failed`; con ella, a `unknown`. Si uno no se puede cerrar (por ejemplo, en un proyecto
    archivado) avisa con `ATTEMPT_NOT_CLOSED` y no detiene la cola. `reconcile --execute` también lo cierra, pero antes
    mira la cuenta: el aviso de la orden pudo no llegar desde la máquina que murió.
  - `reconcile` mira las 50 últimas de la cuenta. Es la suya la que tiene el mismo texto, no es de otra publicación y
    salió después de la orden (con 5 minutos de margen por los relojes). Si puede ser de otro envío en
    duda con el mismo texto, sigue en duda y pide conciliar antes ese. Dos órdenes con el mismo texto a menos de 5 minutos
    no se distinguen: hay que resolverlas a mano.
  - Si no la encuentra, pregunta por el estado del contenedor. Si es `PUBLISHED`, es la única que salió en los 5 minutos
    siguientes a la orden; si no hay una sola, sigue en duda. El estado consta en la referencia de Meta:
    <https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-container>.
  - `--not-published` y `--source` van juntos. Solo cierra si han pasado 60 minutos desde la orden y se ha podido mirar la
    cuenta entera desde entonces; si está allí, manda la cuenta.
  - Límite conocido: un envío dudoso de un proyecto archivado no se puede conciliar, porque ahí no se escribe.
  - Solo concilia la máquina que publica (AD-13), también con la cuenta apagada o el proyecto en pausa: no envía nada.
- 2026-12-30 — Historia 5.5, entrega (a): credencial rechazada y `mcc doctor --online --account`. Probado solo contra un
  servidor falso. **Pendiente de que lo confirme el arquitecto:**
  - `credential_status: invalid` se guarda con el mismo criterio que da `AUTH_REJECTED` en el adaptador, al enviar, al
    ensayar la subida y al conciliar. Un corte de red o un límite no lo cambian, ni un 403 sin error de Meta, pasajero o
    con los códigos 1, 2 o 9. Si la orden de publicar recibe un 401 que no es un no claro, la publicación queda en duda
    (`PUBLICATION_UNKNOWN`) y la cuenta se detiene igualmente.
  - Solo se detiene si la cuenta sigue con la credencial rechazada. Si no se puede escribir, se dice, y el error sigue
    siendo el rechazo. El evento `account.credential_rejected` va al proyecto de la
    publicación, porque las cuentas no tienen historial propio.
  - Con la cuenta detenida, `queue tick --execute` termina con código 8 en cada ejecución, haya o no algo vencido, para
    que se vea. Antes cierra los intentos abandonados, que no usa la red. `publish reconcile` sí puede preguntar.
  - `doctor --account --execute` solo vale en la máquina ejecutora: la credencial de otra máquina no dice nada de la que
    envía. No anota evento, porque no actúa sobre un proyecto.
  - Una cuenta de otra red se rechaza con `PUBLICATION_INVALID` antes de leer su credencial.
  - `doctor` solo demuestra que la clave ve la cuenta. Si no puede publicar, la dará por buena y el envío siguiente
    volverá a pararla. Probar más pediría una segunda llamada, y la historia fija una.
  - Si no se encuentra el perfil, el estado no cambia: la red ha contestado, pero no ha rechazado la credencial.
- 2026-12-30 — Historia 5.5, entrega (b): lo caducado vuelve a borrador. **Pendiente de que lo confirme el arquitecto:**
  - Sustituye a «sale con `schedule_expired`» de la 5.4 (a): `queue tick` ya no elige una caducada. Sin `--execute` la
    anuncia en `plan.expired`. `publish preflight` sigue diciendo `schedule_expired`.
  - Se retira también con el proyecto o el almacén en pausa: no envía nada, y al reanudar no saldría a deshora. Con la
    cuenta apagada, detenida o de otra máquina no se escribe.
  - Si no se puede escribir, como en un proyecto archivado, avisa y sigue con la siguiente.
  - Pierde la hora, la copia del experimento y la confirmación para otra cuenta, igual que con `publish unschedule`.
- 2026-12-30 — Historia 5.5, entrega (c): la reserva, `video set-reserve` y `account set-limits`. **Pendiente de que lo
  confirme el arquitecto:**
  - Una reserva es un vídeo con `reserve: true` y un borrador válido para la cuenta. Pasa las comprobaciones de `publish
    schedule` y se programa en la misma escritura que abre su intento: así ninguna se queda en la cola para otro día. El
    historial dice los dos pasos.
  - Justo antes de abrir el intento se vuelve a mirar si el día sigue vacío (`REVISION_CONFLICT`), y antes de la orden de
    publicar, que nada más haya salido hoy, aunque `max_per_day` lo permita, y que no se haya acabado el día.
  - Un intento de reserva por día y cuenta: un fallo que se repite gastaría todas. No se usa en los 15 últimos minutos del
    día, y `set-limits` no admite una hora de reserva posterior a las 23:30.
  - Se busca en todos los proyectos que usan la cuenta. Sale la más antigua que esté lista; de las anteriores se avisa.
  - Sin reserva lista, `queue tick` sale con 0 y un aviso en cada ejecución: no es un fallo de la cola.
  - Deja de ser reserva cualquier vídeo marcado que salga, también si se programó a mano o lo confirma `publish reconcile`.
    Si el envío falla con un no claro, sigue marcada, pero su publicación queda en `failed` y no se repite sola.
  - Una publicación normal fallada ese día no cuenta como enviada: la reserva puede salir.
  - Las cuentas no tienen historial: `account.limits_set` se anota en cada proyecto que usa la cuenta.
  - Máximos de `set-limits`: 50 envíos al día y un año de retraso, con un mínimo de 1 hora. Son topes contra errores de escritura, no de Meta.
- 2026-12-30 — Historia 5.6: `metrics collect`. Probado contra un servidor falso y una vez con la cuenta real, sobre una
  copia del almacén y solo leyendo: sin el permiso, Meta contesta el error 10 y quedan los me gusta y los comentarios, con
  los mismos valores que `medir.py` anotó en esa ventana. **Pendiente de que lo confirme el arquitecto:**
  - Me gusta, comentarios y estadísticas se piden en una llamada por publicación, con los mismos campos que `medir.py`. Si
    Meta contesta que falta el permiso, una segunda llamada pide solo lo público, y a las siguientes publicaciones ya no se
    les piden las estadísticas. Falta ver la respuesta con el permiso puesto (OQ-14): hasta entonces, OKR-3 queda pendiente
    y hay que repetir la comparación con las visitas.
  - Si Meta rechaza las estadísticas de un vídeo por otro motivo, no se guarda nada a medias: la publicación sale como
    fallo y se repite mientras dure el margen. `medir.py` sí anotaba los me gusta.
  - Los seguidores se piden una vez por ejecución. Si esa lectura falla no se mide nada, porque demuestra que la clave ve
    la cuenta. Queda margen para repetir.
  - Si Meta limita las llamadas, rechaza la clave o contesta un 403, no se consulta nada más. Un rechazo para la cuenta,
    como al publicar; que solo falte el permiso de estadísticas, no.
  - Una ventana ya medida no se repite aunque sus visitas estén vacías: añadir el permiso no rellena lo anterior.
  - Una publicación con el día 28 medido y sin cerrar, también importada, se cierra en la siguiente ejecución. Una que
    pierde esa ventana se queda en `published`.
  - Una importada sin identificador de Instagram no se puede medir: se dice, y no cuenta como fallo.
  - Medir funciona con la cuenta apagada y con el almacén en pausa: no publica nada.
- 2026-12-30 — Historia 5.8 (a): `migrate shadow-run`. Por confirmar por el arquitecto: la orden, el código
  `ACCOUNT_ENABLED` y el archivo `shadow/`. Decidido por la PO:
  - **Decide como si la cuenta estuviera encendida** y esta fuera la máquina que publica: se lee así, sin escribirlo en
    ningún sitio. Un test de arquitectura impide que nadie más use esa vista, porque quien envía enviaría con ella.
  - **Lo que se aparta** (`ignored`): el control de calidad de los vídeos importados, que nunca lo pasaron. **Antes del
    relevo** hay que resolverlo: encendida la cuenta, `quality_not_passed` sí los detendría (decidido en la 5.10).
  - **No se aparta** una publicación sin identificar (`unidentified_publication`): detendría la cola de verdad.
  - **`project_turn`** lo usa ahora también `shadow_file.py`, que comprueba cada línea con su modelo antes de escribirla;
    el test de arquitectura que lista quién puede usarlo lo recoge.
  - **Tarde:** un ensayo que acaba después de su hora se guarda con `late: true`; la rutina ya habría publicado y el día no
    sirve para comparar.
- 2026-12-30 — Historia 5.8 (b): `migrate shadow-report`. Por confirmar por el arquitecto: `DIFFERENCE_NOT_FOUND` y que las
  explicaciones vayan en `shadow/` con las decisiones. Decidido por la PO:
  - **Lo publicado** sale del registro antiguo y el texto, del archivo que nombra su cola, no de lo que `mcc` importó.
  - **Emparejar:** el mismo archivo es el mismo vídeo; el resto, por orden de hora.
  - **Horas de la rutina:** se dicen en la orden; si falta el ensayo de una, el día está incompleto. De varios ensayos de
    la misma hora vale el último bueno. Un vídeo que saldría a dos horas cuenta la primera; si entre medias ya lo publicó
    la rutina, es una diferencia (`repeated`): `mcc` no lo reconoció. Un ensayo a una hora que no es de la rutina deja
    ese día incompleto sin remedio: hay que cuidar el `--at` de la tarea programada.
  - **`left_out`** solo se enseña: puede ser de otro día.
- 2026-12-30 — Historia 5.8 (c): `mcc status`. Decidido por la PO: una publicación vencida es alerta también con la cuenta
  apagada, una medición pendiente no lo es, y las ventanas de medición perdidas solo salen en `metrics collect`.
  Una publicación rechazada (`failed`) sigue en rojo hasta que se programe otra vez. Los conflictos con la nube no salen
  aquí porque verlos usa la red: solo las copias en conflicto que ya están en el almacén.
- 2027-01-01 — Historia 5.10 (a): `mcc migrate export-registry`. Decidido por la PO:
  - **Parte del registro antiguo** y le añade lo que envió `mcc`. Una línea que la importación apartó no está en el
    almacén, y sin ella la rutina antigua podría repetir ese vídeo.
  - **Un envío cortado antes de la orden de publicar** no se exporta: la red no lo tiene. Con la orden dada, es dudoso.
  - **Sin huella** la línea se escribe con `huella: null` y se avisa: la rutina antigua lee esa clave en todas.
  - **La cola antigua** se atasca con un vídeo que ya salió y no tiene `enlace`, porque lo intenta primero. La orden
    dice cuáles son; el enlace lo pone el agente a mano antes de quitar `PAUSA`.
  - **Un vídeo rehecho en `mcc`** tiene otra huella que su archivo antiguo, y la rutina lo tomaría por nuevo. La orden
    añade otra línea, `enviado`, con la huella del archivo antiguo. Al reimportar sale `extra_fingerprint`: un segundo
    relevo queda por no listo hasta revisarlo. Si se rehízo como otro vídeo, con otro nombre, no hay forma de saberlo:
    antes de quitar `PAUSA` se compara a mano la cola con lo publicado.
  - **Pendiente:** si el archivo de un envío dudoso antiguo cambió después de importarlo, reimportar en un almacén vacío
    se queda con la huella nueva. Las dos siguen en el registro, así que nada se repite.
  - **Nunca sustituye un archivo.** Con la cuenta encendida exporta y avisa: así se puede ensayar la vuelta atrás.
- 2027-01-01 — Historia 5.10 (b): `mcc migrate relief-check`. Decidido por la PO:
  - **Lo que `mcc` no mide** (dos vídeos rehechos, ensayo de subida, mismas mediciones que `medir.py` y corte simulado) se
    da por cumplido con una referencia en `--done`. Se pide en cada comprobación y queda en el historial.
  - **El sí de Miguel** no es un criterio de esta orden: lo pide `mcc publish enable --source`.
  - **Lo vencido cuenta como previsto** mientras aún pueda salir, porque saldría nada más encender. Una reserva no cuenta:
    no tiene hora.
  - **Todo lo que la importación aún traería** deja el relevo por no listo, también una ficha: hay que repetir `mcc
    migrate legacy` antes. Por eso `--dry-run` dice ahora en `plan.changes` si cambiaría algo de lo que ya está.
  - **Cada línea viva de la cola antigua** tiene que estar programada en `mcc`, también si se desprogramó a mano. Si no
    va a salir, se quita de la cola antigua. Las líneas vencidas y las de otra cuenta no cuentan.
  - **La carpeta que se miró** queda en el resultado y en el historial: con una copia, `PAUSA` no dice nada de la viva.
  - **Un vídeo importado no sale con `mcc`:** no tiene su control de calidad (`quality_not_passed`) y no se hace una
    excepción. El relevo se hace sin nada pendiente en la cola antigua, y la reserva se rehace con `mcc`.
- 2027-01-01 — Historia 5.10 (c): `mcc publish enable` y `disable`. Decidido por la PO:
  - **Integrarlas no autoriza el relevo.** Ninguna cuenta real se enciende sin el mensaje de Miguel para esa cuenta.
  - **Volver a encender una cuenta relevada pide otra comprobación**, aunque la anterior tenga menos de 60 minutos: con
    ella apagada pudo publicar el sistema antiguo. Para parar un rato se usa la pausa del proyecto o del almacén.
  - **Encender no vuelve a mirar el hueco de 4 horas.** Lo mira `relief-check`, y vale los mismos 60 minutos.
  - **Basta una autorización permanente** vigente en un proyecto que use la cuenta. Cada envío comprueba la del suyo.
  - **Una credencial sin comprobar** (`unknown`) tampoco vale: antes, `mcc doctor --online --execute`.
  - **Encender se anota antes de hacerlo:** si se corta a medias, sigue apagada. Apagar, al revés: apaga, luego anota.
  - **Pendiente:** apagar puede esperar hasta 10 segundos a que otra orden suelte la cuenta y salir con `WRITE_LOCKED`.
    Se repite, o se crea `PAUSE` en el almacén.

## Resultados de spikes

Cada spike añade aquí su fecha, lo que se probó, el resultado y la decisión que sale de él.

### SP-13 — Montaje de la nube (2026-12-23)

**Alcance:** medido desde **una sola máquina** de nube; no se pudo usar una segunda. La visibilidad y los añadidos
**entre máquinas no se han medido** y siguen pendientes.

**Método.** Un programa de usar y tirar (no se guarda en el repositorio; lo que sigue basta para repetirlo), en una
subcarpeta propia del montaje (`/mnt/project-files/_spike-sp13/`, borrada al terminar) y, como referencia, en una carpeta de `/tmp`.

- Sustitución: un proceso lee 1.000 veces un archivo de 256 KiB mientras otro lo reemplaza sin parar con
  `os.replace`, alternando dos contenidos. Una lectura es «a medias» si no coincide entera con ninguno.
- Visibilidad: 50 veces, un proceso reemplaza un archivo y otro lo abre en bucle (con 1 ms entre intentos) hasta
  ver el contenido nuevo. El tiempo cuenta desde que empieza la escritura.
- Añadidos: dos procesos a la vez escriben 200 líneas cada uno, abriendo y cerrando el archivo en cada línea; a un
  archivo común y a uno por proceso. Se cuenta al terminar y 30 s después.

**Entorno.** Montaje `fuse.rclone` (`rw,nosuid,nodev,relatime,user_id=0,group_id=0,allow_other,max_read=1048576`),
servido por `rclone-filestore multimount --config /dev/shm/rclone-boot/config.json`. Ni `mount` ni `ps` muestran
los ajustes de caché (VFS, caché de carpetas, subida diferida); el archivo de configuración no se abrió.

| Sustitución atómica (1.000 lecturas) | Montaje | `/tmp` |
|---|---|---|
| Completas | 1.000 | 1.000 |
| A medias | 0 | 0 |
| Vacías | 0 | 0 |
| Fallidas | 0 | 0 |
| Reemplazos durante las lecturas | 690 | 441 |
| Cambios de contenido vistos por el lector | 689 | 316 |

| Visibilidad, misma máquina (50 repeticiones) | Montaje: mediana / máximo | `/tmp`: mediana / máximo |
|---|---|---|
| Hasta verlo desde otro proceso | 3,48 ms / 8,56 ms | 2,96 ms / 3,50 ms |
| Duración de la escritura | 2,16 ms / 7,35 ms | 2,12 ms / 2,76 ms |
| **Entre dos máquinas** | **no medido** | — |

Los tiempos no incluyen el arranque del proceso que escribe.

| Añadidos (400 líneas, dos procesos) | Montaje: perdidas al terminar / a los 30 s | `/tmp` | Errores |
|---|---|---|---|
| Archivo común | 0 / 0 | 0 / 0 | 0 |
| Un archivo por proceso | 0 / 0 | 0 / 0 | 0 |
| **Desde dos máquinas** | **no medido** | — | — |

En el archivo común del montaje las líneas de ambos procesos quedaron intercaladas (370 tramos), así que hubo
concurrencia real.

**Consecuencia para AD-7: sigue igual.** En una máquina, el temporal más `os.replace` no dejó ver ningún archivo a
medias. Que no se perdieran líneas en el archivo común **no** permite compartirlo entre máquinas: se mantiene un
archivo de eventos por máquina y ninguna regla depende de un bloqueo.

**Consecuencia para AD-14: sigue igual, con una espera provisional de 360 s** entre escribir el intento y releerlo.
No sale de una medida: es un margen provisional sobre los valores por defecto que documenta rclone para
`mount` (caché de carpetas de 5 min y subida diferida de 5 s), que **no se han comprobado** en este montaje. La
espera no da exclusión mutua. AD-13 solo compara el papel de la máquina, así que dos ejecuciones de nube a la vez
pasan las dos: ese caso descansa en la relectura y en la consulta a la red antes de `commit`, y **sigue sin medir**.
Con como mucho una publicación por orden, 6 minutos son asumibles.

**Pendiente (con dos sesiones de nube):**

- Mediana y máximo del tiempo que tarda la segunda máquina en ver un cambio, en 50 repeticiones.
- Líneas perdidas al añadir desde dos máquinas, a un archivo común y a uno por máquina.
- Si la relectura en la máquina que escribió llega a mostrar un cambio ajeno o devuelve su copia en caché.
- Qué ve un lector de la segunda máquina durante un `os.replace`.

Con esas cifras se ajusta la espera de AD-14.

- 2026-12-24 — Historia 3.3, contexto de un proyecto (pendiente de que el arquitecto confirme lo añadido a
  contracts-outline.md):
  - `estimates` es un recuento, no las líneas: de una ficha ajena no sale nada de su texto.
  - Un aprendizaje ajeno cuyo archivo, nombre, resumen, nicho o red nombre una cuenta de cualquier otro proyecto (el `handle`, el
    identificador o este sin la red, sin mirar acentos ni separadores, y tras deshacer la codificación `%xx` y las
    entidades HTML) no sale; el aviso `LEARNING_WITHHELD` solo dice
    cuántos. En la duda se deja fuera: un nombre de cuenta que sea una palabra corriente retiene de más. No se buscan
    cuentas ya desasociadas, ni letras de otros alfabetos que se parezcan (homóglifos): queda fuera de alcance.
  - Si no se pueden leer el manifiesto o las cuentas de un proyecto ajeno, no sale ningún aprendizaje ajeno, tampoco
    los de otros proyectos: podrían nombrar una de sus cuentas (`PROJECT_UNREADABLE`, que da la posición de la carpeta si
    su nombre no es un identificador). Una cuenta propia ilegible o que falta es un error, como el `project.yaml`: sin ella no se
    sabe qué redes valen.
  - Pausar o archivar no cambia el contexto, ni el propio ni el que aportan otros proyectos: solo se lee.
  - Nicho y red se comparan tal cual están escritos. Una ficha de red general es de una red si su identificador es la
    red o empieza por ella y un guion (`instagram-reels`).
  - Cada respuesta tiene tope (`--limit`, 200 por omisión y 500 como mucho) y sigue con `--cursor`, como `video list`.
    Los generales y los propios van primero. Los avisos `CARD_INVALID` no se paginan.
  - El texto de una ficha es dato: solo va en `items[]`. Los avisos de `context` no dan el motivo de una ficha no válida,
    porque puede repetir un campo de su cabecera, ni un nombre de archivo que no esté en kebab-case.
  - «Almacén de solo lectura» se prueba con todo lo de dentro sin permiso de escritura; la raíz sigue siendo
    escribible, porque E02-REQ-04 rechaza un almacén que no lo sea.

- 2026-12-24 — Historia 3.4, comparar vídeos (paso 1; lo añadido a contracts-outline.md está pendiente de que el
  arquitecto lo confirme). El paso 2 es la entrada siguiente.
  - Mediana como `statistics.median`: el valor central o la media de los dos centrales, sin redondear; solo el texto
    de `--human` usa `:g`, como `cerebro.py`. A igual distancia del día 7 vale la primera línea (por cuenta y orden);
    a igual mediana, primero la opción del primer vídeo por carpeta.
  - `result` es `insuficiente` si hay menos de dos opciones o alguna tiene menos de 5 vídeos.
  - La red sale de la cuenta del archivo de mediciones o de una publicación; sin ninguna, un vídeo importado es de
    Instagram (la importación no admite otra) y cualquier otro queda como `no_network`.
  - Un proyecto sin nicho no compara ningún vídeo: no se supone que sean del mismo, y sale `incomplete: true`.
  - `--platform` solo deja fuera sin avisar un vídeo cuyas mediciones y publicaciones son todas de otras redes. Una
    cuenta ilegible sale como `unknown_account` (también la de una publicación) y un vídeo sin red como
    `no_network`; con filtro, ambos ponen `incomplete: true`. Un archivo donde va `metrics/` o `publications/` es un
    fallo de lectura.
  - A diferencia de `cerebro.py`, una cifra negativa, no finita, mayor que 10^12 o que no es un número, y una medición
    sin fuente o fecha, quedan fuera con su motivo.
  - El puerto de lectura es `mcc.workspace.api.project_videos`.
- 2026-12-24 — Historia 3.4, importar las mediciones antiguas (paso 2; lo añadido a contracts-outline.md está
  pendiente de que el arquitecto lo confirme):
  - Sin fecha no hay línea (INV-9): una medición sin `dia`, de una ficha sin `publicado` o fechada en el futuro queda
    fuera con su motivo y entra en una importación posterior si la ficha se corrige. E03-REQ-07.5 (`null` con motivo)
    vale para las cifras, `window_day` y `publication_id`.
  - Entre las de una ficha y un `dia`, primero se emparejan las líneas idénticas, estén donde estén; solo las
    restantes se emparejan por orden y salen en `source_changed` (se conserva la guardada, también si lo que cambia es
    la fecha de publicación). Las que sobran en el origen se añaden; las que sobran en el almacén, en
    `removed_at_source`.
  - La antigua no se añade solo si otra fuente (`mcc`, E05) tiene ese día todas las cifras que trae (y alguna): sale en
    `measured_by_mcc` con su aviso. Si le falta alguna, se añade detrás. `brain compare` toma, a igual distancia del
    día 7, la primera línea que tiene la métrica: la de `mcc` si la tiene, y si no, la antigua.
  - Las fichas sin nicho quedan fuera (`no_niche`): no se supone que sean del nicho del proyecto.

- 2026-12-24 — Historia 3.5, grados de un aprendizaje (lo añadido a contracts-outline.md está pendiente de que el
  arquitecto lo confirme):
  - Las cifras las calcula `mcc` con `brain compare` sobre los vídeos del proyecto, de la red del aprendizaje y del
    `--length-class` pedido. De la comparación solo cuentan las dos opciones: una tercera con pocos vídeos no impide
    el cambio; que falte vídeo en una de las dos, sí.
  - Un grado vale solo si la última prueba lo recoge, es del mismo proyecto, red y nicho que dice la ficha y sus
    cifras siguen llegando al umbral. Si no, es `hipotesis` en `context`, `index`, `brain new` y `grade`.
  - `probado` exige 10 vídeos por opción en total y 5 que no estén en la prueba del `indicio`, con ventaja en el total y
    en esos nuevos. No se mira la fecha del vídeo: «nuevo» es que no estaba en la prueba.
  - Desde `indicio` o `probado`, tanto `probado` como `descartado` comparan lo mismo que la última prueba; para
    comparar otra cosa hay que volver antes a `hipotesis`.
  - Repetir el grado que ya tiene, con la misma comparación, no cambia nada, aunque haya vídeos nuevos.
  - Un aprendizaje sin red no se puede graduar con datos, ni uno de un nicho distinto del del proyecto.
  - `--to hipotesis` sobre un grado escrito a mano lo corrige y deja su prueba.
  - Un proyecto en pausa admite cambios de grado; uno archivado, no.
  - Al escribir, la cabecera se vuelve a generar: se pierden sus comentarios. `updated` no cambia.
  - Límite conocido: quien escriba a mano el estado y una prueba coherente a la vez no se detecta.
  - Qué se comprueba al leer un grado (`context`, `index`, `brain new` y `grade`): que la última prueba y las que la
    preceden hasta `hipotesis` estén completas (`field`, `metric`, `length_class`, opciones, medianas y vídeos), que
    las dos opciones sean distintas y ninguna `(sin anotar)`, que no compartan vídeos, que `new` sea parte del total y
    no esté en la prueba del `indicio`, que cada `from`→`to` sea posible y encadene, que sus cifras lleguen al umbral y
    que cada vídeo de esas pruebas siga en el proyecto (`evidence_video_missing` en el aviso). Un `video.json` ilegible
    cuenta como ausente.
  - Qué **no** se comprueba: no se recalculan medianas ni se mira si el vídeo tiene esa opción, esa red o esa medición.
    No se detectan una prueba coherente inventada a mano ni medianas que han quedado viejas. Una comprobación completa
    (algo como `mcc brain grade --recheck`) es un posible seguimiento, sin construir.
  - `grade` sobre un grado cuya prueba está incompleta o es imposible sale con `CARD_INVALID` y el campo
    (`evidence.<n>.<campo>`); solo admite `--to hipotesis`.
  - El umbral de 1,5 se compara en decimal, tal como se escriben las medianas: 3,3 frente a 2,2 llega.
  - Una afirmación descartada no vuelve del revés en el mismo aprendizaje (`swapped_claim`).
  - Pregunta abierta para el arquitecto: la cabecera y la plantilla no declaran qué opciones afirma un aprendizaje, así
    que `--better` y `--than` no se pueden contrastar con ellas. ¿Deben declararse al crear la ficha?

- 2026-12-24 — Historia 4.3, pasos 1 y 2: la puerta de gasto (credenciales y voz van en una segunda PR).
  - `mcc.workspace.api.project_turn(project, "spend", writes)` toma el turno del proyecto (el mismo que
    `project.yaml`), lee los topes y el estado y añade líneas a `spend/<yyyymm>-<host_id>.jsonl`.
  - Fachada de `mcc.integrations`: `estimate_credits`, `reserve_budget`, `use_grant` (la llama el adaptador de pago
    justo antes de enviar), `settle_grant` (con `None` si la respuesta no trae coste o se pierde) y `release_grant`.
    La concesión vive solo en el proceso, no se cambia ni se copia y exige la misma cantidad.
  - Ante la duda, no se gasta. Una línea cortada se tolera en `budget status` (avisa y deja 0 disponible), pero
    deniega cualquier concesión (INV-5.7). Las líneas nunca se reescriben: la arregla una persona.
  - Tras escribir la reserva se releen todos los libros y se retira si ya no cabe. Así, dos máquinas que ven sus
    archivos no pasan del tope a la vez (pueden rechazar las dos).
  - **Límite conocido, pendiente de que Miguel lo acepte:** mientras dos máquinas no sincronicen (SP-13), cada una
    dispone del tope entero; con tope 1.000, dos copias sin sincronizar gastaron 2.000. La cota es un tope completo por
    máquina, no una operación de más (sustituye a lo que dicen las notas de la historia). No se deja margen
    reservado. Posible trabajo futuro: una cuota del tope por máquina.
  - Una aprobación puntual vale aunque no haya tope (AD-11), pero no con pausa, archivo, `PAUSE` ni un libro en duda.
    Vale para el mismo `subject_id`, hasta la cantidad del presupuesto; si el gasto cabe en el tope, no se consume.
    Si la reserva se libera, la aprobación sigue en pie. Cada presupuesto se aprueba una sola vez.
  - Un `request_id` con una reserva no liberada no se vuelve a reservar.
  - La concesión se ata a su reserva: cada paso relee la línea de esta máquina y la compara. El uso único lo da la
    línea `used` del libro (`kind` nuevo), no el objeto. Sin ella no se ha podido enviar nada, y por eso la puerta
    libera sola la reserva al usar la concesión con pausa, otro día de Madrid o la aprobación caducada (y, al
    reservar, si la relectura la rechaza). Son las únicas liberaciones automáticas.
  - Un presupuesto sin aprobar caduca a las 24 horas (ni la historia ni la arquitectura fijaban plazo).
  - Si liquidar o liberar falla, la pista dice que la llamada puede haber salido y que no se repita.
  - Un coste real mayor que lo reservado se anota entero, cuenta contra los topes y avisa (`SPEND_OVERRUN`). Una
    cifra sin sentido o por encima del máximo admitido sigue contando como lo reservado (`assumed`).
  - `budget approve` se fía de `--source` y de `--actor`: un agente puede aprobarse a sí mismo y queda escrito como
    `authorized_by: owner`. Es la misma salvedad que `--by owner` en `video approve`: el control real tiene que venir
    de donde se da la orden (E10/E05).
  - El libro es un archivo local de la máquina del propietario. Borrar a mano una reserva junto con su uso y su cierre
    no se detecta. Borrar solo la línea `used` no deja repetir la llamada en el mismo proceso (lo recuerda en
    memoria), pero sí en otro: ahí solo manda el libro. Una línea `used` fechada después del `released` de su reserva
    es un libro incoherente y no se concede nada. Una línea válida inventada de gasto solo puede negar; una inventada
    de `released`, `settled` menor o `approved` sí daría más margen: nada autentica las líneas.
  - `project_turn` añade líneas sin mirar su esquema: un test de arquitectura deja que solo lo use el libro de gasto, y
    añadir una vez terminado el turno lanza un error.
  - El estimado cuenta unidades UTF-16 (un emoji vale 2). SP-14 (PR 36) midió el 2026-12-24 0,44 créditos por
    carácter (cabecera `character-cost`, sin cobrar el texto vecino en una comparación), así que estimar 1 carácter
    como 1 crédito es por exceso.
  - Códigos que la historia no listaba: `SPENDING_BLOCKED` y `GRANT_REJECTED` (6). `mcc.workspace.api.ProjectChange`
    admite `source`.
- 2026-12-24 — Historia 4.3, pasos 3 y 4: credenciales y voz (lo añadido a contracts-outline.md está pendiente de que
  el arquitecto lo confirme):
  - `mcc.integrations.api.resolve_credential(ref)` devuelve `Secret` o `ProxyInjected`, en el orden de AD-10:
    `MCC_SECRET_<REF>`, llavero (servicio `mcc`, cuenta `<REF>`) y modo proxy. Una variable vacía no cuenta. Los
    espacios de los extremos se quitan; un valor que una cabecera no admite es `CREDENTIAL_MISSING` sin repetirlo.
    `keyring` es opcional: sin librería, sin llavero o con él bloqueado, es como si no hubiera entrada.
  - `Secret` no se muestra, copia ni serializa. En modo proxy el resultado lleva el aviso `CREDENTIAL_PROXY`.
  - `mcc.voice.api.speak` hace, por este orden: validar, resolver la credencial, estimar, reservar, `use` justo antes
    de enviar, llamar una vez y cerrar. No hay orden de la CLI ni `--dry-run`, y no escribe audio: llegan con la
    historia 4, que guarda `Speech.audio` y `Speech.body` (la respuesta entera).
  - Se libera la reserva solo si el proveedor no recibió la petición (fallo al conectar, al resolver el nombre, en el
    túnel del proxy o esperando conexión) o la rechazó: 400, 401, 402, 403, 404, 413, 422 y 429. Si aun así trae
    `character-cost` mayor que cero, se liquida con él.
  - Todo lo demás cuenta lo reservado (`assumed`) y no se repite solo: otros códigos (también 3xx, que no se siguen,
    408, 409 y 5xx), cortes y tiempos agotados tras conectar, respuestas enormes o que no son una voz. Si en un fallo
    llega un `character-cost` válido mayor que lo reservado, se liquida con él y se avisa del exceso en el error
    (`SPEND_OVERRUN`). Si algo queda contado, `retryable` es `false`, porque un agente que repitiera con otro
    `request_id` pagaría dos veces; solo es `true` al no poder conectar y con un 429 sin coste.
  - **Pendiente de que el arquitecto lo confirme:** E04-REQ-12.2 (historia 4) pide `retryable` `true` para un 503 y un
    tiempo agotado. No se cumple así: ambos quedan contados. Hay que ajustar ese criterio antes de la historia 4.
  - Sin `character-cost` válida, el audio se entrega y cuenta lo reservado. Si no se puede cerrar la reserva, el audio
    también se entrega, con `SPEND_NOT_SETTLED`, y la reserva sigue contando.
  - De un rechazo solo se repite `detail.status` si es un código conocido; el mensaje y las cabeceras del proveedor
    no. Un 401 o 403 con `quota_exceeded` o `missing_permissions` lo dice en el mensaje en vez de dar la credencial por
    mala; el código de error sigue siendo `AUTH_REJECTED` y la reserva se libera igual.
  - El destino es fijo (`https://api.elevenlabs.io`), la voz solo admite letras, números, `_` y `-`, y el texto
    admite hasta 10.000 caracteres. Tiempos: 10 s para conectar, 120 s sin datos, 30 s para enviar y 300 s en total (conexión, cabeceras y
    cuerpo; al vencer se cierra el *socket*);
    respuesta de hasta 32 MiB.
  - La prueba de «Test de CLI» de INV-2 e INV-5 usa una orden de prueba montada sobre `mcc`, porque `mcc voice take`
    es de la historia 4.
  - Dependencias nuevas: httpx 0.29.0 (BSD-3-Clause) y keyring 25.7.0 (MIT).


- 2026-12-24 — Historia 4.4, pasos 1 a 3: guion, caché y tiempos (`mcc.media` y `mcc voice take` van en una segunda PR;
  lo añadido a contracts-outline.md está pendiente de que el arquitecto lo confirme):
  - La PO resuelve lo pendiente de E04-REQ-12.2: `retryable` es `false` para 401, 503 y tiempo agotado, porque lo que
    pudo cobrarse no se reintenta. La historia queda corregida.
  - La caché es **común a los proyectos** (`shared/voice-cache/`, AD-16 y AD-29): un proyecto reutiliza lo que pagó
    otro y ninguno escribe en la carpeta de otro. Guarda la respuesta entera; como no guarda la petición, lo que se
    comprueba al leer es que las letras de `alignment` sean el texto. Una entrada no se sustituye nunca.
  - Comprobación de claves y de forma (2026-12-24, solo lectura): las entradas de los guiones 10, 11, 12, 20, 21 y 22
    están en `cache-voz/` (una toma cada uno) y se leen con las reglas de la caché. Los identificadores están en la
    ficha `cerebro/herramientas/voz.md`: Tony `851ejYcv2BoNPjrkw93G` y Fernando `dlGxemPxFMTY7iXagmOj`.
  - **E04-REQ-02.6 comprobado** (2026-12-24): en esos seis guiones, 74 frases, `voz_eleven` y `mcc` dan los mismos
    inicios, finales, desplazamientos de palabra, textos, párrafos y duración (0 diferencias), decodificando el audio
    con ffmpeg. La comparación fue un programa de usar y tirar, sin contenido en git; en el repositorio queda un test
    de caracterización con datos inventados. Queda que el paso 4 (`mcc.media`) entregue las muestras decodificadas de
    cada toma. Todos los guiones comparados usan toma única: varias tomas solo se comparan con datos inventados.
  - Sin enlaces duros, la entrada se pone con un `flock` sobre la carpeta y un renombrado. En un sistema de archivos
    sin ninguna de las dos cosas la orden fallaría al guardar.
  - `aspect` es `9:16` o `16:9`, como en `video.json`, y no `1080x1920`. La voz se nombra en `voice_ref` por su nombre.

- 2026-12-24 — Historia 4.4, pasos 4 y 5: `mcc.media` y `mcc voice take` (lo añadido a contracts-outline.md está
  pendiente de que el arquitecto lo confirme):
  - Orden con `--execute`: guion, ffmpeg presente, todas las voces guardadas leídas y decodificadas, caché y `voice/`
    con escritura, y después, por cada texto que falta: turno, mirar otra vez la caché, estimar, reservar, `use`,
    llamar, **guardar en la caché**, cerrar el coste. Se guarda antes de cerrar («lo recibido se guarda antes de
    hacer nada más»); el coste se cierra aunque guardar falle. El audio y los tiempos se escriben al final.
  - `request_id` de cada reserva: el de la orden más la clave del texto. Así una repetición puede pedir de nuevo lo
    que falló, como pide E04-REQ-12.1, aunque lo anterior siga contado; `retryable` `false` dice que no se repita solo.
  - Los turnos son `flock` en `MCC_STATE_DIR`: uno por vídeo (espera 900 s) y uno por entrada de la caché (360 s).
    Solo valen en una máquina.
  - Si la voz pagada no se puede guardar en la caché (disco lleno, enlace), el error lo dice, `spent_credits` la
    cuenta y `retryable` es `false`. Como último recurso la respuesta se escribe en
    `videos/<v>/voice/unstored-<request_id>-<entrada>` (`details.recovery_path`); puesta a mano con el nombre de su
    entrada no se vuelve a pagar. Si tampoco se puede, se pierde y repetirla la vuelve a pagar. La copia no se borra
    ni se usa sola.
  - Antes de pagar, `voice take --execute` y `mcc doctor` miden y limitan una señal de prueba con la cadena exacta.
  - Un audio decodificado más corto que el último tiempo de sus letras es `VOICE_CACHE_INVALID`.
  - Cada párrafo va con `previous_text` y `next_text`, como en `voz.py`; no entran en la clave.
  - ffmpeg solo lee su entrada estándar (`-protocol_whitelist pipe`), el MP3 se fuerza (`-f mp3`), corre sin
    *shell*, con 300 s de límite, entorno mínimo y hasta 30 minutos de audio. Mismos bytes solo con la misma versión
    de ffmpeg y el mismo tipo de procesador.
  - Si la voz es silencio no se inventa ganancia (`voz.py` le sumaría unos 56 dB).
  - **Comprobado** (2026-12-24, sobre una copia en `/tmp` de la caché, sin proveedor): en los guiones 10, 11, 12, 20,
    21 y 22 todo sale de la caché, 0 créditos, y `timings.json` y el WAV son iguales a los de `voz.py`, byte a byte.
  - **Decisión abierta (Miguel o el arquitecto):** con el algoritmo actual el pico real medido va de **-1,3 a
    -0,8 dBTP** en los seis guiones heredados y es de **0,0 dBTP** en un guion sintético de tres párrafos, frente a los
    **-1,5 dBTP** de la arquitectura; el volumen queda entre -14,3 y -14,0 LUFS. El limitador actúa sobre el pico de
    muestra. El mapa de migración dice «Mismo algoritmo» (AD-28) y la historia del render final falla por encima de
    -1,0 dBTP, así que ese render puede fallar con esta voz. El algoritmo no se cambia en esta PR.
  - CI: el trabajo `python` instala ffmpeg (aprobado por Miguel para esta historia). `macos-weekly.yml` no instala
    ffmpeg: la ejecución semanal en macOS **fallará en los tests de audio** hasta que Miguel apruebe añadirlo (ruta
    protegida, no se toca aquí).

### SP-14 — ElevenLabs con httpx a través del proxy de la nube (2026-12-24)

**Alcance:** una sesión de nube del entorno que inyecta la clave; dos llamadas de pago con la voz Fernando Martínez
(`dlGxemPxFMTY7iXagmOj`), modelo `eleven_multilingual_v2`, a las 13:42:19 y 13:42:45 UTC, sin reintentos.

**Método.** Un programa de usar y tirar fuera del repositorio, con httpx 0.29.0 en un entorno aparte (el proyecto aún
no lo declara) y Python 3.13. Ningún programa leyó ni envió la clave. `POST
/v1/text-to-speech/{voz}/with-timestamps?output_format=mp3_44100_128`, con `stability` 0,6, `style` 0 y `speed` 1,05
(los ajustes de Fernando en la ficha `cerebro/herramientas/voz.md`; `similarity_boost` no se envió). La segunda llamada
repite la frase de 78 caracteres con otra semilla y con `previous_text` (18) y `next_text` (17).

**Resultado: funciona sin cabecera de autenticación.** httpx solo envió `accept`, `accept-encoding`, `connection`,
`content-length`, `content-type`, `host` y `user-agent`.

| Medida (cabeceras y cuerpo de las respuestas) | Llamada 1 | Llamada 2 |
|---|---|---|
| Código | 200 (HTTP/1.1) | 200 (HTTP/1.1) |
| Tiempo hasta la respuesta completa | 0,65 s | 0,96 s |
| Duración del audio (último tiempo de `alignment`) | 4,365 s | 4,319 s |
| MP3 decodificado | 71.096 bytes | 70.260 bytes |

Forma del JSON, igual en las dos:

- `audio_base64` (cadena): el MP3.
- `alignment` (objeto): `characters`, `character_start_times_seconds` y `character_end_times_seconds`, tres listas de
  78 elementos; las letras unidas son el texto enviado.
- `normalized_alignment` (objeto): las mismas tres listas, de 80 elementos (añade un espacio al principio y otro al
  final). Para subtítulos se usa `alignment`.
- `quality_check`: `null`.

Cabeceras de la respuesta (solo nombres): `access-control-allow-headers`, `access-control-allow-methods`,
`access-control-allow-origin`, `access-control-expose-headers`, `access-control-max-age`, `alt-svc`, `character-cost`,
`connection`, `content-length`, `content-type`, `current-concurrent-requests`, `date`, `history-item-id`,
`maximum-concurrent-requests`, `request-id`, `server`, `strict-transport-security`, `tts-latency-ms`, `vary`, `via`,
`workspace-concurrent-requests`, `x-region`, `x-trace-id`.

**Coste.**

| Medida | Texto | Texto vecino | `character-cost` | Créditos por carácter del texto | Fuente |
|---|---|---|---|---|---|
| Llamada 1 | 78 | 0 | 34 | 0,44 | cabecera, 2026-12-24 |
| Llamada 2 | 78 | 35 | 34 | 0,44 | cabecera, 2026-12-24 |
| Medida anterior | 118 | 0 | 52 | 0,44 | `voz.md`, probado el 2026-12-22 (cabecera) |

El **texto vecino no se cobró**: con 35 caracteres más, el coste fue el mismo (de cobrarse al mismo precio habrían sido
unos 49). Es una sola comparación.

**No se pudo medir por una segunda vía.** La clave que inyecta el proxy no tiene permiso para leer el consumo:
`GET /v1/user/subscription` respondió 401 `missing_permissions` antes y después de cada llamada, y lo mismo los ajustes
de voz (`voices_read`), `/v1/models` (`models_read`) y `/v1/history` (`speech_history_read`). Las cifras salen solo de
`character-cost`; no se han contrastado con el saldo de la cuenta.

**Proxy y certificados: no hace falta configurar nada en el código.** `httpx.Client()` con sus valores por omisión
(`trust_env=True`, `verify=True`) toma `HTTPS_PROXY` y `SSL_CERT_FILE`, que la nube ya define. httpx no mira
`REQUESTS_CA_BUNDLE`. El adaptador no debe pasar `trust_env=False` ni un `verify` propio. Comprobado sin gastar, contra
`GET /v1/user/subscription`:

| Caso | Resultado |
|---|---|
| Entorno tal cual | llega a ElevenLabs (401 por permisos) |
| Sin `SSL_CERT_FILE` ni `SSL_CERT_DIR` | `httpx.ConnectError`: `CERTIFICATE_VERIFY_FAILED` (usa `certifi`, que no tiene la CA del proxy) |
| `HTTPS_PROXY` a un puerto local cerrado (red cortada) | `httpx.ConnectError`: `Connection refused` |

Los dos fallos ocurren antes de enviar la petición, así que no gastan. No se probó un corte a mitad de respuesta ni la
salida sin proxy.

**Gasto y tope (2026-12-24).**

| Concepto | Créditos | Fuente |
|---|---|---|
| Tope vigente de `gravedad-opcional` | 1.000 al día, 15.000 al mes | `spending_limit` de `mcc.workspace.api`, sin denegación |
| Ya gastado hoy antes de la prueba | 600 | `diario/RUTINA.md` |
| Peor caso previsto (1 crédito por carácter, vecino incluido) | 191 (límite de la historia: 200) | plan del programa |
| Gastado por la prueba | 68 (34 + 34) | `character-cost` |
| Total del día | 668 | suma |

Los 68 créditos **no están en ningún libro de gasto**: quedan escritos aquí. El gasto previo es el apuntado a mano en
`RUTINA.md`, que no se pudo contrastar con la cuenta.

**Consecuencia para AD-10: se mantiene.** HTTP directo con httpx, sin SDK y sin cabecera en modo proxy. Aviso para las
historias de voz: la clave solo permitió la síntesis entre lo probado, y un 401 `missing_permissions` en una lectura no
significa que la clave no sirva. No se puede contar con leer voces, modelos, historial ni consumo: los ajustes de voz
tienen que estar en el proyecto.

**Consecuencia para AD-11 y estimación para la historia 3: 1 carácter = 1 crédito es segura, por exceso** (unas 2,3
veces lo cobrado), contando solo el texto y no el vecino. La reserva usa esa cifra y se liquida con `character-cost`;
si falta la cabecera o se pierde la respuesta, se queda la reserva. No conviene bajar la estimación a 0,44: solo se ha
medido esta voz y este modelo en esta cuenta.

### SP-4 — Determinismo de HyperFrames (2026-12-24)

**Completado el 2026-12-25 con el PC habitual de Miguel** (Fedora, no el Mac). Vale para el contenedor de la nube y
para ese PC, cada uno por separado.

**Método.** Una composición inventada de 2 s (60 fotogramas): degradados que giran, texto con desenfoque, ruido en un
`canvas` con la semilla calculada a partir del número de fotograma y un tono de 440 Hz generado con ffmpeg. GSAP se
carga del paquete instalado, no de una CDN. Con `DO_NOT_TRACK=1` y `HYPERFRAMES_NO_TELEMETRY=1`, dos renders por cada
número de procesos:

```
hyperframes render <carpeta> -o <salida>.mp4 -f 30 -q delivery -w <4 o 1>
ffmpeg -i <salida>.mp4 -map 0:v:0 -f framemd5 <video>.md5    # y -map 0:a:0 para el audio
```

Se comparan las huellas línea a línea y, en `yuv420p`, la diferencia máxima por píxel. Cada render confirmó sus
procesos en el registro. El navegador se indica con `HYPERFRAMES_BROWSER_PATH`. El programa no entra en el
repositorio: está, con la carpeta para el Mac, en `mcc-spikes/sp4-hyperframes/` de los archivos del proyecto.

**Versiones (contenedor).** Linux x86_64, 4 CPU; Node 22.24.0; hyperframes 0.10.59 (pide Node ≥ 22.19.0); gsap 3.15.0;
ffmpeg 6.1.1; Chrome for Testing 159.0.8154.112, preinstalado, dibujando por software. Salida H.264 1080x1920 a 30 fps
con audio AAC.

El navegador se probó de dos formas, porque cambian el modo de captura: `chrome-headless-shell` (modo `beginframe`) y
el Chrome completo de `/opt/pw-browsers/chromium` (modo `screenshot`, porque `beginframe` falla en él).

| Máquina y captura | Comparación (dos renders) | Fotogramas distintos | Dif. máxima por píxel (0-255) | Bloques de audio distintos |
|---|---|---|---|---|
| Contenedor, `beginframe` | 4 procesos contra 4 | 0 de 60 | 0 | 0 de 94 |
| Contenedor, `beginframe` | 1 proceso contra 1 | 0 de 60 | 0 | 0 de 94 |
| Contenedor, `screenshot` | 4 procesos contra 4 | 0 de 60 | 0 | 0 de 94 |
| Contenedor, `screenshot` | 1 proceso contra 1 | 0 de 60 | 0 | 0 de 94 |
| PC de Miguel, `beginframe` | 4 procesos contra 4 | 0 de 60 | 0 | 0 de 94 |
| PC de Miguel, `beginframe` | 1 proceso contra 1 | 0 de 60 | 0 | 0 de 94 |

**Reparto del trabajo (1 contra 4 procesos).**

| Máquina y captura | Fotogramas distintos | Dif. máxima por píxel (0-255) | Bloques de audio distintos |
|---|---|---|---|
| Contenedor, `beginframe` | 0 de 60 | 0 | 0 de 94 |
| Contenedor, `screenshot` | 0 de 60 | 0 | 0 de 94 |
| PC de Miguel, `beginframe` (dos pares) | 0 de 60 | 0 | 0 de 94 |

Además, los MP4 salieron idénticos byte a byte (mismo `sha256`), también entre los dos modos de captura.

**PC de Miguel (2026-12-25T20:35Z, salida pegada por Miguel).** Fedora 44, Linux x86_64 7.2.11; Node 24.16.0;
hyperframes 0.10.59; gsap 3.15.0; Chrome for Testing 158.0.8127.107 (`chrome-headless-shell`); ffmpeg 8.1.4; captura
con la GPU. Salida H.264 1080x1920 a 30 fps con audio AAC. Cuatro renders (dos con 4 procesos y dos con 1): los cuatro
MP4 tienen el mismo comienzo de `sha256` (`b3492ac4a00dfce8`), y los 60 fotogramas de un render son distintos entre sí.

**Para el arquitecto:** HyperFrames es repetible en la máquina en la que Miguel trabaja habitualmente. El Mac solo hace
falta si alguna vez se renderiza allí; esa prueba queda como opcional. No se ha comparado si los bytes del PC coinciden
con los del contenedor de la nube.

**Aviso: `Math.random` sí depende del reparto.** Como control de que la comparación detecta diferencias, se repitió con
el ruido sacado de `Math.random()` (modo `beginframe`, una tanda). HyperFrames lo sustituye por un generador con
semilla, así que dos renders con los mismos procesos siguieron siendo iguales, pero **1 y 4 procesos dieron 49
fotogramas distintos de 60, con diferencia máxima 214**. Comparar dos renders iguales no detecta este caso.

**Consecuencia para NFR-4 y AD-18: se mantienen, con huellas exactas y sin margen.** Condiciones que
salen de la prueba, para las historias 6 y 8:

- Todo lo que cambia de un fotograma a otro se calcula a partir del tiempo, nunca de cuántas veces se ha llamado a un
  generador: nada de `Math.random` al dibujar.
- Conviene que `vNNN.json` guarde el número de procesos, el navegador y su versión, y el modo de captura.
- El tipo de letra es una entrada: para `sans-serif`, HyperFrames descargó Inter de Google Fonts y la guardó en
  `~/.cache/hyperframes`. La composición debe traer sus tipos de letra.

**No probado.** La igualdad entre máquinas (NFR-4 no la pide), WebGL, vídeo o imágenes como fuente, composiciones
largas y contenedores distintos (otra versión de Chrome puede dar otros fotogramas).

- 2026-12-24 — Historia 4.5: revisión de la voz y tope de tomas (lo añadido a contracts-outline.md está pendiente de que
  lo apruebe Miguel).
  - **El comparador es el de `revisar_voz.py`, sin cambiar márgenes ni umbrales** (AD-28). No compara palabras con
    tiempos: pide al reconocedor cortes del audio, como el actual. Con 1.500 casos sintéticos al azar, `mcc` y el
    script dan los mismos hallazgos y los mismos cortes. El volumen de las ventanas se calcula en doble precisión y
    no en 32 bits como `numpy`: solo cambiaría en un empate exacto. Única regla nueva: no oír nada no vale por una
    frase que tiene letras o números, aunque al normalizarlas no quede ninguna.
  - **Límites heredados (enmienda de la PO a E04-REQ-04, pendiente de que Miguel la vea):** E04-REQ-04 no se cumple
    como estaba escrito. El revisor mantiene las reglas y umbrales del sistema actual, que esta historia no puede
    cambiar (AD-28): marca las repeticiones y los añadidos dentro de una frase y las palabras lentas; las pausas en
    silencio y las repeticiones o añadidos al borde de una frase pueden pasar. Seguimiento en
    `bug-review-misses-edges.md`. Medición de una revisión independiente, **indicativa**: empalmes sintéticos sobre 19 frases limpias de 5 voces guardadas, con el modelo real.

    | Defecto introducido en una frase limpia | No marcado |
    |---|---|
    | 2 s de silencio en mitad de la frase | 15 de 19 |
    | Primera palabra repetida | 13 de 19 |
    | Última palabra repetida | 14 de 19 |
    | Palabra intermedia repetida | 4 de 19 |
    | Frase entera repetida | 0 de 19 (solo como `slow_word`) |

  - **Tres cambios de contrato respecto a la historia 4.4:**
    - `estimated_credits` es ahora el peor caso, con las tres tomas.
    - El audio válido puede ser `take-02.wav` o `take-03.wav`; `review` anota la toma y la semilla elegidas.
    - Hace falta el revisor aunque todo esté en la caché.
  - **Menor, sin cambiar:** las voces de las tres tomas se leen antes de pagar, así que una toma 3 dañada en la caché
    para un vídeo cuya toma 2 está limpia.
  - **Cifras en el guion:** el `tokens.txt` del modelo no tiene dígitos, así que una frase con cifras (o con una letra
    que no sabe escribir) no puede pasar nunca. Es una regla del guion: `script validate`, `voice take` (plan y
    `--execute`) y `voice review` salen con `SCRIPT_INVALID` sin gastar. Un guion anterior con cifras, también al
    importarlo, hay que escribirlo con letras. Los signos como `%` o `€` no se rechazan y pueden seguir sin pasar.
  - Si no se oye nada en ningún corte de una toma, es `REVIEW_UNAVAILABLE` (7) y no se compra otra.
  - `make check` y `make hooks` sincronizan con `--inexact`, para no quitar el extra `review` instalado.
  - Modelo `sherpa-onnx-nemo-fast-conformer-ctc-es-1424`, de las versiones de GitHub de `k2-fsa/sherpa-onnx`, con
    estas huellas SHA-256: archivo `33e5aeb6387684e6484b889e8f165ab86094c78a159d4719e2e48109ebc4fbc9`, `model.onnx`
    `f88f0212b461da87deee80e5e8525eaa540fd45dbc9eb0c34966581afd780147` y `tokens.txt`
    `6191b4853e3654f053c42f6fd184ca53b402987aefdd6ff6baa68034d803ee85`. Se comprueban al descargar y cada vez que se
    carga. Lo descarga `scripts/review_model.py`, llamado por `bootstrap.sh`; `mcc` no descarga nada.
  - Extra `review`: solo `sherpa-onnx`. No hace falta `numpy`.
  - Cada toma es la voz entera con otra semilla, como `toma_limpia.sh`: también se vuelven a pagar los párrafos que
    estaban bien. La estimación antes de `--execute` es el peor caso (tres tomas) y puede sobrar.
  - Todas las voces guardadas de las tres tomas se leen antes de pagar: una dañada para la orden.
  - `timings.json` y `review.json` se escriben con cada toma revisada, para que `voice/` cuadre en todo momento. Los
    `take-0n.wav` de un guion anterior no se borran: el que vale es el de `review.json`.
  - `doctor --profile studio` avisa (no falla) si falta el modelo.

- 2026-12-25 — Historia 5.3, entregas (a) y (b): el permiso y `publish draft`. **Pendiente de que el arquitecto y
  Miguel confirmen** los códigos `PUBLICATION_INVALID` (3), `PUBLICATION_NOT_FOUND` (4, sin uso hasta la entrega
  (c)), `ALREADY_PUBLISHED` y `DUPLICATE_CONTENT` (5), y los campos `imported` y `source` de la publicación.
  - `mcc.workspace.api.send_permission` devuelve todos los impedimentos; ante la duda, uno más. No escribe.
  - **Ante la duda gana lo que niega.** Lo que habilita (concesión, reanudación, aprobación) solo vence a lo que
    niega (retirada, pausa) si es posterior: dentro de una máquina (`host_id`), por el instante exacto; entre
    máquinas, o si no consta la máquina de alguno, por más de 5 minutos (`CLOCK_SKEW`). A igual instante gana lo que
    niega. La máquina de una aprobación o concesión es la del evento del historial con su mismo instante, y por eso
    `video approve`, `authorize` y `add-account` anotan en el evento la misma hora que en el manifiesto. Lo que
    habilita y está fechado en el futuro no cuenta mientras lo esté; lo que niega cuenta ya. Un `project.archived`
    no tiene vuelta. Una entrada del historial más de 5 minutos en el futuro invalida el permiso.
  - Consecuencias: una reanudación desde otra máquina en los 5 minutos siguientes a la pausa no vale (hay que pausar
    y reanudar pasado ese margen); una concesión distinta hecha desde otra máquina menos de 5 minutos antes deja
    la nueva como sustituida (hay que volver a conceder).
  - **Abierto, para Miguel:** un reloj equivocado en más de 5 minutos todavía puede hacer que una habilitación
    antigua parezca posterior a lo que niega; y una habilitación escrita con fecha futura empieza a valer cuando
    llega esa hora, si es más de 5 minutos posterior a lo que niega. No se corrigen relojes.
  - Se lee todo archivo de `events/`, también las copias en conflicto. Uno vacío, sin salto de línea final o con una
    línea que no sea un evento niega el permiso hasta que se arregle a mano.
  - Una concesión posterior y distinta que conste en el historial y no en `project.yaml` también niega.
  - Las autorizaciones no caducan: no hay campo para ello, y una entrada con un campo desconocido invalida el
    manifiesto.
  - Retirar anula la aprobación por vídeo anterior. Para que Miguel pueda volver a aprobar, `video approve --by owner`
    admite ahora un vídeo `approved` cuya aprobación esté anulada así; en lo demás no cambia. Anula la retirada de la
    cuenta de destino y la de la cuenta cuya autorización dio la aprobación.
  - `authorize --revoke` anota siempre `authorization.revoked`, aunque no haya nada vigente (`project.yaml` no
    cambia y `data.changed` es `true` porque se ha escrito el evento). Repetirlo anota otro. Si no se puede anotar
    y no había nada que cambiar en el manifiesto, falla (`CONTENT_ROOT_NOT_WRITABLE`).
  - **Abierto, para Miguel:** `video approve --by owner` escrito después de una retirada vuelve a habilitar el vídeo
    sin autorización nueva, como permite la historia.
  - «Calidad superada» es que `renders/vNNN.json` del render aprobado diga que es un final con perfil, con su
    identificador y su huella. No se vuelve a componer. Los vídeos
    importados y los de material real no tienen ese archivo y no pueden salir (`quality_not_passed`): los importados
    se quedan así (historia 5.10) y los de material real lo tendrán con su render final (E07-REQ-10.31).
  - `publish draft` exige un vídeo aprobado cuyo archivo sea el aprobado, y guarda `render_id` y `sha256`. Lo que
    solo impide enviar (pausa, cuenta apagada, calidad, autorización) no lo impide y sale en `data.blocks`.
    Redactar de nuevo sustituye texto y opciones. Admite texto vacío y por encima de los límites de Instagram, que se
    comprueban al programar; rechaza más de 10.000 caracteres, caracteres de control, de formato o de dirección y lo que parezca una credencial. El unificador U+200D solo dentro
    de una secuencia de emojis; el espacio de no separación se admite.
  - `draft` ya rechaza el archivo que salió o pudo salir por la misma cuenta en cualquier proyecto
    (`DUPLICATE_CONTENT`). La confirmación para otra cuenta llega con `schedule`. No ve las publicaciones antiguas
    sin importar ni las copias en conflicto de `publications/`.
  - La publicación se escribe solo si el archivo sigue como se leyó (o sigue sin existir). El publicador debe subir
    bytes verificados contra `sha256`, nunca reabrir la ruta sin comprobarlos.
  - Falta de `store.json` o archivo ilegible: impide el permiso.
  - Pendiente, sin construir: redactar de nuevo una publicación `failed` conserva los intentos antiguos con su
    `remote_handle` (lo decide la historia 5.4); una clave de credencial con caracteres homógrafos o de ancho
    completo pasa el detector; en una máquina recién sincronizada se admite un `events/` vacío; las banderas de
    subdivisión (secuencias de etiquetas) se rechazan en los textos.

- 2026-12-25 — Historia 5.3, entrega (c): reglas de Instagram, `schedule`, `unschedule` y `preflight`. Ninguna llama a
  una red.
  - Límites (arquitectura, «Publicación y medición»): 9:16 exacto, de 3 a 90 s, 100.000.000 bytes, pista de sonido,
    H.264 o HEVC, 2.200 caracteres, 30 etiquetas; el texto vacío también se rechaza (tabla de verificación de la
    historia). La duración se mide en el contenedor y en la imagen y ninguna puede salirse. Solo se mide un MP4/MOV;
    lo demás incumple `container`. Los caracteres son puntos de código; una etiqueta es `#` o `＃` seguido de letras,
    cifras o `_`, y las repetidas cuentan. El archivo se calcula su huella antes y después de medirlo.
  - **Sin cifra en la historia ni en la arquitectura, no se comprueba (pendiente de la PO):** límite de menciones,
    frecuencia de imagen, resolución mínima, sonido en silencio y `cover_at_s` más allá de la duración. Tampoco hay
    separación mínima ni choque de horas entre publicaciones: el límite diario (`max_per_day`) es de la cola (5.4).
  - **Decisión propia, pendiente de confirmar:** `--at` a más de 366 días se rechaza como fecha mal escrita. Se admite
    `Z` o `±HH:MM`, con segundos opcionales y sin decimales.
  - `schedule` para con todo impedimento salvo `store_paused`, `project_paused`, `account_disabled`,
    `credential_invalid`, `timezone_invalid` y `quality_not_passed`, que solo impiden enviar y salen en `data.blocks`.
    Las retiradas y la falta de autorización permanente salen con `AUTHORIZATION_REQUIRED` (6).
  - INV-7: tampoco se programa el archivo que ya está programado en la misma cuenta (AD-14). Se leen todos los `.json`
    de cada `publications/`, también las copias en conflicto; uno ilegible impide programar.
  - E05-REQ-05.7: cualquier publicación del mismo archivo en otra cuenta, también un borrador, pide `--source`.
    Repetir lo ya programado no lo vuelve a pedir; `preflight` de lo programado solo lo señala si la otra cuenta
    también se programó sin origen.
  - `unschedule` solo lleva `scheduled` a `draft` (sobre `draft` no hace nada), borra hora, copia de `experiment` y
    origen, y no pide permiso: retirar solo impide enviar.
  - `preflight` sale con 0 solo si nada lo impide. Si no, `ok: false` con `data` completo (`impediments`,
    `violations`) y el código del impedimento más grave; no hay código propio.
  - `preflight` solo da listo lo que está en `scheduled` (`not_scheduled`) y cuya hora no pasó hace más de
    `publishing.stale_after_h` de la cuenta, 20 h si no dice nada (`schedule_expired`, AD-15 y E05-REQ-09). No la
    retira: caducar es de la cola.
  - La forma 9:16 se juzga como se ve el vídeo: con la matriz de presentación (o la etiqueta `rotate`) y la forma del
    píxel. Un giro que no sea de cuartos o una forma ilegible incumple `aspect`.
  - `publication_id` repetido: solo es la propia publicación la que coincide además en proyecto, `video_id` y cuenta.
    Cualquier otra impide programar y enviar (`duplicate_identity`).
  - Las huellas se buscan en todo `videos/*/publications`, también sin `video.json`. Una carpeta así sin `video.json`
    legible impide redactar, programar y enviar, en cualquier proyecto (`video_manifest_missing`).
  - `schedule` vuelve a preguntar el permiso justo antes de escribir.
  - Las etiquetas con emoji (`#` seguido solo de emojis) no se cuentan. No está comprobado si Instagram las cuenta.
  - **Para la historia 5.4:** nada de esto usa un cerrojo entre máquinas. Justo antes de confirmar el envío, la cola
    tiene que volver a comprobar el estado, la hora, el permiso, la huella, los límites y los duplicados. Solo lee
    `<account_id>.json`, nunca las copias en conflicto.

- 2026-12-25 — Historia 5.7, importar la cola, lo publicado y la reserva. **Pendiente de que el arquitecto y Miguel
  confirmen** el formato supuesto, los campos `time_unknown` y `legacy_digest`, que `render_id` y `sha256` admitan
  `null`, lo añadido a `data` y el aviso `PUBLICATION_INCOMPLETE`.
  - **Formato antiguo supuesto** (probado solo con carpetas sintéticas): en `diario/cola.json`, `cuando` es una fecha y
    hora ISO en Europe/Madrid (se admite con desfase) y `texto` la ruta, relativa a la carpeta antigua, de un archivo
    de texto. En `publicacion/publicados-instagram.json`, `id` (solo cifras) es el de la publicación, `contenedor` el
    del envío y `fecha` el día, o el día y la hora, en que salió. En los dos, un `cuenta` distinto del usuario o del
    identificador de la cuenta, o un `red` distinta de `instagram`, marca la línea como ajena: no se importa.
  - El texto de la reserva se busca en `diario/<nombre>.txt` y después en `publicacion/textos/<nombre>.txt`. Esto
    cierra el pendiente de la historia 2.9 sobre la reserva.
  - **Nada se adivina.** Lo que falta queda vacío y sale en `reasons`. Dos `id` distintos para un vídeo dejan
    `post_id: null` (`conflicting_post_ids`); dos entradas de la cola que no coinciden, un borrador. Una línea del
    registro sin estado conocido cuenta como dudosa (`publishing`).
  - **Sin aprobar o sin autorización se queda en `draft`** (`not_approved`, `not_authorized`), igual que el archivo que
    ya salió o está programado (`duplicate_file`). Una entrada que se quita de la cola vuelve a `draft`.
  - **Pendiente sin su archivo** (E05-REQ-01.4): si el vídeo está en el almacén, la publicación entra en `draft` con
    `render_id` y `sha256` a `null` (`no_video_file` o `video_changed`). Fuera de una publicación importada ya enviada,
    solo ese borrador de la importación los admite; `schedule` y `preflight` lo rechazan y la importación no está lista.
    Si la entrada no tiene un vídeo en el almacén (sin ficha, o con una que no se puede leer o nombrar), no hay dónde
    escribirla: se nombra (`no_video_card` o `without_publication`) y `data.ready` es `false`.
  - INV-7.7: en la cuenta de origen, un envío anotado manda siempre. Para pasar por encima de `legacy.publication` la
    publicación ha de ser del archivo aprobado: en otra cuenta, con un envío; en la de origen, en `failed` y con un
    rechazo de un día posterior al publicado y posterior a la última anotación de la nota. `send_permission` sigue
    comprobando todo lo demás de la aprobación.
  - La orden sigue escribiendo salvo con `--dry-run`, como la historia 2.9.
  - **Abierto:** los recuentos de `--dry-run` sobre la carpeta real no se han sacado; hacen falta para la PR y para
    confirmar el formato. Los vídeos importados siguen sin control de calidad anotado (historia 5.3) y no
    pueden enviarse.
  - **Tras la revisión: cualquier duda sobre si algo ya salió impide enviarlo.** Las huellas del registro se comparan
    también con los renders del almacén; las publicaciones de lo enviado se escriben antes que la nota del vídeo; sin
    registro de publicados nada queda `scheduled` ni la importación está lista (lo que `mcc` cambió a mano se conserva);
    una publicación de origen que no se puede leer es el impedimento `publication_unreadable`.
  - **Decisión de la PO: un publicado sin huella ni archivo bloquea la cuenta hasta que Miguel confirme.** La
    importación no está lista y `schedule` y `preflight` responden `unidentified_publication`. Se resuelve recuperando
    el archivo o su `huella` y reimportando, o con `owner_confirmation` (referencia al mensaje de Miguel), escrito a
    mano en esa publicación. **Pendiente de que el arquitecto confirme el campo.** No cubre una línea del registro sin
    huella que tampoco encuentra su vídeo: esa solo deja la importación como no lista.
- 2026-12-25 — Historia 7.5, segunda parte: copia comprobada, `--reference` y `mcc media verify` (lo añadido a
  contracts-outline.md queda pendiente de que el arquitecto lo confirme):
  - Cada clip se copia a un temporal `.mcc-ingest.*` junto a su destino, se relee y compara, toma su nombre sin pisar
    (enlace duro o, sin ellos, renombrado con el turno de la carpeta) y solo entonces se apunta. Los capítulos de un
    clip entran todos o ninguno. Los temporales de una orden cortada se borran al repetirla.
  - Antes de copiar solo se lee entero el archivo cuyo tamaño coincide con uno registrado, con otro de la tanda o con
    lo que ya ocupa su destino: así se reconocen repetidos y copias sin apuntar sin leer dos veces lo demás.
  - Un nombre ocupado por otro contenido (o que un disco de Mac confundiría) pasa a `nombre~2.ext`, y `stored_as` lo
    dice. Un clip ya registrado en la misma tanda, con las mismas rutas, no es repetido; en cualquier otro caso sale
    en `skipped` como `duplicate`, con las condiciones de la entrada siguiente.
  - **Decisión de la PO (pendiente de que el arquitecto la confirme; REQ-01.7 admite la letra «repetido sin copiarlo»):
    el origen solo se puede dar por guardado con una copia comprobada ahora en el almacén.**
    - Un clip es `duplicate` solo si otro asset con sus huellas tiene una copia que se relee y coincide. Cada orden
      relee las copias de los clips que toca. Si solo está por referencia, una orden sin `--reference` lo copia y el
      asset pasa a `copied` (mismo `asset_id`, en su tanda). Si la copia falta o no coincide, avisa `COPY_MISSING` y
      la repone en ese asset, sin pisar nada (`~2` si el nombre sigue ocupado).
    - Con `--reference` no se copia: un original ya referenciado sigue saliendo como `duplicate` (REQ-01.7), y cuenta
      como sin copia.
    - `data.complete` y `data.without_copy` nombran cada archivo del origen sin copia comprobada, con el aviso
      `CLIPS_NOT_INGESTED`. Solo no son clips `audio_sidecar`, `hidden`, `low_res_copy`, `photo` y `thumbnail`;
      cualquier otro motivo, también uno nuevo, cuenta. `mcc` nunca dice que el origen se pueda borrar.
    - Un archivo de la biblioteca con más de un enlace duro, o que es el del origen, no vale como copia, no se adopta
      ni se le cambian los permisos (`DESTINATION_SHARED`).
    - Un capítulo que se lee en una orden posterior completa el asset de su tanda. En otra tanda entra como clip
      aparte.
    - La protección contra escritura que falló se reintenta, y se avisa, en cada orden.
  - Un clip `truncated` no se registra. Un fallo de un clip (también disco lleno) no para los demás: la orden sale con
    código 0 y el aviso `CLIPS_NOT_INGESTED`. `NOT_ENOUGH_SPACE` es solo la comprobación previa, con 5.000.000.000
    bytes libres de margen.
  - Cada orden que cambia el inventario anota `footage.ingested` en el historial de la máquina. El turno de ingesta es
    de la máquina y el proyecto.
  - La relectura pide al sistema que no use su caché (`posix_fadvise` o `F_NOCACHE`); no está garantizado que llegue
    al disco.
  - No comprobado en un Mac: `F_FULLFSYNC`, `F_NOCACHE` y los nombres que solo difieren en mayúsculas.

- 2026-12-25 — Historia 6.2, segunda PR: `mcc sync status`, rclone tras un puerto y `doctor --profile sync` (pendiente de que
  el arquitecto confirme lo añadido a contracts-outline.md):
  - **Pendiente: fijar rclone 1.76.1.** Falta `scripts/install_rclone.py` y su llamada desde `make check` y `bootstrap.sh`: las
    sumas SHA-256 de cada versión no se pueden obtener sin red y no se inventan. rclone se busca en el `PATH` y junto al
    intérprete (`.venv/bin`); `doctor` pide 1.76.1 o posterior.
  - **Pendiente: probar con un rclone real.** Los tests usan uno falso sobre carpetas. Sin comprobar contra 1.76.1: la clave
    `sha256` de `lsjson --hash`, la salida de `listremotes --long` y de `config file`, y el código 3 de una carpeta que no
    existe. Si la clave fuera otra, cada archivo se leería entero: lento, pero correcto.
  - rclone solo recibe `version`, `config file`, `listremotes`, `lsjson` y `cat`. Los archivos sin SHA-256 (E06-REQ-02.10) se
    leen con `cat` y se calcula su huella sin guardarlos en la carpeta de trabajo: `status` no escribe nada en ningún sitio.
  - Su entorno es una lista cerrada de variables: ni `MCC_*` ni otras `RCLONE_*` (un filtro heredado daría un listado
    incompleto). Sí `RCLONE_CONFIG` y `RCLONE_CONFIG_PASS`. Su salida de errores no se repite ni se registra.
  - El tipo `drive` se comprueba al usar el remoto, no en `set-sync`, que sigue sin necesitar rclone.
  - Una carpeta de la nube que no existe solo se toma por vacía si un listado de su carpeta madre lo confirma, y lleva el
    aviso `REMOTE_FOLDER_ABSENT`. Cualquier otro fallo es código 8 sin diferencias.
  - Un archivo que no se puede leer en local es `SYNC_FILE_UNREADABLE` (3) y uno que cambia mientras se lee,
    `REVISION_CONFLICT` (5): no se da ninguna diferencia.
  - Una carpeta excluida por su nombre o un enlace salen una vez y no se abren. Tuberías y dispositivos, `special_file`.
  - El contenido con clave se busca en local y en lo que se lee de la nube. **Para la historia 6.3:** `pull` debe buscarlo
    en cada texto bajado antes de ponerlo en el proyecto, porque un archivo que solo está en la nube se lista sin leerlo.
  - `COMMON_NOT_SYNCED` salta si alguna voz está en un solo lado; mirar esto lista también la caché de voz en cada consulta
    del proyecto. Una voz distinta en cada lado (`kept_both`) no salta.
  - Las diferencias y después lo excluido salen de `--limit` en `--limit` (200, hasta 1000); `--cursor` es la posición.
    `data.summary` cuenta siempre el total.
  - El puerto es `CloudBackend` (`check_type`, `list_files`, `read`): la comparación y la lectura local quedan fuera del
    adaptador. La historia 6.3 le añade subir y bajar.

- 2026-12-25 — Historia 6.2, tras la revisión independiente:
  - Los totales dan los bytes del lado que se copiaría (`pull`, la nube) y, en `conflict` y `kept_both`, los dos. Un
    `remote_duplicate` con archivo local sale en `differs`.
  - `printable` pasa a `mcc.shared` para todo texto de fuera que lee una persona. `mcc.editing` aún tiene su copia:
    pendiente de que use la común.
  - El límite de tiempo de rclone detiene su grupo de procesos y deja de leer aunque alguien conserve la tubería.
  - Más de 100 carpetas anidadas en el almacén es `SYNC_FILE_UNREADABLE`.
  - **Lo que la historia 6.3 debe hacer:**
    - Buscar claves en cada texto bajado antes de ponerlo en su sitio, también en los de `differs`.
    - Volver a calcular la huella de los dos lados justo antes de cada reemplazo y subir los mismos bytes que se han
      revisado.
    - No copiar nada si hay algún `remote_duplicate`.
    - Parar ante `REMOTE_FOLDER_ABSENT` si ya hay una base; si no la hay, pedir confirmación expresa.
    - Partir de la comparación completa, no de una página.
    - Contar con que sigue sin comprobarse contra un rclone real (spike 6.1): el nombre de la clave de la huella, el
      código 3, el formato de `listremotes`, las carpetas repetidas de Drive, los accesos directos, `trashed_only` y
      `root_folder_id`, y que renovar el token reescribe la configuración.

### SP-15 — Capas de HyperFrames con transparencia sobre material real (2026-12-25)

**Veredicto: sirve. La capa se guarda como serie de PNG (RGBA) y se dibuja a la cadencia del montaje.** Medido solo en
el contenedor de la nube y con vídeo sintético. Falta el visto bueno de la PO en la PR.

**Método.** Una composición inventada de 3 s a 1080x1920, sin fondo: dos textos (Bri del paquete) que entran y salen
con fundido, sombra, un borde difuminado, parches opacos de color conocido (`#f4b942`, `#e8553d`, `#7c5cff`,
`#ffffff`), otro al 50 %, un bloque visible solo de 0,5 a 2,5 s y el número de fotograma en 10 cuadros blancos o negros,
calculado a partir del tiempo. Se dibuja con el mismo `jail.py` y las mismas variables que `mcc video render`:

```
/usr/bin/unshare --map-root-user --net --pid --fork --kill-child --mount-proc \
  python -I src/mcc/studio/adapters/outbound/jail.py <informe> 1 <chrome> <node> studio/scripts/offline-flags.mjs \
  <carpeta>/index.html -- <node> studio/node_modules/hyperframes/bin/hyperframes.mjs render <carpeta> -o <salida> \
  -f <cadencia> -q delivery -w 4 --format <png-sequence|mov|webm> --no-best-effort --refuse-outside-files
```

La referencia es **la misma composición con el fondo dentro de la página** (compuesta por Chrome): negro, blanco, gris
medio y `testsrc2`. Se compara con la capa puesta por ffmpeg sobre el mismo fondo, en los 90 fotogramas, y además con
la mezcla calculada a mano `a·capa + (1−a)·fondo`. El programa de prueba no entra en el repositorio.

**Versiones.** Linux x86_64, 4 CPU, 15 GiB; Node 22; hyperframes 0.10.59; ffmpeg 6.1.1; Chrome 1243 de Playwright
(`chrome-linux64/chrome`, modo `screenshot`), por software.

**Por formato** (3 s de salida; tiempo total de la orden, arranque incluido; memoria = pico de la suma PSS de todos los
procesos, muestreada cada 0,1 s):

| Medida | PNG (`rgba`) | MOV (ProRes 4444, `yuva444p12le`) | WebM (VP9 + alfa, `yuv420p`) |
|---|---|---|---|
| Render a 30 fps, dos tandas (s) | 7,3 y 6,8 | 7,6 y 7,4 | 10,5 y 10,8 |
| Render a 60000/1001, dos tandas (s) | 9,4 y 9,9 | 10,5 y 10,3 | 16,5 y 17,0 |
| Segundos de render por segundo, 30 / 59,94 | 2,4 / 3,1 | 2,5 / 3,5 | 3,5 / 5,6 |
| Memoria máxima, 30 / 59,94 (MiB) | 1.263 / 1.313 | 1.313 / 1.609 | 1.328 / 2.597 |
| Tamaño, 30 / 59,94 (MB) | 7,6 / 15,2 | 28,6 / 57,5 | 0,38 / 0,79 |
| Diferencia máxima en los bordes (0-255, RGB, 4 fondos) | **3** | **4** | **97** |
| Píxeles de borde con diferencia > 4 | 0 % | 0 % | 1,1 a 1,4 % |
| Desfase en fotogramas, cadena de abajo, 30 y 59,94 | 0 | 0 | 0 |
| Dos renders: fotogramas RGBA distintos | 0 (archivos idénticos) | 0 (archivos idénticos) | 0 (archivos **no** idénticos) |

**Transparencia: el borde sale limpio y el color NO va multiplicado por el alfa** (alfa recta). El parche de `#f4b942`
al 50 % se lee `(243, 185, 66, 128)` en el PNG. Donde la capa está vacía, el vídeo queda igual (diferencia 0). Las
ampliaciones a 4x sobre negro, blanco y gris no muestran halos. Con `overlay=alpha=premultiplied` la diferencia en los
bordes sube hasta 239: **usar siempre `straight`**, que es el valor por omisión.

**WebM se descarta:** su color va a la mitad de resolución (4:2:0) y falla en los bordes de color; el decodificador
`vp9` por omisión ignora la transparencia (hay que poner `-c:v libvpx-vp9` antes de `-i`); y sus tiempos van en
milisegundos, así que sin reajustarlos sale tarde en 30 de 90 fotogramas a 30 fps y en 146 de 180 a 59,94.

**Color sobre SDR (8 bits, bt709).** Parches opacos del archivo de salida frente al color pedido:

| Cadena | Error máximo | `#e8553d` sale como |
|---|---|---|
| `[0:v][1:v]overlay` sin más | 13 | `(244, 98, 56)` |
| Capa convertida a bt709 antes (la de abajo) | **1** | `(231, 85, 61)` |

```
[1:v]settb=1/30,setpts=N+K,scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[capa];
[0:v]fps=30,settb=1/30,setpts=N[base];
[base][capa]overlay=format=yuv420:alpha=straight:eof_action=pass
```

`30` es la cadencia del montaje (para 59,94, `fps=60000/1001` y `settb=1001/60000`) y `K`, el fotograma en que empieza
el título. La capa se lee con `-framerate <cadencia> -start_number 1 -i frame_%06d.png`. En los píxeles entregados
(`yuv420p`) la luminancia queda a 2 niveles o menos de la referencia; **el color de algunos bordes llega a diferir en
17**, porque en 4:2:0 la capa y la base se submuestrean antes de mezclar. Mezclar en RGB (`gbrp`) lo baja a 1, pero la
ida y vuelta cambia el vídeo de debajo (hasta 14 niveles): incumple «intacto donde no se dibuja», así que no se usa.

**Color sobre HLG de 10 bits (bt2020).** Sin convertir, los colores de marca se rompen (error máximo 124; `#e8553d` se
ve `(255, 0, 0)`) y el blanco sale en el código 940, el pico. Con `zscale` y `npl=203` el blanco cae en 719-721 (75 % de
HLG) y los parches, vueltos a sRGB, difieren en 3 como mucho. La capa conserva el alfa:

```
[1:v]format=gbrap,
 zscale=tin=iec61966-2-1:pin=bt709:min=gbr:rin=full:t=linear:p=bt709:m=gbr:r=full:npl=203,format=gbrapf32le,
 zscale=tin=linear:pin=bt709:min=gbr:rin=full:p=bt2020:t=arib-std-b67:m=bt2020nc:r=tv:npl=203,
 format=yuva420p10le[capa];
[0:v][capa]overlay=format=yuv420p10
```

La semitransparencia se mezcla en la señal HLG y no se ha comparado con una referencia. El alfa opaco queda en 1020 de
1023 (se cuela un 0,3 % del vídeo).

**Fotograma exacto.** Contador de la capa contra contador del vídeo, fotograma a fotograma:

| Vídeo de debajo | Sin reajustar tiempos | Con la cadena de arriba |
|---|---|---|
| H.264 30 y 59,94, capa PNG o MOV | 0 desfasados | 0 |
| H.264 30 y 59,94, capa WebM | 30 de 90 y 146 de 180 | 0 |
| HEVC HLG 30 y 59,94, capa PNG | 0 | 0 |
| Cadencia variable (como un móvil) | 47 de 90 | 0 |
| Empieza en 0,5 s; 1920x1080 recortado a 9:16 | 0 | 0 |

El bloque de 0,5 a 2,5 s ocupa los fotogramas 15-74 a 30 fps y 30-149 a 59,94. Con `K=30` y `K=60` entra en el 45 y
el 90, como se esperaba.

**Cadencia.** Aceptadas y con el contador exacto: 24, 25, 30, 50, 60, `30000/1001` y `60000/1001` (también 15).
`-f 59.94` se rechaza («Decimal frame rates are ambiguous»): hay que pasar la fracción. Ninguna de las pedidas necesita
conversión. 120 y 240 no se probaron.

**Aislamiento.** Pedir transparencia no cambia el corte de red. Los renders de la medida corrieron en modo `namespace` sin
pedir nada fuera. Una capa de prueba con una imagen de `example.invalid` terminó con código 1 y quedó anotada. En modo
`proxy` (sin `unshare`, el del Mac) se dibujan los mismos fotogramas.

**Repetible: sí, alfa incluida** (tabla). `chrome-headless-shell` (modo `beginframe`) da además los mismos píxeles que
el Chrome completo (diferencia 0), con archivos PNG más grandes (13,2 MB).

**Muestra.** Revisada por el agente: `/tmp/sp-overlay/evidence/` (`sample.mp4`, `contact-sheet.jpg` con los fotogramas
14, 15, 19, 45, 74 y 75, `composite-frame45.jpg` y `edges-4x-{black,white,grey}.jpg`). Es temporal: no se conserva
fuera de esa sesión.

**Consecuencias para las historias 11 y 12.**

- Capa: `--format png-sequence`, alfa recta. MOV también vale, pero ocupa unas cuatro veces más y su margen es cero.
- Se dibuja a la cadencia del montaje, pasada como fracción. `HyperframesRenderer.render` admite hoy `fps: int` y solo
  produce MP4: la historia 11 lo amplía.
- La caché de capas guarda una carpeta de PNG: unos 2,5 MB por segundo a 30 fps y 5 a 59,94 con esta composición.
- En el montaje, `fps` y tiempos por número de fotograma en las dos entradas, y la conversión de color escrita entera.
- La salida prevista es SDR (la historia 12 deja HDR fuera): el material HLG se convierte primero y el título se pone
  después, con la cadena SDR. La cadena HLG queda para cuando se quiera salida HDR.

**Límites y lo que queda para el Mac, con clips reales.** No probado: capas en 16:9 (solo base 1920x1080 recortada),
clips de GoPro o móvil de verdad (rotación en metadatos, cadencia variable real, Dolby Vision o HLG de móvil), el
ffmpeg de Homebrew (`zscale` requiere `ffmpeg-full`), Chrome de Mac, repetibilidad entre máquinas, títulos largos o
con vídeo dentro, y cómo se ve el blanco a 203 nits en la pantalla del Mac.
- 2026-12-25 — Historia 6.3, primera PR: `mcc sync push` (pendiente de que el arquitecto confirme lo añadido a
  contracts-outline.md). `pull`, la primera bajada, las voces (con `push --common`) y el test de propiedad van en la
  segunda.
  - rclone recibe además solo `copyto`, un archivo cada vez: con `--immutable` al añadir, y con `--ignore-times` y
    `--backup-dir=<remoto>/_versions/<ejecución>/<carpeta del archivo>` al reemplazar. Límite de una hora por archivo.
  - Antes de cada subida se copia el archivo a `.mcc/outgoing/<proyecto>`, se miran su huella y sus claves y se sube esa
    copia. El turno del proyecto (`workspace.api.project_hold`) se toma solo al copiar `.yaml`, `.json` y `.jsonl`: un
    render grande no bloquea otras órdenes. Un `push --execute` por proyecto a la vez en cada máquina.
  - La nube se vuelve a listar (la carpeta del archivo) antes de cada subida y después. Tras un reemplazo se comprueba
    también que la versión anterior está en `_versions/`; si no, no se reemplaza nada más.
  - **Carpeta de la nube que no existe:** con una base de ese remoto, o una base ilegible, se para
    (`SYNC_REMOTE_ABSENT`). Sin base, el plan lo avisa y `--execute` pide además `--new-folder`. La historia no nombraba
    esta segunda confirmación: **pendiente de que la PO la confirme.**
  - **Corte entre la copia a `_versions/` y la subida:** `--backup-dir` mueve la versión anterior antes de subir. Antes
    de cada reemplazo se anota en `.mcc/sync/<proyecto>.replacing.json`; si la nube no tiene el archivo y la base
    coincide con lo anotado, se toma por nuevo y no por «borrado y cambiado».
  - Un original de `library/raw/` distinto en la nube no se reemplaza (INV-4): sale en `kept_originals` con un aviso, y
    no retiene ningún manifiesto.
  - Un archivo que no llega retiene el `video.json` de su vídeo y `project.yaml`; también un `.jsonl` sin fin de línea
    (un archivo vacío cuenta como tal), que no es un error: código 0, con la lista en `pending`.
  - Un archivo que cambia mientras sube se anota en la base con lo que subió, y la orden sale con código 5.
  - Lo excluido (también un archivo con clave) no forma parte del plan: sale en `data.excluded` y no retiene nada.
  - Pausa y archivo no impiden subir: la pausa tiene que llegar a las demás máquinas. La orden no añade líneas al
    historial: si lo hiciera, repetirla nunca daría `changed: false`. Lo visto queda en la base.
  - **Para el spike 6.1, sin comprobar contra rclone 1.76.1:** que `copyto` respete `--backup-dir` y deje el archivo con su
    nombre en esa carpeta; que `--immutable` y `--ignore-times` hagan lo dicho; que en Drive un reemplazo no deje dos
    archivos del mismo nombre; el código de salida de una subida cortada; y lo ya listado en la historia 6.2.

- 2026-12-25 — Historia 6.3, primera PR, tras la segunda revisión independiente. Sustituye a lo anterior en lo que difiera:
  - **Toda subida lleva `--backup-dir`, también un `add`** (que mantiene `--immutable` como segunda guarda). Si tras
    subir aparece algo en `_versions/`, o la subida falla y en el destino hay un archivo de otro, es `cloud_conflict`
    (código 5): no se anota en la base y `kept_in` dice dónde están los otros bytes. Cuesta unos listados más por archivo.
  - Una subida que se intentó y falló es `attempted_failed`; `data.changed` cuenta lo que haya cambiado en la nube. La
    siguiente ejecución vuelve a subir el archivo.
  - `SIGTERM`, `SIGHUP` y `SIGQUIT` detienen el grupo de rclone. En Linux, además, rclone muere si matan a `mcc`
    (`PR_SET_PDEATHSIG`). **En macOS no existe:** tras un `SIGKILL` puede seguir subiendo.
  - El bloqueo de `push` por proyecto lo hereda rclone: mientras quede uno vivo, el siguiente `push --execute` sale con
    `WRITE_LOCKED`. **Vale para una máquina y un `MCC_STATE_DIR`**; entre dos máquinas solo protegen el volver a listar y
    `_versions/`.
  - Cada copia en `.mcc/outgoing/` es un archivo nuevo (`<proyecto>.<aleatorio>`); las que dejó una ejecución cortada
    se borran al empezar la siguiente, ya con el bloqueo.
  - **Archivo retenido por una clave y manifiestos (pendiente de que la PO lo confirme):** la historia no lo dice. Por
    prudencia no viaja el `video.json` de ese vídeo (`withheld_reference`); `project.yaml` sí. Aviso
    `SYNC_FILE_WITHHELD`, con las rutas en `data.withheld`, y código 0.
  - **Textos grandes (pendiente de que la PO lo confirme):** se busca la clave en todo texto, `.yml` incluido y sin el
    límite de 8 MiB, a trozos de 1 MiB con 64 KiB compartidos.
  - `push` devuelve `data.plan` (`files`, `total_bytes`), como pide el contrato; contracts-outline.md queda al día.
  - **Spike 6.1: comprobar con un rclone y un Drive reales antes del primer `push` del propietario:**
    1. `copyto --immutable` sobre un archivo distinto que ya existe: que no lo pise, y con qué código sale.
    2. `copyto --backup-dir` de un solo archivo en el mismo remoto, con la carpeta aún sin crear: que funcione (también
       junto a `--immutable`) y conserve el nombre.
    3. Que reemplazar en Drive no deje dos archivos del mismo nombre.
    4. Dos `add` del mismo archivo a la vez.
    5. Una subida matada a mitad: qué queda en el destino y en `_versions/`.
    6. Que `lsjson --hash` dé la clave `sha256`.
    7. Código de salida 3 para una carpeta que no existe.
    8. Si el alcance `drive.file` oculta archivos existentes: parecerían `add`.


- 2026-12-25 — Historia 6.3, segunda PR: `mcc sync pull`, primera bajada y `--common` (pendiente de que el arquitecto
  confirme lo añadido a contracts-outline.md):
  - rclone solo lee: cada archivo llega con `cat` a un archivo nuevo de `.mcc/incoming/`, que escribe `mcc`. No se usa
    `copyto` para bajar. Ahí se miran su huella, su tamaño, sus claves y, en un `.jsonl`, el fin de línea; después se vuelve
    a listar la nube y se pone en su sitio. Lo que no es lo listado es `verify_failed` (8) si la nube sigue diciendo lo
    mismo, y `changed_remote` (5) si no.
  - La versión anterior se **copia** a `_versions/` del almacén, se compara con la del plan y se asegura en disco antes del
    renombrado. Si el archivo cambió mientras tanto, se queda como está.
  - Todos los manifiestos (`project.yaml`, `video.json`, `account.yaml`) se bajan y validan antes de poner el primer
    archivo: uno no válido o de otro proyecto deja la orden sin copiar nada. Las publicaciones no se validan aquí.
  - **Congelan el `pull` entero** (código 5): los conflictos, `remote_duplicate`, una segunda copia de un registro
    (`conflict_copy`, también si solo está aquí; `push` no cambia) y `own_log`: un registro de esta máquina que la nube
    trae más largo.
  - Una carpeta de proyecto que la nube no tiene detiene siempre `pull --execute` (`SYNC_REMOTE_ABSENT`). Lo común se
    mira carpeta a carpeta, en `pull` y en `push`: se para si ya se había sincronizado algo de la que falta.
  - Primera bajada: `--include-raw` lo dice el `project.yaml` de la nube; el remoto anotado en él puede llamarse de otra
    forma en esta máquina y se avisa (`SYNC_REMOTE_DIFFERS`). Sin `project.yaml` en la nube no se crea nada. Interrumpida,
    se repite la misma orden: `project.yaml` va el último.
  - Se anota `project.sync_pulled` solo si llegó algo que no sea un `.jsonl`: anotar también los registros haría que dos
    máquinas tuvieran siempre algo que pasarse.
  - El índice no se toca: se pone al día solo por los sellos de los manifiestos.
  - `push` y `pull` de una unidad comparten bloqueo en cada máquina. Para un manifiesto o registro del proyecto, `pull`
    toma el turno del proyecto; para una cuenta, el de la cuenta. Las voces se añaden con `add_whole`.
  - Para lo que hay en la carpeta de un vídeo, `pull` toma el turno `video/<id>` de guion y voz y después el del
    proyecto. Si no lo consigue en 5 s, salta ese vídeo y su `video.json` (`locked`, `WRITE_LOCKED`).
  - **Ventana que queda:** la copia en `_versions/` se compara con la huella del plan, se asegura en disco y se vuelve a
    mirar el archivo justo antes del renombrado. Entre esa mirada y el renombrado, lo que escriba sin tomar esos turnos
    (un programa ajeno, una persona, o una orden de `mcc` que no los toma, como las de render y control de calidad) se
    pierde sin copia. Con renders en curso, historia 5.
  - Ningún manifiesto (proyecto, cuenta, vídeo o publicación) viaja, en `push` ni en `pull`, mientras un registro de
    `events/` o `spend/` esté pendiente, fallido, retenido o incompleto (INV-6.5). Un registro sin fin de línea hace que
    la orden no salga con 0. Una primera bajada que no pone `project.yaml` es un fallo.
  - `pull` no pone, y trata como conflicto (`unexpected_file`), un archivo de `events/` o `spend/` que no sea un registro
    de `mcc`, ni un manifiesto mal escrito (`Video.json`). Las publicaciones se validan con su parser estricto. Una
    entrada de voz vacía no entra en la caché. Una clave en la nube da el mismo resultado venga o no su hash.
  - Una reserva de gasto solo la liquida o libera la máquina que la abrió, en su archivo; otra línea de cierre es un
    problema del libro y no se concede nada. Queda fuera una línea de cierre en un archivo con el nombre de esta máquina
    que aquí no existiera (cambio de mes): cae en el riesgo del punto siguiente.
  - `pull` avisa con `SYNC_PERMISSIONS_CHANGE` y lista en `data.permission_changes` (rutas y campos, sin valores) lo que
    cambia o cambiaría de autorizaciones, aprobaciones, topes, `sync.remote`, `publishing.enabled` y cuentas.
  - **Abierto, para que Miguel lo acepte:** la carpeta de Drive es de confianza para permisos y topes: quien pueda
    escribir en ella puede concederse una aprobación o subir un tope. El control previsto son las aprobaciones firmadas
    del panel (E10).
  - **Para el spike 6.1:** `cat` de un archivo grande de Drive dentro del límite de una hora.
  - `push --common` sube `accounts/` y `shared/`; una voz borrada en la nube vuelve como `add`, y al bajar, una borrada aquí.
    Los avisos de `push` y `status` sobre lo común no cambian; el de `pull` cuenta las voces que faltan por traer.

- 2026-12-25 — Historia 6.4: conflictos y `mcc sync resolve` (pendiente de que el arquitecto confirme lo añadido a
  contracts-outline.md). Sustituye E06-REQ-03.11: ya no es «con un conflicto no se copia nada».
  - Un conflicto en un archivo de un vídeo deja aparte ese vídeo entero (`data.set_aside`); lo demás se copia y la orden
    sale con código 5, también sin `--execute`.
  - **Lo congelan todo:** un conflicto en `project.yaml` (con base o sin ella), `events/` o `spend/`, `own_log`,
    `conflict_copy` y un nombre repetido en Drive. **Para la PO:** E06-REQ-04.2 leído a la letra copiaría los vídeos
    limpios con `project.yaml` en conflicto; se elige lo prudente porque lleva permisos y topes.
  - **Para el arquitecto, que lo confirme:** mientras cualquier vídeo esté en conflicto, los manifiestos del proyecto
    (`project.yaml`) también esperan (`held`, aviso `SYNC_MANIFEST_HELD`), en `push` y en `pull`. Sin esto, un
    `project.yaml` reanudado viajaba sin el archivado del vídeo y otra máquina podía enviar un permiso retirado (INV-6).
    También esperan sus cambios restrictivos (un tope menor); una pausa o una retirada llegan igual por `events/`.
  - Un conflicto en otro archivo (una nota, `account.yaml`) solo deja ese archivo; no retiene `project.yaml`. Las reglas
    de manifiestos retenidos por registros incompletos no cambian.
  - Con conflictos, una clave encontrada en otro archivo no cambia el código 5 (E06-REQ-04.1): sale como aviso
    `SYNC_SECRET_FOUND`.
  - `resolve` sin `--keep` solo enseña; `--execute` exige `--keep` y `--plan`. `data.plan.plan_id` sale de la ruta y de
    las huellas de los dos lados. La copia de la nube queda en `MCC_SCRATCH_DIR/sync/<unidad>/` hasta que se aplica o se
    pide otro plan; si lleva una clave, se borra y no se ofrece.
  - **El historial viaja con el manifiesto:** antes de dejar `project.yaml`, `video.json`, `account.yaml` o una
    publicación, `resolve` copia al lado que escribe las líneas de `events/` y `spend/` que le falten, solo como las
    copiaría `push` o `pull` (nunca el registro propio, nunca uno divergente). Sin esto, con `project.yaml` en conflicto
    no habría salida: `push` y `pull` no copian nada. Un registro que no se puede completar impide resolver.
  - La carpeta de un vídeo deja en los dos lados los archivos que difieren y existen en el lado elegido; lo que solo está
    en el otro se queda donde está. Elegir el lado donde un archivo en conflicto está borrado se rechaza. Primero van los
    archivos sin conflicto: cortada a medias, la carpeta sigue en conflicto y se repite.
  - **Para el arquitecto:** un `video.json` no se elige si devuelve lo retirado en el descartado (archivado, un rechazo
    que no conoce o su aprobación ya anulada), ni con `--source`: se aprueba de nuevo (INV-6).
  - `project.yaml` no se resuelve con un vídeo en conflicto (como en `push` y `pull`); tampoco uno que permite más
    mientras algún `video.json` del lado elegido no haya llegado al otro.
  - **Para el arquitecto (reglas más estrictas que la historia):** ante la duda, `resolve` rechaza o pide `--source`.
    - Un `video.json` aprobado tampoco se elige si el otro conoce esa aprobación y ya no es la suya, tiene una decisión
      igual de reciente o posterior que no conoce el elegido, o, sin aprobación, un render final que este no conoce de
      esa versión o posterior.
    - «Permite más» en `project.yaml`: una autorización vigente (cuenta, modo, alcance, fecha y origen), quitar una
      `per_video` a una cuenta que queda con permanente, un tope nuevo o mayor, estar `active` frente a otro estado,
      asociar una cuenta o cambiar `kind`. `sync.remote` y `location` no cuentan.
    - En `account.yaml`: `enabled`, cualquier cambio de `runner`, `platform`, `timezone` o `credential_ref`,
      `max_per_day` (vacío es sin límite), `stale_after_h` (vacío es 20) y un `credential_status` mejor (`invalid` <
      `unknown` < `valid`).
    - Los campos que lee `send_permission` están en `choice.PROJECT_READ`, `ACCOUNT_READ` y `PUBLISHING_READ`; un
      test falla si empieza a leer otro.
    - Una publicación `scheduled` pide `--source` frente a `draft` o `failed`, o si el otro lado programa otra cosa
      (fecha, cuenta, render o huella).
    - Nada bajo `events/` ni `spend/`, se llame como se llame, se resuelve eligiendo.
    - Una versión descartada que no se puede leer pide `--source`.
  - **Resolución a medias:** antes del primer reemplazo se anota en `.mcc/sync/<unidad>.resolving.json` (lado y base de
    cada archivo). Mientras quede algo distinto y la base no se haya movido, esa ruta, lo que contiene y lo que la
    contiene solo se terminan con el mismo lado. No hay orden para abandonarla: si ya no se puede terminar, se igualan
    los archivos a mano y se usa `push` o `pull`. La nota es de la máquina: otra no la ve.
  - El evento `sync.conflict_resolved` va al proyecto de la orden: `subject_id` la ruta, `from` las dos huellas, `to` la
    elegida y `reason` las de cada archivo. El autor es `owner` con `--source` y `agent` sin él. Con `--source` obligatorio
    solo en esos casos, `mcc` no comprueba que la elección venga de Miguel.
  - `resolve` sale con 0 aunque queden otros conflictos, en `data.remaining_conflicts`.
  - No hay transacción entre archivos: un fallo a medias sale distinto de 0 con `data.resolved` y queda anotado. Sin
    comprobar contra un rclone real, como el resto de la historia 6.3.

- 2026-12-27 — Historia 6.6, parte A: `mcc sync cleanup` (**pendiente de que el arquitecto confirme** lo añadido a
  contracts-outline.md). Lo que la historia no decía:
  - Se listan los vídeos con alguna publicación `published` o `measured`, o con un archivo en `publications/` que no es
    válido o es de otro vídeo o cuenta: ese vídeo da `no_evidence`. Uno solo con borradores no aparece.
  - Los archivos de vídeo de `renders/` son los `.mp4`, `.mov`, `.m4v`, `.webm` y `.mkv` directamente en esa carpeta.
    Solo entran en `files[]` los renders registrados en `video.json` y el `vNNN-proxy.mp4` de una versión registrada.
    Cualquier otro, en cualquiera de los dos lados, deja el vídeo sin recomendar: `newer_render` si se llama `vNNN` con
    un número mayor que el de todos los registrados, y `pending_sync` en los demás casos.
  - Lo que se juzga es lo que se comparó: la huella de `project.yaml`, `video.json` y cada publicación leídos ha de ser
    la de los dos lados (`project_conflict` el primero, `pending_sync` los otros). En `publications/` no puede haber
    ningún archivo que no se haya leído (`no_evidence`). Un archivo excluido dentro de la carpeta del vídeo (también un
    oculto como `.DS_Store`) es `pending_sync`; si su ruta sale oculta por tener forma de clave, lo es en todos.
  - Una publicación que no se puede leer, un `post_id` vacío y un `id` repetido en dos carpetas son `no_evidence`. Una
    carpeta de vídeo que solo está en la nube avisa con `VIDEO_ONLY_IN_CLOUD`. Un título o una cuenta con forma de clave
    salen como `[oculto]`.
  - **PO, más estricto que la historia (E06-REQ-10.9):** si `project.yaml` difiere de cualquier forma entre los dos
    lados (por subir, por bajar o en conflicto), no se recomienda ningún vídeo (`project_conflict`): el plazo o los
    permisos de la nube podrían ser otros.
  - **PO (E06-REQ-10.12):** un final registrado y sin publicar con `version` mayor que la de algún final publicado, no
    solo la del último, es `newer_render`.
  - `next_cursor` es una posición en la lista calculada en esa ejecución, no una foto: **la parte B no debe armar su
    plan juntando páginas**, sino a partir de una sola comprobación de los vídeos que confirme Miguel.
  - Un render que solo está aquí, o una nota borrada en un lado, es `pending_sync`. `project_conflict` incluye lo que
    `pull` rechazaría en `events/` y `spend/` (copia de conflicto, registro propio o mal nombrado).
  - Con `time_unknown`, el día acaba en la zona escrita en `published_at`.
  - Un `video.json` que no se puede leer no detiene la orden: queda fuera de las dos listas y sale en `warnings`.
  - `set-cleanup` se rechaza en un proyecto archivado, como `set-sync` al conectar; admite `--dry-run` y `--actor`.

- 2026-12-28 — Coste de la CI (`bug-ci-cost.md`, pedido por Miguel):
  - `ci` ya no se ejecuta al fusionar en `main`; `workflow_dispatch` lo lanza entero a mano, con `gate-manual` en lugar
    de `gate`.
  - `python`, `studio` y `contracts` se ejecutan solo si la PR cambia lo suyo (`scripts/ci_changes.py`); ante una ruta
    que no conoce o cualquier duda, todos. Una PR solo de documentación ejecuta `docs`, con los tests que la leen.
    `media-guard`, `security` y `pr-policy` se ejecutan siempre.
  - **Lo que se pierde:** nada avisa en `main` si dos PR que no chocan en git se rompen entre sí. La PO trae `main` a la
    rama antes de la última subida y lanza `ci` a mano en `main` antes de cada versión.
  - **Alcance.** Se decide sobre la fusión de prueba de la PR (lo que se fusionaría) y solo se recorta si la base es
    `main`.
  - **Rutas protegidas.** `scripts/ci_changes.py` y `scripts/check_gate.py` entran en `protected_paths`.
  - **Pendiente de aprobación expresa de Miguel.** La constitución dice «Ningún gate se desactiva, se salta ni se marca
    como opcional para conseguir verde». Aquí se salta por innecesario, no para lograr verde. Si Miguel quiere, se
    aclara en la constitución en otra PR.
  - **Recomendación para Miguel, ahora que el repositorio es público:** proteger `main` exigiendo `gate` con «Require
    branches to be up to date before merging», y exigir aprobación para ejecutar los workflows de colaboradores
    externos.
  - **Regla para la PO:** no fusiona sin Miguel una PR de un fork ni una que toque rutas protegidas.

### Spike 10.8 — Diseño del panel (2026-12-28)

- **Decisión:** el panel sigue el diseño de `docs/design/dashboard/`. Miguel vio el prototipo y lo aprobó el 2026-12-28 a las 23:40
  (hora de Madrid) con «Me parece bien». No contestó una a una a las ocho preguntas ni pidió cambios.
- **Quién lo hizo:** Claude, en Claude Design, a petición de Miguel. El PRD decía que lo diseñaba él.
- **Cuatro pantallas:** Por decidir (la primera que se ve), Biblioteca, Vídeo y Conversación. Liberar espacio en Drive se abre desde Por
  decidir.
- **Cuentas:** cada una tiene un color fijo en la franja y en el botón de aprobar, siempre junto a su nombre.
- **Gasto:** se aprueba en Por decidir, nunca como permiso de la conversación (E10-REQ-08.4).
- **Pendiente de confirmar al construir:** la correspondencia entre los estados del panel y los de `mcc`, y los códigos
  `AGENT_LIMIT_REACHED`, `JOB_INTERRUPTED`, `CONNECTION_LOST` y `SESSION_EXPIRED`.
- **Cambios después de la aprobación**, por la revisión independiente de la PR. Miguel aprobó el dibujo anterior; estos cambios se le
  cuentan aparte y no constan como aprobados por él:
  - Al borrar de Drive, ningún vídeo viene marcado, la confirmación los nombra y ya no se dice que el espacio quede libre al borrar.
  - El ejemplo de gasto es uno que pasa del tope del día, porque dentro del tope no se pregunta.
  - El foco se ve también en la barra de aviso y en las filas.
- **Sin probar:** el prototipo se comprobó en Chromium a 390 y a 1.280 px, no en un teléfono de verdad.

### SP-5 — rclone con cliente propio y Google Drive (2026-12-25)

**Cerrada el 2027-01-02, con la caducidad sin medir** (ver «Caducidad»). Medido contra el Drive real, con archivos sintéticos en `mcc-spike-sp5`, desde una sesión
de nube y, los 3 GB, desde el PC de Miguel (2026-12-26). Subidos unos 3,8 GB de los 5 del tope.

**Entorno.** Linux x86_64; rclone 1.76.1 de los releases de GitHub, con el SHA-256 del zip comprobado contra `SHA256SUMS`
(`76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31`). Remoto `mccdrive`, ámbito `drive.file`, cliente propio.
La cuenta tiene 5 TB libres. Las opciones son las de `mcc`: `--retries=1 --drive-skip-gdocs --drive-skip-shortcuts`.

**Ida y vuelta y huellas.**

| Desde | Carga | Subir | Bajar | Bytes iguales | Con SHA-256 en `lsjson` |
|---|---|---|---|---|---|
| Nube | 1 de 200 MB (`copyto` / `cat`) | 7,4 s | 6,8 s | sí | 1 de 1 |
| Nube | 60 de 5 MB (`copy`, 4 a la vez) | 15,0 s | 8,9 s | sí | 60 de 60 |
| PC de Miguel (Fedora 44) | 1 de 2 GB y 200 de 5 MB (`copy`, 4 a la vez) | 271 s | 270 s | sí | 201 de 201 |

La clave es `Hashes.sha256`, como suponía `mcc`. El listado de los 61 archivos tardó 0,7 s, y el
de los 201, 1 s. En el PC, unos 10 MiB/s en cada sentido. Antes de subir nada, el PC ya veía los 80 archivos creados desde la nube:
dos máquinas con el mismo cliente comparten carpeta aunque el ámbito sea `drive.file`.

**Reemplazos, cortes y rarezas.**

| Prueba | Resultado |
|---|---|
| `copyto --immutable --backup-dir`, carpeta sin crear | código 0; no crea nada en `_versions/` |
| `--immutable` sobre un archivo distinto, con y sin `--backup-dir` | código 6; el archivo no cambia |
| `--ignore-times --backup-dir` sobre un archivo | código 0; el anterior queda en `_versions/` con su nombre; no hay dos con el mismo nombre |
| Alta matada con `SIGKILL` a la mitad (40 MB) | no se ve nada con el nombre final, ni 8 s después; repetirla funciona |
| Reemplazo cortado con `SIGKILL` o `SIGTERM` | **el nombre final desaparece** mientras sube y tras el corte; el anterior está entero en `_versions/`; repetirlo funciona |
| Dos altas simultáneas del mismo nombre, distinto contenido | **las dos dan código 0 y quedan dos archivos con el mismo nombre**, pese a `--immutable` |
| Reemplazar un nombre repetido con `--backup-dir` | **uno va a `_versions/` y el otro se sobrescribe sin copia** |
| Carpeta que no existe (`lsjson`, `cat`) y archivo que no existe (`cat`) | código 3 |
| Nombre repetido en el listado | dos entradas con la misma ruta y distinto `ID` |
| Acceso directo en el listado | sin las opciones, como un archivo más, con el tamaño y la huella del destino; con `--drive-skip-shortcuts`, no sale |
| Documento de Google en el listado | sin las opciones, `doc.docx`, tamaño -1 y sin huella; con `--drive-skip-gdocs`, no sale |
| Archivo creado por otra aplicación en la misma carpeta | **`drive.file` no lo muestra** |

**Listado de un reemplazo de 1 MB por 40 MB, cortado a la mitad** (`ID` abreviado; igual con `SIGKILL` y con `SIGTERM`):

| Momento | `f/x.bin` | `_versions/r1/f/x.bin` |
|---|---|---|
| Antes | 1 MB, `1CFtR` | no está |
| A los 1,5 s | 1 MB, `1CFtR` | no está |
| Subiendo | **no está** | 1 MB, `1CFtR` |
| Tras el corte y 8 s después | **no está** | 1 MB, `1CFtR` |
| Tras repetir la orden | 40 MB, `f8MaF` | 1 MB, `1CFtR` |

**Errores.**

| Caso | Código | Mensaje | Origen |
|---|---|---|---|
| Permiso caducado o retirado | 1 | `couldn't fetch token: invalid_grant` | provocado con un token falso |
| Token de acceso rechazado | 1 | `Error 401: Request had invalid authentication credentials` | provocado con un token falso |
| Remoto sin token | 1 | `empty token found` | provocado |
| Sin red | 1, tras 84 s | `connect: connection refused` | provocado con un proxy que no existe |
| Sin espacio o límite diario (unos 750 GiB) | sin `--drive-stop-on-upload-limit` no hay código propio; con él, error fatal (7) | `quotaExceeded`, `storageQuotaExceeded` o `User rate limit exceeded.` | documentación y código de rclone 1.76.1, sin provocar |

El código 1 no distingue permiso de red: hay que mirar el mensaje, como ya hace `mcc`.

**`mcc sync` contra Drive.** Con un proyecto inventado y dos almacenes en la misma máquina: `status`, `push`, repetir `push` sin
cambios, primera bajada, reemplazo con copia en `_versions/` y conflicto (código 5, sin tocar nada) funcionan. Tras matar
`mcc` con `SIGKILL` en mitad de una subida de 60 MB no quedó rclone vivo ni archivo a medias, y repetir `push` subió solo lo que
faltaba. Para esta prueba hubo que dejar pasar a rclone las variables del remoto, solo en el programa de prueba.

**Desde la nube, `mcc` ve el remoto desde la PR 67.** La credencial está solo en las variables `RCLONE_CONFIG_MCCDRIVE_TYPE`,
`_SCOPE`, `_CLIENT_ID`, `_CLIENT_SECRET` y `_TOKEN` del entorno. rclone renueva el acceso con ellas sin escribir ningún archivo.
Al hacer la prueba, `RcloneTool` las descartaba y `sync status` salía con `SYNC_REMOTE_INVALID`. Repetido el 2026-12-26 con la
PR 67, sin programa de prueba y contra el Drive real: `sync status` da código 0 y `doctor --profile sync` pone en verde `rclone`,
`rclone-config` y `sync-remotes`. Sin la variable `_TYPE`, vuelven a fallar los dos, como se espera.

Cualquier proceso de la sesión puede leer esas variables. Con `drive.file` alcanzan solo a lo que creó ese cliente.

**Consecuencias.**

- **AD-12 se mantiene:** `copyto` archivo a archivo, `--immutable` al añadir, `--ignore-times` al reemplazar y `--backup-dir`
  siempre. Anotar el reemplazo antes de empezar es necesario: el hueco sin nombre final es real.
- `--immutable` y `--backup-dir` **no** protegen entre dos máquinas que suben a la vez. Hace falta volver a listar después, y no
  reemplazar nunca un nombre repetido, como ya hace `mcc`. No se ha probado `mcc` con dos `push` simultáneos.
- **Un nombre repetido detiene el proyecto entero.** Comprobado con `mcc` y Drive: `push` y `pull` salen con código 5 sin copiar
  nada, y `resolve` lo rechaza (`RESOLVE_REFUSED`). Miguel tiene que quitar uno a mano en Drive. El consejo de `push` y `pull`
  apunta a `resolve`, que en este caso no sirve: pendiente de cambiar el texto.
- **AD-10:** se propone al arquitecto la excepción ya supuesta: rclone lee su credencial de su archivo o de sus variables y `mcc`
  no la usa ni la muestra.
- Lo que Miguel suba a mano a la carpeta de Drive no aparecerá en `mcc` (OQ-8).
- Historia 5: `--drive-stop-on-upload-limit`, para reconocer la cuota, y un límite de espera sin red menor que 84 s.

**Caducidad: el permiso actual no pasará del día 8.** Se emitió el 2026-12-25 hacia las 22:10 (Madrid) con la aplicación en modo
«Testing», y Google caduca esos permisos a los 7 días: hacia el 2027-01-01. La lectura prevista fallará con `invalid_grant`.
Para que no caduque hay que publicar la aplicación («Publish app») y **volver a dar el permiso** en el PC y en la nube:

1. Según la documentación de rclone 1.76.1, Google pide antes una página principal y una política de privacidad, y vale una web
   gratuita de GitHub Pages. La ayuda de Google habla además de un dominio verificado. Sin probar.
2. Según esa documentación, para uso personal (menos de 100 usuarios) no hace falta la verificación de Google; sale un aviso al dar
   el permiso.
3. Hay un modo «Personal» que tampoco pide verificación. Que no tenga vuelta atrás viene de notas sin comprobar: no usarlo sin
   confirmarlo.

**Decisión de Miguel (2026-12-26): no se publica y el permiso se renueva a mano cada semana**, en el PC y en la nube. Consecuencia:
si se pasa la semana, `mcc sync` falla con `AUTH_REJECTED` hasta renovarlo. Los pasos de publicar quedan por si cambia de idea.

Renovación semanal, que hace Miguel (el agente se lo recuerda los jueves). Los valores nunca pasan por el chat:

1. En la Terminal de Fedora, `rclone config reconnect mccdrive:`, y aceptar en el navegador.
2. Copiar el token que sale con `rclone config show mccdrive | sed -n 's/^token = //p'`. Sin el filtro, enseña todas las claves.
3. En los ajustes del entorno de nube, sustituir con él el valor de `RCLONE_CONFIG_MCCDRIVE_TOKEN`, sin comillas alrededor. Las
   otras cuatro variables no cambian.

**Lectura del día 8 (2027-01-02, 10:00 de Madrid): no responde al criterio 8.** El permiso del 2026-12-25 se renovó el 2027-01-01
hacia las 18:05, antes de su octavo día, junto con el secreto de cliente. La lectura usó ya el permiso nuevo: código 0, lista
`mcc-spike-sp5` y renueva el acceso. El original no se puede volver a probar. Que dure 7 días es lo que dicen Google y la
documentación de rclone, no una medida. Sí consta que aguantó al menos hasta el 2026-12-31 a las 18:41, el sexto día.

Con la decisión de renovar cada semana, el dato ya no cambia nada: se trabaja como si caducara a los 7 días. El permiso actual
caducaría hacia el 2027-01-08 a las 18:05.

**Lista «verificar con rclone real» de E06 (historias 6.2 y 6.3).**

| Punto | Estado |
|---|---|
| Clave `sha256` de `lsjson --hash`; código 3 de una carpeta que no existe | como se suponía |
| `listremotes --long` con un remoto definido solo por variables | sale igual: `mccdrive: drive` |
| `copyto` con `--immutable`, `--ignore-times` y `--backup-dir`, con la carpeta aún sin crear | como se suponía |
| Un reemplazo no deja dos archivos con el mismo nombre | cierto, si antes no estaba repetido |
| Dos altas del mismo archivo a la vez; subida matada a la mitad | medidas arriba |
| `drive.file` oculta archivos existentes | sí, los que creó otra aplicación |
| Accesos directos y documentos de Google | no salen con las opciones de `mcc` |
| Renovar el token escribe configuración | con el remoto en variables, no crea ningún archivo. **Abierto** con un `rclone.conf` ya existente, el caso del PC |
| Salida de `config file` sin archivo de configuración | dos líneas: un aviso de que no existe y la ruta que usaría; `mcc` lee la última |
| `resolve` de un archivo en conflicto, con `--keep local --plan --execute` | código 0; la versión elegida queda en la nube y la otra en `_versions/` |
| Qué pesa más si el remoto está en archivo y en variables | **abierto**: sin medir |
| Carpetas repetidas en Drive | **abierto** |
| `trashed_only` y `root_folder_id` en la configuración del remoto | **abierto** |
| `cat` de un archivo grande dentro del límite de una hora | probado con 200 MB. **Abierto** para más: a los 10 MiB/s del PC caben unos 35 GB en una hora |

La carpeta `mcc-spike-sp5` se conserva de momento para la historia de
recomendaciones de borrado; después la borra Miguel desde Drive.

#### Papelera de Drive, ampliación de SP-5 (2026-12-28)

Para la parte B de la historia 6.6 (`mcc sync cleanup`). Drive real, desde la nube, rclone 1.76.1 y ámbito `drive.file`, solo con
archivos sintéticos creados para la prueba en `mcc-spike-sp5/papelera`: uno de 200 MB y varios de 1 MB. Amplía a `deletefile` lo
permitido en el spike 6.1. Sin `delete`, `purge` ni `cleanup`, y sin vaciar la papelera.

La orden, con un archivo por llamada:

```
rclone deletefile --retries=1 --drive-skip-gdocs --drive-skip-shortcuts --drive-use-trash=true <remoto>:<ruta>
```

| Pregunta | Resultado |
|---|---|
| ¿Va a la papelera con `drive.file`? | sí: código 0; sale con `--drive-trashed-only`, con el mismo `ID`, tamaño y SHA-256 |
| ¿Es lo normal sin la opción? | sí según la documentación (`true` por defecto); medido solo con la opción escrita, que es como debe ir |
| ¿Manda la opción si la configuración dice `use_trash = false`? | **sí** (medido el 2026-12-28 con dos archivos nuevos): con `RCLONE_CONFIG_MCCDRIVE_USE_TRASH=false` y con `RCLONE_DRIVE_USE_TRASH=false`, los dos van a la papelera, con el mismo `ID` y SHA-256. `-vv` confirma que rclone leía las variables |
| ¿Sigue ocupando espacio? | **sí**: `about` da el mismo `used` y `free`; solo sube `trashed` en 200 MB. Igual 20 s después |
| ¿Deja de salir en el listado? | sí, en la primera consulta tras la orden |
| Repetir la orden sobre el mismo archivo | código 4, `object not found` |
| Dos con el mismo nombre | código 0 y se va **uno solo**, sin decir cuál; el otro sigue visible. Una segunda orden se lleva el otro |
| ¿Se restaura con `drive.file`? | sí: `rclone backend untrash <remoto>:<carpeta>`, código 0, con el mismo `ID` y SHA-256 |
| Restaurar un solo archivo por su ruta | no: código 3, `directory not found`. `untrash` recorre la carpeta entera y sus subcarpetas |
| Restaurar cuando ya se ha vuelto a subir otro con ese nombre | **quedan dos con el mismo nombre**, lo que detiene `push` y `pull` |

Consecuencias para la parte B:

- La papelera sirve como estaba previsto. `mcc` debe escribir siempre `--drive-use-trash=true` y no dar el espacio por liberado:
  se libera cuando Miguel vacía la papelera o Drive borra lo que contiene.
- `deletefile` va por nombre y no mira huellas: volver a listar y comprobar justo antes (11.4 y 11.13) es imprescindible.
- `restore` debe subir la copia local, como ya dice la historia. `untrash` por carpeta podría devolver archivos que nadie pidió. Si
  Miguel restaura desde la web un vídeo que ya se volvió a subir, quedará repetido y tendrá que quitar uno.

**Sin medir:** restaurar desde la web, el plazo de 30 días de la papelera y `use_trash = false` escrito en `rclone.conf`: según la
documentación pesa menos que las variables probadas. En esa lista de prioridades, lo único por encima de la opción es un parámetro
dentro del nombre del remoto (`mccdrive,use_trash=false:`); `project set-sync` ya
rechaza ese nombre con `SYNC_REMOTE_INVALID` (no probado con un `project.yaml` editado a mano).

En la papelera quedan `cfg.bin` y `env.bin`, de 1 MB, de la última medida; en `mcc-spike-sp5/papelera` siguen los archivos
restaurados.

**Antes del primer uso real de `mcc sync cleanup`:** ya medido (fila de la tabla): la opción manda sobre `use_trash = false`.
Un nombre de remoto con parámetros (`mccdrive,use_trash=false:`) escrito a mano en `project.yaml` no llega a rclone: la orden
comprueba el remoto con `check_type`, que solo acepta un nombre que rclone liste como `drive`. Falta la primera limpieza real,
que decide Miguel.

- 2026-12-27 — Historia 9.6, segunda parte: hook `paid_guard.py` y `allow-mcp` (**pendiente de la PO y del
  arquitecto**). Miguel dio el sí para tocar `.claude/hooks/`, `.claude/settings.json` y `CLAUDE.md`.
  - **Nombres.** Además de los de `mcp_servers` y el `id`, se reconoce el nombre tras `claude_ai_` o `plugin_…_`
    (conectores y plugins). Una herramienta gratuita se compara exacta: una parecida pide permiso.
  - **Aprobación.** Con `cost.estimate: unknown` cada permiso pide además el sí de Miguel, como `generate`
    (E09-REQ-06.1). El sujeto del presupuesto es `mcp:<id>:<herramienta>`.
  - **ABIERTO PARA MIGUEL: el tope no es un límite técnico.** En una herramienta MCP, `mcc` no puede medir ni topar
    el coste real de la llamada: el tope de `allow-mcp` es lo que se **cuenta** como gastado, y la llamada puede
    costar más. Por eso se rechaza un tope menor que 1 unidad.
  - **ABIERTO PARA LA PO Y EL ARQUITECTO.** La aprobación propia solo se exige con `cost.estimate: unknown`; falta
    decidir si en un MCP debe exigirse siempre.
  - **Gasto.** Se liquida como supuesto (`assumed`): nadie dice a `mcc` lo que costó (`SPEND_ASSUMED` en `status`).
  - **Carpeta del permiso.** El hook busca `MCC_STATE_DIR` en la variable, `config.toml` y el valor por defecto, y
    `allow-mcp` rechaza una ruta relativa. No ve la variable puesta dentro de la orden
    (`MCC_STATE_DIR=/x mcc integrations allow-mcp …`): gasta, deja el permiso en `/x` y el hook no lo encuentra.
  - **Qué comprueba del permiso.** `schema_version`, integración, herramienta y hora. No comprueba `project_id`: el
    hook no sabe en qué proyecto se trabaja, así que el permiso de un proyecto sirve a la llamada siguiente sea de
    cual sea.
  - **Órdenes que pasan aunque citen un sitio:** las palabras de `mcc` (también con `uv run` o
    `python -m mcc.cli.wiring`) y los argumentos de `git commit`. El heredoc de un `cat` sin tubería, de `mcc` o de
    `git commit` es dato solo si **todas** las órdenes de la línea están en esta lista: `cat`, `cd`, `echo`, `ls`,
    `mkdir`, `printf`, `true`, `mcc` (o `.venv/bin/mcc`, `uv run mcc`), `gh pr`, `gh issue` y `git` (solo con `-C`)
    `add`, `branch`, `checkout`, `commit`, `diff`, `fetch`, `log`, `push`, `show`, `status` o `switch`. Con
    cualquier otra en la línea se bloquea, también si no tiene que ver con el archivo escrito.
  - **Heredoc sin comillas:** lo que sustituye (`$(…)`, acentos graves) se revisa como una orden, lo lea quien lea.
  - **Líneas continuadas:** se lee la orden de dos formas (quitando toda `\` al final de línea, como el hook de git,
    y como bash, que no las une en comentarios ni en heredocs con comillas) y basta que una llame para bloquear.
  - **Se bloquea de más** (aceptado): un sitio como `my-api.elevenlabs.io`, y `git log --grep=<sitio>` o
    `git tag -m` con el sitio: solo `git commit` exime sus argumentos.
  - **Lista ilegible:** además de sus MCP, se bloquean las órdenes que nombren un sitio con el `id` (`<id>.xx`,
    salvo extensiones de archivo como `.py` o `.yaml`). Una integración `metered` sin `guard.json` cuenta igual.
  - **Sin la carpeta `integrations/`** el hook no sabe nada y bloquea `Bash` y los MCP.
  - **Limpieza.** `allow-mcp --execute` borra los permisos usados o caducados de más de un día.
  - **Límites.** No es una barrera contra quien quiera saltársela (puede escribir el permiso a mano o montar la
    dirección en variables). Solo mira `Bash` y `mcp__…`: no otras herramientas que ejecutan órdenes o descargan
    webs. Tampoco ve lo que se ejecuta solo: un heredoc que sobrescribe un archivo ya ejecutable (un hook de git) y
    un `git commit` en la misma línea pasan. Higgsfield pasa hasta que la historia 5 añada su carpeta. Un `grep` o un `--body` entrecomillado que cite
    un sitio de pago se bloquea: se busca con las herramientas de lectura.

- 2026-12-28 — Historia 6.6, parte B, paso 2: entender las marcas sin quitar nada (**pendiente de que el arquitecto
  confirme** lo añadido a contracts-outline.md). Lo que la historia no decía:
  - `subject_id` es la ruta, `from` el vídeo y `to` la huella. El evento tiene además `remote`, opcional (ver abajo).
    Ninguna orden escribe la marca todavía.
  - Solo se marcan vídeos de `videos/<vídeo>/renders/`: una línea de `events/` no puede retener un manifiesto, un
    registro ni un original. Una línea incompleta o mal formada no marca nada.
  - «El último» es el de `at` más reciente y, a igualdad, el `event_id` mayor. Con relojes desajustados entre máquinas
    puede ganar el que no era.
  - `status`, `push`, `pull`, `resolve` y `cleanup` leen los `events/` de los dos lados. De la nube solo se lee el
    registro que aquí falta o es distinto y del que la copia de aquí no es una continuación; si no se puede leer, la
    orden falla. Un registro excluido (con forma de clave o copia de conflicto) no se lee. Uno de más de 64 MiB hace
    fallar la orden: cortarlo podría perder la marca o su anulación.
  - `cleanup` da `cloud_cleaned` al vídeo del que ya no queda nada en la nube. Si quedan archivos (una limpieza
    cortada), lo recomienda con esos; el publicado que ya se quitó sigue valiendo como prueba.
  - El aviso de E06-REQ-11.10 es `RENDER_NOT_IN_CLOUD`, y sale cuando el `video.json` del vídeo va en el plan.
- 2026-12-28 — Historia 6.6, parte B, paso 2, tras la revisión independiente.
  - **Decisión de la PO:** la marca vale solo para el remoto donde se limpió. El evento lleva `remote`, el valor de
    `sync.remote` del proyecto, que es el que AD-12 usa para ignorar la base al cambiar de remoto. Una marca de otro
    remoto, o sin él, no cuenta. `event.schema.json` gana el campo opcional `remote`; `schema_version` no sube (AD-8).
    El texto se compara tal cual: escribir el mismo sitio de otra forma deja de contar la marca y el archivo se vuelve
    a subir, que no pierde nada.
  - `push` avisa con `CLOUD_CLEANED_NOT_PUSHED` siempre que deja aquí un archivo marcado.
  - **Límite aceptado:** quien pueda escribir en la carpeta de Drive y conozca la huella exacta de un render que nunca
    se subió (y la ruta y el remoto) puede poner en `events/` de la nube una línea falsa que haga que no se suba. El
    render se queda en local, sale en `not_pushed` y con aviso. Es el mismo riesgo ya aceptado con
    `SYNC_PERMISSIONS_CHANGE`.
  - **Pendiente, sin construir:** una máquina atrasada hace un `rclone cat` por cada registro que le falta en cada
    orden que mira, hasta que lo baja.
  - **Pendiente para los pasos siguientes:** cada evento nuevo de una ruta debe llevar un `at` posterior al último de
    esa ruta, también si el reloj de la máquina va atrasado; si no, puede no ganar.
- 2026-12-28 — Historia 6.6, parte B, paso 3: `mcc sync restore` (**pendiente de que el arquitecto confirme** lo añadido
  a contracts-outline.md). Lo que la historia no decía:
  - Se recuperan los renders con marca vigente del remoto actual de cada `--video`. El vídeo tiene que estar en el
    proyecto y en esta máquina (`VIDEO_NOT_FOUND` si no).
  - Un vídeo sin marcas no es un error: plan vacío y código 0. Así repetir la orden acabada no falla. La «huella marcada»
    de E06-REQ-11.15 es la de la copia local (`RENDER_CHANGED`).
  - Lo que la nube ya tiene con la huella marcada anula la marca sin subir, también si aquí no hay copia. Con otra huella
    o el nombre con otras mayúsculas es `SYNC_CONFLICT`, también si ese contenido es el de aquí.
  - Se niega todo lo que detiene a `push` entero: conflicto en `project.yaml`, `events/` o `spend/`, nombre repetido en la
    nube o carpeta ausente. Un conflicto en otro archivo del vídeo no impide recuperar su render.
  - `--source` se pide solo con `--execute`; el plan y sus errores no lo necesitan. El evento sale con actor `owner`.
  - Sirve en cualquier máquina: no mira `MCC_HOST_ROLE`.
  - No sube el registro: viaja con el siguiente `push`. Si el archivo está en la nube, la marca ya no cuenta.
  - Si el evento no se puede escribir, la orden falla (`CONTENT_ROOT_NOT_WRITABLE`), al contrario que en otros cambios
    con historial: sin él la marca seguiría vigente. Repetirla no vuelve a subir.
  - El evento dice al menos un microsegundo más que la marca que anula. La orden de papelera tiene que hacer lo mismo
    respecto al último evento de la ruta.
  - `docs/sync-guide.md` aún no existe (es de la historia 5): la orden queda sin guía.
- 2026-12-28 — Historia 6.6, parte B, paso 3: cambios tras la revisión independiente:
  - El `--source` de `sync restore` y `sync resolve` es una sola línea: con caracteres de control o de formato, o con una
    clave tal como la escribiría el historial (JSON), es `USAGE_ERROR` y no se repite.
  - Con un conflicto que detiene `restore` entero, `details.paths` son las rutas que chocan y la pista remite a
    `mcc sync status`.
  - Una marca sin subida (`unmark`) que ya no está en la nube al anotarla sigue siendo `SYNC_VERIFY_FAILED`, sin hablar
    de una subida ni de `_versions/`.
  - Un render que es una tubería o un dispositivo sale como `linked_path` (`PATH_OUTSIDE_PROJECT`), no como clave.
  - `VIDEO_NOT_FOUND` de `restore` lleva en `details.unread` por qué no se ha podido leer lo demás.
  - Un evento de marca o de anulación fechado a menos de un día de la primera o la última fecha posible no cuenta.
- 2026-12-28 — Historia 6.6, parte B, paso 4: `mcc sync cleanup --video`, la papelera (**pendiente de que el arquitecto
  confirme** lo añadido a contracts-outline.md). Lo que la historia no decía:
  - **Dos eventos por archivo.** E06-REQ-11.7 pide anotar y subir antes de quitar, y `sync.cloud_cleaned` no debe decir
    quitado lo que aún no se ha visto quitado. Antes se anota `sync.cloud_cleanup_started` (nuevo; marca igual, así que
    solo cuenta si el archivo falta en la nube) y se sube el registro; después, `sync.cloud_cleaned`, con un `at`
    posterior. Un corte entre los dos deja el archivo marcado. El segundo evento viaja con el siguiente `push`.
  - Un intento que no llega a quitar el archivo deja su primer evento. No tiene efecto mientras el archivo siga en la
    nube; si después se borra a mano, se verá como `cloud_cleaned` y no como borrado.
  - Con un vídeo de la lista sin recomendar no hay plan ni se quita nada de los demás. Uno ya quitado entero no es un
    error: así se repite la misma lista.
  - Se para en el primer archivo que no se puede quitar. Tras un error de rclone, si el listado dice que ya no está, se
    anota como quitado y se sigue.
  - `--source` dice en el evento qué mensaje confirmó la lista; el actor es `owner`. `--actor schedule` se rechaza. No
    hay firma que pedir: E10 aún no la construye. La pausa del almacén no impide limpiar.
  - El plan se puede ver en cualquier máquina; ejecutar, solo en una declarada `local`.
  - No hay tope de archivos por ejecución: la lista es la que Miguel confirma.
  - El plan y `data.pending` van enteros, sin paginar.
  - `docs/sync-guide.md` sigue sin existir (historia 5): la orden queda sin guía.
  - **Sin medir:** la orden no se ha ejecutado contra Drive real; los tests usan el rclone falso, que imita lo medido en
    la [papelera de Drive](#papelera-de-drive-ampliación-de-sp-5-2026-12-28).
- 2026-12-28 — Historia 6.6, parte B, paso 4: cambios tras la revisión independiente (**pendiente de que el arquitecto
  confirme** lo añadido a contracts-outline.md):
  - Tras subir el registro se juzga otra vez la lista entera con lo que se ve entonces: si ya no se recomienda algún
    vídeo o el `plan_id` es otro, no se quita nada. Y cada archivo tiene que tener marca vigente con su huella; si un
    evento fechado después de la nueva la anula, `SYNC_VERIFY_FAILED` sin quitar nada.
  - **Límite:** lo que cambie después de esa segunda lectura y antes de cada `deletefile` (una publicación programada en
    otra máquina, un nombre repetido en otra carpeta, un `sync.cloud_restored` de otra máquina) solo lo cubren el
    relistado previo de la carpeta de ese archivo y la comprobación local (su vídeo, el proyecto y la copia).
  - **Límite de la nube:** `deletefile` va por nombre. Si otra máquina reemplaza el archivo entre el relistado y la
    orden, va a la papelera el contenido nuevo y se anota la huella antigua.
  - La copia local se relee también después de cada `deletefile`. Si falta o ha cambiado, la orden se para con
    `RENDER_CHANGED` y dice que la única copia está en la papelera de Drive; el `sync.cloud_cleaned` se anota igual.
  - Al repetir la orden con `--execute`, un archivo que falta en la nube y solo tiene `sync.cloud_cleanup_started` se
    anota como `sync.cloud_cleaned`, sin llamar a `deletefile`. También si quien lo quitó fue una mano en Drive después
    de un intento fallido: ya salía como `cloud_cleaned`.
  - `data.changed` es `true` en cuanto se añade algo al historial, aunque no se quite ningún archivo.
  - Los avisos de lo que no se ha podido leer y de las variables de rclone ignoradas van también en los errores
    posteriores al listado; `CLEANUP_NOT_ALLOWED` lleva por eso `data.warnings`.
- 2026-12-28 — Historia 10.2 (biblioteca), paso 1: servidor del panel. **Pendiente de que el arquitecto confirme** las
  dependencias de desarrollo y lo añadido a contracts-outline.md. Lo que la historia no decía:
  - **Dependencias.** En marcha: `hono`, `@hono/node-server`, `react` y `react-dom`. De desarrollo: `typescript` 6
    (`typescript-eslint` aún no admite la 7), `vite`, `@vitejs/plugin-react`, `vitest` con `@vitest/coverage-v8`,
    `eslint`, `@eslint/js`, `typescript-eslint`, `prettier`, `json-schema-to-typescript`, `jsdom`,
    `@testing-library/react`, `@testing-library/dom` y los tipos de Node y React. Versiones exactas, con
    `ignore-scripts` en `dashboard/.npmrc` (lo respeta también el `npm ci` de `frontend-ci.yml`).
  - **Trabajos de la CI y `factory.yml`:** van en otra PR, que fusiona Miguel. Hasta entonces la CI no ejecuta los tests
    del panel.
  - **Los tests de contrato van aparte** (`npm run test:contract`): `test:coverage` no necesita Python, así que sirve en
    `frontend-ci.yml`; `make dashboard` ejecuta los dos.
  - **Órdenes admitidas:** `GET /api/projects` (`project list`, sin paginar) y `GET /api/videos` (`video list`, con
    `project` obligatorio, `limit` y `cursor`). Las cuentas del proyecto (E10-REQ-01.2) llegan con la pantalla.
  - **Errores del panel:** con la forma del sobre, `command: "panel"` y códigos propios (`FORBIDDEN_HOST`,
    `FORBIDDEN_ORIGIN`, `SESSION_EXPIRED`, `LINK_REFUSED`, `BAD_REQUEST`, `MCC_UNAVAILABLE`, 503; `MCC_TIMEOUT`, 504;
    `MCC_BAD_OUTPUT`, 502; `PANEL_FAILED`). No son códigos de `mcc`.
  - **Código de salida:** el sobre no lo lleva; va en la cabecera `X-MCC-Exit-Code`.
  - **Enlace de entrada:** el token va tras `#`, que no llega a ningún servidor. Solo se escribe en la terminal si no
    se puede abrir el navegador, para que no quede en la salida de quien arranque el panel.
  - **`mcc` que se lanza:** el de `.venv/` del repositorio, no el primero del `PATH`. Recibe solo `PATH`, `HOME`,
    carpetas y ajustes `MCC_*`; ninguna credencial.
  - Una petición que el adaptador HTTP no entiende (una barra invertida, un `Host` imposible) recibe un 400 vacío, sin
    llegar al panel.
- 2026-12-29 — Historia 10.2, paso 1: cambios tras dos revisiones independientes, y la CI del panel.
  - **La PR incluye la CI y `factory.yml`** (rutas protegidas), con el permiso de Miguel del 2026-12-25, «solo lo que
    pide la historia»; la fusiona él. Sustituye a lo dicho antes de que irían en otra PR. Añade el componente
    `dashboard`, los trabajos `dashboard` (`frontend-ci.yml@v1`) y `dashboard-e2e` (`make dashboard`), la salida
    `dashboard` de `ci_changes.py` y sus dos saltos en `check_gate.py`. Un cambio en `dashboard/` sigue ejecutando
    también los demás trabajos, como toda ruta que ninguna regla conoce.
  - **Enlace de entrada:** ya no va como argumento del programa que abre el navegador (se ve en `ps`, también para
    otros usuarios), sino en un HTML temporal 0600, en una carpeta 0700, que se borra al canjearlo, a los 60 s o al
    cerrar el panel. Sin medir: un navegador que no pueda leer el directorio temporal (empaquetado con su propio
    aislamiento, en Linux) no llegará al panel, y el enlace no se escribe si el abridor dice que ha ido bien. El panel
    espera al abridor 3 s como mucho: si falla después, tampoco lo escribe.
  - **Riesgo residual, para el arquitecto y Miguel:** al arrancar se comprueba que nadie contesta en `[::1]:<puerto>`,
    pero el panel solo escucha en `127.0.0.1` (E10-REQ-09). Otro programa puede ocupar `::1` **después** del arranque y
    recibir lo que el navegador pida a `localhost`, incluida la cabecera con el secreto de una página ya abierta.
    Opciones: escuchar también en `::1` (cambia E10-REQ-09) o dejar de usar `localhost` (rompe la clave de acceso de la
    historia 4).
  - **Riesgo residual:** un *service worker* dejado en el puerto por otro programa se da de baja cuando el navegador
    busca su versión nueva; hasta entonces puede servir la primera carga. No se envía `Clear-Site-Data: "storage"`
    porque borraría también el `sessionStorage` del panel.
  - **Errores nuevos del panel:** `PANEL_BUSY` y `CANCELLED`. **Dependencia de desarrollo nueva:**
    `eslint-plugin-react-hooks` 7.1.1, pendiente de que el arquitecto la confirme con las demás.
- 2026-12-29 — Historia 10.2, paso 2: biblioteca, tokens y pruebas en navegador.
  - **De la PO.** Sin archivo de letra: se usa la pila del diseño por nombre, con `system-ui` de reserva, porque
    `media-guard` rechaza un `.woff2`. **Pendiente:** decidir de dónde salen los archivos de Atkinson Hyperlegible.
  - **De la PO.** «Programado» y «Publicado» no salen: ninguna orden de `mcc` los da y `video list` no cambia más en
    esta historia. **Pendiente para la historia 10.4**, que no debe dar por hecho que la biblioteca los enseña.
  - **Estados**, como en el README del diseño: `idea` y `script`, Borrador; `production` y `render`, Cambiándose;
    `review`, En revisión; `approved`, `rejected` y `archived`, Aprobado, Rechazado y Archivado.
  - **Filtro por estado:** en la página. Al elegir un estado se cargan antes las páginas que falten, así que no oculta
    vídeos; los números («Todos (8)») solo salen cuando están todos cargados. La API no gana `status`.
  - **Cuentas:** dos rutas nuevas, `GET /api/project` y `GET /api/account`. Su `data` sale recortado, como el de las
    demás (abajo, cambios tras la revisión).
  - **Color y letra:** el color va con la cuenta, en el orden en que aparece en los proyectos (la primera, el color 1),
    y solo hay dos; la letra (A, B…) es la posición del proyecto. Cambian si se crea un proyecto que ordene antes.
    **Pendiente para el arquitecto:** guardar color y letra, si hacen falta fijos.
  - **Menú:** «Por decidir» y «Conversación» están, apagados, con «No disponible aún». Sin contador.
  - **Diferencias con el diseño.** La tarjeta no se pulsa (no hay pantalla de vídeo hasta la historia 10.3) y no tiene
    «Abrir»; en lugar de miniatura lleva un hueco, porque ninguna orden da una imagen; añade el tipo, que pide
    E10-REQ-01.1; sin render dice «Sin versión todavía», texto que el diseño no tiene. Tampoco tiene texto para el aviso
    de `mcc` («Aviso al leer la biblioteca»), para un filtro sin vídeos ni para un almacén sin proyectos. El error de
    una orden enseña además el mensaje, la pista y el código de salida (E10-REQ-01.8), y el de `video list` sale bajo
    el selector.
  - **Pendiente:** «Para volver a entrar, abre otra vez el icono del panel» describe el icono de la historia 10.7;
    hasta entonces se arranca con `npm start`.
  - **Dependencias de desarrollo nuevas, pendientes de que el arquitecto las confirme:** `@playwright/test` 1.63.0,
    `playwright-core` 1.63.0 (fijado para que `@axe-core/playwright` no instale otra versión) y
    `@axe-core/playwright` 4.14.1 (con `axe-core` 4.14, licencia MPL-2.0). Ninguna ejecuta guiones al instalar.
  - **Icono:** `src/web/public/icon.svg`, texto, para que Chrome no pida un `/favicon.ico` que el panel rechaza.
  - **CI:** `dashboard-e2e` instala ffmpeg y usa el Chrome de la imagen (`MCC_E2E_CHROME`), como `studio`; no se
    descarga ningún navegador. Permiso de Miguel para `ci.yml` en esta historia, «solo lo que pide». El test de
    `tests/unit/test_ci_changes.py` que fija los pasos del trabajo sigue exigiendo la lista exacta, con esos dos.
- 2026-12-29 — Historia 10.2, paso 2: cambios tras la revisión independiente.
  - **`data` recortado en el servidor.** Cada ruta tiene en `src/server/orders.ts` la lista cerrada de campos de `data`
    que salen: los que la página enseña (la lista, en contracts-outline.md). El resto del sobre no cambia, así que
    `error.message`, `error.details` y los avisos de `mcc` pueden seguir llevando rutas del disco.
  - **Cuentas sin leer.** Si falla `project show` o `account show`, ese proyecto dice «Cuentas sin leer», sin letra ni
    color, y ningún proyecto tiene color hasta que se lean todas las cuentas. Salen todos los fallos, cada uno con
    «Proyecto <nombre>» o «Cuenta <id>».
  - **En pausa:** el aviso del diseño, sin «Reanudar el proyecto», que cambia cosas: **llega con la historia 10.4**. Si
    el proyecto no tiene cuentas o no se han leído, se omite la frase que las nombra.
  - **Pendiente:** el estado «sin nube» de `states.md` y su botón.
  - El filtro pide lo que falta con `limit=500`. El proyecto elegido se guarda en `sessionStorage`. Hasta 300 px de
    ancho (un móvil al 200 %) el menú va en dos filas al final de la página, sin quedarse fijo, y no sale el hueco de
    la miniatura.
  - **Pendiente del visto bueno del dueño**, textos propios de la pantalla que el diseño no tiene: «Sin versión
    todavía», «Aviso al leer la biblioteca», «No hay vídeos en ese estado.», «Todavía no hay ningún proyecto.»,
    «Cuentas sin leer», «Cargando…» (en «Volver a intentar», «Probar ahora» y «Cargar más»), y «Proyecto <nombre>» y
    «Cuenta <id>» en el aviso de cuentas.
  - **Decisión abierta, antes de la historia 10.4:** el color fijo por cuenta. Hoy se da por orden de aparición y solo
    hay dos tonos; el diseño lo lleva al botón de aprobar.
- 2026-12-29 — Historia 10.3, parte de `mcc`: fecha y cadencia de una versión.
  - **Supuesto de la historia, pendiente de que el arquitecto lo confirme:** los campos nuevos de `asset resolve` y la
    retirada del proxy.
  - `mcc asset resolve` añade `created_at` y `frame_rate`, leídos de `renders/vNNN.json` (`frame_rate` o, si no está,
    `fps`) con las mismas guardas que el render: dentro de `renders/`, sin seguir enlaces y solo archivos corrientes.
  - Son `null` en un render importado y ante una procedencia ausente, ilegible, de más de 256 KiB, de otro
    `render_id` o con un valor que no sea una fecha ISO 8601 con zona o una cadencia exacta de 1 a 240. Un
    `frame_rate` presente pero inválido no recurre a `fps`. No hay códigos ni avisos nuevos.
  - No se crea `vNNN-proxy.mp4`: los renders salen en H.264 y el panel sirve el propio render. La estructura del
    almacén de la arquitectura aún lo nombra en `renders/`: se deja hasta que el arquitecto confirme que sobra.
  - **Para la parte del panel:** la cadencia se calcula como `num/den`; nunca con `Number(texto)`, que da `NaN` con
    `30000/1001`.
- 2026-12-29 — Historia 1.13, contrato común (cambio de reglas, lo aprueba Miguel):
  - La fase, el objetivo y lo que la frena van en [estado.md](estado.md); los OKR siguen solo en la iniciativa.
  - Las cuatro fases y el objetivo de monetizar, que no estaban escritos en el repositorio, los confirma Miguel. También
    el orden: terminar el reproductor (10.3) y después publicar (E05).
  - `factory.yml` declara en `contract` dónde está cada cosa. Lo lee el comprobador de project-builder.
  - `pr-policy` ejecuta `scripts/protected_paths_guard.py`: una ruta protegida solo cambia si la historia de la PR la
    nombra. Se comprueba en la CI y no con un permiso de Claude Code porque aquí integra un agente.
  - De `pyproject.toml` solo se protegen los contratos de import-linter. Las PR de versión y de dependencias que abren
    sus robots quedan fuera, como en la política de PR.
- 2026-12-29 — Historia 10.3, parte del panel: vídeo, versiones y `/media`. **Pendiente de que el arquitecto confirme**
  lo añadido a contracts-outline.md.
  - **Versiones:** `GET /api/videos/:id?project=<p>`, el nombre que ya tenía el contrato. La marca «Aprobada» es el
    render de `approval` de `video.json`: el panel no comprueba si una revocación la ha anulado. Con las reglas de
    `mcc`, una final nueva retira la aprobación, así que «Aprobada» y «Última final» caen hoy en la misma versión.
  - **Topes de las versiones:** un `render_id` de `video.json` solo llega a los argumentos de `mcc` si tiene la forma de
    los de `mcc`. Se leen la fecha y la cadencia de las 20 versiones más nuevas; las demás salen sin ellas y con un aviso.
  - **Pendiente:** que `video show` dé `created_at` y `frame_rate` de cada render, para no lanzar un proceso de `mcc` por
    versión (es de `src/mcc/`; necesita su historia).
  - **Cookie de medios:** `mcc-media-<puerto>`, porque las cookies no distinguen puertos. Se emite solo al crear la
    sesión. **Riesgo residual:** otro servidor de este ordenador, en otro puerto, puede recibirla si la página de Miguel
    le pide algo bajo `/media`; con ella solo se leen renders cuyo identificador ya se conozca, mientras dure la sesión.
  - **Qué se sirve:** solo `.mp4` (el `Content-Type` es fijo). Un archivo cambiado corta la conexión; se compara
    dispositivo, inodo, tamaño, `mtime` y `ctime` en nanosegundos antes de enviar cada trozo de 256 KiB. No se recalcula
    la huella, así que un cambio anterior a la primera petición se sirve como está. Un render retirado de `video.json`
    que siga en disco se sirve hasta que cambie el archivo o se cierre el panel.
  - **Tope de envíos:** 16 cuerpos a la vez, para no acumular archivos abiertos; el siguiente recibe 503 `PANEL_BUSY`
    con `Retry-After`, también con `HEAD`.
  - **Errores nuevos del panel:** `MEDIA_NOT_FOUND` y `MEDIA_REFUSED`. Excepción a lo dicho en la historia 10.2: en
    estas respuestas no pasa el sobre de `mcc`, que puede nombrar rutas. Lo que `mcc` escriba en `stderr` al fallar sin
    sobre sigue yendo a la terminal, como en las demás órdenes.
  - **Pendiente del visto bueno del dueño**, textos del servidor que el diseño no tiene: «No se ha podido leer el
    archivo de la versión <n>.», «Solo se lee el archivo de las 20 versiones más nuevas: las demás salen sin fecha ni
    cadencia.», y los de `MEDIA_NOT_FOUND` («El proyecto no tiene esa versión.») y `MEDIA_REFUSED` («El panel no puede
    servir ese archivo.» y «Pide al agente que lo revise.»).
  - **Fotograma:** el que se ve es `floor(t * num / den)`; para moverse se va al principio del nuevo más 0,1 ms, para
    que el redondeo del navegador no enseñe el anterior. El segundo se corta a milésimas, no se redondea. Desde el final
    del vídeo se cuenta como si se viera el último fotograma.
  - **Navegación:** la historia del navegador, con la misma dirección; «atrás» vuelve a la biblioteca, que sigue como
    estaba, y una recarga se queda en el vídeo.
  - **Diferencias con el diseño.** El reproductor usa los controles del navegador (sin «Reproducir» propio, ni barra de
    instante). No salen la tira de imágenes, la entrada y la salida, «Repetir tramo» (historia 5), «Comprobaciones», la
    barra de decidir, las notas por estado del vídeo, «Ver el título entero» ni el aviso de versión nueva. Cada versión
    enseña además fecha y hora y las marcas «Aprobada» y «Última final». La tarjeta de la biblioteca gana «Abrir».
  - **Otra diferencia con el diseño:** el diseño rotula cada versión con su motivo (por ejemplo, «Voz nueva»); la página
    solo dice «Final» o «Prueba», porque ninguna orden da el motivo.
  - **Vídeo que no carga:** la página pide las cabeceras (`HEAD`) del archivo. Si llegan, dice que este navegador no lo
    puede abrir; si no llegan, o el fallo es de red, solo que no se ha podido cargar. En los dos casos se puede volver a
    intentar.
  - **Pendiente del visto bueno del dueño**, textos de la página que el diseño no tiene: «Volver a la biblioteca»,
    «Aprobada», «Última final», «Sin fecha», «Prueba», «No se ha podido cargar la versión <n>.», «No se puede reproducir
    la versión <n>.», «Este navegador no puede abrir su archivo.», «Las demás versiones siguen aquí.», «Volver a
    intentar» en el reproductor, «Este vídeo todavía no tiene ninguna versión.», «Cuando el agente monte una, la verás
    aquí.», «Esta versión no guarda su cadencia: no se puede avanzar fotograma a fotograma.», «No se ha podido leer el
    vídeo» y «Aviso al leer el vídeo».
- 2027-01-01 — Historia 10.4, servidor del panel: decidir, impedimentos y cambios. **Pendiente de que el arquitecto confirme**
  lo añadido a contracts-outline.md.
  - **De la PO, orden cambiado:** la historia pone primero la firma con huella en `mcc` y después el panel. La firma espera al
    spike 10.1, que necesita a Miguel. Se construye antes la segunda parte, que no depende de ella: cola, aprobar, rechazar,
    impedimentos y cambios. La historia sigue abierta hasta E10-REQ-03.8 a 03.16. Mientras tanto ningún proyecto exige
    firma, así que aprobar en el panel vale lo mismo que `--by owner` en la CLI: bajo palabra.
  - **Dato nuevo para esa firma:** la historia cuenta con el Touch ID de un Mac y Miguel prefiere ahora un PC con Linux. El
    spike 10.1 tiene que probar allí qué puede verificar a la persona en `localhost`.
  - **Origen de la aprobación:** `panel`, fijo. Quien llama no lo elige.
  - **Doble pulsación:** se comparte la respuesta mientras la orden está en marcha. Después, repetirla llega a `mcc`, que la
    rechaza porque el vídeo ya no está en `review`.
  - **Una decisión no se corta** al cerrar la página, a diferencia de las lecturas: solo al cerrar el panel o a los 30 s.
  - **Motivo de un rechazo:** `mcc video reject` rechaza (código 2, `USAGE_ERROR`) el que parece llevar una credencial, sin
    repetirla. Antes lo guardaba en `video.json` y en el historial. Vale también para la CLI.
  - **Cambios:** se miran todos los proyectos con una sola orden. Lo que no está en `video.json` (una publicación, una pausa)
    no cambia `revision` y no se avisa.
- 2027-01-01 — Historia 10.4, pantallas: «Por decidir», confirmar, rechazar e impedimentos. Decidido por la PO:
  - **Los textos propios**, los que no están en el diseño, esperan el visto bueno de Miguel: los de
    `src/web/obstacles.ts`, los avisos de `Deciding.tsx` y «El panel no ve los cambios».
  - **Cuándo no se puede decidir:** sin conexión hasta que el panel ha vuelto a mirar, cuando `mcc` no dice qué cambia,
    mientras se relee el vídeo y mientras hay un cambio sin ver. Un cambio cierra la pregunta y no la vuelve a abrir.
  - **Aprobar pide además** que la versión en pantalla sea la última final y que se haya podido reproducir.
  - **Una respuesta perdida no es un fallo:** se dice «No se sabe si se ha aprobado», y se vuelve a leer el vídeo.
  - **Salir del vídeo no corta la orden:** su resultado se dice donde esté Miguel.
  - **Pendiente:** `mcc video reject` no recibe el render. Si llega una versión en los segundos que tarda en saberse, el
    rechazo queda anotado sobre ella. No publica nada; se cerraría con `--render`, como en `approve`.
  - **Sin construir todavía:** «Reanudar el proyecto», que cambia cosas y no está en esta historia.
- 2027-01-01 — Historia 10.5, primera parte: `mcc video trim`. **Pendiente de que el arquitecto confirme** lo añadido a
  contracts-outline.md. Decidido por la PO:
  - **Sin `mcc edl trim` todavía:** la historia lo pone en la misma parte, pero cambia un `edl.json` que aún no existe (historias
    7.9 y 7.10, que esperan a las pruebas 7.1 a 7.3 con Miguel). El recorte de un vídeo generado no depende de ellas. La historia
    10.5 sigue abierta hasta entonces.
  - **El fotograma más cercano** lo da `mcc.media.api.nearest_frame` (a medio camino, el siguiente). La 7.9 debe usar esa misma
    función y no otra.
  - **Ajustes de la imagen:** los que usa HyperFrames en el render final (H.264 `high`, CRF 15, sin fotogramas B). El sonido se
    guarda sin pérdida hasta igualar el volumen: se codifica una sola vez.
  - **Solo se recorta lo que dice cómo se hizo.** Una versión importada, o con la procedencia perdida, da `EVIDENCE_MISSING`.
  - **Un recorte que falla el control** no escribe `qa/quality.json`: ese archivo sigue hablando de la versión vigente.
  - **Turno:** el mismo que un render del vídeo. Si llega otra versión final mientras se recorta, gana ella (`RENDER_SUPERSEDED`).
  - **Cancelar:** un SIGTERM al grupo de procesos para también ffmpeg. Mientras se codifica no deja versión, y lo que quede en la
    carpeta de trabajo lo borra el siguiente recorte o render. Si llega justo al registrar, puede quedar un `vNNN.mp4` sin
    registrar, que la siguiente versión sustituye, o la versión ya guardada: el panel relee el vídeo después de cancelar.
  - **Límite de tiempo:** 5 minutos más 30 segundos por cada segundo de vídeo, como un render.
- 2027-01-01 — Historia 10.5, segunda parte: recortar desde el panel. **Pendiente de que el arquitecto confirme** lo añadido a
  contracts-outline.md. Decidido por la PO:
  - **De quién es un trabajo:** cada archivo lleva el puerto de su panel. En un puerto solo escucha uno, así que lo que no
    terminó y es de ese puerto está cortado. Con otro `MCC_DASHBOARD_PORT` no se ven los trabajos del primero.
  - **Un panel matado a la fuerza** (SIGKILL) puede dejar a su `mcc` acabando el recorte. El trabajo sale «a medias» solo mientras la
    versión recortada siga siendo la última final: si llegó a guardarse otra, se ve esa y no se dice que no se creó ninguna.
  - **Del sobre final** se guardan el número de la versión, el código de salida y el error; un mensaje con una ruta se cambia
    por «mcc no lo ha hecho.».
  - **Mientras se recorta un vídeo no se decide sobre él.** Lo demás del panel sigue igual.
  - **Solo se marca la última versión final** de un vídeo generado en revisión o aprobado. En las demás, en material real y en
    los otros estados no salen las marcas. El material real espera a `mcc edl trim` (7.9 y 7.10), y con él E10-REQ-04.8, 04.9 y la
    parte de 04.11 que enseña qué cambió en un montaje.
  - **Diferencias con el diseño:** no está la tira de imágenes sobre las marcas; las marcas se ponen también escribiendo
    `3.500` o `3,5`. Se añade la lista «Recortes», con los de los últimos 30 días de ese vídeo.
  - **Cancelar cuando el recorte ya se ha guardado** no lo deshace: el panel vuelve a leer el vídeo y solo dice «No se ha creado
    ninguna versión» si es así. Si la hay, avisa de la versión nueva.
  - **«Comprobando la calidad»** sale desde el 90 %, cuando `mcc` ya tiene la imagen.
  - **Pendiente del visto bueno del dueño**, textos que el diseño no tiene: «Escribe la entrada y la salida así: 0:05,000.», «Si lo
    recortas, tendrás que aprobarlo otra vez.», «El recorte espera su turno», «Cancelando…», «No se ha podido recortar», «No se sabe si
    se ha recortado», «Recorte de v<n>», «Recortes» y sus palabras («En marcha», «Espera su turno», «No se pudo», «Cancelado», «A
    medias») y «No se han podido leer los recortes».
