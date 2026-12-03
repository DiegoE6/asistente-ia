# Prompts por fase

Cada archivo es el prompt completo de una fase para Claude Code.

## Cómo se usa

1. En VS Code, **Sync** (o Pull) para bajar el prompt nuevo.
2. Abre Claude Code y escribe: **`siguiente fase`** (o `ejecuta la fase 1`).
3. Claude Code lee el prompt, hace la fase, corre pruebas y sube los cambios a `main`.
4. Al terminar te deja un resumen y la nota de la fase en `docs/fase-N-*.md`.

No hay PRs que aprobar. El CI de GitHub corre en cada push (pestaña **Actions**).

## Fases

| Fase | Prompt | Estado |
|---|---|---|
| 1 | [fase-1-datos-planta.md](fase-1-datos-planta.md) | ✅ Terminada |
