---
id: 6
type: story
title: "Cada proyecto dice qué vídeos ya publicados puede quitar Miguel de Drive"
parent: epic-cloud-sync
covers: ["E06-REQ-10", "E06-REQ-11"]
okrs: []
invariants: ["INV-2", "INV-4", "INV-11", "INV-12", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [4]
refined: true
hitl: true
risk: high
---

# Cada proyecto dice qué vídeos ya publicados puede quitar Miguel de Drive

## Description

Los vídeos ya publicados siguen ocupando sitio en Drive. Miguel quiere que cada proyecto le recomiende cuáles quitar a las dos
semanas y poder quitarlos desde la herramienta. La historia tiene dos partes, con una PR o más cada una:

- **Parte A: recomendar.** `mcc sync cleanup` lista los vídeos publicados hace 14 días o más cuya copia en Drive es idéntica a la
  local, con lo que liberaría cada uno. Solo lee. Se puede construir sin que nadie decida nada más.
- **Parte B: quitar.** Con la lista exacta delante y la confirmación de Miguel en esa misma ejecución, `mcc` lleva esos archivos a
  la papelera de Drive. **No empieza hasta que Miguel apruebe el cambio de regla de las Notes**: hoy AD-12 dice «Nunca se borra».

Nada se quita solo y la copia local no se toca nunca. Se quitan los vídeos renderizados, que son lo que ocupa; los manifiestos, los
textos y los registros se quedan en Drive para que las demás máquinas sigan entendiendo el proyecto.

## Requirements

Parte A, recomendar:

- **E06-REQ-10 — Recomendar limpieza:** CUANDO se consulta la limpieza de la nube, `mcc` debe listar los vídeos publicados hace 14
  días o más cuya copia en la nube es idéntica a la local.
- **E06-REQ-10.1 — Solo mirar:** `mcc sync cleanup` sin `--execute` nunca debe escribir en el almacén ni en la nube.
- **E06-REQ-10.2 — Qué dice:** `mcc` debe dar de cada vídeo recomendado su título, sus cuentas, la fecha de publicación, los
  archivos, los bytes que liberaría y el motivo, y el total del proyecto.
- **E06-REQ-10.3 — Plazo por proyecto:** DONDE `project.yaml` indica otro plazo en `sync.cleanup_after_days`, `mcc` debe usarlo en
  lugar de 14 días.
- **E06-REQ-10.4 — Desde cuándo:** `mcc` debe contar el plazo desde el `published_at` más reciente de todas las publicaciones del
  vídeo.
- **E06-REQ-10.5 — Todo publicado:** SI alguna publicación del vídeo no está en `published` ni en `measured`, ENTONCES `mcc` no debe
  recomendarlo.
- **E06-REQ-10.6 — Copia comprobada:** SI el SHA-256 de un archivo no es el mismo en los dos lados, ENTONCES `mcc` no debe
  recomendar su vídeo.
- **E06-REQ-10.7 — Solo en la nube:** SI un render está solo en la nube, ENTONCES `mcc` no debe recomendar su vídeo, ni
  aunque conste una copia en otra máquina.
- **E06-REQ-10.8 — Sin nada a medias:** SI el vídeo está en conflicto, apartado o tiene algo por subir o bajar, ENTONCES `mcc` no
  debe recomendarlo.
- **E06-REQ-10.9 — Conflicto del proyecto:** SI hay un conflicto en `project.yaml`, `events/` o `spend/`, ENTONCES `mcc` no debe
  recomendar ningún vídeo y debe decir por qué.
- **E06-REQ-10.10 — Lo que nunca entra:** `mcc` debe limitar la recomendación a los vídeos de `videos/<vídeo>/renders/`.
- **E06-REQ-10.11 — Por qué no:** `mcc` debe listar cada vídeo publicado que no recomienda, con todos sus motivos.
- **E06-REQ-10.12 — Vídeo reeditado:** SI el vídeo tiene un render final distinto del publicado y posterior a él, o no está en
  `approved` o `archived`, ENTONCES `mcc` no debe recomendarlo.
- **E06-REQ-10.13 — Prueba de publicación:** SI a alguna publicación del vídeo le falta el `post_id`, o su `sha256` no es el de un
  render final que se va a recomendar, ENTONCES `mcc` no debe recomendarlo.
- **E06-REQ-10.14 — Nombre repetido:** SI la nube repite un nombre, ENTONCES `mcc` no debe recomendar ningún vídeo y debe decir por
  qué.

Parte B, quitar:

- **E06-REQ-11 — Limpiar con confirmación:** CUANDO Miguel confirma una lista
  de vídeos recomendados, `mcc` debe llevar su copia de la nube a la papelera sin tocar la local.
- **E06-REQ-11.1 — Confirmación por ejecución:** SI falta la lista de vídeos, el plan o el mensaje de Miguel, ENTONCES `mcc` debe
  rechazar la limpieza sin quitar nada.
- **E06-REQ-11.2 — Nunca por encargo:** `mcc` nunca debe aceptar una autorización permanente ni una tarea programada como
  confirmación de una limpieza.
- **E06-REQ-11.3 — Lo que se vio:** SI la lista o alguna huella cambió desde el plan indicado en `--plan`, ENTONCES `mcc` debe salir
  con código 5 sin quitar nada.
- **E06-REQ-11.4 — Comprobar otra vez:** CUANDO va a quitar un archivo, `mcc` debe leer entera la copia local y comprobar su
  huella con la de la nube justo antes.
- **E06-REQ-11.5 — Papelera:** `mcc` nunca debe borrar un archivo de la nube de forma definitiva ni vaciar la papelera.
- **E06-REQ-11.6 — Copia que queda:** SI `MCC_HOST_ROLE` no está definido como `local` de forma explícita, ENTONCES `mcc` debe
  rechazar la limpieza e indicar que se haga en una máquina de Miguel.
- **E06-REQ-11.7 — Marca antes de quitar:** `mcc` debe anotar cada archivo en el historial y subir ese registro antes de quitarlo de
  la nube.
- **E06-REQ-11.8 — No vuelve a subir:** SI un archivo con marca falta en la nube y el local tiene la huella marcada, ENTONCES `push`
  y `resolve` no deben subirlo.
- **E06-REQ-11.9 — No falta:** SI un archivo con marca falta en la nube, ENTONCES `status` y `pull` deben listarlo como
  `cloud_cleaned`, y no como borrado, pendiente ni conflicto.
- **E06-REQ-11.10 — Manifiestos que siguen viajando:** SI un `video.json` nombra un render con marca, ENTONCES `push` y `pull` deben
  copiar el manifiesto y avisar de que el render no está en la nube.
- **E06-REQ-11.11 — Corte a mitad:** CUANDO se repite una limpieza interrumpida, `mcc` debe dejar como están los archivos ya
  quitados y dar un plan nuevo con el resto.
- **E06-REQ-11.12 — Sin copia aquí:** SI un archivo `cloud_cleaned` tampoco está en local, ENTONCES `status` debe avisar de que esta
  máquina no tiene copia.
- **E06-REQ-11.13 — Nombre repetido:** SI la nube repite un nombre, ENTONCES `mcc` debe rechazar la limpieza sin quitar nada.
- **E06-REQ-11.14 — Volver a subir:** CUANDO Miguel pide recuperar en la nube un vídeo quitado, `mcc` debe subir su copia local,
  comprobar su huella en la nube y anotar que la marca ya no vale.
- **E06-REQ-11.15 — Recuperar lo mismo:** SI falta el mensaje de Miguel, la copia local o la huella marcada, ENTONCES `mcc` debe
  rechazar la recuperación sin subir nada.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-12 — Sincronizar no borra:** `push` y `pull` nunca deben borrar un archivo en ningún extremo.
  SI Miguel no ha confirmado la lista exacta en esa ejecución, ENTONCES `mcc` debe rechazar quitar un archivo de la nube.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-12` — Sincronizar no borra
- `INV-13` — Proyectos aislados
- Must not change: `push` y `pull` siguen sin borrar nada en ningún lado. Quitar de Drive es otra orden, nunca un efecto de copiar.
- Must not change: la clasificación y las exclusiones de la historia 2. La parte A usa la misma lista que `status`.
- Must not change: el resultado de `status`, `push` y `pull` en un proyecto sin ninguna marca.
- Reglas de seguridad: nunca entran `project.yaml`, los demás manifiestos, `events/`, `spend/`, `metrics/`, `brain/`, `library/`,
  `shared/`, `accounts/` ni `_versions/`. Los tests no usan red ni Drive.
- Fuera de alcance: borrar copias locales, vaciar la papelera o `_versions/`, limpiar originales de material real, buscar en
  otras máquinas la copia de un vídeo quitado, y limpiar o recuperar sin que Miguel lo pida.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E06-REQ-10, 10.2 | Publicados hace 13, 14 y 40 días, iguales en los dos lados | Los dos últimos, con sus datos y el total en bytes | Test de CLI con reloj falso |
| E06-REQ-10 | Proyecto sin nube; proyecto sin nada que recomendar | `configured: false` y lista vacía; código 0 en los dos | Test de CLI |
| E06-REQ-10.1 | `cleanup` con recomendaciones | Mismas huellas en los dos lados; rclone solo recibe órdenes de lectura | Test de integración |
| E06-REQ-10.3 | Plazo de 30 días; plazo 0, negativo y de texto | Solo el de 40 días; código 3 | Test por caso |
| E06-REQ-10.4 | Dos cuentas, publicado hace 40 y hace 5 días; `time_unknown`; sin fecha | Ninguno; cuenta desde el final de ese día; motivo `no_date` | Test de dominio con tabla |
| E06-REQ-10.5 | Sin publicaciones; una en cada estado que no es `published` ni `measured`, junto a otra publicada | Ninguno recomendado | Test con tabla |
| E06-REQ-10.6, 10.7 | Un byte distinto con el mismo tamaño; render solo en la nube | Fuera, con `not_identical` y `cloud_only` | Test de integración |
| E06-REQ-10.8, 10.9 | `video.json` en conflicto; nota por subir; `project.yaml` en conflicto | Fuera ese vídeo; fuera ese vídeo; ninguno, con `project_conflict` | Test por caso |
| E06-REQ-10.10, INV-4 | `include_raw: true` y originales iguales en los dos lados | Ningún archivo fuera de `renders/` en la lista | Test de propiedad con semilla fija |
| E06-REQ-10.11 | Vídeo con dos motivos | Los dos en `not_recommended` | Test de CLI |
| E06-REQ-10.12 | Publicado `v001` y final `v002` sin publicar; vista previa posterior; vídeo en `review`, `approved` y `archived` | Fuera, con `newer_render`; dentro; fuera, con `not_approved`; dentro; dentro | Test con tabla |
| E06-REQ-10.13 | `published` sin `post_id`; `sha256` nulo o de otro archivo; una de dos cuentas sin prueba | Fuera los cuatro, con `no_evidence` | Test con tabla |
| E06-REQ-10.14, 11.13 | Dos archivos con la misma ruta en la nube, en otro vídeo del proyecto; el repetido aparece tras el plan | Lista vacía con `cloud_duplicate`; código 5 y nada quitado | Test con nube simulada |
| E06-REQ-11, INV-4 | Confirmar dos de tres vídeos | Esos dos, en la papelera; el tercero sigue; huellas locales iguales | Test de integración |
| E06-REQ-11.1, 11.2 | Sin `--video`, sin `--plan`, sin `--source`; encargo permanente vigente; actor `schedule` | Código 2, 2, 6, 6 y 6; nada quitado | Test por caso |
| E06-REQ-11.3, 11.4 | Local cambiado, borrado o con un byte dañado; nube cambiada; vídeo programado en otra cuenta tras el plan | Código 5; nada quitado | Test por caso |
| E06-REQ-11.5 | Papelera desactivada en la configuración de rclone | La orden la exige igualmente; ninguna lleva `purge`, `cleanup` ni `--drive-use-trash=false` | Test que mira los argumentos |
| E06-REQ-11.6 | `MCC_HOST_ROLE=cloud`; sin definir; definido como `local` | Código 7 y `LOCAL_ONLY` en los dos primeros, nada quitado; el tercero sigue | Test por caso |
| E06-REQ-11.7 | El registro no se puede subir; proceso muerto tras la marca | Nada quitado; la marca no tiene efecto y el archivo sigue igual | Test con backend que falla |
| E06-REQ-11.8 | Otra máquina con el render, sin base y con el historial al día; otra huella en la misma ruta | `push` no lo sube; la otra huella sigue la tabla a tres bandas | Test con dos almacenes |
| E06-REQ-11.8 | `video.json` en conflicto y render con marca; `resolve --keep local` sobre la carpeta del vídeo | El conflicto se cierra; el render no se sube y sale en un aviso | Test con dos almacenes |
| E06-REQ-11.9, 11.10 | Máquina nueva que baja el proyecto; `video.json` cambiado después de limpiar | Proyecto entero salvo ese render, con aviso y código 0 | Test con dos almacenes |
| E06-REQ-11.11 | Corte tras 1 de 3 archivos | El primero sigue en la papelera; el plan nuevo lleva 2 | Test con backend que falla |
| E06-REQ-11.12 | Render con marca borrado también en local; máquina nueva que nunca lo tuvo | `cloud_cleaned` y aviso `NO_LOCAL_COPY` con su ruta en los dos | Test de CLI |
| E06-REQ-11.14 | Recuperar un vídeo quitado; corte tras subir y antes de anotar; `push` posterior | Misma huella en los dos lados y evento anotado; repetir lo completa; nada pendiente | Test con backend que falla |
| E06-REQ-11.15 | Sin `--source`; sin copia local; copia local con otra huella | Código 6, 4 y 5; nada subido | Test por caso |
| INV-12 | 500 combinaciones al azar de `push` y `pull` con marcas | Ninguna orden de copia quita un archivo | Test de propiedad con semilla fija |
| INV-13, INV-2 | Vídeo de otro proyecto en `--video`; error de rclone con un token falso | Código 4 y el otro proyecto igual; el token no sale | Test por caso |
| INV-11 | `sync cleanup` con y sin `--execute` | Sobre válido y código de salida | Test de CLI común |

Verify: Con un vídeo publicado hace 14 días e idéntico en los dos lados, `mcc sync cleanup` lo recomienda con su tamaño y no cambia nada; con la confirmación de Miguel, sale de Drive y la copia local sigue igual.

## References

- parent — docs/initiative-content-creator/tickets/epic-cloud-sync/epic-cloud-sync.md, sección Requirements y «Preguntas para Miguel»
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e06-cap-3
- constitution — docs/constitution.md (INV-4, INV-12 y la aprobación de los cambios de reglas)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-12--sincronizar-es-copiar-con-detección-de-conflictos (AD-12, «Nunca se borra»)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#almacén-de-contenido (`renders/`) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-20--el-material-real-se-queda-en-el-mac-y-no-se-toca (AD-20)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sincronización-e06 (tabla a tres bandas)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (`status` y `published_at`)
- panel — docs/initiative-content-creator/tickets/epic-dashboard/tickets/story-full-review.md («Por decidir»)
- decisions — docs/decisions.md, «Limpieza de Drive» (petición de Miguel) e «Historia 6.4», y «SP-5» (medidas con Drive real)

## Notes

- Risk: alto por la parte B, la primera orden de la herramienta que quita un archivo de la nube. La parte A es de riesgo bajo.
  Comprobación adicional: la PR de la parte B incluye las huellas de los dos lados antes y después de una limpieza sintética.
- Tamaño: parte A, unas 450 líneas con tests, en una PR; parte B, unas 950, en tres. Orden de construcción:
  1. Parte A: plazo en `project.yaml`, reglas puras y `mcc sync cleanup`.
  2. Parte B: marcas en `status`, `push`, `pull` y `resolve`, sin quitar nada todavía.
  3. Parte B: recuperar en la nube un vídeo quitado. Va antes que quitar, para que siempre haya vuelta atrás.
  4. Parte B: papelera, plan y confirmación.
- **Condiciones para empezar la parte B:** que Miguel apruebe el cambio de regla y probar la papelera en la carpeta `mcc-spike-sp5`,
  antes de que Miguel la borre. SP-5 no la probó.
- `hitl: true` es por la parte B. La parte A no espera a Miguel.
- **Cambio de regla que Miguel debe aprobar antes de la parte B.** Esta historia no lo aplica; va en una PR propia. Hasta entonces,
  E06-REQ-11 figura como pendiente en el PRD y en la épica.
  - AD-12 dice hoy: «Todo fichero reemplazado se guarda antes en `_versions/<fecha>/` del destino. Nunca se borra.» Choca de lleno.
    Texto propuesto en lugar de «Nunca se borra.»: «`push` y `pull` nunca borran. `mcc sync cleanup` puede llevar a la papelera de
    la nube renders ya publicados, solo con la lista exacta confirmada por Miguel en esa ejecución y con la copia local comprobada.»
  - INV-12 dice hoy: «**Sincronizar no borra:** `push` y `pull` nunca deben borrar un archivo en ningún extremo.» A la letra no lo
    impide, porque la limpieza es otra orden, pero nadie previó esa excepción. Texto propuesto, que se añade al final: «SI Miguel no
    ha confirmado la lista exacta en esa ejecución, ENTONCES `mcc` debe rechazar quitar un archivo de la nube.» Va igual, palabra
    por palabra, en la constitución y en el PRD.
  - INV-4 no cambia: los originales quedan fuera.
- **Pregunta abierta sobre «subido».** Miguel dijo «tras 2 semanas de haberse subido un vídeo». Se lee como publicado en su red. La
  otra lectura es subido a Drive; con ella, un vídeo sin publicar podría recomendarse. Si es la suya, cambian 10.4 y 10.5.
- Órdenes nuevas: `mcc sync cleanup --project <p> [--limit <n>] [--cursor <c>]` y `mcc project set-cleanup <p> --after-days <n>` (1
  o más). En la parte B se añade `--video <id>… [--execute --plan <plan_id> --source <mensaje>]`; con `--video` y sin `--execute` da
  el plan. También `mcc sync restore --project <p> --video <id>… [--execute --source <mensaje>]`. No hay opción para «todos». El
  arquitecto las confirma.
- `data` lleva `configured`, `after_days`, `summary` (`videos` y `bytes`), `recommended[]`, `not_recommended[]` y `next_cursor`. Los
  motivos para no recomendar son `not_published`, `too_recent`, `no_date`, `not_identical`, `cloud_only`, `pending_sync`,
  `conflict`, `project_conflict`, `newer_render`, `not_approved`, `no_evidence` y `cloud_duplicate`. Un registro de `events/` por
  subir no cuenta como pendiente del vídeo.
- `sync.cleanup_after_days` es opcional, así que `schema_version` no sube (AD-8). `set-sync` lo conserva.
- Los renders son los vídeos de `renders/`: finales, vistas previas y `vNNN-proxy.mp4`. Los `vNNN.json` se quedan.
  El publicado tiene que estar entre ellos (10.13); las vistas previas y versiones anteriores van con él, sin publicación propia.
- «Posterior» (10.12) es un `version` mayor entre los renders `final` de `video.json`. Una vista previa no cuenta.
- Una publicación importada sin `sha256` o sin `post_id` no sirve como prueba: su vídeo no se recomienda.
- Las publicaciones se leen como datos del contrato, sin importar `mcc.publishing`, igual que en la historia 4. Solo cuenta lo que
  consta en `publications/`: un envío dudoso sigue en `publishing` y queda fuera.
- **La marca.** Es un evento `sync.cloud_cleaned` por archivo, con su vídeo, ruta y huella, en el `events/` de la máquina. Ese
  registro ya viaja y solo crece, así que no hace falta otro archivo. Una marca solo cuenta si el archivo falta en la nube: si
  Miguel lo saca de la papelera, vuelve a ser un archivo normal y `mcc` no se entera de otra cosa.
- **Vuelta atrás: se elige recuperar, no bloquear la programación.** Es lo más simple: queda dentro de E06, mientras que bloquear
  obligaría a E05 a leer las marcas y a saber qué máquina publica, y el vídeo seguiría sin poder salir desde la nube. Subirlo a mano
  no sirve: SP-5 midió que `drive.file` no muestra lo que crea otra aplicación. Hay que recuperarlo antes de publicarlo en otra
  cuenta desde la nube; si no, el permiso de publicar ya lo rechaza con `render_missing`.
- `restore` sube primero y anota después un evento `sync.cloud_restored`; entre la marca y ese evento vale el último. Se puede hacer
  en cualquier máquina con la copia de la huella marcada. Un vídeo recuperado vuelve a recomendarse si cumple las reglas; con una
  publicación programada no las cumple (10.5).
- Una máquina sin el historial al día podría volver a subir un render quitado. Por eso `push` lee antes las marcas de los registros
  de la nube. Lo peor que puede pasar es que el archivo vuelva y se recomiende otra vez; no se pierde nada.
- `plan_id` sale del proyecto, los vídeos, las rutas y las huellas. `--source` es la referencia al mensaje de Miguel y solo sirve de
  rastro, como en la historia 4: `mcc` no comprueba que exista y un agente podría inventarlo. Se le dice a Miguel en la pregunta 2.
  Donde el proyecto exige firma, la limpieza la pide (E10).
- La parte B depende también de la historia 1 (rclone real) y de la 5 (turnos y cortes). No figuran en `after` para no frenar la
  parte A.
- **Panel (E10, `story-full-review.md`).** «Por decidir» enseña una tarjeta por proyecto con el número de vídeos y el espacio. Al
  abrirla, una lista con casillas, ninguna marcada. La confirmación nombra el proyecto, la cuenta y lo que se va a quitar. La
  tarjeta puede llegar con la parte A, solo para mirar.
- Lo que SP-5 midió con Drive real y afecta aquí:
  - Drive da el SHA-256 en el listado sin bajar el archivo: basta para 10.6 en el lado de la nube.
  - Dos subidas a la vez dejan dos archivos con el mismo nombre, y las dos salen con código 0. Quitar por nombre no diría cuál; de
    ahí 10.14 y 11.13.
  - El código 1 de rclone no distingue permiso de red. Tras un error, `mcc` vuelve a listar y no da nada por quitado.
  - En la nube `mcc` todavía no ve el remoto. No sustituye a 11.6, porque se va a arreglar.
- Assumption (sin comprobar; SP-5 no probó la papelera): rclone manda a la papelera por defecto (`--drive-use-trash`), también con
  el ámbito `drive.file`, y Drive la vacía a los 30 días. La prueba es con un archivo sintético en `mcc-spike-sp5`; la historia 1
  hoy prohíbe `delete`, así que la PO debe ampliarla. Si no se cumple, la parte B no se construye así.
- Assumption (se comprueba en la misma prueba): lo que está en la papelera sigue ocupando espacio hasta que se vacía. Si se
  confirma, `mcc` lo dice al terminar en lugar de dar el espacio por liberado.
- Assumption: limpiar solo desde una máquina `local` evita que la única copia quede en la nube donde trabaja el agente. Lo confirma
  Miguel. `local` es el valor por defecto, así que 11.6 mira de dónde sale: valen la variable o `config.toml`, no el valor supuesto.
- Assumption: Drive no es una copia de seguridad, pero tras limpiar puede quedar una sola copia del vídeo. El plan lo dice.
- Códigos nuevos: `CLEANUP_NOT_ALLOWED` (5), si un vídeo de la lista ya no se recomienda, y el aviso `NO_LOCAL_COPY`. Se reutilizan
  `USAGE_ERROR` (2), `RENDER_NOT_FOUND` (4), `RENDER_CHANGED` (5),
  `REVISION_CONFLICT` (5), `AUTHORIZATION_REQUIRED` (6), `LOCAL_ONLY` (7) y los de `sync status`.
- Ficheros que cambia: `src/mcc/storage/`, `src/mcc/workspace/`, el cableado de `cli`, `schemas/project.schema.json`,
  `schemas/error-codes.json`, contracts-outline.md y, en la parte B, `docs/sync-guide.md`.
- Definición de hecho: `make check` y `gate` en verde. La historia se cierra con las dos partes; si Miguel no acepta el cambio de
  regla, la PO separa la parte B y cierra la A.
