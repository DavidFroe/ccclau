#!/usr/bin/env python3
"""sparsam_hook.py: PreToolUse-Ablehnung, PostToolUse-Stempel und Kontextwarnung mit Beispiel-JSON der Hook-Eingabe.
Aufruf: python3 tests/test_sparsam_hook.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "sparsam_hook.py")


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="sphook.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = dict(os.environ, XDG_CACHE_HOME=self.t + "/cache", XDG_CONFIG_HOME=self.t + "/cfg", HOME=self.t)
        self.env.pop("CLAU_SPARSAM_FENSTER", None)
        self.breit = self.t + "/breit.txt"            # wenige, sehr lange Zeilen (klein, aber breit)
        with open(self.breit, "w") as f:
            f.write("kopf\n" + "z" * 3500 + "\nende\n")
        self.gross = self.t + "/gross.txt"            # > 200 KB mit kurzen Zeilen
        with open(self.gross, "w") as f:
            f.write("abc\n" * 80000)
        self.klein = self.t + "/klein.txt"
        with open(self.klein, "w") as f:
            f.write("a\nb\n")

    def hook(self, art, eingabe, env=None):
        r = subprocess.run([sys.executable, HOOK, art], input=json.dumps(eingabe), env=env or self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def pre(self, tool, **ti):
        return self.hook("pre", {"hook_event_name": "PreToolUse", "session_id": "s1", "cwd": self.t, "tool_name": tool, "tool_input": ti})

    def abgelehnt(self, antwort):
        self.assertIsNotNone(antwort)
        h = antwort["hookSpecificOutput"]
        self.assertEqual(h["permissionDecision"], "deny")
        self.assertIn("lese(datei, von, bis)", h["permissionDecisionReason"])

    # ── Stufe 2 ──
    def test_read_ohne_limit_breit_und_gross_abgelehnt(self):
        self.abgelehnt(self.pre("Read", file_path=self.breit))
        self.abgelehnt(self.pre("Read", file_path=self.gross))

    def test_read_mit_limit_oder_kleine_datei_erlaubt(self):
        self.assertIsNone(self.pre("Read", file_path=self.breit, limit=50))
        self.assertIsNone(self.pre("Read", file_path=self.klein))
        self.assertIsNone(self.pre("Read", file_path=self.t + "/gibtsnicht"))

    def test_bash_lesebefehle(self):
        for cmd in ("cat " + self.breit, "sed -n '1,5p' " + self.breit, "grep -n z " + self.breit, "head -n 3 " + self.gross,
                    "tail -20 breit.txt", "cat " + self.gross + " | grep abc"):
            self.abgelehnt(self.pre("Bash", command=cmd))

    def test_bash_mit_kuerzung_oder_harmlos_erlaubt(self):
        for cmd in ("sed -n '1,5p' %s | cut -c1-200" % self.breit, "cat %s | wc -l" % self.breit, "head -c 500 " + self.breit,
                    "grep -c z " + self.breit, "grep -l z " + self.breit, "cat " + self.klein, "ls -l " + self.breit,
                    "python3 -c 'print(1)'", "echo hallo"):
            self.assertIsNone(self.pre("Bash", command=cmd), cmd)

    def test_schwellen_konfigurierbar(self):
        os.makedirs(self.t + "/cfg/clau")
        json.dump({"zeile_max": 5000, "datei_kb": 1000}, open(self.t + "/cfg/clau/sparsam.json", "w"))
        self.assertIsNone(self.pre("Read", file_path=self.breit))
        self.assertIsNone(self.pre("Read", file_path=self.gross))

    def test_kaputte_eingabe_beendet_nie(self):
        r = subprocess.run([sys.executable, HOOK, "pre"], input="{kein json", env=self.env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        r = subprocess.run([sys.executable, HOOK, "post"], input="", env=self.env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    # ── Stufe 3 ──
    def test_post_schreibt_stempel(self):
        self.assertIsNone(self.hook("post", {"session_id": "abc-123", "tool_name": "Bash"}))
        p = self.t + "/cache/clau/sparsam/abc-123.json"
        d = json.load(open(p))
        self.assertGreater(d["t"], 1_700_000_000)
        self.assertEqual(oct(os.stat(p).st_mode & 0o777), "0o600")

    # ── Stufe 4 ──
    def verlauf(self, tokens):
        p = self.t + "/v.jsonl"
        with open(p, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": tokens - 1000, "cache_read_input_tokens": 900,
                                                                            "cache_creation_input_tokens": 100, "output_tokens": 5}}}) + "\n")
        return p

    def test_kontextwarnung_einmalig_bei_60_und_80(self):
        env = dict(self.env, CLAU_SPARSAM_FENSTER="100000")
        e = lambda tok: {"session_id": "k1", "transcript_path": self.verlauf(tok), "tool_name": "Bash"}   # noqa: E731
        self.assertIsNone(self.hook("post", e(50000), env))                     # 50 %: nichts
        a = self.hook("post", e(62000), env)                                    # 62 %
        self.assertIn("Kontext 60 %", a["hookSpecificOutput"]["additionalContext"])
        self.assertIn("a2a_antworten", a["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(a["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertIsNone(self.hook("post", e(65000), env))                     # nicht noch einmal
        a = self.hook("post", e(83000), env)
        self.assertIn("Kontext 80 %", a["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.hook("post", e(90000), env))
        self.assertEqual(json.load(open(self.t + "/cache/clau/sparsam/k1.json"))["gewarnt"], [60, 80])

    def test_sprung_ueber_60_direkt_auf_85_meldet_nur_80(self):
        env = dict(self.env, CLAU_SPARSAM_FENSTER="100000")
        a = self.hook("post", {"session_id": "k2", "transcript_path": self.verlauf(85000), "tool_name": "Read"}, env)
        self.assertIn("Kontext 80 %", a["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.hook("post", {"session_id": "k2", "transcript_path": self.verlauf(86000)}, env))

    def test_settings_datei(self):
        r = subprocess.run([sys.executable, HOOK, "settings"], env=self.env, capture_output=True, text=True)
        d = json.load(open(r.stdout.strip()))
        self.assertIn("sparsam_hook.py", d["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertEqual(d["hooks"]["PreToolUse"][0]["matcher"], "Read|Bash")
        self.assertTrue(d["hooks"]["PostToolUse"][0]["hooks"][0]["command"].endswith(" post"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
