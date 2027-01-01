---
id: 4
type: story
title: "Miguel aprueba o rechaza desde la cola de revisión"
parent: epic-dashboard
covers: ["E10-REQ-03", "E10-REQ-12"]
okrs: ["OKR-6"]
invariants: ["INV-6", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 3, "5.4", "6.3"]
refined: true
hitl: true
risk: high
---

# Miguel aprueba o rechaza desde la cola de revisión

## Description

Miguel ve juntos los vídeos que esperan su decisión y los aprueba o rechaza. La orden que se ejecuta es la misma de siempre, `mcc video
approve`, pero ahora puede llevar una prueba de que fue él.

- **Decidir.** La cola enseña qué se aprueba: proyecto, cuenta, versión y lo que todavía impediría publicarlo.
- **Que sea Miguel de verdad.** Hoy un agente puede escribir `--by owner`. Con la confirmación activada en un proyecto, `mcc` exige una firma
  que solo sale del Mac cuando Miguel pone el dedo. Escribir la orden ya no basta.
- **Estar al día.** Un cambio hecho por el agente o por la rutina aparece sin recargar.

Miguel hace una parte, en 5 minutos: registra su huella y dice en qué proyectos la quiere obligatoria.

## Requirements

- **E10-REQ-03 (OKR-6) — Misma puerta:** CUANDO Miguel aprueba, rechaza o recorta, el panel debe ejecutar la operación con
  `mcc`.
- **E10-REQ-03.1 — Lo que espera:** La cola debe listar los vídeos en `review` del proyecto elegido, o de todos con su proyecto a la vista.
- **E10-REQ-03.2 — Lo que se aprueba:** CUANDO Miguel va a confirmar, el panel debe mostrar proyecto, cuentas, título, versión y huella corta del render.
- **E10-REQ-03.3 — La versión vista:** El panel debe aprobar solo el render que Miguel tiene abierto.
- **E10-REQ-03.4 — Rechazo con motivo:** SI Miguel rechaza sin escribir un motivo, ENTONCES el panel debe pedirlo.
- **E10-REQ-03.5 — Lo que falta para publicar:** DONDE el vídeo tiene una publicación, el panel debe mostrar todos los impedimentos de `mcc
  publish preflight` y quién puede resolver cada uno.
- **E10-REQ-03.6 — Resultado:** CUANDO termina una orden, el panel debe mostrar qué orden era, su código de salida y su mensaje.
- **E10-REQ-03.7 — Doble pulsación:** SI llega otra vez la misma decisión, ENTONCES el panel debe ejecutarla una sola vez.
- **E10-REQ-03.8 — Registrar la huella:** CUANDO Miguel registra una clave, `mcc` debe guardar solo su parte pública y anotar un evento.
- **E10-REQ-03.9 — Otra clave:** SI ya hay una clave registrada, ENTONCES `mcc` debe pedir la firma de una existente para añadir o quitar otra.
- **E10-REQ-03.10 — Sin firma, no:** MIENTRAS un proyecto exige la confirmación, `mcc video approve --by owner` sin firma válida debe salir con
  código 6 sin cambiar nada.
- **E10-REQ-03.11 — Firma de una sola cosa:** `mcc` debe aceptar una firma solo para la acción, el proyecto, el vídeo, el render y la huella que
  se firmaron.
- **E10-REQ-03.12 — Firma de un solo uso:** SI una firma ya se usó o tiene más de 10 minutos, ENTONCES `mcc` debe rechazarla.
- **E10-REQ-03.13 — Persona presente:** SI la firma no dice que se verificó a la persona, ENTONCES `mcc` debe rechazarla.
- **E10-REQ-03.14 — Prueba guardada:** CUANDO se aprueba con firma, `mcc` debe guardar la prueba completa en la aprobación.
- **E10-REQ-03.15 — Volver a mirar:** SI el proyecto exige la confirmación y la prueba guardada falta o no vale, ENTONCES el permiso de envío debe
  negar la publicación.
- **E10-REQ-03.16 — Quitar la exigencia:** SI se pide dejar de exigir la confirmación sin una firma, ENTONCES `mcc` debe rechazarlo.
- **E10-REQ-12 — Cambios externos:** CUANDO un vídeo cambia fuera del panel, el panel debe mostrar su estado nuevo sin
  reiniciarse.
- **E10-REQ-12.1 — En 10 segundos:** CUANDO `mcc` cambia un vídeo, la página abierta debe mostrarlo en 10 segundos como mucho.
- **E10-REQ-12.2 — Cambia lo que miro:** SI el vídeo abierto cambia de versión o de estado, ENTONCES el panel debe avisar y no aprobar hasta que
  Miguel vea lo nuevo.
- **E10-REQ-12.3 — Conexión perdida:** SI la página pierde la conexión con el servidor, ENTONCES debe decirlo y ponerse al día al recuperarla.
- **INV-6.15 — Aprobar no amplía:** Aprobar un vídeo desde el panel nunca debe conceder un permiso permanente ni programar una publicación.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: un proyecto que no exige la confirmación aprueba como hasta ahora, también por el chat, y `--by standing` no cambia.
- Reglas de seguridad: la clave privada nunca sale del Mac de Miguel. La página no puede aprobar por su cuenta: sin firma, `mcc` dice que no. El
  motivo de un rechazo es texto, y se rechaza si parece una credencial.
- Fuera de alcance: firmar otras órdenes (historia 7), programar y publicar desde el panel, y la clave del móvil (historia 9).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-03 | Aprobar en el panel y en la CLI dos vídeos iguales sin firma | El mismo registro en `video.json` y el mismo evento | Test de navegador que compara |
| E10-REQ-03.1 | Dos proyectos con vídeos en cinco estados | Solo los de `review`, con su proyecto | Test de navegador con `mcc` real |
| E10-REQ-03.2, 03.3 | Final nuevo registrado con la confirmación abierta | Código 5 y aviso; nada aprobado | Test de navegador |
| E10-REQ-03.4 | Motivo vacío; motivo con una clave falsa | Lo pide; rechazado sin repetirla | Test por caso |
| E10-REQ-03.5 | Publicación con tres impedimentos | Los tres, cada uno con «tú», «el agente» o «la red» | Test de componente |
| E10-REQ-03.6, 03.7 | Dos pulsaciones seguidas; `mcc` falso que falla | Una orden; código y mensaje a la vista | Test por caso |
| E10-REQ-03.8, 03.9 | Primera clave; segunda sin y con firma; quitar la última | Guardada; código 6; guardada; código 6 | Test de CLI |
| E10-REQ-03.10 | Agente que escribe `--by owner --source "mensaje"` | `OWNER_PROOF_REQUIRED`, código 6; mismas huellas | Test de CLI |
| E10-REQ-03.11 | Firma de otro vídeo, otro proyecto, otro render, otra acción y otro origen | Código 6 en los cinco | Test con tabla |
| E10-REQ-03.12 | Repetir; 601 segundos; dos procesos a la vez | Código 6; código 6; una sola aprobación | Test con reloj falso y dos procesos |
| E10-REQ-03.13 | Firma válida sin la marca de persona verificada; con clave no registrada | Código 6 | Test por caso |
| E10-REQ-03.14, 03.15 | Aprobación firmada; un carácter de la prueba cambiado; prueba borrada | Permitida; `owner_proof_invalid` en las otras | Test de CLI sobre `preflight` |
| E10-REQ-03.16 | `--off` sin firma y con ella | Código 6; cambiado con evento | Test de CLI |
| E10-REQ-03.8 a 03.12 | Navegador con autenticador virtual, recorrido completo | Aprobado con firma; al cancelar la huella, nada cambia | Test de navegador |
| E10-REQ-12, 12.1 | `mcc video reject` en otro proceso | La tarjeta cambia antes de 10 segundos | Test de navegador |
| E10-REQ-12.2, 12.3 | Render nuevo del vídeo abierto; servidor reiniciado | Aviso y botón parado; «sin conexión» y vuelta al día | Test de navegador |
| INV-6.15, INV-13 | Aprobar con dos proyectos | Permisos, publicaciones y proyecto ajeno iguales | Test que compara huellas |
| INV-11 | Las órdenes nuevas | Sobre válido y código de salida | Test de CLI común |
| E10-REQ-03.8, 03.10 | La huella real de Miguel en su Mac | Aprueba un vídeo de prueba; el agente lo intenta sin ella y no puede | A mano, con Miguel |

Verify: Aprobar en el panel deja el mismo registro que en la CLI; un cambio hecho por la CLI aparece en la página.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- design — `docs/design/dashboard/` (historia 8: por decidir y confirmación)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-9--dos-máquinas-de-estados-y-la-aprobación-va-ligada-a-una-huella (AD-9)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#publicación-y-medición-e05 (la autorización es un control de auditoría)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#almacén-e02 (`approval`, `decisions[]`) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#publicación-y-medición-e05 (`preflight`)
- decisions — docs/decisions.md, historia 2.7, pregunta (a) (`--by owner` bajo palabra), e historia 5.3 (permiso de envío)
- docs — https://www.w3.org/TR/webauthn-3/ (firma con clave de acceso y datos que se verifican)

## Notes

- Risk: alto, porque de aquí depende que publicar necesite a Miguel. La entrada decía medio: sube por la firma. Comprobación adicional: un
  agente distinto intenta aprobar sin la huella por cinco caminos y anota cada uno en la PR.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. En `mcc`: claves, peticiones, firma, exigencia por proyecto y nueva comprobación al enviar.
  2. En el panel: cola, confirmación, rechazo, impedimentos y avisos de cambios.
  - 2027-01-01, la PO cambia el orden: primero la 2, en dos PR (servidor y pantallas), porque la 1 espera al spike 1.
  - Donde esta historia dice Mac y huella, vale lo que el spike 1 compruebe en el PC con Fedora de Miguel.
- **Lo que hace Miguel (5 minutos).** Abrir el panel, pulsar «Registrar mi huella», poner el dedo, comparar los ocho caracteres que ve con los de
  `mcc owner keys` que le enseña el agente, y decir en qué proyectos la quiere obligatoria.
- **Cómo funciona la firma.**
  1. La orden se lanza igual que siempre. Si el proyecto exige confirmación, sale con `OWNER_PROOF_REQUIRED` y `details.owner_request_id`.
  2. `mcc owner show <id>` da el resumen en español y el reto: la huella SHA-256 de un JSON con la acción, el proyecto, el vídeo, el render, su
     `sha256`, la hora y 32 bytes al azar.
  3. El navegador pide la huella y firma el reto con la clave de acceso de `localhost`, guardada en el llavero del Mac.
  4. `mcc owner sign <id> --file -` comprueba la firma, el origen, el reto, la clave y que se verificó a la persona.
  5. Se repite la orden del paso 1, que gasta esa firma. La prueba queda en `video.json`, y cualquier máquina puede volver a comprobarla.
- **Por qué el agente no puede fingirla:** no conoce ningún secreto que baste. Ni la sesión del panel, ni una variable, ni `--source` producen la
  firma; la da el Mac cuando reconoce el dedo o la contraseña de Miguel.
- **Lo que no cierra.** Un programa con permiso para escribir en el almacén o en el código de `mcc` puede cambiar la clave registrada, la
  exigencia o el propio programa. También podría pedir la huella a Miguel con un texto engañoso. Es el límite de 2.7: la firma impide
  aprobar **con una orden**, no reescribir el sistema. Hasta la historia 7, `project authorize` tampoco pide firma.
- La exigencia nace apagada en todos los proyectos. Encendida, Miguel deja de poder aprobar por el chat en ese proyecto: solo desde el panel. Por
  eso la decide él, por proyecto.
- Órdenes nuevas: `mcc owner keys`, `register --file`, `remove <key_id>`, `show <id>` y `sign <id> --file`; `mcc project set-owner-proof <proyecto>
  --on|--off`. Todas con `--dry-run` si escriben. El arquitecto las confirma.
- Dónde vive cada cosa: las claves públicas, en `shared/owner-keys.json`, que se sincroniza; las peticiones sin firmar o sin gastar, en
  `MCC_STATE_DIR`; la exigencia, en `project.yaml: owner_proof`. La primera clave se acepta sin prueba previa: por eso Miguel compara los ocho
  caracteres.
- Cada clave guarda el nombre para el que vale (`rp_id`, hoy solo `localhost`). Una firma de otro nombre se rechaza.
- La primera clave se debe registrar antes de activar la exigencia. `--on` sin ninguna clave se rechaza.
- La nube comprueba la prueba guardada con la clave pública, sin navegador. Un proyecto sin sincronizar con esa clave niega el envío.
- Avisos de cambios: mientras haya una página abierta, el servidor ejecuta `mcc video list` cada 5 segundos, compara `revision` y manda por SSE solo
  lo que cambió. No vigila archivos. Sin páginas abiertas no pregunta nada.
- La página lee los avisos con `fetch`, no con `EventSource`, porque este no admite la cabecera de la sesión.
- «Quién puede resolverlo» sale de una tabla del panel por código de impedimento. Un código que no está se muestra con el texto de `mcc`.
- Assumption: la confirmación con huella es la solución del arquitecto a la pregunta (a) de 2.7. Si el spike 1 dice que el navegador de Miguel no
  la admite en `localhost`, la historia se para y se decide de nuevo.
- Assumption: `cryptography` pasa a dependencia directa para comprobar firmas ES256. Ya está en `uv.lock` a través de `keyring`; en macOS sería
  nueva. No se añade una librería de WebAuthn, porque no se comprueba la marca del aparato.
- Assumption: rechazar no pide firma, porque solo niega.
- Códigos nuevos: `OWNER_PROOF_REQUIRED` (6), `OWNER_PROOF_INVALID` (6) y `OWNER_REQUEST_NOT_FOUND` (4). Impedimento nuevo:
  `owner_proof_invalid`. Eventos: `owner.key_registered`, `owner.key_removed` y `project.owner_proof_changed`.
- Ficheros que crea: `schemas/owner-keys.schema.json`. Cambia `src/mcc/workspace/`, `dashboard/`, `schemas/{project,video,error-codes}`,
  `pyproject.toml` (dependencia, no los contratos), `uv.lock`, contracts-outline.md y `docs/decisions.md`.
- Definición de hecho: `make check`, `make dashboard` y `gate` en verde, y la prueba con la huella de Miguel anotada en la PR.
