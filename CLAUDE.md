@AGENTS.md

## Notas específicas de Claude Code

- Usa los agentes y flujos de BMAD instalados en el proyecto (`/bmad-*`) para planificar. La implementación de
  cada historia sigue el flujo de sprint planning, build y code review de BMAD.
- Planifica con el modelo más capaz disponible y construye con uno más ligero si el límite de uso aprieta.
- Los subagentes declaran un nivel (`opus`, `sonnet`), nunca un identificador de modelo con fecha.
