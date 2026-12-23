---
id: 2
type: story
title: "Las reglas del proyecto están escritas en un solo sitio"
parent: epic-repo-foundation
covers: ["E01-REQ-01", "E01-REQ-02", "E01-REQ-03"]
okrs: ["OKR-5"]
invariants: ["INV-1", "INV-2", "INV-3", "INV-4", "INV-5", "INV-6", "INV-7", "INV-8", "INV-9", "INV-10", "INV-11", "INV-12", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
  - docs/initiative-content-creator/brief-content-creator/brief-content-creator.md
after: [1]
refined: true
hitl: false
risk: medium
---

# Las reglas del proyecto están escritas en un solo sitio

## Description

Un agente que abre el repositorio necesita saber en un minuto qué puede hacer y cómo demostrar que lo ha hecho bien. Hoy
esas reglas están repartidas entre el brief, el PRD y la arquitectura.

- **Un punto de entrada.** `AGENTS.md` sirve para cualquier agente. `CLAUDE.md` lo incluye y añade solo lo de Claude.
- **La constitución.** Recoge los trece invariantes del PRD y el método de la factory: una historia, una rama, una PR que
  se revisa en 15 minutos.
- **El contrato.** `factory.yml` dice, en un formato que lee una máquina, qué componentes hay, cómo se comprueban y qué
  rutas están protegidas.
- **Las decisiones.** `docs/decisions.md` guarda D1 a D11 y, después, el resultado de cada spike.

Un test compara estos textos con el repositorio para que no se queden viejos.

## Requirements

- **E01-REQ-01 — Instrucciones únicas:** El repositorio debe tener en `AGENTS.md` las reglas comunes para cualquier
  agente.
- **E01-REQ-01.1 — Tamaño:** `AGENTS.md` debe ocupar menos de 200 líneas.
- **E01-REQ-01.2 — Qué contiene:** `AGENTS.md` debe enlazar la constitución, `factory.yml`, el árbol de historias y la orden
  `make check`.
- **E01-REQ-01.3 — Capa de Claude:** `CLAUDE.md` debe incluir la línea `@AGENTS.md`.
- **E01-REQ-02 — Constitución:** El repositorio debe tener una constitución que recoja INV-1 a INV-13.
- **E01-REQ-02.1 — Texto literal:** SI el texto de un invariante en la constitución difiere del PRD, ENTONCES un test debe
  fallar y nombrar el invariante.
- **E01-REQ-02.2 — Método:** La constitución debe recoger las reglas de flujo de trabajo, arquitectura, calidad, seguridad y
  definición de hecho que cita la sección de calidad de la arquitectura.
- **E01-REQ-03 — Contrato de la factory:** `factory.yml` debe declarar los componentes, sus órdenes de comprobación
  y sus rutas.
- **E01-REQ-03.1 — Rutas protegidas:** `factory.yml` debe declarar las rutas protegidas que lista la arquitectura.
- **E01-REQ-03.2 — Contrato roto:** SI un componente de `factory.yml` declara una ruta o un objetivo de `make` que no existe,
  ENTONCES un test debe fallar y nombrarlo.

## Invariants & Boundaries

Binding invariants:

- `INV-1` — Medios fuera de git
- `INV-2` — Secretos fuera de git y del almacén
- `INV-3` — Almacén fuera de git
- `INV-4` — Originales intactos
- `INV-5` — Gasto con presupuesto
- `INV-6` — Publicar con autorización
- `INV-7` — Una sola vez
- `INV-8` — Pausa inmediata
- `INV-9` — Datos con fuente y fecha
- `INV-10` — Etiqueta de IA
- `INV-11` — Todo por la CLI
- `INV-12` — Sincronizar no borra
- `INV-13` — Proyectos aislados
- Must not change: el sentido ni la redacción de los invariantes. Esta historia los copia; no los hace cumplir.
- Fuera de alcance: los `AGENTS.md` de `studio/`, `dashboard/`, `integrations/` y `brain/`, que llegan con su carpeta; la
  plantilla de PR (historia 7); los hooks (historia 6).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-01.1 a 01.3 | `AGENTS.md` y `CLAUDE.md` | Menos de 200 líneas, enlaces que abren, inclusión presente | Test de documentos |
| E01-REQ-02, 02.1 | INV-1 a INV-13 de PRD y constitución | Trece textos iguales, salvo saltos de línea | Test que compara ambos archivos |
| E01-REQ-02.1 | Copia de la constitución con un invariante cambiado | El test falla y lo nombra | Test negativo en carpeta temporal |
| E01-REQ-02.2 | Constitución | Cinco secciones presentes | Test de documentos y revisión de la PR |
| E01-REQ-03, 03.1 | `factory.yml` | Componentes, órdenes, rutas y rutas protegidas | Test que lee el YAML |
| E01-REQ-03.2 | Componente de prueba con un objetivo inexistente | El test falla y lo nombra | Test negativo |

Verify: Un agente nuevo que solo lee `AGENTS.md` localiza la constitución, su historia y la orden de comprobación.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#invariantes (texto literal de INV-1 a INV-13)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-24--un-arnés-portable-y-una-capa-fina-de-claude (AD-24)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (contenido de `factory.yml` y rutas protegidas)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (ramas, commits e idioma)
- brief — docs/initiative-content-creator/brief-content-creator/brief-content-creator.md#decisiones-de-partida-po-2026-12-23 (D1 a D11)
- constitución de la factory — https://github.com/miguixinfo/miguixinfo-software-factory/blob/main/template/docs/constitution.md.jinja

## Notes

- Decision: 2026-12-23. La constitución parte de la plantilla de la factory y cambia lo que depende de la pila: Python con
  `import-linter` en lugar de Java, y sin Sonar.
- Assumption: `human_gates` contiene `spec`. La integración de PR sigue el valor de trabajo de OQ-2: la PO con `gate` en
  verde; Miguel, si cambia un invariante. La constitución lo marca como provisional.
- Assumption: una ruta protegida puede no existir todavía, por ejemplo `studio/engine/v1/`. El test solo exige que existan
  las rutas de los componentes.
- Open question: OQ-2, ¿quién integra las PR en `main`? La cierra Miguel. Si contesta otra cosa, cambia una línea.
- Ficheros que crea: `AGENTS.md`, `CLAUDE.md`, `src/mcc/AGENTS.md`, `docs/constitution.md`, `docs/decisions.md`,
  `factory.yml` y `tests/unit/test_governance.py`. Cambia `README.md` para enlazarlos.
- Dependencia que justifica: PyYAML, solo con `safe_load`.
- Definición de hecho: `make check` y `gate` en verde.
