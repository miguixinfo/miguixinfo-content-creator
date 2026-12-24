---
id: 2
type: spike
title: "¿Funciona ElevenLabs con httpx a través del proxy de la nube?"
parent: epic-generation-studio
covers: []
okrs: []
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

after: []
refined: true
hitl: false
risk: medium
---

# ¿Funciona ElevenLabs con httpx a través del proxy de la nube?

## Description

La clave de ElevenLabs no la ve ningún programa: el proxy de la nube la añade a la petición a `api.elevenlabs.io`. El
sistema actual lo usa con `urllib`. El nuevo usará httpx, que trata a su manera el proxy y los certificados (AD-10).

También falta un número para la puerta de presupuesto: cuántos créditos cuesta un carácter y si el texto vecino se cobra. La
guía antigua habla de medio crédito por carácter, sin medirlo. La respuesta la espera la historia 3.

## Approach

1. Escribir fuera del repositorio un programa con httpx, sin leer ni enviar ninguna clave.
2. Calcular el gasto máximo y compararlo con `spending_limit` de `mcc.workspace.api` y con lo gastado hoy en `RUTINA.md`.
3. Mostrar el plan sin llamar. Solo con `--execute` se hace la llamada.
4. Pedir una frase inventada de unos 80 caracteres a `with-timestamps`, con la voz Fernando y sus ajustes actuales.
5. Repetirla una vez con texto vecino y otra semilla, para comparar el coste.
6. Anotar código, nombres de cabecera, valor de `character-cost`, tiempo de respuesta y forma del JSON.
7. Comprobar sin gastar qué ocurre con la red cortada y con el certificado del entorno ausente.
8. Anotar resultado y consecuencia para AD-10 y AD-11 en `docs/decisions.md`.

Tiempo máximo: medio día, dos llamadas de pago y 200 créditos. Da el visto bueno la PO.

## Acceptance Criteria

1. **Llamada real:** Decir si httpx obtiene audio y tiempos por carácter sin cabecera de autenticación.
   Verify: código de respuesta y forma del JSON en `docs/decisions.md`, entrada SP-14.
2. **Coste:** Dar los créditos por carácter y decir si el texto vecino se cobra.
   Verify: tabla en `docs/decisions.md`, entrada SP-14.
3. **Proxy y certificados:** Decir qué configuración de httpx hace falta, si hace falta alguna.
   Verify: `docs/decisions.md`, entrada SP-14.
4. **Gasto dentro del tope:** Mostrar el tope vigente, lo ya gastado ese día y lo gastado por la prueba.
   Verify: cifras en `docs/decisions.md` y en la PR.
5. **Decisión:** Decir si AD-10 se mantiene y qué estimación usa la historia 3.
   Verify: `docs/decisions.md`, entrada SP-14, enlazada desde las Notes de la épica.
6. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-14)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-14)

## Notes

- Reglas de seguridad: la clave no se busca, no se imprime y no se pide por el chat. Las cabeceras se anotan por su nombre;
  solo se copia el valor de `character-cost`. El audio queda en una carpeta temporal. De `/mnt/project-files/` solo se lee
  `diario/RUTINA.md`, y no se escribe nada.
- Assumption: la puerta de presupuesto nace en la historia 3, así que este spike usa el tope ya importado (1.000 créditos al
  día y 15.000 al mes) y comprueba a mano el gasto del día. Si no cabe o `spending_limit` lo deniega, no se llama.
- Assumption: un 401 significa que esta sesión no está en el entorno que inyecta la clave. Se anota y la PO lo repite en ese
  entorno. No se prueba otra vía.
- El gasto de la prueba no estará en el libro de gasto. La entrada SP-14 lo deja escrito, con fecha.
- El programa no entra en el repositorio. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-14 anotado.
