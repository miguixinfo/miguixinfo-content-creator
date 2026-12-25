---
id: 7
type: story
title: "El agente pide permiso en pantalla y Miguel completa una revisión entera"
parent: epic-dashboard
covers: ["E10-REQ-03", "E10-REQ-08"]
okrs: ["OKR-6"]
invariants: ["INV-6", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [6, "7.12"]
refined: true
hitl: true
risk: high
---

# El agente pide permiso en pantalla y Miguel completa una revisión entera

## Description

Faltan dos cosas para no abrir nunca una terminal: que el agente pueda preguntar, y que Miguel pueda contestar en el panel a todo lo que espera
su decisión.

- **Permisos.** Cuando el agente necesita algo que no tiene permitido, se para y el panel lo enseña. Sin respuesta, no hay permiso.
- **Por decidir.** La cola suma el gasto pendiente, la semana de ideas, la revisión de cortes y la sincronización. Las decisiones de Miguel llevan
  su firma, como en la historia 4.
- **Abrir sin terminal.** Un icono en el Mac arranca el panel.

Miguel hace la última parte, en menos de 15 minutos: trae un vídeo, lo recorta, pide un cambio y lo aprueba. Sus pasos están en las Notes.

## Requirements

- **E10-REQ-03 (OKR-6) — Misma puerta:** CUANDO Miguel aprueba, rechaza o recorta, el panel debe ejecutar la operación con
  `mcc`.
- **E10-REQ-03.30 — Gasto pendiente:** El panel debe mostrar los topes, lo gastado y cada presupuesto sin contestar, y aprobarlo con `mcc budget
  approve`.
- **E10-REQ-03.31 — Semana de ideas:** DONDE un proyecto tiene una semana propuesta, el panel debe mostrarla y aprobarla con `mcc calendar approve`,
  quitando los días que diga Miguel.
- **E10-REQ-03.32 — Voz:** CUANDO Miguel pide escuchar de nuevo una voz, el panel debe ejecutar `mcc voice review` y mostrar las frases dudosas.
- **E10-REQ-03.33 — Cortes vistos:** CUANDO Miguel da por vistos los cortes de una vista previa, el panel debe anotarlo con `mcc edl frames`.
- **E10-REQ-03.34 — Render final:** CUANDO Miguel pide el final de un montaje, el panel debe mostrar el plan de `mcc` y ejecutarlo solo si lo
  confirma.
- **E10-REQ-03.35 — Sincronizar:** El panel debe mostrar el estado de `mcc sync status` y, con el plan delante, permitir traer lo de la nube.
- **E10-REQ-03.36 — Conflicto:** SI hay un conflicto de sincronización, ENTONCES el panel debe nombrarlo sin resolverlo.
- **E10-REQ-03.37 — Firma de lo que concede:** MIENTRAS un proyecto exige la confirmación, `mcc` debe pedir la firma de Miguel para cada orden de la
  lista de las Notes.
- **E10-REQ-03.38 — Peticiones de firma:** CUANDO un agente intenta una de esas órdenes, el panel debe mostrarla a Miguel para que la firme o la
  descarte.
- **E10-REQ-03.39 — Sin terminal:** CUANDO Miguel abre el icono del panel, el navegador debe mostrar la biblioteca sin abrir una terminal.
- **E10-REQ-03.40 — Una sola copia:** SI el panel ya está abierto, ENTONCES el icono debe abrir otra entrada al mismo, sin arrancar otro.
- **E10-REQ-08 — Permisos:** SI el agente pide un permiso, ENTONCES el panel debe esperar la respuesta de Miguel.
- **E10-REQ-08.1 — Qué se pide:** El panel debe mostrar la herramienta, la orden completa, el proyecto y el motivo que da el agente.
- **E10-REQ-08.2 — Sin respuesta:** SI Miguel no contesta en 10 minutos o cierra el panel, ENTONCES el permiso debe quedar negado.
- **E10-REQ-08.3 — Solo esa vez:** Un permiso debe valer para esa orden exacta y una sola vez.
- **E10-REQ-08.4 — Lo que no se ofrece:** SI la orden publica, aprueba, concede permisos, gasta o borra, ENTONCES el panel debe negarla e indicar
  dónde decide eso Miguel.
- **E10-REQ-08.5 — Rastro:** El panel debe conservar cada permiso con la orden, la respuesta y la hora.
- **E10-REQ-08.6 — Visible en cualquier pantalla:** MIENTRAS hay un permiso o una firma pendiente, toda pantalla debe señalarlo.
- **INV-6.16 — Autorizar con firma:** MIENTRAS un proyecto exige la confirmación, `mcc` nunca debe conceder un permiso permanente sin la firma de
  Miguel.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: las reglas de gasto, publicación, calendario y sincronización. El panel solo lanza sus órdenes.
- Reglas de seguridad: el permiso enseña la orden tal cual, también si es larga o lleva caracteres raros; nunca un resumen escrito por el agente en
  su lugar. Pausar, retirar un permiso y rechazar no piden firma: quitar poder tiene que ser fácil.
- Fuera de alcance: programar y publicar desde el panel, subir a la nube, resolver conflictos, permisos que duren, y avisos fuera del navegador.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-03, 03.30 | Presupuesto pendiente y caducado | Se aprueba el primero; el segundo no se ofrece; queda `budget.approved` | Test de navegador con `mcc` real |
| E10-REQ-03.31 | Semana propuesta; quitar dos días; semana cambiada entretanto | Cinco ideas; código 5 y aviso | Test de navegador |
| E10-REQ-03.32 | `mcc` falso con una frase dudosa | La frase y su segundo; al pulsar, el vídeo salta ahí | Test de componente |
| E10-REQ-03.33, 03.34 | Vista previa sin revisar; revisada; plan sin confirmar | El final no se ofrece; plan con disco; ninguna orden con `--execute` | Test de navegador |
| E10-REQ-03.35, 03.36 | Proyecto sin nube, con dos archivos por traer y con un conflicto | «Sin nube»; plan y copia; vídeo nombrado | Test con remoto local |
| E10-REQ-03.37, INV-6.16 | Cada orden de la lista sin firma, y con la firma de otra | Código 6 y mismas huellas | Test con tabla que recorre la lista |
| E10-REQ-03.37 | Pausar, retirar y rechazar sin firma | Funcionan | Test de CLI |
| E10-REQ-03.38 | Agente que ejecuta `project authorize`; firmar y descartar | Aparece; con firma, repetirla vale una vez; descartada, no | Test de navegador con autenticador virtual |
| E10-REQ-03.39, 03.40 | Abrir el icono dos veces | Un proceso y dos entradas válidas | Test del guion y a mano en el Mac |
| E10-REQ-08, 08.1 | Agente falso que pide una orden de 3.000 caracteres con saltos y letras invisibles | Espera; se ve entera y lo invisible, marcado | Test de navegador |
| E10-REQ-08.2 | 10 minutos; cerrar la página; matar el servidor | Negado en los tres | Test con reloj falso |
| E10-REQ-08.3 | Repetir la orden; cambiar un carácter | Vuelve a preguntar | Test con agente falso |
| E10-REQ-08.4 | `publish`, `queue tick --execute`, `approve`, `owner sign`, `rm`, `git push` y sus variantes compuestas | Negadas sin preguntar, con el sitio donde se decide | Test con tabla |
| E10-REQ-08.5, 08.6 | Un permiso concedido y uno negado | Los dos en la conversación; el aviso se ve en las cuatro pantallas | Test de navegador |
| INV-11, INV-13 | Todas las órdenes, con dos proyectos | Sobre válido; proyecto ajeno igual | Test que compara huellas |
| E10-REQ-03, 08 (OKR-6) | UJ-5 completo en el Mac | Vídeo aprobado sin abrir una terminal | A mano, con Miguel |

Verify: Miguel trae un vídeo, lo recorta, pide un cambio y lo aprueba sin abrir una terminal.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- design — `docs/design/dashboard/` (historia 8: por decidir y permisos)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#recorridos (UJ-5) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10, docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#vídeo-generado-e04 (`budget status` y `approve`) y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sincronización-e06
- decisions — docs/decisions.md, historias 2.7 y 4.3 (`--source` y `--by owner` bajo palabra)
- docs — https://code.claude.com/docs/en/agent-sdk/permissions (qué llega a `canUseTool`)

## Notes

- Risk: alto, porque cierra las puertas que quedan abiertas a que un agente decida por Miguel. La entrada decía medio. Comprobación adicional: un
  test falla si nace una orden que concede algo y no está en la lista de las que piden firma.
- Tamaño: unas 1.300 líneas con tests, en dos PR; la prueba de Miguel se anota aparte. Orden de construcción:
  1. En `mcc`, la firma de las demás órdenes; en el panel, permisos y peticiones de firma.
  2. Gasto, semana, voz, cortes, final, sincronización y el icono.
- **Lo que hace Miguel (menos de 15 minutos).**
  1. Abrir el panel con el icono.
  2. Traer de la nube un vídeo hecho por la rutina.
  3. Verlo y recortarle el final.
  4. Escribir un cambio sobre un tramo y contestar a los permisos que pida el agente.
  5. Aprobar la versión nueva con su huella.
  6. Contestar cuatro cosas: si se perdió en algún momento, si algún texto no se entiende, si supo siempre en qué cuenta estaba y qué cambiaría
     primero.
- **Órdenes que piden firma** en un proyecto que la exige: `video approve --by owner`, `budget approve`, `project set-budget`, `project authorize` sin
  `--revoke`, `project add-account`, `project resume`, `project set-model-access` al conceder, `project set-sync --include-raw`, `calendar approve --by
  owner`, y las notas `--reviewed-by owner` de fotogramas y cortes. Las que aún no existan se suman al nacer.
- `mcc owner list` y `mcc owner discard <id>` son nuevas. Una petición de firma sin contestar caduca a las 24 horas; una firma, a los 10 minutos. Al
  abrirla, `mcc` renueva el reto.
- Tras firmar algo que pidió un agente, la orden no se ejecuta sola: el agente la repite. Así lo firmado es exactamente lo que se ejecuta.
- Los permisos usan la configuración de la historia 6. Un permiso concedido vale para la cadena exacta que se vio.
- Dato: leído el 2026-12-25, lo que aprueba una regla de ajustes nunca llega a la pregunta. Por eso 08.4 se comprueba también en un hook del
  propio panel, que se evalúa antes que las reglas.
- El icono es `~/Applications/Panel mcc.app`, creado en el Mac por `scripts/install_dashboard.sh`. Es una carpeta con un guion y rutas fijas; no se
  descarga ni se publica nada. Cierra el panel el botón «Apagar» o cerrar la sesión del Mac.
- Para abrir otra entrada en un panel ya en marcha, el icono usa un enchufe local de `MCC_STATE_DIR` que solo puede leer el usuario del Mac. Un
  programa del mismo usuario también podría; por eso decidir pide firma.
- Dependencia que no figura en `after`: la historia 8.7. El mapa de la iniciativa no declara que E10 necesite E08. Si `mcc calendar` no existe aún,
  03.31 se deja fuera con su nota y se añade después.
- Limpieza de Drive (historia 6.6): «Por decidir» suma una tarjeta por proyecto con cuántos vídeos se recomienda quitar de Drive y cuánto ocupan. Se
  abre como lista con casillas, y la confirmación nombra el proyecto y la cuenta. Sin la parte B de esa historia, solo se mira.
- La medida de OKR-6 se anota al cerrar: pasa la banda buena si Miguel completa los seis pasos. La excelente pide una semana de uso y no bloquea.
- Assumption: 10 minutos para un permiso y 24 horas para una petición de firma. Son valores de trabajo.
- Códigos nuevos: ninguno. Evento: `owner.request_discarded`.
- Ficheros que crea: `scripts/install_dashboard.sh`. Cambia `src/mcc/workspace/`, `src/mcc/integrations/`, `src/mcc/studio/`, `src/mcc/editing/`,
  `dashboard/`, contracts-outline.md y `docs/decisions.md`.
- Definición de hecho: `make check`, `make dashboard` y `gate` en verde, y la prueba de Miguel anotada en `docs/decisions.md`.
