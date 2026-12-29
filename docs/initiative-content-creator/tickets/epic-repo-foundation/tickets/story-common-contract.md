---
id: 13
type: story
title: "El proyecto cumple el contrato común y sus rutas protegidas se comprueban"
parent: epic-repo-foundation
covers: []
okrs: []
invariants: []
context:
  - docs/constitution.md
after: []
refined: true
hitl: true
risk: medium
---

# El proyecto cumple el contrato común y sus rutas protegidas se comprueban

## Description

Los proyectos de Miguel comparten un contrato: dónde está el objetivo, las reglas, las decisiones y la comprobación. Aquí
faltan dos cosas. Nadie puede saber en una lectura en qué fase está el proyecto y qué la frena, y las rutas protegidas de
`factory.yml` son solo un aviso: ninguna comprobación las hace cumplir, y quien integra las PR es un agente.

## Acceptance Criteria

1. **Fase a la vista:** `docs/estado.md` dice objetivo, fase, criterio para avanzar, orden de trabajo, lo que espera a
   Miguel y la fecha, y enlaza los OKR sin copiarlos.
   Verify: el comprobador de project-builder da `cumple` en C1.
2. **Ruta protegida sin permiso:** SI una PR cambia una ruta protegida que su historia no nombra entre comillas
   invertidas, ENTONCES `pr-policy` debe fallar y decir cuál es.
   Verify: `tests/unit/test_protected_paths_guard.py`.
3. **La lista no se salta a sí misma:** la guarda lee la lista de la base de la PR.
   Verify: el mismo archivo de tests.
4. **Dependencias:** cambiar `pyproject.toml` sin tocar los contratos de import-linter no necesita permiso.
   Verify: el mismo archivo de tests.

## Notes

- Esta historia cambia tres rutas protegidas: `.github/workflows/`, `factory.yml` y, desde ahora,
  `scripts/protected_paths_guard.py`. Es un cambio de reglas: lo aprueba Miguel.
- Límite: la guarda impide un cambio que nadie pidió. No demuestra quién aprobó la historia.
