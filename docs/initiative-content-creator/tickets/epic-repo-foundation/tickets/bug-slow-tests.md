---
id: 12
type: bug
title: "Los tests tardan demasiado: `make check` pasa de quince minutos"
parent: epic-repo-foundation
covers: []
invariants: []
context:
  - docs/constitution.md
after: [10]
refined: true
hitl: false
risk: low
severity: P2
---

# Los tests tardan demasiado: `make check` pasa de quince minutos

## Description

Con más de 5.000 tests, `make check` tarda unos 15 minutos en una máquina de 4 núcleos y de 35 a 50 en el ejecutor de
GitHub, aunque ya reparte los tests entre los núcleos. El tiempo se va en trabajo repetido: arrancar un intérprete por
cada orden `mcc`, construir dos veces el árbol de órdenes en cada una, comprobar el esquema del sobre contra su
metaesquema en cada salida y esperar de verdad bloqueos que el propio test retiene.

## Requirements

- **BUG-01 — La mitad de tiempo:** CUANDO se ejecuta `make check` en la misma máquina, debe tardar como mucho la mitad.
- **BUG-02 — Los mismos tests:** se ejecuta la suite entera, sin tests quitados, saltados ni debilitados.
- **BUG-03 — La misma cobertura:** el total queda a ±0,3 puntos y `scripts/check_coverage.py` no cambia.
- **BUG-04 — El mismo resultado observable:** una orden ejecutada en el proceso del test debe dar el mismo sobre,
  código de salida y stderr que la orden instalada, con su entorno y su carpeta, sin dejar estado para el siguiente test.
- **BUG-05 — Los procesos de verdad donde importan:** la orden instalada, `--help`, los bytes que no son UTF-8, las
  señales, las muertes, los bloqueos entre procesos y las órdenes a la vez siguen lanzando un proceso.
- **BUG-06 — Sin fallos intermitentes:** CUANDO la suite se ejecuta dos veces seguidas, no debe fallar ningún test.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| BUG-01 | Máquina de 4 núcleos | `make check` baja a la mitad | `time` antes y después |
| BUG-02 | Suite entera | El mismo número de tests pasados | Resumen de `pytest` |
| BUG-03 | Informe JSON antes y después | Total dentro de ±0,3 puntos | Comparar `totals` |
| BUG-04 | Tests que antes lanzaban `mcc` | Pasan sin cambiar aserciones | Suite entera |
| BUG-05 | Fake de rclone que mata a quien lo llama | La orden corre en un proceso | Tests de cortes de `sync` |
| BUG-06 | Dos ejecuciones | Dos en verde | Ejecución manual |

## Notes

- `tests/support/cli.py` llama al mismo `main()` que la orden instalada, con el entorno y la carpeta que se le dan, y
  los restaura al terminar. Lanza un proceso si el `rclone` falso de ese `PATH` está configurado para matar a quien lo
  llama.
- Lo escrito en los descriptores 1 y 2 (procesos hijos, `os.write`) también es salida, y una orden en el proceso que
  pasa de 60 segundos se interrumpe con `SIGALRM`, como el `timeout` de las que lanzan un proceso.
- `mcc` construye el árbol de órdenes una sola vez por ejecución (`cli/adapters/inbound/runner.py`); antes Typer lo
  construía dos veces. No cambia lo que hace ninguna orden.
- `assert_contract` comprueba el esquema del sobre contra su metaesquema una vez por proceso.
- De un archivo disperso enorme, la huella de `tests/support/footage.py` lee solo sus tramos con datos y dónde están.
- Los tests que retienen un bloqueo y esperan que la orden desista usan un reloj que solo avanza al dormir.
- `COVERAGE_CORE=sysmon` no sirve: con Python 3.13 no mide ramas.
