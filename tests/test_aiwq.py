import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aiwq  # noqa: E402

PRICES = {"m": {"input_cost_per_token": 1e-6, "output_cost_per_token": 1e-5,
                "cache_creation_input_token_cost": 1.25e-6, "cache_creation_input_token_cost_above_1hr": 2e-6,
                "cache_read_input_token_cost": 1e-7}}


def line(msg_id, req, session, usage, sidechain=False):
    return json.dumps({"type": "assistant", "sessionId": session, "requestId": req, "isSidechain": sidechain,
                       "timestamp": "2026-12-01T10:00:00Z", "cwd": "/repo/app",
                       "message": {"id": msg_id, "model": "m", "usage": usage}})


class CostTest(unittest.TestCase):
    def test_splits_cache_creation_by_ttl(self):
        u = {"input_tokens": 1000, "output_tokens": 100, "cache_read_input_tokens": 10000,
             "cache_creation_input_tokens": 3000, "cache_creation": {"ephemeral_1h_input_tokens": 1000}}
        self.assertAlmostEqual(aiwq.message_cost(PRICES["m"], u), 0.001 + 0.001 + 0.001 + 0.0025 + 0.002)

    def test_streamed_blocks_count_once_and_subagents_roll_up(self):
        u = {"input_tokens": 1_000_000, "output_tokens": 0}
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "p", "s1", "subagents"))
            with open(os.path.join(root, "p", "s1.jsonl"), "w") as f:
                f.write(line("a", "r1", "s1", u) + "\n" + line("a", "r1", "s1", u) + "\n")
            with open(os.path.join(root, "p", "s1", "subagents", "agent-x.jsonl"), "w") as f:
                f.write(line("b", "r2", "s1", u, sidechain=True) + "\n")
            [ep] = [aiwq.finish(e) for e in aiwq.scan(root, PRICES)]
        self.assertEqual(ep["requests"], 2)
        self.assertAlmostEqual(ep["cost_usd"], 2.0)
        self.assertAlmostEqual(ep["subagent_cost_share"], 0.5)
        self.assertEqual(ep["project"], "app")


def user(uuid, ts, content, **extra):
    rec = {"type": "user", "uuid": uuid, "sessionId": "s", "timestamp": "2026-12-01T10:%s:00Z" % ts,
           "message": {"content": content}}
    rec.update(extra)
    return json.dumps(rec)


def assistant(uuid, ts, blocks):
    return json.dumps({"type": "assistant", "uuid": uuid, "sessionId": "s", "timestamp": "2026-12-01T10:%s:00Z" % ts,
                       "message": {"id": uuid, "content": blocks}})


class AutonomyTest(unittest.TestCase):
    def test_counts_only_human_interventions(self):
        edit = {"type": "tool_use", "id": "t1", "name": "Edit", "input": {}}
        lines = [
            user("u1", "00", "arreglá el login"),
            assistant("a1", "01", [edit]),
            user("u2", "02", [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]),
            user("u3", "03", "[T3 Code: the agent in T3 thread \"x\" sent this message, not the user.] hola"),
            user("u4", "04", "<task-notification>done</task-notification>", origin={"kind": "task-notification"}),
            user("u5", "05", "[Request interrupted by user for tool use]"),
            user("u6", "06", "no, eso rompe el logout"),
            assistant("a2", "07", [{"type": "text", "text": "¿Lo mergeo?"}]),
            user("u7", "08", "dale"),
        ]
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "p"))
            with open(os.path.join(root, "p", "s.jsonl"), "w") as f:
                f.write("\n".join(lines) + "\n")
            [ep] = [aiwq.finish(e) for e in aiwq.scan(root, PRICES)]
        self.assertEqual(ep["interventions_by_type"], {"interrupcion": 1, "correccion": 1, "seguí": 1})
        self.assertEqual(ep["interventions_without_ack"], 2)
        self.assertEqual(ep["mid_action_cuts"], 1)


class SplitTest(unittest.TestCase):
    def test_split_keeps_cost_and_cuts_on_new_task(self):
        u = {"input_tokens": 1_000_000, "output_tokens": 0}
        lines = [
            user("u1", "00", "arreglá el login"),
            line("a", "r1", "s", u).replace('"timestamp": "2026-12-01T10:00:00Z"', '"timestamp": "2026-12-01T10:01:00Z"'),
            user("u2", "02", "ahora armemos el dashboard de métricas"),
            line("b", "r2", "s", u).replace('"timestamp": "2026-12-01T10:00:00Z"', '"timestamp": "2026-12-01T10:03:00Z"'),
            user("u3", "04", "dale"),
        ]
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "p"))
            with open(os.path.join(root, "p", "s.jsonl"), "w") as f:
                f.write("\n".join(lines) + "\n")
            [s] = aiwq.scan(root, PRICES)
        asked = []
        decider = lambda task, msgs, agent, text: asked.append(text) or "dashboard" in text
        eps = [aiwq.finish(e) for e in aiwq.split_episodes(s, decider)]
        self.assertEqual(asked, ["ahora armemos el dashboard de métricas"])
        self.assertEqual([e["session_id"] for e in eps], ["s#1", "s#2"])
        self.assertEqual([e["cost_usd"] for e in eps], [1.0, 1.0])
        self.assertEqual({e["parent_session"] for e in eps}, {"s"})


class QualityTest(unittest.TestCase):
    def test_cognitive_matches_sonar_rules(self):
        code = "function f(a){\n  if (a) {\n    for (x of y) {\n      if (z && w) {}\n    }\n  }\n  const o = { a: { b: c ? 1 : d?.e ?? 2 } }\n}\n"
        self.assertEqual(aiwq.cognitive(code, "ts"), 8)

    def test_minified_bundles_are_skipped(self):
        self.assertTrue(aiwq.is_generated("public/app.js", "var a=1;" * 200))
        self.assertFalse(aiwq.is_generated("src/app.ts", "const a = 1\n"))


if __name__ == "__main__":
    unittest.main()
