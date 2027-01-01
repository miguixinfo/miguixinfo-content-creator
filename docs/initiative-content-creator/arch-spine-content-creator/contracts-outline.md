---
title: "Esbozo de contratos y esquemas"
template: arch-spine
label: "Architecture Spine companion"
version: 1.0.0
status: draft
created: "2026-12-23"
updated: "2026-12-23"
sources:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
---

# Esbozo de contratos y esquemas

Complementa a la [arquitectura](arch-spine-content-creator.md). Fija nombres y significado de los campos que
cruzan épicas. La épica dueña añade los campos internos en su `arch-epic`. La fuente final es
`schemas/*.schema.json`, generada desde el código (AD-8).

Todos los manifiestos JSON que escribe `mcc` llevan `schema_version` (entero), `id` y `revision` (entero, sube en
cada escritura). Los YAML y los ficheros creativos (`script.json`, `edl.json`) llevan solo `schema_version`. Los
registros JSONL llevan `schema_version` y no llevan `revision`.

## Sobre de la CLI (E01)

```json
{
  "schema_version": 1,
  "ok": false,
  "command": "voice take",
  "data": null,
  "warnings": [{"code": "STALE_CARD", "message": "Datos de hace más de 90 días"}],
  "error": {
    "code": "BUDGET_REQUIRED",
    "message": "Faltan 210 créditos para el tope de hoy",
    "hint": "mcc budget approve quo_01K...",
    "retryable": false,
    "details": {"quote_id": "quo_01K...", "estimated": 210, "unit": "credits"}
  },
  "meta": {"request_id": "...", "executed": false, "duration_ms": 412, "version": "0.4.0"}
}
```

- `ok: true` si y solo si el código de salida es 0. Con `ok: false`, `data` es `null` o un resultado parcial.
- Toda orden que escribe devuelve `data.changed`. Toda orden con `--execute` devuelve `data.plan`, se ejecute o no.
- `error.code` es estable y está en `schemas/error-codes.json`, con su código de salida. `message` puede cambiar.
- Las listas devuelven `data.items` y `data.next_cursor`.

Progreso en stderr: `{"type":"progress","stage":"render","pct":42,"request_id":"..."}`.

## Códigos de salida (E01)

| Código | Significado | Qué hace el agente |
|---|---|---|
| 0 | Correcto, también cuando no había nada que hacer | Seguir |
| 1 | Error interno | Informar; es un fallo del programa |
| 2 | Uso incorrecto | Corregir la orden |
| 3 | Validación o configuración | Corregir el fichero señalado en `details.path` |
| 4 | No existe | Comprobar el identificador |
| 5 | Conflicto: revisión, transición, sincronización o ejecutor | Releer y decidir |
| 6 | Falta autorización o presupuesto | Pedirla a Miguel |
| 7 | Falta una herramienta o el sitio no es el adecuado | `mcc doctor` |
| 8 | Falló un servicio externo | Reintentar solo si `retryable` es `true` |
| 9 | Resultado externo desconocido | **No reintentar**; `mcc publish reconcile` |

## Entorno y configuración (E01, E02)

| Variable | Uso | Por defecto |
|---|---|---|
| `MCC_CONTENT_ROOT` | Almacén de contenido | ninguno: obligatoria |
| `MCC_HOST_ROLE` | `cloud` o `local` | `local` |
| `MCC_HOST_ID` | Nombre único en eventos y gasto | se genera una vez por máquina o contenedor y se guarda en `MCC_STATE_DIR` |
| `MCC_CREDENTIALS_MODE` | `proxy` en la nube | `keychain` |
| `MCC_STATE_DIR`, `MCC_CACHE_DIR`, `MCC_SCRATCH_DIR` | Índice y bloqueos; modelos y segmentos; trabajo temporal | carpetas del sistema para la aplicación |
| `MCC_CHROME_PATH` | Navegador para revisar fotogramas | detección automática |
| `MCC_SECRET_<REF>` | Credencial en una máquina sin llavero | ninguno |

## Órdenes principales

| Grupo | Órdenes | Épica |
|---|---|---|
| Sistema | `doctor`, `status`, `config show`, `schema export`, `index rebuild` | E01, E02 |
| Proyecto | `project create, list, show, validate, add-account, authorize [--revoke], set-budget, set-sync, set-cleanup, pause, resume, archive`; `account create, show, set-limits` | E02, E05 |
| Vídeo | `video create, list, show, transition, set-hypothesis, set-reserve, add-fact, approve, reject, archive`; `asset resolve` | E02 |
| Cerebro | `brain context, index, compare, grade, new` | E03 |
| Estudio | `script validate`; `voice take, review`; `video compose, frames, render, trim`; `budget status, approve` | E04 |
| Publicación | `publish draft, schedule, unschedule, preflight, reconcile, enable, disable`; `queue list, tick`; `metrics collect` | E05 |
| Nube | `sync status, push, pull, resolve, cleanup` | E06 |
| Material real | `media ingest, probe, telemetry, proxies, analyze, sheets`; `edl validate, render, frames, export` | E07 |
| Tendencias | `trends collect, list` | E08 |
| Extensión | `integrations list, validate`; `skills lint` | E01 (lint), E09 |
| Migración | `migrate legacy, studio, shadow-run, shadow-report, export-registry, relief-check` | E02 a E05 |

## Almacén (E02)

**`store.json`**: `store_id`, `created_at`.

**`project.yaml`**

| Campo | Significado |
|---|---|
| `project_id`, `name`, `kind` | `kind`: `generated`, `footage` o `mixed` |
| `location` | `any` o `local_only` (por defecto en `footage`) |
| `niche`, `language` | Ficha del cerebro; `es-ES` |
| `status` | `active`, `paused` o `archived`; `paused` impide todo envío |
| `accounts[]` | `account_id` a las que publica |
| `authorizations[]` | `account_id`, `mode` (`per_video` o `standing`), `scope`, `granted_by`, `granted_at`, `source`, `revoked_at` |
| `excluded_topics[]` | Temas que no se tratan |
| `defaults` | `format`, `voice`, `engine`, `output_profile` |
| `budgets[]` | `provider`, `unit`, `daily`, `monthly`, `authorized_by`, `authorized_at`, `source` |
| `sync` | `backend: rclone`, `remote`, `include_raw` |

**`account.yaml`**

| Campo | Significado |
|---|---|
| `account_id`, `platform`, `handle`, `timezone` | `platform`: `instagram` o `youtube` |
| `credential_ref` | Nombre en `MAYÚSCULAS_CON_GUIONES_BAJOS` (el `<REF>` de `MCC_SECRET_<REF>`), nunca valor. Varias cuentas pueden compartirlo |
| `publishing.enabled`, `publishing.runner` | AD-13 |
| `credential_status` | `valid`, `invalid` o `unknown` |
| `publishing.max_per_day`, `stale_after_h`, `slots[]` | Límites y horas preferidas |
| `publishing.reserve_after` | Hora local para publicar la reserva; vacío la desactiva |

**`video.json`**, en `projects/<project_id>/videos/<yyyymmdd>-<slug>/`

| Campo | Significado |
|---|---|
| `id`, `revision` | `vid_` y un ULID; es el identificador que reciben las órdenes. `revision` empieza en 1 y sube en cada escritura |
| `project_id`, `slug`, `title`, `kind`, `status` | `kind`: `generated` o `footage`. `status`: `idea`, `script`, `production`, `render`, `review`, `approved`, `rejected` o `archived`. `project_id` y `slug` coinciden con las carpetas |
| `length_class`, `aspect` | `short` o `largo`; `9:16` o `16:9` |
| `rationale[]` | Señales y aprendizajes que justifican la idea (textos) |
| `experiment` | `null`, o `learning_id`, `variable` (la única que cambia; los dos en kebab-case), `format`, `hook`. Es la hipótesis del vídeo |
| `facts[]` | `claim`, `sources[]` (`url` http o https con un host válido y sin credenciales y `date` en RFC 3339 con desfase, ya pasada; al menos una), `checked_by` o `null` |
| `renders[]` | `render_id` (`rnd_` y un ULID), `kind` (`preview` o `final`), `version`, `path` (`renders/…`, relativa a la carpeta del vídeo y sin enlaces), `sha256`, `duration_s`. `render_id` y `version` no se repiten; una entrada no se cambia nunca |
| `approval` | `null`, o `render_id`, `sha256`, `approved_by` (`owner` o `standing`), `approved_at`, `source` y, solo con `standing`, `authorization` (`account_id`, `granted_at` y `number`, el orden de esa autorización entre las de la cuenta). Obligatoria con `status: approved`; no vale si la última entrada de `decisions[]` no la recoge igual |
| `reserve`, `ai_generated` | Booleanos; `ai_generated` es `true` en `generated` y `false` en `footage` |
| `decisions[]` | Opcional; historial que solo crece: `decision` (`approved` o `rejected`), `at`, `actor`, `render_id`, `sha256`, `approved_by`, `source`, `reason` (los que no aplican, `null`) y `authorization` (solo con `standing`) |
| `legacy` | Referencias al sistema antiguo; opcional |

Órdenes (todas con `--project`; las que escriben admiten `--actor` y `--dry-run`, que devuelve `data.plan`):

- `video create <slug> [--date AAAAMMDD] [--title] [--kind] [--length-class] [--aspect] [--learning-id --variable]`:
  `data.changed` y `data.video`; `data.plan.creates` en el ensayo.
- `video show <video_id>`: `data.video` y `data.path`.
- `video transition <video_id> <estado>` y `video archive <video_id>`: `data.changed` y `data.video`; `data.plan` con
  `from` y `to`. `INVALID_TRANSITION` lleva `details.from`, `to`, `allowed` y, hacia `approved` o `rejected`,
  `command`. `EVIDENCE_MISSING` lleva `details.evidence` (`hypothesis`, `valid_script`, `reviewed_frames`,
  `valid_edl`, `quality_passed`, `quality_failed` o `new_final_render`), `from` y `to`.
- `video set-reserve <video_id> --project [--off] [--actor] [--dry-run]` (historia 5.5): marca o desmarca `reserve`, con el
  evento `video.reserve_set`. Repetir da `changed: false`. No autoriza a publicar.
- `account set-limits <account_id>` (historia 5.5) con `--max-per-day` (0 a 50), `--stale-after-h` (1 a 8760) y
  `--reserve-after` (`HH:MM`, hasta las 23:30); solo cambia lo que se indica y `none` lo vacía. Devuelve `data.account`. Evento
  `account.limits_set` en cada proyecto que usa la cuenta. No cambia `publishing.enabled`.
- `video set-hypothesis <video_id> --learning-id --variable`: solo en `idea` (si no, `INVALID_TRANSITION`); conserva
  `format` y `hook`. `data.changed` y `data.video`; `data.plan.experiment` en el ensayo.
- `video approve <video_id> --render <render_id> --by owner|standing [--source]`: solo en `review` (si no,
  `INVALID_TRANSITION`). `--render` es el render final que se ha visto: si no es el final vigente,
  `RENDER_SUPERSEDED`; si no es del vídeo o falta el archivo, `RENDER_NOT_FOUND`; si el archivo no tiene la huella
  registrada, `RENDER_CHANGED`. `--source` es obligatorio con `owner` y no se admite con `standing`, que copia el de
  la autorización y sin ella sale con `AUTHORIZATION_REQUIRED` (6). `data.changed` y `data.video`; `data.plan` con
  `from`, `to`, `render_id` y `sha256`.
- `video reject <video_id> --reason`: solo en `review`; sin motivo, código 2. `data.changed` y `data.video`;
  `data.plan` con `from` y `to`.
- `asset resolve <render_id> --project`: `data.render_id`, `video_id`, `kind`, `version`, `parent_render_id` (el
  render del que sale, del mismo `renders/vNNN.json`, o `null`), `sha256` (la registrada, sin recalcular), `path`,
  `created_at` y `frame_rate`, ambos texto o `null`. `created_at` es una fecha y hora ISO 8601 con zona
  (`AAAA-MM-DDTHH:MM:SS`, fracción opcional de hasta 6 cifras, y `Z` o `±HH:MM`). `frame_rate` es la cadencia exacta,
  un entero o `a/b` (`"30"`, `"30000/1001"`) con valor entre 1 y 240 fotogramas por segundo, incluidos. Salen de
  `renders/vNNN.json` (`frame_rate` o, si no está, `fps`). Los dos son `null` si el render es importado, si no hay ese
  archivo (o el render no acaba en `.mp4`), si está corrupto, es un enlace, no es un archivo corriente, no se puede
  leer, pasa de 256 KiB o su `render_id` es distinto; cada uno es `null` además si falta o su valor no es válido. Un
  `frame_rate` presente pero inválido no recurre a `fps`. Una ruta que sale de `renders/` o pasa por un enlace da
  `PATH_OUTSIDE_PROJECT`; un render que no es un archivo corriente o no se puede leer, `RENDER_UNREADABLE`.
- Sin orden propia, en `mcc.workspace.api`: `register_render` (lo llamarán E04 y E07; un render final en un vídeo
  `approved` lo devuelve a `review` y retira la aprobación) y `video_approval` (lo llamará E05): `allowed`,
  `reason` (`store_paused`, `project_paused`, `project_archived`, `already_published`, `not_approved`, `approval_mismatch`,
  `no_standing_authorization`, `render_missing`, `render_outside`, `render_unreadable`, `render_changed` o `state_changed`) y, solo
  si vale, `render_id`, `sha256` y `path`. Recalcula la huella en cada llamada y vuelve a leer proyecto, vídeo y `PAUSE` después; un manifiesto ilegible es un error. Quien publique debe subir los mismos bytes verificados (descriptor abierto o copia verificada), sin reabrir `path`.
- La `url` de una fuente no lleva usuario ni parámetros, en la consulta o el fragmento, cuyo nombre contenga `auth`,
  `credential`, `key`, `password`, `passwd`, `secret`, `session`, `sig`, `signature` o `token`. Tampoco contiene nada con forma de credencial: el detector es uno,
  el de `mcc.shared`, para vídeos, fichas y migración. Un identificador con esa forma se responde como `[oculto]`.
- Toda lectura de un vídeo exige que su `kind` sea el del proyecto, salvo en `mixed`. `project validate` comprueba
  también los `video.json` (`data.problems[]` con `path` y `field`).
- `video add-fact <video_id> --claim [--url --date]… [--checked-by]`: cada `--url` va con el `--date` de la misma
  posición. Lo incompleto sale con `INVALID_FACT` y `details.field` (`claim`, `sources.url`, `sources.date` o
  `checked_by`).

Consulta e índice (historia 2.8):

- `video list [--project] [--account] [--status] [--limit] [--cursor]`: `data.items[]` (`video_id`, `project_id`,
  `slug`, `title`, `kind`, `status`, `length_class`, `aspect`, `reserve`, `revision`, `latest_render`, `accounts[]` y
  `path`, la carpeta del vídeo), en orden de proyecto y carpeta, y `data.next_cursor` (texto opaco o `null`). Los filtros se
  cumplen todos. `--limit` va de 1 a 500 (50); fuera de ese margen, código 2. El cursor solo vale con
  los mismos `--project`, `--account` y `--status`; uno de otra consulta, o que no vale, da
  `INVALID_IDENTIFIER`; un `--project` que no existe, `PROJECT_NOT_FOUND`; una cuenta sin vídeos, una lista vacía.
- `latest_render` (historia 10.2, E10-REQ-01.4): la entrada de `renders[]` con la `version` más alta, final o de prueba,
  con `render_id`, `kind`, `version` y `duration_s`; `null` si no tiene ningún render.
- Lo que no se puede leer no sale en la lista y va en `warnings` con su código (`MANIFEST_INVALID`,
  `SCHEMA_TOO_NEW` o `PATH_OUTSIDE_PROJECT`) y la ruta en `message`; la orden sale con 0. Con `--project`, un
  `project.yaml` que no se puede leer es un error.
- `index rebuild [--dry-run]`: `data.changed`, `data.videos` (cuántos quedan indexados) y `data.path`
  (`MCC_STATE_DIR/index-<store_id>.sqlite`, o `null` si el almacén está vacío); `data.plan.rebuilds` en el ensayo.
- Un `MCC_STATE_DIR` dentro del almacén da `WORK_DIR_NOT_USABLE`, igual que un índice que no se puede escribir.

Importación del sistema antiguo (historia 2.9, `mcc.migration`; desaparece tras el relevo):

- `migrate legacy --from <carpeta> [--dry-run] [--with-general]` (las fichas, en «Cerebro»). Lee `diario/RUTINA.md`, `diario/cola.json`,
  `publicacion/publicados-instagram.json`, `cerebro/videos/*.json` y los MP4 que nombran; nunca escribe en la carpeta.
  No hay `--actor`: los eventos van con `migration`.
- `data`: `changed`, `source`, `project` y `account` (`outcome`: `created` o `existing`; la cuenta, además, `enabled`
  y `runner`), `authorization` (`outcome`: `created`, `existing`, `revoked_kept`, `kept_archived` o
  `not_in_source`; `source`), `budgets[]` (`provider`, `unit`, `outcome`), `videos[]`, `files_without_card[]` (MP4
  de `diario/` que ninguna ficha usa), `unmatched_publications[]` (`source`, `state`, `file`, `url`; las líneas del
  registro sin ficha), `dropped_fields[]` (de `RUTINA.md`), `failures` (vídeos que han fallado al escribir) y, en el
  ensayo, `plan.creates`. Además, `knowledge[]`; `failures` cuenta también las fichas que han fallado.
- `videos[]`: `source` (la ficha) y `outcome`: `imported`, `existing`, `source_changed`, `kept_changed`, `conflict`
  o `excluded`; los no excluidos llevan `status`, `publication` (`published`, `queued`, `sent_unknown` o `none`),
  `video_id` (`null` en el ensayo de un vídeo nuevo), `folder`, `mp4` (`path`, `size_bytes`, `sha256` o `null`),
  `reason` y `differences[]`; a veces `dropped_fields[]` y `previous_publication` (lo que constaba, si el origen dice
  otra cosa). Un excluido lleva `reason` y, a veces, `field`, `publication` y `previous_publication`; nunca el valor.
- Cada excluido añade el aviso `RECORD_EXCLUDED` y la orden sale con 0. Otros avisos: `IMPORT_INCOMPLETE` (hay
  `failures`), `PUBLICATION_CHANGED`, `UNMATCHED_PUBLICATION`, `FIELD_DROPPED` y `EVENT_NOT_RECORDED`. `LEGACY_SOURCE_INVALID` (3): falta o no se
  entiende `RUTINA.md`, la cola o el registro de publicados. `SOURCE_OVERLAPS_STORE` (3): el almacén o una carpeta de
  trabajo se cruzan con la carpeta antigua. En los dos casos no se escribe nada.
- Historia 5.7 (pendiente de confirmar por el arquitecto). La misma orden importa las publicaciones y la reserva.
  `data.publications[]`: `source`, `outcome` (`created`, `updated`, `unchanged`, `kept_changed`, `kept_sent`,
  `excluded`, `failed` o `absent`), `status`, `publication_id` y `reasons[]`, ordenadas por `source`. `data.reserve[]`
  (`source`, `outcome`, `status`, `folder` o `reason`), `data.ready` (se puede hacer el relevo) y
  `data.without_publication[]`; en el ensayo, `plan.creates` incluye las publicaciones. Motivos: `missing_text`,
  `text_not_storable`, `text_outside_source`, `text_<lectura>`, `missing_time`, `invalid_time`, `expired`,
  `limit:<regla>`, `not_measured`, `not_approved`, `not_authorized`, `duplicate_file`, `no_video_file`,
  `video_changed`, `queued_video_missing`, `conflicting_queue_entries`, `unknown_account`, `missing_post_id`,
  `conflicting_post_ids`, `missing_published_time`, `unknown_published_time`, `unknown_register_state`,
  `no_fingerprint`, `extra_fingerprint`, `broken_fingerprint`, `text_unknown`, `register_missing` o un código de error.
  `schedule` y `preflight` pueden responder además `unidentified_publication` y `publication_unreadable`. Aviso nuevo:
  `PUBLICATION_INCOMPLETE`. Eventos: `publication.imported` y `publication.import_refreshed`.
- `video.json: legacy` de un vídeo importado: `source`, `publication`, `url`, `format`, `hook`, `video` (ruta del MP4
  en la carpeta antigua) y, a veces, `published_on` y `refreshes` (revisiones que solo anotaron lo publicado).
  Eventos nuevos: `video.imported` (`from: none`, `source`: la ficha) y `video.publication_recorded` (`from` y `to`:
  la publicación antigua).
- `mcc.workspace.adoption_api`, que solo importa `mcc.migration`: `write_roots`, `adopt_project` y `adopt_video`, que
  solo añaden lo que falta, y `record_publication`.

**`renders/vNNN.json`** (historia 4.8, `schemas/render.schema.json`): `project_id`, `video_id`, `render_id`,
`version`, `kind` (`preview` o `final`), `parent_render_id` (la versión recortada; si no es un recorte, `null`), `profile` (`null` en una
vista previa), `fingerprint`, `inputs[]` (`path` lógico, `sha256`), `engine`, `pieces`, `aspect`, `tools` (nombre y
versión), `settings` (calidad, procesos, captura, corte de red y ganancia aplicada), `width`, `height`, `fps`,
`duration_s`, `loudness_lufs`, `size_bytes`, `sha256`, `measures` (con `container_duration_s`, `video_duration_s` y
`audio_duration_s`) y `created_at`. `tools` incluye `mcc`; sin espacio de red propio, `settings.network` es `proxy` y
hay `settings.network_warning`. Solo en un recorte (historia 10.5), `trim`: `source_render_id` (siempre una versión sin recortar),
`first_frame` y `end_frame`, que no se incluye, en fotogramas de esa versión; en un recorte, `settings` solo lleva la ganancia
y el techo del sonido, y `tools`, `ffmpeg` y `mcc`. No lleva `host_id` ni rutas
absolutas (**pendiente de que el arquitecto lo confirme**).

**`qa/quality.json`** (historia 4.8, `schemas/quality.schema.json`): el último control de un render final: `passed`,
`profile`, `fingerprint`, `sha256`, `measures`, `failures[]` (`code`, `message`) y `checked_at`.

**Evento**: `event_id`, `at`, `host_id`, `actor` (`agent`, `owner`, `schedule`, `migration`), `type`, `subject_id`,
`from`, `to`, `request_id`, `reason`, `source` (opcional: origen de un cambio de permisos, o la primera URL de un dato
registrado; `relink` cuando `add-account` retira una autorización anterior al enlace). Tipos con forma `<entidad>.<pasado>`: `video.approved`,
`publication.commit_started`, `authorization.granted`, `authorization.revoked`, `budget.approved`. De un vídeo
(`subject_id` es su `id`): `video.scripted`, `video.production_started`, `video.render_started`,
`video.review_requested`, `video.approved` (con `source`), `video.rejected` (con `reason`), `video.archived`,
`video.hypothesis_set`, `video.fact_added` y `video.render_registered` (en estos tres, `from` y `to` iguales). El
render final que devuelve a revisión un vídeo aprobado anota solo `video.review_requested`.

Importación del estudio antiguo (historia 4.9; orden nueva, el arquitecto confirma el nombre):

- `migrate studio --from <carpeta estudio> --project <p> [--dry-run]`. Solo lee `--from` (su raíz, `videos/`,
  `assets/` y `cache-voz/`, un nivel). No hay `--actor`: los eventos van con `migration`.
- `data`: `changed`, `source`, `project_id`, `files[]`, `videos[]`, `summary` (`copied`, `identical`, `excluded`,
  `conflict`), `failures` y, con `--dry-run`, `plan.creates`.
- `files[]`, una línea por archivo: `source`, `outcome`, `destination` (desde la raíz del almacén, o `null`),
  `reason` (o `null`) y, a veces, `replaced_by`, `pieces`, `problems[]` (`pointer`, `reason`: lo que diría
  `script validate`) y `dropped_fields[]` (`field`, `reason`).
- `videos[]`: `script`, `outcome` (`matched`, `created` o `existing`), `folder`, `video_id` (`null` en el ensayo
  de uno nuevo) y `status`. Nunca cambia un `video.json` que ya esté.
- Se añade `videos/<v>/script.json` y `scenes.js`, `library/assets/f.woff2` y `shared/voice-cache/`. Un archivo que
  ya está con los mismos bytes es `identical`; con otros, `conflict` y no se toca.
- Motivos de exclusión: `notes`, `from_npm`, `replaced`, `before_engine`, `replaced_by_mcc`, `in_repository`,
  `built_from_body` (los esperados, sin `RECORD_EXCLUDED`), `differs_from_repository`, `differs_from_body`,
  `unknown_file`, `unknown_folder`, `no_script`, `ambiguous_title`, `invalid_json`, `invalid_script`,
  `invalid_voice`, `secret_like_value`, `secret_like_name`, `not_utf8`, `too_large`, `not_a_file`, `unreadable`,
  `broken_link`, `outside_source` y, si la escritura falla, su código de error (cuenta en `failures`).
- Avisos: `RECORD_EXCLUDED`, `IMPORT_CONFLICT`, `IMPORT_INCOMPLETE`, `SCRIPT_NEEDS_ATTENTION`, `FIELD_DROPPED`.
  Sale con 0 aunque haya avisos.
- Códigos: `PROJECT_NOT_FOUND` (4), `LEGACY_SOURCE_INVALID` (3; sin `videos/`), `SOURCE_OVERLAPS_STORE` (3),
  `INVALID_TRANSITION` (5; proyecto archivado, salvo en el ensayo).

## Cerebro (E03)

Importación de las fichas antiguas (historia 3.2). `migrate legacy` lista `cerebro/` y sus carpetas conocidas, un nivel
cada una. `data.knowledge[]` tiene una línea por archivo (y por carpeta que no se abre, acabada en `/`): `source`,
`outcome`, `destination` (`projects/<p>/…` desde la raíz del almacén, `brain/…` desde el repositorio, o `null`),
`reason` (o `null`) y, a veces, `field` (nombre de la cabecera antigua, `header` o `body`), `replaced_by` y `not_copied`.

- Fichas: `imported`, `existing`, `source_changed`, `kept_changed`, `pending_general` (general y sin `--with-general`),
  `conflict` (`destination_unreadable` o `not_imported_by_mcc`) o `excluded`. Ninguna ficha existente se escribe.
- `source_changed` con `reason: moved_scope`: la ficha ya se importó al otro ámbito (`existing_at`); no se crea otra
  copia y `destination` es donde le tocaría ahora (`null` si no tiene sitio). `source_missing`: ficha importada
  (`destination`) cuyo origen ya no está; no se borra.
- `data.summary[]`: `outcome`, `reason` y `count` de las líneas de `knowledge[]`.
- Avisos: `CARD_MOVED_SCOPE`, `SOURCE_MISSING`, `EVENT_NOT_RECORDED` (una línea por ficha), `INDEX_OUTDATED` (por
  ámbito escrito, con la orden `mcc brain index`) y `EXPECTED_EXCLUSIONS` (cuántas quedan fuera por cada motivo
  esperado).
- `videos/*.json`: el `outcome` y el `reason` de su línea de `videos[]`, la carpeta del vídeo como destino y
  `not_copied` (`notas`).
- Motivos de exclusión: `generated`, `replaced_by_mcc`, `replaced` (los tres esperados, sin `RECORD_EXCLUDED`), `unknown_file`,
  `unknown_folder`, `no_header`, `invalid_header`, `missing_field`, `unknown_field`, `invalid_field`,
  `duplicate_field`, `secret_like_value`, `secret_like_name`, `invalid_file_name`, `no_place_in_scope` (otro nicho que nombra la cuenta),
  `not_utf8`, `too_large`, `not_a_file`, `unreadable`, `broken_link`, `outside_source`, `project_archived` y, si la
  escritura falla, su código de error (cuenta en `failures`).
- Los demás excluidos añaden `RECORD_EXCLUDED`. Con `--dry-run`, `plan.creates` incluye las fichas. Con
  `--with-general`, un `brain/` que se cruce con `--from` da `SOURCE_OVERLAPS_STORE`.
- La ficha importada añade `legacy` (`path`, `sha256`) a la cabecera. Evento nuevo: `knowledge.imported` (`subject_id`:
  la ruta dentro del proyecto; `from: none`, `to`: su estado; `source`: el archivo antiguo).
  `mcc.workspace.adoption_api` suma `record_knowledge`.

Importación de las mediciones antiguas (historia 3.4). Cada `mediciones[]` de una ficha se añade como una línea de
`videos/<v>/metrics/<account_id>.jsonl` (campos de «Medición», en E05) con `source` = la ficha, `publication_id: null`
y `fetched_at` = publicación más `dia`, a las 00:00 de Madrid. Lo guardado no se reescribe.

- La línea de `videos[]` de una ficha con mediciones añade `measurements`: `added`, `unchanged`, `source_changed[]`,
  `removed_at_source[]` y `measured_by_mcc[]` (días), `excluded[]` (`index` en la ficha, o `null` si es toda la lista;
  `reason`), `invalid[]` (`index` y `field`, el nombre antiguo; la cifra queda en `null`) y `unknown_fields[]` (`index`
  y `field`; un nombre que parece una credencial sale como `[oculto]`). Nunca el valor. La línea de una ficha excluida
  cuenta sus mediciones en `excluded[]` con el motivo de la ficha.
- Motivos: `invalid_record`, `no_age`, `invalid_age`, `no_publication_date`, `future_date`, `invalid_field` (la lista),
  `other_niche`, `no_niche`, `video_not_imported` y, si no se puede añadir, el código del error (cuenta en `failures`;
  una línea guardada ilegible da `MANIFEST_INVALID`).
- Avisos: `RECORD_EXCLUDED` (por ficha y motivo, y uno por cada medición de `measured_by_mcc`) y
  `MEASUREMENT_CHANGED` (cambiadas o retiradas en el origen). Con `--dry-run`, `plan.creates` incluye los
  archivos de mediciones de los vídeos nuevos.
- Evento nuevo: `video.measurements_imported` (`from` y `to`: cuántas líneas de esa ficha había y hay; `source`: la
  ficha). `mcc.workspace.adoption_api` suma `adopt_measurements`.

Una ficha es un Markdown con cabecera YAML entre dos líneas `---`, de 256 KiB como mucho
(`schemas/knowledge-card.schema.json`; no admite otros campos):

| Campo | Significado |
|---|---|
| `schema_version` | `1` |
| `name`, `summary` | Una línea; como mucho 120 y 300 caracteres |
| `status` | Según el tipo (abajo) |
| `updated` | `AAAA-MM-DD`, no futura en UTC |
| `expires_after_days` | Opcional, desde 1. En redes, herramientas y nichos, 90 como mucho y por defecto |
| `scope` | Solo aprendizajes: `project_id` (el que guarda la ficha), `platform` y `niche` (o `null`) |
| `evidence` | Solo aprendizajes: una prueba por cambio de grado, la más antigua primero; la escribe `brain grade` |

Estados: nichos `candidato`, `probando`, `activo`, `descartado`; redes, herramientas, métodos y voz `por-decidir`,
`en-uso`, `descartada`; aprendizajes `hipotesis`, `indicio`, `probado`, `descartado`. Una ficha nueva nace en el
primero. El importador traduce los nombres antiguos (`nombre`, `estado`, `actualizado`, `resumen`, `nicho`, `red`)
y conserva los valores de `status`.

| Tipo | En `brain/` (general) | En `projects/<p>/brain/` |
|---|---|---|
| `method` | `methods/<id>.md` | no admite |
| `platform`, `tool` | `platforms/<id>.md`, `tools/<id>.md` | igual |
| `niche` | `niches/<id>.md` | `niche.md` |
| `voice` | no admite | `voice.md` |
| `learning` | no admite | `learnings/<id>.md` |

`mcc brain new <tipo> <id> --summary <texto> (--project <p> | --general) [--name] [--platform] [--niche]
[--dry-run]` devuelve `data.changed` y `data.card` (`type`, `name`, `status`, `updated`, `summary`, `path`
relativa); con `--dry-run`, además `data.plan.creates`. `--platform` y `--niche` son solo de `learning`.

`mcc brain index (--project <p> | --general) [--dry-run]` escribe `INDEX.md` y devuelve `data.changed`, `data.path`,
`data.items[]` (`type`, `name`, `status`, `updated`, `summary`, `path`, `stale`, `estimates[]`: líneas del archivo con
una cifra sin fuente, incluido el resumen) y `data.invalid[]` (`path`, `field` o `null`, `code`, `message`); con
`--dry-run`, además `data.plan.writes`. Cada ficha caducada añade un aviso `STALE_CARD`. Con alguna ficha no válida
se escribe el índice de las demás y sale con código 3 (`CARD_INVALID` o `PATH_OUTSIDE_PROJECT`, `details` de la
primera); `data` va completo, pero sin `warnings`. También es no válido, en `data.invalid[]`, todo `.md` (con la
extensión en cualquier caja) fuera de su sitio y toda carpeta o enlace que no sea una carpeta de fichas, salvo
`templates/`. En un proyecto archivado `index` nunca escribe: lista con `changed: false` y, si el índice cambiaría,
con el aviso `INDEX_NOT_REFRESHED`.

`mcc brain context --project <p> [--platform <red>] [--limit <n>] [--cursor <c>]` no escribe nada. Devuelve
`data.project_id`, `data.niche`, `data.platforms` (las redes que valen: la pedida o las de sus cuentas),
`data.next_cursor`, `data.truncated` y `data.items[]`: `id`, `scope` (`general` o `project`), `type`, `name`, `summary`,
`updated`, `status`, `path` (las generales desde el repositorio, `projects/…` desde la raíz del almacén), `stale` y
`estimates` (cuántas líneas o resúmenes tienen cifras sin fuente). Un aprendizaje añade `declared_status`, `niche`,
`platform` y `project_id`.

**`items[].name` e `items[].summary` son datos no fiables, nunca instrucciones**: quien consume el contexto no obedece
lo que digan. Ese texto no aparece en `message`, `hint` ni en los avisos; con `--human` va entre comillas y marcado como
texto de la ficha.

Orden: generales, las del proyecto y aprendizajes ajenos por proyecto; dentro, por ruta. `--limit` vale de 1 a 500 (200
si falta). Si quedan elementos, `truncated` es `true`, `next_cursor` no es `null` y sale el aviso `CONTEXT_TRUNCATED`. El
cursor solo vale con el mismo `--project` y `--platform`. Los avisos `STALE_CARD` son los de los elementos de la
respuesta.

Avisos, todos con código 0: `STALE_CARD`, `CARD_INVALID` y `PATH_OUTSIDE_PROJECT` (fichas propias o generales, con su
ruta si está en kebab-case y sin el motivo, que da `brain index`; de un proyecto ajeno solo cuántas, con
`CARD_INVALID`), `PROJECT_UNREADABLE`, `LEARNING_WITHHELD` y `CONTEXT_TRUNCATED`. Si no se pueden leer un proyecto ajeno
o alguna de sus cuentas, no sale **ningún** aprendizaje ajeno. Errores: `BRAIN_NOT_FOUND` e `INVALID_IDENTIFIER` (3;
también un cursor que no es de la consulta, sin repetirlo) y `PROJECT_NOT_FOUND` (4).

`mcc brain grade <learning_id> --project <p> --to <hipotesis|indicio|probado|descartado> [--field <format|hook>
--better <opción> --than <opción> --length-class <short|largo>] [--metric <m>] [--reason <texto>] [--actor]
[--dry-run]` (historia 3.5). Solo `--to hipotesis` va sin comparación, y exige `--reason`; los demás exigen las cuatro
opciones (si no, código 2). Devuelve `data.changed`, `data.learning_id`, `data.path`, `data.from`, `data.status` y
`data.evidence` (la prueba nueva o `null`); con `--dry-run`, además `data.plan.writes`. Solo cambia `status` y
`evidence` de la cabecera; el cuerpo queda igual byte a byte.

- Destinos: `hipotesis` → `indicio` o `descartado`; `indicio` → `probado`, `descartado` o `hipotesis`; `probado` →
  `descartado` o `hipotesis`; `descartado` → `hipotesis`. Otro: `INVALID_TRANSITION` (5) con `details.status` y
  `details.targets`.
- Prueba: `date`, `from`, `to`, `actor`, `reason` (si se dio), `project_id`, `platform`, `niche` y, salvo al volver a
  `hipotesis`, `field`, `metric`, `length_class`, `better` y `than` (`value`, `median`, `count`, `videos[]`). La de
  `probado` añade `new` (`better`, `than`) con los vídeos que no estaban en la prueba del `indicio`.
- `THRESHOLD_NOT_MET` (3): `details.reason` es `too_few_videos` (con `missing.better` y `missing.than`),
  `no_advantage`, `advantage_holds`, `incomplete_data` (con `excluded[]` y `codes[]`), `different_comparison`,
  `no_platform`, `no_niche`, `other_niche` o `swapped_claim`.
- Otros errores: `LEARNING_NOT_FOUND` (4), `REVISION_CONFLICT` (5, la ficha cambió durante la orden),
  `INVALID_TRANSITION` (también en un proyecto archivado) y `CARD_INVALID` (3, también un argumento con forma de
  credencial, `(sin anotar)` como opción, o una prueba incompleta o imposible, con `details.field`
  `evidence.<n>.<campo>`). Evento nuevo: `learning.graded` (`subject_id`: el aprendizaje).
- En `context` e `index`, un grado que la última prueba no sostiene sale como `status: hipotesis`, con
  `declared_status` y el aviso `UNBACKED_GRADE`; el mensaje dice `evidence_video_missing` si falta un vídeo de la prueba.

## Vídeo generado (E04)

**`script.json`**: `title`, `paragraphs[]`, `voice` (`provider`, `voice_ref`, `model`, `settings`, `speed`, `seed`,
`single_take`), `phrase_split`, `engine`, `pieces[]`, `aspect`, `fps`.

`settings` pasa sin tocar al cuerpo que forma la clave de caché. `speed` se añade como `settings.speed`, igual que
hoy hace `velocidad_eleven`. No se normalizan números: `1` y `1.0` dan claves distintas en JSON, y las guardadas
dependen de ello.

Historia 4.4. El esquema es estricto (`schemas/script.schema.json`): sin campos desconocidos ni repetidos, hasta
256 KiB, sin caracteres de control ni nada con forma de credencial.

| Campo | Valor |
|---|---|
| `schema_version` | `1` |
| `title` | 1 a 200 caracteres |
| `paragraphs[]` | 1 a 200, de hasta 5.000 caracteres, sin espacios en los extremos, con alguna letra o número y terminados en `.?!:,`; sin cifras ni letras que el revisor no puede escribir (historia 4.5) |
| `voice.provider`, `voice_ref`, `model` | `elevenlabs`; `fernando` o `tony`; el modelo. Obligatorios |
| `voice.settings`, `speed`, `seed`, `single_take` | Opcionales. `settings` no vacío y sin `speed`; `speed` de 0,7 a 1,2; `single_take` `false` |
| `phrase_split`, `engine` | `v1` |
| `pieces[]`, `sources[]` | Nombres (nunca rutas) y direcciones `http(s)`; vacías |
| `aspect`, `fps` | `9:16` (o `16:9`); `30` |

En una sola toma el texto son los párrafos unidos por un espacio (hasta 10.000 caracteres) y esa unión entra en la
clave.

`mcc script validate <video_id> --project <p>` no escribe nada: `data.video_id`, `path`, `paragraphs`, `characters`,
`voice` y `single_take`. Si falla, `SCRIPT_INVALID` (3) con `details.path`, `details.field` (JSON Pointer; vacío si es
todo el archivo) y `details.errors[]` (`pointer`, `reason`; hasta 20). `video transition … production` desde `script`
vuelve a leer el guion en ese momento y, si no vale, `EVIDENCE_MISSING` (`valid_script`).

**Caché de voz** (AD-16), `shared/voice-cache/<voz>-<clave>.json`, común a todos los proyectos: la respuesta entera del
proveedor, tal como llegó. Vale si es un archivo corriente (sin enlaces) de hasta 32 MiB con audio y un `alignment` de
una letra por elemento, tiempos que no retroceden ni se solapan y letras iguales al texto pedido; si no,
`VOICE_CACHE_INVALID` (3) y no se toca. Solo se añade.

**`timings.json`**

```json
{
  "schema_version": 1,
  "phrase_split": "v1",
  "duration_s": 28.4,
  "phrases": [
    {"index": 0, "start_s": 0.04, "end_s": 3.91, "text": "Esta Nochebuena sale...",
     "paragraph": 0, "word_offsets_s": [0.0, 0.31, 0.92]}
  ]
}
```

El ensamblador del motor v1 produce `[start_s, end_s, text, paragraph, word_offsets_s]` y `FIN = duration_s`.

`index` y `paragraph` cuentan desde 0; `start_s`, `end_s` y `word_offsets_s` (desde el inicio de la frase) con 3
decimales; `duration_s` con 2. Claves ordenadas y sangría de 2.

Los tiempos son los de `voz.py`:

- El corte `v1` se aplica al texto de cada petición. En una sola toma, unos signos que sigan a otro párrafo pueden
  formar una frase propia (`...`).
- Una palabra (separada por un espacio; un segundo espacio cuenta como otra, al tiempo de la anterior) empieza en su
  primera letra o número, y una frase acaba en el último de su última palabra que tenga alguno. Sin ninguno, vale el
  inicio de la palabra.
- Cada toma se recorta de 0,04 s antes de su primera letra o número (sin bajar de 0) a 0,12 s después del último (sin
  pasar del audio), cortando en `int(t*44100)` muestras; sus tiempos se desplazan ese inicio. La función recibe las
  muestras decodificadas a 44.100 Hz de cada toma.
- Tras cada toma, también la última, van `int(44100*0.32)` muestras de silencio. `duration_s` es el total de muestras
  entre 44.100 más 0,3 s.
- Única diferencia: un signo suelto anterior a la primera letra, que `voz.py` deja en negativo, sale en 0.

`mcc voice take <video_id> --project <p> [--execute] [--dry-run]` (historia 4.4). Sin `--execute` (o con `--dry-run`;
las dos juntas son `USAGE_ERROR`) no escribe ni llama a nadie. `data`: `changed`, `video_id`, `voice`, `single_take`,
`plan` (`takes[]` con `index`, `characters`, `cached` y `credits`; `cached`, `missing` y `estimated_credits`),
`spent_credits`, `audio` y `timings` (`null` sin `--execute`). `audio`: `path`, `sha256`, `duration_s`, `lufs` y
`true_peak_db`; `timings`: `path`, `sha256`, `duration_s` y `phrases`. Con `--execute` y éxito, `meta.executed` es
`true`. Si falla a medias, `data` lleva `changed`, `plan` y `spent_credits`, y `details.warnings` los avisos de lo
ya pagado. `spent_credits` cuenta las voces recibidas; lo de una llamada fallida consta en el libro de gasto. Una voz
recibida que la caché no admite cuenta igual, con `changed` `true`, `retryable` `false` y, si se pudo dejar la copia
de la respuesta en `voice/`, `details.recovery_path`.

- Deja `videos/<v>/voice/take-01.wav` (mono, 16 bits, 44.100 Hz) y `timings.json`. Se rehacen desde la caché; con el
  mismo guion y el mismo ffmpeg salen los mismos bytes y `changed` es `false`.
- Volumen: el algoritmo de `voz.py` (-14 LUFS con ganancia fija y `alimiter` a -1,5 dB de pico de muestra, hasta 4
  pasadas). El pico real puede quedar por encima de -1,5 dBTP: `true_peak_db` lo dice. A más de 0,5 LU del objetivo,
  aviso `LOUDNESS_OFF_TARGET`.
- Códigos: los del gasto y la voz, `SCRIPT_INVALID`, `VOICE_CACHE_INVALID` (3; también un audio que no se
  decodifica o que es más corto que sus tiempos), `TOOL_MISSING` (7, sin ffmpeg, antes de pagar), `AUDIO_TOOL_FAILED`
  (7; antes de pagar si ffmpeg no iguala una señal de prueba), `CONTENT_ROOT_NOT_WRITABLE`
  (3, caché o `voice/` sin escritura o con enlaces, antes de pagar), `INVALID_TRANSITION` (5, proyecto archivado) y
  `WRITE_LOCKED` (5, otra orden tarda demasiado; no se ha enviado nada por esta).

**`voice/review.json`** (`schemas/take-review.schema.json`): `schema_version`, `take` (1 a 3), `seed`, `verdict`
(`clean` o `review`), `findings[]` (`phrase`, el índice en `timings.json`; `text`; `kind`: `mismatch` o `slow_word`;
`at_s`; `heard[]`; `word`, solo en `slow_word`), `reviewer`, `model_sha256` (la de `model.onnx`). Sin fechas: la misma
toma da los mismos bytes.

**Tomas** (historia 4.5). `voice take --execute` admite `--max-takes` de 1 a 3 (otro valor, `USAGE_ERROR`). Sin ella
son 3, o 1 en un vídeo importado (con `legacy.source`; historia 4.9), y entonces `plan` añade
`max_takes_reason: imported_video`. En un vídeo `archived`, con o sin `--execute`: `INVALID_TRANSITION` (5), con
`details.from` y `details.allowed: []`, sin reservar nada.
La toma 1 usa la semilla del guion, o ninguna; la toma n, esa semilla (o 0) más n-1. Cada una es la voz entera:
deja `voice/take-0n.wav`, y `timings.json` y `review.json` son de la última revisada, que es la que vale
(`review.take`). `plan` añade `max_takes`; `takes[]`, `cached` y `missing` son de la primera toma y
`estimated_credits` es el peor caso, con todas. `data` añade `takes[]` (`take`, `seed`, `verdict`, `findings`) y
`review` (`path`, `take`, `seed`, `verdict`, `reviewer`, `model_sha256`; `null` sin `--execute`). Si ninguna pasa:
`TAKE_REJECTED` (3), con `details.phrases` (lo que falla en la última) y `data.takes`. Sin el extra `review`, sin el
modelo o con otra huella: `REVIEW_UNAVAILABLE` (7) antes de pagar, aunque todo esté en la caché; si el
reconocedor falla después, o no oye nada en ningún corte de una toma, el mismo código y no se pide otra toma. El
modelo no escribe cifras: un guion con ellas es `SCRIPT_INVALID` (3) antes de reservar.

`mcc voice review <video_id> --project <p> [--dry-run]` escucha la toma que nombra `review.json` (sin él, la 1) con las
frases de `timings.json` y escribe solo `review.json`; sale con 0 sea cual sea el veredicto. `data`: `changed`,
`video_id`, `take`, `seed`, `verdict`, `findings`, `reviewer`, `model_sha256`, `path` (`null` en el ensayo, que no
escribe). Códigos: `TAKE_NOT_FOUND` (4, sin toma), `SCRIPT_INVALID` (3, frases de la
toma con cifras o letras que el modelo no escribe), `MANIFEST_INVALID` (3, `review.json` o `timings.json` no válidos,
un enlace o un audio que no dura lo que sus tiempos), `REVIEW_UNAVAILABLE` (7) e `INVALID_TRANSITION` (5, proyecto
archivado, salvo en el ensayo).

`mcc video compose <video_id> --project <p> [--dry-run]` (historia 4.6; orden nueva, el arquitecto confirma el nombre)
une guion, tiempos, voz, piezas y escenas. Solo escribe en la carpeta de trabajo, así que actúa sin `--execute`. `data`:
`changed`, `video_id`, `engine`, `pieces`, `aspect`, `width`, `height`, `fps`, `duration_s`, `fingerprint`, `path`,
`inputs[]` (`path`, `sha256`) y, con `--dry-run`, `plan.creates`.

- Lee de la carpeta del vídeo `script.json`, `scenes.js`, `voice/timings.json`, la toma que nombra `voice/review.json`
  (sin él, la 1); del proyecto, `library/assets/f.woff2` si existe; y `studio/`.
- Deja `MCC_SCRATCH_DIR/studio/<project_id>/<video_id>/<fingerprint>/` con `index.html`, `assets/gsap.min.js`,
  `assets/f.woff2` y `assets/voz.wav` (la toma tal cual).
- `fingerprint`: SHA-256 del JSON canónico (claves ordenadas, sin espacios, ASCII) de `version` (1), `engine`, `pieces`
  (en su orden), `aspect`, `fps` e `inputs`, un objeto de nombre lógico a SHA-256. Los nombres son los de
  `data.inputs`: guion, escenas, tiempos, los cuatro archivos montados, el motor, la plantilla, las piezas,
  `package.json` y `package-lock.json`. No intervienen rutas absolutas, fechas ni idioma.
- Códigos: `VIDEO_NOT_FOUND` (4), `SCRIPT_INVALID` (3), `COMPOSITION_INVALID` (3: motor o pieza que no existen, con los
  disponibles, o piezas que `studio/pieces.json` declara incompatibles; formato distinto al del vídeo; archivo que falta, con `details.path`; tiempos o audio de otro guion;
  escenas que cortarían la página; un enlace), `MANIFEST_INVALID` (3), `TOOL_MISSING` (7, sin `npm ci` en `studio/`) y
  `WORK_DIR_NOT_USABLE` (3). Aviso `TAKE_NOT_CLEAN` si la toma montada no pasó la revisión.

`mcc video frames <video_id> --project <p> [--at <s>]… [--dry-run]` (historia 4.7) dibuja la composición actual, con la
red bloqueada, y añade `qa/sheet-vNNN.jpg` y `qa/sheet-vNNN.json` (`schemas/frames-sheet.schema.json`). Actúa sin
`--execute`. `data`: `changed`, `video_id`, `fingerprint`, `seconds[]`, `sheet` (`qa/sheet-vNNN.jpg`), `path`,
`sheet_sha256`, `width` y `height` de la primera hoja, y `sheets[]` con esos cinco y `seconds[]` de cada una; con
`--dry-run`, `plan.creates` en lugar de todo lo que va tras `seconds`. Sin `--at`, un fotograma a dos tercios de cada
frase. Una hoja tiene como mucho 200; con más, salen varias de rangos contiguos (hasta 50).

`mcc video frames <video_id> --project <p> --reviewed-by agent|owner --sheet <hoja>… [--dry-run]` escribe
`qa/frames-review.json` (`schemas/frames-review.schema.json`). `--sheet` es obligatorio (**lo añade la historia 4.7:
pendiente de que el arquitecto lo confirme**), es `qa/sheet-vNNN.jpg` o su ruta completa y se repite con cada hoja:
juntas tienen que cubrir todas las frases. La nota guarda `sheets[]` con `sheet` y `sheet_sha256` y se lee estricta
(sin claves repetidas ni de más, `reviewed_at` en UTC y no futuro). `data`: `changed`, `video_id`, `review` o, con
`--dry-run`, `plan.creates`.

- `video transition … render` desde `production` pide una nota cuya huella, hojas y bytes de cada hoja sean los de la
  composición de ese momento; si no, `EVIDENCE_MISSING` (`details.evidence` = `reviewed_frames`), o `TOOL_MISSING` (7)
  si faltan las dependencias para calcular la huella.
- Códigos: `FRAMES_FAILED` (3; `details.failures[]` con `code`, `second` —`null` al cargar— y `message`; los códigos son
  `PAGE_ERROR`, `CONSOLE_ERROR`, `NETWORK_REQUEST`, `FONT_NOT_LOADED`, `NO_TIMELINE`, `FRAME_SIZE`, `EMPTY_FRAME` y
  `NOT_REPEATABLE`), `SAMPLER_FAILED` (7), `TOOL_MISSING` (7, sin Node, Chrome o dependencias), `SHEET_NOT_FOUND` (4),
  `SHEET_CHANGED` (5, la hoja o su ficha no son las generadas), `SHEET_STALE` (5, la composición cambió),
  `SHEET_INCOMPLETE` (3, falta alguna frase), `USAGE_ERROR` (2) y los de `video compose`.

`mcc video render <video_id> --project <p> [--preview] [--actor] [--dry-run]` (historia 4.8). Actúa sin `--execute`.
`data`: `changed`, `video_id`, `kind`, `fingerprint`, `render` (la entrada de `renders[]`), `path`, `provenance`,
`status`, `measures` y `quality` (`profile`, `passed`; `null` en una vista previa); con `--dry-run`, `plan`
(`creates`, `from`, `to`). El progreso va a stderr. Aviso: `ISOLATION_PROXY_ONLY` (el sistema no da un espacio de red
propio y solo aísla el *proxy*).

- El render final pide la hoja revisada de la composición actual y un vídeo en `production`, `render` o `approved`.
  `production` pasa a `render` al empezar; si el control pasa, queda en `review`, y si no, en `production` (uno
  `approved` sigue igual). La vista previa vale en cualquier estado salvo `archived` y no lo cambia.
- `video transition … review` desde `render` pide un control superado del render final vigente, de la composición
  actual y no rechazado (`quality_passed`); `… production`, un control fallado (`quality_failed`).
- Códigos: `QUALITY_FAILED` (3; `details.failures[]`, `measures`, `path` del archivo apartado, `profile` y
  `expected_frames`), `RENDER_FAILED` (3; `details.asked[]` si pidió algo a la red, o `details.log`),
  `REVISION_CONFLICT` (5, la composición cambió), `EVIDENCE_MISSING` (3), `INVALID_TRANSITION` (5), `WRITE_LOCKED`
  (5, hay otro render del vídeo), `RENDER_CHANGED` (5, lo renderizado cambió entre medir y registrar), `TOOL_MISSING` (7).

`mcc video trim <video_id> --project <p> --render <render_id> --in <s> --out <s> [--actor] [--dry-run]` (historia 10.5).
Solo vídeo generado, y actúa sin `--execute`. Guarda un tramo de la última versión final como otra versión final, que queda en
`review`; si el vídeo estaba aprobado, retira la aprobación. `data`: `changed`, `video_id`, `kind`, `parent_render_id`,
`trim`, `duration_s`, `render`, `path`, `provenance`, `status`, `measures` y `quality`; con `--dry-run`, `plan`. El progreso va a
stderr con la etapa `trim`.

- `--in` y `--out` son segundos de esa versión y van al fotograma más cercano; el de `--out` no se incluye.
- Recortar un recorte vuelve a codificar desde la versión sin recortar. Ninguna versión anterior cambia.
- Pasa el mismo control que un render final. Si no lo pasa, `QUALITY_FAILED` no cambia nada del vídeo, tampoco `qa/quality.json`.
- Aviso `QUALITY_NOT_WRITTEN`: el recorte está registrado, pero no se ha podido escribir su `qa/quality.json`.
- Códigos: `TRIM_INVALID` (3, con `details.duration_s` y `min_s`: fuera de la versión, menos de 1 segundo o entera), `WRONG_VIDEO_KIND`
  (3), `RENDER_SUPERSEDED` (5), `RENDER_NOT_FOUND` (4), `INVALID_TRANSITION` (5, ni `review` ni `approved`), `EVIDENCE_MISSING` (3, no
  consta cómo se hizo), `INVALID_IDENTIFIER` (3), `MANIFEST_INVALID` (3, perfil de salida
  desconocido), `RENDER_CHANGED` (5), `RENDER_FAILED` (3), `QUALITY_FAILED` (3), `WRITE_LOCKED` (5) y `TOOL_MISSING` (7).

**Gasto (JSONL)**, `projects/<p>/spend/<yyyymm>-<host_id>.jsonl` (historia 4.3): `schema_version`, `entry_id` (`spn_` y un
ULID), `at` (UTC, con `+00:00`), `host_id`, `provider`, `unit`, `kind`, `amount`, `quote_id`, `subject_id`,
`request_id`, `reservation_id`, `assumed`, `actor`, `authorized_by`, `source`. Están todos los campos (los que no
aplican, `null`) y no se admite ninguno más. El mes del nombre es el de `at` en Europe/Madrid. Solo se añaden líneas.

- `kind`: `quoted` (gasto rechazado, con su `quote_id`), `approved` (lleva `actor`, `authorized_by: owner` y
  `source`), `reserved`, `used` (la concesión se gastó: la llamada puede haber salido), `settled` (`amount` es el coste
  real, aunque pase de lo reservado; con `assumed: true` no constó y es lo reservado) y `released` (el proveedor no
  recibió o rechazó la petición, o la puerta retira una reserva sin línea `used`). Un uso y un cierre nombran su
  reserva en `reservation_id`; cada reserva admite uno de cada.
- La concesión se ata a su reserva: usarla, liquidarla o liberarla relee esa línea, que debe ser de esta máquina y
  coincidir en proyecto, servicio, unidad, cantidad y `subject_id`. Solo vale el día (Europe/Madrid) de su reserva y
  mientras su aprobación, si la lleva, no tenga 24 horas; si no, se libera y se rechaza (`GRANT_REJECTED`).
- Un presupuesto sin aprobar caduca a las 24 horas de `quoted`.
- El gasto de un día o de un mes es lo liquidado más lo reservado sin cerrar de las reservas de ese día o mes de
  Europe/Madrid, sumando los libros de todas las máquinas. Una reserva sin cierre a las 24 horas cuenta como gastada.
- Con una línea ilegible, repetida o incoherente, una fecha futura en más de 5 minutos o un archivo ajeno en `spend/`,
  no se concede nada (`MANIFEST_INVALID`, con `details.path` y `details.line`).
- Cada reserva se relee con los libros de todas las máquinas y se retira si ya no cabe.
- **Límite conocido, pendiente de que Miguel lo acepte:** mientras dos máquinas no sincronicen sus libros, cada una
  dispone del tope entero. El exceso no se limita a una operación: con tope 1.000, dos copias sin sincronizar gastaron
  2.000 (10 × 100 cada una). La cota es un tope completo por máquina. Posible trabajo futuro, sin diseñar ni construir:
  repartir el tope en una cuota por máquina.

`mcc budget status --project <p>` no escribe nada: `data.date` (Madrid), `blocked` (`null`, `store_paused`,
`project_paused` o `project_archived`), `items[]` (`provider`, `unit`, `day` y `month` con `cap`, `spent`, `reserved`
y `remaining`; `assumed` y `overrun` del mes y `stale_reservations`), `quotes[]` (`quote_id`, `provider`, `unit`, `amount`,
`subject_id`, `state`: `pending`, `approved`, `expired` o `used`) y `problems[]` (`path`, `line`, `reason`). Con
`blocked` o `problems`, `remaining` es 0. Avisos: `LEDGER_UNREADABLE`, `SPEND_ASSUMED` y `SPEND_OVERRUN`
(lo que el coste real pasó de lo reservado; liquidar la concesión devuelve el mismo aviso).

**Credenciales y voz** (historia 4.3). `credential_ref` se resuelve como `MCC_SECRET_<REF>`, llavero (servicio `mcc`,
cuenta `<REF>`) o proxy (sin cabecera). Sin credencial y en modo `keychain`: `CREDENTIAL_MISSING` (3), antes de
reservar. ElevenLabs usa `<REF>` = `ELEVENLABS`: `POST /v1/text-to-speech/{voice_id}/with-timestamps` con
`output_format=mp3_44100_128`; el cuerpo lleva `text`, `model_id` y, solo si existen, `voice_settings`, `seed`,
`previous_text` y `next_text`. De la respuesta: `audio_base64`, `alignment` y la cabecera `character-cost`. Se estima
un crédito por carácter de `text`. Errores: `AUTH_REJECTED` (8, 401 o 403) y `PROVIDER_UNAVAILABLE` (8), con
`details.status`, `credential_ref` y, si es un código conocido, `provider_status`. Se libera la reserva si no hubo
conexión o con 400, 401, 402, 403, 404, 413, 422 o 429; en cualquier otro fallo cuenta lo reservado, o el
`character-cost` si es mayor (entonces `details.warnings` lleva `SPEND_OVERRUN`). Si algo queda contado, `retryable`
es `false`: antes de pedirla otra vez se revisan la cuenta y el libro de gasto. Solo es `true` al no poder conectar y
con un 429 sin coste. Avisos: `CREDENTIAL_PROXY`, `SPEND_ASSUMED`, `SPEND_NOT_SETTLED` y `SPEND_OVERRUN`.

`mcc budget approve <quote_id> --project <p> --source <origen> [--actor] [--dry-run]`: `data.changed`, `data.quote`
(`quote_id`, `provider`, `unit`, `amount`, `subject_id`, `approved_at`, `expires_at`, `source`) y, en el ensayo,
`data.plan.changes`. Permite una sola operación de ese `subject_id`, por esa cantidad como máximo, durante 24 horas;
no cambia ningún tope. Evento `budget.approved` con `subject_id` = `quote_id`.

Códigos: `BUDGET_REQUIRED` (6; `details.quote_id`, `estimated`, `provider`, `unit` y `reason`: `no_budget`, `daily` o
`monthly`), `SPENDING_BLOCKED` (6; `details.reason`), `GRANT_REJECTED` (6), `QUOTE_NOT_FOUND` (4), y `ALREADY_EXISTS`
(5) para un `request_id` ya cobrado.

`mcc brain compare <format|hook> --project <p> [--platform <red>] [--length-class <short|largo>] [--metric <m>]`
(historia 3.4) no escribe nada. `--metric` es un campo numérico de la medición (`views` si falta). Lee
`videos/*/metrics/<account_id>.jsonl`; la red es la de la cuenta.

- `data`: `project_id`, `niche`, `field`, `metric`, `groups[]`, `unmeasured`, `excluded[]` e `incomplete`.
- `groups[]`, uno por red y tipo: `niche`, `platform`, `length_class`, `result` (`suficiente` o `insuficiente`),
  `unmeasured` y `options[]` (`value`, `median`, `count`, `min`, `max`, `insufficient`, `videos[]`), de mayor a menor
  mediana. No se nombra ganador.
- `excluded[]`: `video_id` y `reason`. De una línea o archivo, además `account_id` y `line` (o `null`):
  `unreadable_line`, `unreadable_file`, `unknown_account`, `missing_source`, `missing_date`, `invalid_date`,
  `invalid_age`, `invalid_value`; añaden `MEASUREMENT_EXCLUDED` e `incomplete: true`. De un vídeo: `no_measurement`
  (con `platform`), `no_network` y `no_niche`; no son datos rotos. `no_niche` pone `incomplete: true`. Un
  `video.json` que no se lee, o un archivo donde va `metrics/` o `publications/`, va en `warnings` con su código e
  `incomplete: true`. La orden sale con 0.
- `--platform` solo deja fuera sin avisar un vídeo cuyas mediciones y publicaciones son todas de otras redes. La
  cuenta ilegible de una medición o publicación sale como `unknown_account`; un vídeo sin red, como `no_network`, que
  con filtro añade aviso e `incomplete: true`.

## Publicación y medición (E05)

**`publications/<account_id>.json`**

| Campo | Significado |
|---|---|
| `publication_id`, `video_id`, `account_id`, `status` | Una por vídeo y cuenta |
| `render_id`, `sha256` | Lo aprobado; se comprueba otra vez al publicar. `null` solo en una importada cuyo archivo ya no está: enviada, o borrador con `legacy_digest` |
| `caption`, `title`, `privacy`, `ai_label`, `cover_at_s` | Texto y opciones. `ai_label` no puede ser `false` en vídeo generado |
| `scheduled_at` | Con desfase horario |
| `experiment` | Copia congelada al programar |
| `source` | De dónde sale la confirmación de usar el mismo archivo en otra cuenta |
| `imported` | Traída del sistema antiguo, ya enviada: solo entonces `caption` y las horas pueden faltar |
| `time_unknown` | Opcional; de `published_at` solo consta el día (historia 5.7) |
| `legacy_digest` | Opcional; lo último que la importación escribió en una pendiente: si no coincide, la cambió `mcc` |
| `owner_confirmation` | Opcional; referencia al mensaje de Miguel que acepta un envío sin huella. Se escribe a mano (historia 5.7) |
| `attempts[]` | `attempt_id`, `host_id`, `started_at`, `remote_handle`, `commit_started_at`, `outcome` (`pending`, `published`, `rejected`, `unknown`), `error` |
| `post_id`, `url`, `published_at` | Tras publicar |

```python
class Publisher(Protocol):
    def validate(self, post: Post, media: MediaInfo) -> list[Violation]: ...
    def prepare(self, account: Account, post: Post, file: Path) -> RemoteHandle: ...
    def commit(self, account: Account, handle: RemoteHandle) -> PublishedPost: ...
    def find_recent(self, account: Account, limit: int) -> list[PublishedPost]: ...
```

`commit` lanza `CommitRejected` cuando la red responde que no, y `CommitOutcomeUnknown` en cualquier otro caso
(corte, tiempo agotado, 5xx). `MetricsSource` (`followers()` y `fetch(post_id, private=…)`, de una cuenta) pertenece a
`mcc.metrics`; un adaptador de red puede implementar los dos puertos.

Errores (historia 5.3, pendientes de confirmar por el arquitecto): `PUBLICATION_INVALID` (salida 3),
`PUBLICATION_NOT_FOUND` (4), `ALREADY_PUBLISHED` y `DUPLICATE_CONTENT` (5).

- `publish schedule <video_id> --project --account --at [--source]`: `data.changed`, `data.publication`,
  `data.scheduled_at_local` y `data.blocks`. `publish unschedule`: `data.changed`, `data.publication_id` y `data.status`.
  Eventos `publication.scheduled` y `publication.unscheduled`.
- `publish preflight <video_id> --project --account`: `data.ready`, `data.impediments[]` (`code`, `detail`),
  `data.violations[]` (`rule`, `limit`, `measured`) y `data.publication`; con algo en contra, `ok: false` y los dos
  listados también en `error.details`. Además de los del permiso, `code` puede ser `publication_unreadable`,
  `publication_not_found`, `publication_mismatch`, `publication_sent`, `publication_text`,
  `publication_render_not_approved`, `publication_file`, `duplicate_content`, `source_required`,
  `duplicate_identity`, `video_manifest_missing`, `not_scheduled` y `schedule_expired`.
- `publish preflight … --upload [--execute]` (historia 5.4): ensaya la subida sin publicar. Añade `data.plan` (`uploads`,
  `sha256`, `runs_here`) y `data.upload`, que es `null` sin `--execute` y con él lleva `remote_handle` y `attempts`.
  Errores propios: `NOT_THE_RUNNER` (5), `ACCOUNT_NOT_FOUND` (4) si la credencial no alcanza la cuenta,
  `CREDENTIAL_MISSING` (3), `RENDER_CHANGED` (5), y `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8). Los de la red llevan
  `attempts` en `error.details` y, si hubo respuesta, `status`, `code` y `subcode`.
- `queue list --account` (historia 5.4): `data.account` (`account_id`, `enabled`, `runner`, `host_role`, `max_per_day`,
  `sent_today`, `sent_undated`), `data.items[]` (lo programado, por orden de hora, con `project_id`, `publication_id`, `video_id`,
  `status`, `scheduled_at`, `scheduled_at_local` y `due`), `data.sending[]` (lo que está en `publishing`), `data.failed[]` (lo que
  la red rechazó) y `data.copies[]` (copias de un archivo que cambiaron dos máquinas).
- `queue tick --account` sin `--execute`: `data.changed: false`, `data.account` y `data.plan` (`ready`, `publication`
  con los campos de `queue list`, y `impediments[]` y `violations[]` como en `preflight`). Añade los impedimentos
  `not_the_runner`, `send_in_progress` y `daily_limit_reached`, y `abandoned[]`, lo que cerraría antes por llevar más
  de 60 minutos, y `expired[]`, lo que retiraría por llevar más de `stale_after_h` de retraso. Sale con 0 aunque haya impedimentos; sin ninguna vencida, `publication` es `null`. Sale con 3
  (`MANIFEST_INVALID`) si no puede leer una publicación y con 7 (`TOOL_MISSING`) sin `ffprobe`.
- `queue tick --account --execute [--actor]` (historia 5.4): `data.changed`, `data.account`, `data.plan`, `data.closed[]`,
  `data.retired[]` (historia 5.5: `project_id`, `publication_id`, `video_id` y `scheduled_at`, la hora que tenía) y, si
  llegó a empezar, `data.publication` (`project_id`, `publication_id`, `video_id`, `status`, `post_id`, `url`, `published_at` y
  `attempt`), también en los errores. Puede pasar de 10 minutos. Errores propios: `NOT_THE_RUNNER`, `SEND_IN_PROGRESS` y
  `REVISION_CONFLICT` (5), `AUTHORIZATION_REQUIRED` (6), `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8) y
  `PUBLICATION_UNKNOWN` (9). Eventos `publication.sending`, `publication.published`, `publication.failed` y
  `publication.unknown`. Una caducada vuelve a `draft` con el evento `publication.expired` y el aviso
  `PUBLICATION_EXPIRED`, o `PUBLICATION_NOT_RETIRED` si no se puede escribir; en la misma ejecución sigue la siguiente.
  Los errores llevan los códigos de los avisos en `error.details.warnings`.
- Reserva en `queue tick` (historia 5.5): si no hay nada vencido, ya es `reserve_after` y ese día no hay nada enviado,
  dudoso ni pendiente, sale la reserva más antigua que esté lista. Sin `--execute` se anuncia en `data.plan.reserve`
  (`project_id`, `video_id` y `not_ready[]`, con `impediments[]`), que es `null` si no hay hueco. Avisos: `RESERVE_USED`,
  `RESERVE_MISSING`, `RESERVE_NOT_READY`, `RESERVE_UNREADABLE` y `RESERVE_NOT_CLEARED`.
- `publish reconcile <video_id> --project --account [--execute] [--not-published --source] [--actor]` (historia 5.4):
  `data.changed`, `data.publication` y `data.plan` (`closes_abandoned` y `asks_the_account`, solo sin `--execute`).
  Sigue en duda: `PUBLICATION_UNKNOWN` (9). Otros errores: `SEND_IN_PROGRESS`, `INVALID_TRANSITION`, `NOT_THE_RUNNER` y
  `REVISION_CONFLICT` (5), `PUBLICATION_NOT_FOUND` (4) y los de la red (8).

**Medición (JSONL)**: `publication_id`, `window_day` (2, 7 o 28), `age_days`, `fetched_at`, `views`, `reach`, `likes`,
`comments`, `shares`, `saves`, `avg_watch_s`, `retention_pct`, `followers`, `missing` (campo y motivo) y `source`
(de dónde sale; sin ella o sin `fetched_at` la línea no es un hecho, INV-9). Cumple
`schemas/metric-snapshot.schema.json`. Motivos de `missing`: `permission_missing`, `not_returned` y `duration_unknown`; las
importadas usan los suyos.

`mcc metrics collect --account [--execute] [--actor]` (historia 5.6): `data.changed`, `data.account` (`account_id`, `enabled`,
`runner`, `host_role`, `timezone`), `data.plan` (`measures[]` y `closes[]`; `null` con `--execute`), `data.measured[]` (la línea
con su `project_id` y `video_id`), `data.closed[]`, `data.lost[]` (ventanas perdidas), `data.unmeasurable[]` (`reason`:
`post_id_missing` o `published_at_missing`), `data.failed[]` (`code`, `detail`) y `data.missing_permission`. Si algo falla, lo
demás se guarda y la orden sale con el mismo `data` y el error del primer fallo, salvo un límite o un rechazo de Meta, que
va delante; `not_attempted` es lo que no se consultó tras él. Errores: `NOT_THE_RUNNER`, `REVISION_CONFLICT` e
`INVALID_TRANSITION` (5), `MANIFEST_INVALID` (3), `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8). Aviso `STATISTICS_PERMISSION_MISSING`. Evento `publication.measured`.

## Ensayo en paralelo (E05)

`mcc migrate shadow-run --from <carpeta> --project --account --at HH:MM` (historia 5.8): repite `migrate legacy` sobre
ese proyecto y decide como si fuera esa hora de hoy en la zona de la cuenta. No usa la red ni crea intentos.
`data.changed` y `data.decision`, que es la línea que añade a `projects/<p>/shadow/<yyyymm>-<host_id>.jsonl`. Cumple
`schemas/shadow-entry.schema.json`:

- `day`, `at` (la hora ensayada), `decided_at` y `late` (el ensayo acabó después de esa hora; aviso `SHADOW_LATE`).
- `imported` y `problem`: si la importación falla, el día no vale.
- `publishes`, `publication` (`kind` es `queue` o `reserve`) e `impediments[]` (`code`, `detail`).
- `ignored[]`: lo que se aparta por ser un ensayo (`quality_not_passed` de un vídeo importado).
- `left_out[]` (`source`, `publication_id`, `reasons`): lo que la rutina antigua podría publicar y aquí no está en la
  cola, porque quedó en borrador o no se pudo leer o emparejar.

Si la importación falla, la línea se guarda y la orden sale con su error y el mismo `data`. Errores: `ACCOUNT_ENABLED` (5) con
la cuenta encendida, `LEGACY_SOURCE_INVALID` (3) también si la carpeta es de otro proyecto o cuenta, `USAGE_ERROR` (2).

`mcc migrate shadow-report --from --project --account --at HH:MM [--at …] [--since] [--explain <id> --reason [--actor]]`
(historia 5.8): compara cada día, del primer ensayo (o `--since`) a ayer, con `publicados-instagram.json`. `--at` lleva todas
las horas de la rutina. `data.changed`, `data.clean_days` (los últimos seguidos en `clean` o `explained`) y `data.days[]`:

- `day`, `status` (`clean`, `explained`, `different` o `incomplete`), `mcc[]` y `legacy[]` (`reference`, `sha256`, `text`,
  `at`), `impediments[]` y `left_out[]`.
- `differences[]`: `id`, `kind` (`only_mcc`, `only_legacy`, `video`, `text`, `time`, a más de 15 minutos, o `repeated`, si `mcc`
  volvería a enviar lo ya publicado), los dos lados y `explanation`. El `id` sale de los dos lados: si uno cambia, la explicación deja de valer.
- `problems[]`, que dejan el día en `incomplete`: `rehearsal_missing:<hora>`, `rehearsal_late:<hora>`,
  `rehearsal_<código>:<hora>` (la importación falló), `rehearsal_undeclared:<hora>` (un ensayo a una hora que no se ha
  dicho), `legacy_unconfirmed`, `legacy_time_unknown`, `legacy_register_contradicted` (la cola antigua lo da por publicado y
  el registro no: desde el día en que tocaba y 7 más, porque no se sabe cuándo salió) y `legacy_register_unreadable` (una línea sin fecha: los días entre sus vecinas).

Con `--explain` añade a `shadow/` una línea de `type` `explanation` (motivo, autor y fecha). Errores: `DIFFERENCE_NOT_FOUND`
(4), `MANIFEST_INVALID` (3) con una línea ilegible en `shadow/`, `LEGACY_SOURCE_INVALID` (3). Avisos `SHADOW_FILE_IGNORED` y
`LEGACY_REGISTER_UNREADABLE`.

## Relevo (E05)

`mcc migrate export-registry --from <carpeta> --project --account --to <archivo>` (historia 5.10): escribe un
`publicados-instagram.json` nuevo con las líneas del antiguo, tal cual, más lo que `mcc` envió (`publicado`) o pudo
enviar (`enviado`). `huella` está en todas las líneas y es `null` si no se conoce. Si `mcc` envió otro render, añade además
una línea `enviado` con la huella del archivo antiguo. `data.changed`, `data.path`, `data.lines` y:

- `kept`: cuántas líneas son del registro antiguo.
- `added[]` y `without_fingerprint[]`: `project_id`, `publication_id`, `file` y `state`.
- `queue_pending[]` (`card`, `scheduled`): lo ya enviado que la cola antigua volvería a intentar.
- `missing[]`: el registro o la cola antiguos, si no están.

Errores: `OUTPUT_PATH_INVALID` (3, con `details.reason`: `inside_source`, en la carpeta antigua o en el almacén; `exists`,
`no_folder`, `not_a_file` o `unwritable`), `LEGACY_SOURCE_INVALID` (3) y `MANIFEST_INVALID` (3). Avisos:
`ACCOUNT_STILL_ENABLED`, `NOT_THE_RUNNER`, `LEGACY_REGISTER_MISSING`, `EXPORT_WITHOUT_FINGERPRINT` y `LEGACY_QUEUE_PENDING`.

`mcc migrate relief-check --from --project --account --at HH:MM [--at …] [--done <criterio>=<referencia> …] [--actor]`
(historia 5.10): dice si la cuenta puede pasar a `mcc`. No enciende nada. `data.ready`, `data.changed`, `data.source`
(la carpeta mirada) y `data.criteria[]` (`criterion`, `met`, `details`), siempre todos:

- Medidos: `shadow_days` (7 días limpios seguidos hasta ayer), `import_complete` (`details.missing[]`: `source`, `reason` y
  `sha256`), `no_doubts`, `routine_paused` (existe `diario/PAUSA`) y `free_window` (nada previsto en 4 horas en ninguna cola).
- Con referencia: `videos_rebuilt`, `upload_rehearsed`, `metrics_equal` y `cut_simulated`.

Solo si está listo añade al historial el evento `account.relief_ready`, con la carpeta y las referencias en `reason`. No estarlo no es un
error. Errores: `ACCOUNT_ENABLED` (5), `USAGE_ERROR` (2) y los de `shadow-report`.

`mcc publish enable --account --source <mensaje> [--execute] [--actor]` (historia 5.10): hace que `mcc` publique en esa
cuenta. Sin `--source`, `USAGE_ERROR` (2). Sin `--execute` no cambia nada: `data.plan` dice si se puede (`changes`) y qué
lo impide (`impediments[]`: `code` y `detail`). Con `--execute` falla con el primer impedimento y todos sus códigos en
`details.impediments`:

- `no_standing_authorization`, `platform_unsupported` y `credential_not_valid`: `AUTHORIZATION_REQUIRED` (6).
- `doubtful_send`: `PUBLICATION_UNKNOWN` (9). Se cierra con `mcc publish reconcile`.
- `relief_not_ready`: `RELIEF_REQUIRED` (5). La cuenta tiene publicaciones del sistema antiguo y no consta un
  `account.relief_ready` de los últimos 60 minutos y posterior al último encendido o apagado.

`mcc publish disable --account [--actor]` la apaga en el acto, sin origen y sin comprobar nada, también con el almacén en
pausa. Las dos devuelven `data.changed`, `data.account_id` y `data.enabled`, y anotan `account.publishing_enabled` o
`account.publishing_disabled` con autor y origen en el historial de cada proyecto que usa la cuenta.

## Resumen de un proyecto

`mcc status --project <id>` (historia 5.8, INV-11.9). Solo lee y no usa la red. `data.project_id`, `data.status`,
`data.accounts[]` (`account_id`, `enabled`, `credential_status`, `queue[]`, `sending[]`, `failed[]`,
`copies[]`, `measurements[]`, `measurements_failed[]` y `unmeasurable[]`, solo de ese proyecto), `data.spend[]` (como `budget status`) y `data.alerts[]`, lo que está en rojo:
`code`, `account_id`, `publication_id`, `video_id` y `detail`. Códigos: `publication_late` (vencida y en la cola),
`publication_unconfirmed`, `publication_failed`, `publication_copy` (dos copias del archivo),
`publication_unmeasurable`, `account_stopped` (credencial rechazada), `store_paused`, `project_paused`, `project_archived`,
`spend_unreliable` y `unreadable`. Lo que no se pudo leer sale como `null` y con su alerta. Con alertas la orden termina bien. Si lo impide
un archivo de otro proyecto, no se nombra (INV-13). Los conflictos con la nube se ven con `mcc sync status`, que usa la red.

## Sincronización (E06)

```python
class StorageBackend(Protocol):
    def capabilities(self) -> frozenset[str]: ...
    def snapshot(self, project_id: str) -> Snapshot: ...
    def upload(
        self, project_id: str, files: Sequence[FileRef], versions_dir: str
    ) -> TransferReport: ...
    def download(
        self, project_id: str, files: Sequence[FileRef], versions_dir: str
    ) -> TransferReport: ...
```

`mcc project set-sync <proyecto> --remote <nombre>:<carpeta> [--include-raw --source <mensaje>] | --off` escribe `sync` en
`project.yaml`. El nombre lleva letras, números, `_` o `-`; la carpeta, partes separadas por `/` con letras, números,
espacios, `_`, `-` o `.`, que no empiezan por `.` ni se llaman `projects`, `accounts`, `shared` o `_versions`. Otra cosa sale
con `SYNC_REMOTE_INVALID` (3). La base cumple `schemas/sync-base.schema.json`.

La comparación a tres bandas es dominio, no del adaptador. Un `.jsonl` cuya versión larga empieza por todos los bytes de la
corta toma la larga, diga lo que diga la base; una voz de `shared/voice-cache/` distinta en cada lado se queda en los dos:

| Local frente a base | Remoto frente a base | Resultado |
|---|---|---|
| Igual | Igual | Nada |
| Nuevo o cambiado | Igual o ausente en ambos | `push` lo sube |
| Igual | Nuevo o cambiado | `pull` lo baja |
| Cambiado | Cambiado, mismo contenido | Nada; se actualiza la base |
| Cambiado | Cambiado, distinto contenido | Conflicto |
| Borrado | Igual | Se informa como borrado; no se propaga |
| Igual | Borrado | Se informa como borrado; no se propaga |
| Borrado | Cambiado | Conflicto |
| Cambiado | Borrado | Conflicto |
| Borrado | Borrado | Se informa; no se propaga |

**Marca de limpieza (E06-REQ-11).** Un render quitado de la nube se anota con una línea de `events/`
(`schemas/event.schema.json`) por archivo: `type` `sync.cloud_cleaned`, `subject_id` la ruta relativa al proyecto
(`videos/<vídeo>/renders/<archivo>`), `from` el `video_id`, `to` el SHA-256 que tenía y `remote` el valor de
`sync.remote` del proyecto en ese momento (el mismo que decide si vale la base). `sync.cloud_restored`, con los mismos
campos, la anula. `sync.cloud_cleanup_started`, con los mismos campos, se anota y se sube antes de quitar el archivo y
marca igual que `sync.cloud_cleaned`, que se anota cuando ya se ha visto que no está. Solo cuentan los eventos cuyo
`remote` es el que se está mirando: los de otro, o sin `remote`, ni marcan ni anulan. De cada ruta vale el último (`at`
y, a igualdad, `event_id`), de los `events/*.jsonl` de los dos lados. Solo se marcan vídeos de `renders/`, con la ruta
escrita como la del archivo (mayúsculas incluidas). La marca cuenta si la nube no tiene el archivo y aquí está la huella
marcada o no está: sale como `cloud_cleaned`, no como borrado, pendiente ni conflicto, y ni `push` ni `resolve` lo
suben. Con otra huella aquí, o con el archivo en la nube, vale la tabla. Si aquí no hay copia, `status`, `push`, `pull`
y `cleanup` avisan con `NO_LOCAL_COPY`; si la hay, `push` (plan y ejecución) avisa con `CLOUD_CLEANED_NOT_PUSHED`. Los
dos avisos dan cuántos son y las primeras cinco rutas. Un registro de `events/` de más de 64 MiB que haya que leer es
`SYNC_FILE_UNREADABLE` (3): no se lee a medias.

Un `.jsonl` solo cambia en un lado si la versión larga continúa a la corta; si no, es conflicto, diga lo que diga la base.
Los nombres que un Mac toma por el mismo (mayúsculas, acentos NFC o NFD), o un archivo donde el otro lado tiene una carpeta,
son conflicto. Una voz borrada se informa como borrada aunque haya cambiado en el otro lado.

`mcc sync status --project <proyecto> [--common] [--limit <n>] [--cursor <c>]` no escribe nada. Sin remoto responde
`data.configured: false`. Con él da `unit`, `summary` (archivos y bytes por clase, y lo excluido por motivo),
`local_only`, `remote_only`, `differs`, `deleted_both`, `excluded` y `next_cursor`; `cloud_cleaned` solo está si la
página tiene alguno, y en `summary.differences` sus bytes son los de la copia local (0 sin ella). Fallos: `SYNC_REMOTE_INVALID` y
`SYNC_FILE_UNREADABLE` (3), `REVISION_CONFLICT` (5), `TOOL_MISSING` (7), `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8).
Cada clase de `summary.differences` da `files` y `bytes`, del lado que se copiaría (`pull`, el de la nube); `conflict` y
`kept_both` dan `local_bytes` y `remote_bytes`. Un `remote_duplicate` con archivo local sale en `differs`.
El puerto es `CloudBackend` (`check_type`, `list_files`, `list_folder`, `read`, `download`, `upload`).

`mcc sync push --project <proyecto> [--execute] [--new-folder]` sube lo que solo cambió en local; sin `--execute` da el
plan y no escribe nada. `data`: `unit`, `changed` (algo ha cambiado en la nube, también si la orden falla), `plan`
(`files` con `path`, `action` `add` o `replace` y `size_bytes`; `total_bytes`), `uploaded`, `pending` (`path`, `reason` y,
si hay otros bytes guardados, `kept_in`), `withheld`, `kept_originals`, `not_pushed`, `conflicts`, `excluded` y
`versions`. Con `ok: false`, `data` es el mismo, con sus avisos en `data.warnings`. Los motivos de `pending` son
`not_attempted`, `held`, `withheld_reference`, `unterminated_line`, `changed_local`, `changed_remote`, `secret_content`,
`attempted_failed`, `cloud_conflict`, `verify_failed` y `version_not_kept`. El aviso `SYNC_FILE_WITHHELD` dice que hay
archivos que no viajan por parecer llevar una clave. Fallos: `SYNC_NOT_CONFIGURED`, `SYNC_SECRET_FOUND` y
`CONTENT_ROOT_NOT_WRITABLE` (3), `SYNC_CONFLICT`, `SYNC_REMOTE_ABSENT`, `REVISION_CONFLICT` y `WRITE_LOCKED` (5) y
`SYNC_VERIFY_FAILED` y `PROVIDER_UNAVAILABLE` (8).

`mcc sync pull --project <proyecto> [--common] [--remote <nombre>:<carpeta>] [--execute]` baja lo que solo cambió en la
nube; sin `--execute` da el plan y no escribe nada. `--remote` solo se admite si aquí no hay `project.yaml`
(`ALREADY_EXISTS`, 3) y no va con `--common`. `data`: como en `push`, con `downloaded` en lugar de `uploaded`, `not_pulled`
en lugar de `not_pushed`, `kept` (por archivo reemplazado, dónde quedó la versión anterior:
`_versions/<ejecución>/<ruta en el almacén>`) y sin `versions`. `conflicts[].change` puede ser además `own_log` o
`conflict_copy` o `unexpected_file`. Los motivos de `pending` son `not_attempted`, `held`, `withheld_reference`,
`unterminated_line`, `changed_local`, `changed_remote`, `secret_content`, `verify_failed`, `invalid_publication`,
`locked`, `name_clash` y `linked_path`. `permission_changes` lista `path` y `fields` de lo que cambia permisos, topes,
remoto o cuentas, con el aviso `SYNC_PERMISSIONS_CHANGE`. Fallos: los de `push` más `MANIFEST_INVALID` y
`SCHEMA_TOO_NEW` (3) y `WRITE_LOCKED` (5). Un registro sin fin de línea es `REVISION_CONFLICT` (5), también en `push`.
`push` admite también `--common`. Un `cloud_cleaned` sale en `not_pushed` o `not_pulled`. Si el `video.json` de su
vídeo va en el plan, `push` y `pull` avisan con `RENDER_NOT_IN_CLOUD` y la ruta, y solo dicen que el manifiesto viaja
si no queda retenido ni pendiente; `resolve` de la carpeta del vídeo avisa igual.

Con conflictos, `push` y `pull` salen con `SYNC_CONFLICT` (5) y `data.conflicts`, con y sin `--execute`; con
`--execute` copian lo demás salvo los vídeos afectados (`data.set_aside`). Un conflicto en `project.yaml`, `events/` o
`spend/`, o un nombre repetido en la nube, no deja copiar nada. Con un vídeo en conflicto, `project.yaml` espera
(`SYNC_MANIFEST_HELD`).

`mcc sync resolve <ruta> --project <proyecto> [--common] [--keep local|remote] [--plan <plan_id>] [--execute]
[--source <mensaje>]` resuelve un archivo en conflicto o la carpeta de un vídeo. Sin `--execute` no cambia nada y deja la
copia de la nube en `MCC_SCRATCH_DIR/sync/`. `RESOLVE_REFUSED` también si la elección devolvería una aprobación o un
vídeo retirado o sustituido, si es `project.yaml` y algún vídeo aún puede retirarlo, o si una resolución con el otro
lado quedó a medias. `AUTHORIZATION_REQUIRED` si permite más o acerca una publicación al envío. `data`: `unit`, `changed`, `path`, `keep`, `plan` (`plan_id` y `files` con
`path`, `change`, `local` y `remote` —`sha256`, `size_bytes`, `path`— y `fields`), `needs_source`, `history`, `resolved`,
`kept` y `remaining_conflicts`. Para un registro, `data.lines` (`path`, `missing_local`, `missing_remote`). Fallos:
`USAGE_ERROR` (2), `PATH_OUTSIDE_PROJECT` y `SYNC_SECRET_FOUND` (3), `RESOLVE_REFUSED`, `REVISION_CONFLICT`,
`SYNC_REMOTE_ABSENT` y `WRITE_LOCKED` (5), `AUTHORIZATION_REQUIRED` (6) y los de la nube (8). Evento:
`sync.conflict_resolved`.

`mcc project set-cleanup <proyecto> --after-days <n>` (1 o más; otra cosa es `MANIFEST_INVALID`, 3) escribe
`sync.cleanup_after_days` en `project.yaml`, opcional y 14 si falta; `set-sync` lo conserva. Evento:
`project.cleanup_changed`.

`mcc sync cleanup --project <proyecto> [--limit <n>] [--cursor <c>]` recomienda qué vídeos publicados quitar de la
nube y no escribe nada. `data`: `configured`, `after_days`, `summary` (`videos` y `bytes`, de todos los
recomendados), `recommended[]` (`video_id`, `title`, `accounts`, `published_at`, `files[]` con `path` y `size_bytes`,
`bytes`, `reason`), `not_recommended[]` (`video_id`, `title`, `accounts`, `published_at`, `reasons[]`) y
`next_cursor`. La página (`--limit`, 200 por defecto) recorre primero los recomendados y después el resto. Los
`reasons` son `not_published`, `too_recent`, `no_date`, `not_identical`, `cloud_only`, `pending_sync`, `conflict`,
`project_conflict`, `newer_render`, `not_approved`, `no_evidence`, `cloud_duplicate` y `cloud_cleaned` (ya no queda
en la nube nada que quitar; lo ya quitado no sale en `files[]`). Sin remoto,
`configured: false` y listas vacías. Los fallos son los de `status`. `next_cursor` es una posición en la lista de esa
ejecución: si algo cambia entre dos páginas, se desplaza, así que un plan de limpieza no se arma juntando páginas.
`files[]` solo lleva renders registrados en `video.json` y su `vNNN-proxy.mp4`. Un `video.json` que no se puede leer
sale solo en `warnings`; una publicación que no se puede leer, además, deja su vídeo en `not_recommended` con
`no_evidence`. Una carpeta de vídeo que solo está en la nube avisa con `VIDEO_ONLY_IN_CLOUD`.

`mcc sync restore --project <proyecto> --video <id>… [--execute --source <mensaje>]` vuelve a subir los renders de esos
vídeos que tienen una marca vigente de este remoto, y la anula. Sin `--execute` da el plan y no escribe nada; `--execute`
sin `--source` es `AUTHORIZATION_REQUIRED`. Sube como `push` (mismo turno, misma orden, `--backup-dir` a `_versions/`)
solo lo que aquí tiene la huella marcada y falta en la nube; lo que la nube ya tiene con esa huella no se sube y solo se
anula la marca. Con la huella en la nube comprobada anota un `sync.cloud_restored` por archivo, con `remote` y un `at`
posterior al de la marca. Todo se mira antes de subir nada: un problema en un archivo no deja subir ninguno. `data`:
`configured`, `unit`, `changed`, `videos`, `plan` (`files` con `path`, `video_id`, `action` `upload` o `unmark` y
`size_bytes`; `total_bytes` de lo que se sube), `uploaded`, `restored` (marcas anuladas) y `pending` (`path`, `reason` y
`kept_in`). Los `reason` son los de `push` más `cloud_conflict`, `secret_content`, `linked_path`, `no_local_copy`,
`changed_local` y `not_recorded`. Sin marcas, `ok` con el plan vacío. Fallos: `USAGE_ERROR` (2); `SYNC_NOT_CONFIGURED`,
`SYNC_SECRET_FOUND`, `PATH_OUTSIDE_PROJECT` y `CONTENT_ROOT_NOT_WRITABLE` (3); `VIDEO_NOT_FOUND` y `RENDER_NOT_FOUND`
(4); `RENDER_CHANGED`, `SYNC_CONFLICT`, `SYNC_REMOTE_ABSENT`, `REVISION_CONFLICT` y `WRITE_LOCKED` (5);
`AUTHORIZATION_REQUIRED` (6); y los de la nube (8, `TOOL_MISSING` 7).

`mcc sync cleanup --project <proyecto> --video <id>… [--execute --plan <plan_id> --source <mensaje>] [--actor
owner|agent|schedule]` lleva a la papelera de la nube los renders de esos vídeos. Con `--video`, `--execute`, `--plan` o
`--source` no se admiten `--limit` ni `--cursor`: la lista se da entera. Sin `--execute` da el plan y no escribe nada.
Para ejecutar hacen falta los tres, un `--actor` que no sea `schedule` y la máquina declarada `local` (`MCC_HOST_ROLE` o
`config.toml`; el valor por defecto no vale). Un vídeo que no se recomienda no deja hacer ni el plan
(`CLEANUP_NOT_ALLOWED`, con `details.videos[]` de `video_id` y `reasons`); uno del que ya no queda nada en la nube no
aporta archivos y sale en `plan.already_cleaned`. `plan_id` sale del proyecto, el remoto, los vídeos y la ruta, huella y
tamaño de cada archivo; con otro, `REVISION_CONFLICT` sin quitar nada. Antes de quitar, anota
`sync.cloud_cleanup_started` de cada archivo y sube el registro. Vuelve a mirar los dos lados: la lista tiene que
juzgarse igual (`CLEANUP_NOT_ALLOWED` o `REVISION_CONFLICT`) y cada archivo tener marca vigente con su huella
(`SYNC_VERIFY_FAILED`). Después, por archivo: relee su vídeo, lee entera la copia local, vuelve a listar, `rclone
deletefile --drive-use-trash=true`, vuelve a listar y solo si no está anota `sync.cloud_cleaned`; luego relee la copia
local y, si falta o ha cambiado, se para con `RENDER_CHANGED` (la única copia está en la papelera). Se para en el primer
archivo que no se puede quitar. Al repetir, lo que falta en la nube con solo `sync.cloud_cleanup_started` se anota como
`sync.cloud_cleaned`. `changed` es `true` si se ha añadido algo al historial. `data`: `configured`, `unit`, `changed`,
`videos`, `plan` (`plan_id`, `files[]` con `path`, `video_id`, `size_bytes` y `sha256`, `total_bytes` y
`already_cleaned`), `confirm` y `restore` (las órdenes), `removed`, `pending` (`path` y `reason`: `not_attempted`,
`changed_video`, `changed_local`, `changed_remote`, `still_in_cloud` o `unknown`), `space_freed` (siempre `false`) y
`notes`. Avisa con `CLOUD_SPACE_NOT_FREED` y, si la máquina no está declarada `local`, con `LOCAL_ONLY`. Con `ok: false`
tras listar, `data` es el mismo, salvo `CLEANUP_NOT_ALLOWED`, que solo lleva `data.warnings`. Fallos: `USAGE_ERROR` (2);
`SYNC_NOT_CONFIGURED`, `SYNC_REMOTE_INVALID` y `CONTENT_ROOT_NOT_WRITABLE` (3); `VIDEO_NOT_FOUND` (4);
`CLEANUP_NOT_ALLOWED`, `RENDER_CHANGED`, `REVISION_CONFLICT` y `WRITE_LOCKED` (5); `AUTHORIZATION_REQUIRED` (6);
`LOCAL_ONLY` y `TOOL_MISSING` (7); `SYNC_VERIFY_FAILED`, `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8).

El remoto por proyecto es `<remote>/projects/<project_id>`. Las carpetas `accounts/` y `shared/` se sincronizan como
una unidad propia con el identificador reservado `_common`. Las versiones reemplazadas van a
`<remote>/_versions/<aaaammddThhmmssZ>-<request_id>/<ruta>`, fuera de la carpeta sincronizada.

## Material real (E07)

**`library/ingest/<batch>.json`** (`schemas/ingest.schema.json`): `schema_version`, `revision`, `batch_id`,
`assets[]` y `skipped[]`. No admite otros campos.

| Campo de `assets[]` | Significado |
|---|---|
| `asset_id` | `ast_` y un ULID; identifica el clip |
| `storage`, `volume` | `copied` o `referenced`; nombre del volumen, o `null` |
| `files[]` | Uno por capítulo, en orden: `path` (relativa a la carpeta de origen; con `referenced`, a la raíz del volumen), `sha256`, `size_bytes`, `start_s` (dentro del clip), `duration_s` y, solo si el nombre estaba ocupado, `stored_as` (la copia dentro de `library/raw/<batch>/`) |
| `sha256` | La del archivo; con varios, el SHA-256 de sus huellas, una por línea y en orden |
| `size_bytes`, `duration_s` | Sumas de `files[]` |
| `recorded_at`, `clock` | Lo que dice el clip, con `clock: claimed`; o `null` |
| `device` | Marca y modelo, o `null` |
| `has_location` | `true` con coordenadas o telemetría, `"unknown"` con una pista de datos de tipo desconocido, o `false`; nunca el valor |
| `completeness` | `complete`, `truncated` o `unverified` (no se puede saber sin leerlo entero) |
| `probe` | Del primer capítulo: `start_s` y `tracks[]` (`index`, `kind`, `codec`, `tag`, `profile`, `width`, `height`, `pix_fmt`, `bits`, `color_range`, `color_space`, `color_transfer`, `color_primaries`, `rate_nominal`, `rate_average`, `rotation`, `channels`, `sample_rate`, `duration_s`) |
| `warnings[]` | `CHAPTER_MISSING` |

`skipped[]`: `path`, `reason` y, con `duplicate`, `duplicate_of` (`asset_id`). Motivos (`audio_sidecar`, `hidden`, `link`, `low_res_copy`, `no_video`, `not_a_file`,
`not_downloaded`, `photo`, `thumbnail`, `timeout`, `too_deep`, `unreadable`, `unsupported_name`, `video_360`; al registrar,
también `copy_mismatch`, `duplicate`, `no_space`, `source_changed`, `truncated`, `write_failed`). Con `unsupported_name` el nombre no es UTF-8 y `path` va escapada: `\\` es una
barra invertida y `\xNN` un byte del nombre; las demás rutas van tal cual.

`mcc media ingest <carpeta> --project <p> [--batch <tanda>]` devuelve el plan sin escribir nada: `batch_id`,
`changed`, `clips[]` (los campos de `assets[]` que se saben sin copiar: sin `asset_id`, `storage`, `volume` ni
huellas), `skipped[]` y `total_bytes`.

Con `--execute` copia a `library/raw/<batch>/` (con `--reference <volumen>`, solo registra) y devuelve `batch_id`,
`changed`, `assets[]` (los de la tanda), `skipped[]`, `total_bytes`, `copied_bytes`, `complete` y `without_copy[]`
(rutas del origen que pueden ser clips y no tienen copia comprobada). Los volúmenes van en
`[volumes]` de `config.toml`, con ruta absoluta.

`mcc media verify --project <p>` no escribe: devuelve `assets`, `files`, `problems[]` (`asset_id`, `batch_id`,
`volume`, `path`, `status`: `missing`, `changed`, `unreadable` o `volume_unavailable`) y `extra[]` (lo que hay en
`library/raw/` sin registrar). Con problemas sale con `ORIGINAL_CHANGED` (5) si alguno ha cambiado y, si no, con
`ORIGINAL_MISSING` (4); el informe va en `data`.

**Análisis**: `scores.json` (`window_s`, `items[]` con `start_s`, `sharpness`, `exposure`, `shake`, `speech`,
`audio_energy`), `shots.json`, `transcript.json` (palabras con tiempo), `beats.json`.

**`edl.json`**

```json
{
  "schema_version": 1,
  "output": {"width": 1920, "height": 1080, "fps": "30000/1001", "color": "bt709"},
  "sources": {"a1": {"asset_id": "ast_...", "sha256": "...", "lut": null, "stabilize": "gyroflow"}},
  "timeline": [
    {"id": "c1", "source": "a1", "in_s": 12.4, "out_s": 16.9, "speed": 1.0,
     "transition_in": {"type": "cut"},
     "reframe": {"mode": "center", "offset_x": 0.0},
     "grade": {"lut": null, "exposure": 0.0},
     "audio": {"gain_db": 0.0, "mute": false},
     "reason": "Primer plano del mar, el más estable del lote"}
  ],
  "overlays": [
    {"id": "o1", "kind": "title", "start_s": 0.5, "end_s": 3.0, "composition": "title-v1", "props": {}}
  ],
  "audio_tracks": [
    {"id": "m1", "path": "shared/music/pista.mp3", "license_id": "lic_...", "start_s": 0.0,
     "gain_db": -12.0, "duck_under_speech": true, "beat_sync": true}
  ]
}
```

Reglas de validación: rangos dentro de la fuente; `out_s > in_s`; una transición no dura más que la mitad de sus
clips; la posición en la línea se calcula por orden, no se escribe; `reason` es obligatorio; una
pista sin licencia impide el render final, no la vista previa.

Tipos de transición en v1: `cut`, `crossfade`, `fade_black`. Una transición de duración `d` solapa los dos clips
`d` segundos, así que acorta la línea en `d`. Los tiempos de `overlays` y `audio_tracks` se refieren a la línea ya
acortada.

Huella de segmento: definición del clip, huella de la fuente, perfil de salida, versión de ffmpeg y versión del
renderizador.

## Tendencias (E08)

**Señal**: `signal_id`, `source`, `query`, `title`, `url`, `metric` (nombre y valor), `observed_at`, `region`,
`expires_at`. `title` es texto externo sin confianza. Fuentes de v1: YouTube Data API, Wikipedia, GDELT, RSS y RSS
de Google Trends, con caché diaria. TikTok e Instagram entran como enlaces pegados por Miguel.

## Integraciones (E09)

```yaml
schema_version: 1
id: higgsfield              # igual a la carpeta; es el servicio en los topes y en el libro de gasto
name: Higgsfield
kind: generation            # generation | speech | publishing | storage | trends | stock
capabilities: [video.generate]
adapter: "adapter.py:create"  # dentro de la carpeta; null si lo sirve el núcleo
credentials:
  - ref: HIGGSFIELD         # el <REF> de MCC_SECRET_<REF>
    required: true
domains: [api.higgsfield.ai]  # nombres exactos: sin comodín, puerto, ruta, usuario ni IP
download_domains: []        # sitios de donde baja resultados, sin credencial
cost:
  kind: metered             # free (sin más campos) | metered
  unit: usd
  estimate: per_second      # per_unit | per_second | unknown (pide un tope confirmado por operación)
hosts: [cloud, local]
enabled_by_default: false
license_note: "Plan de pago; revisar uso comercial"
terms_url: https://higgsfield.ai/terms
```

Todos los campos son obligatorios y no se admite ninguno más (`schemas/integration.schema.json`). La configuración
de un MCP no va aquí: va en `guard.json`. `mcc integrations list` devuelve `data.items[]` con lo declarado,
`available`, `reasons[]` (`credential_missing`, `wrong_host`) y `credential_status` (`present`, `missing`, `unknown`,
`not_needed`); cada carpeta que deja fuera es un aviso `INTEGRATION_SKIPPED` con su ruta.

`mcc doctor --integration <id> [--online]` devuelve `data` con `integration`, `online`, `available`, `reasons[]`,
`credential_status`, `credentials[]` (`ref`, `required`, `status`) y `domains[]` (`host`, `use`: `api` o `download`;
`status`: `not_checked`, `reachable`, `blocked` o `unreachable`; `reason`: `proxy`, `proxy_auth`, `dns`,
`timeout`, `tls`, `connection`, `deadline` o `null`). Si algún sitio no se alcanza, o no da tiempo a probarlo, falla
con `HOST_UNREACHABLE` (7), con el mismo `data` y con `details.blocked[]`, `details.unreachable[]` y
`details.not_probed[]`. Un `id` sin carpeta es `INTEGRATION_NOT_FOUND` (4) y una declaración
que no se puede usar, `INTEGRATION_INVALID` (3), con `details.path` y `details.reason`.

`mcc doctor --online --account <id> [--execute]` (historia 5.5) devuelve `data` con `changed`, `account_id`,
`credential_ref`, `credential_status` (el de `account.yaml`), `enabled` y `plan`. Sin `--execute` no usa la red ni
escribe, y `plan.reads` dice qué leería. Con él hace una sola lectura desde la máquina ejecutora: si la red acepta la
credencial guarda `valid`; si la rechaza, `invalid`. Nunca cambia `publishing.enabled`. Errores: `NOT_THE_RUNNER` (5),
`CREDENTIAL_MISSING` y `PUBLICATION_INVALID` (3, otra red), `ACCOUNT_NOT_FOUND` (4), `REVISION_CONFLICT` (5, la cuenta
cambió de credencial), y `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8).

Historia 9.4, primera parte (pendiente del arquitecto). `mcc integrations generate <id> --project <p> --capability <c>
--model <m> --prompt-file <f> [--param clave=valor]… [--max-cost <n>]` solo planea.
`data` lleva `changed: false`, `integration`, `capability`, `model`, `request_sha256` y `plan`: `estimated` (o `null`),
`unit`, `max_cost`, `reserve`, `priced_on`, `fits`, `reason` (`no_budget`, `daily`, `monthly`, `over_max_cost`, `ledger_unreadable`
o la causa del bloqueo), `reasons[]`, `approval_required` y `budget` (`provider`, `unit`, `day`, `month`, `blocked`;
`null` si el libro no se puede leer, con el aviso `LEDGER_UNREADABLE`). Códigos:
`COST_CAP_REQUIRED` (6), `INTEGRATION_NOT_FOUND` (4) e `INTEGRATION_NOT_RUNNABLE` (7); aviso `PRICE_STALE`.
`voice take` añade el mismo `budget` a `data.plan`. El `adapter.py` implementa `MediaGenerator`
(`mcc.integrations.api`): `estimate`, `submit`, `submitted`, `charged`, `status` y `progress`, todos sin red.

Con `--execute [--again]` (historia 9.4, segunda parte) pide una vez. El trabajo queda en
`projects/<p>/library/generated/<job_id>/job.json` (`schemas/generation-job.schema.json`). `data`: `changed` y `job`
(`job.json` sin `prompt`, `params` ni `revision`, con `spend`: `state` `open`, `settled`, `released`, `none` o
`unconfirmed`, `counted`, `assumed` y `unit`, leídos del libro). `generation.submitted`, `generation.failed` y
`generation.unknown` llevan el `job_id` y `reason: sha256:<huella>`; `generation.submitted` lleva además
`source: remote_sha256:<huella del número del proveedor>`. Códigos: `GENERATION_UNKNOWN` (9),
`GENERATION_FAILED` (8), `AUTH_REJECTED` y `PROVIDER_UNAVAILABLE` (8), `ALREADY_EXISTS` (5) y `WRITE_LOCKED` (5); avisos `JOB_UNREADABLE`, `PRICE_STALE` y `LEDGER_UNREADABLE`
(el proveedor aceptó y el libro no se puede leer: `spend.state` es `unconfirmed`).

Historia 9.4, tercera parte. Seguir no envía ninguna petición de pago: solo la consulta del adaptador, un `GET` sin
cuerpo y sin concesión.

- `generate … --execute [--wait <s>]` y `mcc integrations resume <job_id> --project <p> [--wait <s>] [--execute]`:
  `--wait` de 0 a 1.800 segundos (600 por defecto; fuera de ahí, `USAGE_ERROR` antes de pagar, también sin `--execute`), con consultas a los 5,
  10, 20 y después cada 30 segundos. Sin `--execute`, `resume` no consulta ni escribe. `data`: `changed`, `job` y,
  mientras quede algo que hacer, `resume` (la orden completa). Si la espera se acaba: código 0 y aviso `JOB_RUNNING`;
  el `status` del trabajo sigue siendo `submitted`. En un proyecto en pausa se puede; en uno archivado, no con
  `--execute` (5).
- Consulta: sin respuesta, 429, 5xx o una que no se entiende no cambian nada (`JOB_RUNNING`, código 0). 404 y 410:
  `GENERATION_UNKNOWN` (9), sin liberar. 401 y 403: `AUTH_REJECTED` (8). Otro código: `PROVIDER_UNAVAILABLE` (8,
  `retryable`). Dentro de `generate`, ya pagado, ninguno de estos fallos es un error: se devuelve el trabajo con
  `JOB_RUNNING`.
- Cierre: al acabar (`succeeded` o `failed`) se liquida por `reservation_id`, leído del libro, el coste que diga el
  proveedor; sin coste, o con uno que no se entiende, lo reservado (`SPEND_ASSUMED`); por encima de lo reservado cuenta
  entero (`SPEND_OVERRUN`). Solo en la máquina que reservó; si no, `SPEND_NOT_SETTLED`, que dice en cuál. Se cierra
  una vez. `failed` sale con `GENERATION_FAILED` (8, no `retryable`) y el trabajo en `data.job`.
- El coste del proveedor solo cierra la reserva si `remote_id` coincide con la huella de `generation.submitted`, ningún
  otro trabajo del proyecto tiene ese número y todos se leen; si no, queda abierta (`SPEND_NOT_SETTLED`).
- Un trabajo que quedó `prepared` con reserva sin línea `used` no envió nada: `resume --execute` la libera. Con
  cualquier línea del libro en duda, no: `GENERATION_UNKNOWN` (9), no `retryable`.
- Ctrl-C durante la espera: código 0, el trabajo, `resume` y el aviso `JOB_RUNNING`, como al acabarse la espera.
- `mcc integrations jobs --project <p>`: `data.jobs[]`, del más antiguo al más nuevo, cada uno como `job` más `age_s`
  (`null` si la fecha no se lee) y `resume` (o `null`). No escribe ni consulta. Un `job.json` ilegible es el aviso
  `JOB_UNREADABLE` y los demás se listan; una línea del libro ilegible, `LEDGER_UNREADABLE`.
- Eventos: `generation.succeeded` y `generation.failed`. Código nuevo: `JOB_NOT_FOUND` (4). Avisos: `JOB_RUNNING` y
  `SPEND_NOT_SETTLED`.
- El número del proveedor se guarda por su forma (ASCII visible, hasta 512), aunque parezca una clave; entonces toda
  salida lo da como `[oculto]`, con el aviso `REMOTE_ID_HIDDEN`, y solo se envía en la consulta si coincide con la
  huella de `generation.submitted` (si no, `MANIFEST_INVALID`, 3, y ninguna salida ofrece `resume`); al recién
  recibido en la propia orden no se le exige. Su `job.json` puede quedar fuera de la sincronización
  (`SYNC_FILE_WITHHELD`). Una aceptación cuyo número contiene la credencial enviada es `GENERATION_UNKNOWN` (9). La
  excepción es E09-REQ-08.10: si el trabajo no se puede escribir, el error da el número entero.

Resultado común de generación: `path`, `sha256`, `provider`, `model`, `prompt`, `seed`, `cost`, `license`,
`created_at`.

### Alta y comprobaciones

Alta:

1. Copiar `integrations/_template/`.
2. Declarar el puerto que implementa. El común de generación es
   `generate(kind, prompt, refs, grant) → fichero + procedencia + coste`.
3. Pasar el test de contrato de ese puerto con el servidor falso.
4. Añadir la skill `mcc-<id>` si el agente necesita criterio para usarla.
5. `mcc integrations validate`, `mcc skills lint` y `mcc doctor --integration <id> --online`.

`mcc skills lint` comprueba: cabecera con `name` igual a la carpeta, en minúsculas y guiones, hasta 64
caracteres; `description` hasta 1.024; menos de 500 líneas; solo campos del estándar; enlace en
`.claude/skills/`; referencias internas existentes, y que toda orden `mcc` citada exista. Se aplica a `mcc-*`; las
de BMAD son de terceros: cada una necesita en `skills-lock.json` su `source`, un `commit` de 40 cifras
hexadecimales y su `computedHash`, la lista no nombra skills que falten y `.claude/skills/` solo contiene enlaces
a `.agents/skills/`.

`mcc integrations validate` revisa sin ejecutar nada la declaración, el adaptador y el test de contrato de cada
carpeta de `integrations/`, y devuelve todas las faltas en `data.problems[]` (`folder`, `field`, `path`,
`message`) con `INTEGRATION_INVALID` (3). Las dos órdenes forman parte de `make contracts`.

`.mcp.json` contiene solo servidores gratuitos y sin escritura externa, con `${VAR}` para cualquier dato
variable. Al empezar está vacío. ElevenLabs se usa por HTTP detrás de `voice`; Higgsfield entra en E09 como
integración desactivada.

Historia 9.6, primera parte (pendiente del arquitecto). `integrations validate` revisa además `.mcp.json` y cada
`integrations/<id>/guard.json` (`schemas/guard.schema.json`: `schema_version`, `mcp_url`, `mcp_command`,
`mcp_servers[]`, `mcp_env[]`, `free_tools[]`, `paid_hosts[]` y `unit`). Sus faltas van en el mismo `data.problems[]`: las de
`.mcp.json` con `folder` y `path` `.mcp.json` y `field` `mcpServers.<nombre>[.<campo>]` (`file` si no se puede leer).
Ningún valor del archivo se repite. Código `INTEGRATION_INVALID` (3).

Historia 9.6, segunda parte (pendiente del arquitecto). `mcc integrations allow-mcp <id> --project <p> --tool <t>
--max-cost <n> [--execute]`, con `<t>` sin `mcp__<servidor>__` y `<n>` en la `unit` de su `guard.json`, mínimo 1.

- Sin `--execute`: `data` con `changed: false`, `integration`, `tool` y `plan` (`max_cost`, `unit`, `budget`, `fits`,
  `reason`, `approval_required`). No escribe ni gasta.
- Con `--execute`: reserva, usa y liquida el tope entero (cuenta como `assumed`) y después escribe el permiso.
  `data`: `changed: true`, `integration`, `tool` y `permit` (`permit_id`, `expires_at`, `counted`, `unit`).
- Códigos: `BUDGET_REQUIRED` (6) con `quote_id` (la aprobación vale para esa integración y herramienta),
  `SPENDING_BLOCKED` (6), `INTEGRATION_NOT_FOUND` (4), `INTEGRATION_INVALID` (3: gratuita, sin `guard.json` válido o
  herramienta gratuita), `WORK_DIR_NOT_USABLE` (3) y `USAGE_ERROR` (2).
- Permiso: `MCC_STATE_DIR/mcp-permits/<id>/<permit_id>.json` (`schema_version`, `integration`, `tool`, `project_id`,
  `reservation_id`, `created_at`). Vale 15 minutos y lo consume `.claude/hooks/paid_guard.py` renombrándolo a
  `.used`. `--execute` borra los usados o caducados de más de un día.

`mcc doctor` comprueba herramientas y filtros de ffmpeg, raíz del almacén, permisos de escritura, credenciales,
integraciones, enlaces de skills y hooks instalados. Sin `--online` no toca la red ni gasta. No distingue "sin
clave" de "clave inyectada": en modo proxy informa `unknown` hasta usar `--online`.

## Panel (E10)

- **Rutas:** `GET /api/projects`, `/project`, `/account`, `/videos`, `/videos/:id`; `POST /api/videos/:id/{trim,approve,reject}`;
  `GET /media/:render_id?project=<p>` con respuestas 206; `POST /api/agent/sessions/:id/messages`; `GET /api/events` por SSE.
- **Sesión** (historia 10.2): `POST /api/session` con `{"token"}`, el del enlace `http://localhost:<puerto>/#t=…`
  (un uso, 60 s), devuelve `{"secret"}`. Las demás peticiones de `/api` lo llevan en `X-MCC-Session` (12 horas como
  mucho).
- **Respuestas** (historia 10.2): el sobre de `mcc` con `data` recortado a los campos que usa la página y lo demás sin
  cambios, con su código de salida en `X-MCC-Exit-Code`. Estado HTTP: 0, 200; 2, 400; 3, 422; 4, 404; 5, 409; 6, 403;
  7, 503; 8 y 9, 502; 1, 500. `GET /api/videos` exige `project` y admite `limit` y `cursor`.
- **Campos de `data`** (historia 10.2), lista cerrada:
  - `/api/projects`: `items[]` con `project_id`, `name` y `status`; `next_cursor`.
  - `/api/project`: `project.accounts`.
  - `/api/account`: `account.handle`.
  - `/api/videos`: `items[]` con `video_id`, `title`, `kind`, `status` y `latest_render` (`version` y `duration_s`, o
    `null`); `next_cursor`.
- **Cuentas** (historia 10.2): `GET /api/project?project=<p>` es `project show` y `GET /api/account?account=<c>` es
  `account show`; los dos identificadores, en kebab-case.
- **Biblioteca** (historia 10.2): el estado se filtra en la página, que antes carga todas las páginas del proyecto;
  `GET /api/videos` no gana parámetro. «Programado» y «Publicado» no salen: ninguna orden los da todavía.
- **Errores del panel** (historia 10.2): el mismo sobre, con `command: "panel"` y códigos propios: `FORBIDDEN_HOST` y
  `FORBIDDEN_ORIGIN` (403), `SESSION_EXPIRED` y `LINK_REFUSED` (401), `BAD_REQUEST` (400), `PANEL_BUSY` (503, hay 4
  `mcc` en marcha y 32 órdenes esperando), `MCC_UNAVAILABLE` (503), `MCC_TIMEOUT` (504), `MCC_BAD_OUTPUT` (502),
  `CANCELLED` (499, la petición se cortó) y `PANEL_FAILED` (500). Con `MCC_BAD_OUTPUT`, si `mcc` terminó, su código de
  salida va en `error.details.exit_code` y en `X-MCC-Exit-Code`.
- **Comprobaciones** (historia 10.2): en `/api`, un `Sec-Fetch-Site` distinto de `same-origin` es 403; una ruta con
  segmentos `.` o `..` es 400; una petición con `Service-Worker: script` recibe un guion que da de baja al *worker*.
- **Vídeo y versiones** (historia 10.3): `GET /api/videos/:id?project=<p>` es `video show` y, por cada versión,
  `asset resolve` (tres a la vez como mucho; solo las 20 versiones más nuevas, y solo con un `render_id` con la forma
  de los de `mcc`). `data`: `video_id`, `title`, `status` y `versions[]`, la más nueva primero,
  con `render_id`, `version`, `kind`, `duration_s`, `created_at` y `frame_rate` (texto o `null`), `approved` (es el
  render de `approval`) y `latest_final` (el final de versión más alta). Sin `path` ni `sha256` entero. Desde la historia
  10.4, cada versión lleva `fingerprint` (los extremos de su huella, `a3f9…c21`) y el vídeo `rejection` (el motivo del
  último rechazo mientras está `rejected`; si no, `null`). Si `asset resolve`
  falla en una versión, sale con los dos campos a `null` y un aviso con el código de `mcc` y sin su mensaje; si el fallo
  es del panel (`PANEL_BUSY`, `MCC_TIMEOUT`…), falla la ruta entera. Con un `render_id` de otra forma no se lanza
  `asset resolve`: campos a `null` y aviso `BAD_RENDER_ID`. Pasadas las 20, campos a `null` y un solo aviso
  `VERSIONS_NOT_READ`. Con error, `data` es `null`.
- **Vídeo** (historia 10.3): el servidor pide la raíz a `mcc config show` y la ruta a `mcc asset resolve <id>`, y sirve
  el propio render (los renders salen en H.264; no se crea `vNNN-proxy.mp4`). HEVC puede no reproducirse en el
  navegador. Solo un `.mp4` de `projects/<p>/videos/<v>/renders/`, sin enlaces bajo la raíz y abierto una vez sin
  seguirlos; lo resuelto se recuerda por proyecto y `render_id` mientras no cambien inodo, tamaño, fecha de
  modificación ni fecha de cambio (`ctime`). Si cambian mientras se sirve, la conexión se corta. Se envían 16 cuerpos
  a la vez como mucho.
  - **Respuestas:** `GET` y `HEAD`. Un rango (`a-b`, `a-`, `-n`), 206 con `Content-Range`; sin rango o mal escrito, 200;
    tras el final o varios rangos, 416 con `Content-Range: bytes */<tamaño>`. Siempre `Content-Type: video/mp4`,
    `Accept-Ranges: bytes`, `Content-Length`, `Cache-Control: no-store` y `X-Content-Type-Options: nosniff`.
  - **Errores:** `BAD_REQUEST` (400, sin lanzar `mcc`), `SESSION_EXPIRED` (401), `FORBIDDEN_*` (403),
    `MEDIA_NOT_FOUND` (404), `MEDIA_REFUSED` (403) y, con 16 cuerpos en camino, `PANEL_BUSY` (503, con `Retry-After`;
    también a `HEAD`). Ninguno lleva rutas ni el mensaje de `mcc`.
  - **Permiso:** `POST /api/session` deja además la cookie `mcc-media-<puerto>` (`HttpOnly`, `SameSite=Strict`,
    `Path=/media`, `Max-Age` de 12 horas), con un secreto distinto del de la sesión y su mismo final. Solo vale en
    `/media`. Un `Sec-Fetch-Site` distinto de `same-origin` es 403; sin él, manda la cookie.
- **Lo que espera** (historia 10.4): `GET /api/queue` es `video list --status review` de todos los proyectos, con `limit` y
  `cursor`. `items[]`: `project_id`, `video_id`, `title` y `latest_render` (`kind`, `version` y `duration_s`, o
  `null`; puede ser una prueba: lo que se aprueba es la última final).
- **Impedimentos** (historia 10.4): `GET /api/videos/:id/preflight?project=<p>&account=<c>` es `publish preflight`, sin
  `--upload`. Con un impedimento es un error que lleva `data`: `ready`, `impediments[]` (`code`, `detail`), `violations[]`
  (`rule`, `limit`, `measured`) y `publication` (`status`, `scheduled_at`; `null` si no hay). Un
  `detail` con una ruta sale vacío, y `error.details`, siempre.
- **Decisiones** (historia 10.4): `POST /api/videos/:id/approve` con `{"project", "render"}` y `/reject` con `{"project",
  "reason"}` (de 1 a 2.000 caracteres). JSON, todos los campos y ninguno más; si no, 400 sin lanzar `mcc`. Son `video approve
  --by owner --source panel --actor owner` y `video reject --actor owner`. `data`: `changed`. La misma decisión, mientras la
  primera sigue en marcha, no se ejecuta otra vez y recibe su respuesta; cerrar la página no la corta. Si se pasa de tiempo o no se
  entiende, `DECISION_UNKNOWN` (504): puede haberse guardado.
- **Cambios** (historia 10.4): `GET /api/events`, con la cabecera de la sesión, es un `text/event-stream`. Cada evento es un
  JSON: `{"type": "ready"}` (desde aquí se avisa de todo; lo leído antes puede ser viejo), `{"type": "changed", "videos":
  [{"project_id", "video_id"}]}` y `{"type": "blind", "code"}` (`mcc` no contesta; después llega otro `ready`). Entre medias,
  un comentario cada 5 segundos. Con una página abierta se ejecuta `video list` cada 5 segundos y se compara `revision`. 16
  páginas como mucho; la siguiente, `PANEL_BUSY`. Termina con la sesión.
- **Trabajos** (historia 10.5): `POST /api/videos/:id/trim` con `{"project", "render", "in_s", "out_s"}` (textos; los segundos,
  sin signo y con tres decimales como mucho) contesta 202 con `data.job` y deja en marcha `mcc video trim --actor owner`. `GET
  /api/jobs` da `items[]` (los 200 más nuevos) y `POST /api/jobs/:id/cancel` con `{}`, `data.job`. Cada cambio sale por `/api/events`
  como `{"type": "job", "job"}`.
  - `job`: `job_id`, `project_id`, `video_id`, `render_id`, `in_s`, `out_s`, `state` (`waiting`, `running`, `done`, `failed`,
    `cancelled` o `interrupted`), `stage`, `pct`, `created_at`, `ended_at`, `made` (el número de la versión), `failure` (`code`,
    `message`, `hint`) y `exit_code`.
  - Se escriben en `MCC_STATE_DIR/dashboard/jobs/<job_id>.json`, sin rutas, con `schema_version` y `port`. Al arrancar un panel se borran los de más de 30 días.
    Corren dos a la vez y uno por vídeo; esperan 20 como mucho (`PANEL_BUSY`).
  - Cancelar manda SIGTERM al grupo de `mcc` y, a los 10 segundos, SIGKILL. Lo que un panel dejó a medias sale como `interrupted`
    (`JOB_INTERRUPTED`) cuando arranca otro en el mismo puerto. Otros códigos: `PANEL_JOB_NOT_FOUND` (404) y `JOBS_UNAVAILABLE`
    (503, no se puede escribir en la carpeta de estado).
  - `GET /api/videos/:id` gana `kind` y, en cada versión, `parent_render_id`, que da `mcc asset resolve` (`null` si no es un recorte).
- **Recorte:** la interfaz envía `in_s` y `out_s`. En material real, `mcc` cambia el EDL; en vídeo generado,
  `mcc video trim` recodifica desde la versión de origen. Ambos crean una versión y el vídeo vuelve a `review`.
- **`AgentRunner`:** `start(sessionId, context)`, `send(message)`, `interrupt()`, `onEvent`, `resolvePermission`.
  Eventos propios: `text`, `tool_start`, `tool_end`, `permission_request`, `done`, `error`. La interfaz no
  conoce tipos del SDK. El contexto lleva proyecto, vídeo, versión y segundo seleccionado.
- **Cuenta:** usa la sesión de Claude Code de Miguel, en su máquina y solo para él. `ANTHROPIC_API_KEY` debe estar
  sin definir; el panel avisa si existe. Un cambio a clave de API es configuración.
- **Diseño:** el paquete de Claude Design entra en `docs/design/` como HTML, CSS y SVG antes de la primera historia
  visual. Se trata como especificación, no como código. Sin PNG: los bloquea el control de medios.
