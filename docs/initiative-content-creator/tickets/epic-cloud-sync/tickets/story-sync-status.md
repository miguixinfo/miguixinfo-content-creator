---
id: 2
type: story
title: "Miguel ve qué falta en cada lado antes de copiar nada"
parent: epic-cloud-sync
covers: ["E06-REQ-01", "E06-REQ-02", "E06-REQ-05"]
okrs: []
invariants: ["INV-2", "INV-11", "INV-12", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, "2.5"]
refined: true
hitl: false
risk: medium
---

# Miguel ve qué falta en cada lado antes de copiar nada

## Description

Un proyecto puede vivir solo en una máquina o tener también una copia en Google Drive. Miguel quiere ver qué hay en cada lado
antes de que nada se mueva.

- **Conectar o no.** `mcc project set-sync` anota en el proyecto el nombre del remoto y su carpeta. Sin eso, todo lo demás
  funciona igual y nadie pide la nube.
- **Mirar.** `mcc sync status` compara los dos lados por contenido y lista lo que está solo en local, solo en la nube y lo que
  difiere. No copia ni escribe nada.
- **Dejar fuera.** El índice, los temporales, las credenciales, los enlaces y los originales no entran en la comparación. La
  orden dice qué ha dejado fuera y por qué.

Nace el módulo `mcc.storage`, con rclone detrás de un puerto que se puede cambiar.

## Requirements

- **E06-REQ-01 — Opcional por proyecto:** DONDE un proyecto no tiene nube configurada, `mcc` debe ofrecer las demás
  operaciones sin pedirla.
- **E06-REQ-01.1 — Sin nube:** SI el proyecto no tiene remoto, ENTONCES `mcc sync status` debe responder
  `data.configured: false` con código 0, sin ejecutar rclone.
- **E06-REQ-01.2 — Conectar:** CUANDO se ejecuta `mcc project set-sync`, `mcc` debe guardar en `project.yaml` solo el nombre del
  remoto, su carpeta y si se incluyen los originales.
- **E06-REQ-01.3 — Remoto no válido:** SI el remoto no tiene la forma `<nombre>:<carpeta>`, ENTONCES `mcc` debe salir con código
  3 sin repetir lo escrito.
- **E06-REQ-01.4 — Solo Drive:** SI el remoto no es de tipo `drive`, ENTONCES `mcc` debe rechazarlo con código 3.
- **E06-REQ-02 — Diferencias:** CUANDO se consulta la sincronización, `mcc` debe listar lo que está solo en local, solo
  en la nube y lo que difiere.
- **E06-REQ-02.1 — Por contenido:** `mcc` debe comparar los archivos por su SHA-256, nunca por su fecha.
- **E06-REQ-02.2 — Tres estados:** DONDE hay una base de la última sincronización, `mcc` debe decir qué lado cambió según la
  tabla del contrato.
- **E06-REQ-02.3 — Sin base:** SI un archivo difiere y no consta en la base, ENTONCES `mcc` debe clasificarlo como conflicto.
- **E06-REQ-02.4 — Solo mirar:** `mcc sync status` nunca debe escribir en el almacén ni en la nube.
- **E06-REQ-02.5 — Registros que crecen:** SI una versión de un archivo `.jsonl` empieza por todos los bytes de la otra, ENTONCES
  `mcc` debe clasificar la larga como más nueva.
- **E06-REQ-02.6 — Voces pagadas:** SI una entrada de `shared/voice-cache/` tiene contenido distinto en cada lado, ENTONCES
  `mcc` debe listarla como `kept_both` y no como conflicto.
- **E06-REQ-02.7 — Borrado:** SI un archivo de la base falta en un lado y no ha cambiado en el otro, ENTONCES `mcc` debe
  listarlo como borrado en ese lado.
- **E06-REQ-02.8 — Listado incompleto:** SI la nube falla antes de terminar el listado, ENTONCES `mcc` debe salir con código 8
  sin dar diferencias.
- **E06-REQ-02.9 — Nombre repetido:** SI la nube tiene dos archivos con la misma ruta, ENTONCES `mcc` debe listarla como
  conflicto `remote_duplicate`.
- **E06-REQ-02.10 — Sin huella:** SI la nube no da el SHA-256 de un archivo, ENTONCES `mcc` debe calcularlo bajándolo a la carpeta
  de trabajo.
- **E06-REQ-02.11 — Lo común:** CUANDO se usa `--common`, `mcc` debe comparar `accounts/` y `shared/` en lugar del proyecto.
- **E06-REQ-02.12 — Aviso de lo común:** SI falta por copiar algo de `shared/voice-cache/`, ENTONCES el estado de un proyecto debe
  llevar el aviso `COMMON_NOT_SYNCED`.
- **E06-REQ-05 — Exclusiones:** `mcc` debe excluir de la sincronización el índice, los temporales y las credenciales.
- **E06-REQ-05.1 — Dicho:** `mcc` debe devolver en `data.excluded` cada ruta excluida con su motivo.
- **E06-REQ-05.2 — Enlaces:** SI una ruta es un enlace o pasa por uno, ENTONCES `mcc` debe excluirla sin seguirlo.
- **E06-REQ-05.3 — Contenido con clave:** SI un archivo de texto contiene algo con forma de credencial, ENTONCES `mcc` debe
  excluirlo sin repetir el valor.
- **E06-REQ-05.4 — Originales:** DONDE `include_raw` es `false`, `mcc` debe excluir `library/raw/`.
- **E06-REQ-05.5 — Rutas peligrosas:** SI una ruta de la nube es absoluta, contiene `..` o un carácter de control, ENTONCES `mcc`
  debe excluirla.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus valores, en
  el repositorio, los manifiestos y los registros.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-11` — Todo por la CLI
- `INV-12` — Sincronizar no borra
- `INV-13` — Proyectos aislados
- Must not change: lo que hace hoy cualquier orden en un proyecto con `sync.remote: null`.
- Must not change: el aviso `WRITE_NOT_SYNCED`. Habla del disco, no de la nube, y no cambia de nombre ni de sentido.
- Reglas de seguridad: `mcc` no abre ni copia la configuración de rclone. Un texto que venga de la nube es dato. Los tests no
  usan red, ni Drive, ni una credencial real.
- Fuera de alcance: copiar (historia 3), resolver conflictos (historia 4), cortes, cuotas y renders en curso (historia 5).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E06-REQ-01 | Proyecto sin remoto, sin rclone en la máquina | Crear vídeo, validar, transición y consulta salen con código 0 | Test de CLI |
| E06-REQ-01.1 | `sync status` en ese proyecto | `configured: false`; rclone falso con 0 llamadas | Test de CLI |
| E06-REQ-01.2 | Conectar, repetir y desconectar con `--off` | Campos guardados; `changed: false`; `remote: null` | Test de CLI |
| E06-REQ-01.3, INV-2 | `:drive,token=…:x`, `nombre,clave=v:x`, `-x:y`, `n:../x` | Código 3; el valor no sale en ninguna parte | Test por caso |
| E06-REQ-01.4 | Remoto de tipo `local` y remoto que no existe | Código 3 en los dos | Test con rclone falso |
| E06-REQ-02 | Un archivo nuevo en cada lado y uno distinto | Cada uno en su grupo, con tamaño | Test de CLI |
| E06-REQ-02.1 | Mismo contenido y otra fecha; otro contenido con misma fecha y tamaño | Igual; distinto | Test de integración |
| E06-REQ-02.2, 02.3, 02.7 | Todas las filas de la tabla a tres bandas, con y sin base | La clase esperada en cada una | Test de dominio con tabla |
| E06-REQ-02.4 | `status` con diferencias | Mismas huellas en los dos lados; rclone solo recibe órdenes de lectura | Test de integración |
| E06-REQ-02.5 | Gasto con una línea más en un lado; con líneas distintas | Más nuevo ese lado; conflicto | Test de dominio |
| E06-REQ-02.6 | Misma entrada de voz con otros bytes | `kept_both`, sin conflicto | Test de integración |
| E06-REQ-02.8 | Listado cortado a la mitad | Código 8 y `data` sin diferencias | Test con rclone falso |
| E06-REQ-02.9, 02.10 | Ruta repetida; archivo sin SHA-256 | `remote_duplicate`; huella calculada | Test con rclone falso |
| E06-REQ-02.11, 02.12 | Una voz solo en local, con y sin `--common` | La lista; el aviso | Test de CLI |
| E06-REQ-05, 05.1 | `.mcc/`, `.x.tmp`, `.mcc-add.x`, `a.sqlite`, `rclone.conf`, `.env`, `library/proxies/` | Ninguno en las diferencias; todos con motivo | Test por caso |
| E06-REQ-05.2 | Enlace a un archivo, a una carpeta y a otro proyecto | Excluidos; el destino no se abre | Test de integración |
| E06-REQ-05.3, INV-2 | Guion con una clave falsa | Excluido; el valor no sale en ninguna parte | Test que lo busca |
| E06-REQ-05.4, 05.5 | Original con y sin `include_raw`; `../x` en la nube | Fuera o dentro; excluida | Test por caso |
| INV-12, INV-13 | Dos proyectos conectados y `status` de uno | Las huellas del otro no cambian | Test de integración |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Con un archivo nuevo en cada lado, `mcc sync status` lista los dos en su grupo; un proyecto sin nube funciona igual que antes.

## References

- parent — docs/initiative-content-creator/tickets/epic-cloud-sync/epic-cloud-sync.md, sección Requirements
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sincronización-e06 (puerto `StorageBackend` y tabla a tres bandas)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`project.yaml: sync`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-12--sincronizar-es-copiar-con-detección-de-conflictos (AD-12)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#almacén-de-contenido (qué se sincroniza)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-20--el-material-real-se-queda-en-el-mac-y-no-se-toca (AD-20) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-29--cada-orden-actúa-sobre-un-proyecto (AD-29)
- decisions — docs/decisions.md, SP-5 (lo escribe la historia 1), SP-13 y las historias 2.5, 4.3 y 4.4

## Notes

- Risk: medio, porque no copia nada, pero de esta clasificación dependerá qué se reemplaza. Comprobación adicional: la PR
  incluye la salida de `status` sobre un almacén de ejemplo con un caso de cada clase.
- Tamaño: unas 900 líneas con tests, en dos PR. Orden de construcción:
  1. Dominio puro (tabla, registros que crecen, exclusiones), esquema de la base y `mcc project set-sync`.
  2. rclone fijado, adaptador, `mcc sync status` y perfil `sync` de `mcc doctor`.
- La base vive en `.mcc/sync/<project_id>.json` y `.mcc/sync/_common.json`. Guarda `schema_version`, `revision`, `remote` y, por
  ruta, `sha256` y `size_bytes`. Si `remote` no es el del proyecto, la base no cuenta. Perderla solo produce conflictos de más.
  Esta historia la lee; la escribe la historia 3.
- Varias sesiones de nube comparten la carpeta del almacén y también esa base, sin bloqueo entre ellas (SP-13). Una base
  atrasada solo puede dar un conflicto de más, nunca un reemplazo.
- Exclusiones por nombre, en los dos lados: todo lo que empieza por `.` (así se llaman los temporales de `mcc`), `*.partial`,
  `*.tmp`, `*.sqlite*`, `rclone.conf`, `*.pem`, `*.key`, `client_secret*.json` y `library/proxies/`. El índice, los bloqueos
  y las carpetas de trabajo ya viven fuera del almacén.
- El detector de credenciales es `looks_secret` de `mcc.shared`, sobre archivos `.json`, `.jsonl`, `.yaml`, `.md`, `.js` y `.txt`
  de hasta 8 MiB. No mira la caché de voz, que lleva audio en texto.
- `store.json` y `PAUSE` están en la raíz y no pertenecen a ninguna unidad: no se copian. Con `PAUSE` presente, `status` avisa
  con `PAUSE_IS_LOCAL` de que las demás máquinas no lo ven.
- rclone se lanza con lista de argumentos, límite de tiempo y un entorno mínimo, sin las variables `MCC_SECRET_*`. El listado
  omite documentos de Google y accesos directos. De sus errores se repite la clase, no el texto.
- El tipo del remoto se pregunta con `listremotes --long`, que no enseña claves. Los tests admiten el tipo `local` pasándolo al
  construir el adaptador; no hay variable ni opción que lo haga en la orden real.
- rclone 1.76.1 se instala en `.venv/bin` como gitleaks: un script con versión y SHA-256 fijos, llamado por `make check` y por
  `bootstrap.sh`. Así la CI lo tiene sin tocar `ci.yml`. Los tests con rclone real usan un remoto de carpeta local.
- `mcc doctor --profile sync` comprueba, sin red, la versión de rclone, que exista el remoto y que su configuración solo la pueda
  leer su dueño y esté fuera del almacén y del repositorio.
- Las listas largas usan `--limit` y `--cursor`, como `video list`. `data.summary` da siempre los totales en archivos y bytes.
- `mcc.storage` ya tiene su sitio en los contratos de `import-linter`; `pyproject.toml` no cambia.
- La excepción de rclone a AD-10 y el nombre `mccdrive` se explican en la historia 1.
- Assumption: `mcc project set-sync <proyecto> --remote <nombre>:<carpeta> [--include-raw --source <mensaje>] | --off` es una
  orden nueva. `--include-raw` pide `--source` porque subir originales lo decide Miguel (AD-20). El arquitecto la confirma.
- Assumption: `--common` usa el remoto del proyecto indicado. Todos los proyectos que compartan caché deben usar el mismo.
- Assumption: la huella local se calcula entera en cada consulta. Si el proyecto real tarda más de un minuto, una caché de huellas
  será otra historia.
- Assumption: los registros `.jsonl` (historial, gasto y mediciones) no se comparan como los demás. El arquitecto lo añade a
  AD-12 y a la tabla del contrato.
- Códigos nuevos: `SYNC_REMOTE_INVALID` (3). Se reutilizan `TOOL_MISSING` (7), `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8).
- Ficheros que crea: `src/mcc/storage/` con la forma estándar, sus tests, `scripts/install_rclone.py` y
  `schemas/sync-base.schema.json`. Cambia `src/mcc/workspace/`, el cableado de `cli`, `Makefile`, `scripts/bootstrap.sh`,
  `schemas/error-codes.json` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
