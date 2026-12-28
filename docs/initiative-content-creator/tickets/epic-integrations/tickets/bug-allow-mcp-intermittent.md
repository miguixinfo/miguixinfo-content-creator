---
id: 8
type: bug
title: "Una de cada 4096 órdenes rechaza su propio identificador como credencial"
parent: epic-integrations
covers: []
invariants: ["INV-2", "INV-5"]
context:
  - docs/constitution.md
after: []
refined: true
hitl: false
risk: low
severity: P2
---

# Una de cada 4096 órdenes rechaza su propio identificador como credencial

## Description

`test_an_approved_quote_permits_it_once` falló una vez en la CI de `main`: `allow-mcp --execute` respondió
`MANIFEST_INVALID` (salida 3) en vez de `BUDGET_REQUIRED` (6). Cada orden tiene un identificador aleatorio de 32
cifras hexadecimales, que la puerta de gasto comprueba con el detector de credenciales. El detector buscaba los tokens
de Meta (`EAA…`) sin mirar mayúsculas, así que un identificador que empieza por `eaa` (1 de cada 4096) se rechazaba.
Lo mismo pasaba con las huellas SHA-256: una petición de generación cuya huella empieza por `eaa` no se podía pagar
nunca.

## Requirements

- **BUG-01 — El identificador de una orden:** CUANDO empieza por `eaa`, la orden debe responder como cualquier otra.
- **BUG-02 — Las huellas:** un valor hexadecimal en minúsculas, solo o tras `gen:` o `remote_sha256:`, no debe
  tomarse por una credencial.
- **BUG-03 — Los tokens de Meta:** un token que empieza por `EAA` en mayúsculas debe seguir detectándose.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| BUG-01 | `uuid4` fijado en un valor que empieza por `eaa` | `BUDGET_REQUIRED`, salida 6 | `tests/integration/test_allow_mcp.py` |
| BUG-02 | Hexadecimales que empiezan por `eaa` | No son credenciales | `tests/unit/test_secrets.py` |
| BUG-03 | `EAA` seguido de un valor largo | Es una credencial | `tests/unit/test_secrets.py`, sin cambios |

## Notes

- El rechazo ocurre antes de escribir en el libro de gasto: no se contó, envió ni concedió nada de más.
- La forma `EAA` pasa a distinguir mayúsculas, como ya hacían `AKIA`, `SG.` o `IG`.
