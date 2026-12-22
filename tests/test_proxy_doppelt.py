#!/usr/bin/env python3
"""usage-Block in zwei Chunks → Zeit- und Stromwerte nur einmal in die Neben-Dateien."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import owl_proxy as p


class T(unittest.TestCase):
    def test_doppelchunk(self):
        d = tempfile.mkdtemp()
        p.TIMINGS_FILE, p.COST_FILE = d + "/t.jsonl", d + "/c.jsonl"
        tr = p.StreamTranslator("m", 10)
        blk = {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 3,
               "timings": {"prefill_ms": 100, "decode_ms": 300}}, "cost": {"power_usd": 0.001}}
        tr.chunk(json.loads(json.dumps(blk)))
        tr.chunk(json.loads(json.dumps(blk)))
        self.assertEqual(len(open(p.TIMINGS_FILE).read().splitlines()), 1)
        self.assertEqual(len(open(p.COST_FILE).read().splitlines()), 1)
        tr2 = p.StreamTranslator("m", 10)                       # neue Anfrage zählt wieder
        tr2.chunk(json.loads(json.dumps(blk)))
        self.assertEqual(len(open(p.TIMINGS_FILE).read().splitlines()), 2)

if __name__ == "__main__":
    unittest.main()
