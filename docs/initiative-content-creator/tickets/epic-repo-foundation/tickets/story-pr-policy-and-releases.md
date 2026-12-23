---
id: 7
type: story
title: "Cada PR cita su historia y las versiones salen solas"
parent: epic-repo-foundation
covers: ["E01-REQ-10", "E01-REQ-11"]
okrs: ["OKR-1"]
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
after: [2, 5]
refined: true
hitl: true
risk: medium
---

# Cada PR cita su historia y las versiones salen solas

## Description

Cada cambio debe poder rastrearse hasta una historia, y cada versión debe salir sin trabajo manual. La nube y el Mac usarán
el repositorio en una etiqueta de versión, así que el relevo de la rutina (OKR-1) depende de que las etiquetas existan.

- **Política de PR.** El trabajo `pr-policy` exige una historia que exista y un título en Conventional Commits.
- **Versiones.** release-please mantiene abierta una PR con la próxima versión y su registro de cambios.

**Qué hace Miguel:** activar en Settings → Actions → General que Actions pueda crear PR, intentar proteger `main` con `gate`
como único check requerido y decir si su plan lo permite (OQ-3).

## Requirements

- **E01-REQ-10 — Una historia por PR:** SI una PR no identifica su historia y no es de versión ni de dependencias,
  ENTONCES `gate` debe fallar.
- **E01-REQ-10.1 — Historia inexistente:** SI la PR cita una historia cuyo archivo no existe en `docs/`, ENTONCES `gate` debe
  fallar y nombrar la ruta.
- **E01-REQ-10.2 — Título:** SI el título de la PR no sigue Conventional Commits, ENTONCES `gate` debe fallar con un ejemplo
  válido.
- **E01-REQ-10.3 — Excepción estrecha:** SI una PR tiene nombre de rama de versión o de dependencias pero no la abrió el robot
  correspondiente, ENTONCES `pr-policy` debe exigir la historia.
- **E01-REQ-10.4 — Edición:** CUANDO se edita el título o el texto de una PR, la CI debe volver a comprobar la política.
- **E01-REQ-11 (OKR-1) — Versiones:** CUANDO se integra un cambio en `main`, release-please debe actualizar la propuesta de
  versión y su registro de cambios.
- **E01-REQ-11.1 — Una sola versión:** CUANDO release-please propone una versión, la propuesta debe actualizar la versión del
  paquete Python de modo que `uv sync --locked` siga terminando bien.
- **E01-REQ-11.2 — Etiqueta:** CUANDO se integra la PR de versión, release-please debe crear la etiqueta y la publicación en
  GitHub.

## Invariants & Boundaries

Binding invariants:

- Ninguno propio; se aplican los de la constitución.
- Must not change: las reglas de `gate`. `pr-policy` se suma como un trabajo más y en `main` termina bien sin revisar nada.
- Fuera de alcance: publicar paquetes, desplegar, y crear las issues de cada historia.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-10 | Texto de PR sin historia | Fallo con instrucciones | Test unitario con datos de PR de ejemplo |
| E01-REQ-10.1 | Ruta a una historia que no existe | Fallo que la nombra | Test unitario |
| E01-REQ-10.2 | Título `cambios varios` | Fallo con un ejemplo | Test unitario |
| E01-REQ-10.3 | Rama con nombre de versión y autor humano | Exige historia | Test unitario |
| E01-REQ-10.4 | Eventos de PR en `ci.yml` | Incluyen la edición | Test sobre el YAML |
| E01-REQ-11 | Integrar un `feat:` | PR de versión con el cambio en el registro | Observación en GitHub, enlazada en la PR |
| E01-REQ-11.1 | Rama de la PR de versión | `uv sync --locked` con código 0 | `gate` de esa PR |
| E01-REQ-11.2 | Integrar la PR de versión | Etiqueta y publicación creadas | Observación en GitHub |

Verify: Una PR sin historia queda en rojo; tras integrar un `feat:` aparece la PR de versión con ese cambio en el registro.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (`pr-policy`, entrega y `gate`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#convenciones-de-consistencia (ramas y commits)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-2 y OQ-3)
- flujo de versiones de la factory — https://github.com/miguixinfo/miguixinfo-software-factory/blob/main/template/.github/workflows/release.yml

## Notes

- Pasos de Miguel: activar el permiso de Actions para crear PR; intentar la protección de `main`; contestar OQ-3. El agente
  le deja las rutas exactas en la PR. Si no contesta, vale el valor de trabajo: CI y hooks, sin bloqueo del servidor.
- Open question: OQ-3, ¿permite el plan de GitHub exigir `gate` en un repositorio privado? El README de la factory dice que
  en una cuenta Free no se aplica. La cierra Miguel.
- Assumption: una PR que abre release-please con el permiso normal de Actions no lanza la CI, así que `gate` no aparece hasta
  que alguien la cierra y la vuelve a abrir. Hay que comprobarlo. Valor de trabajo: lo hace la PO, sin crear otra
  credencial.
- Assumption: `uv.lock` guarda también la versión del paquete, y release-please tiene que actualizarla ahí. Hay que
  comprobarlo.
- Assumption: la PR identifica su historia con la ruta de su archivo `story-*.md`, `spike-*.md` o `bug-*.md`.
- Ficheros que crea: `scripts/check_pr.py`, `.github/pull_request_template.md`, `.github/dependabot.yml`,
  `.github/workflows/release.yml`, `release-please-config.json` y `.release-please-manifest.json`. Cambia
  `.github/workflows/ci.yml` (trabajo `pr-policy`, añadido a `gate`), `factory.yml` y `AGENTS.md`.
- Definición de hecho: `make check` y `gate` en verde, y enlace a la primera PR de versión.
