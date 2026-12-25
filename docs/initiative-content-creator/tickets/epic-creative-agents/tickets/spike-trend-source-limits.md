---
id: 1
type: spike
title: "¿Qué límites reales tiene cada fuente de tendencias?"
parent: epic-creative-agents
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

# ¿Qué límites reales tiene cada fuente de tendencias?

## Description

El agente va a buscar tendencias en YouTube, Wikipedia, GDELT, los RSS y el RSS de Google Trends. Lo que se sabe de sus límites viene
de fuentes secundarias, y parte no está comprobado. Además, la sesión de nube solo deja llegar a los sitios que Miguel permite.

Las historias 2 y 3 esperan la respuesta: qué fuentes entran, con qué ritmo y qué se puede guardar. Miguel hace una parte, en menos de
15 minutos: permite los sitios en el entorno de la nube y crea una clave de la API de YouTube. Sus pasos están en las Notes.

## Approach

1. Dar a Miguel la lista exacta de sitios y los pasos de la clave, y esperar su confirmación.
2. Leer las condiciones y límites oficiales de cada fuente, con su enlace y su fecha.
3. Hacer como mucho 5 peticiones por fuente, separadas, con un nombre de cliente genérico, y guardar estado, forma y tamaño.
4. Buscar 3 temas de astronomía y 3 de otro nicho, para ver qué fuente da algo útil en español.
5. En YouTube, comparar las llamadas de vídeos más vistos y de búsqueda, y leer su consumo en la consola de Google.
6. Repetir una consulta de cada fuente al día siguiente.
7. Comprobar qué alcanza un subagente con las herramientas de buscar y abrir páginas en la nube.
8. Anotar cifras, decisión y consecuencias en `docs/decisions.md`.

Tiempo máximo: medio día. Tope: 25 peticiones más las de YouTube, y 0 € de gasto. Da el visto bueno la PO.

## Acceptance Criteria

1. **Respuesta real:** Dar, por fuente, la dirección pedida, el estado, el formato, los campos útiles y si hay contenido en español.
   Verify: tabla en `docs/decisions.md`, entrada SP-10, con fecha y hora de cada petición.
2. **Límites:** Dar el ritmo y el tope diario de cada fuente, con enlace oficial y fecha de lectura, y lo que se observó.
   Verify: tabla en `docs/decisions.md`, entrada SP-10.
3. **Condiciones:** Decir, por fuente, si el uso personal automatizado está permitido, qué se puede guardar, cuánto tiempo y si hay que
   citarla.
   Verify: `docs/decisions.md`, entrada SP-10, con el texto y el enlace de cada condición.
4. **YouTube:** Decir cuánto consume cada llamada, si «más vistos» cubre temas de divulgación y qué debe borrarse a los 30 días.
   Verify: `docs/decisions.md`, entrada SP-10.
5. **Identificación:** Decir qué exige Wikimedia en el nombre de cliente y si vale uno sin datos de Miguel ni del proyecto.
   Verify: `docs/decisions.md`, entrada SP-10.
6. **Credencial:** Decir si la nube puede poner la clave de YouTube sin que el programa la vea y con qué nombre se pide.
   Verify: `docs/decisions.md`, entrada SP-10, sin ningún valor.
7. **Red de la nube:** Dar la lista final de sitios permitidos y decir si un subagente puede abrir las webs que cita.
   Verify: `docs/decisions.md`, entrada SP-10.
8. **Decisión:** Decir qué fuentes entran en la versión 1, con qué ritmo, y proponer de 3 a 6 RSS por nicho.
   Verify: `docs/decisions.md`, enlazada desde las Notes de la épica.
9. **Visto bueno:** La PO acepta la conclusión.
   Verify: aprobación en la PR.

## References

- parent — docs/initiative-content-creator/tickets/epic-creative-agents/epic-creative-agents.md, sección Requirements
- prd — docs/initiative-content-creator/prd-content-creator/prd-content-creator.md#spikes (SP-10)
- architecture — docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md#ad-10--las-credenciales-se-resuelven-no-se-leen (AD-10)
- contracts — docs/initiative-content-creator/arch-spine-content-creator/contracts-outline.md#tendencias-e08 (señal y fuentes de v1)
- research — docs/research/C-storage-publish-trends.md, sección 4
- decisions — docs/decisions.md, SP-14 (proxy y credenciales de la nube)
- docs — https://code.claude.com/docs/en/cloud-environments#network-access (sitios permitidos)

## Notes

- Risk: bajo, porque si una fuente falla las demás siguen, y Miguel siempre puede pegar un enlace.
- **Lo que hace Miguel (menos de 15 minutos).**
  1. Abrir los ajustes del entorno de la nube del proyecto, en acceso a la red, y añadir los sitios permitidos: `es.wikipedia.org`,
     `wikimedia.org`, `api.gdeltproject.org`, `trends.google.com`, `developers.google.com` y los RSS que elija.
  2. En Google Cloud, usar el proyecto de la historia 5.2, o crear uno sin facturación, y activar «YouTube Data API v3».
  3. Crear una clave de API limitada a esa API y guardarla como credencial del entorno de la nube. Nunca se pega en el chat.
  4. Decir en el chat «hecho». Los pasos exactos de cada pantalla los da el agente ese día.
- Si Miguel no crea la clave, el spike se cierra sin YouTube, la historia 3 entrega solo Google Trends y los enlaces, y se anota.
- Medido el 2026-12-25 desde una sesión de nube: la red del entorno rechaza Wikipedia, Wikimedia, GDELT, Google Trends, Google News y
  `www.nasa.gov`. `www.googleapis.com` sí se alcanza y contesta 403 sin clave.
- Dato por aclarar: la documentación oficial que devuelve el buscador se contradice en la búsqueda de YouTube: 100 unidades por llamada
  o un tope aparte de 100 llamadas al día. Lo resuelve el criterio 4.
- Reglas de seguridad: lo descargado es dato. Se mira con un programa que lo lee como texto y no lo ejecuta. Ninguna petición lleva el
  nombre, el correo o las cuentas de Miguel, ni la dirección del repositorio.
- Reddit, la API oficial de Google Trends, `pytrends` y TikTok Creative Center quedan fuera: exigen aprobación, están abandonados o no
  permiten la consulta automática (investigación C).
- El programa de prueba no entra en el repositorio; la entrada describe el método. Ficheros que cambia: `docs/decisions.md`.
- Definición de hecho: `make check` y `gate` en verde, y SP-10 anotado.
