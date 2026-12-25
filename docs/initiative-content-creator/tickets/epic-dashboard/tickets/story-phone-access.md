---
id: 9
type: story
title: "Miguel abre el panel en su móvil sin exponerlo a internet"
parent: epic-dashboard
covers: ["E10-REQ-09", "E10-REQ-10"]
okrs: ["OKR-6"]
invariants: ["INV-6", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [7]
refined: false
hitl: true
risk: high
---

# Miguel abre el panel en su móvil sin exponerlo a internet

## Description

Miguel mira casi todo desde el móvil. Esta historia le deja abrir el mismo panel en su teléfono, con el Mac encendido, sin que el panel escuche
en la red de casa ni en internet.

- **Un camino privado.** Un servicio de red privada en el Mac recibe la conexión cifrada del móvil y la pasa a `127.0.0.1`. El panel no cambia
  de dirección.
- **Encendido a propósito.** Está apagado hasta que Miguel lo enciende y dice qué aparato entra.
- **La misma firma.** El móvil registra su propia clave, con Face ID, autorizada desde el Mac.

**No está lista para construir.** La épica decía «sin móvil» y falta que Miguel confirme que lo quiere y cómo (OQ-11). Las demás historias no la
esperan: sus pantallas ya se prueban a 390 píxeles.

## Requirements

- **E10-REQ-09 — Solo local:** El panel debe escuchar solo en `127.0.0.1`.
- **E10-REQ-09.10 — Apagado:** MIENTRAS Miguel no active el acceso del móvil, el panel debe rechazar todo nombre que no sea `localhost`.
- **E10-REQ-09.11 — Un nombre exacto:** CUANDO el acceso está activo, el panel debe admitir solo el nombre privado configurado, por HTTPS.
- **E10-REQ-09.12 — Nunca público:** SI el servicio de red privada publica el panel en internet, ENTONCES el panel debe apagar el acceso y avisar.
- **E10-REQ-09.13 — Apagar:** CUANDO Miguel apaga el acceso, el panel debe cerrar en el momento las sesiones del móvil.
- **E10-REQ-10 — Petición ajena:** SI una petición no trae una sesión válida o viene de otro origen, ENTONCES el panel
  debe rechazarla.
- **E10-REQ-10.10 — Emparejar:** CUANDO un aparato entra por primera vez, el panel debe pedir un código de un uso que solo se ve en el Mac.
- **E10-REQ-10.11 — Fuerza bruta:** SI se fallan cinco códigos, ENTONCES el panel debe cerrar el emparejamiento.
- **E10-REQ-10.12 — Entrar con la clave:** CUANDO un aparato ya emparejado vuelve, el panel debe pedir su clave de acceso.
- **E10-REQ-10.13 — Quitar un aparato:** CUANDO Miguel quita un aparato en el Mac, el panel debe rechazar su sesión y su clave.
- **E10-REQ-10.14 — Clave ligada al nombre:** `mcc` debe aceptar una firma del móvil solo con la clave y el nombre que se registraron juntos.
- **INV-6 — Publicar con autorización:** SI el proyecto no tiene una autorización vigente que cubra la
  publicación, ENTONCES `mcc` debe rechazar el envío.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-6` — Publicar con autorización
- `INV-13` — Proyectos aislados
- Must not change: con el acceso apagado, el panel se comporta exactamente como en las historias 2 a 7.
- Reglas de seguridad: nunca se abre un puerto del router. El panel no guarda la cuenta ni las claves del servicio de red privada. Lo que dice ese
  servicio sobre quién entra no sustituye a la sesión.
- Fuera de alcance: dar acceso a otra persona, una aplicación para el móvil, avisos y usar el panel con el Mac apagado.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-09, 09.10 | Acceso apagado y encendido; puertos abiertos | Solo `127.0.0.1`; apagado, 403 con el nombre privado | Test que lee los puertos |
| E10-REQ-09.11 | Nombre parecido, subdominio, HTTP y cabeceras de reenvío inventadas | 403 | Test con tabla |
| E10-REQ-09.12 | Servicio falso que dice «público» | Acceso apagado y aviso | Test con servicio falso |
| E10-REQ-09.13, 10.13 | Apagar y quitar con una sesión abierta | 401 en la siguiente petición | Test de navegador |
| E10-REQ-10, 10.10, 10.11 | Código bueno, usado, caducado y cinco malos | Entra una vez; cerrado al quinto | Test con reloj falso |
| E10-REQ-10.12 | Volver con y sin la clave | Entra; no entra | Test con autenticador virtual |
| E10-REQ-10.14 | Firma del móvil con el nombre `localhost` y al revés | `OWNER_PROOF_INVALID` | Test de CLI |
| INV-6, INV-13 | Aprobar desde el móvil con dos proyectos | Firma guardada; proyecto ajeno igual | Test que compara huellas |
| Recorrido | El móvil de Miguel, en casa | Ve, recorta y aprueba un vídeo de prueba | A mano, con Miguel |

Verify: Con el acceso apagado el móvil no entra; encendido y emparejado, Miguel aprueba un vídeo de prueba desde su teléfono.

## References

- parent — docs/initiative-content-creator/tickets/epic-dashboard/epic-dashboard.md, sección Requirements
- design — `docs/design/dashboard/` (historia 8: pantallas a 390 píxeles)
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-11)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#decisiones-aplazadas («Acceso al panel desde el móvil», solo por red privada) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-25--panel-fino-y-solo-local-adopted (AD-25)
- research — docs/research/C-storage-publish-trends.md, sección 7 (Security)
- docs — https://web.dev/articles/webauthn-rp-id (una clave de acceso no admite una dirección IP)

## Notes

- Open question: OQ-11, ¿quiere Miguel el panel en el móvil, y le basta con una red privada como Tailscale en el Mac y en el teléfono? La cierra
  Miguel. Con su sí, la épica y el PRD cambian su límite, y esta historia pasa a `refined: true`.
- Open question: ¿solo en casa o también fuera? Valor de trabajo: solo en su red privada, sin nada público. Una red privada también llegaría
  desde fuera de casa; si Miguel no lo quiere, se limita ahí.
- Por qué no abrir el puerto en la red de casa: contradice E10-REQ-09, mandaría la sesión y los vídeos sin cifrar, y sin HTTPS y un nombre el móvil
  no puede usar la clave de acceso.
- Risk: alto, porque abre a otro aparato una puerta que mueve un agente. Comprobación adicional: revisión de seguridad por otro agente antes de
  probarlo con Miguel.
- Tamaño: unas 700 líneas con tests, en una PR.
- **Lo que hace Miguel (menos de 15 minutos).** Instalar la aplicación de red privada en el Mac y en el móvil con su cuenta, encender el acceso en
  el panel, escribir el código en el móvil, registrar Face ID y aprobar un vídeo de prueba.
- Por comprobar al refinar del todo: condiciones, precio y funcionamiento actuales del servicio. Su web no se pudo abrir desde la nube el 2026-12-25.
- El móvil no puede abrir el panel con el Mac dormido. Mientras, Miguel decide por el chat en los proyectos que no exigen firma.
- Assumption: `shared/owner-keys.json` guarda con cada clave el nombre para el que vale. La historia 4 ya lo prevé con `localhost`.
- Códigos nuevos: ninguno.
- Ficheros que cambia: `dashboard/`, `src/mcc/workspace/`, contracts-outline.md y `docs/decisions.md`.
- Definición de hecho: `make check`, `make dashboard` y `gate` en verde, y la prueba de Miguel anotada.
