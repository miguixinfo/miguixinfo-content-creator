---
id: 3
type: story
title: "La arquitectura hexagonal se comprueba en cada PR"
parent: epic-repo-foundation
covers: ["E01-REQ-04"]
okrs: ["OKR-5"]
invariants: ["INV-11"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1]
refined: true
hitl: false
risk: medium
---

# La arquitectura hexagonal se comprueba en cada PR

## Description

Varios agentes van a escribir módulos por separado. Sin una comprobación automática, el primero que importe un proveedor
desde el dominio rompe la separación que permite cambiar de red, de nube o de voz.

- **Entre módulos.** Un módulo solo importa módulos de una fila inferior, y solo su fachada `api`.
- **Dentro de un módulo.** `domain` no conoce a terceros; `application` no conoce la CLI, la red ni los procesos; los
  adaptadores de entrada y salida no se importan entre sí.
- **La forma.** Todo módulo tiene las mismas carpetas y archivos.
- **La cobertura.** El mínimo del 80 % se exige a líneas y a ramas por separado, porque una cifra mezclada esconde ramas
  sin probar.

## Requirements

- **E01-REQ-04 (OKR-5) — Check único:** CUANDO se abre o actualiza una PR, la CI debe publicar un único resultado `gate` que
  agrupe estilo, tipos, tests, cobertura, arquitectura y guardas.
- **E01-REQ-04.4 — Capas entre módulos:** SI un módulo importa otro de una fila igual o superior, ENTONCES `make check` debe
  fallar y nombrar el contrato incumplido.
- **E01-REQ-04.5 — Solo la fachada:** SI un módulo importa de otro algo que no sea su `api`, ENTONCES `make check` debe
  fallar, con la excepción de `mcc.shared.domain`.
- **E01-REQ-04.6 — Dominio puro:** SI un archivo de `domain` importa algo que no sea la biblioteca estándar, su propio
  `domain` o `mcc.shared.domain`, ENTONCES `make check` debe fallar.
- **E01-REQ-04.7 — Aplicación sin adaptadores:** SI un archivo de `application` importa `typer`, `httpx`, `subprocess` o un
  adaptador, ENTONCES `make check` debe fallar.
- **E01-REQ-04.8 — Adaptadores separados:** SI un adaptador de entrada y uno de salida se importan entre sí, ENTONCES
  `make check` debe fallar.
- **E01-REQ-04.9 — Forma estándar:** SI un módulo de `src/mcc/` no tiene la forma estándar, ENTONCES un test debe fallar y
  nombrar el módulo y la pieza que falta.
- **E01-REQ-04.10 — Cobertura doble:** SI la cobertura de líneas o la de ramas baja del 80 %, ENTONCES `make check` debe
  fallar y decir cuál de las dos.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- Must not change: la salida de `mcc --version` ni el contrato de `gate`.
- Fuera de alcance: crear módulos nuevos. Los contratos cubren los que ya existen y admiten los que la arquitectura prevé.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-04.4 | Paquete de prueba en el que `shared` importa `cli` | Contrato de capas incumplido | Test en carpeta temporal |
| E01-REQ-04.5 | Paquete de prueba que importa `application` de otro módulo | Fallo con el módulo y la línea | Test en carpeta temporal |
| E01-REQ-04.6 | `import httpx` en un `domain` | Contrato de importaciones prohibidas incumplido | Test en carpeta temporal |
| E01-REQ-04.7 | `import subprocess` en un `application` | Igual | Test en carpeta temporal |
| E01-REQ-04.8 | `inbound` que importa `outbound` | Igual | Test en carpeta temporal |
| E01-REQ-04.9 | Módulo sin `api.py` | Fallo que nombra módulo y pieza | Test en carpeta temporal |
| E01-REQ-04.10 | Informes con 90/70 y 70/90 | Fallo que dice «ramas» y «líneas» | Test unitario con informes de ejemplo |
| Código real | `make check` en la rama | Código 0 | Trabajo `python` |

Verify: En una rama local, añadir `import httpx` en un archivo de `src/mcc/shared/domain/` y ejecutar `make check`: termina con error y nombra el contrato incumplido. Al quitarlo, termina con código 0.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-2--hexagonal-por-módulo-comprobada-en-ci-adopted (AD-2)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#regla-de-dependencias (orden de las filas y forma del módulo)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (cobertura en líneas y en ramas)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-no-funcionales (NFR-5 y NFR-6)

## Notes

- Decision: 2026-12-23. `lint-imports` y la cobertura doble entran en el trabajo `python`; no se crea otro trabajo.
- Assumption: `shared` y `cli` cumplen también la forma estándar, con carpetas vacías donde no haya nada. Así el test no
  necesita excepciones.
- Assumption: `import-linter` admite capas opcionales para los módulos que aún no existen. Hay que comprobarlo; si no, cada
  épica añade su módulo al contrato en la PR que lo crea.
- Ficheros que crea: `tests/architecture/test_modules.py` y `scripts/check_coverage.py`. Cambia `pyproject.toml` (contratos
  de `import-linter`), `Makefile`, `.github/workflows/ci.yml` y `src/mcc/AGENTS.md`.
- `pyproject.toml` y `.github/workflows/` son rutas protegidas: esta historia pide cambiarlas.
- Definición de hecho: `make check` y `gate` en verde.
