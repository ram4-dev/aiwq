#!/usr/bin/env python3
"""aiwq: AI Workflow Quality. Métricas de episodios de Claude Code sin dependencias.

Uso:
  python3 aiwq.py report [--since 30d] [--project TEXTO] [--top 20] [--json | --csv]
  python3 aiwq.py prices update
"""
import argparse
import csv
import glob
import json
import os
import re
import statistics
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

VERSION = "0.1.0"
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


def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def new_episode(session_id):
    return {
        "session_id": session_id,
        "start": None,
        "end": None,
        "cwd": Counter(),
        "branch": Counter(),
        "requests": 0,
        "subagent_requests": 0,
        "tokens": Counter(),
        "cost_usd": 0.0,
        "subagent_cost_usd": 0.0,
        "models": Counter(),
        "unpriced_models": set(),
    }


def scan(root, prices, since=None):
    episodes = {}
    seen = set()
    for path in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        in_subagent_file = os.sep + "subagents" + os.sep in path
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"assistant"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("type") != "assistant":
                    continue
                msg = rec.get("message") or {}
                usage = msg.get("usage")
                sid = rec.get("sessionId")
                if not usage or not sid or not rec.get("timestamp"):
                    continue
                key = (msg.get("id"), rec.get("requestId"))
                if key[0] and key in seen:
                    continue
                seen.add(key)
                ts = parse_ts(rec["timestamp"])
                if since and ts < since:
                    continue
                ep = episodes.get(sid) or episodes.setdefault(sid, new_episode(sid))
                ep["start"] = ts if ep["start"] is None or ts < ep["start"] else ep["start"]
                ep["end"] = ts if ep["end"] is None or ts > ep["end"] else ep["end"]
                if rec.get("cwd"):
                    ep["cwd"][rec["cwd"]] += 1
                if rec.get("gitBranch"):
                    ep["branch"][rec["gitBranch"]] += 1
                model = msg.get("model") or "?"
                is_sub = in_subagent_file or bool(rec.get("isSidechain"))
                ep["requests"] += 1
                ep["subagent_requests"] += is_sub
                ep["models"][model] += 1
                for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                    ep["tokens"][k] += usage.get(k, 0) or 0
                if model == "<synthetic>":
                    continue
                p = price_for(prices, model)
                if p is None:
                    ep["unpriced_models"].add(model)
                    continue
                cost = message_cost(p, usage)
                ep["cost_usd"] += cost
                if is_sub:
                    ep["subagent_cost_usd"] += cost
    return list(episodes.values())


def finish(ep):
    t = ep["tokens"]
    prompt_side = t["input_tokens"] + t["cache_read_input_tokens"] + t["cache_creation_input_tokens"]
    cwd = ep["cwd"].most_common(1)[0][0] if ep["cwd"] else ""
    return {
        "session_id": ep["session_id"],
        "project": os.path.basename(cwd.rstrip("/")) or "?",
        "cwd": cwd,
        "branch": ep["branch"].most_common(1)[0][0] if ep["branch"] else "",
        "start": ep["start"].isoformat(),
        "end": ep["end"].isoformat(),
        "wall_minutes": round((ep["end"] - ep["start"]).total_seconds() / 60, 1),
        "requests": ep["requests"],
        "cost_usd": round(ep["cost_usd"], 4),
        "subagent_cost_share": round(ep["subagent_cost_usd"] / ep["cost_usd"], 3) if ep["cost_usd"] else 0.0,
        "input_tokens": t["input_tokens"],
        "output_tokens": t["output_tokens"],
        "cache_read_tokens": t["cache_read_input_tokens"],
        "cache_creation_tokens": t["cache_creation_input_tokens"],
        "cache_hit_rate": round(t["cache_read_input_tokens"] / prompt_side, 3) if prompt_side else 0.0,
        "main_model": ep["models"].most_common(1)[0][0] if ep["models"] else "",
        "models": dict(ep["models"]),
        "unpriced_models": sorted(ep["unpriced_models"]),
    }


def pct(values, q):
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[q - 1]


def summarize(rows):
    costs = sorted(r["cost_usd"] for r in rows)
    read = sum(r["cache_read_tokens"] for r in rows)
    prompt_side = read + sum(r["input_tokens"] + r["cache_creation_tokens"] for r in rows)
    total = sum(costs)
    return {
        "episodes": len(rows),
        "cost_usd": round(total, 2),
        "cost_per_episode_median": round(pct(costs, 50), 2),
        "cost_per_episode_p75": round(pct(costs, 75), 2),
        "cost_per_episode_p90": round(pct(costs, 90), 2),
        "cache_hit_rate": round(read / prompt_side, 3) if prompt_side else 0.0,
        "output_tokens": sum(r["output_tokens"] for r in rows),
        "subagent_cost_share": round(sum(r["cost_usd"] * r["subagent_cost_share"] for r in rows) / total, 3) if total else 0.0,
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


def report(args):
    prices, prices_source = load_prices()
    rows = [finish(e) for e in scan(args.root, prices, parse_since(args.since))]
    if args.project:
        rows = [r for r in rows if args.project.lower() in r["cwd"].lower()]
    rows.sort(key=lambda r: r["start"])
    unpriced = sorted({m for r in rows for m in r["unpriced_models"]})
    if args.json:
        json.dump({"version": VERSION, "prices": prices_source, "unpriced_models": unpriced,
                   "summary": summarize(rows), "episodes": rows}, sys.stdout, indent=2)
        print()
        return
    if args.csv:
        fields = [k for k in rows[0] if k not in ("models", "unpriced_models")] if rows else []
        w = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        return
    s = summarize(rows)
    print("Resource Efficiency  ·  %d episodios  ·  precios: %s" % (s["episodes"], prices_source))
    print("Costo total USD %.2f  ·  por episodio: mediana %.2f, p75 %.2f, p90 %.2f" % (
        s["cost_usd"], s["cost_per_episode_median"], s["cost_per_episode_p75"], s["cost_per_episode_p90"]))
    print("Cache hit %.1f%%  ·  costo en subagentes %.1f%%\n" % (s["cache_hit_rate"] * 100, s["subagent_cost_share"] * 100))

    by_project = defaultdict(list)
    by_model = defaultdict(list)
    for r in rows:
        by_project[r["project"]].append(r)
        by_model[r["main_model"]].append(r)
    for title, groups in (("Por proyecto", by_project), ("Por modelo principal", by_model)):
        out = []
        for name, rs in sorted(groups.items(), key=lambda kv: -sum(r["cost_usd"] for r in kv[1])):
            g = summarize(rs)
            out.append((name, g["episodes"], "%.2f" % g["cost_usd"], "%.2f" % g["cost_per_episode_median"],
                        "%.1f%%" % (g["cache_hit_rate"] * 100)))
        print(title)
        print(table(out[: args.top], ("nombre", "episodios", "USD", "mediana USD", "cache hit")))
        print()
    top = sorted(rows, key=lambda r: -r["cost_usd"])[: args.top]
    print("Episodios más caros")
    print(table([(r["session_id"][:8], r["project"][:28], r["start"][:16], r["main_model"], "%.2f" % r["cost_usd"],
                  "%.0f%%" % (r["cache_hit_rate"] * 100), "%.0f%%" % (r["subagent_cost_share"] * 100)) for r in top],
                ("sesión", "proyecto", "inicio (UTC)", "modelo", "USD", "cache", "subag.")))
    if unpriced:
        print("\nSin precio (excluidos del costo): " + ", ".join(unpriced))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aiwq", description="AI Workflow Quality sobre el historial de Claude Code.")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("report", help="métricas por episodio")
    rp.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    rp.add_argument("--since", help="30d o AAAA-MM-DD")
    rp.add_argument("--project", help="filtra por texto en el cwd")
    rp.add_argument("--top", type=int, default=15)
    fmt = rp.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--csv", action="store_true")
    pp = sub.add_parser("prices", help="tabla de precios")
    pp.add_argument("action", choices=["update", "show"])
    args = ap.parse_args(argv)
    if args.cmd == "report":
        report(args)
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
