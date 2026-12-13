# aiwq

AI Workflow Quality: métricas por episodio sobre el historial real de Claude Code y Git, sin instalar nada. Un solo archivo Python que usa solo la librería estándar (3.9+). En macOS, `python3` viene con las Command Line Tools, igual que `git`.

```sh
curl -sL https://raw.githubusercontent.com/ram4-dev/aiwq/main/aiwq.py | python3 - report
# o con el repo clonado
python3 aiwq.py report --since 30d --project r4code
python3 aiwq.py report --json > episodios.json
```

Los datos no salen de tu máquina. El reporte no incluye el texto de los prompts.

## Métricas del POC

| Métrica | Estado | Fuente |
|---|---|---|
| Resource Efficiency | ✅ fase 1 | `~/.claude/projects/**/*.jsonl` |
| Autonomy | fase 2 | JSONL |
| Time to Production | fase 2 | JSONL + Git |
| Code Quality (delta del episodio) | fase 3 | Git |

Un **episodio** es una sesión de Claude Code (`sessionId`). El costo de los subagentes (`<sesión>/subagents/`) se suma a la sesión que los lanzó.

## Resource Efficiency

- Costo a precio de lista con la tabla de LiteLLM, la misma fuente que usa ccusage. El script trae una copia, y `python3 aiwq.py prices update` guarda una nueva en `~/.aiwq/prices.json`. Cada reporte indica qué tabla usó.
- El cache creation se cobra según su TTL (5 min o 1 h), y se aplican los tramos `above_Nk_tokens` cuando el modelo los tiene.
- Claude Code escribe un bloque por línea y repite el mismo `usage`, así que cada request se cuenta una sola vez por `(message.id, requestId)`.
- Validación: el 2026-12-13, el costo total sobre 155 sesiones fue USD 720,51, contra USD 720,52 de `npx ccusage claude session`.

## Antes de usarlo

Claude Code borra los transcripts que superan `cleanupPeriodDays` (30 por defecto). Subilo en `~/.claude/settings.json`:

```json
{ "cleanupPeriodDays": 365 }
```

## Tests

```sh
python3 -m unittest discover -s tests
```
