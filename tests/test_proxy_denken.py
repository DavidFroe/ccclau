#!/usr/bin/env python3
"""owl_proxy: Denk-Tokens als usage.output_tokens_details.thinking_tokens; Antwortkopf-Protokoll. Aufruf: python3 tests/test_proxy_denken.py"""
import json, os, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
os.environ.setdefault("OWL_PROXY_PORT", "0")
try:
    import owl_proxy as op
except Exception:      # requests fehlt o. ä.
    op = None


@unittest.skipIf(op is None, "owl_proxy nicht ladbar")
class T(unittest.TestCase):
    def antwort(self, usage):
        return {"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}], "usage": usage}

    def test_thinking_tokens_durchgereicht(self):
        a = op.oai_resp_to_ant(self.antwort({"prompt_tokens": 5, "completion_tokens": 9, "reasoning_tokens": 4}), "m")
        self.assertEqual(a["usage"]["output_tokens_details"], {"thinking_tokens": 4})
        b = op.oai_resp_to_ant(self.antwort({"prompt_tokens": 5, "completion_tokens": 9, "completion_tokens_details": {"reasoning_tokens": 3}}), "m")
        self.assertEqual(b["usage"]["output_tokens_details"]["thinking_tokens"], 3)

    def test_estimated_flag_wird_mitgegeben(self):
        a = op.oai_resp_to_ant(self.antwort({"prompt_tokens": 5, "completion_tokens": 9,
                                             "completion_tokens_details": {"reasoning_tokens": 6, "reasoning_tokens_estimated": True}}), "m")
        self.assertEqual(a["usage"]["output_tokens_details"], {"thinking_tokens": 6, "thinking_tokens_estimated": True})
        b = op.oai_resp_to_ant(self.antwort({"prompt_tokens": 5, "completion_tokens": 9, "completion_tokens_details": {"reasoning_tokens": 6}}), "m")
        self.assertNotIn("thinking_tokens_estimated", b["usage"]["output_tokens_details"])

    def test_ohne_meldung_kein_feld(self):
        a = op.oai_resp_to_ant(self.antwort({"prompt_tokens": 5, "completion_tokens": 9}), "m")
        self.assertNotIn("output_tokens_details", a["usage"])

    def test_served_protokoll(self):
        class R:
            headers = {"X-Served-Model": "141", "X-Engine-Key": "e1"}
        with tempfile.TemporaryDirectory() as d:
            op.SERVED_FILE = os.path.join(d, "s.jsonl")
            op._served_notieren("141", R())
            z = json.loads(open(op.SERVED_FILE).read())
            self.assertEqual((z["angefordert"], z["bedient"], z["engine"], z["triage"]), ("141", "141", "e1", None))
            op.SERVED_FILE = ""
            op._served_notieren("141", R())          # ohne Datei: still nichts


if __name__ == "__main__":
    unittest.main()
