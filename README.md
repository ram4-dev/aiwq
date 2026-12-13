# aiwq

AI Workflow Quality: métricas por episodio sobre el historial real de Claude Code y Git, sin instalar nada. Un solo archivo Python que usa solo la librería estándar (3.9+). En macOS, `python3` viene con las Command Line Tools, igual que `git`.

```sh
curl -sL https://raw.githubusercontent.com/ram4-dev/aiwq/main/aiwq.py | python3 - report
# o con el repo clonado
python3 aiwq.py report --since 30d --project r4code
python3 aiwq.py report --json > episodios.json
python3 aiwq.py show <sesión>      # intervenciones de una sesión, para revisar a mano
```

Los datos no salen de tu máquina. El reporte no incluye el texto de los prompts; `show` sí, porque sirve para revisar a mano. Para los merges consulta GitHub con `gh` (si está instalado; `--no-gh` lo desactiva) y guarda los PR cerrados en `~/.aiwq/prs.json`.

## Métricas del POC

| Métrica | Estado | Fuente |
|---|---|---|
| Resource Efficiency | ✅ fase 1 | `~/.claude/projects/**/*.jsonl` |
| Autonomy | ✅ fase 2 | JSONL |
| Time to Production | ✅ fase 2 (hasta el merge) | JSONL + `gh` |
| Code Quality (delta del episodio) | fase 3 | Git |

Un **episodio** es una sesión de Claude Code (`sessionId`). El costo de los subagentes (`<sesión>/subagents/`) se suma a la sesión que los lanzó.

## Resource Efficiency

- Costo a precio de lista con la tabla de LiteLLM, la misma fuente que usa ccusage. El script trae una copia, y `python3 aiwq.py prices update` guarda una nueva en `~/.aiwq/prices.json`. Cada reporte indica qué tabla usó.
- El cache creation se cobra según su TTL (5 min o 1 h), y se aplican los tramos `above_Nk_tokens` cuando el modelo los tiene.
- Claude Code escribe un bloque por línea y repite el mismo `usage`, así que cada request se cuenta una sola vez por `(message.id, requestId)`.
- Validación: el 2026-12-13, el costo total sobre 155 sesiones fue USD 720,51, contra USD 720,52 de `npx ccusage claude session`.

## Autonomy

Una intervención es cualquier acción humana después del prompt inicial: mensaje, interrupción, respuesta a `AskUserQuestion`, permiso aprobado o rechazado a mano, o `!comando`. No cuentan los tool results, `/compact` y su resumen, task-notifications, skills inyectadas ni los mensajes que T3 Code reenvía de otros agentes o tareas programadas ("not the user"). Una sesión que solo arranca una tarea programada no se considera conducida por un humano.

- Tipos: `correccion`, `instruccion`, `consulta`, `respuesta` (el agente había preguntado), `seguí` (ok, dale, sí), `interrupcion`, `permiso`, `comando`. Los tipos de mensaje salen de una heurística con regex, todavía no de un clasificador LLM.
- Fase según las ediciones (`Edit`, `Write`, `MultiEdit`): `inicio`, `desarrollo`, `reapertura` (corrección entre ediciones), `cierre` y `sin_edicion`. Las ediciones hechas con Bash no se ven, así que esas sesiones quedan como `sin_edicion`.
- También: racha autónoma más larga (tool calls entre intervenciones), posición normalizada 0–1, cortes en medio de una acción, tasa de interrupción por turno y modo de permisos dominante.
- Validación: el 2026-12-13 se revisaron a mano 41 intervenciones en 7 sesiones. Se detectaron todas, el tipo coincidió en 34 (83%) y los dos falsos positivos que aparecieron (mensajes reenviados por T3 y handoff de contexto) ya están corregidos.

## Time to Production

- Prompt → primer `git commit` exitoso del agente, o primer PR si no hubo commit.
- Commit o PR → merge: PRs creados o vinculados en la sesión (`gh pr create`, `*pull_request_create`, `*link_pull_request`) y su `mergedAt` según `gh`.
- Tiempo del agente (turnos) frente al tiempo de reloj, y latencia humana entre turnos. Se reportan mediana, p75 y p90.
- Termina en el merge: todavía no hay datos de deploy. Si el commit se rebasea antes del PR, el tramo de revisión incluye esa espera.

## Antes de usarlo

Claude Code borra los transcripts que superan `cleanupPeriodDays` (30 por defecto). Subilo en `~/.claude/settings.json`:

```json
{ "cleanupPeriodDays": 365 }
```

## Tests

```sh
python3 -m unittest discover -s tests
```
