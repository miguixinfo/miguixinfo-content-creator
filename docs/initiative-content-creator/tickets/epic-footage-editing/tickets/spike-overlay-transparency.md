---
id: 4
type: spike
title: "¿Se ven bien las capas de HyperFrames sobre material real?"
parent: epic-footage-editing
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: ["4.6"]
refined: true
hitl: false
risk: low
---

# ¿Se ven bien las capas de HyperFrames sobre material real?

## Description

Los títulos de un montaje real se dibujan con HyperFrames, el mismo motor de los vídeos generados, pero sobre fondo transparente. Luego
ffmpeg los pone encima del vídeo. Nunca se ha hecho aquí: puede salir un fondo negro, un borde oscuro alrededor de las letras o un
título un fotograma tarde.

La respuesta la espera la historia 11. La prueba se hace entera en la nube, con vídeo sintético, y no necesita a Miguel.

## Approach

1. Escribir una composición de 3 segundos con texto que entra y sale, borde suave, sombra y media transparencia, sin fondo.
2. Renderizarla a 30 y a 59,94 fotogramas en los tres formatos con transparencia: MOV (ProRes 4444), WebM (VP9) y serie de PNG.
3. Ponerla con ffmpeg sobre un fondo sintético claro, uno oscuro y uno con movimiento.
4. Comparar píxel a píxel con el resultado calculado a mano, y mirar los bordes ampliados.
5. Medir tiempo, tamaño y en qué fotograma aparece y desaparece.
6. Repetir cada render dos veces y comparar los fotogramas.
7. Anotar cifras y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día. Umbral: diferencia máxima de 4 niveles sobre 255 en los bordes y 0 fotogramas de desfase. Da el visto bueno
la PO.

## Acceptance Criteria

1. **Comparación:** Dar, por formato, tiempo de render, tamaño, diferencia en los bordes y desfase en fotogramas.
   Verify: tabla en `docs/decisions.md`, entrada SP-15.
2. **Transparencia:** Decir si el borde sale limpio sobre fondo claro y oscuro, y si el color va multiplicado por la transparencia.
   Verify: `docs/decisions.md`, entrada SP-15, con la cadena de ffmpeg usada.
3. **Cadencia:** Decir si HyperFrames acepta 24, 25, 30, 50, 59,94 y 60 fotogramas, y qué hacer con las que no.
   Verify: `docs/decisions.md`, entrada SP-15.
4. **Repetible:** Decir si dos renders dan los mismos fotogramas, transparencia incluida.
   Verify: `docs/decisions.md`, entrada SP-15.
5. **Aislamiento:** Decir si el corte de red de la historia 4.8 funciona igual al pedir transparencia.
   Verify: `docs/decisions.md`, entrada SP-15.
6. **Muestra:** Dejar una muestra compuesta y su hoja de fotogramas, revisada por el agente.
   Verify: ruta en el almacén de prueba, anotada en la entrada SP-15.
7. **Decisión:** Decir el formato elegido y si el rótulo se dibuja a la cadencia del montaje.
   Verify: `docs/decisions.md`, entrada SP-15, enlazada desde las Notes de la épica.
8. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-15)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-15) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07
- decisions — docs/decisions.md, SP-4 (fotogramas repetibles) y «Historia 4.8» (red durante el render)
- docs — https://github.com/heygen-com/hyperframes/blob/main/docs/guides/rendering.mdx (vídeo con transparencia)

## Notes

- Risk: bajo, porque hay tres formatos y basta con que uno valga.
- Leído el 2026-12-25 en la guía de HyperFrames: `--format webm` y `--format mov` guardan la transparencia si la página no tiene fondo.
  El decodificador VP9 habitual de ffmpeg la ignora: hay que pedir `libvpx-vp9` antes de la entrada. El de Mac puede no traerlo.
- La versión probada es la 0.10.59, la fijada en `studio/`. Las opciones se miran en ese paquete y no en la rama principal.
- Assumption: los títulos usan la tipografía del repositorio (SP-4 vio que HyperFrames descarga otra si no se le da).
- No hay gasto, material real ni red. La muestra es sintética; la prueba sobre un viaje llega en la historia 12.
- El programa de prueba no entra en el repositorio; la entrada describe el método. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-15 anotado.
