---
id: 5
type: story
title: "Una carpeta de clips entra sin tocar los originales"
parent: epic-footage-editing
covers: ["E07-REQ-01", "E07-REQ-02", "E07-REQ-03"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: ["2.6", "4.8"]
refined: true
hitl: false
risk: high
---

# Una carpeta de clips entra sin tocar los originales

## Description

Todo montaje empieza por una carpeta de clips que no se puede perder ni estropear. Esta historia la registra: copia cada clip al
proyecto, comprueba que la copia es idéntica y apunta qué es cada uno.

- **Mirar.** `mcc media ingest <carpeta>` enseña qué hay, cuánto ocupa y qué quedará fuera. Solo con `--execute` copia.
- **Copiar sin tocar.** El origen se abre solo para leer. La copia queda protegida contra escritura.
- **Unir capítulos.** Una grabación larga que la GoPro partió en varios archivos cuenta como un solo clip.
- **Seguir.** Un clip dañado se apunta y los demás continúan. Si la copia se corta, repetir la orden sigue donde estaba.

Con `--reference` los clips no se copian: se registran donde están, por ejemplo en un disco externo. `mcc media verify` comprueba
cuando se quiera que ningún original ha cambiado.

## Requirements

- **E07-REQ-01 (OKR-4) — Ingesta:** CUANDO se registra una carpeta de clips, `mcc` debe guardar el hash y los datos técnicos de
  cada original.
- **E07-REQ-01.1 — Plan antes de copiar:** SI la ingesta no se confirma con `--execute`, ENTONCES `mcc` debe listar los clips, lo que
  queda fuera y los bytes sin escribir nada.
- **E07-REQ-01.2 — Copia comprobada:** CUANDO copia un clip, `mcc` debe calcular su SHA-256 al leerlo y compararlo con el de la copia
  releída del disco.
- **E07-REQ-01.3 — Entero o nada:** SI el proceso muere durante una copia, ENTONCES ningún archivo incompleto debe quedar con su
  nombre final.
- **E07-REQ-01.4 — Seguir:** CUANDO se repite una ingesta cortada, `mcc` debe copiar solo los clips que faltan.
- **E07-REQ-01.5 — Sin cambios:** CUANDO se repite una ingesta completa, `mcc` debe responder con `data.changed: false`.
- **E07-REQ-01.6 — Espacio:** SI los clips no caben en el disco dejando 5 GB libres, ENTONCES `mcc` debe rechazar la ingesta antes de
  copiar.
- **E07-REQ-01.7 — Mismo contenido:** SI un clip ya está registrado en el proyecto con el mismo hash, ENTONCES `mcc` debe apuntarlo como
  repetido sin copiarlo.
- **E07-REQ-01.8 — Por referencia:** DONDE se usa `--reference <volumen>`, `mcc` debe guardar el volumen y la ruta relativa sin copiar
  el clip.
- **E07-REQ-01.9 — Datos técnicos:** `mcc` debe guardar de cada clip el códec, los bits, el color, la cadencia nominal y media, la
  rotación, el inicio, la duración y todas sus pistas.
- **E07-REQ-01.10 — Datos personales:** `mcc` nunca debe guardar en el inventario el lugar, el número de serie ni la ruta absoluta de
  un clip.
- **E07-REQ-01.11 — Clip con lugar:** SI un clip lleva coordenadas o telemetría, ENTONCES `mcc` debe apuntar `has_location: true` sin
  su valor.
- **E07-REQ-01.12 — Solo en su máquina:** SI el proyecto es `local_only` y la máquina es de nube, ENTONCES `mcc` debe salir con código
  7 y `LOCAL_ONLY`.
- **E07-REQ-02 — Archivo ilegible:** SI un clip no se puede leer, ENTONCES `mcc` debe registrar el fallo y continuar con
  los demás.
- **E07-REQ-02.1 — Nada sin nombrar:** `mcc` debe listar en `data.skipped` cada archivo que no registra, con su motivo.
- **E07-REQ-02.2 — Origen que cambia:** SI un clip cambia mientras se lee, ENTONCES `mcc` debe apuntarlo como fallo y descartar la copia.
- **E07-REQ-02.3 — Enlaces:** SI una ruta de la carpeta es un enlace, ENTONCES `mcc` debe apuntarla sin seguirla.
- **E07-REQ-03 — Capítulos de GoPro:** CUANDO una grabación está partida en capítulos, `mcc` debe tratarlos como un
  clip continuo en su orden.
- **E07-REQ-03.1 — Qué es un capítulo:** `mcc` debe unir solo archivos de la misma carpeta, con el mismo número de grabación, capítulos
  consecutivos y los mismos datos técnicos.
- **E07-REQ-03.2 — Falta uno:** SI falta un capítulo, ENTONCES `mcc` debe registrar cada tramo continuo como un clip con el aviso
  `CHAPTER_MISSING`.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-4.1 — Comprobar cuando se quiera:** CUANDO se ejecuta `mcc media verify`, `mcc` debe recalcular el hash de cada original y nombrar
  los que falten o hayan cambiado.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la sonda de `mcc.media` que usa el control de calidad de los vídeos generados.
- Must not change: `sync.include_raw: false`. Los originales no suben a la nube salvo que Miguel lo pida (E06).
- Reglas de seguridad: el origen se abre con un descriptor de solo lectura y sin seguir enlaces. Ninguna orden de E07 borra, renombra ni
  cambia permisos en la carpeta de origen. Los tests generan sus clips con ffmpeg; ningún clip real entra en git.
- Fuera de alcance: copias ligeras (historia 6), leer la telemetría, clips de 360 grados, fotos y borrar tarjetas.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-01, 02 | Tres clips, uno de ellos cortado a la mitad | Dos registrados con hash y datos; un fallo con motivo; código 0 | Test de CLI con ffmpeg |
| E07-REQ-01.1 | Sin `--execute` | Plan con bytes; almacén con las mismas huellas | Test de CLI |
| E07-REQ-01.2 | Copia con un byte alterado al escribir | Fallo de ese clip; sin archivo final | Test con escritor falso |
| E07-REQ-01.3, 01.4 | `kill -9` en el segundo de cuatro clips; se repite | Nombre final ausente; la segunda vez copia 3 | Test con proceso matado |
| E07-REQ-01.5 | Segunda ejecución | `changed: false`; 0 bytes copiados | Test de CLI |
| E07-REQ-01.6 | Disco falso con menos espacio que el plan | Código 3 y las dos cifras; 0 copiados | Test con puerto falso |
| E07-REQ-01.7 | El mismo clip con dos nombres y en otra tanda | Una copia; el otro, `duplicate_of` | Test de integración |
| E07-REQ-01.8 | Volumen configurado, sin configurar y desmontado | Registrado sin copia; código 3; código 4 | Test por caso |
| E07-REQ-01.9 | HEVC de 10 bits HLG, cadencia variable, rotado 90 grados y con dos audios | Cada dato en su campo | Test con ffmpeg por caso |
| E07-REQ-01.10, 01.11 | Clip con `location` y carpeta con un nombre propio en la ruta | Ni coordenadas ni ruta en el almacén ni en la salida; `has_location: true` | Test que lo busca |
| E07-REQ-01.12 | `MCC_HOST_ROLE=cloud` en cada orden nueva | Código 7; nada escrito | Test por orden |
| E07-REQ-02.1, 02.3 | `.LRV`, `.THM`, `.JPG`, `.360`, `.icloud`, archivo oculto y enlace | Todos en `skipped` con su motivo | Test por caso |
| E07-REQ-02.2 | Clip que crece durante la lectura | Fallo; sin copia | Test de integración |
| E07-REQ-03, 03.1 | `GX010042`, `GX020042` y `GX010043`; mismo número en otra carpeta y con otra resolución | Dos clips; los ajenos aparte; la duración es la suma | Test de dominio con tabla y uno con ffmpeg |
| E07-REQ-03.2 | Capítulos 1 y 3 | Dos clips y el aviso | Test de dominio |
| INV-4 | Cada orden, con éxito, con fallo y cortada | Origen con mismo contenido, fecha, permisos y número de archivo | Comprobación común a todos los tests de E07 |
| INV-4 | Carpeta de origen montada de solo lectura | Termina bien | Test de integración |
| INV-4.1 | Original cambiado, borrado y con el volumen sin montar | Los tres nombrados; código 5 | Test de CLI |
| INV-13 | Dos proyectos | El ajeno, con las mismas huellas | Test de integración |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Con tres clips y uno dañado, quedan dos registrados y un fallo anotado; el origen conserva sus hashes.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-20--el-material-real-se-queda-en-el-mac-y-no-se-toca (AD-20: copiar, referenciar y `LOCAL_ONLY`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (pasos 1 y 2) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#almacén-de-contenido
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-7--escrituras-atómicas-con-revisión-sin-bloqueos-entre-máquinas (AD-7)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 (`library/ingest/<batch>.json`)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-no-funcionales (NFR-9)
- decisions — docs/decisions.md, «Historia 2.7» (abrir y huella), «Historia 4.8» (sonda) y SP-7 (lo escribe la historia 1)

## Notes

- Risk: alto, porque es lo único que se acerca al material que Miguel no puede repetir. Comprobación adicional: la PR incluye el
  listado de la carpeta de origen (tamaño, fecha, permisos y huella) antes y después de una ingesta normal, una cortada y una con
  fallos.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Inspección de clips en `mcc.media`, reglas de capítulos y de exclusión, esquema del inventario y el plan sin copiar.
  2. Copia comprobada, reanudación, `--reference` y `mcc media verify`.
- Nace el módulo `mcc.editing`, dueño de las órdenes `mcc media`. Medir y decodificar siguen en `mcc.media`, que gana una inspección
  nueva: la actual cuenta los fotogramas leyendo el archivo entero y se corta a los 5 minutos, y un clip puede ocupar 4 GB.
- `ast_` y un ULID identifican el clip. Un clip guarda `files[]`, uno por capítulo, con ruta, huella, tamaño, inicio dentro del clip y
  duración. Si hay varios, la huella del clip es el SHA-256 de las huellas de sus archivos, una por línea y en orden. Nunca se escribe un
  archivo unido.
- El inventario se guarda tras cada clip comprobado. Lo que se copió sin llegar a apuntarse se reconoce por su huella.
- Se conserva la subcarpeta (`100GOPRO/GX010042.MP4`), porque una tarjeta repite nombres. La copia va primero a un temporal que
  empieza por punto, en el mismo disco, y se pone con un renombrado que no pisa.
- Fecha de grabación: se guarda la que dice el clip con `clock: claimed`. Una GoPro sin hora puesta miente, y no hay forma de saberlo.
- Los nombres conocidos de capítulos son `GHccnnnn`, `GXccnnnn` y los antiguos `GOPRnnnn` y `GPccnnnn`. La historia 1 lo contrasta con
  una grabación real; si difiere, cambia una tabla del dominio.
- La pista de telemetría (`gpmd`) no se puede fabricar con ffmpeg (probado el 2026-12-25). Su caso se prueba con la respuesta de
  `ffprobe` escrita a mano, que es texto.
- Archivos de iCloud sin descargar: los `.icloud` se apuntan como `not_downloaded`. En macOS otros se bajan solos al leerlos y la
  ingesta tarda más; no se hace nada especial.
- La comprobación de INV-4 es una utilidad común de los tests (`tests/support/`) que usan todas las historias de la épica, junto al
  generador de clips. Los clips de prueba miden 320x180 y duran 1 o 2 segundos, para no alargar `make check`.
- Assumption: la ingesta pide `--execute`, aunque AD-4 deja actuar a lo que solo escribe en el almacén. Copiar decenas de GB merece
  un plan antes. Vale igual para copias ligeras, análisis y render final. El arquitecto lo confirma.
- Assumption: la tanda se llama como la carpeta, en kebab-case, o lo que diga `--batch`. Repetir con la misma tanda sigue la anterior.
- Assumption: los volúmenes se traducen en `[volumes]` de `config.toml`, por ejemplo `viajes = "/Volumes/Viajes"`. El nombre es lo
  único que entra en el almacén.
- Assumption: `assets[]` lleva `files[]` en vez de `path`, `sha256` y `chapter_group` sueltos, y se añade `skipped[]`. El arquitecto lo
  lleva a contracts-outline.md, con `mcc media verify`, que es una orden nueva.
- Assumption: en un proyecto `mixed` manda `location`. Si es `any`, la nube puede usar los clips que tenga.
- Códigos nuevos: `LOCAL_ONLY` (7), `SOURCE_FOLDER_INVALID` (3), `NOT_ENOUGH_SPACE` (3), `VOLUME_UNKNOWN` (3), `ORIGINAL_MISSING` (4) y
  `ORIGINAL_CHANGED` (5). Una carpeta que se cruza con el almacén usa `SOURCE_OVERLAPS_STORE` (3).
- Ficheros que crea: `src/mcc/editing/` con la forma estándar, sus tests y `schemas/ingest.schema.json`. Cambia `src/mcc/media/`, la
  configuración de `src/mcc/workspace/`, el cableado de `cli`, `schemas/error-codes.json` y contracts-outline.md. `mcc.editing` ya
  tiene su sitio en los contratos de `import-linter`.
- Definición de hecho: `make check` y `gate` en verde.
