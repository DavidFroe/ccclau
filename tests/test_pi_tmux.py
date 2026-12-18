#!/usr/bin/env python3
"""pi-Presets als ansprechbare tmux-Sitzung (spawn.starten mit A2A): Start in tmux (eigener Socket), Anmeldung des
pi-MCP, Auftrag als A2A-Aufgabe, Anstoß per send-keys, Namenskollision, Rückfall auf den Einzellauf.
pi ist eine Attrappe, tmux läuft nur auf einem eigenen Socket. Aufruf: python3 tests/test_pi_tmux.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="pitmux-")
SOCK = "pitmux%d" % os.getpid()
FAKE = os.path.join(TMP, "fakepi")
open(FAKE, "w").write('''#!/usr/bin/env python3
import json, os, subprocess, sys
open(os.environ["FAKEPI_ARGS"], "w").write(json.dumps(sys.argv[1:]))
cfg = json.load(open(os.path.join(os.environ["PI_CODING_AGENT_DIR"], "mcp.json")))["mcpServers"]["a2a"]
env = dict(os.environ); env.update(cfg["env"])
p = subprocess.Popen([cfg["command"]] + cfg["args"], env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\\n"); p.stdin.flush()
for z in sys.stdin:
    open(os.environ["FAKEPI_TYPED"], "a").write(z)
''')
os.chmod(FAKE, 0o755)
AGENT = os.path.join(TMP, "piagent")
os.makedirs(AGENT)
open(os.path.join(AGENT, "models.json"), "w").write("{}")
os.environ.update(CLAU_PI_BIN=FAKE, PI_CODING_AGENT_DIR=AGENT, CLAU_A2A_AKTIV="1", CLAU_A2A_DIR=os.path.join(TMP, "a2a"),
                  CLAU_TMUX_SOCKET_NAME=SOCK, XDG_CACHE_HOME=os.path.join(TMP, "cache"), FAKEPI_ARGS=os.path.join(TMP, "args.json"),
                  FAKEPI_TYPED=os.path.join(TMP, "typed.txt"), CLAU_PI_TMUX_WARTEN="30", CLAU_A2A_NAME="meister")
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)      # nie in das echte Terminal tippen (dorthin würde der Anstoß an „meister“ gehen)
sys.path.insert(0, REPO)
sys.modules["atomic_setup"] = types.SimpleNamespace(AGENT_DIR="", sync=lambda: None, model_arg=lambda m: "fake/m")
import a2a_store as st  # noqa: E402

QUELLE = open(os.path.join(REPO, "clau_spawn_mcp.py"), encoding="utf-8").read().split("for line in sys.stdin:")[0]
NS = {"__file__": os.path.join(REPO, "clau_spawn_mcp.py"), "__name__": "spawn_test"}
exec(compile(QUELLE, "clau_spawn_mcp.py", "exec"), NS)


def tmux(*a):
    return subprocess.run(["tmux", "-L", SOCK] + list(a), capture_output=True, text=True)


def warte(f, s=10):
    ende = time.time() + s
    while time.time() < ende:
        r = f()
        if r:
            return r
        time.sleep(0.2)
    return None


class T(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        tmux("kill-server")
        shutil.rmtree(TMP, ignore_errors=True)

    def start(self, name="helfer", **extra):
        a = {"name": name, "auftrag": "Rechne 2+2", "ordner": TMP}
        a.update(extra)
        return NS["_pi_starten"]("pi-x", {"modell": "owl:141", "harness": "pi"}, a)

    def test_ablauf(self):
        txt, bad = self.start()
        self.assertFalse(bad, txt)
        self.assertIn("läuft in tmux", txt)
        self.assertIn("a2a_aufgabe", txt)
        # Sitzung in tmux, mit Anzeigename für --spawn-list / --spawn-stop
        namen = tmux("list-sessions", "-F", "#{session_name}").stdout.split()
        tn = [n for n in namen if n.startswith("clau-")][0]
        self.assertEqual(open(os.path.join(TMP, "cache", "clau", "tmux", tn + ".name")).read().strip(), "helfer")
        # pi wurde mit eingebautem MCP und ohne Sitzungsdatei gestartet
        args = json.load(open(os.environ["FAKEPI_ARGS"]))
        for w in ("-ne", "builtin:mcp", "--no-session", "--model", "fake/m", "--tools"):
            self.assertIn(w, args)
        self.assertEqual(args[args.index("--tools") + 1], "read,bash,edit,write,grep,find,ls")
        # eigenes mcp.json mit dem A2A-Server unter dem Namen des Agenten, Rechte privat
        mj = os.path.join(TMP, "cache", "clau", "pi-agenten", tn, "agent", "mcp.json")
        cfg = json.load(open(mj))["mcpServers"]["a2a"]
        self.assertEqual(cfg["env"]["CLAU_A2A_NAME"], "helfer")
        self.assertEqual(oct(os.stat(mj).st_mode & 0o777), "0o600")
        self.assertTrue(os.path.islink(os.path.join(os.path.dirname(mj), "models.json")))
        # Auftrag liegt als A2A-Aufgabe vom Master beim Agenten, der Anstoß wurde in die Sitzung getippt
        t = st.aufgaben("helfer", "empfangen")[-1]
        self.assertEqual(t["metadata"]["von"], "meister")
        self.assertEqual(t["history"][0]["parts"][0]["text"], "Rechne 2+2")
        getippt = warte(lambda: os.path.exists(os.environ["FAKEPI_TYPED"]) and open(os.environ["FAKEPI_TYPED"]).read())
        self.assertIn("Neue A2A-Aufgabe", getippt or "")
        self.assertNotIn("Rechne", getippt)                       # nie Fremdtext in send-keys
        # Ergebnis über A2A
        st.posteingang("helfer")
        st.antworten("helfer", t["id"], "4")
        self.assertEqual(st.aufgabe(t["id"], "meister")["status"]["state"], st.FERTIG)

    def test_name_belegt_bekommt_suffix(self):
        os.environ["FAKEPI_ARGS"] = os.path.join(TMP, "args2.json")
        a, _ = self.start("doppelt")
        b, bad = self.start("doppelt")
        self.assertFalse(bad, b)
        self.assertIn("doppelt-", b)

    def test_sparsam_im_pi_agenten(self):
        """Preset sparsam=ja: pi bekommt den sparsam-MCP (lese/suche/test_kurz) und die Stufenmeldung im Systemprompt; nein: nichts davon."""
        txt, bad = NS["_pi_starten"]("pi-x", {"modell": "owl:141", "harness": "pi", "sparsam": "ja"},
                                     {"name": "spar", "auftrag": "x", "ordner": TMP})
        self.assertFalse(bad, txt)
        tn = [n for n in tmux("list-sessions", "-F", "#{session_name}").stdout.split()
              if open(os.path.join(TMP, "cache", "clau", "tmux", n + ".name")).read().strip() == "spar"][0]
        cfg = json.load(open(os.path.join(TMP, "cache", "clau", "pi-agenten", tn, "agent", "mcp.json")))["mcpServers"]
        self.assertEqual(cfg["sparsam"]["env"]["CLAU_SPARSAM"], "1")
        self.assertTrue(cfg["sparsam"]["args"][0].endswith("sparsam_mcp.py"))
        skript = open(os.path.join(TMP, "cache", "clau", "tmux", tn + ".sh")).read()          # Startzeile mit dem Systemprompt
        self.assertIn("STUFE X FERTIG", skript)
        txt, bad = NS["_pi_starten"]("pi-x", {"modell": "owl:141", "harness": "pi", "sparsam": "nein"},
                                     {"name": "kein", "auftrag": "x", "ordner": TMP})
        tn2 = [n for n in tmux("list-sessions", "-F", "#{session_name}").stdout.split()
               if open(os.path.join(TMP, "cache", "clau", "tmux", n + ".name")).read().strip() == "kein"][0]
        cfg2 = json.load(open(os.path.join(TMP, "cache", "clau", "pi-agenten", tn2, "agent", "mcp.json")))["mcpServers"]
        self.assertNotIn("sparsam", cfg2)
        self.assertNotIn("STUFE X FERTIG", open(os.path.join(TMP, "cache", "clau", "tmux", tn2 + ".sh")).read())

    def test_quiteque_suffix_fuer_pi(self):
        """kompakt/forge: eigener models.json-Eintrag 141:forge:cc im Agentenordner, --model zeigt darauf; das gemeinsame bleibt unberührt."""
        am = sys.modules["atomic_setup"]
        gemeinsam = os.path.join(AGENT, "models.json")
        alt = open(gemeinsam).read()
        json.dump({"providers": {"owl": {"baseUrl": "http://x/v1", "models": [{"id": "141", "name": "Test"}]}}}, open(gemeinsam, "w"))
        am.model_arg = lambda m: "owl/141"
        try:
            txt, bad = NS["_pi_starten"]("pi-x", {"modell": "owl:141", "harness": "pi", "kompakt": "ja", "forge": "ja"},
                                         {"name": "qqs", "auftrag": "x", "ordner": TMP})
            self.assertFalse(bad, txt)
            tn = [n for n in tmux("list-sessions", "-F", "#{session_name}").stdout.split()
                  if open(os.path.join(TMP, "cache", "clau", "tmux", n + ".name")).read().strip() == "qqs"][0]
            adir = os.path.join(TMP, "cache", "clau", "pi-agenten", tn, "agent")
            ids = [m["id"] for m in json.load(open(os.path.join(adir, "models.json")))["providers"]["owl"]["models"]]
            self.assertEqual(ids, ["141", "141:forge:cc"])
            self.assertFalse(os.path.islink(os.path.join(adir, "models.json")))
            self.assertIn("owl/141:forge:cc", open(os.path.join(TMP, "cache", "clau", "tmux", tn + ".sh")).read())
            self.assertEqual([m["id"] for m in json.load(open(gemeinsam))["providers"]["owl"]["models"]], ["141"])
            # ohne Schalter: Symlink wie bisher, Modell unverändert
            txt, bad = NS["_pi_starten"]("pi-x", {"modell": "owl:141", "harness": "pi"}, {"name": "qqn", "auftrag": "x", "ordner": TMP})
            tn2 = [n for n in tmux("list-sessions", "-F", "#{session_name}").stdout.split()
                   if open(os.path.join(TMP, "cache", "clau", "tmux", n + ".name")).read().strip() == "qqn"][0]
            self.assertTrue(os.path.islink(os.path.join(TMP, "cache", "clau", "pi-agenten", tn2, "agent", "models.json")))
            self.assertNotIn(":cc", open(os.path.join(TMP, "cache", "clau", "tmux", tn2 + ".sh")).read())
        finally:
            am.model_arg = lambda m: "fake/m"
            open(gemeinsam, "w").write(alt)

    def test_rueckfall_ohne_a2a(self):
        os.environ["CLAU_A2A_AKTIV"] = "0"
        try:
            self.assertFalse(NS["_a2a_aktiv"]())
        finally:
            os.environ["CLAU_A2A_AKTIV"] = "1"
        self.assertTrue(NS["_a2a_aktiv"]())
        os.environ["CLAU_PI_TMUX"] = "0"
        try:
            self.assertFalse(NS["_a2a_aktiv"]())
        finally:
            del os.environ["CLAU_PI_TMUX"]

    def test_pi_meldet_sich_nicht(self):
        os.environ["CLAU_PI_BIN"] = "/bin/true"                  # startet, beendet sich sofort, meldet sich nie
        os.environ["CLAU_PI_TMUX_WARTEN"] = "2"
        try:
            txt, bad = self.start("stumm")
        finally:
            os.environ["CLAU_PI_BIN"] = FAKE
            os.environ["CLAU_PI_TMUX_WARTEN"] = "30"
        self.assertTrue(bad)
        self.assertIn("NICHT zugestellt", txt)
        self.assertEqual(st.aufgaben("stumm", "empfangen") if st.agent("stumm") else [], [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
