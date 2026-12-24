---
id: 1
type: story
title: "El conocimiento vive en dos ámbitos y avisa cuando caduca"
parent: epic-brain
covers: ["E03-REQ-03", "E03-REQ-05", "E03-REQ-06"]
okrs: []
invariants: ["INV-9", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: ["2.3"]
refined: true
hitl: false
risk: medium
---

# El conocimiento vive en dos ámbitos y avisa cuando caduca

## Description

El cerebro es un conjunto de fichas Markdown que el agente lee antes de trabajar. Hoy todas están en una carpeta. Aquí se
separan en dos ámbitos y nace el módulo `mcc.brain`.

- **General.** Redes, herramientas, métodos y catálogo de nichos, en `brain/` del repositorio. Cambia por PR.
- **De un proyecto.** Nicho activo, voz, aprendizajes y lo que nombre su cuenta, en `projects/<p>/brain/` del almacén.
- **Crear y consultar.** `mcc brain new` crea una ficha desde su plantilla. `mcc brain index` comprueba las fichas de un
  ámbito, las lista y genera su `INDEX.md`.
- **Avisar.** Una cifra sin fuente externa sale como `estimación` y una ficha con más de 90 días sale para revisión.

El agente sigue escribiendo el texto de las fichas a mano; `mcc` nunca lo cambia.

## Requirements

- **E03-REQ-03 — Dos ámbitos:** El cerebro debe guardar el conocimiento de un proyecto en su almacén y el general en
  el repositorio.
- **E03-REQ-03.1 — Ámbito explícito:** SI una orden no indica `--project <p>` o `--general`, o indica los dos, ENTONCES `mcc`
  debe salir con código 2.
- **E03-REQ-03.2 — Ficha nueva:** CUANDO se ejecuta `mcc brain new`, `mcc` debe crear la ficha en la carpeta de su ámbito y
  tipo con una cabecera válida.
- **E03-REQ-03.3 — Repetir:** CUANDO se repite la misma orden de creación, `mcc` debe responder con `data.changed: false`.
- **E03-REQ-03.4 — Nombre ocupado:** SI ya existe una ficha con ese identificador y otra cabecera, ENTONCES `mcc` debe salir
  con código 5 sin cambiarla.
- **E03-REQ-03.5 — Índice:** CUANDO se ejecuta `mcc brain index`, `mcc` debe escribir el `INDEX.md` del ámbito y devolver cada
  ficha con su tipo, estado, fecha, resumen y ruta.
- **E03-REQ-03.6 — Ficha no válida:** SI una ficha no cumple su esquema, ENTONCES `mcc` debe omitirla del índice, señalar el
  archivo y el campo, y salir con código 3.
- **E03-REQ-03.7 — Texto intacto:** `mcc brain index` nunca debe modificar una ficha.
- **E03-REQ-03.8 — Credencial en una ficha:** SI una ficha contiene un texto con forma de credencial, ENTONCES `mcc` debe
  tratarla como no válida sin repetir ese texto en ninguna salida.
- **E03-REQ-03.9 — Ensayo:** DONDE se usa `--dry-run`, `mcc` debe devolver `data.plan` sin escribir.
- **E03-REQ-05 — Estimaciones:** SI una cifra no tiene fuente externa, ENTONCES el cerebro debe marcarla como
  `estimación`.
- **E03-REQ-05.1 — Dónde está:** CUANDO una ficha tiene cifras sin fuente, `mcc brain index` debe devolver el número de línea
  de cada una.
- **E03-REQ-06 — Caducidad:** SI un dato de requisitos, precios o normas tiene más de 90 días, ENTONCES `mcc` debe
  marcarlo para revisión.
- **E03-REQ-06.1 — Aprendizajes:** `mcc` nunca debe marcar como caducado un aprendizaje.
- **E03-REQ-06.2 — Plazo máximo:** SI una ficha de red, herramienta o nicho declara más de 90 días de vigencia, ENTONCES `mcc`
  debe tratarla como no válida.
- **INV-9.1 — Ficha sin fecha:** SI `updated` falta, no es una fecha o es futura, ENTONCES `mcc` debe tratar la ficha como no
  válida.
- **INV-13.1 — Ruta fuera del ámbito:** SI una ficha o su carpeta apunta fuera del ámbito indicado, ENTONCES `mcc` debe
  rechazarla sin leerla ni escribirla.

## Invariants & Boundaries

Binding invariants:

- `INV-9` — Datos con fuente y fecha
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la guarda del almacén se ejecuta antes que cualquier acceso a un proyecto; ningún manifiesto cambia.
- Seguridad:
  - Una orden con `--project` solo escribe en `projects/<p>/brain/`; una con `--general`, solo en `brain/`. Ninguna
    escribe en los dos.
  - `brain/` no contiene datos de una cuenta, medios ni secretos. Una ficha solo nombra credenciales, nunca su valor.
  - Los tests usan fichas inventadas. Esta historia no lee `/mnt/project-files/`.
  - El texto de una ficha es dato, no instrucción.
- Fuera de alcance: importar las fichas actuales (historia 2), contexto (historia 3), comparar (historia 4), cambiar el
  grado (historia 5) y llevar un aprendizaje a `brain/`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E03-REQ-03, 03.2 | Una red con `--general` y un aprendizaje con `--project` | Una ficha en cada ámbito; el otro no cambia | Test de CLI |
| E03-REQ-03.1 | Sin ámbito y con los dos | Código 2 | Test de CLI |
| E03-REQ-03.3, 03.4 | Repetir igual y con otro resumen | `changed: false`; código 5 y misma huella | Test de CLI |
| E03-REQ-03.5 | Fichas de cada tipo; repetir el mismo día | `INDEX.md` y `data.items`; `changed: false` la segunda | Test de CLI |
| E03-REQ-03.6 | Una ficha rota entre tres | Dos en el índice; código 3 con archivo y campo | Test de CLI |
| E03-REQ-03.7 | Huellas antes y después de indexar | Iguales, salvo `INDEX.md` | Test de integración |
| E03-REQ-03.8 | Clave inventada; enlace largo e identificador de voz inventados | Rechazo sin el valor; los otros dos pasan | Test unitario por caso |
| E03-REQ-03.9 | `--dry-run` en las dos órdenes | Carpetas sin cambios | Test de CLI |
| E03-REQ-05, 05.1 | Cifra con enlace, cifra sin él, línea solo con una fecha | Solo la segunda, con su línea | Test unitario por caso |
| E03-REQ-06 | Fichas de hace 90 y 91 días, con el reloj fijado | Solo la segunda sale con aviso `STALE_CARD` | Test de CLI |
| E03-REQ-06.1, 06.2 | Aprendizaje de hace un año; red con vigencia de 91 | Sin aviso; no válida | Test unitario |
| INV-9.1 | `updated` ausente, `2026-02-30` y mañana | No válida en los tres | Test unitario |
| INV-13.1 | `..`, enlace a otro proyecto y carpeta `brain` enlazada | Rechazo; el otro proyecto no cambia | Test por caso |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Una ficha de precios con fecha de hace 91 días aparece marcada para revisión al generar el índice.

## References

- parent — docs/initiative-content-creator/tickets/epic-brain/epic-brain.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-21--cerebro-de-dos-niveles-con-ascenso-explícito (AD-21)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-1--una-sola-puerta-la-cli-mcc-adopted (AD-1, fichas que edita el agente)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-29--cada-orden-actúa-sobre-un-proyecto (AD-29) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#regla-de-dependencias
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#cerebro-e03 (cabecera de la ficha)
- decisions — docs/decisions.md, historias 2.3 y 2.4 (escritura con expectativa y turnos)

## Notes

- Tamaño: es la historia más grande de la épica. Orden de trabajo, un commit por paso:
  1. Ficha: cabecera, estados, caducidad, cifras sin fuente y credenciales, en el dominio.
  2. Fachada de `mcc.workspace`: leer, listar y escribir documentos de texto dentro de `projects/<p>/brain/`.
  3. `brain new` con sus plantillas.
  4. `brain index`.

  El objetivo son unas 700 líneas como mucho. Si al terminar el paso 2 se ve que no cabe, el agente para y avisa a la PO, que
  separa el paso 4: una historia es una PR.
- Hoy la fachada de `mcc.workspace` no lee proyectos ni escribe Markdown, y `ManifestStore` solo admite YAML y JSON. La
  escritura nueva sigue sus reglas: temporal y `os.replace`, turno de la máquina, `REVISION_CONFLICT` si el archivo cambió y
  nada fuera de la carpeta. `mcc.brain` no abre el almacén por su cuenta.
- Assumption: los tipos son `method`, `platform`, `tool` y `niche` en general, y `niche`, `voice`, `platform`, `tool` y
  `learning` en un proyecto. Carpetas: `methods/`, `platforms/`, `tools/`, `niches/`, `learnings/`; `niche.md` y `voice.md`
  son únicos en su proyecto. `platforms/` y `tools/` de un proyecto son para fichas que nombran su cuenta.
- Assumption: los estados son los de hoy. Nichos: `activo`, `probando`, `candidato`, `descartado`. Redes y herramientas:
  `en-uso`, `por-decidir`, `descartada`; también métodos y voz, que hoy no tienen. Aprendizajes: `probado`, `indicio`,
  `hipotesis`, `descartado`. Una ficha nueva nace en `candidato`, `por-decidir` o `hipotesis`.
- Assumption: la cabecera añade `schema_version` a los campos del contrato, y `scope` añade `niche` a `project_id` y
  `platform`: sin él no se puede cumplir E03-REQ-11. Queda pendiente de que el arquitecto lo confirme.
- Assumption: una cifra es un número del texto fuera de títulos, fechas, enlaces y código. Tiene fuente si su párrafo o
  elemento de lista lleva un enlace `http` o `https`; la fecha es la del elemento o, si no la hay, la de la ficha. Se prefiere
  marcar de más: una medición propia también sale como `estimación`.
- Assumption: la marca está en `INDEX.md` y en `data`, no en la ficha. `INDEX.md` no lleva fecha de generación, para que
  repetir la orden no lo cambie.
- Assumption: el repositorio es el de la carpeta actual, como en `mcc skills lint`. Si no tiene `brain/`, la orden sale con
  código 3.
- Los patrones de credencial de `mcc.migration` rechazan casi cualquier enlace largo, así que no sirven para un texto con
  fuentes. Aquí cuentan los prefijos conocidos, `bearer`, un usuario en una URL y un nombre como `token` o `clave` seguido de
  un valor largo con letras y cifras.
- `brain/` es documentación, no un componente: no cambia `factory.yml`. Un test valida en `make check` las fichas de `brain/`,
  sin fallar por caducidad para que la CI no dependa del día.
- La sección «Vídeos» del índice antiguo la sustituye `mcc brain compare` (historia 4).
- Ficheros que crea: `src/mcc/brain/` con la forma estándar, `brain/` con `AGENTS.md`, `INDEX.md` y `templates/`, y
  `schemas/knowledge-card.schema.json`. Cambia la fachada de `mcc.workspace`, `schemas/error-codes.json`,
  `contracts-outline.md` y `docs/decisions.md`. `AGENTS.md` recoge las reglas de uso del cerebro.
- Definición de hecho: `make check` y `gate` en verde.
