@AGENTS.md

## Notas específicas de Claude Code

- Usa los agentes y flujos de BMAD instalados en el proyecto (`/bmad-*`) para planificar. La implementación de
  cada historia sigue el flujo de sprint planning, build y code review de BMAD.
- Planifica con el modelo más capaz disponible y construye con uno más ligero si el límite de uso aprieta.
- Los subagentes declaran un nivel (`opus`, `sonnet`), nunca un identificador de modelo con fecha.
- Un MCP de pago solo se llama con permiso: `mcc integrations allow-mcp` (una llamada, 15 minutos, el tope entero
  cuenta como gastado). El hook `paid_guard.py` lo exige y frena `curl` a sus sitios: pide con `mcc`.
