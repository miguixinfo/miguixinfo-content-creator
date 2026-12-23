---
id: 6
type: story
title: "Las guardas saltan antes del commit"
parent: epic-repo-foundation
covers: ["E01-REQ-08", "E01-REQ-09"]
okrs: []
invariants: ["INV-1", "INV-2"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/research/A-bmad-harness.md
after: [5]
refined: true
hitl: false
risk: medium
---

# Las guardas saltan antes del commit

## Description

La CI detecta un medio cuando ya está en GitHub. La primera barrera tiene que estar en la máquina, antes del commit.

- **Hooks de git, con lefthook.** Al crear un commit se ejecutan el formato y las guardas de medios y secretos. El mensaje
  se valida y, antes de subir, se ejecuta `make check`.
- **Hook del agente.** Claude Code no puede usar los atajos que se saltan esas guardas. Este hook ayuda; la garantía sigue
  en la CI, porque otros agentes no lo ejecutan (AD-24).

`make hooks` lo deja todo instalado con una sola orden.

## Requirements

- **E01-REQ-08 — Guardas locales:** CUANDO se crea un commit, los hooks locales deben ejecutar las guardas de medios
  y secretos.
- **E01-REQ-08.1 — Commit rechazado:** SI una guarda encuentra un medio o un secreto en lo preparado, ENTONCES el hook debe
  impedir el commit e indicar el archivo.
- **E01-REQ-08.2 — Herramienta ausente:** SI falta la herramienta de secretos, ENTONCES el hook debe impedir el commit e
  indicar cómo instalarla.
- **E01-REQ-08.3 — Mensaje:** SI el mensaje no sigue Conventional Commits, ENTONCES el hook debe rechazar el commit con un
  ejemplo válido.
- **E01-REQ-08.4 — Antes de subir:** CUANDO se sube una rama, el hook debe ejecutar `make check`.
- **E01-REQ-09 — Atajos prohibidos:** SI Claude Code intenta usar `git add -f` o `--no-verify`, ENTONCES el hook del
  agente debe bloquear la orden.
- **E01-REQ-09.1 — Subida forzada:** SI Claude Code intenta usar `git push --force`, ENTONCES el hook del agente debe bloquear
  la orden.
- **E01-REQ-09.2 — Variantes:** El hook del agente debe reconocer las formas cortas y largas de cada opción y las órdenes
  encadenadas.
- **E01-REQ-09.3 — Explicación:** CUANDO el hook del agente bloquea una orden, debe salir con código 2 y decir el motivo y la
  alternativa.
- **E01-REQ-09.4 — Órdenes legítimas:** CUANDO una orden no usa un atajo prohibido, el hook del agente debe permitirla.

## Invariants & Boundaries

Binding invariants:

- `INV-1` — Medios fuera de git
- `INV-2` — Secretos fuera de git y del almacén
- Must not change: las reglas de `scripts/media_guard.py`. El hook usa el mismo programa que la CI.
- Fuera de alcance: los bloqueos de `rclone` (E06), `library/raw/` (E07), API de publicación (E05) y MCP de pago (E09).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-08, 08.1 | Imagen sintética renombrada a `.md` y preparada | Commit rechazado, archivo nombrado | Test con un repositorio temporal y los hooks instalados |
| E01-REQ-08.1 | Clave falsa creada por el test | Commit rechazado | Igual |
| E01-REQ-08.2 | `PATH` sin la herramienta de secretos | Commit rechazado con instrucciones | Igual |
| E01-REQ-08.3 | Mensaje `cambios` | Commit rechazado con un ejemplo | Igual |
| E01-REQ-08.4 | Configuración de `pre-push` | Llama a `make check` | Test que lee la configuración |
| E01-REQ-09, 09.1, 09.2 | `git add -f`, `git add --force`, `git commit -n`, `cd x && git commit --no-verify`, `git push -f` | Código 2 en todas | Test con una tabla de órdenes |
| E01-REQ-09.3 | Cualquiera de las anteriores | Motivo y alternativa en el mensaje | Test |
| E01-REQ-09.4 | `git add archivo.md`, `git commit -m "docs: usa --force"` | Permitidas | Test |

Verify: Tras `make hooks`, en una rama local: preparar un PNG renombrado a `.md` y ejecutar `git commit` falla y nombra el archivo; pasar `git commit --no-verify` al hook del agente devuelve código 2 con el motivo.

## References

- parent — docs/initiative-content-creator/tickets/epic-repo-foundation/epic-repo-foundation.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-24--un-arnés-portable-y-una-capa-fina-de-claude (AD-24)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (hooks locales)
- research — docs/research/A-bmad-harness.md#3-claude-code-extensibility

## Notes

- Decision: 2026-12-23. Si falta la herramienta de secretos, el commit falla. La plantilla de la factory lo deja pasar con
  un aviso, y aquí E01-REQ-08 pide ejecutar la guarda siempre.
- Assumption: `git push --force-with-lease` no se bloquea, porque AD-24 nombra solo `push --force`.
- Assumption: el hook del agente usa solo la biblioteca estándar de Python, para que funcione antes de instalar nada.
- Assumption: gitleaks se puede instalar en el contenedor de la nube con una versión fijada. Si el proxy lo impide, hay que
  decirlo en la PR y parar: los agentes de la nube no podrían crear commits.
- El formateador `prettier` que cita la arquitectura llega con la primera carpeta de Node (E04).
- Ficheros que crea: `lefthook.yml`, `.claude/settings.json`, `.claude/hooks/` con el programa y sus tests en `tests/`.
  Cambia `Makefile` (objetivo `hooks`), `README.md` y `AGENTS.md`.
- Dependencia que justifica: lefthook, solo en desarrollo.
- Definición de hecho: `make hooks`, `make check` y `gate` en verde.
