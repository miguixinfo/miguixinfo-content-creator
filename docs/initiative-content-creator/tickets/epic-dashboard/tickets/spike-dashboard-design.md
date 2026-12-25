---
id: 8
type: spike
title: "¿Qué pantallas, estados y pasos tendrá el panel?"
parent: epic-dashboard
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: true
hitl: true
risk: medium
---

# ¿Qué pantallas, estados y pasos tendrá el panel?

## Description

El panel es lo único del sistema que Miguel mira y toca. Antes de escribir código hace falta un diseño que él haya visto y aprobado. Se
hace en Claude Design, con datos inventados, y se guarda en `docs/design/dashboard/` como especificación.

Las historias 2 a 7 y la 9 esperan el resultado: qué hay en cada pantalla, qué pasa cuando algo falla y qué colores, tamaños y textos se
usan. Miguel hace una parte, en menos de 15 minutos: recorre el prototipo y contesta a ocho preguntas. Están en las Notes.

## Approach

1. Escribir el encargo: usuario, tareas, pantallas, estados y datos inventados de dos proyectos.
2. Preguntar a Miguel si prefiere un encargo que pegar en Claude Design o que lo haga el agente.
3. Diseñar cuatro pantallas a 390 y a 1.280 píxeles de ancho: biblioteca, vídeo, por decidir y conversación.
4. Unirlas en un prototipo que se pueda pulsar y que recorra UJ-5 entero.
5. Dibujar los estados que no son el normal, con el texto exacto en español.
6. Pasar a Miguel el enlace y las ocho preguntas. Hacer como mucho dos rondas de cambios.
7. Exportar el diseño a HTML, limpiarlo y guardarlo en `docs/design/dashboard/`.
8. Anotar la decisión en `docs/decisions.md`.

Tiempo máximo: un día de agente. Gasto: 0 €, dentro del plan de Claude de Miguel. Da el visto bueno Miguel.

## Acceptance Criteria

1. **Pantallas:** Las cuatro pantallas están a 390 y a 1.280 píxeles, sin desplazamiento horizontal.
   Verify: `docs/design/dashboard/index.html`, abierto sin red.
2. **Recorrido:** El prototipo recorre UJ-5: ver lo pendiente, abrir, recortar, pedir un cambio, contestar un permiso y aprobar.
   Verify: `docs/design/dashboard/flows.md`, con la pantalla y la orden de `mcc` de cada paso.
3. **Separación de cuentas:** Toda pantalla dice en qué proyecto y cuenta está Miguel, también en la confirmación de una aprobación.
   Verify: tabla de pantallas en `docs/design/dashboard/README.md`, sección «Proyecto y cuenta».
4. **Estados:** Cada pantalla tiene los estados de la lista de las Notes, con su texto.
   Verify: `docs/design/dashboard/states.md`, una fila por pantalla y estado.
5. **Tokens:** Colores, letra, espacios y tamaños tienen nombre y valor, en claro y en oscuro.
   Verify: `docs/design/dashboard/tokens.css`, y una tabla de contrastes con 4,5:1 o más en el texto.
6. **Uso con el dedo y el teclado:** Todo lo que se pulsa mide al menos 44 píxeles y tiene foco visible.
   Verify: `docs/design/dashboard/README.md`, sección «Accesibilidad».
7. **Limpio:** La carpeta solo tiene HTML, CSS, SVG y Markdown, sin guiones, sin peticiones a la red y sin datos de una cuenta real.
   Verify: `make media-guard` y `make gitleaks`, y una búsqueda de `<script`, `http` y nombres de cuentas en la PR.
8. **Aprobación:** Miguel ve el prototipo, contesta a las ocho preguntas y dice que sí.
   Verify: su respuesta enlazada en la PR y anotada en `docs/decisions.md`.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#recorridos (UJ-5) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#intervención-humana
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10 (Diseño)
- research — docs/research/C-storage-publish-trends.md, sección 6
- docs — https://support.claude.com/en/articles/14604416-get-started-with-claude-design (exportar y pasar a Claude Code)

## Notes

- Risk: medio, porque un diseño equivocado se repite en seis historias. Cambiarlo aquí cuesta una ronda; después, una PR por pantalla.
- **Lo que hace Miguel (menos de 15 minutos).** Abre el enlace, también desde el móvil, recorre UJ-5 y contesta:
  1. ¿Sabes siempre en qué proyecto y cuenta estás?
  2. ¿Lo primero que ves es lo que tienes que decidir?
  3. ¿Encuentras en un toque reproducir, recortar, pedir un cambio, aprobar y rechazar?
  4. ¿Es difícil aprobar por error el vídeo de otra cuenta?
  5. ¿Entiendes qué ha pasado cuando algo falla, sin saber de comandos?
  6. ¿Se lee bien en tu móvil, de día y de noche?
  7. ¿Sobra o falta algo en alguna pantalla?
  8. ¿Te gusta cómo se ve? Di un sitio que te guste, si no.
- **Pantallas.**

  | Pantalla | Para qué | Contiene |
  | --- | --- | --- |
  | Biblioteca | Ver qué hay en cada proyecto | Selector de proyecto, vídeos con estado y última versión, filtros |
  | Vídeo | Mirar, recortar y decidir | Reproductor, versiones, entrada y salida, comprobaciones, aprobar, rechazar, pedir un cambio |
  | Por decidir | Que Miguel vea junto lo que le espera | Vídeos en revisión y, desde la historia 7, gasto, semana de ideas y sincronización |
  | Conversación | Hablar con el agente | Mensajes, trabajo en curso, permisos y parar |

- **Estados que hay que dibujar:** vacío, cargando, error de una orden (texto, pista y código), agente parado, proyecto en pausa, proyecto sin
  nube, trabajo en curso con su avance, trabajo cortado, vídeo cambiado mientras se miraba, sesión caducada, confirmación con huella
  pendiente, aceptada y cancelada, y permiso pendiente.
- El diseño es especificación, no código: las historias rehacen cada pieza en React y no copian el HTML exportado.
- Claude Design exporta HTML y ZIP. Solo entra el contenido ya descomprimido. Las capturas en PNG no se guardan: las rechaza el control de
  medios. Un fotograma se representa con un SVG.
- Los nombres son inventados: `proyecto-a` y `proyecto-b`, con cuentas `@ejemplo.uno` y `@ejemplo.dos`. Se prueban títulos de 200 caracteres.
- Assumption: el diseño se piensa primero para el móvil, aunque el panel empiece solo en el Mac. Miguel lo confirma (pregunta 2 de la épica).
- Assumption: la interfaz va en español y sigue el tema claro u oscuro del sistema.
- Assumption: el agente prepara el diseño y Miguel lo aprueba. El PRD decía que lo diseña Miguel; si prefiere hacerlo él, recibe el encargo
  listo para pegar.
- Ficheros que crea: `docs/design/dashboard/`. Cambia `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y el sí de Miguel anotado.
