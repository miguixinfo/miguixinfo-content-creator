---
type: initiative
title: "Un agente de IA crea, edita y publica el contenido de Miguel"
okrs: ["OKR-1", "OKR-2", "OKR-3", "OKR-4", "OKR-5", "OKR-6"]
sources:
  - docs/initiative-content-creator/brief-content-creator/brief-content-creator.md
  - docs/initiative-content-creator/prd-content-creator/prd-content-creator.md
companions:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
  - docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
after: []
risk: high
---

# Un agente de IA crea, edita y publica el contenido de Miguel

## Description

Un repositorio da a un agente de programación proyectos separados, un cerebro, skills, herramientas de creación y
edición, publicación y un panel local. El código está en GitHub; los medios, nunca. Parte del
[brief](brief-content-creator/brief-content-creator.md), cuyas decisiones D1 a D11 son vinculantes, y del
[PRD](prd-content-creator/prd-content-creator.md).

## Outcome

Miguel dirige varias cuentas y monta sus viajes sin saber editar: el sistema nuevo publica 7 días seguidos sin la
carpeta antigua y entrega un primer montaje de un viaje con los originales intactos.

## OKRs

Las bandas son propuesta del PM (OQ-1). Las contramedidas CM-1 a CM-3 están en el
[PRD](prd-content-creator/prd-content-creator.md#okr).

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Children |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | **Relevo de la rutina**: Días seguidos en los que cada hueco previsto se publica una vez o se salta con motivo escrito, sin usar la carpeta antigua | 0 | 7 | 14 | 30 | Historial de publicaciones de `mcc`, cada domingo desde el relevo | E01, E02, E04, E05 |
| OKR-2 | **Alta sin código**: Hasta dónde llega un segundo proyecto sin cambios en el repositorio | No hay proyectos | Vídeo aprobado | Publicado en su propia cuenta | Publicado en Instagram y en YouTube | `git diff` vacío y estado del proyecto, al cerrar E05 | E02, E04, E05 |
| OKR-3 | **Aprendizaje cerrado**: Qué parte del ciclo se cumple con vídeos propios | Hay hipótesis; el ciclo no se ha completado | Todo vídeo publicado con 7 días tiene hipótesis y medición del día 7 | Un aprendizaje cambia de estado con datos propios | Cada idea nueva cita los aprendizajes que usa | Consulta al cerebro, cada domingo | E03, E05, E08 |
| OKR-4 | **Del viaje al montaje**: Hasta dónde llega una carpeta real de clips | No existe | Primer montaje completo y originales con el mismo hash | Además, 5 cambios pedidos en lenguaje natural, cada uno en su versión | Miguel aprueba el final sin abrir otro editor | Prueba de aceptación con material de Miguel, al cerrar E07 | E02, E07 |
| OKR-5 | **Ampliación por carpeta**: Qué se puede añadir solo con una carpeta que pasa `gate` | Cada herramienta se añade a mano | Una skill | Una skill y una integración | Las dos, y las usa un agente distinto de Claude Code | PR de prueba sin archivos del núcleo, al cerrar E09 | E01, E08, E09 |
| OKR-6 | **Dirección desde el panel**: Qué hace Miguel sin terminal | No hay panel | Ver y aprobar | Ver, aprobar, recortar y pedir un cambio | Una semana de revisión solo con el panel | Guion de aceptación hecho por Miguel, al cerrar E10 | E10 |

## Capabilities

El número de épica es el orden de construcción. La primera versión útil llega al cerrar E05.

| ID | Capability / Workstream | Owning Children | OKRs Moved |
| --- | --- | --- | --- |
| CAP-1 | **Gobierno y base del repositorio**: Cualquier agente puede abrir una PR y saber en minutos, por un único `gate`, si respeta las reglas del proyecto. | E01 — [epic-repo-foundation](tickets/epic-repo-foundation/epic-repo-foundation.md) | OKR-1, OKR-5 |
| CAP-2 | **Proyectos y almacén de contenido**: El agente abre un proyecto nuevo con una orden y siempre sabe en qué estado está cada vídeo, sin tocar código. | E02 — [epic-projects-and-store](tickets/epic-projects-and-store/epic-projects-and-store.md) | OKR-1, OKR-2, OKR-4 |
| CAP-3 | **Sincronización con la nube**: Miguel tiene el mismo proyecto en el Mac y en la nube sin que ninguna copia borre o pise nada en silencio. | E06 — [epic-cloud-sync](tickets/epic-cloud-sync/epic-cloud-sync.md) | Ninguno directo |
| CAP-4 | **Cerebro**: El agente trabaja con lo que ya se sabe de cada nicho, y sabe qué está probado y qué es solo una hipótesis. | E03 — [epic-brain](tickets/epic-brain/epic-brain.md) | OKR-3 |
| CAP-5 | **Estudio de creación de vídeo generado**: El agente convierte un guion en un vídeo listo para revisar, con un gasto que nunca pasa del tope confirmado. | E04 — [epic-generation-studio](tickets/epic-generation-studio/epic-generation-studio.md) | OKR-1, OKR-2 |
| CAP-6 | **Publicación, cola y medición multi-cuenta**: Cada cuenta publica a su hora una sola vez, sin la carpeta antigua, y cada vídeo vuelve con sus resultados. | E05 — [epic-publishing](tickets/epic-publishing/epic-publishing.md) | OKR-1, OKR-2, OKR-3 |
| CAP-7 | **Sala de edición de material real**: Miguel obtiene un primer montaje de su viaje y pide cambios con sus palabras, sin saber editar y sin riesgo para los originales. | E07 — [epic-footage-editing](tickets/epic-footage-editing/epic-footage-editing.md) | OKR-4 |
| CAP-8 | **Suite de agentes creativos y tendencias**: El agente propone ideas que dicen de dónde salen y qué prueban, y nadie revisa su propio guion. | E08 — [epic-creative-agents](tickets/epic-creative-agents/epic-creative-agents.md) | OKR-3, OKR-5 |
| CAP-9 | **Integraciones y extensibilidad**: Miguel pide probar un servicio nuevo y el agente lo añade con una carpeta, sin poder gastar más de lo permitido. | E09 — [epic-integrations](tickets/epic-integrations/epic-integrations.md) | OKR-5 |
| CAP-10 | **Panel de control**: Miguel revisa, recorta y pide cambios desde el navegador de su Mac, sin abrir una terminal. | E10 — [epic-dashboard](tickets/epic-dashboard/epic-dashboard.md) | OKR-6 |

## Invariants

`CUANDO` = WHEN, `MIENTRAS` = WHILE, `SI … ENTONCES` = IF … THEN, `DONDE` = WHERE, `debe` = shall.

- **INV-1 — Medios fuera de git:** SI un commit o una PR contiene un archivo de medios fuera de la carpeta de
  fixtures permitida, ENTONCES las guardas del repositorio deben rechazarlo.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-3 — Almacén fuera de git:** SI `MCC_CONTENT_ROOT` apunta dentro de un árbol de git, ENTONCES `mcc` debe
  terminar con error antes de escribir nada.
- **INV-4 — Originales intactos:** `mcc` nunca debe modificar, mover ni borrar un original.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la
  publicación, ENTONCES `mcc` debe rechazar el envío.
- **INV-7 — Una sola vez:** `mcc` nunca debe enviar de nuevo una publicación ya enviada mientras no conste que la
  red no la publicó.
- **INV-8 — Pausa inmediata:** MIENTRAS un proyecto está en pausa, `mcc` debe rechazar todos sus envíos.
- **INV-9 — Datos con fuente y fecha:** SI un dato externo no lleva fuente y fecha, ENTONCES `mcc` debe
  rechazar su registro como hecho.
- **INV-10 — Etiqueta de IA:** SI un vídeo generado va a publicarse sin la etiqueta de contenido de IA de la red,
  ENTONCES `mcc` debe rechazar el envío.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-12 — Sincronizar no borra:** `push` y `pull` nunca deben borrar un archivo en ningún extremo.
  SI Miguel no ha confirmado la lista exacta en esa ejecución, ENTONCES `mcc` debe rechazar quitar un archivo de la nube.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Done when

- La rutina de @gravedad.opcional cumple la banda aceptable de OKR-1 desde este repositorio y la carpeta antigua no se usa.
- Un segundo proyecto llega al menos a vídeo aprobado con `git diff` vacío (OKR-2) y todo vídeo publicado con 7 días tiene hipótesis y medición (OKR-3).
- Una carpeta real de clips produce un primer montaje completo con los originales intactos (OKR-4, INV-4).
- Una skill nueva se añade solo con una carpeta que pasa `gate` (OKR-5).
- Miguel ve y aprueba vídeos desde el panel sin terminal (OKR-6).
- La historia de git no contiene medios ni secretos (INV-1, INV-2).

## Boundaries

- Non-goal: servicio alojado, multiusuario o abierto a internet.
- Non-goal: medios en GitHub, tampoco con Git LFS.
- Non-goal: publicar o consultar redes por vías no oficiales, y TikTok automático en v1.
- Non-goal: vídeo generado de pago activado por defecto.
- Non-goal: ida y vuelta con editores gráficos; la exportación es de un solo sentido (D7).
- Touch point: sistema actual en `/mnt/project-files/` — solo lectura, sigue publicando hasta el relevo (D10); owner: epic-publishing para el relevo.
- Touch point: flujos reutilizables de miguixinfo-software-factory — se llaman desde la CI (D1); owner: epic-repo-foundation.
- Touch point: tareas programadas de Claude — llaman a `mcc`; owner: epic-publishing.

## References

- brief — docs/initiative-content-creator/brief-content-creator/brief-content-creator.md
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md, secciones Matriz de capacidades y Mapa de épicas
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md
- research — docs/research/A-bmad-harness.md, docs/research/B-video-tools.md, docs/research/C-storage-publish-trends.md

## Notes

El texto completo y el valor de trabajo de cada pregunta están en el
[PRD](prd-content-creator/prd-content-creator.md#preguntas-abiertas). Las que solo afectan a una épica se repiten en
su ficha.

- Decision: 2026-12-23. El reparto es el del mapa de épicas del PRD, sin cambios: una capacidad, una épica.
- Decision: 2026-12-23. Una historia es una rama y una PR revisable en 15 minutos (constitución de la factory). Por eso hay más historias por épica que las que sugiere BMAD.
- Decision: 2026-12-23. OQ-9 queda cerrada por AD-20: la ingesta copia los originales y `--reference` permite enlazarlos donde estén.
- Decision: 2026-12-23. E01 y E02 están refinadas. E03 a E10 tienen sus historias planificadas y se refinan al empezar cada una.
- Open question: OQ-1, ¿son correctas las bandas de los OKR? Valor de trabajo: las propuestas. La cierra Miguel.
- Decision: 2026-12-23. Miguel aprobó la especificación.
- Decision: 2026-12-23. OQ-2 queda cerrada: «Claude fusiona cada PR con `gate` en verde y revisión de otro agente; Miguel aprueba la especificación y los cambios de reglas.»
- Open question: OQ-3, ¿permite el plan de GitHub exigir `gate`? La cierra Miguel, en E01.
- Open question: OQ-4, OQ-5, OQ-6, OQ-13 y OQ-14 (prueba en paralelo, canal de YouTube, segunda cuenta, mediciones y permiso de estadísticas): afectan a E05. OQ-13 la cierra la PO; las demás, Miguel.
- Open question: OQ-7 y OQ-8 (espacio y alcance de Drive): afectan a E06. Las cierra Miguel.
- Open question: OQ-10 y OQ-15 (equipos de Miguel y envío de fotogramas al modelo): afectan a E07. Las cierra Miguel.
- Open question: OQ-11 (panel en el móvil): afecta a E10. La cierra Miguel.
- Decision: 2026-12-23. OQ-12 queda cerrada: «Miguel: todo de corrido, sin recortar; después se prueba y se afina.»
- Open question: OQ-16 (licencia de la tipografía): afecta a E04. La cierra el agente.
