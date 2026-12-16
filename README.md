# aiwq

AI Workflow Quality: métricas por episodio sobre el historial real de Claude Code y Git, sin instalar nada. Un solo archivo Python que usa solo la librería estándar (3.9+). En macOS, `python3` viene con las Command Line Tools, igual que `git`.

```sh
curl -sL https://raw.githubusercontent.com/ram4-dev/aiwq/main/aiwq.py | python3 - report
# o con el repo clonado
python3 aiwq.py report --since 30d --project r4code
python3 aiwq.py report --html reporte.html   # reporte autocontenido para compartir
python3 aiwq.py report --json > episodios.json
python3 aiwq.py show <sesión>      # intervenciones de una sesión, para revisar a mano
SUBQ_API_KEY=... python3 aiwq.py report --split snap   # episodios por tarea, no por sesión
```

Los datos no salen de tu máquina. El reporte no incluye el texto de los prompts; `show` sí, porque sirve para revisar a mano. Para los merges consulta GitHub con `gh` (si está instalado; `--no-gh` lo desactiva) y guarda los PR cerrados en `~/.aiwq/prs.json`.

## Métricas del POC

| Métrica | Estado | Fuente |
|---|---|---|
| Resource Efficiency | ✅ fase 1 | `~/.claude/projects/**/*.jsonl` |
| Autonomy | ✅ fase 2 | JSONL |
| Time to Production | ✅ fase 2 (hasta el merge) | JSONL + `gh` |
| Code Quality (delta del episodio) | ✅ fase 3 (`--quality`) | Git + `gh` |

Las sesiones headless (`claude -p`, entrypoint `sdk-cli`) suman al costo pero no cuentan como episodios conducidos por una persona: quedan fuera de Autonomy, Time to Production y la tabla del reporte.

Un **episodio** es, por defecto, una sesión de Claude Code (`sessionId`). El costo de los subagentes (`<sesión>/subagents/`) se suma a la sesión que los lanzó.

## Episodios por tarea (`--split snap`)

En el 19% de las sesiones el usuario encadena varias tareas, y esas sesiones concentran la mayor parte del costo. `--split snap` corta la sesión en cada mensaje humano que abre una tarea nueva. Para decidirlo usa [SubQ Snap](https://docs.subq.ai/endpoints/decisions-api/), un modelo System 1 que responde en una sola pasada una pregunta sí/no con su probabilidad (`POST /v1/systemone`, `subq-snap-1.3`). Le pasa la tarea actual, los mensajes previos de esa tarea, el último mensaje del agente y el mensaje nuevo, y corta cuando la probabilidad es al menos 0,5. Los "ok, seguí" no se consultan.

- Envía el texto de esos mensajes a SubQ; tapa antes las keys con forma conocida (`sk-…`, `ghp_…`, `AKIA…`). Por eso es opcional.
- Cachea cada decisión en `~/.aiwq/decisions.json`, así que una segunda corrida no vuelve a llamar.
- Cada episodio se llama `<sesión>#n`. El costo y los tokens de cada request van al episodio en el que ocurrieron, así que el total no cambia.
- Validación: el 2026-12-13 se compararon 343 mensajes etiquetados a mano por una sola persona. Dio precisión 58%, recall 78% y F1 0,67, contra F1 0,41 de la mejor regla sin modelo. El umbral y la consigna se ajustaron una vez sobre esas mismas etiquetas.

## Resource Efficiency

- Costo a precio de lista con la tabla de LiteLLM, la misma fuente que usa ccusage. El script trae una copia, y `python3 aiwq.py prices update` guarda una nueva en `~/.aiwq/prices.json`. Cada reporte indica qué tabla usó.
- El cache creation se cobra según su TTL (5 min o 1 h), y se aplican los tramos `above_Nk_tokens` cuando el modelo los tiene.
- Claude Code escribe un bloque por línea y repite el mismo `usage`, así que cada request se cuenta una sola vez por `(message.id, requestId)`.
- Validación: el 2026-12-13, el costo total sobre 155 sesiones fue USD 720,51, contra USD 720,52 de `npx ccusage claude session`.

## Autonomy

Una intervención es cualquier acción humana después del prompt inicial: mensaje, interrupción, respuesta a `AskUserQuestion`, permiso aprobado o rechazado a mano, o `!comando`. No cuentan los tool results, `/compact` y su resumen, task-notifications, skills inyectadas, los mensajes que T3 Code inyecta (otros agentes, tareas programadas, t3-board, avisos de PR, "Continue where you left off", reinicios del servidor, vínculos de entornos) ni los reenvíos del mismo mensaje. Una sesión que arranca con uno de esos mensajes no se considera conducida por un humano.

- Tipos: `correccion`, `instruccion`, `consulta`, `respuesta` (el agente había preguntado), `seguí` (ok, dale, sí), `interrupcion`, `permiso`, `comando`. Los tipos de mensaje salen de una heurística con regex, todavía no de un clasificador LLM.
- Fase según las ediciones: `inicio`, `desarrollo`, `reapertura` (corrección entre ediciones), `cierre` y `sin_edicion`. Cuentan como edición `Edit`, `Write` y `MultiEdit`, y también los comandos Bash que escriben archivos del repo (`sed -i`, `cat > archivo`, `tee`, `apply_patch`, scripts que hacen `open(..., 'w')`). Las escrituras a temporales y scratchpads no cuentan.
- También: racha autónoma más larga (tool calls entre intervenciones), posición normalizada 0–1, cortes en medio de una acción, tasa de interrupción por turno y modo de permisos dominante.
- Validación: el 2026-12-13 se revisaron a mano 41 intervenciones en 7 sesiones. Se detectaron todas, el tipo coincidió en 34 (83%) y los dos falsos positivos que aparecieron (mensajes reenviados por T3 y handoff de contexto) ya están corregidos.

## Time to Production

- Prompt → primer `git commit` exitoso del agente, o primer PR si no hubo commit.
- Commit o PR → merge: PRs creados o vinculados en la sesión (`gh pr create`, `*pull_request_create`, `*link_pull_request`) y su `mergedAt` según `gh`.
- Tiempo del agente (turnos) frente al tiempo de reloj, y latencia humana entre turnos. Se reportan mediana, p75 y p90.
- Termina en el merge: todavía no hay datos de deploy. Si el commit se rebasea antes del PR, el tramo de revisión incluye esa espera.

## Code Quality (`--quality`)

Mide **lo que cambió cada episodio**, no la calidad del repo entero. Analiza cada commit del episodio contra su padre:

- **Qué commits:** los SHAs que muestran `git commit` y `git push` en la salida de los comandos, más los commits de los PRs del episodio según `gh`. Cada commit se busca primero en el repo local de la sesión (solo lectura). Si no está, por ejemplo porque el worktree se borró, se busca en un mirror que se clona en `~/.aiwq/repos`. Los commits que nunca se pushearon y ya no existen localmente no se pueden ver.
- **Δ complejidad cognitiva** cada 100 LOC cambiadas, en código de producción: archivo después menos archivo antes. Es una aproximación a la Cognitive Complexity de Sonar: +1 por rama más el anidamiento en estructuras de control, y +1 por cada `&&`/`||`. Validación del 2026-12-13: en 58 archivos de twitch-predict dio correlación 0,96 con `cognitive-complexity-ts`, con la misma escala. No se calcula cuando el episodio cambió menos de 20 LOC.
- **Duplicación:** qué parte de las ventanas de 5 líneas agregadas (sin espacios, ignorando imports y líneas cortas) ya existe en otro lugar del árbol. Detecta copias textuales, no clones con identificadores renombrados.
- **Tests:** si el episodio tocó archivos de test y qué parte de las LOC agregadas son de test.
- **Seguridad:** reglas por CWE sobre las líneas agregadas en producción (secretos, `eval`, inyección de comandos, XSS, SQL armado con strings, TLS desactivado), cada 100 LOC.
- Lenguajes: TS/JS, Python, Go, Rust, Java, Kotlin, Swift, C/C++, Ruby, PHP, C#. Se saltean los archivos generados o minificados (`dist/`, `build/`, `chunks/`, `.min.`, lockfiles, líneas de más de 1000 caracteres).
- Todavía no corre los tests ni calcula mutation score, y no evalúa arquitectura.
- El resultado de cada commit se cachea por SHA en `~/.aiwq/quality.json`. En la prueba del 2026-12-16 con `AIWQ_HOME` vacío, la primera corrida completa (`--split snap --quality`) tardó 162 s, incluido el clonado de los mirrors (410 MB), y las siguientes unos 16 s.

## Antes de usarlo

Claude Code borra los transcripts que superan `cleanupPeriodDays` (30 por defecto). Subilo en `~/.claude/settings.json`:

```json
{ "cleanupPeriodDays": 365 }
```

## Tests

```sh
python3 -m unittest discover -s tests
```
