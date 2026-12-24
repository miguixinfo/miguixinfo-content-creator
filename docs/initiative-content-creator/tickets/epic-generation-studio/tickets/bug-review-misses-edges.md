---
id: 10
type: bug
title: "El revisor deja pasar silencios y repeticiones al borde de una frase"
parent: epic-generation-studio
covers: ["E04-REQ-04"]
invariants: []
context:
  - docs/initiative-content-creator/arch-spine-content-creator/arch-spine-content-creator.md
  - docs/decisions.md
after: [5]
refined: false
hitl: true
risk: medium
severity: P2
---

# El revisor deja pasar silencios y repeticiones al borde de una frase

## Description

El revisor de la historia 4.5 mantiene las reglas y umbrales del sistema actual (AD-28). Con ellos, una pausa en
silencio dentro de una frase no se marca, y una palabra repetida o añadida al principio o al final de la frase pasa
casi siempre: las palabras de la frase siguen juntas y la segunda opinión la da por buena. Así, `voice take` puede dar
por limpia una toma con titubeos.

Cambiar umbrales necesita el visto bueno de Miguel.

## Requirements

- **BUG-01 — Silencios:** CUANDO hay un silencio dentro de una frase que el guion no pide, la revisión debe marcarlo.
- **BUG-02 — Bordes:** CUANDO se repite o se añade una palabra al principio o al final de una frase, la revisión debe
  marcarlo.
- **BUG-03 — Medido:** la detección se debe medir con un conjunto de evaluación etiquetado, con tasas objetivo de
  aciertos y de falsas alarmas por acordar antes de implementar.

## Notes

Medición de una revisión independiente, **indicativa**: empalmes sintéticos sobre 19 frases limpias de 5 voces
guardadas, con el modelo real.

| Defecto introducido en una frase limpia | No marcado |
|---|---|
| 2 s de silencio en mitad de la frase | 15 de 19 |
| Primera palabra repetida | 13 de 19 |
| Última palabra repetida | 14 de 19 |
| Palabra intermedia repetida | 4 de 19 |
| Frase entera repetida | 0 de 19 (solo como `slow_word`) |
