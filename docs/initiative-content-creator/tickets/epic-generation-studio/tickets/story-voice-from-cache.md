---
id: 4
type: story
title: "Un guion validado obtiene su voz, y lo ya pagado no se paga otra vez"
parent: epic-generation-studio
covers: ["E04-REQ-02", "E04-REQ-12"]
okrs: ["OKR-1"]
invariants: ["INV-2", "INV-5", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md

after: [3, "2.6", "3.3"]
refined: true
hitl: false
risk: high
---

# Un guion validado obtiene su voz, y lo ya pagado no se paga otra vez

## Description

El agente escribe un guion y necesita su voz con los tiempos de cada palabra. Cada voz pagada ya está guardada con una clave
que sale del texto y los ajustes. Si esa clave cambiara en un solo byte, habría que pagarlo todo otra vez.

- **Validar.** `mcc script validate` comprueba `script.json` y señala el campo que falla. Con un guion válido, el vídeo puede
  pasar a producción.
- **Conseguir la voz.** `mcc voice take` enseña qué hay guardado y qué costaría. Con `--execute` pide solo lo que falta.
- **Entregar.** Deja el audio a volumen constante y `timings.json`, con el segundo de cada frase y palabra.
- **No perder nada.** Lo recibido se guarda antes de hacer nada más con ello.

Nace el módulo `mcc.media`, con lo justo para decodificar y medir audio.

## Requirements

- **E04-REQ-02 — Caché de voz:** CUANDO un párrafo tiene el mismo texto, voz y ajustes que uno guardado, `mcc` debe usar el
  audio guardado sin llamar a ElevenLabs.
- **E04-REQ-02.1 — Misma clave:** `mcc` debe calcular la clave de caché con la fórmula del sistema actual, byte a byte.
- **E04-REQ-02.2 — Números sin tocar:** `mcc` debe conservar los números de `settings` como están escritos en el guion.
- **E04-REQ-02.3 — Plan:** CUANDO se ejecuta `mcc voice take` sin `--execute`, `mcc` debe mostrar los párrafos guardados,
  los que faltan y su coste, sin escribir.
- **E04-REQ-02.4 — Caché dañada:** SI un audio guardado no se puede leer o no corresponde al texto, ENTONCES `mcc` debe
  salir con código 3 sin volver a pagarlo ni cambiar el archivo.
- **E04-REQ-02.5 — Una vez cada texto:** SI dos órdenes de la misma máquina piden a la vez el mismo párrafo, ENTONCES
  `mcc` debe pagarlo una sola vez.
- **E04-REQ-02.6 — Mismos tiempos:** CUANDO la voz sale de la caché, `mcc` debe dar los mismos tiempos de frase y palabra
  que el sistema actual.
- **E04-REQ-02.7 — Repetir:** CUANDO se repite una orden ya completada, `mcc` debe responder con `data.changed: false`.
- **E04-REQ-02.8 — Guion no válido:** SI `script.json` no cumple su esquema, ENTONCES `mcc` debe salir con código 3 e
  indicar el campo.
- **E04-REQ-02.9 — Final sin subtítulo:** SI un párrafo no termina en un signo de corte, ENTONCES `mcc` debe rechazar el
  guion.
- **E04-REQ-02.10 — Guion y estado:** CUANDO se pide pasar de `script` a `production`, `mcc` debe exigir un guion válido.
- **E04-REQ-12 — Sin servicio de voz:** SI ElevenLabs no responde o rechaza la clave, ENTONCES `mcc` debe conservar los
  párrafos ya generados.
- **E04-REQ-12.1 — Reanudar:** CUANDO se repite la orden tras ese fallo, `mcc` debe pedir solo los párrafos que faltan.
- **E04-REQ-12.2 — Error claro:** SI ElevenLabs no responde o rechaza la clave, ENTONCES `mcc` debe salir con código 8 e
  indicar si vale la pena repetir: lo que pudo cobrarse no (decisión de la PO, 2026-12-24: lo que pudo cobrarse no se
  reintenta).
- **E04-REQ-12.3 — Sitio donde guardar:** SI la caché no admite escritura, ENTONCES `mcc` debe parar antes de pagar.
- **INV-5.9 — Guardado no cuesta:** CUANDO todos los párrafos están guardados, `mcc` debe terminar sin pedir concesión.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-5` — Gasto con presupuesto
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la fórmula de la clave y el corte de frases `v1` (AD-16). Las escenas ya hechas dependen de los dos.
- Must not change: un archivo de `shared/voice-cache/`. Se añade; no se reescribe ni se borra.
- Reglas de seguridad: los tests usan el servidor falso y audio generado con ffmpeg; una llamada real solo sale con
  `--execute` y concesión. No se lee `/mnt/project-files/`: la caché antigua entra en la historia 9. Ningún guion real
  entra en el repositorio.
- Fuera de alcance: revisar titubeos y repetir tomas (historia 5), subtítulos (historia 6) y copiar la caché antigua
  (historia 9).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-02, INV-5.9 | Párrafo ya guardado, proyecto sin tope | Audio y tiempos; 0 créditos y 0 peticiones | Test de CLI con servidor falso |
| E04-REQ-02.1, 02.2 | Los tres casos fijos de las Notes | Las tres claves esperadas; `0` y `0.0` dan distinta | Test de caracterización |
| E04-REQ-02.3 | Uno guardado de tres, sin `--execute` | Uno a 0 y dos con su coste; almacén sin cambios | Test de CLI |
| E04-REQ-02.4 | JSON cortado; texto distinto en `alignment` | Código 3; misma huella; 0 peticiones | Test por caso |
| E04-REQ-02.5 | Dos procesos con el mismo guion | Una petición | Test con dos procesos |
| E04-REQ-02.6 | Respuesta sintética con acentos, puntos suspensivos y toma única | Tiempos iguales a los del cálculo antiguo, con 3 decimales | Test de caracterización |
| E04-REQ-02.7 | Segunda ejecución | `changed: false`; mismas huellas | Test de CLI |
| E04-REQ-02.8, 02.9 | Sin `voice`; voz desconocida; párrafo sin punto final | Código 3 y el campo | Test de CLI por caso |
| E04-REQ-02.10 | `script` a `production` sin guion, con uno roto y con uno válido | Rechazo, rechazo y paso | Test de CLI |
| E04-REQ-12, 12.1 | El servidor falla en el tercer párrafo de cinco; se repite | Dos guardados; después, tres peticiones | Test de integración |
| E04-REQ-12.2 | 401, 503 y tiempo agotado | Código 8; `retryable` en `false`, `false` y `false` (decisión de la PO, 2026-12-24: lo que pudo cobrarse no se reintenta) | Test por caso |
| E04-REQ-12.3 | Caché de solo lectura | Error sin reserva ni petición | Test de integración |
| INV-2 | Todo lo escrito y registrado | Ningún valor de credencial | Test que lo busca |
| INV-13 | Vídeo de A con `--project B` | Código 4, sin cambios | Test de CLI |
| INV-11 | Cada orden nueva | Sobre válido y código de salida | Test de CLI común |

Verify: Repetir una voz de `cache-voz/` gasta 0 créditos y no llama al proveedor.

## References

- parent — docs/initiative-content-creator/tickets/epic-generation-studio/epic-generation-studio.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-16--la-caché-de-voz-y-los-tiempos-son-contratos-congelados (AD-16)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-28--absorber-primero-mejorar-después-adopted (AD-28)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#vídeo-generado-e04 (pasos 1 a 3)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#vídeo-generado-e04 (`script.json` y `timings.json`)
- migration — docs/initiative-content-creator/arch-spine-content-creator/migration-map.md#dónde-aterriza-cada-pieza (`voz.py`)
- decisions — docs/decisions.md, «Historia 2.6» (cada prueba es un puerto) y SP-14

## Notes

- Risk: alto, porque una clave distinta obliga a pagar de nuevo unas 50 voces. Comprobación adicional: calcular, sin copiar
  nada, las claves de los guiones 10, 11, 12, 20, 21 y 22 del estudio actual y ver que las seis están en `cache-voz/`.
- La clave son los 16 primeros caracteres del SHA-256 de `json.dumps([voice_id, cuerpo], sort_keys=True)`, con los valores por
  defecto de Python. `cuerpo` lleva `text` y `model_id`; `seed` y `voice_settings`, solo si existen. Casos fijos, con el
  `voice_id` inventado `VOZ_DE_PRUEBA` y el modelo `eleven_multilingual_v2`:
  - `Hola, mundo.`, sin semilla ni ajustes: `d79808495a13e81b`.
  - `¿Qué pasaría si la Luna cayera?`, semilla `2` y ajustes `stability` 0.6, `similarity_boost` 0.5, `style` 0,
    `use_speaker_boost` true y `speed` 1.05: `a873b4c0f6fd9a3d`.
  - Lo mismo con `style` 0.0: `dfac762925fd7086`.
- Tamaño: supera las 700 líneas con sus tests. Orden de construcción; la PO la divide por aquí si no se revisa en 15 minutos:
  1. Esquema del guion, `mcc script validate` y la prueba `valid_script` conectada a `video transition`.
  2. Clave, lectura y escritura de la caché.
  3. Cálculo de tiempos y `timings.json`.
  4. `mcc.media`: decodificar, medir y nivelar audio, y el perfil `studio` de `mcc doctor` con ffmpeg y sus filtros.
  5. `mcc voice take`, que une lo anterior con la puerta de la historia 3.
- `workspace` no puede importar módulos superiores: `cli` entrega la prueba del guion al construir las órdenes de vídeo. La
  fachada de `workspace` gana una forma de localizar la carpeta de un vídeo del proyecto indicado.
- Assumption: se admiten las voces Tony y Fernando. Una voz nueva se rechaza: su visto bueno es de Miguel (PRD).
- Assumption: `mcc voice take` pide `--execute` también si todo está guardado. Así la regla de AD-4 no depende de la caché.
- Assumption: un 5xx o un tiempo agotado cuentan como gastados, según la historia 3, y por eso no se repiten solos
  (decisión de la PO, 2026-12-24: lo que pudo cobrarse no se reintenta).
- Assumption: la prueba `valid_script` valida el archivo en ese momento. No guarda una nota aparte.
- Assumption: `duration_s` conserva el redondeo actual: fin del audio más 0,3 s, con dos decimales.
- La dependencia de `3.3` viene del orden de épicas del PRD; ningún requisito de esta historia usa el cerebro. Si E03 se
  retrasa, la PO puede retirarla.
- ffmpeg no se supone: los tests con medios lo necesitan en la CI. Esta historia permite cambiar
  `.github/workflows/ci.yml` solo para instalarlo en el trabajo `python`. Es una ruta protegida: necesita la aprobación de
  Miguel.
- Códigos nuevos: `SCRIPT_INVALID` y `VOICE_CACHE_INVALID` (3).
- Ficheros que crea: `src/mcc/media/`, `schemas/script.schema.json` y `schemas/timings.schema.json`. Cambia `src/mcc/voice/`,
  `src/mcc/workspace/`, el cableado de `cli` y `schemas/error-codes.json`.
- Definición de hecho: `make check` y `gate` en verde.
