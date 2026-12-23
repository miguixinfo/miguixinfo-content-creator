---
id: 5
type: story
title: "Ningún medio ni secreto pasa de una PR"
parent: epic-repo-foundation
covers: ["E01-REQ-06", "E01-REQ-07"]
okrs: ["OKR-5"]
invariants: ["INV-1", "INV-2"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/research/C-storage-publish-trends.md
after: [4]
refined: true
hitl: true
risk: high
---

# Ningún medio ni secreto pasa de una PR

## Description

Un vídeo o una clave que llega a GitHub se queda en la historia aunque se borre después. Esta historia hace que `gate` lo
detecte y bloquee la integración.

- **Por contenido.** La guarda lee los primeros bytes de cada archivo. Un vídeo renombrado a `.txt` no pasa.
- **Toda la historia de la PR.** Un archivo añadido en un commit y borrado en el siguiente también falla.
- **Secretos.** Se usa el flujo `security.yml@v1` de la factory, que ejecuta gitleaks, Semgrep y Trivy.

**Qué hace Miguel:** comprobar en el repositorio de la factory que Settings → Actions → General → Access permite usar sus
flujos desde otros repositorios suyos. Sin eso, un repositorio privado no puede llamarlos.

## Requirements

- **E01-REQ-06 — Medios por contenido:** CUANDO la CI revisa una PR, la guarda de medios debe identificar los
  archivos por su contenido, no solo por su extensión.
- **E01-REQ-06.1 — Formatos:** La guarda debe reconocer vídeo, audio e imágenes de mapa de bits, y al menos los formatos que
  lista `.gitignore`.
- **E01-REQ-06.2 — Otros binarios:** SI un archivo binario no está en la lista cerrada de binarios permitidos, ENTONCES la
  guarda debe rechazarlo.
- **E01-REQ-06.3 — Tamaño:** SI un archivo supera 1 MB, ENTONCES la guarda debe rechazarlo.
- **E01-REQ-06.4 — Carpeta permitida:** DONDE un medio está en `tests/fixtures/media/`, la guarda debe aceptarlo hasta 1 MB.
- **E01-REQ-07 — Historial completo:** CUANDO la CI revisa una PR, las guardas de medios y secretos deben examinar
  todos sus commits.
- **E01-REQ-07.1 — Mensaje útil:** CUANDO la guarda rechaza un archivo, debe indicar su ruta, el commit y el motivo.
- **E01-REQ-07.2 — Integración en `main`:** CUANDO la CI se ejecuta en `main`, `media-guard` debe terminar bien sin nada que
  revisar.
- **E01-REQ-07.3 — Historia incompleta:** SI la guarda no puede leer todos los commits de la PR, ENTONCES debe fallar.

## Invariants & Boundaries

Binding invariants:

- `INV-1` — Medios fuera de git
- `INV-2` — Secretos fuera de git y del almacén
- Must not change: `security.yml` de la factory. Se llama con su etiqueta `v1`, sin copiarlo.
- Fuera de alcance: hooks locales (historia 6), y limpiar la historia de git si algo ya se subió.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-06, 06.1 | Cabeceras de cada formato en archivos `.txt` | Rechazo por contenido | Test con archivos sintéticos en un repositorio temporal |
| E01-REQ-06.2 | Binario desconocido, dentro y fuera de la lista | Aceptado y rechazado | Test unitario |
| E01-REQ-06.3 | Texto de más de 1 MB | Rechazo por tamaño | Test unitario |
| E01-REQ-06.4 | Medio pequeño en la carpeta permitida | Aceptado | Test unitario |
| E01-REQ-07 | Medio añadido en un commit y borrado en otro | Rechazo con ruta y commit | Test en un repositorio temporal |
| E01-REQ-07, INV-2 | Clave falsa en una PR de prueba | El trabajo `security` falla | PR de demostración, cerrada sin integrar |
| E01-REQ-07.2 | Evento `push` en `main` | Éxito, no omitido | Test y ejecución tras integrar |
| E01-REQ-07.3 | Clon con historia recortada | Fallo que lo explica | Test en un repositorio temporal |

Verify: Una PR de prueba con una cabecera MP4 en `notas.txt`, borrada en el segundo commit, deja `gate` en rojo y nombra el archivo y el commit.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (`media-guard`, `security` y fallo cerrado)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-27--ci-sin-medios-sin-red-y-sin-claves (AD-27)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-no-funcionales (NFR-10)
- research — docs/research/C-storage-publish-trends.md#keeping-media-out-of-git-layers
- flujo de seguridad — https://github.com/miguixinfo/miguixinfo-software-factory/blob/v1/.github/workflows/security.yml

## Notes

- Risk: alto, porque un fallo aquí publica contenido privado. Comprobación adicional: ejecutar la guarda sobre toda la
  historia actual del repositorio y pegar el resultado en la PR.
- Decision: 2026-12-23. La PR de demostración usa unas decenas de bytes con la cabecera de un MP4 y una clave inventada,
  nunca un medio ni una clave reales. Su rama se borra al terminar.
- Decision: 2026-12-23. Los tests construyen la clave falsa al ejecutarse, para no dejarla escrita en el repositorio.
- Assumption: Semgrep y gitleaks revisan también el código de BMAD en `_bmad/` y `.agents/skills/bmad-*`. Si dan avisos, se
  excluyen solo esas rutas, con el motivo escrito en el archivo de exclusión.
- Paso de Miguel: abrir o confirmar el acceso a los flujos de la factory. El agente le deja escrita la ruta exacta en la PR.
- Ficheros que crea: `scripts/media_guard.py`, su lista de binarios permitidos y sus tests, y `tests/fixtures/media/` vacía.
  Cambia `Makefile`, `factory.yml` y `.github/workflows/ci.yml` (trabajos `media-guard` y `security`, añadidos a `gate`).
- `make check` incluye `media-guard` y no incluye `security`, como fija la arquitectura.
- Definición de hecho: `make check` y `gate` en verde, y enlace a la PR de demostración en rojo.
