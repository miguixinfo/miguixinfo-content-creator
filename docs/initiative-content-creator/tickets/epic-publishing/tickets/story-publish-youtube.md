---
id: 9
type: story
title: "Un vídeo se publica en YouTube con privacidad explícita"
parent: epic-publishing
covers: ["E05-REQ-05"]
okrs: ["OKR-2"]
invariants: ["INV-2", "INV-6", "INV-7", "INV-10", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2, 4]
refined: true
hitl: true
risk: medium
---

# Un vídeo se publica en YouTube con privacidad explícita

## Description

Una segunda red demuestra que publicar no depende de Instagram. El flujo es el mismo: subir, que aquí significa dejar el
vídeo en privado, y después hacerlo público con una sola orden.

- **Privacidad siempre escrita.** Si se omite, YouTube puede publicar en abierto. `mcc` rechaza la publicación antes de
  subir.
- **Etiqueta de IA.** Un vídeo generado solo sale si la declaración queda guardada en YouTube.
- **Sin tocar el núcleo.** Es otro adaptador del puerto `Publisher`; la cola no cambia.

Miguel hace una parte: autoriza su canal y mira en YouTube Studio el vídeo privado del ensayo. Nada se hace público en
esta historia.

## Requirements

- **E05-REQ-05 — Validación previa:** SI una publicación incumple los límites de la red o no indica privacidad en
  YouTube, ENTONCES `mcc` debe rechazarla antes de subir el vídeo.
- **E05-REQ-05.8 — Privacidad explícita:** SI una publicación de YouTube no lleva `privacy`, ENTONCES `mcc` debe
  rechazarla con código 3 antes de subir nada.
- **E05-REQ-05.9 — Título y descripción:** SI el título o la descripción incumplen los límites de YouTube, ENTONCES
  `mcc` debe rechazar la publicación y nombrar el límite.
- **E05-REQ-05.10 — Subir en privado:** CUANDO prepara un envío a YouTube, `mcc` debe subir el vídeo como `private`, sea
  cual sea la privacidad pedida.
- **E05-REQ-05.11 — Hacer público:** CUANDO da la orden de publicar, `mcc` debe cambiar la privacidad a la pedida con
  una única petición.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-2.5 — Permiso de Google:** `mcc` debe obtener el permiso del canal por el nombre de su credencial, sin escribir
  en el almacén ninguna clave, ni siquiera temporal.
- **INV-7 — Una sola vez:** `mcc` nunca debe enviar de nuevo una publicación ya enviada mientras no conste que la red no
  la publicó.
- **INV-7.10 — Subida sin respuesta:** SI se pierde la respuesta al final de la subida, ENTONCES `mcc` debe consultar
  esa misma subida antes de empezar otra.
- **INV-7.11 — Orden sin respuesta:** SI se pierde la respuesta al hacer público el vídeo, ENTONCES `mcc` debe dejar la
  publicación en `publishing` con `outcome: unknown`.
- **INV-10 — Etiqueta de IA:** SI un vídeo generado va a publicarse sin la etiqueta de contenido de IA de la red,
  ENTONCES `mcc` debe rechazar el envío.
- **INV-10.2 — Etiqueta comprobada:** CUANDO termina la subida de un vídeo generado, `mcc` debe leer la declaración de
  IA en YouTube y no hacerlo público si no consta.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-6` — Publicar con autorización
- `INV-7` — Una sola vez
- `INV-10` — Etiqueta de IA
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el puerto `Publisher`, la cola y el adaptador de Instagram. Sus tests pasan sin cambios.
- Must not change: `publishing.enabled`. El canal queda apagado; encenderlo es la orden de la historia 10, con el sí de
  Miguel.
- Fuera de alcance: estadísticas de YouTube, miniaturas, subtítulos, listas y pedir más cuota.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-05, 05.8 | Sin `privacy`; con `public`, `unlisted` y `private` | Código 3 y 0 peticiones; aceptadas | Test de CLI |
| E05-REQ-05.9 | Título vacío y de 101 caracteres; descripción demasiado larga | Código 3 y el límite | Test de reglas |
| E05-REQ-05.10 | Privacidad `public` | La subida lleva `private` | Test con servidor falso |
| E05-REQ-05.11 | Cuenta de prueba activa en un almacén de test | Una petición, con la privacidad pedida | Test con servidor falso |
| INV-2, INV-2.5 | Clave de prueba | No aparece en salida, registros ni almacén | Test que busca la cadena |
| INV-6 | Canal sin autorización | Código 6; 0 peticiones | Test de CLI |
| INV-7, INV-7.10 | Corte al final de la subida | Un solo vídeo en el servidor falso | Test con servidor falso |
| INV-7.11 | Corte en la orden de publicar | `unknown`, código 9; otro `tick` no la repite | Test con servidor falso |
| INV-10, INV-10.2 | YouTube no devuelve la declaración | Sigue en privado; `failed` con el motivo | Test con servidor falso |
| INV-11, INV-13 | Los mismos tests de contrato que Instagram | Pasan con los dos adaptadores | Test de contrato del puerto |

Verify: En ensayo, una publicación sin privacidad se rechaza; con ella, el vídeo queda subido en privado en el canal.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-14--publicar-en-dos-fases-y-sin-reintentar-la-segunda-adopted (AD-14) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#publicación-y-medición-e05 (columna de YouTube)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (`privacy`, `ai_label` y puerto)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-5) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana
- research — docs/research/C-storage-publish-trends.md, sección 3, «YouTube»

## Notes

- El resultado de SP-2 y SP-3 (historia 2) manda sobre esta historia. Si la API no permite declarar el contenido de IA,
  los vídeos generados no se publican en YouTube (INV-10) y solo quedan los de material real.
- Pasos con persona: (1) Miguel autoriza el canal; (2) con su sí, un ensayo real con `mcc publish preflight --upload
  --execute`; (3) Miguel comprueba en YouTube Studio que el vídeo está en privado y con la declaración de IA.
- Assumption: si no hay canal (OQ-5), la PR se integra probada con el servidor falso y la historia queda abierta hasta
  el ensayo real. No detiene el relevo de Instagram.
- Assumption: hacer público de verdad se prueba solo con el servidor falso. SP-2 ya lo habrá hecho una vez con Miguel.
- Assumption: con `privacy: private`, la orden de publicar confirma el estado sin abrirlo.
- Assumption: los límites son 100 caracteres de título y 5.000 bytes de descripción; se comprueban en la documentación
  vigente antes de fijarlos.
- El vídeo del ensayo se queda en privado en el canal. Borrarlo es decisión de Miguel.
- Publicar en YouTube un archivo que ya salió en Instagram pide la confirmación de archivo repetido (historia 3).
- Ficheros que crea: el adaptador de YouTube en `src/mcc/publishing/`, sus reglas y sus tests.
- Definición de hecho: `make check` y `gate` en verde.
