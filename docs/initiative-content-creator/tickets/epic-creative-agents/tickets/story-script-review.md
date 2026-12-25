---
id: 6
type: story
title: "Otro agente revisa cada guion antes de producirlo"
parent: epic-creative-agents
covers: ["E08-REQ-09", "E08-REQ-10", "E08-REQ-11"]
okrs: ["OKR-3"]
invariants: ["INV-9", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [4, 5, "4.4"]
refined: true
hitl: false
risk: medium
---

# Otro agente revisa cada guion antes de producirlo

## Description

Un dato falso en un vídeo de divulgación hace más daño que un día sin publicar. Hoy el guion lo comprueba quien lo escribe. Esta
historia pone una revisión entre el guion y la voz, que es lo primero que cuesta dinero.

- **Contrastar.** `fact-checker` busca dos fuentes para cada dato, una de ellas oficial o un cálculo.
- **Juzgar.** `quality-reviewer` lee el guion, los datos y los temas excluidos, y escribe su veredicto con motivos.
- **Registrar.** `mcc script review` comprueba ese veredicto, lo une a la huella exacta del guion y decide si vale. Cambiar una coma obliga
  a revisar de nuevo, igual que con la hoja de fotogramas.

Sin una revisión superada, el guion no pasa a producción y no se puede pagar su voz.

## Requirements

- **E08-REQ-09 — Doble fuente:** SI un dato del guion no tiene dos fuentes, una oficial o calculada, ENTONCES la
  revisión debe rechazar el guion.
- **E08-REQ-09.1 — Fuentes distintas:** SI las dos fuentes de un dato son del mismo sitio, ENTONCES `mcc` debe contarlas como una.
- **E08-REQ-09.2 — Cálculo explicado:** SI una fuente calculada no dice el método y de qué fuente parte, ENTONCES `mcc` no debe contarla.
- **E08-REQ-09.3 — Todo el guion:** SI la revisión no dice, párrafo a párrafo, qué datos contiene o que no contiene ninguno, ENTONCES `mcc`
  debe rechazar el archivo.
- **E08-REQ-09.4 — Cifra sin declarar:** SI un párrafo declarado sin datos lleva una cifra escrita con letras, ENTONCES `mcc` debe avisar con
  el número del párrafo.
- **E08-REQ-09.5 — Datos al vídeo:** CUANDO una revisión se supera, `mcc` debe guardar en `facts[]` cada dato con sus fuentes y con quién lo
  contrastó.
- **E08-REQ-10 — Revisión separada:** CUANDO se termina un guion, debe revisarlo un subagente distinto del que lo
  escribió.
- **E08-REQ-10.1 — Mismo autor:** SI autor y revisor declarados son el mismo, ENTONCES `mcc` debe rechazar la revisión.
- **E08-REQ-10.2 — Guion exacto:** SI la revisión lleva una huella distinta de la del guion actual, ENTONCES `mcc` debe rechazarla.
- **E08-REQ-10.3 — Paso a producción:** SI el guion actual no tiene una revisión superada, ENTONCES `mcc` debe rechazar el paso de `script` a
  `production`.
- **E08-REQ-10.4 — Antes de pagar:** SI el guion actual no tiene una revisión superada, ENTONCES `mcc voice take --execute` debe salir antes de
  reservar créditos.
- **E08-REQ-10.5 — Veredicto calculado:** CUANDO el revisor aprueba y una regla se incumple, `mcc` debe guardar la revisión como rechazada con
  la regla.
- **E08-REQ-10.6 — Tope de rondas:** SI un guion acumula tres revisiones rechazadas, ENTONCES `mcc` debe rechazar otra hasta que conste un
  mensaje de Miguel.
- **E08-REQ-11 — Temas excluidos:** SI una idea trata un tema excluido por el proyecto, ENTONCES la revisión debe
  rechazarla.
- **E08-REQ-11.1 — Tema a tema:** SI la revisión no se pronuncia sobre cada tema excluido, ENTONCES `mcc` debe rechazar el archivo.
- **E08-REQ-11.2 — Palabra exacta:** SI el título, el motivo o el guion contienen un tema excluido, sin mirar mayúsculas ni acentos, ENTONCES
  `mcc` debe rechazar el guion aunque el revisor lo apruebe.
- **E08-REQ-11.3 — Lista que cambia:** SI se añade un tema excluido después de la revisión, ENTONCES `mcc` debe pedir una revisión nueva.
- **E08-REQ-11.4 — Cambiar la lista:** CUANDO se añade o se quita un tema con `mcc project exclude-topic`, `mcc` debe guardarlo con el origen de
  la decisión.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-11.13 — Rastro:** CUANDO registra una revisión, `mcc` debe anotar un evento con autor, revisor, ronda y resultado.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-9` — Datos con fuente y fecha
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: `mcc script validate`, `mcc video add-fact` y la revisión de fotogramas y de la voz. Esta va antes y no las sustituye.
- Must not change: los vídeos importados del sistema antiguo (`legacy.source`) no piden esta revisión, y el material real tampoco.
- Must not change: la aprobación de Miguel o su encargo permanente. Un guion revisado no es un vídeo aprobado.
- Reglas de seguridad: `mcc` no abre los enlaces de la revisión. Lo que diga una web es dato: ni aprueba, ni cambia la lista de temas.
- Fuera de alcance: puntuar si el guion engancha, revisar el texto de la publicación y corregir el guion, que es de `scriptwriter`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-09 | Dato con una fuente; con dos no oficiales; con una oficial y otra; con una fuente y un cálculo | Rechazado; rechazado; pasa; pasa | Test de dominio con tabla |
| E08-REQ-09.1 | `www.ejemplo.org/a` y `ejemplo.org/b` | Rechazado | Test por caso |
| E08-REQ-09.2 | Cálculo sin método y sin fuente de partida | No cuenta | Test por caso |
| E08-REQ-09.3 | Revisión de cuatro párrafos para un guion de cinco | Código 3 con el párrafo que falta; nada escrito | Test de CLI |
| E08-REQ-09.4 | «Está a tres millones de kilómetros» sin datos; «es una luna» sin datos | Aviso con el párrafo; sin aviso | Test con tabla de palabras |
| E08-REQ-09.5 | Revisión superada, dos veces | Datos en `facts[]` con `checked_by: fact-checker`; la segunda, sin duplicar | Test de integración |
| E08-REQ-10, 10.1 | Autor y revisor `scriptwriter` | Código 3 | Test de CLI |
| E08-REQ-10.2 | Un espacio añadido al guion tras escribir la revisión | Código 5 | Test de CLI |
| E08-REQ-10.3 | Sin revisión, rechazada, superada, y superada con el guion cambiado | Solo pasa la tercera; las demás, `EVIDENCE_MISSING` con `reviewed_script` | Test por caso |
| E08-REQ-10.4 | `voice take --execute` sin revisión, con presupuesto | Código 3; el libro de gasto, igual; 0 peticiones | Test con servidor falso |
| E08-REQ-10.5 | Veredicto «aprobado» con un dato de una fuente | Guardada como rechazada, con la regla | Test de CLI |
| E08-REQ-10.6 | Cuarta revisión tras tres rechazos; con `--source` | Código 5; se admite y empieza otra cuenta | Test de CLI |
| E08-REQ-11, 11.1 | Tema tratado según el revisor; tema sin pronunciarse | Rechazado con el tema; código 3 | Test por caso |
| E08-REQ-11.2 | Tema «política» y guion con «POLITICA»; con «políticamente» | Rechazado; no salta la regla | Test por caso |
| E08-REQ-11.3 | Tema nuevo tras una revisión superada | `EVIDENCE_MISSING` hasta revisar | Test de integración |
| E08-REQ-11.4 | Añadir, repetir y quitar un tema; sin `--source` | Cambia; `changed: false`; cambia; código 2 | Test de CLI |
| INV-9 | Fuente sin fecha y con fecha de mañana | Código 3 con el campo | Test por caso |
| INV-11.13 | Una rechazada y una superada | Dos eventos con ronda 1 y 2, sin texto del guion | Test de integración |
| INV-13 | Revisar en el proyecto A | El proyecto B conserva sus huellas | Test que compara huellas |
| Sin cambios | Vídeo importado y viaje | Avanzan como antes | Tests existentes |
| INV-11 | `script review` y `project exclude-topic` | Sobre válido y código de salida | Test de CLI común |

Verify: Un guion con un dato de una sola fuente y otro con un tema excluido se rechazan con el motivo.

## References

- parent — docs/initiative-content-creator/tickets/epic-creative-agents/epic-creative-agents.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#fronteras-con-la-ia-y-lo-probabilístico (comprobaciones y topes de bucle) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#subagentes
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados (`script` → `production`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#vídeo-generado-e04 (`script.json`, `voice take`) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`facts[]`, `excluded_topics[]`)
- decisions — docs/decisions.md, historias 4.4, 4.7 (nota ligada a una huella) y 4.9 (vídeos importados)

## Notes

- Risk: medio, porque se pone delante de cada vídeo de la rutina: si fuera demasiado estricta, un día se queda sin vídeo. Lo cubre la
  reserva aprobada, y la PR incluye el guion publicado más reciente, copiado sin sus textos, pasado por las reglas.
- Tamaño: unas 1.000 líneas con tests, en dos PR. Orden de construcción:
  1. Esquema, reglas, `mcc script review`, `facts[]` y `exclude-topic`.
  2. La condición de `production`, la de `voice take` y las skills `mcc-fact-check` y `mcc-quality-review` puestas al día.
- Orden: `mcc script review <video_id> --project <p> --file <revisión.json> [--source <mensaje>] [--actor] [--dry-run]`. Una revisión rechazada
  es un resultado: se guarda y la orden sale con 0 y `data.passed: false`. Un archivo que no vale sale con código 3 y no guarda nada.
- El archivo de entrada (`schemas/script-review-input.schema.json`) lleva `script_sha256`, `written_by`, `reviewed_by`, `verdict`, `reasons[]`,
  `paragraphs[]` (`index`, `claims[]` con `claim`, `sources[]` y `checked_by`) y `topics[]` (`topic`, `treated`, `reason`). Una fuente es
  `official` u `other`, con `url` y `date`, o `calculated`, con `method` y `based_on`.
- La sesión principal junta el JSON de `fact-checker` y el de `quality-reviewer` en ese archivo. No lo rellena quien escribió el guion.
- Lo guardado va en `videos/<v>/qa/script-review.json`, con `round`, `passed`, `failures[]` y la huella de la lista de temas. Las anteriores
  quedan en el historial de eventos, sin el texto.
- `excluded_topics[]` se compara palabra a palabra, no por fragmentos. Si la palabra es inocente en un guion, se reescribe la frase o Miguel
  cambia la lista; `mcc` no admite excepciones.
- Una sesión puede mentir sobre quién revisó: `mcc` guarda lo declarado y no puede comprobarlo. Es la misma salvedad que `--reviewed-by` en la
  historia 4.7. La barrera real es el veredicto calculado.
- **Verificado en CI, sin modelo:** todas las reglas. **Necesita un modelo:** que `fact-checker` encuentre buenas fuentes y que
  `quality-reviewer` vea lo que no es literal. Se prueba a mano en la PR, sin créditos, con un guion con dos errores puestos a propósito.
- Assumption: «oficial» lo declara `fact-checker`; `mcc` no tiene una lista de sitios oficiales. La skill da el criterio: agencia, organismo,
  universidad, revista científica o el fabricante del que se habla.
- Assumption: los guiones importados quedan exentos porque ya se publicaron o los decide Miguel. El arquitecto lo confirma.
- Assumption: la revisión rige para todo vídeo generado, también con encargo permanente.
- Dato: en la nube, abrir la web de una fuente depende de los sitios que Miguel permita (historia 1). Una fuente que no se pudo abrir no
  cuenta.
- Códigos nuevos: `SCRIPT_REVIEW_INVALID` (3, con `details.errors[]`), `SCRIPT_CHANGED` (5) y `REVIEW_LIMIT_REACHED` (5). `details.evidence`
  gana `reviewed_script`, que también usa `voice take` con `EVIDENCE_MISSING` (3). Aviso: `CLAIM_SUSPECTED`. Eventos: `script.reviewed` y
  `project.excluded_topic_changed`.
- Ficheros que crea: `schemas/script-review-input.schema.json` y `schemas/script-review.schema.json`. Cambia `src/mcc/voice/`,
  `src/mcc/workspace/`, `schemas/error-codes.json`, el cableado de `cli`, dos skills y contracts-outline.md. `script` vive hoy en `mcc.voice`;
  la revisión va a su lado.
- Definición de hecho: `make check` y `gate` en verde.
