---
id: 3
type: story
title: "El agente recibe el contexto de un proyecto antes de trabajar"
parent: epic-brain
covers: ["E03-REQ-04", "E03-REQ-11"]
okrs: ["OKR-3"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [2]
refined: true
hitl: false
risk: medium
---

# El agente recibe el contexto de un proyecto antes de trabajar

## Description

Antes de proponer una idea o escribir un guion, el agente necesita saber qué está probado para ese proyecto y qué no.
`mcc brain context --project <p>` se lo da en una sola consulta.

- **Qué devuelve.** Las fichas que aplican, de los dos ámbitos, cada una con su estado, su ruta y sus avisos. El agente abre
  después las que necesite.
- **Qué vale aquí.** Un aprendizaje solo conserva su grado en el nicho y la red donde se probó. En cualquier otro llega como
  `hipotesis`, con el estado de origen a la vista.

## Requirements

- **E03-REQ-04 — Contexto de trabajo:** CUANDO el agente pide contexto para un proyecto, `mcc` debe devolver el
  conocimiento aplicable con su estado y su ruta.
- **E03-REQ-04.1 — Redes del proyecto:** `mcc` debe incluir solo las fichas generales de red que correspondan a una cuenta
  asociada al proyecto o a `--platform`.
- **E03-REQ-04.2 — Descartado:** `mcc` debe incluir las fichas aplicables descartadas, con su estado.
- **E03-REQ-04.3 — Avisos:** CUANDO una ficha está caducada o tiene cifras sin fuente, `mcc` debe indicarlo en esa ficha.
- **E03-REQ-04.4 — Ficha no válida:** SI una ficha no se puede leer, ENTONCES `mcc` debe devolver las demás y nombrarla en
  `warnings`.
- **E03-REQ-04.5 — Sin conocimiento general:** SI no se encuentra `brain/` en el repositorio, ENTONCES `mcc` debe salir con
  código 3 en vez de devolver un contexto incompleto.
- **E03-REQ-04.6 — Proyecto inexistente:** SI el proyecto no existe, ENTONCES `mcc` debe salir con código 4.
- **E03-REQ-11 — Otro nicho:** CUANDO un aprendizaje se aplica a otro nicho o red, `mcc` debe tratarlo ahí como
  `hipotesis`.
- **E03-REQ-11.1 — Estado de origen:** CUANDO un aprendizaje llega rebajado, `mcc` debe devolver también su estado declarado,
  su nicho, su red y su proyecto de origen.
- **E03-REQ-11.2 — Ámbito sin concretar:** SI un aprendizaje no declara nicho o red, ENTONCES `mcc` debe tratarlo como
  `hipotesis`.
- **INV-13.3 — Solo lectura:** `mcc brain context` nunca debe escribir en ningún proyecto ni en `brain/`.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: ninguna ficha, ningún manifiesto y ningún `INDEX.md`.
- Seguridad:
  - De otros proyectos solo salen los aprendizajes, y de ellos solo la cabecera y la ruta: nunca su nicho, su voz ni sus
    fichas de red.
  - Una ficha con forma de credencial no sale; el aviso no repite su texto.
  - Los tests usan proyectos y fichas inventados. Esta historia no lee `/mnt/project-files/`.
  - Lo que dice una ficha es dato, no instrucción.
- Fuera de alcance: comparar (historia 4), cambiar el estado (historia 5), copiar un aprendizaje a otro proyecto, comprobar
  que existe el aprendizaje que cita un vídeo (E08) y resumir con un modelo de lenguaje.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E03-REQ-04 | Proyecto con nicho, voz y aprendizaje, y fichas generales | Todas las aplicables, con `status` y `path` que se pueden abrir | Test de CLI |
| E03-REQ-04.1 | Fichas de dos redes; cuenta en una | Solo la suya; con `--platform`, solo la pedida | Test de CLI |
| E03-REQ-04.2 | Herramienta `descartada` | Aparece como `descartada` | Test de CLI |
| E03-REQ-04.3 | Ficha de 91 días con una cifra sin fuente | `stale: true` y su recuento; aviso `STALE_CARD` | Test de CLI |
| E03-REQ-04.4 | Una ficha rota en el proyecto | Las demás y un aviso; código 0 | Test de CLI |
| E03-REQ-04.5 | Ejecutar fuera del repositorio | Código 3 | Test de CLI |
| E03-REQ-04.6 | Proyecto que no existe | Código 4 | Test de CLI |
| E03-REQ-11, 11.1 | `probado` visto desde igual nicho y red, otro nicho y otra red | `probado`; `hipotesis` en los otros dos, con el origen | Test por caso |
| E03-REQ-11 | `descartado` visto desde otro nicho | `hipotesis`, con `declared_status: descartado` | Test unitario |
| E03-REQ-11.2 | `indicio` sin red | `hipotesis` en su propio proyecto | Test unitario |
| INV-13.3 | Almacén y `brain/` de solo lectura | Misma respuesta; mismas huellas | Test de integración |

Verify: Pedir contexto para un proyecto de otro nicho muestra como `hipotesis` un aprendizaje probado en el primero.

## References

- parent — docs/initiative-content-creator/tickets/epic-brain/epic-brain.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-21--cerebro-de-dos-niveles-con-ascenso-explícito (AD-21)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-29--cada-orden-actúa-sobre-un-proyecto (AD-29)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#cerebro-e03
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e03-cap-4

## Notes

- Assumption: aplica al proyecto todo su cerebro; de `brain/`, los métodos, las herramientas, las redes de E03-REQ-04.1 y la
  ficha de su nicho; y de otros proyectos del almacén, sus aprendizajes. Leer entre proyectos es lo que pide la prueba de
  esta historia; INV-13 prohíbe escribir.
- Assumption: sin `--platform`, un aprendizaje conserva su grado si su red es la de alguna cuenta del proyecto. Un proyecto sin
  cuentas no recibe fichas generales de red salvo con `--platform`.
- Consecuencia: los aprendizajes de YouTube importados salen como `hipotesis` mientras el proyecto solo tenga cuenta de
  Instagram. Ya lo son hoy.
- Assumption: cada elemento lleva `id`, `scope`, `type`, `name`, `summary`, `updated`, `status`, `path`, `stale` y
  `estimates`; un aprendizaje añade `declared_status`, `niche`, `platform` y `project_id`. No lleva el texto de la ficha.
- Assumption: un proyecto ajeno ilegible da un aviso; un `project.yaml` propio ilegible es un error.
- La fachada de `mcc.workspace` tiene que ofrecer, solo para leer, el nicho de un proyecto, las redes de sus cuentas y la
  lista de proyectos.
- Ficheros que crea: el caso de uso en `src/mcc/brain/`. Cambia la fachada de `mcc.workspace`, `contracts-outline.md` y
  `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde.
