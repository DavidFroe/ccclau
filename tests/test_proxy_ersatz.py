#!/usr/bin/env python3
"""owl_proxy: owl-Felder tor_modell / erwartet / ersatz kommen an, werden nur gelesen (Warnung bei ersatz=true, nie "alles ok" ohne Beleg)."""
import json, os, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
os.environ.setdefault("OWL_PROXY_PORT", "0")
try:
    import owl_proxy as op
except Exception:
    op = None


@unittest.skipIf(op is None, "owl_proxy nicht ladbar")
class T(unittest.TestCase):
    def setUp(self):
        self.f = tempfile.mktemp()
        self.alt = op.SERVED_FILE
        op.SERVED_FILE = self.f
        self.logs = []
        self.altlog = op.log
        op.log = self.logs.append

    def tearDown(self):
        op.SERVED_FILE, op.log = self.alt, self.altlog
        if os.path.exists(self.f):
            os.remove(self.f)

    def zeilen(self):
        return [json.loads(z) for z in open(self.f)] if os.path.exists(self.f) else []

    def test_ersatz_true_warnt_und_protokolliert(self):
        e = op._ersatz_auswerten({"tor_modell": "qwen4-35b-a3b-200k", "erwartet": "qwen3.8-27b-turbo", "ersatz": True})
        self.assertTrue(e["ersatz"])
        self.assertTrue(any("Ersatzmodell" in l and "qwen4" in l for l in self.logs))
        self.assertEqual(self.zeilen()[0]["tor_modell"], "qwen4-35b-a3b-200k")

    def test_ersatz_false_keine_warnung(self):
        e = op._ersatz_auswerten({"tor_modell": "a", "erwartet": "a", "ersatz": False})
        self.assertIs(e["ersatz"], False)
        self.assertEqual(self.logs, [])

    def test_ohne_ersatzfeld_nichts_behauptet(self):
        self.assertIsNone(op._ersatz_auswerten({"choices": []}))                   # andere Provider
        e = op._ersatz_auswerten({"tor_modell": "pool"})                            # Pool 222: nur tor_modell
        self.assertIsNone(e["ersatz"])
        self.assertEqual(self.logs, [])

    def test_stream_und_ohne_stream(self):
        t = op.StreamTranslator("m", 1, "138")
        t.start()
        t.chunk({"choices": [{"delta": {"content": "x"}}], "tor_modell": "t", "erwartet": "e", "ersatz": True})
        t.chunk({"choices": [{"delta": {"content": "y"}}]})
        self.assertTrue(t.ersatz["ersatz"])
        self.assertEqual(len(self.zeilen()), 1)                                    # nur einmal je Anfrage
        op.oai_resp_to_ant({"choices": [{"message": {"content": "hi"}}], "tor_modell": "t", "erwartet": "e", "ersatz": False}, "m")
        self.assertEqual(len(self.zeilen()), 2)


if __name__ == "__main__":
    unittest.main()
