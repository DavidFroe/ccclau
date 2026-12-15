#!/usr/bin/env python3
"""Overlord: Sitzungen der Rechner im Menü (wie m dort) + Anhängen/Übernehmen. Eigener tmux-Socket (TMUX_TMPDIR), nie der Standard."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OV = os.path.join(REPO, "plugins", "overlord")
OVPY = os.path.join(OV, "overlord.py")
sys.path.insert(0, OV)


@unittest.skipUnless(shutil.which("tmux"), "tmux fehlt")
class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-sa.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.cfg = os.path.join(self.t, "cfg")
        os.makedirs(os.path.join(self.cfg, "sessions"))
        self.proj = os.path.join(self.t, "proj")
        os.makedirs(self.proj)
        self.sock = os.path.join(self.t, "tm")
        os.makedirs(self.sock)
        self.sid_a = "aaaaaaaa-0000-4000-8000-000000000001"
        self.sid_b = "bbbbbbbb-0000-4000-8000-000000000002"
        self.sid_c = "cccccccc-0000-4000-8000-000000000003"
        zeilen = [dict(sid=s, cwd=self.proj, epoch=e, mtime="15.12.2026 1%d:00" % e, name=n, model="sonnet", harness=h, tokens=5, preview="x")
                  for s, e, n, h in ((self.sid_a, 3, "tmuxlauf", "claude"), (self.sid_b, 2, "gespeichert", "claude"),
                                     (self.sid_c, 1, "fremd", "pi"))]
        self.fake = os.path.join(self.t, "clau-fake")
        with open(self.fake, "w") as f:
            f.write("#!/bin/bash\n[ \"$1\" = \"--sessions-json\" ] && { cat %s/sessions.jsonl; exit 0; }\n"
                    "echo \"resume $*\" > %s/resume.log; exec sleep 300\n" % (self.t, self.t))
        os.chmod(self.fake, 0o755)
        with open(os.path.join(self.t, "sessions.jsonl"), "w") as f:
            for z in zeilen:
                f.write(json.dumps(z) + "\n")
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg, HOME=self.t, CLAU_BIN=self.fake, TMUX_TMPDIR=self.sock,
                        OVERLORD_CONFIG=os.path.join(self.t, "o.json"))
        self.env.pop("TMUX", None)
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))
        subprocess.run(["tmux", "new-session", "-d", "-s", "clau-" + self.sid_a[:8], "-c", self.proj, "sleep 300"], env=self.env, check=True)

    def agent(self, befehl, **a):
        r = subprocess.run([sys.executable, OVPY, "agent", befehl, json.dumps(a)], capture_output=True, text=True, env=self.env, timeout=60)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_liste_zeigt_zustand(self):
        d = self.agent("sitzungsliste")
        self.assertTrue(d["ok"], d)
        z = {x["sid"]: x for x in d["sitzungen"]}
        self.assertEqual(z[self.sid_a]["zustand"], "tmux")
        self.assertEqual(z[self.sid_a]["tmux"], "clau-aaaaaaaa")
        self.assertEqual(z[self.sid_b]["zustand"], "gespeichert")
        self.assertEqual((d["gesamt"], d["weggelassen"]), (3, 0))
        d = self.agent("sitzungsliste", anzahl=1)
        self.assertEqual((d["gezeigt"], d["weggelassen"]), (1, 2))

    def test_uebernehmen_laedt_als_tmux(self):
        d = self.agent("uebernehmen", sid=self.sid_b)
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["tmux"], "clau-bbbbbbbb")
        for _ in range(20):
            if os.path.exists(os.path.join(self.t, "resume.log")):
                break
            subprocess.run(["sleep", "0.2"])
        self.assertIn("--resume " + self.sid_b, open(os.path.join(self.t, "resume.log")).read())
        self.assertEqual(self.agent("sitzungsliste")["sitzungen"][1]["zustand"], "tmux")
        self.assertEqual(self.agent("uebernehmen", sid=self.sid_b)["zustand"], "läuft schon in tmux")

    def test_uebernehmen_lehnt_ab(self):
        self.assertFalse(self.agent("uebernehmen", sid=self.sid_c)["ok"])            # anderes Harness
        self.assertFalse(self.agent("uebernehmen", sid="dddddddd-0000")["ok"])        # unbekannt
        for schlecht in ("x; id", "../../etc", "", "a" * 70):
            self.assertFalse(self.agent("uebernehmen", sid=schlecht)["ok"], schlecht)

    def test_anhaengen_braucht_terminal_und_echte_sitzung(self):
        d = self.agent("anhaengen", sitzung="clau-aaaaaaaa")
        self.assertFalse(d["ok"])
        self.assertIn("Terminal", d["fehler"])
        for schlecht in ("clau-nichtda", "other", "clau-x; id", "=clau-aaaaaaaa", ""):
            self.assertFalse(self.agent("anhaengen", sitzung=schlecht)["ok"], schlecht)

    def test_anhaengen_nicht_ueber_kaskade(self):
        r = subprocess.run([sys.executable, OVPY, "agent", "weiter", json.dumps({"rechner": "x", "befehl": "anhaengen"})],
                           capture_output=True, text=True, env=self.env, timeout=60)
        d = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertFalse(d["ok"])

    def test_menue(self):
        import overlord
        json.dump({"box": {"ssh": "u@h", "clau": "clau", "info": {"os": "Linux"}}}, open(self.env["OVERLORD_CONFIG"], "w"))
        os.environ["OVERLORD_CONFIG"] = self.env["OVERLORD_CONFIG"]
        self.addCleanup(os.environ.pop, "OVERLORD_CONFIG", None)
        overlord.CONFIG = self.env["OVERLORD_CONFIG"] if hasattr(overlord, "CONFIG") else None
        antworten = iter(["1", "2", "j", "", ""])      # Rechner 1 → Sitzung 2 (gespeichert) → laden → zurück
        aus, hing = [], []
        liste = {"ok": True, "gesamt": 2, "gezeigt": 2, "weggelassen": 0, "sitzungen": [
            {"sid": self.sid_a, "zustand": "tmux", "tmux": "clau-aaaaaaaa", "pid": 0, "name": "a", "modell": "m", "ordner": "/p", "geaendert": "t", "vorschau": ""},
            {"sid": self.sid_b, "zustand": "gespeichert", "tmux": "", "pid": 0, "name": "b", "modell": "m", "ordner": "/p", "geaendert": "t", "vorschau": ""}]}
        aufrufe = []

        def fake_run(name, befehl, args=None, timeout=15, _tiefe=0):
            aufrufe.append(befehl)
            return True, liste if befehl == "sitzungsliste" else {"ok": True, "tmux": "clau-bbbbbbbb"}
        alt = overlord.run_remote
        overlord.run_remote = fake_run
        self.addCleanup(setattr, overlord, "run_remote", alt)
        overlord.cmd_sitzungen(frage=lambda p: next(antworten), ausgabe=aus.append, anhaengen=lambda n, s: hing.append((n, s)))
        self.assertEqual(hing, [("box", "clau-bbbbbbbb")])
        self.assertIn("uebernehmen", aufrufe)
        self.assertTrue(any("loslösen" in z for z in aus))


class Keys(unittest.TestCase):
    def test_authline_erlaubt_pty(self):
        r = subprocess.run([sys.executable, OVPY, "authline", "--clau", "/x/clau"], capture_output=True, text=True)
        self.assertIn('restrict,pty', r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
