---
id: 1
type: spike
title: "¿Puede el panel usar el agente con la sesión de Miguel?"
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

# ¿Puede el panel usar el agente con la sesión de Miguel?

## Description

El panel hablará con un agente que trabaja en el Mac de Miguel. La arquitectura elige el SDK de agentes de Claude con la sesión de Claude
Code que Miguel ya tiene, sin clave de API. No está comprobado que funcione así, que pida permisos por pantalla ni que las condiciones de uso
lo admitan.

La historia 6 (pedir un cambio) y la 7 (permisos) esperan la respuesta. La historia 4 espera otra más corta: si el navegador de Miguel puede
pedir su huella en `http://localhost`. Miguel hace una parte, en menos de 15 minutos. Sus pasos están en las Notes.

## Approach

1. Leer las condiciones y la documentación oficial del SDK, con enlace y fecha de lectura.
2. Escribir un programa de usar y tirar que abra una sesión, mande un mensaje y enseñe los eventos.
3. Preparar a Miguel una sola orden que ejecute todas las pruebas en su Mac.
4. Probar permisos, interrupción, continuación y carga de skills en una carpeta vacía de prueba.
5. Probar qué ocurre sin sesión, sin red y con el límite del plan agotado, simulando lo que no se pueda provocar.
6. Probar en su navegador el registro y la firma con huella desde `http://localhost`.
7. Anotar resultados, decisión y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día. Tope: 10 mensajes cortos al agente, dentro del plan de Miguel, y 0 € de gasto. Da el visto bueno la PO.

## Acceptance Criteria

1. **Condiciones:** Decir si un panel personal, local y de un solo usuario puede usar el plan de Miguel, y qué lo haría dejar de valer.
   Verify: `docs/decisions.md`, entrada SP-12, con el texto, el enlace y la fecha de cada condición.
2. **Sesión sin clave:** Mandar un mensaje y recibir la respuesta sin `ANTHROPIC_API_KEY`, y decir qué pasa si esa variable existe.
   Verify: tabla en `docs/decisions.md`, entrada SP-12, con versiones del SDK, de Claude Code, de Node y de macOS.
3. **Eventos:** Dar los eventos del SDK que corresponden a `text`, `tool_start`, `tool_end`, `permission_request`, `done` y `error`.
   Verify: tabla en `docs/decisions.md`, entrada SP-12.
4. **Permisos:** Comprobar que una orden no permitida espera la respuesta, que negarla no la ejecuta y que la espera admite 10 minutos.
   Verify: `docs/decisions.md`, entrada SP-12, con el archivo de prueba que no llegó a crearse.
5. **Lo que no pregunta:** Listar qué acciones no llegan a pedir permiso: reglas de ajustes, lecturas y órdenes de solo lectura.
   Verify: `docs/decisions.md`, entrada SP-12, con la configuración exacta que usará la historia 6.
6. **Interrumpir y seguir:** Parar un trabajo a medias y continuar la conversación después de reiniciar el programa.
   Verify: `docs/decisions.md`, entrada SP-12.
7. **Skills:** Comprobar que la sesión carga `AGENTS.md`, las skills y los hooks del repositorio.
   Verify: `docs/decisions.md`, entrada SP-12, con una orden que el hook bloquea.
8. **Huella:** Registrar una clave con Touch ID y firmar con ella en `http://localhost`, en el navegador que usa Miguel.
   Verify: `docs/decisions.md`, entrada SP-12, con navegador, versión y si la firma dice que se verificó a la persona.
9. **Decisión:** Decir si AD-25 se mantiene. Si no, decir cuál de las salidas de las Notes se usa y qué historias cambian.
   Verify: `docs/decisions.md`, enlazada desde las Notes de la épica, y aprobación de la PO en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-12)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#panel-e10 (`AgentRunner` y Cuenta)
- research — docs/research/A-bmad-harness.md, sección 4
- docs — https://code.claude.com/docs/en/agent-sdk/permissions (orden en que se evalúa un permiso)
- docs — https://code.claude.com/docs/en/legal-and-compliance (condiciones de uso)
- docs — https://web.dev/articles/webauthn-rp-id (una clave de acceso pide un nombre de dominio, no una dirección IP)

## Notes

- Risk: medio, porque si no vale, la conversación en directo cambia; ver, recortar y aprobar no dependen de este spike, salvo la huella.
- **Lo que hace Miguel (menos de 15 minutos).**
  1. Comprobar en su Mac que `claude` está abierto con su cuenta.
  2. Ejecutar la orden que le da el agente y esperar a que pregunte.
  3. Contestar «no» al primer permiso y «sí» al segundo.
  4. Abrir la página de prueba y poner el dedo cuando el Mac lo pida, dos veces.
  5. Pegar en el chat el resumen que sale al final. No lleva claves ni nombres de cuenta.
- **Salidas si el SDK no vale:** (a) la misma interfaz `AgentRunner` sobre `claude -p`; (b) solo el buzón de la historia 6, que un agente
  abierto en otra ventana lee con `mcc`, sin mensajes en directo ni permisos en pantalla; (c) una clave de API con tope, que cuesta dinero y
  decide Miguel.
- Dato: leído el 2026-12-25, lo que aprueba una regla o un modo anterior nunca llega a `canUseTool`. El criterio 5 dice qué queda fuera.
- Dato: leído el 2026-12-25, Chromium admite claves de acceso en páginas `http` de `localhost`, y no en una dirección IP. Falta comprobar el
  navegador de Miguel.
- Reglas de seguridad: la prueba usa una carpeta vacía, sin el almacén ni cuentas. No se lee ni se copia la credencial de Claude Code.
- El programa de prueba no entra en el repositorio. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-12 anotado.
