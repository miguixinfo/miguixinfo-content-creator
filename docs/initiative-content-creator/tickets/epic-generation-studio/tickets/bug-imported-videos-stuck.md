---
id: 11
type: bug
title: "Algunos vídeos importados no se pueden rehacer ni aprobar"
parent: epic-generation-studio
covers: ["E04-REQ-01"]
invariants: ["INV-7"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/decisions.md
after: [9]
refined: false
hitl: true
risk: medium
severity: P2
---

# Algunos vídeos importados no se pueden rehacer ni aprobar

## Description

La importación del estudio (historia 4.9) deja dos clases de vídeos sin camino para seguir:

- Los de los guiones 10 y 11 quedaron `archived` al importar los publicados (historia 2.9, `mp4_not_found`). `archived`
  no tiene salida, así que no admiten voz ni render bajo sus propias fichas.
- Los vídeos nuevos, de guiones sin ficha, llevan `legacy.publication: unknown`. Con ello no se pueden aprobar, y
  ninguna orden lo aclara.

Cómo salir de cada caso lo deciden la PO y el arquitecto.

## Requirements

- **BUG-01 — Rehacer lo archivado al importar:** CUANDO un vídeo se archivó solo porque no se encontró su MP4, el
  propietario debe tener una orden para volver a producirlo sin perder su ficha.
- **BUG-02 — Aclarar la publicación:** CUANDO consta si un vídeo con `publication: unknown` salió o no, el propietario
  debe poder anotarlo con una orden que guarde quién lo dijo.
- **BUG-03 — Sin suponer:** `mcc` nunca debe pasar `unknown` a `none` sin esa anotación (INV-7).

## Notes

- Los vídeos cuyas escenas fallan con `NOT_REPEATABLE` (20, 11 y 22) no entran aquí: es un arreglo de una línea por
  escena en el almacén.
