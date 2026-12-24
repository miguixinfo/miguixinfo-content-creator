---
id: 3
type: story
title: "Una publicación se prepara y se programa solo si cumple las reglas"
parent: epic-publishing
covers: ["E05-REQ-05", "E05-REQ-06"]
okrs: ["OKR-2"]
invariants: ["INV-6", "INV-10", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: ["2.7", "4.8"]
refined: true
hitl: false
risk: high
---

# Una publicación se prepara y se programa solo si cumple las reglas

## Description

Una publicación es un vídeo aprobado con su texto, sus opciones y una hora, para una cuenta. Esta historia crea el
módulo `mcc.publishing` y todo lo que ocurre antes de contactar con la red.

- **Redactar.** `mcc publish draft` guarda el texto y las opciones en `publications/<account_id>.json`.
- **Programar.** `mcc publish schedule` fija la hora solo si el vídeo está aprobado y cumple los límites de la red. `mcc
  publish unschedule` la retira.
- **Comprobar.** `mcc publish preflight` enseña todo lo que impediría enviar, sin escribir y sin red.

También nace la respuesta única a «¿puede salir este vídeo por esta cuenta?», que la cola preguntará antes de enviar.
Tiene en cuenta las retiradas de permiso que un manifiesto pudo perder.

## Requirements

- **E05-REQ-05 — Validación previa:** SI una publicación incumple los límites de la red o no indica privacidad en
  YouTube, ENTONCES `mcc` debe rechazarla antes de subir el vídeo.
- **E05-REQ-05.1 — Archivo real:** CUANDO se valida una publicación, `mcc` debe medir el archivo del render y no fiarse
  de los datos declarados.
- **E05-REQ-05.2 — Todos los fallos:** SI hay varios incumplimientos, ENTONCES `mcc` debe listar cada uno con el límite
  y el valor medido.
- **E05-REQ-05.3 — Hora con desfase:** SI la hora no lleva desfase horario o ya ha pasado, ENTONCES `mcc` debe salir con
  código 3 sin programar.
- **E05-REQ-05.4 — Repetir:** CUANDO se repite la misma orden, `mcc` debe responder con `data.changed: false`.
- **E05-REQ-05.5 — Cambiar lo programado:** SI se redacta de nuevo una publicación programada, ENTONCES `mcc` debe pedir
  que se retire antes.
- **E05-REQ-05.6 — Hipótesis congelada:** CUANDO se programa una publicación, `mcc` debe guardar en ella una copia de
  `experiment`.
- **E05-REQ-05.7 — Mismo archivo en otra cuenta:** SI el archivo ya tiene una publicación en otra cuenta, ENTONCES `mcc`
  debe rechazar la programación salvo confirmación explícita con `--source`.
- **E05-REQ-06 — Aprobación ligada al render:** SI el render cambia después de su aprobación, ENTONCES `mcc` debe
  devolver el vídeo a `review`.
- **E05-REQ-06.1 — Programar lo aprobado:** SI el vídeo no está aprobado o su archivo no tiene la huella aprobada,
  ENTONCES `mcc` debe rechazar la programación con código 5.
- **E05-REQ-06.2 — Render nuevo tras programar:** SI la publicación guarda una huella distinta de la aprobada, ENTONCES
  `mcc publish preflight` debe señalarla como impedimento.
- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la publicación,
  ENTONCES `mcc` debe rechazar el envío.
- **INV-6.4 — Permiso de esa cuenta:** `mcc.workspace.api` debe dar por autorizado un vídeo en una cuenta solo con la
  aprobación de Miguel o con una autorización permanente vigente de esa misma cuenta.
- **INV-6.5 — Retirada perdida:** SI el historial de cualquier máquina tiene un `authorization.revoked` de esa cuenta
  igual de reciente o más que el permiso, ENTONCES `mcc.workspace.api` debe responder que no hay autorización, diga lo
  que diga `project.yaml`.
- **INV-6.6 — Historial ilegible:** SI un archivo del historial no se puede leer entero, ENTONCES `mcc.workspace.api`
  debe responder que no.
- **INV-7.1 — Archivo ya enviado:** SI otra publicación de la misma cuenta, en cualquier proyecto, tiene la misma huella
  y ha salido o pudo salir, ENTONCES `mcc` debe rechazar la programación.
- **INV-10 — Etiqueta de IA:** SI un vídeo generado va a publicarse sin la etiqueta de contenido de IA de la red,
  ENTONCES `mcc` debe rechazar el envío.
- **INV-10.1 — Etiqueta por defecto:** CUANDO se redacta la publicación de un vídeo generado, `mcc` debe guardar
  `ai_label: true` sin que se pida.
- **INV-13.4 — Solo su proyecto:** CUANDO se redacta o programa, `mcc` debe escribir solo en el proyecto indicado.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-10` — Etiqueta de IA
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la aprobación y la huella de la historia 2.7. `video_approval` sigue respondiendo lo mismo.
- Must not change: `publishing.enabled`. Esta historia no lo activa ni ofrece una orden para hacerlo (historia 10).
- Fuera de alcance: cualquier llamada a una red y `queue` (historia 4); caducidad y reserva (historia 5); importar la
  cola antigua (historia 7); reglas propias de YouTube (historia 9). Hasta entonces, una cuenta de YouTube se rechaza
  por red no admitida.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E05-REQ-05 | Vídeo de 95 s; de 2 s; horizontal; sin sonido; de más de 100 MB; con otro códec | Código 3 y el límite incumplido; sigue en `draft` | Test de reglas por caso |
| E05-REQ-05 | Texto vacío, de 2.201 caracteres y con 31 etiquetas | Código 3 y el límite | Test de reglas |
| E05-REQ-05.1 | `duration_s: 20` en el manifiesto y archivo de 95 s | Rechazo por duración | Test con vídeo sintético |
| E05-REQ-05.2 | Tres fallos a la vez | Tres entradas en `details.violations` | Test de CLI |
| E05-REQ-05.3 | Hora sin desfase y hora pasada | Código 3, sin cambios | Test de CLI |
| E05-REQ-05.4, 05.5 | Repetir; redactar otro texto sobre lo programado | `changed: false`; código 5 | Test de CLI |
| E05-REQ-05.6 | Cambiar `experiment` después de programar | La copia no cambia | Test de integración |
| E05-REQ-05.7 | El mismo archivo en dos cuentas, sin y con confirmación | Código 5; programado, con el origen guardado | Test de CLI |
| E05-REQ-06, 06.1 | Vídeo en `review`; un byte cambiado en el archivo | Código 5 en los dos casos | Test de CLI |
| E05-REQ-06.2 | Render final nuevo tras programar | El vídeo vuelve a `review` y `preflight` lo señala | Test de integración |
| INV-6, INV-6.4 | Autorización permanente de la cuenta A | A autorizada; B, no | Test de fachada |
| INV-6.5 | Permiso vigente en `project.yaml` y retirada posterior en el historial de otra máquina | No autorizado | Test de fachada |
| INV-6.6 | Última línea del historial cortada | No autorizado, con el archivo en el motivo | Test de fachada |
| INV-7.1 | Misma huella en `published`, `measured` y `publishing`, en este proyecto y en otro | Código 5 | Test por caso |
| INV-10, 10.1 | Vídeo generado sin decir nada, y con `ai_label: false` puesto a mano | `true`; rechazo | Test de CLI |
| INV-13.4 | Redactar en el proyecto A | El proyecto B conserva sus huellas | Test que compara huellas |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Programar un vídeo de 95 segundos para Instagram se rechaza y nombra el límite; sin etiqueta de IA, también.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (campos de `publications/<account_id>.json` y puerto `Publisher`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-9--dos-máquinas-de-estados-y-la-aprobación-va-ligada-a-una-huella (AD-9)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#máquinas-de-estados (publicación)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#publicación-y-medición-e05 (límites de Instagram, autorización y varias cuentas)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#regla-de-dependencias
- decisions — docs/decisions.md, historias 2.5, 2.7 y «Para E05»

## Notes

- Risk: alto, porque de aquí sale el permiso con el que la cola enviará. Comprobación adicional: la PR incluye la salida
  de `mcc publish preflight` con la autorización retirada solo en el historial.
- Si el diff pasa de unas 700 líneas, se entrega en este orden, con `main` siempre en verde: (a) la respuesta de permiso
  en la fachada de `workspace`, con la conciliación del historial; (b) `mcc.publishing` con su esquema, su máquina de
  estados y `draft`; (c) reglas de Instagram, `schedule`, `unschedule` y `preflight`.
- Assumption: la respuesta de permiso es una operación nueva de `mcc.workspace.api`. Recibe proyecto, vídeo y cuenta, y
  devuelve **todos** los impedimentos. `video_approval` y `publishing_approval` no bastan: la primera no mira la cuenta
  de destino y ninguna dice quién aprobó.
- Assumption: programar no exige que la cuenta esté activa ni el proyecto en marcha, porque pausar solo impide enviar.
  Esos impedimentos salen en `data.blocks` y los hace cumplir la cola.
- Assumption: una retirada también anula la aprobación por vídeo de Miguel anterior a ella. Miguel puede volver a
  aprobar.
- Assumption: la pausa puede perderse igual que una retirada. Si el último cambio de estado del historial es
  `project.paused` o `project.archived`, el proyecto cuenta como parado aunque `project.yaml` diga `active`.
- Assumption: `--at` recibe la hora con desfase, y la respuesta la enseña también en la zona de la cuenta.
- Assumption: códigos nuevos `PUBLICATION_INVALID` (3), `PUBLICATION_NOT_FOUND` (4), `ALREADY_PUBLISHED` y
  `DUPLICATE_CONTENT` (5). El arquitecto los confirma en contracts-outline.md.
- Assumption: las medidas salen del sondeo de `mcc.media`, que llega con E04. El peso máximo son 100.000.000 bytes, como
  hoy.
- El esquema nace completo, con `attempts[]`, `post_id` y `url`, para que las historias 4 y 7 no cambien su versión.
  Admite `caption: null` y una hora desconocida solo en publicaciones importadas ya enviadas.
- `mcc.publishing` ya tiene su sitio en los contratos de `import-linter`; quitarle los paréntesis es el único cambio que
  esta historia pide en `pyproject.toml`.
- Ficheros que crea: `src/mcc/publishing/` con la forma estándar, sus tests y `schemas/publication.schema.json`. Cambia
  la fachada de `src/mcc/workspace/` y `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
