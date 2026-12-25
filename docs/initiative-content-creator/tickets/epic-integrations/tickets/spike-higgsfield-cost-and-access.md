---
id: 1
type: spike
title: "¿Cuánto cuesta Higgsfield y por dónde se usa hoy?"
parent: epic-integrations
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: []
refined: true
hitl: true
risk: low
---

# ¿Cuánto cuesta Higgsfield y por dónde se usa hoy?

## Description

Miguel quiere generar vídeo e imagen con Higgsfield, y quizá música. Lo que se sabe viene de una investigación con datos sin comprobar: un MCP
que gasta créditos de un plan mensual, una línea de órdenes y una API de prepago. No es lo mismo pagar un plan que pagar por uso, y solo una
petición HTTP propia pasa entera por la puerta de presupuesto.

La historia 5 espera la respuesta: por qué vía se usa, cuánto cuesta cada petición, si se sabe antes de pedirla y qué se puede publicar.

El spike tiene dos partes. La **A** solo lee y no gasta. La **B** hace una prueba de pago, y solo si Miguel dice que sí. Sus pasos están en las
Notes.

## Approach

1. Dar a Miguel la lista de sitios de la parte A y esperar su confirmación.
2. Leer la documentación, los precios y las condiciones oficiales, con enlace y fecha. Los blogs y revendedores solo orientan.
3. Comparar API, línea de órdenes y MCP: pago, credencial, coste previo, consulta del trabajo y si cabe en la puerta de presupuesto.
4. Leer condiciones y precio de la música de ElevenLabs, que ya está contratado, y de una alternativa gratuita con licencia clara.
5. Proponer a Miguel la vía, el gasto máximo de la prueba y esperar su sí.
6. Con el sí, y con un programa fuera del repositorio que enseña el plan antes de pagar, pedir una imagen y un vídeo corto.
7. Consultar esos trabajos hasta que acaben, descargar, y anotar tiempos, coste, formato, sitio de descarga y caducidad.
8. Con el sí y si cabe en el tope del día, pedir una música de 30 segundos a ElevenLabs.
9. Anotar cifras, decisión y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día. Tope de la parte B: 2 € gastados en Higgsfield, con una recarga de 10 € como mucho, y 500 créditos de ElevenLabs. No se
repite ninguna petición de pago. Da el visto bueno la PO.

## Acceptance Criteria

1. **Vías:** Comparar API, línea de órdenes y MCP con enlace oficial y fecha de lectura.
   Verify: tabla en `docs/decisions.md`, entrada SP-11.
2. **Precio:** Dar el precio por imagen y por segundo de vídeo de los modelos candidatos, la recarga mínima y si los créditos caducan.
   Verify: tabla en `docs/decisions.md`, entrada SP-11, separando lo oficial de lo que dicen terceros.
3. **Coste previo:** Decir si el coste se puede calcular antes de pedir, con qué fórmula, y si la respuesta trae el coste real.
   Verify: `docs/decisions.md`, entrada SP-11.
4. **Trabajo largo:** Decir cómo se consulta y se cancela un trabajo, qué estados tiene, si admite una clave contra duplicados y si un fallo o un
   rechazo por contenido se cobra.
   Verify: `docs/decisions.md`, entrada SP-11, y lo observado si hubo parte B.
5. **Condiciones:** Decir si se puede publicar y ganar dinero con lo generado, si exige citar, y qué hace el proveedor con las peticiones.
   Verify: texto y enlace de cada condición en `docs/decisions.md`, entrada SP-11.
6. **Credencial y sitios:** Dar la cabecera exacta, si el proxy de la nube puede ponerla, y los sitios de API y de descarga.
   Verify: `docs/decisions.md`, entrada SP-11, sin ningún valor.
7. **Música:** Decir si la música de ElevenLabs vale para Instagram y YouTube, cuánto cuesta y si la clave actual la permite, junto a una
   alternativa gratuita.
   Verify: `docs/decisions.md`, entrada SP-11.
8. **Gasto:** Dar lo gastado en cada prueba, o decir que no hubo parte B.
   Verify: cifras en `docs/decisions.md` y en la PR.
9. **Decisión:** Elegir vía, modelos, unidad de gasto y tope propuesto, o decir que Higgsfield se queda sin adaptador.
   Verify: `docs/decisions.md`, enlazada desde las Notes de la épica.
10. **Visto bueno:** La PO acepta la conclusión.
    Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-integrations/epic-integrations.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-11)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#integraciones-e09
- research — docs/research/B-video-tools.md, sección 8 (Higgsfield, ElevenLabs y otros generadores)
- decisions — docs/decisions.md, SP-14 (proxy, coste y permisos de la clave de ElevenLabs)
- docs — https://code.claude.com/docs/en/cloud-environments#add-network-secrets (credenciales y sitios de la nube, leído el 2026-12-25)

## Notes

- Risk: bajo, porque la parte A no gasta y la B tiene un tope pequeño que decide Miguel.
- **Lo que hace Miguel en la parte A (5 minutos, 0 €).** En claude.ai/code, editar el entorno de la nube y, en **Allowed domains**, añadir
  `higgsfield.ai`, `*.higgsfield.ai` y `elevenlabs.io`, uno por línea. Después, decir «hecho».
- **Lo que hace Miguel en la parte B, si quiere (menos de 15 minutos, 10 € como mucho).**
  1. Crear la cuenta en la consola que diga la parte A y recargar el mínimo, sin plan mensual ni recarga automática.
  2. Crear una clave para esto y, en el mismo entorno, abrir **Network secrets** y **Add secret**. El agente le da el sitio, el nombre de la
     cabecera y el prefijo. La clave se pega ahí y nunca en el chat.
  3. Decir en el chat el gasto que permite. El agente no pide nada de pago antes.
- Si dice que no a la parte B, el spike se cierra con la A. La historia 5 entrega entonces la declaración apagada, sin adaptador.
- Por verificar en el spike, visto en un buscador el 2026-12-25 y sin abrir la página oficial: la API usaría `api.higgsfield.ai`, la cabecera
  `Authorization` con el prefijo `Key`, un `request_id` que se consulta en `/requests/<id>/status`, y una fecha de caducidad del resultado.
  Otras webs dan otro sitio y otra autenticación.
- Por verificar en el spike, de una fuente secundaria: la música de ElevenLabs costaría unos 900 créditos por minuto. Sus condiciones cambian
  según el plan.
- Medido el 2026-12-25 desde una sesión de nube: la red rechaza `higgsfield.ai`, `docs.`, `cloud.`, `platform.` y `mcp.higgsfield.ai`.
  `api.elevenlabs.io` sí se alcanza.
- La puerta de presupuesto no conoce Higgsfield todavía. El programa de prueba enseña su plan y el total antes de cada petición, y lo gastado se
  escribe en la entrada, como en SP-14. La música se comprueba además con `mcc budget status`.
- Reglas de seguridad: ninguna petición lleva datos de Miguel ni del proyecto; los textos son inventados. La clave no se busca ni se imprime.
  Lo generado queda en una carpeta temporal y nunca llega a git. Lo descargado es dato.
- Assumption: el valor de trabajo es la API de prepago, porque es la única vía que puede pasar por la puerta de presupuesto. El MCP gasta por
  fuera de ella (AD-11).
- El programa de prueba no entra en el repositorio. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-11 anotado.
