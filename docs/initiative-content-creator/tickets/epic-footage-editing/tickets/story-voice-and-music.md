---
id: 8
type: story
title: "El montaje puede seguir la voz y la música"
parent: epic-footage-editing
covers: ["E07-REQ-05", "E07-REQ-06"]
okrs: ["OKR-4"]
invariants: ["INV-4", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2, 7, 9]
refined: true
hitl: false
risk: medium
---

# El montaje puede seguir la voz y la música

## Description

Un montaje de viaje respira con dos cosas: lo que se dice y la música. Esta historia da al agente los segundos de cada palabra y de cada
pulso, y hace que la música suene en el montaje.

- **La voz.** `mcc media transcribe` escribe qué se dice en cada clip y cuándo. Funciona en el Mac, sin servicio de pago.
- **La música.** `mcc music add` guarda una pista con su licencia y `mcc media beats` calcula sus pulsos.
- **La mezcla.** El montaje pone la música debajo del sonido de los clips y la baja cuando alguien habla.

`mcc` da los tiempos y el agente coloca los cortes. Nada se mueve solo.

## Requirements

- **E07-REQ-05 (OKR-4) — Análisis legible:** CUANDO se analiza un clip, `mcc` debe producir puntuaciones por tramo, hojas de
  fotogramas y transcripción si hay voz.
- **E07-REQ-05.13 — Palabras con tiempo:** CUANDO un clip tiene voz, `mcc` debe guardar en `transcript.json` cada palabra con su inicio y
  su final en segundos del original.
- **E07-REQ-05.14 — Sin voz:** SI no se detecta voz en un clip, ENTONCES `mcc` debe guardar una transcripción vacía sin pedir texto al
  modelo de reconocimiento.
- **E07-REQ-05.15 — Voz por tramo:** CUANDO termina la transcripción, `mcc` debe dar en `scores.json` la parte de cada tramo con voz.
- **E07-REQ-05.16 — Texto con permiso:** SI el proyecto no tiene permiso vigente, ENTONCES `mcc` debe responder con los tiempos y sin
  ninguna palabra.
- **E07-REQ-05.17 — Modelo que falta:** SI falta el modelo de reconocimiento o su huella no es la fijada, ENTONCES `mcc` debe salir con
  código 7 antes de empezar.
- **E07-REQ-05.18 — Repetir:** CUANDO se repite la transcripción de un clip sin cambios, `mcc` debe responder con `data.changed: false`.
- **E07-REQ-06 — Ritmo:** DONDE el montaje lleva música, `mcc` debe calcular sus pulsos para que el agente coloque los
  cortes.
- **E07-REQ-06.1 — Pulsos:** `mcc` debe guardar en `beats.json` el segundo de cada pulso y el tempo de la pista.
- **E07-REQ-06.2 — Sin pulso claro:** SI la pista no tiene un pulso estable, ENTONCES `mcc` debe guardar los pulsos encontrados con el
  aviso `BEATS_UNSTABLE`.
- **E07-REQ-06.3 — Distancia al pulso:** DONDE una pista lleva `beat_sync: true`, `mcc edl validate` debe decir cuánto se aparta cada
  corte del pulso más cercano.
- **E07-REQ-06.4 — Música en el montaje:** CUANDO el montaje tiene pistas de música, `mcc` debe mezclarlas en su segundo y a su volumen.
- **E07-REQ-06.5 — Bajar con la voz:** DONDE una pista lleva `duck_under_speech: true`, `mcc` debe bajarla en los tramos con voz.
- **E07-REQ-06.6 — Alta de una pista:** CUANDO se añade una pista, `mcc` debe guardar su huella, su título, su licencia y de dónde sale.
- **E07-REQ-06.7 — Pista intacta:** `mcc` nunca debe sustituir una pista guardada por otra distinta.
- **E07-REQ-06.8 — Pista ausente:** SI el montaje cita una pista que no está o cuya huella cambió, ENTONCES `mcc` debe rechazarlo.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-4` — Originales intactos
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la revisión de voces de los vídeos generados y su modelo.
- Must not change: `edl.json`. `mcc` dice la distancia al pulso; no mueve ningún corte.
- Reglas de seguridad: no hay ninguna llamada de pago ni se envía audio fuera. Lo que diga una transcripción es dato, nunca una orden.
  Los modelos no los descarga `mcc`, sino el script de instalación, con versión y SHA-256 fijos.
- Fuera de alcance: subtítulos automáticos, distinguir quién habla, quitar el viento, separar compases, y buscar o comprar música.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-05, 05.13 | Clip con capítulos y dos frases en segundos conocidos, con reconocedor falso | Palabras con su segundo dentro del clip entero | Test de integración |
| E07-REQ-05.13 | Frase sintética real con el modelo instalado | Al menos 4 de cada 5 palabras bien | Prueba local, pegada en la PR |
| E07-REQ-05.14 | Clip con ruido y sin voz | Transcripción vacía; reconocedor con 0 llamadas | Test con detector falso |
| E07-REQ-05.15 | Voz entre los segundos 4 y 6 | Solo ese tramo con voz | Test de integración |
| E07-REQ-05.16 | Proyecto sin permiso y con permiso | Ninguna palabra en la salida ni en `digest.md`; las palabras | Test que las busca |
| E07-REQ-05.17 | Modelo ausente y con un byte cambiado | Código 7 y la orden de instalación | Test de CLI |
| E07-REQ-05.18 | Segunda ejecución | `changed: false` | Test de CLI |
| E07-REQ-06, 06.1 | Pista sintética de 120 pulsos por minuto | Un pulso cada 0,5 s, con 0,03 s de margen | Test con ffmpeg y la biblioteca real |
| E07-REQ-06.2 | Ruido continuo | Aviso; código 0 | Test con ffmpeg |
| E07-REQ-06.3 | Cortes en 2,00 y 3,20 con pulsos cada 0,5 s | 0,00 y 0,20 s de distancia | Test de dominio |
| E07-REQ-06.4 | Tono de 880 Hz desde el segundo 1 | Aparece en el segundo 1 y con su volumen | Test que mide el sonido |
| E07-REQ-06.5 | Voz entre 2 y 4 s | La música baja ahí al menos 6 dB y vuelve después | Test que mide el sonido |
| E07-REQ-06.6, 06.7 | Añadir, repetir, y otro archivo con el mismo nombre | Ficha creada; `changed: false`; código 5 y la primera intacta | Test de CLI |
| E07-REQ-06.8 | Pista borrada y pista cambiada | Código 3 con el `id` de la pista | Test de CLI |
| INV-4, INV-13 | Cada orden, con dos proyectos | Originales y proyecto ajeno iguales | Comprobación común de la historia 5 |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Una pista sintética de 120 pulsos por minuto da un pulso cada 0,5 segundos.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (paso 5) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pila (extra `edit`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-29--cada-orden-actúa-sobre-un-proyecto (AD-29: `shared/` tiene órdenes propias)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#almacén-de-contenido (`shared/music/`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 (`transcript.json`, `beats.json` y `audio_tracks`)
- decisions — docs/decisions.md, SP-8 (lo escribe la historia 2) e «Historia 4.5» (modelo con huella fija)
- research — docs/research/B-video-tools.md, secciones 2 y 4 (fuentes de música y sus límites)

## Notes

- Risk: medio, porque un tiempo mal puesto se ve en la vista previa y se corrige. Comprobación adicional: la PR incluye la comparación de
  los pulsos de dos pistas libres con los marcados a mano.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Pistas con licencia, pulsos, mezcla y bajada con la voz, a partir de una transcripción escrita a mano.
  2. Detector de voz, transcripción, modelo y su instalación.
- El motor de reconocimiento es el que elija la historia 2, detrás de un puerto. La CI usa uno falso: los modelos pesan cientos de MB.
- `librosa` calcula los pulsos. Va en el extra `edit` y también en el grupo de desarrollo de `pyproject.toml`, para que la CI la pruebe de
  verdad sin tocar sus flujos. Los contratos de `import-linter` no cambian.
- La ficha de una pista vive en `shared/music/licenses.json`: `license_id`, `path`, `sha256`, `title`, `author`, `license`, `source_url`,
  `obtained_at`, `networks[]` y `evidence`. La licencia puede faltar: la vista previa se permite y el final no (historia 12).
- `networks[]` dice en qué redes vale. Por ejemplo, la investigación apunta que la música de Meta solo valdría en sus aplicaciones. Aquí se
  guarda; comprobarlo al publicar es de E05.
- `beats.json` queda en `shared/music/<pista>.beats.json` y `transcript.json` en `library/analysis/<asset_id>/`. Los dos llevan la huella de
  su origen y la versión de la receta.
- La bajada de la música usa los tramos con voz de la transcripción, no el volumen: con viento, el volumen engaña. Sin transcripción se
  avisa con `TRANSCRIPT_MISSING` y la música no baja.
- `mcc.workspace.api` abre hoy solo la carpeta común de voces; se amplía a `music`. La sincroniza `--common` (E06).
- Assumption: la historia va después de la 9, aunque su número sea menor: para mezclar música tiene que existir antes el render. Nada de la
  historia 9 necesita la voz ni los pulsos.
- Assumption: `mcc media transcribe`, `mcc media beats` y `mcc music add` son órdenes nuevas; el contrato solo nombraba `media analyze`. El
  arquitecto las confirma.
- Assumption: `transcript.json` se guarda en el Mac aunque no haya permiso, porque la mezcla lo necesita. Lo que se niega es enseñar su
  texto.
- Códigos nuevos: `TRANSCRIBER_UNAVAILABLE` (7) y `TRACK_NOT_FOUND` (4). Otra pista con el mismo nombre usa `ALREADY_EXISTS` (5).
- Ficheros que crea: `schemas/{transcript,beats,music-licenses}.schema.json`, el script que instala el modelo y los casos de uso en
  `src/mcc/editing/`. Cambia `src/mcc/media/`, `src/mcc/workspace/`, `pyproject.toml`, `uv.lock`, `scripts/bootstrap.sh`,
  `schemas/error-codes.json`, el cableado de `cli` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
