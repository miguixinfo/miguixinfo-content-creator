---
id: 3
type: spike
title: "¿Llega un montaje mezclado de `edl.json` a Kdenlive?"
parent: epic-footage-editing
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: true
hitl: true
risk: low
---

# ¿Llega un montaje mezclado de `edl.json` a Kdenlive?

## Description

Si Miguel quiere retocar un montaje a mano, lo abrirá en Kdenlive. El puente es un archivo de OpenTimelineIO, un formato para pasar
montajes entre programas. No se sabe cuánto llega de verdad: cortes, velocidad, fundidos y pistas de sonido, con clips de cadencias
distintas.

La respuesta la espera la historia 13, y puede cambiar AD-19 si Kdenlive no abre lo que se exporta. Miguel hace una parte, en menos de
15 minutos: abre dos archivos en Kdenlive y contesta a seis preguntas. Sus pasos están en las Notes.

## Approach

1. Escribir en la nube un montaje de seis cortes con clips sintéticos de 30 y 59,94 fotogramas, uno vertical y uno partido en dos.
2. Exportarlo con la biblioteca de OpenTimelineIO y volver a leerlo para comprobar los tiempos.
3. Abrirlo en la nube con Kdenlive para Linux sin pantalla, si se deja, y anotar lo que llega.
4. En el Mac, exportar el mismo montaje con los clips de `mcc-pruebas`.
5. Miguel lo abre y contesta a la lista de las Notes.
6. Repetir con copias ligeras en vez de originales, si los originales van a tirones.
7. Anotar qué se traslada y qué se pierde en `docs/decisions.md`.

Tiempo máximo: medio día. Umbral: todos los cortes llegan con un fotograma de margen. Da el visto bueno la PO.

## Acceptance Criteria

1. **Cortes:** Decir si cada corte llega con su entrada y su salida, con un fotograma de margen, en clips de cadencias mezcladas.
   Verify: tabla en `docs/decisions.md`, entrada SP-6.
2. **Lo demás:** Decir, uno por uno, si llegan velocidad, fundido encadenado, fundido a negro, música, volumen, rotación y HDR.
   Verify: tabla en `docs/decisions.md`, entrada SP-6.
3. **Capítulos:** Decir cómo se representa un corte que cruza dos archivos de una misma grabación.
   Verify: `docs/decisions.md`, entrada SP-6.
4. **Archivos:** Decir si Kdenlive encuentra los clips por ruta absoluta y qué hace si falta uno.
   Verify: `docs/decisions.md`, entrada SP-6.
5. **Originales intactos:** Decir si Kdenlive escribe algo junto a los clips al abrirlos.
   Verify: huellas y listado de la carpeta antes y después, en la entrada SP-6.
6. **Decisión:** Decir si AD-19 se mantiene y con qué versión de Kdenlive y de la biblioteca.
   Verify: `docs/decisions.md`, entrada SP-6, enlazada desde las Notes de la épica.
7. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-6)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-6)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-19--edljson-es-la-verdad-del-montaje-real-adopted (AD-19)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#material-real-e07 (`edl.json`)
- research — docs/research/B-video-tools.md, sección 1

## Notes

- Risk: bajo, porque exportar es una salida opcional: el montaje se termina sin ella.
- **Lo que hace Miguel (menos de 15 minutos).**
  1. En el Mac, instalar Kdenlive con la orden que le da el agente, o decir que ya lo tiene.
  2. Abrir el archivo `.otio` que deja el agente y reproducirlo entero.
  3. Contestar en el chat, con sí o no: ¿están los seis cortes?, ¿en su orden?, ¿se ve el vertical derecho?, ¿hay fundido?, ¿suena la
     música?, ¿va fluido?
  4. Mover un corte y cerrar **sin guardar** sobre los clips.
- Reglas de seguridad: los clips son las copias de `mcc-pruebas`. Se comparan sus huellas antes y después. El archivo exportado lleva
  rutas de su Mac: no entra en git ni en la PR.
- Medido el 2026-12-25: OpenTimelineIO 0.18.1 (Apache 2.0) tiene paquete para Python 3.13 en Mac con chip de Apple y en Linux.
  Kdenlive va por la 26.12.0.
- Si Miguel no quiere instalar Kdenlive, vale el resultado de la nube y su parte queda pendiente para la historia 13.
- Assumption: DaVinci Resolve queda fuera; la épica solo promete Kdenlive.
- El programa de prueba no entra en el repositorio; la entrada describe el método. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-6 anotado.
