#!/usr/bin/env python3
"""Overlord: Läufe OHNE tmux lesen (verlauf) und beenden (beenden) – nur PIDs aus dem Panel.
Attrappe: kopierte 'sleep' unter dem Namen 'claude' + Sitzungsdatei in einem Wegwerf-CLAUDE_CONFIG_DIR."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVPY = os.path.join(REPO, "plugins", "overlord", "overlord.py")


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-ot.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.cfg = os.path.join(self.t, "cfg")
        os.makedirs(os.path.join(self.cfg, "sessions"))
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg, HOME=self.t, OVERLORD_CONFIG=os.path.join(self.t, "o.json"))
        self.procs = []
        self.addCleanup(self._weg)
        self.cwd = os.path.join(self.t, "proj")
        os.makedirs(self.cwd)

    def _weg(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()

    def lauf(self, ignoriere_term=False):
        exe = os.path.join(self.t, "claude")
        if not os.path.exists(exe):
            shutil.copy(shutil.which("sleep"), exe)
        if ignoriere_term:
            p = subprocess.Popen(["bash", "-c", "trap '' TERM; exec -a claude %s 300" % exe])
        else:
            p = subprocess.Popen([exe, "300"])
        self.procs.append(p)
        time.sleep(0.3)
        sid = "0123abcd-0000-4000-8000-%012d" % p.pid
        json.dump({"pid": p.pid, "sessionId": sid, "cwd": self.cwd, "startedAt": int(time.time() * 1000) - 5000,
                   "status": "idle", "name": "testlauf"}, open(os.path.join(self.cfg, "sessions", f"{p.pid}.json"), "w"))
        enc = "".join(c if c.isalnum() else "-" for c in self.cwd)
        os.makedirs(os.path.join(self.cfg, "projects", enc), exist_ok=True)
        with open(os.path.join(self.cfg, "projects", enc, sid + ".jsonl"), "w") as f:
            f.write(json.dumps({"type": "summary"}) + "\n")
            f.write(json.dumps({"type": "user", "message": {"content": "Hallo Welt"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Antwort " + "x" * 400},
                                                                           {"type": "tool_use", "name": "Bash"}]}}) + "\n")
        return p

    def agent(self, befehl, **args):
        r = subprocess.run([sys.executable, OVPY, "agent", befehl, json.dumps(args)], capture_output=True, text=True, env=self.env, timeout=60)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_panel_zeigt_lauf(self):
        p = self.lauf()
        d = self.agent("panel")
        self.assertIn(p.pid, [z[0] for z in d["ohne_tmux"]])

    def test_verlauf(self):
        p = self.lauf()
        d = self.agent("verlauf", pid=p.pid, zeilen=5)
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["nachrichten"][0], "user: Hallo Welt")
        self.assertTrue(d["nachrichten"][1].startswith("assistant: Antwort"))
        self.assertLessEqual(len(d["nachrichten"][1]), 320)

    def test_verlauf_fremde_pid_abgelehnt(self):
        for pid in (1, os.getpid(), 999999, "abc", None):
            self.assertFalse(self.agent("verlauf", pid=pid)["ok"], pid)

    def test_beenden(self):
        p = self.lauf()
        d = self.agent("beenden", pid=p.pid)
        self.assertTrue(d["ok"], d)
        self.assertEqual(d["zustand"], "beendet")
        p.wait(timeout=5)

    def test_beenden_fremde_pid_wird_nicht_angefasst(self):
        fremd = subprocess.Popen(["sleep", "300"])
        self.procs.append(fremd)
        for pid in (fremd.pid, 1, os.getpid(), 0, -1):
            d = self.agent("beenden", pid=pid)
            self.assertFalse(d["ok"], pid)
        self.assertIsNone(fremd.poll())

    def test_beenden_ohne_pid(self):
        self.assertFalse(self.agent("beenden")["ok"])
        self.assertFalse(self.agent("beenden", pid="12; id")["ok"])

    def test_hart_nur_auf_wunsch(self):
        p = self.lauf(ignoriere_term=True)
        d = self.agent("beenden", pid=p.pid)
        self.assertFalse(d["ok"], d)
        self.assertEqual(d["zustand"], "läuft noch")
        self.assertIsNone(p.poll())
        d = self.agent("beenden", pid=p.pid, hart=True)
        self.assertTrue(d["ok"], d)
        p.wait(timeout=5)

    def test_verlaeufe_listet_und_kuerzt_ehrlich(self):
        self.lauf()
        proj = os.path.join(self.cfg, "projects", "-x-y")
        os.makedirs(proj)
        for i in range(5):
            open(os.path.join(proj, "aaaa%04d-0000.jsonl" % i), "w").write("{}\n")
        d = self.agent("verlaeufe", anzahl=3)
        self.assertTrue(d["ok"])
        self.assertEqual((d["gesamt"], d["gezeigt"], d["weggelassen"]), (6, 3, 3))
        self.assertEqual(d["projekte"]["-x-y"], 5)
        d = self.agent("verlaeufe")
        self.assertEqual(d["weggelassen"], 0)

    def test_verlaeufe_ohne_ordner(self):
        d = self.agent("verlaeufe")
        self.assertTrue(d["ok"])
        self.assertEqual(d["gesamt"], 0)

    def test_presets_ohne_prompt_text(self):
        os.makedirs(os.path.join(self.t, ".config", "clau"))
        json.dump({"subagent": {"presets": [{"name": "cc-x", "harness": "claude", "modell": "sonnet", "effort": "low",
                                             "info": "i", "prompt": "GEHEIMER PROMPT"}]}},
                  open(os.path.join(self.t, ".config", "clau", "rollen.json"), "w"))
        env = dict(self.env, XDG_CONFIG_HOME=os.path.join(self.t, ".config"))
        r = subprocess.run([sys.executable, OVPY, "agent", "presets", "{}"], capture_output=True, text=True, env=env)
        d = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(d["presets"][0]["name"], "cc-x")
        self.assertNotIn("GEHEIMER", r.stdout)

    def test_spawn_preset_pruefungen(self):
        self.assertFalse(self.agent("spawn", auftrag="x", preset="gibtsnicht")["ok"])
        self.assertFalse(self.agent("spawn", auftrag="x", preset="a b;c")["ok"])

    def test_endpunkte_ohne_schluessel(self):
        d = self.agent("endpunkte")
        self.assertTrue(d["ok"], d)
        self.assertTrue(any(e["id"] == "qq" for e in d["endpunkte"]))
        self.assertNotRegex(json.dumps(d), r"sk-[A-Za-z0-9]{10}")

    def test_mcp_werkzeuge_und_hinweis(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, "plugins", "overlord", "overlord_mcp.py")],
                           input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n",
                           capture_output=True, text=True, env=self.env, timeout=30)
        namen = {t["name"] for t in json.loads(r.stdout.splitlines()[0])["result"]["tools"]}
        self.assertTrue({"verlauf", "beenden_pid", "panel", "verlaeufe", "presets", "endpunkte"} <= namen)
        h = subprocess.run([sys.executable, OVPY, "hint"], capture_output=True, text=True, env=self.env).stdout
        self.assertIn("beenden_pid", h)
        self.assertIn("verlauf", h)
        for muss in ("MASTER eines Agenten-Frameworks", "ZUERST die Overlord-Werkzeuge", "vorher ankündigen", "preset"):
            self.assertIn(muss, h, muss)


if __name__ == "__main__":
    unittest.main(verbosity=2)
