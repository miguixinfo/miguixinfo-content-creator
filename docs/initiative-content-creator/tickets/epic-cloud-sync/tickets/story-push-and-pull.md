---
id: 3
type: story
title: "Un proyecto pasa de una máquina a otra sin cambiar un byte"
parent: epic-cloud-sync
covers: ["E06-REQ-03", "E06-REQ-06"]
okrs: []
invariants: ["INV-2", "INV-4", "INV-11", "INV-12", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2]
refined: true
hitl: false
risk: high
---

# Un proyecto pasa de una máquina a otra sin cambiar un byte

## Description

Un vídeo hecho en la nube tiene que llegar al Mac igual que salió. Esta historia copia, y es la primera que puede reemplazar
un archivo.

- **Subir y bajar.** `mcc sync push` y `mcc sync pull` enseñan el plan. Solo con `--execute` copian, en una dirección.
- **Comprobar.** Cada archivo se compara por su huella al llegar. El que no coincide no se da por bueno.
- **No perder nada.** Solo se reemplaza lo que cambió en un único lado, y la versión anterior se guarda antes. Nada se borra.
- **Cuidar el dinero.** El libro de gasto de cada máquina viaja y se suma. Una voz pagada se añade; nunca se sustituye.

Si hay algún conflicto, en esta historia no se copia nada. La historia 4 enseña a resolverlo.

## Requirements

- **E06-REQ-03 — Plan antes de copiar:** SI `push` o `pull` no se confirma, ENTONCES `mcc` debe mostrar el plan sin
  copiar archivos.
- **E06-REQ-03.1 — Qué dice el plan:** El plan debe listar cada archivo con su acción (`add` o `replace`), su tamaño y el total de
  bytes.
- **E06-REQ-03.2 — Nada que copiar:** CUANDO los dos lados son iguales, `mcc` debe responder con `data.changed: false`.
- **E06-REQ-03.3 — Solo su dirección:** `push` nunca debe cambiar un archivo del proyecto local, ni `pull` uno de la nube.
- **E06-REQ-03.4 — Orden seguro:** `mcc` debe copiar `video.json` después de los demás archivos de su vídeo, y `project.yaml` al
  final.
- **E06-REQ-03.5 — Archivo que falla:** SI un archivo de un vídeo no llega bien, ENTONCES `mcc` debe dejar sin copiar el
  `video.json` de ese vídeo.
- **E06-REQ-03.6 — Versión anterior:** CUANDO se va a reemplazar un archivo, `mcc` debe guardar antes la versión anterior en
  `_versions/` de ese mismo lado.
- **E06-REQ-03.7 — Entero o nada:** `pull` debe poner cada archivo en su sitio ya completo y comprobado, con un solo renombrado.
- **E06-REQ-03.8 — Cambio a mitad:** SI un archivo que se va a reemplazar cambió después del plan, ENTONCES `mcc` debe dejarlo
  como está y salir con código 5.
- **E06-REQ-03.9 — Manifiesto no válido:** SI un manifiesto de la nube no cumple su esquema, ENTONCES `pull` debe conservar el
  local y salir con código 3.
- **E06-REQ-03.10 — Primera bajada:** CUANDO se ejecuta `pull --remote` sobre un proyecto que no existe en local, `mcc` debe
  crearlo con los archivos de la nube.
- **E06-REQ-03.11 — Con conflictos:** SI hay algún conflicto, ENTONCES `mcc` debe salir con código 5 sin copiar nada.
- **E06-REQ-03.12 — Registros que crecen:** `mcc` nunca debe reemplazar un archivo `.jsonl` por otro que no empiece por todos sus
  bytes.
- **E06-REQ-03.13 — Línea a medias:** SI un archivo `.jsonl` no acaba en fin de línea, ENTONCES `mcc` debe dejarlo para la próxima
  copia y decirlo.
- **E06-REQ-03.14 — Gasto sumado:** CUANDO llega el libro de otra máquina, la puerta de gasto debe contarlo contra el tope en la
  siguiente petición.
- **E06-REQ-03.15 — Voces solo añadidas:** `mcc` nunca debe reemplazar una entrada de `shared/voice-cache/`.
- **E06-REQ-03.16 — Voz que falta:** SI una entrada de `shared/voice-cache/` falta en el destino, ENTONCES `mcc` debe copiarla
  aunque conste como borrada.
- **E06-REQ-03.17 — Aviso antes de pagar:** SI faltan voces comunes por traer, ENTONCES `pull` debe avisar con
  `COMMON_NOT_SYNCED` de que pedir una voz podría pagarla otra vez.
- **E06-REQ-06 — Comprobación:** CUANDO termina una copia, `mcc` debe comparar el hash de cada archivo en los dos
  extremos.
- **E06-REQ-06.1 — No coincide:** SI el hash de un archivo copiado no es el del origen, ENTONCES `mcc` debe salir con código 8 y
  nombrarlo.
- **E06-REQ-06.2 — Base:** `mcc` debe anotar en la base solo los archivos cuyo hash ha comprobado en los dos lados.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus valores, en
  el repositorio, los manifiestos y los registros.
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
- Must not change: la clasificación y las exclusiones de la historia 2. Copiar usa la misma lista que enseña `status`.
- Must not change: el formato del libro de gasto, del historial ni de la caché de voz.
- Reglas de seguridad: rclone nunca escribe dentro de un proyecto local; baja a una carpeta aparte y `mcc` pone el archivo.
  Tampoco se usan sus órdenes `sync`, `bisync`, `move`, `delete` ni `purge`. Los tests no usan red ni Drive.
- No se hace ninguna copia a la nube real en esta historia. La primera es con Miguel, en la historia 5.
- Fuera de alcance: resolver conflictos (historia 4), cortes, cuotas y renders en curso (historia 5), copia de seguridad.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E06-REQ-03, 03.1 | `push` y `pull` sin `--execute` | El plan; mismas huellas en los dos lados | Test de CLI |
| E06-REQ-03.2 | Segunda ejecución | `changed: false`; 0 archivos copiados | Test de CLI |
| E06-REQ-03.3 | Cambios distintos en cada lado | `push` no toca lo local; `pull` no toca la nube | Test de integración |
| E06-REQ-03.4, 03.5 | Un render que falla al copiarse | `video.json` y `project.yaml` siguen como estaban | Test con backend que falla |
| E06-REQ-03.6 | Reemplazo en cada dirección, dos veces el mismo día | Dos versiones anteriores, con sus bytes | Test de integración |
| E06-REQ-03.7 | Proceso muerto justo antes del renombrado | El archivo anterior, entero | Test con proceso matado |
| E06-REQ-03.8 | Cambio local y cambio en la nube entre el plan y la copia | Código 5; el cambio sigue ahí | Test por caso |
| E06-REQ-03.9 | `video.json` roto, de versión futura y de otro proyecto | Código 3; el local con la misma huella | Test por caso |
| E06-REQ-03.10 | Almacén vacío y almacén con otro proyecto | Proyecto creado; `mcc project validate` sin errores | Test de CLI |
| E06-REQ-03.11 | Un conflicto y diez archivos nuevos | Código 5; 0 archivos copiados | Test de CLI |
| E06-REQ-03.12, 03.13 | Libro más corto en el origen; última línea sin acabar | No se reemplaza; queda pendiente y se dice | Test por caso |
| E06-REQ-03.14 | Tope 1.000; dos almacenes gastan 700 cada uno; se sincronizan | 1.400 gastados y siguiente petición con código 6 | Test de integración con la puerta |
| E06-REQ-03.15, 03.16 | Voz distinta en cada lado; voz borrada a mano en uno | Las dos siguen; vuelve la que falta | Test de integración |
| E06-REQ-03.17 | Proyecto bajado sin lo común | Aviso con el número de voces que faltan | Test de CLI |
| E06-REQ-06, 06.1, 06.2 | Un byte alterado al subir y al bajar | Código 8 y su ruta; ese archivo no está en la base | Test con backend que altera |
| INV-4 | `include_raw: true`, original distinto en la nube | No se reemplaza en ningún lado | Test de integración |
| INV-12 | 500 combinaciones al azar de los dos lados y la base | Todo contenido previo sigue en su sitio o en `_versions/` | Test de propiedad con semilla fija |
| INV-2, INV-13 | Dos proyectos y una clave falsa en uno | La clave no llega; el otro proyecto no cambia | Test que lo busca |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Subir un proyecto y bajarlo en una carpeta vacía da los mismos hashes; sin confirmar, no se copia nada.

## References

- parent — docs/initiative-content-creator/tickets/epic-cloud-sync/epic-cloud-sync.md, sección Requirements
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sincronización-e06 (tabla a tres bandas y `_versions/`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-12--sincronizar-es-copiar-con-detección-de-conflictos (AD-12) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-4--lo-que-sale-al-exterior-se-planifica-por-defecto (AD-4)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-7--escrituras-atómicas-con-revisión-sin-bloqueos-entre-máquinas (AD-7)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-16--la-caché-de-voz-y-los-tiempos-son-contratos-congelados (AD-16)
- decisions — docs/decisions.md, SP-5 (lo escribe la historia 1), SP-13, «Historia 4.3» (libro de gasto) y «Historia 4.4» (caché de voz)

## Notes

- Risk: alto, porque un fallo aquí pierde trabajo o dinero ya gastado. Comprobación adicional: la PR incluye la salida de un viaje
  completo entre dos almacenes sintéticos, con las huellas de todos los archivos antes y después.
- Tamaño: unas 1.100 líneas con tests, en dos PR. Orden de construcción:
  1. Plan, `push`, `_versions/` en la nube, comprobación y escritura de la base.
  2. `pull`, primera bajada, registros, voces y el test de propiedad.
- **Qué pasa con lo que es de cada máquina.** Es la regla para dos máquinas que se sincronizan:

  | Qué | Cómo viaja | Si las dos cambiaron |
  | --- | --- | --- |
  | `events/` y `spend/` | Un archivo por máquina; se copian todos, también los de máquinas que ya no existen | Gana el que continúa al otro; si ninguno lo hace, conflicto |
  | `metrics/` | Un archivo por cuenta, con la misma regla de continuación | Igual |
  | Topes | En `project.yaml`, como un manifiesto más | Conflicto |
  | `shared/voice-cache/` | Con `--common`; solo se añade | Cada lado conserva la suya: las dos están pagadas |
  | Índice, bloqueos, trabajo | No viajan; el índice se pone al día solo | — |

- Mientras dos máquinas no se sincronicen, cada una dispone del tope entero (límite ya anotado en la historia 4.3). Sincronizar no lo
  evita: hace que se vea. Si la suma pasa del tope, no se corrige nada y la siguiente petición se rechaza.
- Orden de copia: historial y gasto, después los archivos de cada vídeo, su `video.json`, y al final `project.yaml`. El
  historial va primero porque una retirada de permiso debe llegar antes que el manifiesto (E05, INV-6.5).
- `_versions/` está en la raíz de cada lado, fuera de los proyectos: `_versions/<aaaammddThhmmssZ>-<request_id>/<ruta>`. Nadie la
  sincroniza ni la vacía. En el proyecto nunca se crean copias con otro nombre: un archivo de más en `spend/` bloquea el
  gasto.
- `pull` baja a `.mcc/incoming/`, en el mismo disco que el proyecto. Para sustituir un manifiesto o un registro toma el mismo turno
  que la orden que lo escribe, y vuelve a mirar la huella justo antes. Para las voces usa `add_whole`, que nunca pisa y no
  necesita enlaces duros.
- `push` sube una copia tomada con ese mismo turno, para que un añadido a mitad no la parta. Antes de cada reemplazo vuelve a leer la
  huella de la nube y usa `--backup-dir`.
- Límite conocido: entre esa lectura y el reemplazo, otra máquina puede subir el mismo archivo. No se puede cerrar sin un bloqueo
  fiable (SP-13). Lo que hubiera queda en `_versions/`, así que no se pierde.
- Si la carpeta no se puede asegurar en disco (`WRITE_NOT_SYNCED`), el archivo no se anota en la base. La siguiente consulta lo ve
  igual en los dos lados y lo anota.
- Un archivo borrado en un lado no se borra en el otro ni se vuelve a copiar; `status` lo dice. Si además cambió en el otro lado, se
  copia, porque no hay nada que pisar.
- En un almacén vacío, `pull` crea antes `store.json` con su propio `store_id`. Dos copias no comparten identificador: el índice de
  cada una es suyo.
- Un `video.json` importado conserva `legacy.source` tal cual. Es un dato; no se busca esa ruta en la máquina que lo recibe.
- Las escenas son código que se ejecuta en el navegador (historia 4.6). Bajar un proyecto es fiarse de quien puede escribir en esa
  carpeta de Drive: la guía de la historia 5 pide no compartirla.
- Assumption: `pull --project <p> --remote <nombre>:<carpeta>` solo se admite si el proyecto no existe en local. El arquitecto lo
  confirma.
- Assumption: `_versions/` lleva hora y petición, y no solo la fecha de AD-12, para que dos reemplazos del mismo día no se
  pisen. El arquitecto lo confirma.
- Assumption: dos entradas de voz distintas con la misma clave son las dos válidas y cada lado conserva la suya. AD-12 no lo
  dice; lo pide la regla de no sustituir nunca una entrada.
- Assumption: `push` y `pull` de un proyecto no copian lo común; lo avisan. Es otra orden, con `--common` (AD-29).
- Códigos nuevos: `SYNC_NOT_CONFIGURED` (3), `SYNC_CONFLICT` (5) y `SYNC_VERIFY_FAILED` (8). Un cambio a mitad usa
  `REVISION_CONFLICT` (5).
- Ficheros que cambia: `src/mcc/storage/`, la fachada de `src/mcc/workspace/` (validar y sustituir un manifiesto, y tomar su
  turno), el cableado de `cli`, `schemas/error-codes.json` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
