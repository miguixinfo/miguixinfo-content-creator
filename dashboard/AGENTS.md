# Instrucciones para `dashboard/`

El panel: un servidor local y la página que solo Miguel abre (E10, AD-25 y AD-26). Lo común está en el
[AGENTS.md](../AGENTS.md) de la raíz y el aspecto, en el [diseño](../docs/design/dashboard/README.md).

```text
src/server/   Hono: comprobaciones de cada petición, sesión y lanzador de `mcc`
src/web/      React: la página
src/shared/   lo que comparten; `generated/` sale de `schemas/` con `npm run types`
tests/unit/       sin Python ni red; con un `mcc` falso
tests/contract/   los campos que usa el panel, contra el `mcc` real
tests/smoke/      el panel compilado, arrancado como con `npm start`
tests/e2e/        Playwright y axe: el panel compilado en un navegador, con un almacén de ejemplo
```

## Reglas

- El servidor no lee manifiestos, el índice ni nada del almacén: lanza `mcc` (INV-11.20). Lo que puede importar es
  la lista cerrada de `tests/unit/isolation.test.ts`; añadir un módulo ahí se justifica en su comentario.
- Escucha solo en `127.0.0.1`. No añadas una opción de dirección.
- Toda orden nueva entra en la lista cerrada de `src/server/orders.ts`, con cada valor comprobado. Del navegador llegan
  identificadores, nunca rutas ni órdenes. Sus campos se anotan en `src/shared/api.ts` y en el test de contrato.
- Lo que cambia algo es un `POST` de la lista `DECISIONS` de `orders.ts`, con sus datos en el cuerpo y `--actor owner`. No
  lleva la señal de la petición: cerrar la página no corta una orden que escribe.
- Un recorte tarda: va por `src/server/jobs.ts`, no por `DECISIONS`. Lo anota en la carpeta de estado de `mcc`, nunca en el
  almacén, sin rutas ni textos de la cuenta. Un trabajo cortado no se repite solo.
- `src/server/events.ts` avisa de los cambios comparando `revision` de `mcc video list`; no vigila archivos.
- Solo `src/web/Deciding.tsx` decide, siempre sobre la versión que está en pantalla. Si el vídeo cambia o se pierde la
  conexión, sus botones se paran: no añadas otro camino para aprobar.
- Cada código de impedimento de `mcc` tiene su texto y quién lo resuelve en `src/web/obstacles.ts`; un test lo comprueba.
- De `data` solo sale lo que la orden declara en `src/server/orders.ts`. Un campo nuevo que la página use se añade
  ahí, en `src/shared/api.ts` y en el test de contrato; nunca rutas, permisos, topes ni credenciales.
- `src/server/media.ts` es el único sitio que abre un archivo del almacén: solo el que da `mcc asset resolve`, solo en
  `renders/`, sin enlaces y solo para leer. Ninguna ruta del disco sale en sus respuestas ni en la terminal.
- Un `<video>` no manda la cabecera de la sesión: `/media` usa una cookie propia, de solo lectura. No la aceptes en
  `/api`.
- El panel nunca copia un medio: ni a su carpeta, ni a un `blob:`, ni a la caché, ni con un _service worker_.
- El secreto de la sesión no se escribe en registros, errores, direcciones ni entornos. El enlace de entrada no va en
  los argumentos de ningún programa (se ven en `ps`): `browser.ts` lo escribe en un archivo temporal 0600 que se borra.
- Del `stderr` de `mcc` solo se escribe en la terminal un trozo, pasado por `redact.ts`; nunca en una respuesta.
- Como mucho 4 `mcc` a la vez y 32 órdenes esperando. Al cerrarse el panel o cortarse la petición, su `mcc` se mata.
- Los tests no dejan carpetas en el directorio temporal (`tests/support/tmpdir.ts` lo comprueba).
- La página no carga nada de otro servidor: nada de CDN, fuentes remotas, `data:` ni guiones o estilos en línea.
- Las respuestas de `mcc` son texto: nunca se insertan como HTML.
- `src/web/tokens.css` es copia exacta de `docs/design/dashboard/tokens.css` (un test lo comprueba). En `app.css` no
  hay colores propios, y en los componentes no hay `style=`.
- No se incluye ni se descarga ningún archivo de letra: la pila del diseño, por nombre.
- Dependencias con versión exacta y su lock. `.npmrc` impide que ejecuten guiones al instalar.

## Uso y comprobación

```bash
make dashboard                  # desde la raíz: instala, estilo, formato, tipos, tests, web compilada y humo
npm start --prefix dashboard    # arranca el panel, ya compilado
```

Las pruebas de navegador (`npm run test:e2e`, tras `npm run build`) necesitan ffmpeg, el `mcc` de `.venv/` y el
Chromium de Playwright; `MCC_E2E_CHROME=<ruta>` usa otro Chrome, como la CI. No ejecutes `playwright install` si ya
está instalado. Con `MCC_E2E_SHOTS=<carpeta fuera del repositorio>` dejan capturas de las pantallas
(INV-1: nunca en git). Los vídeos de prueba los dibuja ffmpeg en cada ejecución. `playwright-core` va fijado a la
versión de `@playwright/test`, para que `@axe-core/playwright` no traiga otra.

Necesita Node 22.22.2 o más. El panel usa el `mcc` de `.venv/` del repositorio y las variables `MCC_*` de almacén y
carpetas; `MCC_DASHBOARD_PORT` cambia el puerto (4180). `npm run test:contract` y `npm run test:smoke` (tras `npm run build`)
necesitan además el `mcc` de `.venv/`; si falta, fallan.
