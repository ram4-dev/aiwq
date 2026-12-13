#!/usr/bin/env python3
"""aiwq: AI Workflow Quality. Métricas de episodios de Claude Code sin dependencias.

Uso:
  python3 aiwq.py report [--since 30d] [--project TEXTO] [--json | --csv] [--no-gh]
  python3 aiwq.py show <sesión>
  python3 aiwq.py prices update
"""
import argparse
import csv
import glob
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

VERSION = "0.3.0"
LITELLM_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
AIWQ_HOME = os.path.expanduser(os.environ.get("AIWQ_HOME", "~/.aiwq"))
PRICES_CACHE = os.path.join(AIWQ_HOME, "prices.json")
PRICE_FIELDS = (
    "input_cost_per_token",
    "output_cost_per_token",
    "cache_creation_input_token_cost",
    "cache_creation_input_token_cost_above_1hr",
    "cache_read_input_token_cost",
)
TIER_RE = re.compile(r"^(%s)_above_(\d+)k_tokens$" % "|".join(PRICE_FIELDS))

# Snapshot de LiteLLM (la misma fuente que usa ccusage) del 2026-12-13.
# `aiwq prices update` lo reemplaza por una copia en ~/.aiwq/prices.json.
BUNDLED_PRICES = {
    "claude-fable-5": {
        "cache_creation_input_token_cost": 1.25e-05,
        "cache_creation_input_token_cost_above_1hr": 2e-05,
        "cache_read_input_token_cost": 1e-06,
        "input_cost_per_token": 1e-05,
        "output_cost_per_token": 5e-05
    },
    "claude-fable-5-1": {
        "cache_creation_input_token_cost": 1.25e-05,
        "cache_creation_input_token_cost_above_1hr": 2e-05,
        "cache_read_input_token_cost": 2.5e-07,
        "input_cost_per_token": 1e-05,
        "output_cost_per_token": 5e-05
    },
    "claude-fable-5-2": {
        "cache_creation_input_token_cost": 1e-05,
        "cache_creation_input_token_cost_above_1hr": 1.6e-05,
        "cache_read_input_token_cost": 2e-07,
        "input_cost_per_token": 8e-06,
        "output_cost_per_token": 4e-05
    },
    "claude-haiku-4-5": {
        "cache_creation_input_token_cost": 1.25e-06,
        "cache_creation_input_token_cost_above_1hr": 2e-06,
        "cache_read_input_token_cost": 1e-07,
        "input_cost_per_token": 1e-06,
        "output_cost_per_token": 5e-06
    },
    "claude-haiku-4-5-20251001": {
        "cache_creation_input_token_cost": 1.25e-06,
        "cache_creation_input_token_cost_above_1hr": 2e-06,
        "cache_read_input_token_cost": 1e-07,
        "input_cost_per_token": 1e-06,
        "output_cost_per_token": 5e-06
    },
    "claude-haiku-5-5": {
        "cache_creation_input_token_cost": 1.25e-07,
        "cache_creation_input_token_cost_above_100k_tokens": 6.25e-07,
        "cache_creation_input_token_cost_above_1hr": 2e-07,
        "cache_creation_input_token_cost_above_1hr_above_100k_tokens": 1e-06,
        "cache_read_input_token_cost": 1e-08,
        "cache_read_input_token_cost_above_100k_tokens": 5e-08,
        "input_cost_per_token": 1e-07,
        "input_cost_per_token_above_100k_tokens": 5e-07,
        "output_cost_per_token": 5e-07,
        "output_cost_per_token_above_100k_tokens": 2.5e-06
    },
    "claude-mythos-5": {
        "cache_creation_input_token_cost": 1.25e-05,
        "cache_creation_input_token_cost_above_1hr": 2e-05,
        "cache_read_input_token_cost": 1e-06,
        "input_cost_per_token": 1e-05,
        "output_cost_per_token": 5e-05
    },
    "claude-mythos-5-1": {
        "cache_creation_input_token_cost": 1.25e-05,
        "cache_creation_input_token_cost_above_1hr": 2e-05,
        "cache_read_input_token_cost": 2.5e-07,
        "input_cost_per_token": 1e-05,
        "output_cost_per_token": 5e-05
    },
    "claude-mythos-5-2": {
        "cache_creation_input_token_cost": 1e-05,
        "cache_creation_input_token_cost_above_1hr": 1.6e-05,
        "cache_read_input_token_cost": 2e-07,
        "input_cost_per_token": 8e-06,
        "output_cost_per_token": 4e-05
    },
    "claude-mythos-preview": {
        "cache_creation_input_token_cost": 1.25e-05,
        "cache_creation_input_token_cost_above_1hr": 2e-05,
        "cache_read_input_token_cost": 1e-06,
        "input_cost_per_token": 1e-05,
        "output_cost_per_token": 5e-05
    },
    "claude-opus-4-5": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-4-5-20251101": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-4-6": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-4-6-20260205": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-4-7": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-4-7-20260416": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-4-8": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-5": {
        "cache_creation_input_token_cost": 6.25e-06,
        "cache_creation_input_token_cost_above_1hr": 1e-05,
        "cache_read_input_token_cost": 5e-07,
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 2.5e-05
    },
    "claude-opus-5-5": {
        "cache_creation_input_token_cost": 5e-06,
        "cache_creation_input_token_cost_above_1hr": 8e-06,
        "cache_read_input_token_cost": 2e-07,
        "input_cost_per_token": 4e-06,
        "output_cost_per_token": 2e-05
    },
    "claude-sonnet-4-5": {
        "cache_creation_input_token_cost": 3.75e-06,
        "cache_creation_input_token_cost_above_1hr": 6e-06,
        "cache_read_input_token_cost": 3e-07,
        "input_cost_per_token": 3e-06,
        "output_cost_per_token": 1.5e-05
    },
    "claude-sonnet-4-5-20250929": {
        "cache_creation_input_token_cost": 3.75e-06,
        "cache_creation_input_token_cost_above_1hr": 6e-06,
        "cache_read_input_token_cost": 3e-07,
        "input_cost_per_token": 3e-06,
        "output_cost_per_token": 1.5e-05
    },
    "claude-sonnet-4-6": {
        "cache_creation_input_token_cost": 3.75e-06,
        "cache_creation_input_token_cost_above_1hr": 6e-06,
        "cache_read_input_token_cost": 3e-07,
        "input_cost_per_token": 3e-06,
        "output_cost_per_token": 1.5e-05
    },
    "claude-sonnet-5": {
        "cache_creation_input_token_cost": 2.5e-06,
        "cache_creation_input_token_cost_above_1hr": 4e-06,
        "cache_read_input_token_cost": 2e-07,
        "input_cost_per_token": 2e-06,
        "output_cost_per_token": 1e-05
    },
    "claude-sonnet-5-5": {
        "cache_creation_input_token_cost": 2.5e-06,
        "cache_creation_input_token_cost_above_1hr": 4e-06,
        "cache_read_input_token_cost": 1e-07,
        "input_cost_per_token": 2e-06,
        "output_cost_per_token": 1e-05
    }
}


def load_prices():
    if os.path.exists(PRICES_CACHE):
        with open(PRICES_CACHE) as f:
            data = json.load(f)
        return data["models"], "cache " + data["fetched_at"]
    return BUNDLED_PRICES, "snapshot 2026-12-13"


def update_prices():
    with urllib.request.urlopen(LITELLM_URL, timeout=30) as r:
        raw = json.load(r)
    models = {}
    for name, entry in raw.items():
        if not name.startswith("claude-") or "/" in name or entry.get("litellm_provider") != "anthropic":
            continue
        fields = {k: v for k, v in entry.items() if k in PRICE_FIELDS or TIER_RE.match(k)}
        if "input_cost_per_token" in fields:
            models[name] = fields
    os.makedirs(AIWQ_HOME, exist_ok=True)
    with open(PRICES_CACHE, "w") as f:
        json.dump({"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "models": models}, f, indent=1, sort_keys=True)
    print("%d modelos guardados en %s" % (len(models), PRICES_CACHE))


def price_for(prices, model):
    if model in prices:
        return prices[model]
    base = re.sub(r"-\d{8}$", "", model or "")
    return prices.get(base)


def message_cost(p, u):
    inp = u.get("input_tokens", 0)
    out = u.get("output_tokens", 0)
    read = u.get("cache_read_input_tokens", 0)
    create = u.get("cache_creation_input_tokens", 0)
    detail = u.get("cache_creation") or {}
    create_1h = detail.get("ephemeral_1h_input_tokens", 0)
    create_5m = create - create_1h
    context = inp + read + create
    rates = {k: p[k] for k in PRICE_FIELDS if k in p}
    for key, value in sorted(p.items(), key=lambda kv: kv[0]):
        m = TIER_RE.match(key)
        if m and context > int(m.group(2)) * 1000:
            rates[m.group(1)] = value
    r_in = rates.get("input_cost_per_token", 0)
    r_create = rates.get("cache_creation_input_token_cost", r_in * 1.25)
    r_create_1h = rates.get("cache_creation_input_token_cost_above_1hr", r_in * 2)
    return (
        inp * r_in
        + out * rates.get("output_cost_per_token", 0)
        + read * rates.get("cache_read_input_token_cost", r_in * 0.1)
        + create_5m * r_create
        + create_1h * r_create_1h
    )


EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
BASH_EDIT_RE = re.compile(
    r"(\bsed\s+-i|\bperl\s+-p?i|apply_patch|\bgit\s+apply\b|\btee\s+(-a\s+)?[^\s|&;>]+\.\w{1,6}|"
    r"(?<![0-9&])>>?\s*(?!/dev/null|&)[^\s|&;]*[\w-]+\.(ts|tsx|js|jsx|mjs|cjs|py|go|rs|md|json|ya?ml|toml|css|scss|html|sh|sql|swift|kt|java|rb|env|mdc)\b|"
    r"open\([^)]*['\"]w['\"]|writeFileSync|write_text\()")
SCRATCH_RE = re.compile(r"scratchpad|/tmp/|\$TMPDIR|mktemp|/\.claude/")


def is_bash_edit(command):
    """Escrituras a archivos del repo hechas con Bash; descarta temporales y scratch."""
    return bool(BASH_EDIT_RE.search(command)) and not SCRATCH_RE.search(command)
PR_URL_RE = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
NOT_HUMAN_PREFIXES = ("<command-name>", "<command-message>", "<local-command", "<task-notification>", "<system-reminder>", "Caveat:")
ACK_RE = re.compile(
    r"^\W*(ok(ey|a)?|okay|dale|s[ií]|sip|yes|yep|seg(u[ií]|ui)|contin[uú]a|go|perfecto|genial|listo|bien|de una|"
    r"adelante|hacelo|mergea(lo)?|merge|push(ea(lo)?)?|thanks|gracias|lgtm|👍)\b", re.I)
CORRECTION_RE = re.compile(
    r"^\W*(no[,.!]|no$|no est[aá]|nop|nah|eso no|pero\b|mal\b|est[aá] mal|sigue\b|todav[ií]a|a[uú]n\b|wrong|still|that'?s not|"
    r"it'?s not|doesn'?t|didn'?t|revert|deshac|ten[eé]s que|\{?\"?error)|no (funciona|anda|se ve|carga|aparece|cambi)|"
    r"se ve mal|est[aá] roto|sigue (sin|con|fallando|igual|roto)|no es (as[ií]|eso)|te equivocaste|"
    r"revis\w* (por ?qu[eé]|que)|por ?qu[eé] (dice|pasa|falla|no)", re.I)
SECRET_RE = re.compile(r"\b(sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})")
AGENT_RELAY_RE = re.compile(
    r"^(\[T3 Code: [^\]]{0,300}not (from )?the user|Update on pull request #\d+ .{0,120}T3 Code is watching|"
    r"Pull request #\d+ \(.{0,200}T3 Code stopped watching|The dev server failed to start with the following error|"
    r"Continue (from )?where you left off|Note: the T3 server restarted|Delegated task node:|The user linked \S+ with|Linking \S+ failed:)", re.S)


def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def new_session(session_id):
    return {
        "session_id": session_id,
        "cwd": Counter(),
        "branch": Counter(),
        "permission_mode": Counter(),
        "requests": 0,
        "tokens": Counter(),
        "cost_usd": 0.0,
        "subagent_cost_usd": 0.0,
        "models": Counter(),
        "unpriced_models": set(),
        "events": [],
        "seen_uuids": set(),
    }


def text_of(content):
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
        elif isinstance(block, dict) and block.get("type") == "image":
            parts.append("[imagen]")
    return "\n".join(parts)


def user_events(rec, pending_tools, in_subagent_file):
    """Eventos humanos y de herramientas que trae una línea `user`."""
    content = (rec.get("message") or {}).get("content")
    events = []
    results = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"] if isinstance(content, list) else []
    for block in results:
        tool = pending_tools.pop(block.get("tool_use_id"), None)
        if tool is None:
            continue
        name, command = tool
        body = json.dumps(block.get("content"))
        if not in_subagent_file and name == "AskUserQuestion" and not block.get("is_error"):
            events.append(("human", {"kind": "respuesta", "text": "[AskUserQuestion]"}))
        if "git commit" in command and not block.get("is_error"):
            events.append(("commit", {}))
        if name.endswith("pull_request_create") or name.endswith("link_pull_request") or "gh pr create" in command:
            for url in PR_URL_RE.findall(body):
                events.append(("pr", {"url": url}))
    if in_subagent_file:
        return events
    decision = rec.get("permissionDecision") or {}
    answered_question = any(e[1].get("kind") == "respuesta" for e in events)
    if str(decision.get("source", "")).startswith("user") and not answered_question:
        events.append(("human", {"kind": "permiso", "text": "[permiso aprobado]"}))
    if rec.get("toolDenialKind") == "user-rejected":
        events.append(("human", {"kind": "permiso", "text": "[permiso rechazado]"}))
    if results or rec.get("isMeta") or rec.get("isCompactSummary") or rec.get("isVisibleInTranscriptOnly"):
        return events
    origin = rec.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return events
    if rec.get("promptSource") == "system":
        return events
    text = text_of(content).strip()
    if not text:
        return events
    if text.startswith("[Request interrupted"):
        events.append(("human", {"kind": "interrupcion", "text": text, "mid_action": "tool use" in text}))
    elif text.startswith("<bash-input>"):
        events.append(("human", {"kind": "comando", "text": text}))
    elif AGENT_RELAY_RE.match(text):
        events.append(("relay", {}))
    elif text.startswith("Context handoff"):
        events.append(("human", {"kind": "handoff", "text": text}))
    elif text.startswith("This session is being continued") or text.startswith(NOT_HUMAN_PREFIXES) or text.startswith("<bash-std"):
        pass
    else:
        events.append(("human", {"kind": "mensaje", "text": text}))
    return events


def drop_resends(events):
    """Un mismo mensaje reenviado tras un error o un resume cuenta una vez."""
    out = []
    last_text = None
    for e in events:
        if e[1] == "human" and e[2].get("kind") == "mensaje":
            if e[2]["text"] == last_text:
                continue
            last_text = e[2]["text"]
        out.append(e)
    return out


def scan(root, prices, since=None):
    sessions = {}
    seen_requests = set()
    paths = sorted(glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True))
    for path in paths:
        in_subagent_file = os.sep + "subagents" + os.sep in path
        pending_tools = {}
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                kind = rec.get("type")
                sid = rec.get("sessionId")
                if kind not in ("user", "assistant") or not sid or not rec.get("timestamp"):
                    continue
                ts = parse_ts(rec["timestamp"])
                if since and ts < since:
                    continue
                s = sessions.get(sid) or sessions.setdefault(sid, new_session(sid))
                uuid = rec.get("uuid")
                if uuid and uuid in s["seen_uuids"]:
                    continue
                s["seen_uuids"].add(uuid)
                if rec.get("cwd"):
                    s["cwd"][rec["cwd"]] += 1
                if rec.get("gitBranch"):
                    s["branch"][rec["gitBranch"]] += 1
                if kind == "user":
                    if rec.get("permissionMode") and not in_subagent_file:
                        s["permission_mode"][rec["permissionMode"]] += 1
                    for ev, data in user_events(rec, pending_tools, in_subagent_file):
                        s["events"].append((ts, ev, data))
                    continue
                msg = rec.get("message") or {}
                for block in msg.get("content") or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use":
                        name = block.get("name", "")
                        command = json.dumps(block.get("input")) if name == "Bash" else ""
                        pending_tools[block.get("id")] = (name, command)
                        s["events"].append((ts, "tool", {"edit": name in EDIT_TOOLS or (name == "Bash" and is_bash_edit(command)), "sub": in_subagent_file}))
                    elif block.get("type") == "text" and not in_subagent_file:
                        s["events"].append((ts, "agent_text", {"text": block.get("text", "")}))
                    if not in_subagent_file:
                        s["events"].append((ts, "agent", {}))
                usage = msg.get("usage")
                key = (msg.get("id"), rec.get("requestId"))
                if not usage or (key[0] and key in seen_requests):
                    continue
                seen_requests.add(key)
                model = msg.get("model") or "?"
                is_sub = in_subagent_file or bool(rec.get("isSidechain"))
                s["requests"] += 1
                s["models"][model] += 1
                for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                    s["tokens"][k] += usage.get(k, 0) or 0
                p = price_for(prices, model) if model != "<synthetic>" else None
                cost = message_cost(p, usage) if p else 0.0
                s["events"].append((ts, "usage", {"model": model, "sub": is_sub, "cost": cost, "priced": p is not None or model == "<synthetic>",
                                                  "tokens": {k: usage.get(k, 0) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}}))
                if model == "<synthetic>":
                    continue
                if p is None:
                    s["unpriced_models"].add(model)
                    continue
                s["cost_usd"] += cost
                if is_sub:
                    s["subagent_cost_usd"] += cost
    for s in sessions.values():
        s["events"].sort(key=lambda e: e[0])
        s["events"] = drop_resends(s["events"])
    return [s for s in sessions.values() if s["events"] or s["requests"]]


def sub_session(s, events, suffix):
    """Un episodio dentro de una sesión: mismos metadatos, agregados recalculados con sus eventos."""
    e = dict(s, session_id=s["session_id"] + suffix, events=events, requests=0, tokens=Counter(), cost_usd=0.0,
             subagent_cost_usd=0.0, models=Counter(), unpriced_models=set())
    e["parent_session"] = s["session_id"]
    for _, ev, d in events:
        if ev != "usage":
            continue
        e["requests"] += 1
        e["models"][d["model"]] += 1
        e["tokens"].update(d["tokens"])
        if not d["priced"]:
            e["unpriced_models"].add(d["model"])
        e["cost_usd"] += d["cost"]
        if d["sub"]:
            e["subagent_cost_usd"] += d["cost"]
    return e


def split_episodes(s, decider):
    """Corta la sesión en cada mensaje humano que el decisor marca como tarea nueva."""
    cuts = []
    task_text = None
    task_msgs = []
    last_agent_text = ""
    for i, (ts, ev, d) in enumerate(s["events"]):
        if ev == "agent_text" and d["text"].strip():
            last_agent_text = d["text"]
        if ev != "human" or d["kind"] not in ("mensaje", "handoff"):
            continue
        if task_text is None:
            task_text = d["text"]
            continue
        if classify(d["text"], last_agent_text) != "seguí" and decider(task_text, task_msgs, last_agent_text, d["text"]):
            cuts.append(i)
            task_text = d["text"]
            task_msgs = []
        else:
            task_msgs.append(d["text"])
    if not cuts:
        return [s]
    bounds = [0] + cuts + [len(s["events"])]
    return [sub_session(s, s["events"][a:b], "#%d" % (n + 1)) for n, (a, b) in enumerate(zip(bounds, bounds[1:]))]


class SnapDecider:
    """Decide con SubQ Snap (Decisions API, System 1) si un mensaje abre una tarea nueva. Cachea en ~/.aiwq."""

    URL = "https://api.subq.ai/v1/systemone"
    MODEL = "subq-snap-1.3"
    THRESHOLD = 0.5
    QUESTION = {"nueva_tarea": {
        "type": "noul",
        "instructions": "El usuario está trabajando con un agente de código. ¿El mensaje nuevo del usuario inicia una tarea nueva, distinta de la tarea actual?",
        "criteria": {
            "true": "Pide un entregable u objetivo nuevo (otra feature, otro bug, otra investigación, otro artefacto), aunque sea en el mismo proyecto.",
            "false": "Sigue la tarea actual: corrige, detalla, responde, aprueba, saluda, pide una explicación o hace una pregunta sobre lo que se está haciendo, o pide commitear, mergear, desplegar o probar lo mismo.",
        }}}

    def __init__(self):
        self.key = os.environ.get("SUBQ_API_KEY")
        if not self.key:
            sys.exit("--split snap necesita SUBQ_API_KEY en el entorno")
        self.path = os.path.join(AIWQ_HOME, "decisions.json")
        self.cache = {}
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.cache = json.load(f)
        self.calls = 0

    def __call__(self, task_text, task_msgs, last_agent_text, text):
        redact = lambda x: SECRET_RE.sub("<redactado>", x)
        state = {"tarea_actual": redact(task_text)[:1500],
                 "mensajes_previos_del_usuario_en_esta_tarea": [redact(m)[:300] for m in task_msgs[-5:]],
                 "ultimo_mensaje_del_agente": redact(last_agent_text)[-600:],
                 "mensaje_nuevo_del_usuario": redact(text)[:1500]}
        body = json.dumps({"model": self.MODEL, "state": state, "questions": self.QUESTION}, ensure_ascii=False, sort_keys=True)
        key = hashlib.sha256(body.encode()).hexdigest()
        if key not in self.cache:
            self.cache[key] = self.ask(body.encode())
            self.calls += 1
        return self.cache[key] >= self.THRESHOLD

    def ask(self, body):
        for attempt in range(6):
            req = urllib.request.Request(self.URL, data=body, headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.load(r)["answers"]["nueva_tarea"]["noul"]
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 529):
                    sys.exit("SubQ respondió %d: %s" % (e.code, e.read().decode()[:200]))
            except (OSError, ValueError):
                pass
            time.sleep(2 ** attempt)
        sys.exit("SubQ no respondió después de varios intentos")

    def save(self):
        if self.calls:
            os.makedirs(AIWQ_HOME, exist_ok=True)
            with open(self.path, "w") as f:
                json.dump(self.cache, f)


def classify(text, last_agent_text):
    if len(text.split()) <= 4 and ACK_RE.match(text):
        return "seguí"
    if CORRECTION_RE.search(text[:200]):
        return "correccion"
    if text.rstrip().endswith("?") or text.lstrip().startswith("¿"):
        return "consulta"
    if "?" in last_agent_text[-300:]:
        return "respuesta"
    return "instruccion"


def interventions(events):
    """Intervenciones humanas después del primer prompt, con tipo, fase y posición."""
    tools_total = sum(1 for _, ev, d in events if ev == "tool")
    edit_idx = [i for i, (_, ev, d) in enumerate(events) if ev == "tool" and d["edit"]]
    first_edit, last_edit = (edit_idx[0], edit_idx[-1]) if edit_idx else (None, None)
    out = []
    last_agent_text = ""
    tools_seen = 0
    streak = 0
    longest = 0
    first_prompt_done = False
    for i, (ts, ev, d) in enumerate(events):
        if ev == "agent_text" and d["text"].strip():
            last_agent_text = d["text"]
        elif ev == "tool":
            tools_seen += 1
            streak += 1
            longest = max(longest, streak)
        elif ev == "human":
            if not first_prompt_done:
                if d["kind"] in ("mensaje", "handoff"):
                    first_prompt_done = True
                    streak = 0
                continue
            kind = classify(d["text"], last_agent_text) if d["kind"] == "mensaje" else d["kind"]
            if first_edit is None:
                phase = "sin_edicion"
            elif i < first_edit:
                phase = "inicio"
            elif i > last_edit:
                phase = "cierre"
            elif kind == "correccion" and d["kind"] == "mensaje":
                phase = "reapertura"
            else:
                phase = "desarrollo"
            out.append({
                "ts": ts,
                "type": kind,
                "phase": phase,
                "position": round(tools_seen / tools_total, 3) if tools_total else 0.0,
                "mid_action": bool(d.get("mid_action")),
                "text": d["text"],
            })
            streak = 0
    return out, longest


def turns(events):
    """Duración de cada turno del agente y latencia humana entre turnos."""
    agent_time = 0.0
    latencies = []
    turn_start = None
    last_agent = None
    for ts, ev, d in events:
        if ev == "human" and d["kind"] in ("mensaje", "respuesta", "comando"):
            if turn_start is not None and last_agent is not None and last_agent > turn_start:
                agent_time += (last_agent - turn_start).total_seconds()
                latencies.append((ts - last_agent).total_seconds())
            turn_start = ts
            last_agent = None
        elif ev in ("agent", "tool") and turn_start is not None:
            last_agent = ts
    if turn_start is not None and last_agent is not None and last_agent > turn_start:
        agent_time += (last_agent - turn_start).total_seconds()
    return agent_time, latencies


class PullRequests:
    def __init__(self, enabled):
        self.enabled = enabled and shutil.which("gh") is not None
        self.path = os.path.join(AIWQ_HOME, "prs.json")
        self.cache = {}
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.cache = json.load(f)
        self.dirty = False

    def get(self, url):
        if url in self.cache:
            return self.cache[url]
        if not self.enabled:
            return None
        try:
            out = subprocess.run(["gh", "pr", "view", url, "--json", "createdAt,mergedAt,closedAt,state"],
                                 capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if out.returncode != 0:
            info = {"state": "UNKNOWN"}
        else:
            info = json.loads(out.stdout)
        if info.get("state") in ("MERGED", "CLOSED", "UNKNOWN"):
            self.cache[url] = info
            self.dirty = True
        return info

    def save(self):
        if self.dirty:
            os.makedirs(AIWQ_HOME, exist_ok=True)
            with open(self.path, "w") as f:
                json.dump(self.cache, f, indent=1, sort_keys=True)


def minutes(a, b):
    return round((b - a).total_seconds() / 60, 1) if a and b else None


def finish(s, prs=None):
    t = s["tokens"]
    events = s["events"]
    prompt_side = t["input_tokens"] + t["cache_read_input_tokens"] + t["cache_creation_input_tokens"]
    cwd = s["cwd"].most_common(1)[0][0] if s["cwd"] else ""
    human = [(ts, d) for ts, ev, d in events if ev == "human" and d["kind"] in ("mensaje", "handoff")]
    if not events:
        events = [(datetime.min.replace(tzinfo=timezone.utc), "none", {})]
    start = human[0][0] if human else events[0][0]
    end = events[-1][0]
    ivs, longest = interventions(events)
    agent_seconds, latencies = turns(events)
    first_commit = next((ts for ts, ev, _ in events if ev == "commit"), None)
    pr_urls = list(dict.fromkeys(d["url"] for _, ev, d in events if ev == "pr"))
    pr_created = next((ts for ts, ev, _ in events if ev == "pr"), None)
    merged = []
    for url in pr_urls:
        info = prs.get(url) if prs else None
        if info and info.get("mergedAt"):
            merged.append(parse_ts(info["mergedAt"]))
    merged_at = min(merged) if merged else None
    delivered = first_commit or pr_created
    by_type = Counter(iv["type"] for iv in ivs)
    by_phase = Counter(iv["phase"] for iv in ivs)
    n_turns = len(human) + by_type["respuesta"]
    return {
        "session_id": s["session_id"],
        "parent_session": s.get("parent_session", s["session_id"]),
        "project": os.path.basename(cwd.rstrip("/")) or "?",
        "cwd": cwd,
        "branch": s["branch"].most_common(1)[0][0] if s["branch"] else "",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "human_driven": bool(human),
        "requests": s["requests"],
        "cost_usd": round(s["cost_usd"], 4),
        "subagent_cost_share": round(s["subagent_cost_usd"] / s["cost_usd"], 3) if s["cost_usd"] else 0.0,
        "input_tokens": t["input_tokens"],
        "output_tokens": t["output_tokens"],
        "cache_read_tokens": t["cache_read_input_tokens"],
        "cache_creation_tokens": t["cache_creation_input_tokens"],
        "cache_hit_rate": round(t["cache_read_input_tokens"] / prompt_side, 3) if prompt_side else 0.0,
        "main_model": s["models"].most_common(1)[0][0] if s["models"] else "",
        "models": dict(s["models"]),
        "unpriced_models": sorted(s["unpriced_models"]),
        "permission_mode": s["permission_mode"].most_common(1)[0][0] if s["permission_mode"] else "",
        "interventions": len(ivs),
        "interventions_without_ack": len(ivs) - by_type["seguí"],
        "interventions_by_type": dict(by_type),
        "interventions_by_phase": dict(by_phase),
        "intervention_position_median": round(statistics.median([iv["position"] for iv in ivs]), 3) if ivs else None,
        "mid_action_cuts": sum(1 for iv in ivs if iv["mid_action"]),
        "interrupt_rate": round(by_type["interrupcion"] / n_turns, 3) if n_turns else 0.0,
        "longest_autonomous_streak": longest,
        "tool_calls": sum(1 for _, ev, _ in events if ev == "tool"),
        "wall_minutes": minutes(start, end),
        "agent_active_minutes": round(agent_seconds / 60, 1),
        "human_latency_median_minutes": round(statistics.median(latencies) / 60, 1) if latencies else None,
        "first_commit": first_commit.isoformat() if first_commit else None,
        "pull_requests": pr_urls,
        "merged_at": merged_at.isoformat() if merged_at else None,
        "ttp_agent_minutes": minutes(start, delivered),
        "ttp_review_minutes": minutes(delivered, merged_at) if merged_at and delivered and merged_at > delivered else None,
        "ttp_merge_minutes": minutes(start, merged_at) if merged_at and merged_at > start else None,
    }


def pct(values, q):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[q - 1]


def dist(values):
    vals = [v for v in values if v is not None]
    return {"n": len(vals), "median": rnd(pct(vals, 50)), "p75": rnd(pct(vals, 75)), "p90": rnd(pct(vals, 90))}


def rnd(v, n=2):
    return None if v is None else round(v, n)


def summarize(rows):
    read = sum(r["cache_read_tokens"] for r in rows)
    prompt_side = read + sum(r["input_tokens"] + r["cache_creation_tokens"] for r in rows)
    total = sum(r["cost_usd"] for r in rows)
    human = [r for r in rows if r["human_driven"]]
    by_type, by_phase = Counter(), Counter()
    for r in human:
        by_type.update(r["interventions_by_type"])
        by_phase.update(r["interventions_by_phase"])
    merged = [r for r in rows if r["ttp_merge_minutes"] is not None]
    return {
        "episodes": len(rows),
        "resource_efficiency": {
            "cost_usd": round(total, 2),
            "cost_per_episode": dist([r["cost_usd"] for r in rows]),
            "cache_hit_rate": round(read / prompt_side, 3) if prompt_side else 0.0,
            "output_tokens": sum(r["output_tokens"] for r in rows),
            "subagent_cost_share": round(sum(r["cost_usd"] * r["subagent_cost_share"] for r in rows) / total, 3) if total else 0.0,
        },
        "autonomy": {
            "human_episodes": len(human),
            "interventions": dist([r["interventions"] for r in human]),
            "interventions_without_ack": dist([r["interventions_without_ack"] for r in human]),
            "longest_streak": dist([r["longest_autonomous_streak"] for r in human]),
            "by_type": dict(by_type.most_common()),
            "by_phase": dict(by_phase.most_common()),
            "mid_action_cuts": sum(r["mid_action_cuts"] for r in human),
            "zero_intervention_share": round(sum(1 for r in human if r["interventions_without_ack"] == 0) / len(human), 3) if human else None,
        },
        "time_to_production": {
            "with_commit": sum(1 for r in rows if r["first_commit"]),
            "with_pr": sum(1 for r in rows if r["pull_requests"]),
            "merged": len(merged),
            "agent_minutes": dist([r["ttp_agent_minutes"] for r in rows if r["first_commit"] or r["pull_requests"]]),
            "review_minutes": dist([r["ttp_review_minutes"] for r in merged]),
            "merge_minutes": dist([r["ttp_merge_minutes"] for r in merged]),
            "agent_active_share": rnd(sum(r["agent_active_minutes"] for r in human) / max(1e-9, sum(r["wall_minutes"] or 0 for r in human)), 3),
            "human_latency_minutes": dist([r["human_latency_median_minutes"] for r in human]),
        },
    }


def table(rows, cols):
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(h) for i, h in enumerate(cols)]
    lines = ["  ".join(str(h).ljust(w) for h, w in zip(cols, widths))]
    lines.append("  ".join("-" * w for w in widths))
    for r in rows:
        lines.append("  ".join(str(c).ljust(w) for c, w in zip(r, widths)))
    return "\n".join(lines)


def parse_since(s):
    if not s:
        return None
    m = re.fullmatch(r"(\d+)d", s)
    if m:
        return datetime.now(timezone.utc) - timedelta(days=int(m.group(1)))
    return parse_ts(s if "T" in s else s + "T00:00:00+00:00")


def fmt_dist(d, unit=""):
    if not d["n"]:
        return "sin datos"
    return "mediana %s%s, p75 %s%s, p90 %s%s (n=%d)" % (d["median"], unit, d["p75"], unit, d["p90"], unit, d["n"])


def fmt_minutes(d):
    if not d["n"]:
        return "sin datos"
    h = lambda m: "%dm" % m if m < 120 else "%.1fh" % (m / 60)
    return "mediana %s, p75 %s, p90 %s (n=%d)" % (h(d["median"]), h(d["p75"]), h(d["p90"]), d["n"])


def load_rows(args):
    prices, prices_source = load_prices()
    sessions = scan(args.root, prices, parse_since(args.since))
    if args.project:
        sessions = [s for s in sessions if args.project.lower() in (s["cwd"].most_common(1)[0][0] if s["cwd"] else "").lower()]
    if args.split == "snap":
        decider = SnapDecider()
        with ThreadPoolExecutor(6) as pool:
            parts = list(pool.map(lambda s: split_episodes(s, decider), sessions))
        decider.save()
        sessions = [e for p in parts for e in p]
    prs = PullRequests(not args.no_gh)
    rows = [finish(s, prs) for s in sessions]
    prs.save()
    rows.sort(key=lambda r: r["start"])
    return rows, prices_source, prs.enabled


def report(args):
    rows, prices_source, gh_enabled = load_rows(args)
    unpriced = sorted({m for r in rows for m in r["unpriced_models"]})
    s = summarize(rows)
    if args.json:
        json.dump({"version": VERSION, "prices": prices_source, "unpriced_models": unpriced,
                   "summary": s, "episodes": rows}, sys.stdout, indent=2)
        print()
        return
    if args.csv:
        skip = ("models", "unpriced_models", "interventions_by_type", "interventions_by_phase", "pull_requests")
        fields = [k for k in rows[0] if k not in skip] if rows else []
        w = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        return
    re_ = s["resource_efficiency"]
    au = s["autonomy"]
    tt = s["time_to_production"]
    sessions_n = len({r["parent_session"] for r in rows})
    print("aiwq %s  ·  %d episodios en %d sesiones (corte: %s)  ·  precios: %s\n" % (VERSION, s["episodes"], sessions_n, args.split, prices_source))
    print("RESOURCE EFFICIENCY")
    print("  Costo total USD %.2f  ·  por episodio: %s" % (re_["cost_usd"], fmt_dist(re_["cost_per_episode"], "")))
    print("  Cache hit %.1f%%  ·  costo en subagentes %.1f%%\n" % (re_["cache_hit_rate"] * 100, re_["subagent_cost_share"] * 100))
    print("AUTONOMY  (%d episodios con prompt humano; clasificación heurística)" % au["human_episodes"])
    print("  Intervenciones por episodio: %s" % fmt_dist(au["interventions"]))
    print("  Sin contar 'ok, seguí':      %s" % fmt_dist(au["interventions_without_ack"]))
    print("  Episodios sin intervenciones: %.0f%%  ·  racha autónoma más larga (tool calls): %s" % (
        (au["zero_intervention_share"] or 0) * 100, fmt_dist(au["longest_streak"])))
    print("  Por tipo: " + ", ".join("%s %d" % kv for kv in au["by_type"].items()))
    print("  Por fase: " + ", ".join("%s %d" % kv for kv in au["by_phase"].items()) + "  ·  cortes en medio de una acción: %d\n" % au["mid_action_cuts"])
    print("TIME TO PRODUCTION  (termina en el merge; sin datos de deploy)")
    print("  Episodios con commit %d, con PR %d, mergeados %d%s" % (tt["with_commit"], tt["with_pr"], tt["merged"], "" if gh_enabled else "  (gh no disponible: sin merges)"))
    print("  Prompt → primer commit/PR: %s" % fmt_minutes(tt["agent_minutes"]))
    print("  Commit/PR → merge:         %s" % fmt_minutes(tt["review_minutes"]))
    print("  Prompt → merge:            %s" % fmt_minutes(tt["merge_minutes"]))
    print("  Agente trabajando: %.0f%% del tiempo de reloj  ·  latencia humana por episodio: %s\n" % (
        (tt["agent_active_share"] or 0) * 100, fmt_minutes(tt["human_latency_minutes"])))

    by_project = defaultdict(list)
    for r in rows:
        by_project[r["project"]].append(r)
    out = []
    for name, rs in sorted(by_project.items(), key=lambda kv: -sum(r["cost_usd"] for r in kv[1]))[: args.top]:
        g = summarize(rs)
        out.append((name[:30], g["episodes"], "%.2f" % g["resource_efficiency"]["cost_usd"],
                    g["autonomy"]["interventions_without_ack"]["median"] if g["autonomy"]["human_episodes"] else "-",
                    g["time_to_production"]["merged"],
                    fmt_minutes(g["time_to_production"]["merge_minutes"]).split(",")[0].replace("mediana ", "") if g["time_to_production"]["merged"] else "-"))
    print("POR PROYECTO")
    print(table(out, ("proyecto", "episodios", "USD", "interv. (med.)", "merges", "prompt→merge (med.)")))
    print()
    top = sorted(rows, key=lambda r: -r["cost_usd"])[: args.top]
    print("EPISODIOS MÁS CAROS  (detalle: aiwq show <sesión>)")
    print(table([(r["session_id"][:8] + r["session_id"][36:], r["project"][:24], r["start"][:16], r["main_model"], "%.2f" % r["cost_usd"],
                  r["interventions_without_ack"], r["longest_autonomous_streak"],
                  "%s" % (r["ttp_merge_minutes"] if r["ttp_merge_minutes"] is not None else "-")) for r in top],
                ("sesión", "proyecto", "inicio (UTC)", "modelo", "USD", "interv.", "racha", "→merge min")))
    if unpriced:
        print("\nSin precio (excluidos del costo): " + ", ".join(unpriced))


def show(args):
    prices, _ = load_prices()
    sessions = [s for s in scan(args.root, prices) if s["session_id"].startswith(args.session)]
    if len(sessions) != 1:
        sys.exit("%d sesiones coinciden con %r" % (len(sessions), args.session))
    s = sessions[0]
    r = finish(s, PullRequests(not args.no_gh))
    ivs, _ = interventions(s["events"])
    print("Sesión %s  ·  %s  ·  %s → %s" % (r["session_id"], r["cwd"], r["start"][:16], r["end"][:16]))
    print("USD %.2f  ·  %d tool calls  ·  racha más larga %d  ·  permisos: %s" % (
        r["cost_usd"], r["tool_calls"], r["longest_autonomous_streak"], r["permission_mode"] or "?"))
    print("Primer commit %s  ·  PRs %s  ·  merge %s\n" % (r["first_commit"] or "-", ", ".join(r["pull_requests"]) or "-", r["merged_at"] or "-"))
    first = next((d["text"] for _, ev, d in s["events"] if ev == "human" and d["kind"] == "mensaje"), "")
    print("Prompt inicial: " + first[:200].replace("\n", " "))
    print()
    print(table([(iv["ts"].isoformat()[:19], iv["type"], iv["phase"], "%.2f" % iv["position"],
                  iv["text"][:90].replace("\n", " ")) for iv in ivs],
                ("hora (UTC)", "tipo", "fase", "pos.", "texto")))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aiwq", description="AI Workflow Quality sobre el historial de Claude Code.")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    common.add_argument("--no-gh", action="store_true", help="no consulta GitHub para los merges")
    rp = sub.add_parser("report", parents=[common], help="métricas por episodio")
    rp.add_argument("--since", help="30d o AAAA-MM-DD")
    rp.add_argument("--project", help="filtra por texto en el cwd")
    rp.add_argument("--top", type=int, default=10)
    rp.add_argument("--split", choices=["session", "snap"], default="session",
                    help="episodio = sesión (por defecto) o sesión cortada por tarea nueva con SubQ Snap (envía mensajes a SubQ)")
    fmt = rp.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--csv", action="store_true")
    sp = sub.add_parser("show", parents=[common], help="intervenciones de una sesión (muestra texto de prompts)")
    sp.add_argument("session", help="id de sesión o prefijo")
    pp = sub.add_parser("prices", help="tabla de precios")
    pp.add_argument("action", choices=["update", "show"])
    args = ap.parse_args(argv)
    if args.cmd == "report":
        report(args)
    elif args.cmd == "show":
        show(args)
    elif args.action == "update":
        update_prices()
    else:
        prices, source = load_prices()
        print("precios: " + source)
        for name in sorted(prices):
            p = prices[name]
            print("%-32s in %.2f  out %.2f  (USD/MTok)" % (name, p["input_cost_per_token"] * 1e6, p.get("output_cost_per_token", 0) * 1e6))


if __name__ == "__main__":
    main()
