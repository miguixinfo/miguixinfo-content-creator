# Instrucciones para `dashboard/`

El panel: un servidor local y la página que solo Miguel abre (E10, AD-25 y AD-26). Lo común está en el
[AGENTS.md](../AGENTS.md) de la raíz y el aspecto, en el [diseño](../docs/design/dashboard/README.md).

```text
src/server/   Hono: comprobaciones de cada petición, sesión y lanzador de `mcc`
src/web/      React: la página
src/shared/   lo que comparten; `generated/` sale de `schemas/` con `npm run types`
tests/unit/       sin Python ni red; con un `mcc` falso
tests/contract/   los campos que usa el panel, contra el `mcc` real
```

## Reglas

- El servidor no lee manifiestos, el índice ni nada del almacén: lanza `mcc` (INV-11.20). Solo los módulos de
  `tests/unit/isolation.test.ts` pueden leer archivos.
- Escucha solo en `127.0.0.1`. No añadas una opción de dirección.
- Toda orden nueva entra en la lista cerrada de `src/server/orders.ts`, con cada valor comprobado. Del navegador llegan
  identificadores, nunca rutas ni órdenes. Sus campos se anotan en `src/shared/api.ts` y en el test de contrato.
- El secreto de la sesión no se escribe en registros, errores, direcciones ni entornos.
- La página no carga nada de otro servidor: nada de CDN, fuentes remotas, `data:` ni guiones o estilos en línea.
- Las respuestas de `mcc` son texto: nunca se insertan como HTML.
- Dependencias con versión exacta y su lock. `.npmrc` impide que ejecuten guiones al instalar.

## Uso y comprobación

```bash
make dashboard                  # desde la raíz: instala, estilo, formato, tipos, tests y web compilada
npm start --prefix dashboard    # arranca el panel, ya compilado
```

Necesita Node 22.22.2 o más. El panel usa el `mcc` de `.venv/` del repositorio y las variables `MCC_*` de almacén y
carpetas; `MCC_DASHBOARD_PORT` cambia el puerto (4180). `npm run test:contract` necesita además uv con las dependencias
ya instaladas; si faltan, falla.
