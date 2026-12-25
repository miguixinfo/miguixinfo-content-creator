---
id: 2
type: story
title: "Miguel ve todos sus vídeos en una página que solo existe en su Mac"
parent: epic-dashboard
covers: ["E10-REQ-01", "E10-REQ-09", "E10-REQ-10"]
okrs: ["OKR-6"]
invariants: ["INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [8, "2.8"]
refined: true
hitl: true
risk: high
---

# Miguel ve todos sus vídeos en una página que solo existe en su Mac

## Description

Nace el panel: un servidor pequeño en el Mac de Miguel y una página que solo él puede abrir. La primera pantalla es la biblioteca, con los
vídeos de cada proyecto, su estado y su última versión.

- **Ver.** Miguel elige un proyecto y ve sus vídeos. El nombre del proyecto y sus cuentas están siempre a la vista.
- **Cerrar la puerta.** El servidor solo escucha en el propio Mac y rechaza lo que no venga de esa página: en la misma máquina corren agentes, y
  cualquier web abierta en el navegador puede intentar llamar a `localhost`.
- **Una sola fuente.** El servidor no lee manifiestos ni el índice: lanza `mcc` y enseña lo que responde.
- **Comprobar.** La CI gana los trabajos del panel.

Miguel hace una parte: autoriza los trabajos nuevos de la CI y el componente en `factory.yml`, que son rutas protegidas.

## Requirements

- **E10-REQ-01 — Biblioteca:** El panel debe mostrar los vídeos de cada proyecto con su estado y su última versión.
- **E10-REQ-01.1 — Datos de un vídeo:** La biblioteca debe mostrar de cada vídeo el título, el tipo, el estado, la última versión y su duración.
- **E10-REQ-01.2 — Dónde estoy:** Toda pantalla debe mostrar el nombre del proyecto y sus cuentas.
- **E10-REQ-01.3 — Sin mezcla:** CUANDO Miguel elige un proyecto, el panel debe mostrar solo los vídeos de ese proyecto.
- **E10-REQ-01.4 — Última versión:** `mcc video list` debe devolver de cada vídeo su último render, o `null` si no tiene.
- **E10-REQ-01.5 — Sin vídeos:** SI un proyecto no tiene vídeos, ENTONCES el panel debe decirlo.
- **E10-REQ-01.6 — Muchos vídeos:** CUANDO quedan más vídeos, el panel debe ofrecer cargar los siguientes.
- **E10-REQ-01.7 — Lo que no se lee:** SI `mcc` avisa de un vídeo ilegible, ENTONCES el panel debe mostrar ese aviso.
- **E10-REQ-01.8 — Orden que falla:** SI `mcc` termina con error, ENTONCES el panel debe mostrar su mensaje, su pista, su código y su código de
  salida.
- **E10-REQ-01.9 — Texto como texto:** El panel debe mostrar títulos y mensajes sin interpretarlos como HTML ni como enlaces.
- **E10-REQ-01.10 — Móvil y teclado:** La biblioteca debe poder usarse a 390 y a 1.280 píxeles de ancho, y solo con teclado.
- **E10-REQ-09 — Solo local:** El panel debe escuchar solo en `127.0.0.1`.
- **E10-REQ-09.1 — Sin otra dirección:** El panel nunca debe ofrecer una opción que lo haga escuchar en otra dirección.
- **E10-REQ-10 — Petición ajena:** SI una petición no trae una sesión válida o viene de otro origen, ENTONCES el panel
  debe rechazarla.
- **E10-REQ-10.1 — Nombre del servidor:** SI la cabecera `Host` no es `localhost` con el puerto del panel, ENTONCES el panel debe responder 403.
- **E10-REQ-10.2 — Origen de los cambios:** SI una petición que cambia algo no trae el `Origin` del panel, ENTONCES el panel debe responder 403.
- **E10-REQ-10.3 — Enlace de un uso:** CUANDO arranca, el panel debe crear un enlace de entrada que vale una vez y durante 60 segundos.
- **E10-REQ-10.4 — Secreto callado:** El panel nunca debe escribir el secreto de la sesión en registros, errores, direcciones ni en el entorno
  de los procesos que lanza.
- **E10-REQ-10.5 — Solo identificadores:** SI una petición trae una ruta, una orden o un campo desconocido, ENTONCES el panel debe responder 400
  sin lanzar `mcc`.
- **E10-REQ-10.6 — Página cerrada:** La página no debe cargar nada de otro servidor ni poder mostrarse dentro de otra página.
- **INV-11.20 — Solo por `mcc`:** El servidor del panel nunca debe abrir un manifiesto, el índice ni otro archivo de estado del almacén.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: el contrato de `mcc video list` salvo un campo nuevo, y los trabajos actuales de la CI.
- Reglas de seguridad: ningún secreto llega al código de la página ni a git. Las respuestas de `mcc` son datos: no se ejecutan ni se insertan como
  HTML. `mcc` se lanza con lista de argumentos, sin *shell* y con límite de tiempo.
- Fuera de alcance: reproducir (historia 3), decidir (4), recortar (5), hablar con el agente (6), abrir el panel sin terminal (7) y el móvil (9).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-01, 01.1 | Almacén de ejemplo con dos proyectos y un vídeo en cada estado | Una tarjeta por vídeo con sus cinco datos | Test de navegador con `mcc` real |
| E10-REQ-01.2, 01.3 | Pasar de un proyecto a otro | Cambian nombre, cuentas y vídeos; ninguno del otro | Test de navegador |
| E10-REQ-01.4 | Vídeo sin render, con uno y con tres | `null`; el primero; el tercero | Test de CLI |
| E10-REQ-01.5, 01.6 | Proyecto vacío; 60 vídeos | Texto de vacío; 50 y «Cargar más» | Test de componente |
| E10-REQ-01.7 | Un `video.json` roto | Los demás y el aviso | Test de navegador con `mcc` real |
| E10-REQ-01.8 | `mcc` falso que sale con 1 a 9, que no responde y que da algo que no es JSON | Mensaje, pista y código; ninguna página en blanco | Test por caso |
| E10-REQ-01.9 | Título `<img onerror>` y otro con un enlace | Se ven como texto; nada se ejecuta | Test de navegador |
| E10-REQ-01.10 | 390 y 1.280 píxeles; solo teclado; claro y oscuro | Sin desplazamiento horizontal; 0 fallos graves de accesibilidad | Test de navegador con `axe` |
| E10-REQ-09, 09.1 | Panel en marcha; ayuda del programa | Solo `127.0.0.1`; ninguna opción de dirección | Test que lee los puertos abiertos |
| E10-REQ-10, 10.2 | Sin sesión; sesión inventada; otro `Origin`; sin `Origin` | 401, 401, 403 y 403; `mcc` no se lanza | Test por caso |
| E10-REQ-10.1 | `Host: evil.test`, `127.0.0.1:<puerto>` y otro puerto | 403 | Test por caso |
| E10-REQ-10.3 | Usar el enlace dos veces; a los 61 segundos | La segunda vez y pasado el tiempo, rechazado | Test con reloj falso |
| E10-REQ-10.4 | Sesión completa con un error dentro | El secreto no está en salidas ni en el entorno del `mcc` falso | Test que lo busca |
| E10-REQ-10.5 | `../`, una ruta absoluta, un identificador que empieza por `--` y un campo de más | 400; `mcc` no se lanza | Test por caso |
| E10-REQ-10.6 | Cabeceras y red de la página | Política de contenido estricta; 0 peticiones a otro servidor | Test de navegador |
| INV-11.20 | Código del servidor | Ningún módulo salvo el de vídeo importa el sistema de archivos | Test que lee los módulos |
| INV-13 | Dos proyectos, recorrido completo | Huellas del almacén iguales | Test que compara huellas |

Verify: La biblioteca muestra dos proyectos de ejemplo; una petición sin sesión o de otro origen recibe un rechazo.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- design — `docs/design/dashboard/` (historia 8: biblioteca, estados y tokens)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-26--paquetes-node-independientes (AD-26)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-8--esquemas-generados-desde-el-código-y-versionados (AD-8: tipos desde `schemas/`) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#calidad-cicd-y-verificación (trabajo `dashboard`)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sobre-de-la-cli-e01 y docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10
- decisions — docs/decisions.md, historia 2.8 (consultas) y 4.6 (Chrome de la CI)

## Notes

- Risk: alto, porque de esta puerta cuelgan un agente con acceso a archivos y las decisiones de Miguel. Comprobación adicional: un agente
  distinto revisa solo la seguridad y prueba el panel con una página de otro origen abierta en el mismo navegador.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Paquete `dashboard/`, servidor con sesión y comprobaciones, lanzador de `mcc`, `latest_render` y trabajos de la CI.
  2. Biblioteca, tokens del diseño y pruebas en navegador.
- **Lo que hace Miguel.** Leer y autorizar el cambio de rutas protegidas de la primera PR: dos trabajos en `ci.yml`, también en `gate`, y el
  componente `dashboard` en `factory.yml`. Sin su sí, la PR espera; el código se puede revisar mientras.
- Trabajos de la CI: `dashboard` llama a `frontend-ci.yml@v1` con `working-directory: dashboard` y Node 22. `dashboard-e2e` instala uv, Node,
  ffmpeg y las dependencias, y ejecuta `make dashboard` con el almacén de ejemplo y un `mcc` real.
- **Por comprobar al empezar:** qué órdenes de `package.json` llama `frontend-ci.yml@v1`, que no se pudo leer al refinar; y si Playwright
  funciona con el Chrome de la imagen, que ya usa el trabajo `studio` en `/usr/bin/google-chrome`. Si no, la descarga del navegador se pide a
  Miguel con el resto.
- Pila ya decidida: Hono, React, Vite, Vitest y TypeScript estricto, en un solo paquete con `src/server`, `src/web` y `src/shared`.
- Assumption: Playwright y `axe-core` para las pruebas en navegador, ESLint y Prettier para el estilo, y `json-schema-to-typescript` para los
  tipos. La arquitectura no los nombra. Son dependencias de desarrollo; el arquitecto las confirma.
- Los tipos se generan desde `schemas/` y un test falla si no están al día. El sobre tiene esquema; `data` de cada orden no. Por eso un
  test de contrato lanza cada orden real que usa el panel y comprueba los campos que consume.
- **Cómo es la sesión.** El arranque abre el navegador con el enlace de un uso. La página lo cambia por un secreto que guarda en
  `sessionStorage` y manda en la cabecera `X-MCC-Session`. No es una cookie: las de `localhost` llegan a cualquier otro servidor local. El
  secreto dura lo que dure el proceso, y como mucho 12 horas.
- **Qué protege y qué no.** Frena webs y procesos que no conocen el secreto. Un programa del mismo usuario podría robarlo; por eso la sesión
  **nunca** basta para decidir por Miguel. Eso lo cierra la historia 4.
- Se entra por `http://localhost:<puerto>`, no por `127.0.0.1`, porque la confirmación con huella exige un nombre. El servidor sigue
  escuchando solo en `127.0.0.1`.
- Puerto 4180, o `MCC_DASHBOARD_PORT`. Si está ocupado, el panel no arranca y lo dice. Como mucho cuatro `mcc` a la vez; las consultas tienen
  30 segundos.
- Respuestas HTTP según el código de salida: 0, 200; 2, 400; 3, 422; 4, 404; 5, 409; 6, 403; 7, 503; 8 y 9, 502; 1, 500. El cuerpo es
  siempre el sobre de `mcc`.
- El almacén de ejemplo se crea en los tests con `mcc` y con vídeos `testsrc2` de ffmpeg. Ningún medio entra en git (INV-1).
- Assumption: `latest_render` (`render_id`, `kind`, `version` y `duration_s`) es un campo nuevo de `video list`; sube la versión del índice. El
  arquitecto lo confirma.
- Códigos nuevos en `mcc`: ninguno.
- Ficheros que crea: `dashboard/` con su `AGENTS.md`, `package.json` y `package-lock.json`. Cambia `src/mcc/workspace/`, `Makefile`
  (`make dashboard`), `AGENTS.md` (una línea), contracts-outline.md y, con el permiso de Miguel, `.github/workflows/ci.yml` y `factory.yml`.
- Definición de hecho: `make check`, `make dashboard` y `gate` en verde, y el permiso de Miguel enlazado en la PR.
