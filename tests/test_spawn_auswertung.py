#!/usr/bin/env python3
"""spawn_auswertung.py: Dedup nach message.id, Tokens, Werkzeuge, Status, Kosten, bedientes Modell/Triage. Aufruf: python3 tests/test_spawn_auswertung.py"""
import json, os, shutil, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)


def zeile(**k):
    return json.dumps(k)


def protokoll(pfad, ende="end_turn"):
    u1 = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20,
          "output_tokens_details": {"thinking_tokens": 2}}
    u2 = dict(u1, output_tokens=50, output_tokens_details={"thinking_tokens": 30})     # Streaming: spätere Zeile derselben id
    with open(pfad, "w") as f:
        f.write(zeile(type="attachment", timestamp="2026-01-01T10:00:00Z", version="2.1.9",
                      attachment={"type": "skill_listing", "content": "- review: x\n- ship: y"}) + "\n")
        f.write(zeile(type="attachment", attachment={"type": "deferred_tools_delta", "addedNames": ["CronCreate"]}) + "\n")
        f.write(zeile(type="assistant", timestamp="2026-01-01T10:00:05Z", message={"id": "m1", "usage": u1, "content": [
            {"type": "tool_use", "id": "t1", "name": "Write", "input": {"file_path": "/x/a.txt"}}]}) + "\n")
        f.write(zeile(type="assistant", timestamp="2026-01-01T10:00:06Z", message={"id": "m1", "usage": u2, "content": [
            {"type": "tool_use", "id": "t1", "name": "Write", "input": {"file_path": "/x/a.txt"}},
            {"type": "tool_use", "id": "t2", "name": "Bash", "input": {}}]}) + "\n")
        f.write(zeile(type="user", message={"content": [{"type": "tool_result", "tool_use_id": "t2", "is_error": True}]}) + "\n")
        f.write(zeile(type="assistant", timestamp="2026-01-01T10:01:05Z", message={"id": "m2", "stop_reason": ende,
                                                                                   "usage": dict(u1, output_tokens=7, output_tokens_details={"thinking_tokens": 0})}) + "\n")
        f.write(zeile(type="cost-state", totalCostUSD=1.23456) + "\n")


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-sa.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.p = os.path.join(self.t, "s.jsonl")

    def test_dedup_und_summen(self):
        import spawn_auswertung as sa
        protokoll(self.p)
        r = sa.auswerten(self.p, "sonnet", False, live_preis=False)
        self.assertEqual(r["tokens"], {"input": 20, "cache_gelesen": 200, "cache_geschrieben": 40, "reasoning": 30, "output": 57})
        self.assertEqual(r["anfragen"], 2)
        self.assertEqual(r["toolaufrufe"], 2)
        self.assertEqual(r["toolaufrufe_je_tool"], {"Write": 1, "Bash": 1})
        self.assertEqual(r["fehler"], 1)
        self.assertEqual(r["dauer_s"], 65)
        self.assertEqual(r["harness_version"], "2.1.9")
        self.assertEqual(r["skills"], ["review", "ship"])
        self.assertIn("CronCreate", r["tools_verfuegbar"])
        self.assertEqual(r["ergebnisdateien"], ["/x/a.txt"])
        self.assertEqual(r["status"], "fertig")
        self.assertEqual(r["kosten_usd"], 1.2346)
        self.assertIn("cost-state", r["kosten_quelle"])

    def test_bilder_und_geschaetzte_denk_tokens(self):
        import spawn_auswertung as sa
        with open(self.p, "w") as f:
            f.write(zeile(type="assistant", message={"id": "a", "usage": {"output_tokens": 3, "output_tokens_details": {"thinking_tokens": 2, "thinking_tokens_estimated": True}},
                                                     "content": [{"type": "tool_use", "id": "r1", "name": "Read", "input": {"file_path": "/x/bild.PNG"}},
                                                                 {"type": "tool_use", "id": "r2", "name": "Read", "input": {"file_path": "/x/text.md"}}]}) + "\n")
            f.write(zeile(type="user", message={"content": [
                {"type": "tool_result", "tool_use_id": "r1", "content": [{"type": "image", "source": {}}, {"type": "text", "text": "x"}]},
                {"type": "image", "source": {}}]}) + "\n")
        r = sa.auswerten(self.p, "owl:1", False, live_preis=False)
        self.assertEqual(r["bilder"], {"bildbloecke": 2, "bild_reads": 1, "screenshots": 0})
        self.assertTrue(r["reasoning_geschaetzt"])
        self.assertEqual(r["tokens"]["reasoning"], 2)
        self.assertNotIn("hinweis_reasoning", r)

    def test_status_abgebrochen_und_laeuft(self):
        import spawn_auswertung as sa
        protokoll(self.p, ende="tool_use")
        self.assertEqual(sa.auswerten(self.p, "", False, live_preis=False)["status"], "abgebrochen")
        self.assertEqual(sa.auswerten(self.p, "", True, live_preis=False)["status"], "läuft")

    def test_bedient_und_triage_leer_wenn_nicht_gemeldet(self):
        import spawn_auswertung as sa
        r = sa.bedient_auswerten([{"angefordert": "owl:141", "bedient": None, "engine": None, "triage": None}], "owl:141")
        self.assertIsNone(r["triage"]); self.assertIsNone(r["modell_bedient"]); self.assertIsNone(r["engine"])
        self.assertIn("noch nicht", r["hinweis_bedient"])
        r = sa.bedient_auswerten([{"bedient": "141", "engine": "e1", "triage": "0"}] * 2, "owl:141")
        self.assertEqual((r["triage"], r["engine"], r["abweichung"]), ("nein", "e1", False))
        r = sa.bedient_auswerten([{"bedient": "55", "triage": "1"}], "owl:141")
        self.assertEqual((r["triage"], r["abweichung"]), ("ja", True))

    def test_cli_pfad_json(self):
        import subprocess
        protokoll(self.p)
        r = subprocess.run([sys.executable, os.path.join(REPO, "spawn_auswertung.py"), "--pfad", self.p, "--json"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["tokens"]["output"], 57)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(REPO, "spawn_auswertung.py"), "gibtsnicht9"], capture_output=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
