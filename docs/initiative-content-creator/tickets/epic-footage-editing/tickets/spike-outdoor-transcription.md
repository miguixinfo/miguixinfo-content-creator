---
id: 2
type: spike
title: "¿Transcribe bien faster-whisper en español con viento?"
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

# ¿Transcribe bien faster-whisper en español con viento?

## Description

Para seguir la voz, el montaje necesita saber qué se dice y en qué segundo. En un viaje se habla al aire libre, con viento y ruido, y
no se sabe qué programa lo entiende en español ni cuánto tarda en el Mac de Miguel.

La arquitectura propone faster-whisper, pero arrastra varias dependencias y baja sus modelos de un sitio que las sesiones de nube
tienen bloqueado. El proyecto ya usa sherpa-onnx para revisar voces, y también ejecuta modelos Whisper. Conviene comparar antes de
añadir nada.

La respuesta la espera la historia 8. Miguel hace una parte, en menos de 15 minutos: lee la transcripción de un minuto suyo y marca
los errores. Sus pasos están en las Notes.

## Approach

1. Preparar en la nube frases en español con voz sintética y mezclarlas con viento generado, a tres niveles de ruido.
2. Transcribirlas con el modelo de `mcc voice review`, con Whisper *small* y con Whisper *turbo*, los tres sobre sherpa-onnx.
3. Contar palabras mal, inventadas y perdidas, y el desvío de sus tiempos.
4. Instalar faster-whisper con Python 3.13 en un entorno aparte y repetir en el Mac.
5. En el Mac, transcribir los clips con voz de Miguel con los dos mejores.
6. Dejar a Miguel las dos transcripciones en un archivo local, sin nombre de modelo, para que marque errores.
7. Probar un clip con viento y sin voz, para ver qué se inventa cada uno.
8. Anotar cifras y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día. Umbral: 1 de cada 5 palabras mal como mucho, y menos de 1 minuto de cálculo por minuto de audio. Da el
visto bueno la PO.

## Acceptance Criteria

1. **Comparación:** Dar, por candidato y nivel de viento, el porcentaje de palabras mal, inventadas y perdidas.
   Verify: tabla en `docs/decisions.md`, entrada SP-8.
2. **Velocidad:** Dar el tiempo de cálculo por minuto de audio en el Mac y en la nube.
   Verify: tabla en `docs/decisions.md`, entrada SP-8.
3. **Tiempos por palabra:** Decir qué candidatos los dan y cuánto se desvían de los tiempos conocidos de la voz sintética.
   Verify: `docs/decisions.md`, entrada SP-8.
4. **Viento sin voz:** Decir qué escribe cada candidato cuando nadie habla y si un detector de voz previo lo evita.
   Verify: `docs/decisions.md`, entrada SP-8.
5. **Material real:** Dar el recuento de errores que marcó Miguel en un minuto suyo, sin copiar el texto.
   Verify: `docs/decisions.md`, entrada SP-8.
6. **Instalación:** Decir peso, dependencias, licencia y origen de cada modelo, con su SHA-256, y si se instala con Python 3.13.
   Verify: tabla en `docs/decisions.md`, entrada SP-8.
7. **Decisión:** Decir el motor y el modelo elegidos, y si la pila de la arquitectura cambia.
   Verify: `docs/decisions.md`, entrada SP-8, enlazada desde las Notes de la épica.
8. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-footage-editing/epic-footage-editing.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-8)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-8) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pila (extra `edit`)
- decisions — docs/decisions.md, «Historia 4.5» (sherpa-onnx, modelo con huella fija y descarga desde GitHub)
- research — docs/research/B-video-tools.md, sección 2
- docs — https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models (modelos)

## Notes

- Risk: bajo, porque sin transcripción el montaje sigue siendo posible con las puntuaciones y los fotogramas.
- **Lo que hace Miguel (menos de 15 minutos).**
  1. Tener en `Películas/mcc-pruebas` un clip de alrededor de un minuto en que se hable al aire libre. Es el de la historia 1.
  2. Abrir la sesión de Claude Code en el repositorio del Mac y dejar que instale lo necesario.
  3. Escuchar ese minuto con las dos transcripciones delante y marcar en el archivo las palabras mal.
  4. Decir en el chat cuántas marcó en cada una y cuál prefiere.
- Reglas de seguridad: el audio no sale del Mac y el texto no llega al modelo; solo los recuentos. Ningún servicio de pago interviene:
  ElevenLabs también transcribe, pero cobra y recibiría su voz.
- Medido el 2026-12-25: `huggingface.co` está bloqueado en las sesiones de nube. En las versiones de GitHub de sherpa-onnx están
  Whisper *small* (639 MB), Whisper *turbo* (564 MB) y el detector de voz Silero (0,6 MB). faster-whisper 1.2.1 pide ctranslate2,
  tokenizers, huggingface-hub, onnxruntime y PyAV; ctranslate2 4.9.5 tiene paquete para Python 3.13 en Mac.
- El registro de cambios de sherpa-onnx anuncia tiempos para Whisper. No se ha probado: lo comprueba el criterio 3.
- Assumption: a igual calidad gana sherpa-onnx, porque ya está en el proyecto y sus modelos se pueden bajar también desde la nube.
- La voz sintética sale de la caché ya pagada o de una voz local gratuita. No se pide ninguna toma nueva.
- El programa de prueba no entra en el repositorio; la entrada describe el método. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-8 anotado.
