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
import html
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

VERSION = "0.5.0"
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
        "entrypoint": Counter(),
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


COMMIT_BRACKET_RE = re.compile(r"\[[^\]\n]+? ([0-9a-f]{7,40})\]")
ONELINE_RE = re.compile(r"^([0-9a-f]{7,12}) \S", re.M)
PUSH_RE = re.compile(r"\b[0-9a-f]{7,40}\.\.\.?([0-9a-f]{7,40})\s+\S+\s+->\s+\S+")
REMOTE_RE = re.compile(r"To (?:https://|git@)github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?\s")
CD_RE = re.compile(r"(?:^|&&|;|\n)\s*cd\s+(\"[^\"]+\"|'[^']+'|[^\s&;|]+)")


def result_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict))


def git_refs(command, content, cwd):
    """SHAs y remoto que deja un `git commit` o `git push` en la salida del comando."""
    text = result_text(content)
    shas = COMMIT_BRACKET_RE.findall(text) + PUSH_RE.findall(text)
    if "git commit" in command:
        first = ONELINE_RE.search(text)
        if first:
            shas.append(first.group(1))
    remote = REMOTE_RE.search(text)
    cds = [c.strip("\"'") for c in CD_RE.findall(command)]
    return {"shas": list(dict.fromkeys(shas)), "repo": remote.group(1) if remote else None,
            "path": os.path.expanduser(cds[-1]) if cds and cds[-1].startswith(("/", "~")) else cwd}


CODE_EXT = {"ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "go", "rs", "java", "kt", "swift", "c", "h", "cc", "cpp", "rb", "php", "cs", "vue", "svelte"}
CLIKE_EXT = CODE_EXT - {"py", "rb"}
TEST_PATH_RE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|\.(test|spec|e2e)\.\w+$|_test\.(go|py)$|(^|/)test_\w+\.py$")
BRANCH_RE = re.compile(r"\b(if|for|while|catch|switch|case|elif|except)\b|(?<!\?)\?(?![.?:=)])|&&|\|\|")
STRIP_RE = re.compile(r"//.*$|/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`")
SECURITY_RULES = [
    ("CWE-798 secreto hardcodeado", re.compile(r"(sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
                                                r"(password|passwd|secret|api_?key|token)\s*[:=]\s*['\"][^'\"\s$]{12,}['\"])", re.I)),
    ("CWE-95 eval", re.compile(r"\beval\s*\(|new\s+Function\s*\(")),
    ("CWE-78 inyección de comandos", re.compile(r"shell\s*=\s*True|os\.system\s*\(|\bexecSync?\s*\(\s*`[^`]*\$\{|child_process.*\$\{")),
    ("CWE-79 XSS", re.compile(r"\.innerHTML\s*=|dangerouslySetInnerHTML|document\.write\s*\(")),
    ("CWE-89 SQL armado con strings", re.compile(r"(?i)(select|insert|update|delete)\s[^;]{0,80}(\$\{|\"\s*\+|'\s*\+|f\"|%s\"\s*%)")),
    ("CWE-295 TLS desactivado", re.compile(r"rejectUnauthorized\s*:\s*false|verify\s*=\s*False|NODE_TLS_REJECT_UNAUTHORIZED")),
]


def ext_of(path):
    return path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""


CONTROL_RE = re.compile(r"\b(if|else|for|while|do|switch|catch|try)\b")
GENERATED_PATH_RE = re.compile(r"(^|/)(dist|build|out|vendor|node_modules|chunks|\.next|coverage)/|\.min\.\w+$|\.map$|(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock)$")


def is_generated(path, text):
    """Bundles y archivos minificados que el agente commitea como artefacto, no como código escrito."""
    if GENERATED_PATH_RE.search(path):
        return True
    lines = text.splitlines()
    return bool(lines) and (max(len(l) for l in lines) > 1000 or sum(len(l) for l in lines) / len(lines) > 200)


def cognitive(text, ext):
    """Aproximación a la Cognitive Complexity: +1 por rama, más el anidamiento en estructuras de control."""
    total = 0
    stack = []
    for raw in text.splitlines():
        line = STRIP_RE.sub("", raw)
        if ext in CLIKE_EXT:
            nest = stack.count(True)
            control = bool(CONTROL_RE.search(line))
            for ch in line:
                if ch == "{":
                    stack.append(control)
                    control = False
                elif ch == "}" and stack:
                    stack.pop()
        else:
            indent = len(raw) - len(raw.lstrip(" \t"))
            nest = max(0, indent // 4 - 1)
        for m in BRANCH_RE.finditer(line):
            tok = m.group(0)
            total += 1 if tok in ("&&", "||", "case") else 1 + nest
    return total


def norm_lines(text):
    out = []
    for raw in text.splitlines():
        s = re.sub(r"\s+", "", raw)
        out.append(s if len(s) >= 10 and not s.startswith(("import", "from", "//", "#", "*", "/*")) else "")
    return out


class Repos:
    """Encuentra commits: primero en el repo local del episodio, si no en un mirror en ~/.aiwq/repos."""

    def __init__(self):
        self.root = os.path.join(AIWQ_HOME, "repos")
        self.mirrors = {}
        self.window_cache = {}
        self.blob_windows = {}
        self.cache_path = os.path.join(AIWQ_HOME, "quality.json")
        self.cache = {}
        if os.path.exists(self.cache_path):
            with open(self.cache_path) as f:
                self.cache = json.load(f)
        self.dirty = False

    def save(self):
        if self.dirty:
            os.makedirs(AIWQ_HOME, exist_ok=True)
            with open(self.cache_path, "w") as f:
                json.dump(self.cache, f)

    def git(self, repo, *args, **kw):
        return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=kw.get("text", True), timeout=120)

    def mirror(self, slug):
        if slug in self.mirrors:
            return self.mirrors[slug]
        path = os.path.join(self.root, slug + ".git")
        if not os.path.isdir(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            cmd = (["gh", "repo", "clone", slug, path, "--", "--mirror", "--quiet"] if shutil.which("gh")
                   else ["git", "clone", "--mirror", "--quiet", "https://github.com/%s.git" % slug, path])
            try:
                ok = subprocess.run(cmd, capture_output=True, timeout=600, env=dict(os.environ, GIT_TERMINAL_PROMPT="0")).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
        else:
            self.git(path, "fetch", "--quiet", "--prune", "origin")
            ok = True
        self.mirrors[slug] = path if ok and os.path.isdir(path) else None
        return self.mirrors[slug]

    def local_repo(self, path):
        while path and path != "/" and not os.path.isdir(path):
            path = os.path.dirname(path)
        if not path or path == "/":
            return None
        top = self.git(path, "rev-parse", "--show-toplevel")
        return top.stdout.strip() if top.returncode == 0 else None

    def resolve(self, sha, candidates):
        for repo in candidates:
            if repo and self.git(repo, "cat-file", "-e", sha + "^{commit}").returncode == 0:
                full = self.git(repo, "rev-parse", sha).stdout.strip()
                return repo, full
        return None, None

    def blob(self, repo, rev, path):
        out = self.git(repo, "show", "%s:%s" % (rev, path))
        return out.stdout if out.returncode == 0 else ""

    def corpus_windows(self, repo, rev, exts):
        """Hashes de ventanas de 5 líneas de todos los archivos de código del árbol, para buscar duplicados."""
        key = (repo, rev, tuple(sorted(exts)))
        if key in self.window_cache:
            return self.window_cache[key]
        tree = self.git(repo, "ls-tree", "-r", "--format=%(objectname) %(objectsize) %(path)", rev).stdout.splitlines()
        blobs = [l.split(" ", 2) for l in tree if l.count(" ") >= 2]
        blobs = [o for o, size, p in blobs if ext_of(p) in exts and size.isdigit() and int(size) < 300_000 and "node_modules/" not in p][:4000]
        missing = [o for o in blobs if o not in self.blob_windows]
        if missing:
            proc = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], input="\n".join(missing).encode(), capture_output=True, timeout=300)
            data = proc.stdout
            pos = 0
            while pos < len(data):
                nl = data.index(b"\n", pos)
                header = data[pos:nl].split()
                size = int(header[2]) if len(header) == 3 else 0
                body = data[nl + 1: nl + 1 + size].decode("utf-8", "replace")
                pos = nl + 1 + size + 1
                lines = [l for l in norm_lines(body) if l]
                self.blob_windows[header[0].decode()] = [hash(tuple(lines[i:i + 5])) for i in range(len(lines) - 4)]
        counts = Counter()
        for o in blobs:
            counts.update(self.blob_windows.get(o, ()))
        self.window_cache = {key: counts}
        return counts


def commit_quality(repos, repo, sha):
    """Métricas de un commit contra su padre; los commits son inmutables, así que se cachean por SHA."""
    key = "v1:" + sha
    if key in repos.cache:
        cached = repos.cache[key]
        return None if cached is None else (Counter(cached[0]), Counter(cached[1]))
    result = _commit_quality(repos, repo, sha)
    repos.cache[key] = None if result is None else [dict(result[0]), dict(result[1])]
    repos.dirty = True
    return result


def _commit_quality(repos, repo, sha):
    parents = repos.git(repo, "rev-list", "--parents", "-n1", sha).stdout.split()
    if len(parents) != 2:
        return None
    parent = parents[1]
    numstat = repos.git(repo, "diff", "--numstat", "--no-renames", parent, sha).stdout.splitlines()
    patch = repos.git(repo, "diff", "-U0", "--no-renames", parent, sha).stdout
    added_by_file = defaultdict(list)
    current = None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and not line.startswith("+++") and current:
            added_by_file[current].append(line[1:])
    q = Counter()
    findings = Counter()
    exts = set()
    added_windows = []
    for row in numstat:
        parts = row.split("\t")
        if len(parts) != 3 or parts[0] == "-":
            continue
        add, rem, path = int(parts[0]), int(parts[1]), parts[2]
        ext = ext_of(path)
        if ext not in CODE_EXT:
            continue
        after = repos.blob(repo, sha, path)
        if is_generated(path, after):
            q["generated_loc_skipped"] += add + rem
            continue
        exts.add(ext)
        is_test = bool(TEST_PATH_RE.search(path))
        q["test_loc_added" if is_test else "prod_loc_added"] += add
        q["loc_added"] += add
        q["loc_removed"] += rem
        q["files"] += 1
        q["test_files"] += is_test
        if not is_test:
            q["complexity_delta"] += cognitive(after, ext) - cognitive(repos.blob(repo, parent, path), ext)
            for line in added_by_file.get(path, []):
                for name, rule in SECURITY_RULES:
                    if rule.search(line):
                        findings[name] += 1
        lines = [l for l in norm_lines("\n".join(added_by_file.get(path, []))) if l]
        added_windows += [hash(tuple(lines[i:i + 5])) for i in range(len(lines) - 4)]
        q["dup_candidate_lines"] += len(lines)
    if added_windows:
        corpus = repos.corpus_windows(repo, sha, exts)
        own = Counter(added_windows)
        q["dup_windows"] = sum(1 for w in added_windows if corpus[w] > own[w])
        q["windows"] = len(added_windows)
    return q, findings


def episode_quality(repos, events, cwd, pr_infos):
    commits = []
    slugs = [m.group(1) for m in (re.match(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/\d+", u) for u, _ in pr_infos) if m]
    for _, ev, d in events:
        if ev in ("commit", "gitref") and d.get("shas"):
            local = repos.local_repo(d.get("path") or cwd)
            cands = [local] + [repos.mirror(s) for s in ([d["repo"]] if d.get("repo") else []) + slugs]
            for sha in d["shas"]:
                repo, full = repos.resolve(sha, cands)
                if repo:
                    commits.append((repo, full))
    for url, info in pr_infos:
        m = re.match(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/\d+", url)
        mirror = repos.mirror(m.group(1)) if m else None
        for oid in (info or {}).get("commits", []):
            repo, full = repos.resolve(oid, [mirror])
            if repo:
                commits.append((repo, full))
    commits = list(dict.fromkeys(commits))
    if not commits:
        return None
    total = Counter()
    findings = Counter()
    analyzed = 0
    for repo, sha in commits:
        r = commit_quality(repos, repo, sha)
        if r is None:
            continue
        analyzed += 1
        total.update(r[0])
        findings.update(r[1])
    if not analyzed or not total["loc_added"] + total["loc_removed"]:
        return {"commits": analyzed, "loc_changed": 0, "generated_loc_skipped": total["generated_loc_skipped"]}
    changed = total["loc_added"] + total["loc_removed"]
    return {
        "commits": analyzed,
        "loc_changed": changed,
        "complexity_delta": total["complexity_delta"],
        "complexity_delta_per_100": round(100 * total["complexity_delta"] / changed, 1) if changed >= 20 else None,
        "duplicated_share": round(total["dup_windows"] / total["windows"], 3) if total["windows"] else 0.0,
        "test_loc_share": round(total["test_loc_added"] / total["loc_added"], 3) if total["loc_added"] else 0.0,
        "touched_tests": total["test_files"] > 0,
        "security_findings": sum(findings.values()),
        "security_per_100": round(100 * sum(findings.values()) / total["prod_loc_added"], 2) if total["prod_loc_added"] else 0.0,
        "generated_loc_skipped": total["generated_loc_skipped"],
        "security_by_cwe": dict(findings),
    }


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
            events.append(("commit", git_refs(command, block.get("content"), rec.get("cwd"))))
        elif "git push" in command and not block.get("is_error"):
            events.append(("gitref", git_refs(command, block.get("content"), rec.get("cwd"))))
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
                if rec.get("entrypoint") and not in_subagent_file:
                    s["entrypoint"][rec["entrypoint"]] += 1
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

    def get(self, url, commits=False):
        if url in self.cache and (not commits or "commits" in self.cache[url]):
            return self.cache[url]
        if not self.enabled:
            return self.cache.get(url)
        try:
            out = subprocess.run(["gh", "pr", "view", url, "--json", "createdAt,mergedAt,closedAt,state,commits"],
                                 capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if out.returncode != 0:
            info = {"state": "UNKNOWN"}
        else:
            info = json.loads(out.stdout)
            info["commits"] = [c["oid"] for c in info.get("commits", [])]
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


def finish(s, prs=None, repos=None):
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
    entrypoint = s["entrypoint"].most_common(1)[0][0] if s["entrypoint"] else ""
    quality = episode_quality(repos, events, cwd, [(u, prs.get(u, commits=True) if prs else None) for u in pr_urls]) if repos else None
    return {
        "session_id": s["session_id"],
        "parent_session": s.get("parent_session", s["session_id"]),
        "project": os.path.basename(cwd.rstrip("/")) or "?",
        "cwd": cwd,
        "branch": s["branch"].most_common(1)[0][0] if s["branch"] else "",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "entrypoint": entrypoint,
        "automated": entrypoint == "sdk-cli",
        "human_driven": bool(human) and entrypoint != "sdk-cli",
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
        "code_quality": quality,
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
    cq = [r["code_quality"] for r in rows if r.get("code_quality") and r["code_quality"].get("loc_changed")]
    cwe = Counter()
    for c in cq:
        cwe.update(c["security_by_cwe"])
    return {
        "episodes": len(rows),
        "resource_efficiency": {
            "cost_usd": round(total, 2),
            "cost_per_episode": dist([r["cost_usd"] for r in rows if not r["automated"]]),
            "cache_hit_rate": round(read / prompt_side, 3) if prompt_side else 0.0,
            "output_tokens": sum(r["output_tokens"] for r in rows),
            "subagent_cost_share": round(sum(r["cost_usd"] * r["subagent_cost_share"] for r in rows) / total, 3) if total else 0.0,
            "automated_sessions": len({r["parent_session"] for r in rows if r["automated"]}),
            "automated_cost_usd": round(sum(r["cost_usd"] for r in rows if r["automated"]), 2),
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
        "code_quality": {
            "episodes": len(cq),
            "loc_changed": dist([c["loc_changed"] for c in cq]),
            "complexity_delta_per_100": dist([c["complexity_delta_per_100"] for c in cq]),
            "duplicated_share": dist([c["duplicated_share"] for c in cq]),
            "touched_tests_share": round(sum(1 for c in cq if c["touched_tests"]) / len(cq), 3) if cq else None,
            "test_loc_share": dist([c["test_loc_share"] for c in cq]),
            "security_findings": sum(c["security_findings"] for c in cq),
            "security_per_100": dist([c["security_per_100"] for c in cq]),
            "security_by_cwe": dict(cwe.most_common()),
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
            parts = list(pool.map(lambda s: [s] if s["entrypoint"] and s["entrypoint"].most_common(1)[0][0] == "sdk-cli" else split_episodes(s, decider), sessions))
        decider.save()
        sessions = [e for p in parts for e in p]
    prs = PullRequests(not args.no_gh)
    repos = Repos() if args.quality else None
    rows = [finish(s, prs, repos) for s in sessions]
    prs.save()
    if repos:
        repos.save()
    rows.sort(key=lambda r: r["start"])
    return rows, prices_source, prs.enabled


HTML_CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fbfbfa,#141414);--fg:light-dark(#1d1d1b,#ececea);--muted:light-dark(#6b6b66,#a3a39d);
--line:light-dark(#e4e4df,#2c2c2a);--accent:light-dark(#2f6fde,#7aa7ff);--accent2:light-dark(#d9822b,#f0a35e);--soft:light-dark(#f1f1ee,#1d1d1c)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif}
main{max-width:1040px;margin:0 auto;padding:40px 24px 64px}h1{font-size:28px;line-height:1.2;margin:0 0 8px;letter-spacing:-.01em}
h2{font-size:20px;margin:48px 0 6px;padding-top:20px;border-top:1px solid var(--line)}h3{font-size:15px;margin:24px 0 8px}
.meta,.intro,.note{color:var(--muted)}.meta{font-size:13px;margin-bottom:20px}.lede{font-size:17px;margin:0 0 24px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));border-top:1px solid var(--line);border-bottom:1px solid var(--line);margin:8px 0 8px}
.stat{padding:14px 12px}.stat b{display:block;font-size:24px;font-variant-numeric:tabular-nums;letter-spacing:-.01em}.stat span{font-size:12.5px;color:var(--muted)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:8px 40px}
.bars{display:grid;grid-template-columns:minmax(0,max-content) minmax(60px,1fr) max-content;gap:6px 10px;align-items:center;font-size:13.5px}
.bars .track{height:10px;background:var(--soft);border-radius:2px;overflow:hidden}.bars .fill{height:100%;background:var(--accent)}
.bars .val{font-variant-numeric:tabular-nums;color:var(--muted);text-align:right}.bars .lbl{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:220px;min-width:0}
.range{display:grid;grid-template-columns:minmax(0,max-content) minmax(0,1fr);gap:10px 12px;align-items:center;font-size:13.5px}
.range svg{width:100%;height:26px;overflow:visible}.range text{fill:var(--muted);font-size:11px}
.hist svg{width:100%;height:120px}.hist text{fill:var(--muted);font-size:10.5px}
.table{overflow-x:auto;border-top:1px solid var(--line)}table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
th,td{padding:7px 6px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}th:nth-child(-n+3),td:nth-child(-n+3){text-align:left}
th{font-weight:600;color:var(--muted);cursor:pointer;user-select:none;position:sticky;top:0;background:var(--bg)}th[aria-sort]::after{content:" ↕";opacity:.5}
.filter{display:flex;gap:10px;align-items:center;margin:12px 0;font-size:13.5px}.filter input{font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);min-width:220px}
.note{font-size:13.5px}code{font:12.5px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--soft);padding:1px 4px;border-radius:4px}
footer{margin-top:56px;padding-top:16px;border-top:1px solid var(--line);font-size:12.5px;color:var(--muted)}ul{padding-left:20px}li{margin:3px 0}
@media (max-width:520px){main{padding:24px 16px}h1{font-size:23px}.stat b{font-size:20px}.stats{grid-template-columns:1fr 1fr}
.cols{grid-template-columns:minmax(0,1fr)}.bars .lbl{max-width:42vw}.range{grid-template-columns:minmax(0,1fr)}.filter{flex-wrap:wrap}.filter input{min-width:0;width:100%}}
"""

HTML_JS = """
document.querySelectorAll('table[data-sortable]').forEach(function(t){
  var body=t.tBodies[0];
  t.querySelectorAll('th').forEach(function(th,i){th.setAttribute('aria-sort','none');th.addEventListener('click',function(){
    var dir=th.dataset.dir==='desc'?'asc':'desc';th.dataset.dir=dir;
    var rows=Array.prototype.slice.call(body.rows);
    rows.sort(function(a,b){var x=a.cells[i].dataset.v,y=b.cells[i].dataset.v;var nx=parseFloat(x),ny=parseFloat(y);
      var c=(!isNaN(nx)&&!isNaN(ny))?nx-ny:String(x).localeCompare(String(y));return dir==='asc'?c:-c;});
    rows.forEach(function(r){body.appendChild(r);});});});
});
var f=document.getElementById('filtro');if(f){f.addEventListener('input',function(){var q=f.value.toLowerCase();
  document.querySelectorAll('#episodios tbody tr').forEach(function(r){r.hidden=q&&r.dataset.p.indexOf(q)<0;});});}
"""


def esc(v):
    return html.escape("" if v is None else str(v))


def fmt_num(v, nd=0, suffix=""):
    if v is None:
        return "–"
    return ("{:,.%df}" % nd).format(v).replace(",", " ") + suffix


def fmt_min(m):
    if m is None:
        return "–"
    return "%d min" % round(m) if m < 120 else "%.1f h" % (m / 60)


def bars_html(items, fmt=lambda v: fmt_num(v)):
    if not items:
        return '<p class="note">Sin datos.</p>'
    top = max(v for _, v in items) or 1
    out = ['<div class="bars">']
    for label, v in items:
        out.append('<span class="lbl" title="%s">%s</span><span class="track"><span class="fill" style="width:%.1f%%;display:block"></span></span><span class="val">%s</span>'
                   % (esc(label), esc(label), 100 * max(v, 0) / top, esc(fmt(v))))
    out.append("</div>")
    return "".join(out)


def range_html(items, fmt=fmt_min):
    """Mediana, p75 y p90 de cada tramo en una escala común."""
    items = [(l, d) for l, d in items if d["n"]]
    if not items:
        return '<p class="note">Sin datos.</p>'
    top = max(d["p90"] for _, d in items) or 1
    out = ['<div class="range">']
    for label, d in items:
        x = lambda v: 100 * v / top
        out.append('<span>%s <span class="note">(n=%d)</span></span><svg viewBox="0 0 100 26" preserveAspectRatio="none" role="img" aria-label="%s: mediana %s, p75 %s, p90 %s">'
                   '<line x1="0" x2="100" y1="10" y2="10" stroke="var(--line)" stroke-width="1" vector-effect="non-scaling-stroke"/>'
                   '<rect x="%.2f" y="5" width="%.2f" height="10" fill="var(--accent)" opacity=".35"/>'
                   '<line x1="%.2f" x2="%.2f" y1="10" y2="10" stroke="var(--accent)" stroke-width="2" vector-effect="non-scaling-stroke"/>'
                   '<line x1="%.2f" x2="%.2f" y1="3" y2="17" stroke="var(--fg)" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>'
                   % (esc(label), d["n"], esc(label), fmt(d["median"]), fmt(d["p75"]), fmt(d["p90"]),
                      0, x(d["p75"]), x(d["p75"]), x(d["p90"]), x(d["median"]), x(d["median"])))
        out.append('<span></span><span class="note" style="font-size:12px;margin-top:-8px">mediana %s · p75 %s · p90 %s</span>'
                   % (fmt(d["median"]), fmt(d["p75"]), fmt(d["p90"])))
    out.append("</div>")
    return "".join(out)


def hist_html(values, bins, label, labels=None):
    """Histograma en SVG con bins [a, b) y el último abierto."""
    counts = [0] * len(bins)
    for v in values:
        for i, (a, b) in enumerate(bins):
            if v >= a and (b is None or v < b):
                counts[i] += 1
                break
    top = max(counts) or 1
    w = 100 / len(bins)
    parts = ['<div class="hist"><svg viewBox="0 0 100 60" preserveAspectRatio="none" role="img" aria-label="%s">' % esc(label)]
    for i, c in enumerate(counts):
        h = 44 * c / top
        parts.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="var(--accent)"><title>%d</title></rect>' % (i * w + w * .12, 46 - h, w * .76, h, c))
    parts.append("</svg>")
    parts.append('<div style="display:grid;grid-template-columns:repeat(%d,1fr);font-size:11px;color:var(--muted);text-align:center">' % len(bins))
    names = labels or [("%s+" % a if b is None else ("%s" % a if b - a == 1 else "%s–%s" % (a, b - 1))) for a, b in bins]
    for name, c in zip(names, counts):
        parts.append("<span>%s<br><b style='color:var(--fg)'>%d</b></span>" % (esc(name), c))
    parts.append("</div></div>")
    return "".join(parts)


def render_html(s, rows, meta):
    re_, au, tt, cq = s["resource_efficiency"], s["autonomy"], s["time_to_production"], s["code_quality"]
    human = [r for r in rows if r["human_driven"]]
    period = (min(r["start"] for r in rows)[:10], max(r["end"] for r in rows)[:10]) if rows else ("–", "–")
    by_project = defaultdict(float)
    by_model = defaultdict(float)
    for r in rows:
        by_project[r["project"]] += r["cost_usd"]
        by_model[r["main_model"]] += r["cost_usd"]
    stats = [
        ("USD %s" % fmt_num(re_["cost_usd"], 0), "costo a precio de lista"),
        ("USD %s" % fmt_num(re_["cost_per_episode"]["median"], 2), "mediana por episodio"),
        ("%s%%" % fmt_num((au["zero_intervention_share"] or 0) * 100), "episodios sin intervenciones"),
        (fmt_min(tt["merge_minutes"]["median"]), "prompt → merge (mediana)"),
    ]
    if meta["quality"]:
        stats.append(("+%s" % fmt_num(cq["complexity_delta_per_100"]["median"], 1) if cq["episodes"] else "–", "Δ complejidad cada 100 LOC"))
        stats.append(("%s%%" % fmt_num((cq["touched_tests_share"] or 0) * 100) if cq["episodes"] else "–", "episodios que tocan tests"))
    lede = ("<strong>%d episodios</strong> conducidos por una persona y %d sesiones headless costaron <strong>USD %s</strong>; "
            "el %s%% de los episodios terminó sin intervenciones humanas y la mediana del prompt al merge fue <strong>%s</strong>.") % (
        au["human_episodes"], re_["automated_sessions"], fmt_num(re_["cost_usd"], 0), fmt_num((au["zero_intervention_share"] or 0) * 100), fmt_min(tt["merge_minutes"]["median"]))
    out = ['<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
           "<title>AI Workflow Quality · %s a %s</title><style>%s</style></head><body><main>" % (period[0], period[1], HTML_CSS),
           "<header><h1>AI Workflow Quality: %s a %s</h1>" % (period[0], period[1]),
           '<p class="meta">aiwq %s · generado %s · episodio = %s · precios: %s</p>' % (
               esc(VERSION), esc(meta["generated"]), "tarea (SubQ Snap)" if meta["split"] == "snap" else "sesión", esc(meta["prices"])),
           '<p class="lede">%s</p></header>' % lede,
           '<section class="stats" aria-label="Resumen">%s</section>' % "".join('<div class="stat"><b>%s</b><span>%s</span></div>' % (esc(v), esc(l)) for v, l in stats)]

    out.append('<section id="recursos"><h2>Resource efficiency</h2><p class="intro">Costo estimado a precio de lista a partir de los tokens de cada request, '
               'con cache read y cache creation separados por TTL. Cache hit %s%%; los subagentes se llevan el %s%% del costo. '
               'Incluye %d sesiones headless (<code>claude -p</code>) por USD %s, que no entran en Autonomy ni en la tabla de episodios.</p>' % (
                   fmt_num(re_["cache_hit_rate"] * 100, 1), fmt_num(re_["subagent_cost_share"] * 100, 1), re_["automated_sessions"], fmt_num(re_["automated_cost_usd"], 0)))
    out.append('<div class="cols"><div><h3>Por proyecto</h3>%s</div><div><h3>Por modelo principal</h3>%s</div></div>' % (
        bars_html(sorted(by_project.items(), key=lambda kv: -kv[1])[:10], lambda v: "USD %s" % fmt_num(v, 0)),
        bars_html(sorted(((k, v) for k, v in by_model.items() if v > 0), key=lambda kv: -kv[1])[:8], lambda v: "USD %s" % fmt_num(v, 0))))
    out.append('<h3>Costo por episodio</h3>%s</section>' % hist_html(
        [r["cost_usd"] for r in rows if not r["automated"]], [(0, 1), (1, 5), (5, 10), (10, 25), (25, 50), (50, None)], "Episodios por rango de costo en USD",
        ["< 1", "1–5", "5–10", "10–25", "25–50", "50+"]))

    out.append('<section id="autonomia"><h2>Autonomy</h2><p class="intro">Intervenciones humanas después del prompt inicial en %d episodios conducidos por una persona. '
               'Mediana %s, p90 %s; racha autónoma más larga: mediana de %s tool calls. Menos intervenciones no es necesariamente mejor.</p>' % (
                   au["human_episodes"], fmt_num(au["interventions"]["median"]), fmt_num(au["interventions"]["p90"]), fmt_num(au["longest_streak"]["median"])))
    out.append('<div class="cols"><div><h3>Por tipo</h3>%s</div><div><h3>Por fase</h3>%s</div></div>' % (
        bars_html(list(au["by_type"].items())), bars_html(list(au["by_phase"].items()))))
    out.append('<h3>Intervenciones por episodio</h3>%s<p class="note">El tipo sale de una heurística (83%% de acuerdo con una revisión manual de 41 casos). '
               'La fase depende de cuándo editó el agente, incluidas las escrituras con Bash.</p></section>' % hist_html(
                   [r["interventions"] for r in human], [(0, 1), (1, 2), (2, 4), (4, 8), (8, 16), (16, None)], "Episodios por cantidad de intervenciones",
                   ["0", "1", "2–3", "4–7", "8–15", "16+"]))

    out.append('<section id="ttp"><h2>Time to production</h2><p class="intro">%d episodios hicieron commit, %d abrieron PR y %d llegaron al merge. '
               'Termina en el merge porque no hay datos de deploy. El agente trabajó el %s%% del tiempo de reloj.%s</p>' % (
                   tt["with_commit"], tt["with_pr"], tt["merged"], fmt_num((tt["agent_active_share"] or 0) * 100),
                   "" if meta["gh"] else " <b>Sin <code>gh</code> no se pudieron consultar los merges.</b>"))
    out.append(range_html([("Prompt → primer commit o PR", tt["agent_minutes"]), ("Commit o PR → merge", tt["review_minutes"]),
                           ("Prompt → merge", tt["merge_minutes"]), ("Latencia humana entre turnos", tt["human_latency_minutes"])]))
    out.append('<p class="note">Barra: de 0 al p75; línea fina: hasta el p90; marca vertical: mediana.</p></section>')

    if meta["quality"]:
        out.append('<section id="calidad"><h2>Code quality</h2><p class="intro">Delta que introdujeron los commits de %d episodios con código analizable, '
                   'sin bundles ni archivos minificados. Mediana de %s LOC cambiadas por episodio.</p>' % (cq["episodes"], fmt_num(cq["loc_changed"]["median"])))
        cqs = [r["code_quality"] for r in rows if r.get("code_quality") and r["code_quality"].get("loc_changed")]
        out.append('<div class="cols"><div><h3>Δ complejidad cognitiva cada 100 LOC</h3>%s</div><div><h3>Share de LOC de test</h3>%s</div></div>' % (
            hist_html([c["complexity_delta_per_100"] for c in cqs if c["complexity_delta_per_100"] is not None],
                      [(-10**6, 0), (0, 5), (5, 10), (10, 20), (20, 40), (40, None)], "Episodios por Δ de complejidad", ["< 0", "0–5", "5–10", "10–20", "20–40", "40+"]),
            hist_html([round(c["test_loc_share"] * 100) for c in cqs], [(0, 1), (1, 20), (20, 40), (40, 60), (60, 80), (80, None)], "Episodios por % de LOC de test",
                      ["0%", "1–20%", "20–40%", "40–60%", "60–80%", "80%+"])))
        sec = cq["security_by_cwe"]
        out.append('<h3>Seguridad</h3><p>%s</p><p class="note">Duplicación: mediana %s%% de las líneas agregadas copian código existente (solo copias textuales). '
                   'Complejidad validada contra cognitive-complexity-ts (r = 0,96). Las reglas de seguridad marcan riesgos, no defectos confirmados.</p></section>' % (
                       ", ".join("%s: %d" % (esc(k), v) for k, v in sec.items()) if sec else "Sin hallazgos en el código de producción agregado.",
                       fmt_num((cq["duplicated_share"]["median"] or 0) * 100)))

    cols = ["Episodio", "Proyecto", "Inicio (UTC)", "Modelo", "USD", "Interv.", "Racha", "→ merge", "LOC", "Δ comp./100", "Tests"]
    out.append('<section id="episodios-sec"><h2>Episodios</h2><div class="filter"><label for="filtro">Filtrar por proyecto</label><input id="filtro" type="search" placeholder="twitch-predict"></div>'
               '<div class="table"><table id="episodios" data-sortable><thead><tr>%s</tr></thead><tbody>' % "".join("<th>%s</th>" % c for c in cols))
    for r in sorted((r for r in rows if not r["automated"]), key=lambda r: -r["cost_usd"]):
        c = r.get("code_quality") or {}
        cells = [(r["session_id"][:8] + r["session_id"][36:], r["session_id"]), (r["project"][:24], r["project"]), (r["start"][:16].replace("T", " "), r["start"]),
                 (r["main_model"].replace("claude-", ""), r["main_model"]), (fmt_num(r["cost_usd"], 2), r["cost_usd"]),
                 (r["interventions"] if r["human_driven"] else "–", r["interventions"]), (r["longest_autonomous_streak"], r["longest_autonomous_streak"]),
                 (fmt_min(r["ttp_merge_minutes"]), r["ttp_merge_minutes"] if r["ttp_merge_minutes"] is not None else -1),
                 (fmt_num(c.get("loc_changed")) if c.get("loc_changed") else "–", c.get("loc_changed") or 0),
                 (fmt_num(c.get("complexity_delta_per_100"), 1) if c.get("complexity_delta_per_100") is not None else "–", c.get("complexity_delta_per_100") if c.get("complexity_delta_per_100") is not None else -9999),
                 ("%s%%" % fmt_num(c["test_loc_share"] * 100) if c.get("loc_changed") else "–", c.get("test_loc_share", -1) if c.get("loc_changed") else -1)]
        out.append('<tr data-p="%s">%s</tr>' % (esc(r["project"].lower()), "".join('<td data-v="%s">%s</td>' % (esc(v), esc(t)) for t, v in cells)))
    out.append("</tbody></table></div></section>")

    out.append('<section id="metodo"><h2>Cómo se mide</h2><ul>'
               '<li><b>Episodio:</b> %s</li>'
               '<li><b>Costo:</b> tokens de cada request deduplicados por <code>message.id</code> y <code>requestId</code>, con precios de LiteLLM; coincide con ccusage a menos de 1 centavo por sesión.</li>'
               '<li><b>Intervenciones:</b> mensajes, interrupciones, respuestas, permisos manuales y comandos humanos; se excluyen los mensajes inyectados por el harness.</li>'
               '<li><b>Time to production:</b> primer <code>git commit</code> del agente y PRs creados en el episodio, con la hora de merge según GitHub.</li>'
               '<li><b>Code quality:</b> diff de cada commit contra su padre, leído del repo local o de un mirror.</li>'
               '<li>Asociación no es causalidad: estas métricas describen resultados, no premian prácticas.</li></ul></section>' % (
                   "una tarea; SubQ Snap decide en cada mensaje humano si empieza una tarea nueva (F1 0,75 contra etiquetas manuales)." if meta["split"] == "snap"
                   else "una sesión de Claude Code; usá <code>--split snap</code> para cortar por tarea."))
    out.append('<footer>Generado con aiwq desde el historial local de Claude Code. No incluye texto de prompts.</footer></main><script>%s</script></body></html>' % HTML_JS)
    return "".join(out)


def report(args):
    rows, prices_source, gh_enabled = load_rows(args)
    unpriced = sorted({m for r in rows for m in r["unpriced_models"]})
    s = summarize(rows)
    if args.html:
        meta = {"sessions": len({r["parent_session"] for r in rows}), "split": args.split, "quality": args.quality, "gh": gh_enabled,
                "prices": prices_source, "generated": datetime.now().strftime("%Y-%m-%d %H:%M")}
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(render_html(s, rows, meta))
        print("Reporte en %s" % os.path.abspath(args.html))
        return
    if args.json:
        json.dump({"version": VERSION, "prices": prices_source, "unpriced_models": unpriced,
                   "summary": s, "episodes": rows}, sys.stdout, indent=2)
        print()
        return
    if args.csv:
        skip = ("models", "unpriced_models", "interventions_by_type", "interventions_by_phase", "pull_requests", "code_quality")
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
    print("  Cache hit %.1f%%  ·  costo en subagentes %.1f%%  ·  sesiones headless (claude -p): %d, USD %.2f\n" % (
        re_["cache_hit_rate"] * 100, re_["subagent_cost_share"] * 100, re_["automated_sessions"], re_["automated_cost_usd"]))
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
    cq = s["code_quality"]
    if args.quality:
        print("CODE QUALITY  (delta de los commits de cada episodio; %d episodios con código)" % cq["episodes"])
        print("  LOC cambiadas por episodio: %s" % fmt_dist(cq["loc_changed"]))
        print("  Δ complejidad cognitiva cada 100 LOC: %s" % fmt_dist(cq["complexity_delta_per_100"]))
        print("  Share de líneas agregadas que duplican código: %s" % fmt_dist(cq["duplicated_share"]))
        print("  Episodios que tocan tests: %.0f%%  ·  share de LOC de test: %s" % ((cq["touched_tests_share"] or 0) * 100, fmt_dist(cq["test_loc_share"])))
        print("  Hallazgos de seguridad: %d (%s)\n" % (cq["security_findings"], ", ".join("%s %d" % kv for kv in cq["security_by_cwe"].items()) or "ninguno"))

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
    rp.add_argument("--quality", action="store_true",
                    help="Code Quality de los commits de cada episodio (lee repos locales o clona mirrors en ~/.aiwq/repos)")
    rp.add_argument("--split", choices=["session", "snap"], default="session",
                    help="episodio = sesión (por defecto) o sesión cortada por tarea nueva con SubQ Snap (envía mensajes a SubQ)")
    fmt = rp.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--csv", action="store_true")
    fmt.add_argument("--html", metavar="ARCHIVO", help="reporte HTML autocontenido para compartir (sin texto de prompts)")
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
