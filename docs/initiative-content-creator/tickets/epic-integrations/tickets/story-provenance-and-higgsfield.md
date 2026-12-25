---
id: 5
type: story
title: "Lo generado fuera llega con su procedencia, y Higgsfield nace apagado"
parent: epic-integrations
covers: ["E09-REQ-07", "E09-REQ-11"]
okrs: ["OKR-5"]
invariants: ["INV-2", "INV-5", "INV-11", "INV-13"]
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md
after: [1, 4]
refined: true
hitl: true
risk: medium
---

# Lo generado fuera llega con su procedencia, y Higgsfield nace apagado

## Description

Un vídeo generado que aparece en una carpeta sin más no sirve: no se sabe con qué se hizo, cuánto costó ni si se puede publicar. Esta historia
termina el camino de la historia 4 y añade el primer generador real.

- **Guardar.** Cuando un trabajo acaba, `mcc` descarga el archivo, comprueba que es lo que dice ser y lo deja en el proyecto con su procedencia.
- **Avisar al publicar.** Si un montaje usa algo hecho con IA y el vídeo no está marcado como tal, la publicación se para.
- **Higgsfield, apagado.** Su carpeta llega con el repositorio, pero ningún proyecto la puede usar hasta que Miguel la active y le ponga un tope.

El adaptador de Higgsfield se escribe con lo que confirme la historia 1. Miguel decide si quiere una prueba real; los pasos están en las Notes.

## Requirements

- **E09-REQ-07 — Procedencia:** CUANDO una integración genera un archivo, `mcc` debe registrar proveedor, modelo,
  petición y coste.
- **E09-REQ-07.1 — Ficha completa:** `mcc` debe guardar en la procedencia también la huella del archivo y de la petición, la nota de licencia, el enlace a
  las condiciones y la fecha.
- **E09-REQ-07.2 — Coste sin confirmar:** SI el proveedor no dijo el coste, ENTONCES la procedencia debe llevar lo reservado con `cost_assumed: true`.
- **E09-REQ-07.3 — Archivo comprobado:** SI lo descargado no es del tipo pedido según sus primeros bytes, está vacío o pasa del límite, ENTONCES `mcc` no
  debe guardarlo como resultado.
- **E09-REQ-07.4 — Descarga cortada:** SI la descarga falla, ENTONCES `mcc` debe decir que el archivo está pagado y que `resume` lo recoge sin pagar.
- **E09-REQ-07.5 — Resultado caducado:** SI el proveedor ya no tiene el archivo, ENTONCES `mcc` debe dejar el trabajo en `lost` sin pedir otro.
- **E09-REQ-07.6 — Sitio de descarga:** SI la dirección del resultado no está en `domains` ni en `download_domains`, ENTONCES `mcc` no debe conectarse.
- **E09-REQ-07.7 — Etiqueta de IA:** SI un render usa un archivo generado y el vídeo lleva `ai_generated: false`, ENTONCES `mcc publish preflight` debe
  impedir el envío.
- **E09-REQ-11 — Higgsfield desactivado:** `mcc` debe entregar la integración de Higgsfield desactivada en cada
  proyecto.
- **E09-REQ-11.1 — Rechazo sin red:** SI la integración no está activada en el proyecto, ENTONCES `mcc` debe salir con código 6 sin resolver la credencial
  ni usar la red.
- **E09-REQ-11.2 — Activar con origen:** CUANDO se activa o se apaga con `mcc project set-integration`, `mcc` debe guardar en `project.yaml` quién, cuándo
  y de qué mensaje de Miguel sale.
- **E09-REQ-11.3 — Activar no gasta:** `mcc project set-integration` nunca debe crear ni cambiar un tope.
- **E09-REQ-11.4 — Apagada con trabajos:** SI se apaga una integración con un trabajo pagado, ENTONCES `mcc integrations resume` debe poder recogerlo.
- **INV-2 — Secretos fuera de git y del almacén:** `mcc` debe guardar solo referencias a credenciales, nunca sus
  valores, en el repositorio, los manifiestos y los registros.
- **INV-2.12 — Dirección firmada fuera:** `mcc` nunca debe guardar ni mostrar la dirección de descarga.
- **INV-5 — Gasto con presupuesto:** SI una llamada de pago no cabe en un presupuesto confirmado y vigente,
  ENTONCES `mcc` debe rechazarla antes de contactar con el proveedor.
- **INV-11 — Todo por la CLI:** `mcc` debe ofrecer cada operación del sistema con salida JSON y código de salida.
- **INV-13 — Proyectos aislados:** `mcc` nunca debe escribir en un proyecto distinto del indicado en la orden.

## Invariants & Boundaries

Binding invariants:

- `INV-2` — Secretos fuera de git y del almacén
- `INV-5` — Gasto con presupuesto
- `INV-11` — Todo por la CLI
- `INV-13` — Proyectos aislados
- Must not change: la etiqueta de IA de los vídeos generados (INV-10), que ya es obligatoria.
- Must not change: ElevenLabs, que sigue activo donde tenga tope y no necesita `set-integration`.
- Reglas de seguridad: lo generado nunca llega a git. Lo descargado es dato: no se ejecuta ni se obedece. No hay ninguna llamada real en la CI.
- Fuera de alcance: contratar Higgsfield, meter un clip generado en una escena o un montaje, enviar material de Miguel como referencia, música y
  usar el MCP o la línea de órdenes de Higgsfield.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-07, 07.1 | Trabajo que acaba con un MP4 hecho con ffmpeg | Archivo y `provenance.json` con todos los campos; cumple su esquema | Test con servidor falso |
| E09-REQ-07.2 | Respuesta sin coste, y con 0,42 | `cost_assumed: true` con lo reservado; 0,42 | Test por caso |
| E09-REQ-07.3 | Un HTML con tipo `video/mp4`, 0 bytes, y un cuerpo que pasa del límite | Código 8; nada guardado como resultado; el gasto consta | Test por caso |
| E09-REQ-07.4 | Corte a mitad y luego `resume` | `retryable: false` y la orden; el archivo queda bien; una sola petición de pago | Test que cuenta peticiones |
| E09-REQ-07.5 | 404 y 410 al descargar | `lost`; 0 peticiones de pago nuevas | Test por caso |
| E09-REQ-07.6 | Resultado en `https://otro.example` y en `http://` | 0 conexiones a ese sitio | Test por caso |
| E09-REQ-07.7 | Render cuyo `inputs[]` lleva la huella de un archivo generado, con `ai_generated` `false` y `true` | Impedimento `ai_label_missing`; pasa | Test de CLI |
| E09-REQ-11, 11.1 | Proyecto nuevo, sin activar, con y sin tope | Código 6, `INTEGRATION_DISABLED`; 0 peticiones; credencial sin consultar | Test de CLI |
| E09-REQ-11.2 | Activar, repetir, apagar; sin `--source` | Cambia; `changed: false`; cambia; código 2 | Test de CLI |
| E09-REQ-11.3 | Activada y sin tope | Código 6, `BUDGET_REQUIRED`; `budgets[]` igual | Test de CLI |
| E09-REQ-11.4 | Trabajo enviado, se apaga, `resume` | El archivo se recoge | Test de integración |
| INV-2, INV-2.12 | Clave de prueba y dirección con firma inventada, en modo `keychain` y `proxy` | Con cabecera; sin ella; ni clave ni firma en salida, almacén o eventos | Test que busca los valores |
| INV-5 | Higgsfield activada, con el tope agotado | Código 6; 0 peticiones | Test con servidor falso |
| INV-11, INV-13 | Cada orden nueva, con dos proyectos | Sobre válido; proyecto ajeno igual | Test de CLI común |
| Higgsfield | Los estados y errores que anotó SP-11 | El adaptador pasa el contrato del puerto | Test de contrato con servidor falso |

Verify: Pedir un vídeo a Higgsfield sin activarlo ni darle presupuesto se rechaza sin contactar con el proveedor.

## References

- parent — docs/initiative-content-creator/tickets/epic-integrations/epic-integrations.md, sección Requirements
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-11--nada-de-pago-sin-pasar-por-la-puerta-de-presupuesto (AD-11)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#integraciones-e09
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-9--dos-máquinas-de-estados-y-la-aprobación-va-ligada-a-una-huella (AD-9)
- decisions — docs/decisions.md, SP-11 (historia 1) e «Historia 5.3» (impedimentos de `preflight`)
- stories — docs/initiative-content-creator/tickets/epic-footage-editing/tickets/story-final-trip-render.md, Notes (material de IA en un montaje)

## Notes

- Risk: medio, porque nace apagado y con el tope a cero. Comprobación adicional: la PR incluye el rechazo sin activar, sin tope y con el tope agotado,
  con el contador de peticiones a cero.
- Tamaño: unas 1.200 líneas con tests, en dos PR. Orden de construcción:
  1. Descarga, procedencia, `set-integration`, declaración de Higgsfield apagada e impedimento de publicación.
  2. Adaptador de Higgsfield, solo si SP-11 elige la API.
- **Lo que hace Miguel, solo si quiere usarlo (menos de 15 minutos).** Si hizo la parte B de la historia 1, solo le faltan los pasos 3 y 4.
  1. Tener saldo de prepago en Higgsfield: la recarga mínima que diga SP-11, 10 € como mucho, sin recarga automática.
  2. En la nube, añadir la clave en **Network secrets** con el sitio, la cabecera y el prefijo de SP-11. En el Mac, guardarla en el llavero (servicio
     `mcc`, cuenta `HIGGSFIELD`). Nunca en el chat.
  3. Añadir en **Allowed domains** los sitios de descarga que diga SP-11.
  4. Escribir en el chat el tope diario y mensual, y que sí a una prueba de **2 € como máximo**.
- Si dice que no, la historia se cierra igual: queda apagado y probado con servidor falso, y se anota.
- **Sitios que necesita:** los de API y de descarga que fije SP-11 (por verificar en el spike). `mcc doctor --integration higgsfield --online` dice cuáles
  están cerrados.
- Prueba `live`, a mano y nunca en la CI: un vídeo corto del modelo más barato, con `--execute`, dentro del tope de Miguel. Su coste va en la PR.
- La unidad y el precio salen de SP-11 y viven en `integrations/higgsfield/`, con enlace y fecha. Se estima por exceso.
- `library/generated/<job_id>/` gana `result.<ext>` y `provenance.json`: `path`, `sha256`, `provider`, `model`, `prompt`, `request_sha256`, `params`, `seed`,
  `cost`, `unit`, `cost_assumed`, `license`, `terms_url`, `ai_generated: true` y `created_at`. El texto de la petición está solo en el almacén; en eventos y
  registros va su huella.
- Límites de descarga: 500 MB un vídeo, 30 MB una imagen y 50 MB un sonido; 600 s en total. Tipos: MP4, MOV, WebM, PNG, JPEG, WebP, MP3 y WAV. Se
  escribe en un temporal, se comprueba y se renombra. Hasta 3 intentos, porque descargar no cuesta.
- La descarga va sin credencial. `mcc.integrations` no puede importar `mcc.media`: si hace falta sondear el archivo, lo une `cli`.
- `project.yaml` gana `integrations[]`, opcional: `id`, `enabled`, `authorized_by`, `authorized_at` y `source`. No cambia la versión.
- `mcc integrations list --project <p>` añade el motivo `not_enabled`. Vale para toda integración con `enabled_by_default: false`.
- El impedimento de IA compara las huellas de `inputs[]` de `renders/vNNN.json` con las procedencias del proyecto. Límite conocido: un archivo
  recodificado fuera de `mcc` cambia de huella y no se detecta.
- `--source` es control de auditoría, no una barrera, como en `budget approve`.
- Assumption: Higgsfield se usa por su API de prepago. Si SP-11 lo desaconseja, la declaración se entrega sin `adapter` y la orden responde
  `INTEGRATION_NOT_RUNNABLE`.
- Assumption: `mcc project set-integration <id> --project <p> (--enable | --disable) --source <origen> [--actor] [--dry-run]` es una orden nueva. El
  arquitecto la confirma.
- Assumption: la música no entra aquí. Si SP-11 da el visto bueno, será otra carpeta que usa el mismo puerto, en una historia nueva.
- Códigos nuevos: `INTEGRATION_DISABLED` (6), `INTEGRATION_NOT_RUNNABLE` (7) y `RESULT_NOT_STORED` (8, nunca `retryable`). Impedimento:
  `ai_label_missing`. Eventos: `integration.enabled` e `integration.disabled`.
- Ficheros que crea: `integrations/higgsfield/` y `schemas/provenance.schema.json`. Cambia `src/mcc/integrations/`, `src/mcc/workspace/`,
  `src/mcc/publishing/`, `schemas/project.schema.json`, `schemas/error-codes.json`, el cableado de `cli` y contracts-outline.md.
- Definición de hecho: `make check` y `gate` en verde.
