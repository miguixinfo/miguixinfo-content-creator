---
id: 1
type: spike
title: "¿Qué garantiza el montaje de la nube al escribir?"
parent: epic-projects-and-store
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: ["1.2"]
refined: true
hitl: false
risk: medium
---

# ¿Qué garantiza el montaje de la nube al escribir?

## Description

El almacén de la nube es una carpeta montada con rclone, no un disco local. La arquitectura supone que renombrar un archivo
encima de otro funciona de una vez, y no confía en bloqueos ni en añadidos entre máquinas. Nadie lo ha medido.

La respuesta decide cómo se escriben los manifiestos (AD-7) y cuánto hay que esperar antes de publicar para saber que el
intento es propio (AD-14). La esperan la historia 3 de esta épica y la cola de publicación de E05.

## Approach

1. Crear una subcarpeta de prueba propia en el montaje de la nube, sin tocar nada existente.
2. Escribir un programa que renombre con `os.replace` mientras otro proceso lee.
3. Contar lecturas parciales, vacías o fallidas en 1.000 repeticiones.
4. Pedir a la PO una segunda sesión de nube con el mismo montaje.
5. Medir cuánto tarda la segunda máquina en ver un cambio, en 50 repeticiones.
6. Añadir líneas desde las dos máquinas, a un archivo común y a uno por máquina.
7. Anotar método, cifras y consecuencia para AD-7 y AD-14 en `docs/decisions.md`.
8. Borrar solo la subcarpeta de prueba.

Tiempo máximo: medio día. Se termina antes si las tres preguntas tienen cifra. Da el visto bueno la PO.

## Acceptance Criteria

1. **Sustitución atómica:** Decir cuántas de las 1.000 lecturas vieron un archivo a medias.
   Verify: tabla en `docs/decisions.md`, entrada SP-13.
2. **Visibilidad entre máquinas:** Dar la mediana y el máximo del tiempo que tarda en verse un cambio.
   Verify: tabla en `docs/decisions.md`, entrada SP-13.
3. **Añadidos:** Decir cuántas líneas se pierden en el archivo común y en los de cada máquina.
   Verify: tabla en `docs/decisions.md`, entrada SP-13.
4. **Decisión:** Decir si AD-7 y AD-14 siguen igual, y qué espera usará AD-14.
   Verify: `docs/decisions.md`, entrada SP-13, enlazada desde las Notes de la épica.
5. **Nada ajeno tocado:** Comparar el listado del montaje antes y después.
   Verify: salida de la comparación en la PR.
6. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-projects-and-store/epic-projects-and-store.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-13)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-7--escrituras-atómicas-con-revisión-sin-bloqueos-entre-máquinas (AD-7)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-14--publicar-en-dos-fases-y-sin-reintentar-la-segunda-adopted (AD-14)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-13)

## Notes

- Decision: 2026-12-23. El programa de medida no entra en el repositorio; la entrada describe el método para repetirlo.
- Assumption: dos sesiones de nube del mismo proyecto ven el mismo montaje. Si no se puede abrir la segunda, el spike lo dice
  y deja abiertas las preguntas 2 y 3.
- Una prueba fallida cambia AD-7 o AD-14 antes de empezar la historia 3.
