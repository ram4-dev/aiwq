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


if __name__ == "__main__":
    unittest.main()
