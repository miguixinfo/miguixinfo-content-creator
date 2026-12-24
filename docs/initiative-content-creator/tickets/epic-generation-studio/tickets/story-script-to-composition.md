---
id: 6
type: story
title: "Un guion se convierte en una composición vertical u horizontal"
parent: epic-generation-studio
covers: ["E04-REQ-06", "E04-REQ-07"]
okrs: ["OKR-2"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 4]
refined: true
hitl: false
risk: medium
---

# Un guion se convierte en una composición vertical u horizontal

## Description

Con la voz y sus tiempos, el agente escribe las escenas y el motor las convierte en una animación con subtítulos. Hoy el motor
y las piezas comunes viven en la carpeta compartida y se unen a mano.

- **El motor entra en git.** `studio/` guarda el motor `v1`, las piezas de noche y lotería y la plantilla. Se ven como hoy.
- **Las escenas se quedan en el almacén.** Cada vídeo declara su motor y sus piezas. Un segundo proyecto no necesita
  cambiar el repositorio (OKR-2).
- **Montar.** `mcc video compose` une guion, tiempos, piezas y escenas en disco local, y devuelve la huella de esa
  composición.

## Requirements

- **E04-REQ-06 — Subtítulos sincronizados:** DONDE la voz incluye tiempos por palabra, el estudio debe usarlos en los
  subtítulos.
- **E04-REQ-06.1 — Sin tiempos por palabra:** DONDE la voz solo incluye tiempos por frase, el estudio debe repartir las
  palabras según su longitud.
- **E04-REQ-06.2 — Texto sin riesgo:** `mcc` debe insertar el texto del guion como dato, de modo que nunca se ejecute como
  código.
- **E04-REQ-07 — Formatos:** El estudio debe producir vídeo vertical de 1080x1920 y horizontal de 1920x1080.
- **E04-REQ-07.1 — Formato del guion:** CUANDO se monta una composición, `mcc` debe usar el formato y la cadencia que declara
  `script.json`.
- **E04-REQ-07.2 — Formato contradictorio:** SI el formato del guion no es el de `video.json`, ENTONCES `mcc` debe salir
  con código 3.
- **E04-REQ-07.3 — Piezas declaradas:** SI el guion declara un motor o una pieza que no existe, ENTONCES `mcc` debe salir con
  código 3 y listar los disponibles.
- **E04-REQ-07.4 — Lo que falta:** SI faltan las escenas, los tiempos, el audio o la tipografía, ENTONCES `mcc` debe salir con
  código 3 y nombrar el archivo.
- **E04-REQ-07.5 — Tiempos de otro guion:** SI los tiempos no corresponden al texto actual del guion, ENTONCES `mcc` debe
  rechazar la composición.
- **E04-REQ-07.6 — Huella:** CUANDO se monta una composición, `mcc` debe devolver una huella que cambie si cambia
  cualquiera de sus entradas.
- **E04-REQ-07.7 — Mismo aspecto:** El motor `v1` debe dibujar los mismos fotogramas que el motor actual con la misma
  composición.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el aspecto del motor ni de las piezas. Un cambio visible es el motor `v2` (AD-17).
- Must not change: guion, escenas, tiempos y audio del vídeo. Montar solo los lee.
- Reglas de seguridad: se trabaja en `MCC_SCRATCH_DIR`. De `/mnt/project-files/estudio/` se leen solo `motor.js`,
  `_noche.js` y `_loteria.js` para copiarlos; no se ejecuta nada allí. Ningún guion ni escena real entra en git. No hay
  gasto.
- Fuera de alcance: hoja de fotogramas (historia 7), render (historia 8) e importar guiones y escenas (historia 9).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-06 | Dos frases con tiempos por palabra | Cada palabra cambia de color en su segundo y no antes | Test en Chrome que anota el texto dibujado |
| E04-REQ-06.1 | Las mismas sin tiempos por palabra | Todas las palabras salen dentro de su frase | Test en Chrome |
| E04-REQ-06.2 | Frase con `</script>` y comillas | Se dibuja tal cual; nada se ejecuta | Test en Chrome |
| E04-REQ-07, 07.1 | Composición de 2 s en `9:16` y en `16:9` | Lienzo de 1080x1920 y de 1920x1080 | Test en Chrome |
| E04-REQ-07.2 | Guion `16:9` en un vídeo `9:16` | Código 3 | Test de CLI |
| E04-REQ-07.3 | Motor `v9`; pieza `playa` | Código 3 con los disponibles | Test de CLI por caso |
| E04-REQ-07.4 | Quitar cada archivo | Código 3 con su nombre | Test de CLI por caso |
| E04-REQ-07.5 | Cambiar una palabra tras la voz | Rechazo | Test de CLI |
| E04-REQ-07.6 | Repetir; cambiar guion, escena, audio, pieza y tipografía | Misma huella; huella distinta en cada caso | Test por caso |
| E04-REQ-07.7 | Una composición con el motor actual y con `v1` | Mismos fotogramas en 5 segundos elegidos | Comprobación local, pegada en la PR |
| INV-13 | Vídeo de A con `--project B` | Código 4, sin cambios | Test de CLI |
| INV-11 | `video compose` | Sobre válido y código de salida | Test de CLI común |

Verify: Una composición sintética de 2 segundos se monta en 1080x1920 y en 1920x1080, con cada palabra a su tiempo.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-17--el-motor-va-en-git-las-escenas-de-cada-vídeo-en-el-almacén (AD-17)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-26--paquetes-node-independientes (AD-26)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#vídeo-generado-e04 (pasos 3 y 4) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (trabajo `studio`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#vídeo-generado-e04
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`motor.js`, piezas y `montar.sh`)
- decisions — docs/decisions.md, SP-4

## Notes

- Tamaño: unas 700 líneas propias, sin contar el motor, las piezas ni `package-lock.json`. Orden de construcción:
  1. `studio/` con motor, piezas, plantilla, `package.json` y su `AGENTS.md`.
  2. El montaje y la huella en `mcc.studio`, con `mcc video compose`.
  3. Las pruebas en Chrome, el trabajo `studio` de la CI y las comprobaciones de `mcc doctor --profile studio`.
- El motor y las piezas se copian byte a byte y se excluyen del formateador. La PR lo dice, para revisar solo lo nuevo.
- Assumption: `mcc video compose` no estaba en contracts-outline.md. Solo escribe en la carpeta de trabajo, así que actúa sin
  `--execute`. El arquitecto confirma el nombre.
- OQ-16 tiene respuesta: la cabecera de `f.woff2` dice Bricolage Grotesque, con licencia SIL Open Font 1.1. Se puede usar.
- Assumption: la tipografía por defecto sale de npm (`@fontsource-variable/bricolage-grotesque`, OFL-1.1), así un proyecto
  nuevo no la aporta y no entra un binario en git. Si `library/assets/` del proyecto trae la suya, manda esa:
  @gravedad.opcional conserva su archivo exacto.
- Versiones fijadas: `hyperframes` 0.10.59, `gsap` 3.15.0 y el `puppeteer-core` que HyperFrames ya trae. GSAP tiene
  licencia propia, gratuita: se instala desde npm y no se copia al repositorio.
- Node (22.19 o más), Chrome y `studio/node_modules` no se suponen: `mcc doctor --profile studio` los comprueba. Chrome se
  busca en `MCC_CHROME_PATH` y después en los sitios habituales. Si falta algo, código 7.
- `mcc.workspace` ya define el grupo `mcc video`. `cli` le añade las órdenes de `mcc.studio`; ningún módulo importa a otro
  superior.
- Esta historia permite cambiar rutas protegidas: `.github/workflows/ci.yml` (trabajo `studio`, también en `gate`) y
  `factory.yml` (componente `studio`). Necesitan la aprobación de Miguel. Desde su integración, `studio/engine/v1/` queda
  protegida.
- Código nuevo: `COMPOSITION_INVALID` (3).
- Ficheros que crea: `studio/` y `src/mcc/studio/`. Cambia el cableado de `cli`, `scripts/bootstrap.sh`, `Makefile` y
  `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde, con el trabajo `studio` dentro de `gate`.
