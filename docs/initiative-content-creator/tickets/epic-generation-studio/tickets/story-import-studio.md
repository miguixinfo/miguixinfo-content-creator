---
id: 9
type: story
title: "El estudio actual entra completo y rehace dos vídeos sin gastar"
parent: epic-generation-studio
covers: ["E04-REQ-01"]
okrs: ["OKR-1"]
invariants: ["INV-2", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: [5, 8, "2.9"]
refined: true
hitl: false
risk: high
---

# El estudio actual entra completo y rehace dos vídeos sin gastar

## Description

El estudio actual guarda guiones, escenas, recursos y voces pagadas en `/mnt/project-files/estudio/`. Esta historia los
lleva al almacén y demuestra que el sistema nuevo produce lo mismo que el antiguo, sin gastar un crédito.

- **Importar con informe.** `mcc migrate studio` copia cada pieza a su destino y dice qué ha hecho con cada archivo.
- **Rehacer dos vídeos.** «La luna llena más grande desde 2018» y «Los números de la Lotería no van pintados», ya
  publicados, se producen otra vez desde el repositorio.
- **No molestar.** La rutina diaria sigue usando su carpeta. Los vídeos rehechos se hacen en un almacén de prueba.

Con esto se cumple el criterio 2 del relevo.

## Requirements

- **E04-REQ-01 (OKR-1) — Migración del estudio:** CUANDO se migra el estudio actual, `mcc` debe listar cada guion, escena,
  recurso y audio guardado con su destino o el motivo de su exclusión.
- **E04-REQ-01.1 — Nada sin nombrar:** SI hay un archivo que `mcc` no conoce, ENTONCES el informe debe listarlo como
  excluido con su motivo.
- **E04-REQ-01.2 — Voces intactas:** CUANDO se copia un audio guardado, `mcc` debe conservar su nombre y sus bytes, lo use
  o no un guion.
- **E04-REQ-01.3 — Mismo gasto cero:** CUANDO se pide la voz de un guion importado cuyo audio está guardado, `mcc` debe
  estimar 0 créditos.
- **E04-REQ-01.4 — Solo lectura:** `mcc migrate studio` nunca debe escribir en la carpeta de origen.
- **E04-REQ-01.5 — Repetible:** CUANDO se repite la importación sin cambios en el origen, `mcc` debe responder con
  `data.changed: false`.
- **E04-REQ-01.6 — Respeto a lo nuevo:** SI un guion o una escena ya está en el almacén con otro contenido, ENTONCES la
  importación debe dejarlo como está y nombrarlo en el informe.
- **E04-REQ-01.7 — Estado sin cambios:** La importación nunca debe cambiar el estado, los renders ni la aprobación de un
  vídeo.
- **E04-REQ-01.8 — Guion sin ficha:** SI un guion no corresponde a ningún vídeo importado, ENTONCES `mcc` debe crear su
  vídeo en `idea`.
- **E04-REQ-01.9 — Ensayo:** DONDE se usa `--dry-run`, `mcc` debe dar el mismo informe sin escribir.
- **E04-REQ-01.10 — Vídeo rehecho:** CUANDO se rehace un vídeo publicado con sus entradas importadas, `mcc` debe producir
  un render que dure lo mismo que el original, con un fotograma de margen.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus valores,
  en el repositorio, los manifiestos y los registros.
- **INV-2.7 — Contenido sospechoso:** SI un guion o una escena contiene algo con forma de credencial, ENTONCES `mcc` debe
  excluirlo sin repetir el valor.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: ningún archivo de `/mnt/project-files/` ajeno al almacén nuevo, ni las tareas programadas, ni la cola
  actual.
- Must not change: el almacén real al rehacer. Un render final nuevo devolvería a `review` un vídeo aprobado (historia 2.7).
- Reglas de seguridad: la carpeta antigua es de solo lectura. Se leen carpetas concretas de `estudio/`, sin recorrer el
  montaje. No se ejecuta ningún script de allí. Ningún guion, escena, audio ni vídeo real entra en git.
- Gasto: cero. El proyecto de prueba no tiene tope, así que una voz que no esté guardada se rechaza con código 6 y no se paga.
- Fuera de alcance: publicaciones y cola (E05), cerebro (E03) y el relevo (E05).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-01 | Carpeta sintética con guion, escena, recurso y dos audios | Una línea por archivo, con destino o motivo | Test de CLI |
| E04-REQ-01.1 | Un archivo inesperado y un JSON roto | Los dos en el informe; lo demás entra | Test de CLI |
| E04-REQ-01.2 | Un audio que ningún guion usa | Copiado con la misma huella | Test de integración |
| E04-REQ-01.3 | Guion importado, sin `--execute` | 0 créditos y todos los párrafos guardados | Test de CLI |
| E04-REQ-01.4 | Origen de solo lectura | Termina bien; mismas huellas | Test de integración |
| E04-REQ-01.5 | Segunda ejecución | `changed: false`; almacén sin cambios | Test de CLI |
| E04-REQ-01.6 | Escena cambiada en el almacén entre dos importaciones | Se conserva y sale en el informe | Test de integración |
| E04-REQ-01.7 | Guion de un vídeo `approved` | `video.json` con la misma huella | Test de integración |
| E04-REQ-01.8 | Guion sin ficha | Vídeo nuevo en `idea`, con guion y escenas | Test de CLI |
| E04-REQ-01.9 | `--dry-run` | Mismo informe; almacén sin cambios | Test de CLI |
| E04-REQ-01.10 | Los dos vídeos publicados, en un almacén de prueba | 850 y 652 fotogramas, con uno de margen; 0 créditos | Comprobación local, pegada en la PR |
| INV-2, 2.7 | Guion sintético con una clave falsa | Excluido; el valor no sale en ninguna parte | Test que lo busca |
| INV-13 | Dos proyectos en el almacén | El ajeno, con las mismas huellas | Test de integración |
| INV-11 | `migrate studio` | Sobre válido y código de salida | Test de CLI común |

Verify: Los dos vídeos rehechos gastan 0 créditos y duran lo mismo que los originales, con un fotograma de margen.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#migración-sin-parar-la-publicación (fase 2 y criterio 2)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-28--absorber-primero-mejorar-después-adopted (AD-28) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-16--la-caché-de-voz-y-los-tiempos-son-contratos-congelados (AD-16)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#vídeo-generado-e04
- decisions — docs/decisions.md, «Historia 2.9» (importar el sistema antiguo)

## Notes

- Risk: alto, porque de aquí depende dejar el sistema que publica cada día. Comprobación adicional: la PR incluye el
  informe de un `--dry-run` sobre la carpeta real y las huellas de `estudio/` antes y después.
- Medido el 2026-12-24, solo leyendo. Hay 9 guiones y 50 audios. Los guiones 10, 11, 12, 20, 21 y 22 tienen su voz
  guardada; 2, 3 y `venus-largo`, no. Los otros 44 audios no los usa ningún guion actual y se copian igual, porque están
  pagados.
- Se rehacen el guion 20 (28,333 s, Fernando, sin piezas) y el 11 (21,733 s, Tony, con la pieza de lotería). Cubren las
  dos voces y las dos formas de escribir escenas. El original del 11 es
  `loteria-navidad-2026/2-las-bolas-de-la-loteria-v2.mp4`.
- La igualdad exigida es la duración. El volumen cambia a propósito (historia 8), así que los archivos no tendrán la misma
  huella.
- Las hojas de fotogramas de los dos vídeos las revisa el agente, comparándolas con el MP4 original.
- Assumption: `mcc migrate studio --from <carpeta antigua>` es una orden aparte de `migrate legacy`, con sus mismas
  guardas. Así se puede repetir la importación diaria de publicados sin volver a recorrer el estudio. El arquitecto la
  confirma.
- Assumption: un guion se une a su vídeo por el título normalizado. «¿No te ha tocado el Gordo? Era casi imposible» y
  «¿Hay números con más suerte en el Gordo?» no coinciden con su ficha: van en una tabla fija del importador, que se borra
  tras el relevo.
- Assumption: el vídeo de un guion sin ficha se fecha con el día en que se importa por primera vez y su nombre corto lleva
  el número del guion, porque el 2 y el 21 tienen el mismo título. `legacy.source` lo identifica al repetir la
  importación.
- Assumption: `N.js` se excluye si existe `N.body.js`, porque sale de unirlo con su pieza. `21.js` es igual a `2.js` y se
  copia a los dos vídeos.
- Assumption: quedan fuera, con su motivo, `videos/1-index.html` (anterior al motor), la voz C, `gsap.min.js` (viene de
  npm) y los scripts, el motor y las piezas, que ya están en el repositorio.
- Assumption: `f.woff2` va a `library/assets/` del proyecto. Su licencia es SIL Open Font 1.1 (historia 6).
- Assumption: los capítulos de `venus-largo` se juntan en una sola lista de párrafos, en orden, porque las escenas usan el
  número de frase. Es `16:9`; el resto, `9:16`.
- Tamaño: unas 700 líneas con tests. Primero leer y clasificar, después copiar y por último rehacer los dos vídeos.
- Los tests usan un estudio sintético, sin copiar datos reales.
- Ficheros que crea: el importador del estudio y sus tests en `src/mcc/migration/`. Cambia
  `src/mcc/workspace/adoption_api.py` y el cableado de `cli`.
- Definición de hecho: `make check` y `gate` en verde, informe de la importación real en la PR y las dos duraciones medidas.
