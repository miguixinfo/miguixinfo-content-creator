---
title: "Mapa de migración del sistema actual"
template: arch-spine
label: "Architecture Spine companion"
version: 1.0.0
status: draft
created: "2026-12-23"
updated: "2026-12-23"
sources:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
---

# Mapa de migración del sistema actual

Complementa a la [arquitectura](arch-spine-content-creator.md#migración-sin-parar-la-publicación), que fija las
fases, los criterios de relevo y la vuelta atrás. Las rutas de la primera columna cuelgan de `/mnt/project-files/`.

## Dónde aterriza cada pieza

| Hoy (`/mnt/project-files/`) | Destino | Cambio |
|---|---|---|
| `estudio/voz.py` (`pedir`, `voz_eleven`) | `mcc.voice`: adaptador ElevenLabs, caché y cálculo de tiempos en `domain` | Se separa red, caché y cálculo. La clave no cambia (AD-16) |
| `estudio/voz.py` (`igualar`) | `mcc.media`: sonoridad | Mismo algoritmo |
| `estudio/voz.py` (`voz_c`) | No se migra | Voz descartada por Miguel; el puerto permite añadirla |
| `estudio/revisar_voz.py` | `mcc.voice`: adaptador `TakeReviewer` | Modelo descargado en `MCC_CACHE_DIR` con huella |
| `estudio/toma_limpia.sh` | `mcc voice take --max-takes 3` | La semilla queda en la toma |
| `estudio/montar.sh` | `mcc.studio` (ensamblado) y `mcc video render` | HTML desde plantilla; versión con procedencia |
| `estudio/motor.js` | `studio/engine/v1/` | Sin cambios visibles |
| `estudio/videos/_noche.js`, `_loteria.js` | `studio/pieces/` | Se declaran en `pieces`, sin `cat` |
| `estudio/fotos.sh`, `fotos.mjs` | `studio/scripts/sample-frames.mjs` y `mcc video frames` | Ruta de Chrome configurable |
| `estudio/preparar.sh` | `scripts/bootstrap.sh` y `mcc doctor` | Perfiles `core`, `studio`, `publish`, `edit`, `dashboard` |
| `estudio/assets/` | `gsap` desde npm; tipografía en `studio/assets/` | Comprobar licencia de la tipografía antes de versionarla |
| `estudio/videos/N.json`, `N.js` | `projects/<p>/videos/<id>/script.json` y `scenes.js` | Importador |
| `estudio/cache-voz/` | `shared/voice-cache/` | Copia literal |
| `cerebro/cerebro.py` | `mcc.brain` (`context`, `index`, `compare`, `grade`) | Mismos umbrales |
| `cerebro/plataformas`, `herramientas`, `plantillas`, nichos candidatos | `brain/` en git | Se revisan antes: sin datos de cuentas ni de claves |
| `cerebro/nichos/ciencia-espacio.md`, `aprendizajes/` | `projects/gravedad-opcional/brain/` | Ámbito de proyecto |
| `cerebro/videos/*.json` | `video.json`, publicación y mediciones | Se reparte en tres |
| `publicacion/publicar_instagram.py` | `mcc.publishing`: adaptador Instagram y reglas | Dos fases (AD-14) |
| `publicados-instagram.json`, `textos/` | `publications/<account_id>.json` | `enviado` pasa a `publishing` con `outcome: unknown` |
| `diario/cola.py`, `cola.json` | `mcc queue` | Hora con zona |
| `diario/medir.py` | `mcc metrics collect` | Mismas ventanas |
| `diario/RUTINA.md` | Skill `mcc-daily-routine`; límites a `account.yaml`, autorización y topes a `project.yaml`; calendario a `projects/<p>/calendar.yaml` | El texto queda para el criterio; los números, para el código |
