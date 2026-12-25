---
id: 1
type: spike
title: "¿Funcionan Gyroflow y la conversión de HDR en el Mac de Miguel?"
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
risk: medium
---

# ¿Funcionan Gyroflow y la conversión de HDR en el Mac de Miguel?

## Description

La sala de edición necesita tres cosas del Mac de Miguel que nadie ha probado: un ffmpeg con los filtros de color y
estabilización, Gyroflow sin abrir su ventana y clips de verdad de su cámara y su móvil. La nube no sirve para esto: no tiene GPU
ni su material.

La respuesta la esperan las copias ligeras (historia 6) y el render final (historia 12). Miguel hace una parte, en menos de 15
minutos: junta unos clips, deja instalar dos programas y dice cuál de dos vídeos se ve mejor. Sus pasos están en las Notes.

## Approach

1. Preparar en la nube, con vídeo sintético, las cadenas de color y estabilización y el programa que las mide.
2. Mandar a Miguel una página con sus pasos y la pregunta por los modelos de GoPro, móvil y Mac.
3. En el Mac, instalar `ffmpeg-full` y Gyroflow con Homebrew, con la sesión que abre Miguel.
4. Anotar de cada clip los datos técnicos: códec, bits, color, cadencia, rotación, pistas y desfase de inicio.
5. Convertir un clip HDR a SDR con dos cadenas y medir el tiempo por minuto de vídeo.
6. Estabilizar 20 segundos con Gyroflow por línea de órdenes y con `vidstab`, y medir lo mismo.
7. Enseñar a Miguel las parejas de vídeos sin decir cuál es cuál; él elige.
8. Repetir cada proceso dos veces y comparar los fotogramas.
9. Anotar cifras y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día. Umbral: cada proceso tarda menos de 10 veces lo que dura el clip. Da el visto bueno la PO.

## Acceptance Criteria

1. **ffmpeg del Mac:** Decir qué instalación trae `zscale`, `tonemap`, `vidstabdetect`, `vidstabtransform`, `drawtext` y `libx264`.
   Verify: tabla en `docs/decisions.md`, entrada SP-7.
2. **Datos reales de los clips:** Dar los datos técnicos de un clip de cada cámara, sin lugar, número de serie ni nombre.
   Verify: tabla en `docs/decisions.md`, entrada SP-7.
3. **HDR a SDR:** Decir qué cadena elige Miguel, cuánto tarda por minuto y si la imagen queda en `bt709` y 8 bits.
   Verify: `docs/decisions.md`, entrada SP-7, con la cadena completa.
4. **Gyroflow sin ventana:** Decir si termina solo, con qué opciones, qué código de salida da al fallar y si conserva la duración.
   Verify: `docs/decisions.md`, entrada SP-7, con la orden usada.
5. **Alternativa:** Decir si `vidstab` vale para el móvil y para la GoPro si Gyroflow falla.
   Verify: elección de Miguel en `docs/decisions.md`, entrada SP-7.
6. **Capítulos:** Decir si los nombres de una grabación partida siguen `GXccnnnn` y si hay hueco de imagen o sonido entre ellos.
   Verify: `docs/decisions.md`, entrada SP-7; si no hay ninguna, se anota como no probado.
7. **Repetible:** Decir si repetir cada proceso da los mismos fotogramas en el mismo Mac.
   Verify: tabla en `docs/decisions.md`, entrada SP-7.
8. **Tamaños:** Decir cuánto ocupa un minuto de cada cámara y cuánto disco libre hay.
   Verify: `docs/decisions.md`, entrada SP-7.
9. **Decisión:** Decir la cadena de color, el estabilizador por cámara y el ffmpeg que exigirá `mcc doctor --profile edit`.
   Verify: `docs/decisions.md`, entrada SP-7, enlazada desde las Notes de la épica.
10. **Visto bueno:** La PO acepta la conclusión.
    Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-7) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-7)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#material-real-e07 (pasos 2, 4 y 10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-20--el-material-real-se-queda-en-el-mac-y-no-se-toca (AD-20)
- research — docs/research/B-video-tools.md, sección 3
- docs — https://raw.githubusercontent.com/gyroflow/gyroflow/master/src/cli.rs (opciones de Gyroflow)
- docs — https://raw.githubusercontent.com/Homebrew/homebrew-core/HEAD/Formula/f/ffmpeg-full.rb (filtros incluidos)

## Notes

- Risk: medio, porque si Gyroflow no funciona sin ventana hay alternativa, pero sin un ffmpeg con `zscale` no hay copias correctas de
  clips HDR.
- **Lo que hace Miguel (menos de 15 minutos).** Los pasos 1 y 2 valen desde el móvil.
  1. Contestar en el chat: modelo de GoPro, de móvil y de Mac, y cuánto suelen durar y ocupar sus clips.
  2. Contestar si el agente puede ver fotogramas de sus viajes. Para esta prueba no hace falta.
  3. En el Mac, copiar (no mover) a una carpeta nueva `Películas/mcc-pruebas`: dos clips de GoPro con movimiento, dos del móvil (uno
     en vertical) y uno en que se hable al aire libre. Si tiene una grabación larga partida en varios archivos, añadirla.
  4. Abrir la sesión de Claude Code en el repositorio y aceptar la instalación de los dos programas.
  5. Ver las parejas de vídeos que se abren y decir, en cada una, cuál prefiere y si alguna está mal.
- La misma carpeta sirve para las historias 2 y 3. Si están hechas a la vez, Miguel se sienta una sola vez.
- Reglas de seguridad: se trabaja sobre las copias de `mcc-pruebas`, abiertas solo para leer. Lo que se genera va a otra carpeta
  temporal. Ningún clip, fotograma ni ruta suya entra en git, en la PR ni en el chat; al modelo solo llegan números.
- Leído el 2026-12-25 en las fórmulas de Homebrew: la fórmula `ffmpeg` (9.1) **no** lleva `zimg`, `vidstab` ni `libass`; los lleva
  `ffmpeg-full`, que no se pone sola en el `PATH`. Gyroflow va por la 1.7.1 y se instala como aplicación.
- Medido el 2026-12-25 en la nube con ffmpeg 6.1.1: un clip HEVC de 10 bits HLG pasa a `yuv420p` `bt709` con `zscale` y `tonemap`, y
  `vidstabtransform` con `debug=1` deja escrito el movimiento de cada fotograma.
- Gyroflow puede usar un perfil de lente que baja de internet. La prueba dice si hace falta red y cuál se usó.
- Assumption: no hay plan de pago ni licencia que comprar: ffmpeg y Gyroflow son gratuitos. Gyroflow (GPL) se lanza como programa
  aparte; no se copia en el repositorio.
- El programa de prueba no entra en el repositorio; la entrada describe el método. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-7 anotado.
