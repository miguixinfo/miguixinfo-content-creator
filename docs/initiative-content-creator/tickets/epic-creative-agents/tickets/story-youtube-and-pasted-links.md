---
id: 3
type: story
title: "Las tendencias de YouTube y los enlaces de Miguel también cuentan"
parent: epic-creative-agents
covers: ["E08-REQ-03", "E08-REQ-06"]
okrs: ["OKR-3"]
invariants: ["INV-9", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2, "4.3"]
refined: true
hitl: false
risk: low
---

# Las tendencias de YouTube y los enlaces de Miguel también cuentan

## Description

Los formatos que funcionan se ven antes en los vídeos que en las noticias. Esta historia añade tres caminos a las señales de la
historia 2.

- **YouTube y Google Trends.** Se suman a `mcc trends collect` como dos fuentes más.
- **Un enlace de Miguel.** Miguel ve algo en TikTok o Instagram y pega el enlace en el chat. `mcc trends add` lo guarda como señal, sin
  entrar en la red social: sus condiciones no permiten consultarla de forma automática.
- **Un hallazgo del agente.** El subagente que busca en la web entrega sus enlaces en un archivo y la misma orden los guarda.

Lo que YouTube permite guardar caduca a los 30 días. Pasado ese plazo queda el enlace, y el título y las cifras se borran.

## Requirements

- **E08-REQ-03 — Señales:** CUANDO se buscan tendencias, `mcc` debe guardar cada señal con su enlace, fuente y fecha.
- **E08-REQ-03.7 — YouTube:** CUANDO se consulta YouTube, `mcc` debe guardar de cada vídeo el enlace, el título, las visualizaciones y la
  fecha de publicación.
- **E08-REQ-03.8 — Tope de YouTube:** SI una consulta pasa del tope diario de llamadas a YouTube, ENTONCES `mcc` debe tratar la fuente
  como caída sin llamar.
- **E08-REQ-03.9 — Borrado a los 30 días:** CUANDO una señal de YouTube cumple 30 días, la siguiente orden `trends` que escribe en el
  proyecto debe borrar su título y sus cifras y conservar enlace, fuente y fecha.
- **E08-REQ-03.10 — Google Trends:** CUANDO se consulta Google Trends, `mcc` debe guardar los temas en alza de la región con el enlace y la
  fecha del RSS.
- **E08-REQ-03.11 — Clave ausente:** SI no hay credencial de YouTube, ENTONCES `mcc` debe usar las demás fuentes y nombrar la credencial que
  falta.
- **E08-REQ-06 — Fuentes sin API permitida:** DONDE una red no permite la consulta automática, `mcc` debe aceptar como
  señal un enlace aportado por Miguel.
- **E08-REQ-06.1 — Sin consultar:** CUANDO se añade un enlace, `mcc` no debe hacer ninguna petición.
- **E08-REQ-06.2 — Enlace de Miguel:** SI el enlace es de TikTok o de Instagram y falta la referencia al mensaje de Miguel, ENTONCES `mcc`
  debe rechazarlo.
- **E08-REQ-06.3 — Enlace limpio:** CUANDO guarda un enlace, `mcc` debe quitar los parámetros de seguimiento y la parte tras `#`.
- **E08-REQ-06.4 — Archivo de señales:** SI una entrada del archivo de señales no es válida, ENTONCES `mcc` debe rechazar el archivo entero
  y listar cada fallo.
- **E08-REQ-06.5 — Repetir:** CUANDO se añade un enlace que ya es una señal vigente, `mcc` debe responder `data.changed: false`.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-9.5 — Quién lo aportó:** `mcc` debe guardar en cada señal añadida si la aportó Miguel o el agente.
- **INV-2.9 — Clave fuera de la vista:** `mcc` nunca debe escribir la clave de YouTube en una dirección, un registro, un error o el
  almacén.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-9` — Datos con fuente y fecha
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el esquema de la señal, la caché del día, las fuentes caídas y la pausa de la historia 2.
- Reglas de seguridad: ningún texto de la web viaja en la línea de órdenes; entra en un archivo. La clave va en una cabecera, y en modo
  proxy no va.
- Fuera de alcance: consultar TikTok o Instagram, descargar vídeos o miniaturas, leer comentarios y las estadísticas del canal propio.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-03, 03.7 | Servidor falso con dos vídeos | Dos señales con sus cuatro campos | Test de contrato de la fuente |
| E08-REQ-03.8 | Una consulta más que el tope | `missing` nombra `youtube` y el tope; 0 peticiones nuevas | Test que cuenta peticiones |
| E08-REQ-03.9 | Señales de 29 y 30 días; una idea cita la segunda | La primera, igual; la segunda, sin título ni cifras, y se sigue encontrando por `signal_id` | Test con reloj fijo |
| E08-REQ-03.10 | RSS de ejemplo con tres temas | Tres señales de la región pedida | Test de adaptador |
| E08-REQ-03.11 | Sin `MCC_SECRET_YOUTUBE_DATA`, en modo llavero | Código 0; `missing` nombra `YOUTUBE_DATA` | Test de CLI |
| E08-REQ-06, 06.1 | Enlace de TikTok con `--source`, con la red cortada | Señal con fecha y origen; 0 peticiones | Test que cuenta peticiones |
| E08-REQ-06.2 | `www.instagram.com`, `vm.tiktok.com` y `INSTAGRAM.COM.`, sin `--source`; otro sitio sin él | Código 2 en los tres; el último entra como del agente | Test por caso |
| E08-REQ-06.3 | `?utm_source=x&igsh=y#z` | Enlace sin ellos | Test de dominio |
| E08-REQ-06.4 | Tres señales: una sin fecha, una fechada mañana y una buena | Código 3, dos fallos con su posición; nada guardado | Test de CLI |
| E08-REQ-06.5 | El mismo enlace dos veces | `changed: false` | Test de CLI |
| INV-9, INV-9.5 | Una señal de cada | `added_by: owner` y `added_by: agent` | Test de CLI |
| INV-2.9 | Error 403 que repite la clave en su texto | La clave no está en stdout, stderr ni el almacén | Test que busca el valor |
| INV-13 | Añadir en el proyecto A | El proyecto B conserva sus huellas | Test que compara huellas |
| INV-11 | `trends add` y las dos fuentes nuevas | Sobre válido y código de salida | Test de CLI común |

Verify: Un enlace pegado por Miguel queda como señal con su fecha y su origen, sin consultar la red social.

## References

- parent — docs/initiative-content-creator/tickets/epic-creative-agents/epic-creative-agents.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#tendencias-e08
- research — docs/research/C-storage-publish-trends.md, sección 4 (condiciones de YouTube, TikTok e Instagram)
- decisions — docs/decisions.md, entrada SP-10 (historia 1) e «Historia 4.3, pasos 3 y 4» (credenciales)

## Notes

- Risk: bajo, porque son fuentes adicionales: si faltan, el resto sigue.
- Tamaño: unas 700 líneas con tests, en una PR.
- Órdenes: `mcc trends add --project <p> (--url <u> [--observed-at <fecha>] [--title <texto>] | --file <señales.json>) [--source <mensaje>]
  [--actor] [--dry-run]`. Con `--source`, la señal es de Miguel; sin él, del agente. Sin fecha se toma la de ahora, porque es
  cuándo se vio el enlace.
- `schemas/signals-input.schema.json` es el archivo de señales: de 1 a 50 entradas con `url`, `title`, `observed_at` y `query`. Es también la
  salida del subagente `trend-scout` (historia 5).
- La credencial se llama `YOUTUBE_DATA`, y es distinta de la del canal: solo lee datos públicos. No cuesta dinero, así que no pasa por la
  puerta de gasto; el proyecto de Google no tiene facturación.
- El tope diario de YouTube es el que decida la historia 1, con margen para que la publicación de la historia 5.9 no se quede sin cuota
  si comparte proyecto de Google. Se cuenta con `queries[]` del día.
- Si la historia 1 concluye que YouTube no entra, se entregan Google Trends y los enlaces, y 03.7, 03.8, 03.9 y 03.11 se retiran por
  replanificación, no en silencio.
- Assumption: sin consultar la red, el título de un enlace pegado es el que escriba Miguel, o ninguno. `mcc` no exige título.
- Assumption: `_versions/` de E06 guardaría copia de lo que se borra a los 30 días. El arquitecto decide si `trends/` queda fuera.
- Verificado en CI: todo, con servidor falso. Verificado a mano: una consulta real a YouTube, anotada en la PR sin la clave.
- Códigos nuevos: `SIGNAL_INVALID` (3, con `details.errors[]`). Se reutilizan `CREDENTIAL_MISSING` como motivo en `missing[]`,
  `TREND_SOURCE_FAILED` y `USAGE_ERROR`. Evento: `signal.added`.
- Ficheros que crea: `schemas/signals-input.schema.json`. Cambia `src/mcc/trends/`, `schemas/error-codes.json`, el cableado de `cli` y
  contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
