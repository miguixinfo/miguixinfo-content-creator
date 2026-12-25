---
id: 6
type: story
title: "Cada clip tiene una copia ligera para trabajar"
parent: epic-footage-editing
covers: ["E07-REQ-04"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 5]
refined: true
hitl: false
risk: medium
---

# Cada clip tiene una copia ligera para trabajar

## Description

Los clips de GoPro y de móvil pesan mucho, van en formatos que cuesta reproducir y cada uno tiene su cadencia y su color. Trabajar con
ellos directamente es lento. Esta historia crea de cada clip una copia ligera, siempre con el mismo formato.

- **Uniforme.** 720p, color normal (SDR) y fotogramas a ritmo constante, venga el clip como venga.
- **En su sitio.** El segundo 12,4 de la copia es el segundo 12,4 del original. De eso depende que los cortes acaben donde toca.
- **Desechable.** Se puede borrar y rehacer. El original solo se lee.

`mcc media ingest --execute` las crea al terminar de registrar. `mcc media proxies` hace las que falten.

## Requirements

- **E07-REQ-04 — Proxies:** CUANDO se registra un original, `mcc` debe crear un proxy SDR de fotogramas constantes.
- **E07-REQ-04.1 — Formato:** El proxy debe ser H.264 de 8 bits, `bt709`, con 720 píxeles en su lado corto y sonido AAC a 48 kHz.
- **E07-REQ-04.2 — Mismo instante:** `mcc` debe mantener cada imagen y cada sonido en su segundo del original, con un fotograma de margen.
- **E07-REQ-04.3 — HDR:** CUANDO el original es HLG o PQ, `mcc` debe convertirlo a SDR con la cadena que fijó la historia 1.
- **E07-REQ-04.4 — Color desconocido:** SI un clip de 10 bits no dice qué color usa, ENTONCES `mcc` debe tratarlo como `bt709` y avisar
  con `COLOR_UNKNOWN`.
- **E07-REQ-04.5 — Rotación:** CUANDO el original dice que está girado, `mcc` debe crear el proxy ya derecho.
- **E07-REQ-04.6 — Capítulos:** CUANDO un clip tiene varios capítulos, `mcc` debe crear un solo proxy continuo.
- **E07-REQ-04.7 — Varias pistas:** SI el clip tiene varias pistas de sonido, ENTONCES `mcc` debe usar la primera que se pueda decodificar
  y apuntar cuál.
- **E07-REQ-04.8 — Sin sonido:** SI el clip no tiene sonido, ENTONCES `mcc` debe crear el proxy con silencio y apuntarlo.
- **E07-REQ-04.9 — Limpio:** `mcc` nunca debe copiar al proxy metadatos, telemetría ni código de tiempo del original.
- **E07-REQ-04.10 — Seguir:** CUANDO se repite la orden, `mcc` debe crear solo los proxies que faltan o cuyo original o receta ha cambiado.
- **E07-REQ-04.11 — Uno que falla:** SI un clip no se puede convertir, ENTONCES `mcc` debe registrar el fallo y continuar con los demás.
- **E07-REQ-04.12 — Entero o nada:** SI el proceso se corta, ENTONCES ningún proxy incompleto debe quedar con su nombre final.
- **E07-REQ-04.13 — Filtros que faltan:** SI ffmpeg no tiene los filtros de color, ENTONCES `mcc` debe salir con código 7 antes de
  convertir ningún clip.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: `mcc doctor --profile studio`. El perfil `edit` es nuevo y aparte.
- Must not change: lo que mide y corrige `mcc.media` en los vídeos generados.
- Reglas de seguridad: ffmpeg solo abre archivos locales, sin *shell*, con lista de argumentos y límite de tiempo. El original es
  siempre una entrada; la salida va a la carpeta de trabajo.
- Fuera de alcance: estabilizar (historia 12), aplicar un LUT (historia 9) y usar los `.LRV` de la GoPro.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-04, 04.1 | Clip HEVC de 10 bits HLG y cadencia variable | H.264 `yuv420p` `bt709`, 720 en el lado corto y cadencia nominal igual a la media | Test con ffmpeg |
| E07-REQ-04.2 | Destello y pitido en el segundo 2, en clips de 24, 59,94, cadencia variable e inicio desfasado | Los dos en el segundo 2, con un fotograma de margen | Test con ffmpeg por caso |
| E07-REQ-04.3 | Escala de grises HLG y PQ | Grises en orden, sin quemar el blanco de referencia | Test que mide la imagen |
| E07-REQ-04.4 | 10 bits sin datos de color | Proxy creado y aviso | Test de CLI |
| E07-REQ-04.5 | Clip con rotación de 90 y de 180 grados | Vertical y derecho; la marca de arriba sale arriba | Test con ffmpeg |
| E07-REQ-04.6 | Tres capítulos de 1 s con un destello en cada uno | Un proxy de 3 s con los destellos en su sitio | Test con ffmpeg |
| E07-REQ-04.7, 04.8 | Dos pistas, la primera ilegible; ninguna | Suena la segunda, apuntada; silencio, apuntado | Test por caso |
| E07-REQ-04.9 | Clip con lugar, título y fecha | Ninguno en el proxy | Test que lo busca |
| E07-REQ-04.10 | Repetir; cambiar la versión de la receta | 0 creados; todos rehechos | Test de CLI |
| E07-REQ-04.11 | Clip con la segunda mitad dañada, entre dos sanos | Dos proxies y un fallo con motivo | Test de CLI |
| E07-REQ-04.12 | `kill -9` durante la conversión | Sin archivo final; repetir termina bien | Test con proceso matado |
| E07-REQ-04.13 | ffmpeg falso sin `zscale` | Código 7 y la orden de instalación | Test de CLI |
| INV-4 | Cada caso anterior | Originales iguales | Comprobación común de la historia 5 |
| INV-13 | Dos proyectos | El ajeno, con las mismas huellas | Test de integración |
| INV-11 | `media proxies`, con y sin `--execute` | Sobre válido y código de salida | Test de CLI común |

Verify: Un clip sintético HDR y de cadencia variable da un proxy SDR de cadencia constante.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (paso 4)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#almacén-de-contenido (`library/proxies/`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07
- decisions — docs/decisions.md, SP-7 (lo escribe la historia 1) e «Historia 4.4» (cómo se lanza ffmpeg)

## Notes

- Risk: medio, porque un proxy malo se rehace, pero uno desplazado haría cortar mal todo el montaje. Comprobación adicional: la PR
  incluye la tabla de desfases medidos por cadencia.
- Tamaño: unas 800 líneas con tests, en una PR. Orden: receta y tiempos en el dominio, conversión en `mcc.media`, orden y perfil `edit`
  de `doctor`.
- El segundo cero de un clip es su primera imagen visible. Se corrige el desfase de inicio, que en los móviles no es cero, y se usa la
  misma cuenta en el render final (historia 12). La función vive en un solo sitio.
- Cadencia del proxy: la fracción normal más cercana a la media del clip (24000/1001, 24, 25, 30000/1001, 30, 50, 60000/1001 o 60); por
  encima de 60 se queda en la mitad que toque. La cámara lenta se decide en el montaje con `speed`.
- `library/proxies/<asset_id>.mp4` y a su lado `<asset_id>.json`, con la huella del clip, la versión de la receta y la de ffmpeg. No se
  sincroniza (E06) y borrar la carpeta no pierde nada.
- Mismos bytes solo con la misma versión de ffmpeg y el mismo procesador. Nadie depende de ellos: la receta decide si hay que rehacer.
- El límite de tiempo es proporcional a la duración, no los 5 minutos fijos de hoy. El avance va a stderr por clip.
- Se usa `libx264` y no el codificador del Mac, para que la CI pruebe lo mismo. Si un viaje de una hora tarda más de 30 minutos, el
  codificador del Mac será una opción posterior.
- `mcc doctor --profile edit` comprueba ffmpeg y cada filtro que usa la épica, y da la orden de instalación. En Homebrew es
  `ffmpeg-full`, que hay que poner en el `PATH` (historia 1).
- iPhone: la pista de sonido espacial no se puede decodificar y la segunda suele ser estéreo normal. Las pistas de datos se ignoran.
- Assumption: un clip *log* (GoPro plano o Apple Log) se ve apagado en el proxy. El LUT de cámara se aplica en el montaje (historia 9).
- Assumption: antes de convertir se cuentan 40 MB por minuto de clip; si no caben, `NOT_ENOUGH_SPACE`.
- Códigos nuevos: `MEDIA_CONVERSION_FAILED` (3, solo si ningún clip se pudo convertir). Se reutilizan `TOOL_MISSING` (7) y los de la
  historia 5.
- Ficheros que crea: `schemas/proxy.schema.json` y los casos de uso en `src/mcc/editing/`. Cambia `src/mcc/media/`, el cableado de `cli`,
  `scripts/bootstrap.sh` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
