---
id: 1
type: spike
title: "¿Sirve una sola aplicación de Meta para dos cuentas?"
parent: epic-publishing
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: true
hitl: true
risk: high
---

# ¿Sirve una sola aplicación de Meta para dos cuentas?

## Description

@gravedad.opcional publica con la credencial de un usuario del sistema de Meta que el proxy de la nube añade a cada
petición. AD-10 supone que una segunda cuenta puede colgar de esa misma credencial, porque el proxy inyecta por destino
y no puede elegir entre dos. Nadie lo ha probado.

De la respuesta dependen el adaptador de Instagram (historia 4), las mediciones (historia 6) y dar de alta otra cuenta
sin tocar código (OKR-2). Miguel hace una parte: asigna la segunda cuenta en su aplicación de Meta y, si quiere, añade
el permiso de estadísticas (OQ-14).

Meta bloqueó la aplicación el 2026-12-23, tras unos 15 ensayos de subida en dos días. No se sabe si fue la causa. Por
eso este spike hace las llamadas justas.

## Approach

1. Leer la documentación oficial de Meta: nivel de acceso, caducidad y permisos de un usuario del sistema.
2. Preparar para Miguel los pasos exactos en el panel de Meta, sin pedirle ninguna clave.
3. Esperar a que Miguel confirme que ha asignado la segunda cuenta y que el acceso no está bloqueado.
4. Listar las cuentas asignadas a la credencial, con una sola llamada de lectura.
5. Leer una publicación propia y sus estadísticas, con una llamada para cada cosa.
6. Con el sí de Miguel, subir un clip sintético a la segunda cuenta, sin publicarlo.
7. Anotar respuestas, número de llamadas y consecuencias en `docs/decisions.md`, sin identificadores ni claves.

Tiempo máximo: medio día, sin contar la espera a Miguel. Tope: 10 llamadas a Meta. Se para a la primera respuesta «API
access blocked» (subcódigo 5258005). Da el visto bueno la PO.

## Acceptance Criteria

1. **Dos cuentas:** Decir si la misma credencial ve y puede subir a las dos cuentas.
   Verify: `docs/decisions.md`, entrada SP-1.
2. **Acceso y caducidad:** Dar el nivel de acceso que hace falta y cuándo caduca la clave, con enlace y fecha de la
   fuente.
   Verify: `docs/decisions.md`, entrada SP-1.
3. **Estadísticas:** Decir qué métricas devuelve la credencial y qué error da la que no tiene permiso.
   Verify: tabla de métricas en `docs/decisions.md`, entrada SP-1.
4. **Errores:** Listar cómo distingue Meta una clave no válida, un permiso que falta y una aplicación bloqueada.
   Verify: tabla de errores en `docs/decisions.md`, entrada SP-1.
5. **Decisión:** Decir si AD-10 y AD-22 se mantienen y cómo elige `mcc` la cuenta.
   Verify: `docs/decisions.md`, entrada SP-1, enlazada desde las Notes de la épica.
6. **Nada publicado:** Comprobar que ninguna cuenta tiene una publicación nueva por este spike.
   Verify: recuento de publicaciones de las dos cuentas, antes y después, en la PR.
7. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-1) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-6 y OQ-14)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-1)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-22--medición-en-ventanas-fijas-y-solo-añadiendo (AD-22)
- research — docs/research/C-storage-publish-trends.md, sección 3, «Instagram (Reels)», y sección 5

## Notes

- Risk: alto, porque una prueba torpe puede volver a bloquear la única cuenta que publica. Comprobación adicional: la PR
  incluye la lista de llamadas hechas, con hora y resultado.
- Decision: 2026-12-24. Nada se publica, tampoco en la segunda cuenta: la subida sin publicar demuestra el acceso, y la
  primera publicación de una cuenta necesita el sí de Miguel (historia 10).
- Assumption: si Miguel no tiene aún la segunda cuenta (OQ-6), se contestan los puntos 2 a 4 con la actual, el punto 1
  queda abierto y la historia 4 puede empezar.
- Assumption: la clave sigue como secreto de red del entorno. Aquí se la nombra `INSTAGRAM_PRINCIPAL` y nadie la lee.
- Las llamadas se lanzan fuera de las horas de la rutina actual (09:39 y 20:48, Madrid), para no estorbarla.
- El programa de prueba no entra en el repositorio; la entrada describe el método para repetirlo.
