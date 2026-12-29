---
type: epic
title: "Gobierno y base del repositorio"
parent: initiative-content-creator
covers: ["CAP-1"]
okrs: ["OKR-1", "OKR-5"]
invariants: ["INV-1", "INV-2", "INV-3", "INV-11"]
sources:
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: true
risk: high
---

# Gobierno y base del repositorio

## Description

Las reglas, la CI y las guardas que permiten a varios agentes trabajar sin romper los invariantes. Va primero porque las guardas deben existir antes de que entre código que maneje medios o claves. Es la épica E01 del [PRD](../../prd-content-creator/prd-content-creator.md#mapa-de-épicas).

## Outcome

Cualquier agente puede abrir una PR y saber en minutos, por un único `gate`, si respeta las reglas del proyecto.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | **Relevo de la rutina**: Días seguidos en los que cada hueco previsto se publica una vez o se salta con motivo escrito, sin usar la carpeta antigua | 0 | 7 | 14 | 30 | Historial de publicaciones de `mcc`, cada domingo desde el relevo | S7 |
| OKR-5 | **Ampliación por carpeta**: Qué se puede añadir solo con una carpeta que pasa `gate` | Cada herramienta se añade a mano | Una skill | Una skill y una integración | Las dos, y las usa un agente distinto de Claude Code | PR de prueba sin archivos del núcleo, al cerrar E09 | S1, S2, S3, S4, S5, S9 |

## Invariants

- **INV-1 — Medios fuera de git:** SI un commit o una PR contiene un archivo de medios fuera de la carpeta de
  fixtures permitida, ENTONCES las guardas del repositorio deben rechazarlo.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-3 — Almacén fuera de git:** SI `MCC_CONTENT_ROOT` apunta dentro de un árbol de git, ENTONCES `mcc` debe
  terminar con error antes de escribir nada.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.

## Requirements

Los requisitos son literales del PRD; la PO solo añade la etiqueta `(OKR-N)` al que aporta la medida.

- **E01-REQ-01 — Instrucciones únicas:** El repositorio debe tener en `AGENTS.md` las reglas comunes para cualquier
  agente.
- **E01-REQ-02 — Constitución:** El repositorio debe tener una constitución que recoja INV-1 a INV-13.
- **E01-REQ-03 — Contrato de la factory:** `factory.yml` debe declarar los componentes, sus órdenes de comprobación
  y sus rutas.
- **E01-REQ-04 (OKR-5) — Check único:** CUANDO se abre o actualiza una PR, la CI debe publicar un único resultado `gate` que
  agrupe estilo, tipos, tests, cobertura, arquitectura y guardas.
- **E01-REQ-05 — Fallo cerrado:** SI una comprobación obligatoria falla, se cancela o no se ejecuta, ENTONCES `gate`
  debe fallar. Solo admite un trabajo saltado si es `python`, `studio`, `contracts`, `docs`, `dashboard` o
  `dashboard-e2e`, y `changes` terminó bien y declaró que no hacía falta.
- **E01-REQ-06 — Medios por contenido:** CUANDO la CI revisa una PR, la guarda de medios debe identificar los
  archivos por su contenido, no solo por su extensión.
- **E01-REQ-07 — Historial completo:** CUANDO la CI revisa una PR, las guardas de medios y secretos deben examinar
  todos sus commits.
- **E01-REQ-08 — Guardas locales:** CUANDO se crea un commit, los hooks locales deben ejecutar las guardas de medios
  y secretos.
- **E01-REQ-09 — Atajos prohibidos:** SI Claude Code intenta usar `git add -f` o `--no-verify`, ENTONCES el hook del
  agente debe bloquear la orden.
- **E01-REQ-10 — Una historia por PR:** SI una PR no identifica su historia y no es de versión ni de dependencias,
  ENTONCES `gate` debe fallar.
- **E01-REQ-11 (OKR-1) — Versiones:** CUANDO se integra un cambio en `main`, release-please debe actualizar la propuesta de
  versión y su registro de cambios.
- **E01-REQ-12 — Entorno incompleto:** SI falta una herramienta necesaria, ENTONCES la comprobación de entorno debe
  indicar cuál y cómo instalarla en ese sistema.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **S1** | `mcc` arranca y un único `gate` comprueba cada PR | E01-REQ-04, E01-REQ-05 | INV-11 | OKR-5 |
| **S2** | Las reglas del proyecto están escritas en un solo sitio | E01-REQ-01, E01-REQ-02, E01-REQ-03 | INV-1, INV-2, INV-3, INV-4, INV-5, INV-6, INV-7, INV-8, INV-9, INV-10, INV-11, INV-12, INV-13 | OKR-5 |
| **S3** | La arquitectura hexagonal se comprueba en cada PR | E01-REQ-04 | INV-11 | OKR-5 |
| **S4** | Los errores y esquemas de la CLI son un contrato versionado | E01-REQ-04 | INV-11 | OKR-5 |
| **S5** | Ningún medio ni secreto pasa de una PR | E01-REQ-06, E01-REQ-07 | INV-1, INV-2 | OKR-5 |
| **S6** | Las guardas saltan antes del commit | E01-REQ-08, E01-REQ-09 | INV-1, INV-2 | — |
| **S7** | Cada PR cita su historia y las versiones salen solas | E01-REQ-10, E01-REQ-11 | — | OKR-1 |
| **S8** | `mcc doctor` dice qué falta y cómo instalarlo | E01-REQ-12 | INV-11 | — |
| **S9** | Una skill nueva se valida con solo añadir su carpeta | E01-REQ-04 | INV-11 | OKR-5 |

## Done when

- Una PR con un vídeo renombrado a `.txt` o una clave falsa no pasa `gate` (INV-1, INV-2).
- Una PR correcta, al integrarse, genera una propuesta de versión.
- `make check` termina bien en un clon limpio de Linux y en el Mac de Miguel.
- `mcc --version`, `mcc doctor`, `mcc schema export` y `mcc skills lint` responden con el sobre JSON (INV-11).
- `mcc skills lint` acepta una skill que solo añade una carpeta y su enlace: es la base de la banda aceptable de OKR-5.

## Boundaries

- Non-goal: aplicar la plantilla Copier de la factory, ni sus flujos de backend, contrato o Sonar (D1).
- Non-goal: `mcc integrations validate`, los trabajos `studio`, `dashboard` y `telemetry` de la CI; cada uno llega con la PR que crea su carpeta (E09, E04, E10, E07).
- Non-goal: almacén, proyectos y vídeos; owner: epic-projects-and-store.
- Touch point: flujos reutilizables `security.yml@v1` y `frontend-ci.yml@v1` — se llaman, no se copian; owner: miguixinfo-software-factory.

## References

- parent — docs/initiative-content-creator/initiative-content-creator.md, sección Capabilities
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e01-cap-1
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#invariantes-y-decisiones (AD-1, AD-2, AD-3, AD-5, AD-8, AD-24, AD-27)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

## Notes

- Decision: 2026-12-23. Nueve historias, una PR revisable en 15 minutos cada una, por la constitución de la factory. Se aparta de la guía de BMAD de 1 a 3 historias por épica.
- Decision: 2026-12-23. `ci.yml` y `Makefile` forman un carril: las historias que los tocan van encadenadas por `after`.
- Decision: 2026-12-23. El hook de Claude nace con los atajos de git. Los demás bloqueos de AD-24 llegan con lo que protegen: `library/raw/` en E07, API de publicación en E05, `rclone` en E06 y MCP de pago en E09.
- Assumption: `mcc skills lint` y `mcc doctor` viven en `mcc.cli`, el único módulo con `shared` que la arquitectura asigna a E01.
- Open question: OQ-2, ¿quién integra las PR en `main`? Valor de trabajo: la PO con `gate` en verde; Miguel, si cambia un invariante. La cierra Miguel.
- Open question: OQ-3, ¿permite el plan de GitHub exigir `gate` en un repositorio privado? Valor de trabajo: CI y hooks, sin bloqueo del servidor. La cierra Miguel con la historia 7.
