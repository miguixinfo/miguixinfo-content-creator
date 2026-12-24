# Instrucciones para `studio/`

El estudio dibuja los vídeos generados: el motor, las piezas comunes y la plantilla. Lo común está en el
[AGENTS.md](../AGENTS.md) de la raíz. El guion y las escenas de un vídeo **no** van aquí: viven en la carpeta del vídeo,
en el almacén (AD-17).

```text
engine/v1/motor.js   motor v1: subtítulos, planetas, utilidades y `montar()`
pieces/noche.js      luna, cielo y pueblo nevado
pieces/loteria.js    bola, bombo, décimo y nieve
templates/v1.html    la página que une todo
package.json         hyperframes, gsap y la tipografía, con versiones exactas y su lock
```

## Reglas

- `engine/v1/` está protegida. El motor y las piezas son los del sistema anterior, byte a byte: no se formatean ni se
  corrigen. Un cambio visible es el motor `v2`; una pieza nueva es una PR. `tests/unit/test_studio.py` guarda sus huellas.
- Nada de medios, fuentes ni binarios en git, y nada de red: ni CDN ni fuentes remotas. GSAP y la tipografía salen de npm.
- Todo lo que cambia entre fotogramas se calcula con el tiempo: sin `Math.random`, sin reloj (SP-4).
- Las dependencias se instalan con `npm ci --prefix studio`. `mcc` nunca las instala.

## Montar un vídeo

`mcc video compose <video_id> --project <p> [--dry-run]` lee de la carpeta del vídeo:

- `script.json`: `engine` (`v1`), `pieces` (`noche`, `loteria`), `aspect` y `fps`.
- `scenes.js`: las escenas, que terminan en `montar([[frase, (u, t, empieza) => {…}], …])`. No puede contener
  `</script` ni `<!--`.
- `voice/`: los tiempos y la toma que deja `mcc voice take --execute`.

La tipografía es `library/assets/f.woff2` del proyecto si existe; si no, la de npm.

Cada pieza declarada se antepone a las escenas, en su orden, como hacía `cat`. `noche` y `loteria` definen las dos
`mil`: se declara una u otra, no las dos.
