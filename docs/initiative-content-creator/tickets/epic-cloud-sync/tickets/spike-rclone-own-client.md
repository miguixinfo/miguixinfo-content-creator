---
id: 1
type: spike
title: "¿Mueve rclone varios GB con cliente propio, también desde la nube?"
parent: epic-cloud-sync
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

# ¿Mueve rclone varios GB con cliente propio, también desde la nube?

## Description

La sincronización se apoya en rclone y en Google Drive, y nada de eso se ha probado aquí. AD-12 supone que rclone guarda una
copia de cada archivo que reemplaza y que Drive da la huella SHA-256 sin bajar el archivo. Tampoco se sabe si una sesión de
nube puede usar el permiso de Miguel sin que la clave acabe en un archivo del almacén.

La respuesta la esperan las cuatro historias de la épica. Miguel hace una parte, porque nadie más puede: crea el cliente
OAuth en Google y da el permiso en el navegador de su Mac. Sus pasos están en «Lo que hace Miguel»: menos de 15 minutos.

## Approach

1. Probar sin Miguel, con un remoto de carpeta local, los puntos que no dependen de Google.
2. Preparar para Miguel una página con sus pasos, sin pedirle claves por el chat.
3. Esperar a que Miguel confirme que el permiso está dado en el Mac y guardado en el entorno de nube.
4. Leer el espacio libre con `rclone about`; si no hay 10 GB libres, reducir la prueba a 500 MB.
5. Subir y bajar 3 GB sintéticos: un archivo de 2 GB y 200 de 5 MB, comparando huellas.
6. Reemplazar un archivo con `--backup-dir`, cortar el proceso a la mitad y mirar qué queda.
7. Listar con SHA-256; crear a mano un nombre repetido y un acceso directo, y volver a listar.
8. Repetir una subida y una bajada de 500 MB desde una sesión de nube.
9. Repetir una lectura a los 8 días para saber si el permiso sigue vivo.
10. Anotar cifras y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día, más la lectura del día 8. Tope: 5 GB subidos. Las historias pueden empezar sin esperar a ese día.
Da el visto bueno la PO.

## Acceptance Criteria

1. **Ida y vuelta:** Decir cuánto tardan 3 GB en subir y en bajar, y si las huellas coinciden.
   Verify: tabla en `docs/decisions.md`, entrada SP-5.
2. **Huella en la nube:** Decir cuántos archivos llegan con SHA-256 en el listado, sin bajarlos.
   Verify: `docs/decisions.md`, entrada SP-5.
3. **Reemplazo:** Decir si `--backup-dir` conserva la versión anterior y qué se ve en la nube si se corta entre medias.
   Verify: listado antes, durante y después, en la entrada SP-5.
4. **Subida cortada:** Decir si un archivo a medio subir llega a verse con su nombre final.
   Verify: `docs/decisions.md`, entrada SP-5.
5. **Rarezas de Drive:** Decir cómo salen en el listado dos archivos con el mismo nombre, un acceso directo y un documento de
   Google.
   Verify: `docs/decisions.md`, entrada SP-5.
6. **Errores reconocibles:** Dar el código de salida y el mensaje de rclone sin permiso, sin red y sin espacio o cuota.
   Verify: tabla en `docs/decisions.md`, que separe lo provocado de lo tomado de la documentación.
7. **Desde la nube:** Decir si una sesión de nube sube y baja, y dónde queda la credencial.
   Verify: `docs/decisions.md`, entrada SP-5, con los nombres de las variables y ningún valor.
8. **Caducidad:** Decir si el permiso sigue vivo a los 8 días.
   Verify: `docs/decisions.md`, entrada SP-5, con las dos fechas. La segunda llega en una PR aparte y no retrasa la historia 2.
9. **Decisión:** Decir si AD-10 y AD-12 se mantienen y con qué opciones de rclone trabaja la historia 2.
   Verify: `docs/decisions.md`, entrada SP-5, enlazada desde las Notes de la épica.
10. **Visto bueno:** La PO acepta la conclusión.
    Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-cloud-sync/epic-cloud-sync.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-5) y docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#preguntas-abiertas (OQ-7 y OQ-8)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#pruebas-previas-spikes (SP-5)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-12--sincronizar-es-copiar-con-detección-de-conflictos (AD-12) y docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#sincronización-e06
- research — docs/research/C-storage-publish-trends.md, sección 1
- docs — https://github.com/rclone/rclone/blob/v1.76.1/docs/content/drive.md (cliente propio, ámbitos, huellas y límites)

## Notes

- Risk: medio, porque una respuesta negativa cambia AD-12 antes de escribir código, pero no toca nada que ya funcione.
- **Lo que hace Miguel (menos de 15 minutos).** Los pasos 1 a 3 valen desde el móvil; el 4 y el 5, solo en su Mac.
  1. En Google Cloud, crear un proyecto y activar «Google Drive API».
  2. En la pantalla de consentimiento, elegir «External», añadir su correo y pulsar «Publish app». Si se queda en pruebas, el
     permiso caduca a los 7 días.
  3. Crear un cliente OAuth de tipo «Desktop app».
  4. En el Mac, pegar en la Terminal la orden que le da el agente. Pide el identificador y el secreto ahí, no en el chat; abre
     el navegador y Miguel acepta.
  5. Copiar los valores que muestra la Terminal en los secretos del entorno de nube de Claude.
  6. Contestar en el chat a dos preguntas: cuánto espacio de Drive quiere dedicar y qué modelo de Mac tiene.
- No debe crear a mano la carpeta de destino: con el ámbito `drive.file`, rclone no la vería y crearía otra igual.
- Reglas de seguridad: solo archivos sintéticos, en la carpeta propia `mcc-spike-sp5`. Ninguna clave se imprime, se pide por el
  chat ni se guarda en el repositorio o el almacén. No se usan `sync`, `bisync`, `purge` ni `delete`: la carpeta de prueba la
  borra Miguel desde Drive. Ampliación del 2026-12-28 (historia 6.6): se permite `deletefile --drive-use-trash=true`, un
  archivo por llamada, como dice [Papelera de Drive](../../../../decisions.md#papelera-de-drive-ampliación-de-sp-5-2026-12-28).
- Leído en la documentación de rclone 1.76.1 el 2026-12-25: el cliente compartido se retira durante 2026; Drive admite SHA-256,
  pero a una pequeña parte de los archivos puede faltarle; con `drive.file` solo se ve lo creado por ese mismo cliente, así que
  el Mac y la nube deben usar el mismo; el límite de subida es de unos 750 GiB al día.
- Medido el 2026-12-25 desde una sesión de nube: responden `www.googleapis.com`, `oauth2.googleapis.com` y las descargas de
  GitHub; `rclone.org` y `downloads.rclone.org` están bloqueados. rclone se baja de GitHub y se comprueba su SHA-256.
- Assumption: el ámbito es `drive.file` (OQ-8). Si Miguel quiere que se vea lo que él sube desde el móvil hace falta `drive`, que
  da acceso a todo su Drive.
- Assumption: el remoto se llama `mccdrive` en todas las máquinas. Sin guiones, para poder definirlo con variables
  `RCLONE_CONFIG_MCCDRIVE_*` en la nube.
- Assumption: la credencial de rclone es una excepción a AD-10. rclone la lee de su archivo o de sus variables, y `mcc` nunca la
  ve. El arquitecto la confirma con el resultado.
- El programa de prueba no entra en el repositorio; la entrada describe el método. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-5 anotado.
