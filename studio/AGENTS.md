# Instrucciones para `studio/`

El estudio dibuja los vídeos generados: el motor, las piezas comunes y la plantilla. Lo común está en el
[AGENTS.md](../AGENTS.md) de la raíz. El guion y las escenas de un vídeo **no** van aquí: viven en la carpeta del vídeo,
en el almacén (AD-17).

```text
engine/v1/motor.js   motor v1: subtítulos, planetas, utilidades y `montar()`
pieces/noche.js      luna, cielo y pueblo nevado
pieces/loteria.js    bola, bombo, décimo y nieve
pieces.json          piezas que no pueden ir juntas
scripts/sample-frames.mjs  fotogramas y hoja de `mcc video frames`, en Chrome sin red
scripts/offline.mjs        cómo se corta la red en todo Chrome que abre una composición
scripts/offline-flags.mjs  esas opciones y la vigilancia para el Chrome que abre HyperFrames al renderizar
scripts/offline-ports.mjs  anota en el Node de HyperFrames el puerto que el proxy deja pasar
tests/probe.mjs      abre composiciones en Chrome sin red y dice qué dibujan
templates/v1.html    la página que une todo
package.json         hyperframes, gsap y la tipografía, con versiones exactas y su lock
```

## Reglas

- `engine/v1/` está protegida. El motor y las piezas son los del sistema anterior, byte a byte: no se formatean ni se
  corrigen. Un cambio visible es el motor `v2`; una pieza nueva es una PR. `tests/unit/test_studio.py` guarda sus huellas.
- Nada de medios, fuentes ni binarios en git, y nada de red: ni CDN ni fuentes remotas. GSAP y la tipografía salen de npm.
- Todo lo que cambia entre fotogramas se calcula con el tiempo: sin `Math.random`, sin reloj (SP-4).
- Las dependencias se instalan con `npm ci --ignore-scripts --prefix studio` (lo hace `scripts/bootstrap.sh`). `mcc` nunca las instala;
  `mcc doctor --profile studio` dice si faltan Node, Chrome o las dependencias.
- **Cuidado:** `firma()` de `pieces/loteria.js` firma como `@gravedad.opcional`. Las escenas de otra cuenta no deben
  llamarla; una pieza con la firma como parámetro queda para más adelante.

## Pruebas en Chrome

`make studio` monta composiciones inventadas y las abre en Chrome con la red bloqueada (`tests/chrome/`, con
`studio/tests/probe.mjs`). Necesita Node 22.19 o más, Chrome (`MCC_CHROME_PATH` o los sitios habituales) y las
dependencias; si falta algo, fallan, no se saltan. `make check` no las ejecuta: en la CI las corre el trabajo `studio`.

`make render-tests` renderiza de verdad con HyperFrames (`tests/render/`) y necesita además ffmpeg y ffprobe. En la CI
las corre también el trabajo `studio`; ejecútalo al tocar el render, `studio/package.json` o `scripts/offline*.mjs`.

El navegador admitido para renderizar es el `chrome-headless-shell` de HyperFrames. Se descarga con
`node studio/node_modules/hyperframes/bin/hyperframes.mjs browser ensure` y `browser path` dice dónde está. `mcc` no lo
busca: ponlo en `MCC_CHROME_PATH`. Un Google Chrome completo puede pedir cosas a la red por su cuenta, y entonces el
render falla con un error que nombra el navegador.

## Montar un vídeo

`mcc video compose <video_id> --project <p> [--dry-run]` lee de la carpeta del vídeo:

- `script.json`: `engine` (`v1`), `pieces` (`noche`, `loteria`), `aspect` y `fps`.
- `scenes.js`: las escenas, que terminan en `montar([[frase, (u, t, empieza) => {…}], …])`. No puede contener
  `</script` ni `<!--`.
- `voice/`: los tiempos y la toma que deja `mcc voice take --execute`.

La tipografía es `library/assets/f.woff2` del proyecto si existe; si no, la de npm.

Cada pieza declarada se antepone a las escenas, en su orden, como hacía `cat`. Las que no caben en la misma página se
anotan en `pieces.json` y el guion que las junta se rechaza: `noche` y `loteria` definen las dos `mil`.

## Mirar un vídeo antes de renderizarlo

1. `mcc video frames <video_id> --project <p>` deja `qa/sheet-vNNN.jpg`: un fotograma por frase con su segundo
   (`--at <s>`, repetible, para otros segundos). Falla con código 3 si la página da errores, pide algo a la red, no carga
   la tipografía o un segundo sale vacío o distinto cada vez.
2. Mira la hoja. `--reviewed-by agent|owner --sheet qa/sheet-vNNN.jpg` anota que se ha visto. Con más de 200 frases
   salen varias hojas: míralas todas y repite `--sheet` con cada una.
3. Sin esa nota, `video transition … render` se rechaza. Cualquier cambio en el guion, la voz, las escenas, las piezas,
   el motor o la tipografía la deja sin valor.

## Renderizar

`mcc video render <video_id> --project <p>` pide la hoja revisada, dibuja con HyperFrames sin red en la carpeta de
trabajo, corrige el volumen, comprueba el archivo contra el perfil y, si pasa, lo guarda como `renders/vNNN.mp4` con
su `vNNN.json` y deja el vídeo en `review`. `--preview` es rápido, no pide la hoja y no cambia el estado.
