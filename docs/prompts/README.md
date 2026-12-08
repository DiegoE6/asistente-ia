# Prompts por fase

Cada archivo es el prompt completo de una fase para Claude Code.

## Cómo se usa

1. Claude (en el chat) pasa el prompt de la fase; también queda guardado aquí.
2. Se pega en Claude Code, que **primero presenta un plan** sin escribir código.
3. El plan se revisa en el chat con Claude; luego se responde **"adelante"** (o con ajustes).
4. Claude Code hace la fase, corre pruebas y sube los cambios a `main`.
5. Al terminar deja un resumen y la nota de la fase en `docs/fase-N-*.md`.

No hay PRs que aprobar. El CI de GitHub corre en cada push (pestaña **Actions**).

## Fases

| Fase | Prompt | Estado |
|---|---|---|
| 1 | [fase-1-datos-planta.md](fase-1-datos-planta.md) | ✅ Terminada |
| 2 | [fase-2-chat-claude.md](fase-2-chat-claude.md) | ✅ Terminada |
| 3 | [fase-3-rag-manuales.md](fase-3-rag-manuales.md) | ✅ Terminada |
| 4 | [fase-4-agente.md](fase-4-agente.md) | ✅ Terminada |
| 5 | [fase-5-multi-agente.md](fase-5-multi-agente.md) | ✅ Terminada |
| 6 | [fase-6-frontend.md](fase-6-frontend.md) | ✅ Terminada |
| 7 | [fase-7-evals.md](fase-7-evals.md) | ✅ Terminada |
| 8 | [fase-8-observabilidad.md](fase-8-observabilidad.md) | ✅ Terminada |
| 9 | [fase-9-mcp.md](fase-9-mcp.md) | ✅ Terminada |
| 10 | [fase-10-integraciones.md](fase-10-integraciones.md) | ✅ Terminada |
| 11 | [fase-11-produccion.md](fase-11-produccion.md) | ✅ Terminada |
| 12 | [fase-12-mantenimiento-predictivo.md](fase-12-mantenimiento-predictivo.md) | ✅ Terminada |
| 13 | [fase-13-portafolio.md](fase-13-portafolio.md) | ✅ Terminada |
