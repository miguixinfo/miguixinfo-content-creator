---
id: 5
type: story
title: "Una copia cortada sigue donde estaba"
parent: epic-cloud-sync
covers: ["E06-REQ-07", "E06-REQ-08", "E06-REQ-09"]
okrs: []
invariants: ["INV-2", "INV-11", "INV-12", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [3, 4]
refined: true
hitl: true
risk: medium
---

# Una copia cortada sigue donde estaba

## Description

Mover varios GB tarda, y por el camino se cae la red, se llena Drive o se cierra el Mac. Nada de eso debe dejar un archivo a medias
ni obligar a empezar de nuevo.

- **Seguir.** Repetir la orden copia solo lo que falta.
- **Esperar.** Un proyecto con un render en marcha no se sincroniza.
- **Parar a tiempo.** Si no hay espacio o se agota la cuota, la copia se detiene y lista lo pendiente.
- **Estrenar.** Con todo probado en local, se hace el primer viaje real de un proyecto entre la nube y el Mac.

Miguel hace ese viaje en su Mac, en menos de 15 minutos. Los pasos están en las Notes.

## Requirements

- **E06-REQ-07 — Copia interrumpida:** CUANDO se repite una copia interrumpida, `mcc` debe transferir solo los archivos
  que faltan.
- **E06-REQ-07.1 — Corte de red:** SI la nube deja de responder durante una copia, ENTONCES `mcc` debe salir con código 8,
  `retryable: true` y la lista de pendientes.
- **E06-REQ-07.2 — Sin restos a la vista:** SI el proceso muere durante una copia, ENTONCES ningún archivo incompleto debe quedar con
  su nombre final.
- **E06-REQ-07.3 — Limpiar lo propio:** CUANDO empieza una copia confirmada, `mcc` debe quitar solo los temporales que dejó otra
  copia suya ya muerta.
- **E06-REQ-07.4 — Corte al reemplazar:** SI el corte ocurre después de apartar la versión anterior en la nube, ENTONCES repetir
  `push` debe subir la nueva.
- **E06-REQ-07.5 — Una a la vez:** SI otra copia del mismo proyecto está en marcha en la máquina, ENTONCES `mcc` debe salir con
  código 5 sin copiar.
- **E06-REQ-07.6 — Avance:** MIENTRAS copia, `mcc` debe escribir en stderr los archivos y bytes completados.
- **E06-REQ-08 — Proyecto ocupado:** MIENTRAS se escribe un render del proyecto, `mcc` debe rechazar su sincronización.
- **E06-REQ-08.1 — Qué responde:** SI el proyecto está ocupado, ENTONCES `push` y `pull` deben salir con código 5,
  `retryable: true` y el vídeo que se está renderizando.
- **E06-REQ-08.2 — Render en otra máquina:** SI un vídeo está en `render` sin un proceso en esta máquina, ENTONCES `mcc` debe copiar
  los demás vídeos y dejar ese para después con un aviso.
- **E06-REQ-08.3 — Render que empieza a mitad:** SI empieza un render durante la copia, ENTONCES `mcc` debe dejar pendiente ese
  vídeo sin detener el render.
- **E06-REQ-09 — Límite de la nube:** SI la nube rechaza una copia por espacio o cuota, ENTONCES `mcc` debe detenerse y
  listar lo pendiente.
- **E06-REQ-09.1 — Antes de empezar:** SI lo que hay que copiar no cabe en el espacio libre del destino, ENTONCES `mcc` debe
  rechazar la copia antes de transferir.
- **E06-REQ-09.2 — Sin insistir:** SI el fallo es de espacio o cuota, ENTONCES `mcc` debe responder `retryable: false` y el
  motivo.
- **E06-REQ-09.3 — Disco local lleno:** SI el disco local se llena durante un `pull`, ENTONCES `mcc` debe conservar los archivos
  anteriores y listar lo pendiente.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus valores, en
  el repositorio, los manifiestos y los registros.
- **INV-12 — Sincronizar no borra:** `push` y `pull` nunca deben borrar un archivo en ningún extremo.
  SI Miguel no ha confirmado la lista exacta en esa ejecución, ENTONCES `mcc` debe rechazar quitar un archivo de la nube.
- **INV-12.1 — Viaje real:** CUANDO un proyecto se sube desde la nube y se baja en el Mac, las huellas de todos sus archivos deben
  ser iguales en los dos.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-11` — Todo por la CLI
- `INV-12` — Sincronizar no borra
- `INV-13` — Proyectos aislados
- Must not change: el turno con el que `mcc video render` evita dos renders del mismo vídeo. Sincronizar lo consulta y no lo retiene.
- Must not change: la publicación diaria. El viaje real usa un proyecto de prueba, no @gravedad.opcional.
- Reglas de seguridad: ninguna prueba automática llega a Drive. El viaje real solo se hace con Miguel delante, después de enseñarle
  el plan, y con `--execute`.
- Fuera de alcance: seguir un archivo por la mitad (se vuelve a subir entero), limitar la velocidad y sincronizar sola cada día.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E06-REQ-07 | Corte tras 4 de 10 archivos, en cada dirección; se repite | La segunda vez transfiere 6 | Test de integración que cuenta |
| E06-REQ-07 | Corte antes de anotar la base | Lo ya copiado se reconoce por su huella | Test de integración |
| E06-REQ-07.1 | Red cortada en el quinto archivo | Código 8, `retryable: true` y 6 pendientes | Test con backend que falla |
| E06-REQ-07.2, 07.3 | `kill -9` a mitad de un archivo; temporal ajeno al lado | Nombre final ausente o anterior; al repetir, solo sigue el ajeno | Test con proceso matado |
| E06-REQ-07.4 | Nube con la versión en `_versions/` y sin el archivo | `push` sube la nueva | Test de integración |
| E06-REQ-07.5 | Dos `push` a la vez del mismo proyecto; de dos proyectos | Uno con código 5; los dos terminan | Test con dos procesos |
| E06-REQ-07.6 | Copia de tres archivos | Líneas de progreso en stderr; un solo JSON en stdout | Test de CLI |
| E06-REQ-08, 08.1 | Turno de render cogido por otro proceso | Código 5 y el vídeo; 0 archivos copiados | Test con dos procesos |
| E06-REQ-08.2 | `video.json` en `render` sin turno cogido | Aviso; ese vídeo sin copiar y los demás sí | Test de CLI |
| E06-REQ-08.3 | Render que empieza tras el primer archivo | El render acaba; su vídeo queda pendiente | Test con dos procesos |
| E06-REQ-09, 09.2 | Respuesta de espacio lleno y de límite diario en el quinto archivo | Código 8, motivo, 6 pendientes y ninguna subida más | Test por caso con rclone falso |
| E06-REQ-09.1 | Espacio libre menor que el plan, en cada dirección | Rechazo; 0 archivos copiados | Test de CLI |
| E06-REQ-09.3 | Disco local lleno en el tercer archivo | Los anteriores, enteros; lista de pendientes | Test de integración |
| INV-2 | Error de rclone con un token falso en el texto | El token no sale en ninguna parte | Test que lo busca |
| INV-12, INV-13 | Cada corte anterior, con dos proyectos | Nada desaparece; el otro proyecto no cambia | Test que compara huellas |
| INV-12.1 | Proyecto de prueba, de la nube al Mac | Las dos listas de huellas, iguales | Comprobación con Miguel, pegada en la PR |
| INV-11 | `push` y `pull` en cada fallo | Sobre válido y código de salida | Test de CLI común |

Verify: Cortar una copia a la mitad y repetirla transfiere solo los archivos que faltaban.

## References

- parent — docs/initiative-content-creator/tickets/epic-cloud-sync/epic-cloud-sync.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#requisitos-de-e06-cap-3 y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#riesgos (Drive no es una copia de seguridad)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-12--sincronizar-es-copiar-con-detección-de-conflictos (AD-12) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-18--renderizar-en-disco-local-versiones-inmutables-con-procedencia (AD-18)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#entornos (la nube y el Mac)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sobre-de-la-cli-e01 (progreso y `retryable`)
- decisions — docs/decisions.md, SP-5 (lo escribe la historia 1), SP-13 y «Historia 4.8» (restos de un render matado)

## Notes

- Risk: medio, porque un corte mal resuelto repite trabajo, pero lo comprobado en la historia 3 impide dar por bueno un archivo
  incompleto. Comprobación adicional: matar la copia en 20 momentos al azar y comparar huellas al terminar la siguiente.
- Tamaño: unas 600 líneas con tests, en una PR, y una segunda PR solo con la guía y el resultado del viaje real. Así la espera a Miguel
  no detiene el código.
- **Lo que hace Miguel (menos de 15 minutos).** Antes, el agente deja subido el proyecto de prueba desde la nube y el
  repositorio preparado en el Mac con `scripts/bootstrap.sh`, en una sesión que abre Miguel.
  1. En el Mac, pegar `mcc doctor --profile sync` y ver que todo sale bien.
  2. Pegar la orden de `pull` sin confirmar y leer el plan: qué archivos y cuánto ocupan.
  3. Repetirla con `--execute` y abrir el vídeo.
  4. Mirar en Drive, desde el móvil, que la carpeta está y que no está compartida con nadie.
- Assumption: si Miguel no tiene el Mac a mano, el viaje se hace entre dos sesiones de nube con almacenes distintos y su comprobación
  en el Mac queda como pendiente de la épica. La PO decide si basta para cerrarla.
- Reanudar no depende de un diario de la copia. La base se anota archivo a archivo, ya comprobado, y lo que se copió sin llegar a
  anotarse se reconoce porque su huella coincide.
- El render en marcha se reconoce por su turno (`render-<video_id>`), que hoy solo conoce `mcc.studio`. `mcc.workspace.api` gana una
  consulta que diga qué vídeos lo tienen cogido, porque `storage` no puede importar `studio`.
- Ese turno es de una máquina. En otra solo se ve `status: render`, que también queda así cuando un render muere (historia 4.8). Por
  eso no bloquea el proyecto entero. El turno de render se consulta al empezar y antes de cada vídeo.
- Los temporales propios están en `.mcc/incoming/<request_id>/` y junto al destino, con un prefijo que solo usa `mcc sync`. Quitar un
  temporal propio no es borrar un archivo del almacén; nada de `_versions/` se toca. En un almacén compartido por varias sesiones de
  nube, solo se quitan los de esta máquina.
- Espacio: antes de copiar se consulta `rclone about` y el disco local, contando que un reemplazo ocupa dos veces. Si la nube no lo
  dice, se avisa y se sigue. `--drive-stop-on-upload-limit` detiene la copia en el límite diario.
- La guía `docs/sync-guide.md` explica en una página: ver, subir, bajar y resolver; que **Drive no es una copia de seguridad** y los
  originales necesitan otra; que `_versions/` ocupa espacio y solo la vacía Miguel; que la carpeta no se comparte; que conviene
  traer lo común antes de pedir voces; y que `PAUSE` solo detiene la máquina donde está.
- Assumption: el orden pasa a ser después de la historia 4, y no solo de la 3, porque el primer viaje real no debe hacerse sin saber
  resolver un conflicto.
- Dependencia ya integrada: el turno de render de la historia 4.8. No figura en `after` porque el mapa de la iniciativa no declara
  que E06 necesite E04.
- Códigos nuevos: `PROJECT_BUSY` (5), `SYNC_INTERRUPTED` y `SYNC_QUOTA_EXCEEDED` (8, con `details.reason`: `storage_full` o
  `daily_limit`). Una segunda copia a la vez usa `WRITE_LOCKED` (5) y el disco local, `CONTENT_ROOT_NOT_WRITABLE` (3).
- Ficheros que crea: `docs/sync-guide.md`. Cambia `src/mcc/storage/`, la fachada de `src/mcc/workspace/`, el uso del turno en
  `src/mcc/studio/`, el cableado de `cli`, `schemas/error-codes.json`, contracts-outline.md y `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y las dos listas de huellas del viaje real en la PR.
