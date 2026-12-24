---
id: 1
type: spike
title: "¿Da HyperFrames los mismos fotogramas en dos renders?"
parent: epic-generation-studio
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

after: []
refined: true
hitl: true
risk: medium
---

# ¿Da HyperFrames los mismos fotogramas en dos renders?

## Description

La procedencia de una versión (AD-18) promete que las mismas entradas dan el mismo vídeo en la misma máquina, y NFR-4 lo
exige. HyperFrames fotografía un navegador, y nadie ha comprobado que dos renders iguales den fotogramas idénticos.

La respuesta decide si se comparan huellas exactas o un parecido con margen. La esperan el motor (historia 6), el render
(historia 8) y la repetición de dos vídeos (historia 9). Miguel ejecuta la mitad del Mac; el agente, la de la nube.

## Approach

1. Escribir fuera del repositorio una composición sintética de 2 segundos, con degradados, texto, ruido con semilla y tono.
2. Fijar `hyperframes@0.10.59` y `gsap@3.15.0`, y anotar versiones de Node, Chrome y ffmpeg.
3. Renderizar dos veces en el contenedor, a 1080x1920, 30 fps, calidad `delivery` y 4 procesos.
4. Repetir con 1 proceso, para saber si el reparto del trabajo cambia algo.
5. Comparar la huella de cada fotograma y la del audio, ya decodificados, con `framemd5` de ffmpeg.
6. Entregar a Miguel la carpeta y una sola orden que repite los pasos 3 a 5 en su Mac.
7. Si algo difiere, contar fotogramas distintos y medir la diferencia máxima por píxel.
8. Anotar método, cifras y consecuencia para NFR-4 y AD-18 en `docs/decisions.md`.

Tiempo máximo: medio día del agente y 15 minutos de Miguel. Se termina antes si cada máquina tiene sus dos huellas. Da el
visto bueno la PO.

## Acceptance Criteria

1. **Contenedor:** Decir si los dos renders dan los mismos fotogramas y el mismo audio decodificados.
   Verify: tabla en `docs/decisions.md`, entrada SP-4.
2. **Mac:** Decir lo mismo para el Mac de Miguel, sin comparar una máquina con la otra.
   Verify: tabla en `docs/decisions.md`, entrada SP-4, con la salida que devuelve Miguel.
3. **Reparto del trabajo:** Decir si 1 y 4 procesos dan los mismos fotogramas.
   Verify: tabla en `docs/decisions.md`, entrada SP-4.
4. **Decisión:** Decir si NFR-4 y AD-18 se mantienen o qué margen los sustituye.
   Verify: `docs/decisions.md`, entrada SP-4, enlazada desde las Notes de la épica.
5. **Sin medios en git:** La PR solo contiene texto.
   Verify: `make media-guard` en verde.
6. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-4)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-no-funcionales (NFR-4)
- research — docs/research/B-video-tools.md, sección 1 (HyperFrames)

## Notes

- Paso de Miguel (`hitl`): ejecutar la orden del paso 6 en su Mac y pegar el texto que imprime. No necesita ninguna clave.
- Reglas de seguridad: la composición es inventada, sin guiones ni escenas reales. Trabaja en una carpeta temporal, no toca
  `/mnt/project-files/` y no gasta. HyperFrames se lanza con `DO_NOT_TRACK=1` y `HYPERFRAMES_NO_TELEMETRY=1`.
- Assumption: si el Mac no está disponible, la PO puede cerrar el spike con la parte de la nube y dejar la del Mac como
  pendiente escrito, como se hizo con SP-13. La producción de E04 ocurre en la nube, y NFR-4 no compara máquinas.
- Assumption: la 0.10.59 es la versión en uso (AD-28). Probar una más nueva es otra PR.
- El programa de medida no entra en el repositorio; la entrada SP-4 describe el método para repetirlo.
- Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-4 anotado.
