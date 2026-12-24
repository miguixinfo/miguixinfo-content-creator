---
id: 2
type: spike
title: "¿Puede un proyecto nuevo de Google publicar en YouTube con etiqueta de IA?"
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

# ¿Puede un proyecto nuevo de Google publicar en YouTube con etiqueta de IA?

## Description

El puerto `Publisher` separa subir de hacer público. En Instagram ya funciona así; en YouTube es una suposición: subir
en privado y pasar luego a público. Tampoco se sabe cuánto dura el permiso de un proyecto nuevo de Google ni cómo se
declara por la API que un vídeo está hecho con IA. Sin esa etiqueta, INV-10 impide publicar.

La historia 9 espera las tres respuestas. Miguel hace una parte: crea el canal, el proyecto de Google Cloud y su cliente
OAuth, y da el permiso en su navegador (OQ-5).

## Approach

1. Leer la documentación oficial vigente de subida, estado, cuota y contenido sintético o alterado.
2. Preparar para Miguel los pasos exactos en Google Cloud y en YouTube, sin pedirle claves por el chat.
3. Esperar a que Miguel confirme el canal y guarde la credencial donde `mcc` la resuelve por nombre.
4. Subir un clip sintético de 5 segundos en privado, con la declaración de IA.
5. Con el sí de Miguel en ese momento, pasarlo a público, comprobarlo y devolverlo a privado.
6. Comprobar desde la nube si el proxy puede renovar el permiso sin que el programa vea la clave.
7. Repetir una llamada de lectura a los 8 días para saber si el permiso sigue vivo.
8. Anotar respuestas y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día de trabajo, más la comprobación del día 8. Tope: 3 subidas. Da el visto bueno la PO.

## Acceptance Criteria

1. **Dos fases (SP-2):** Decir si un proyecto sin verificar sube en privado y pasa a público con otra llamada.
   Verify: `docs/decisions.md`, entrada SP-2, con el estado leído tras cada paso.
2. **Caducidad (SP-2):** Decir si el permiso sigue vivo a los 8 días y qué estado de la aplicación lo consigue.
   Verify: `docs/decisions.md`, entrada SP-2, con las dos fechas.
3. **Etiqueta de IA (SP-3):** Dar el campo de la API que declara el contenido de IA y probar que se lee después de
   escribirlo.
   Verify: `docs/decisions.md`, entrada SP-3.
4. **Credencial en la nube:** Decir si la rutina puede usar la credencial en la nube sin verla y, si no, dónde se
   ejecuta YouTube.
   Verify: `docs/decisions.md`, entrada SP-2.
5. **Cuota:** Dar cuánto consume una publicación completa y cuántas caben al día.
   Verify: `docs/decisions.md`, entrada SP-2, con enlace y fecha de la fuente.
6. **Decisión:** Decir si AD-14 se mantiene para YouTube.
   Verify: `docs/decisions.md`, enlazada desde las Notes de la épica.
7. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-publishing/epic-publishing.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-2 y SP-3) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-5)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-2 y SP-3)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#publicación-y-medición-e05 (tabla del puerto `Publisher`)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-14--publicar-en-dos-fases-y-sin-reintentar-la-segunda-adopted (AD-14) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- research — docs/research/C-storage-publish-trends.md, sección 3, «YouTube»

## Notes

- Risk: alto, porque sin etiqueta de IA o con un permiso que caduca cada semana no hay YouTube desatendido. Comprobación
  adicional: Miguel ve en YouTube Studio la declaración de IA del clip de prueba.
- Assumption: si no hay canal (OQ-5), el spike queda bloqueado. Solo detiene la historia 9; el resto de la épica sigue
  con Instagram.
- Assumption: el clip lo genera ffmpeg y no lleva la marca de @gravedad.opcional. Borrarlo del canal es decisión de
  Miguel.
- El paso a público es el único momento de este spike que se ve desde fuera; no se hace sin Miguel delante.
- El programa de prueba no entra en el repositorio; la entrada describe el método para repetirlo.
