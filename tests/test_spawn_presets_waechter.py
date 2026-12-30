#!/usr/bin/env python3
"""Preset-Felder/Overlord-Befehle (Bestätigung, Live-Prüfung, xhigh), Fortschrittsauftrag bei eingeschränkten Werkzeugen, Schleifenwächter.
Aufruf: python3 tests/test_spawn_presets_waechter.py"""
import json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "plugins", "overlord"))
SRC = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        d = {"data": [{"numerical_id": "129", "name": "A", "owned_by": "x", "status": "OK", "context_window": 90000, "pricing": {"is_free": True}},
                      {"numerical_id": "5", "name": "B", "owned_by": "x", "status": "OFFLINE", "context_window": 90000, "pricing": {"is_free": True}}]}
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


class Presets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-pw.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.alt = {k: os.environ.get(k) for k in ("HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "OWL_BASE_URL")}
        os.environ.update(HOME=self.t, XDG_CACHE_HOME=self.t, XDG_CONFIG_HOME=self.t, OWL_BASE_URL=self.url)
        self.addCleanup(lambda: [os.environ.pop(k) if v is None else os.environ.__setitem__(k, v) for k, v in self.alt.items()])
        for m in ("rollen", "modelle_live", "clau_conf", "overlord"):
            sys.modules.pop(m, None)
        import overlord
        self.o = overlord

    def test_anlegen_prueft_live_und_speichert_sandbox_felder(self):
        r = self.o.agent_preset_anlegen({"name": "lies", "modell": "129", "effort": "xhigh", "werkzeuge": "Read,Glob", "sandbox": "ja",
                                         "sandbox_mem": "1G", "sandbox_cpu": "50%", "sandbox_zeit": "600", "max_turns": "20", "beschreibung": "liest"})
        self.assertTrue(r["ok"], r)
        p = r["preset"]
        self.assertEqual((p["modell"], p["effort"], p["tools"], p["sandbox"], p["sandbox_mem"], p["max_turns"]), ("owl:129", "max", "Read,Glob", "ja", "1G", "20"))
        self.assertTrue(self.o.agent_presets({})["presets"][0]["sandbox"])

    def test_unbekannt_und_ausgefallen_klar_abgelehnt(self):
        r = self.o.agent_preset_anlegen({"name": "x", "modell": "424242"})
        self.assertFalse(r["ok"]); self.assertIn("gibt es nicht", json.dumps(r, ensure_ascii=False))
        r = self.o.agent_preset_anlegen({"name": "y", "modell": "5"})
        self.assertFalse(r["ok"]); self.assertIn("OFFLINE", r["fehler"])
        self.assertTrue(self.o.agent_preset_anlegen({"name": "y", "modell": "5", "erzwingen": True})["ok"])

    def test_effort_fehlertext_nennt_erlaubte_werte(self):
        r = self.o.agent_preset_anlegen({"name": "e", "modell": "129", "effort": "ultra"})
        self.assertFalse(r["ok"])
        for w in ("low", "medium", "high", "max"):
            self.assertIn(w, r["fehler"])

    def test_aendern_loeschen_nur_mit_bestaetigung(self):
        self.o.agent_preset_anlegen({"name": "z", "modell": "129"})
        for f in (self.o.agent_preset_aendern, self.o.agent_preset_loeschen):
            r = f({"name": "z", "effort": "low"})
            self.assertFalse(r["ok"]); self.assertIn("Bestätigung", r["fehler"])
        r = self.o.agent_preset_aendern({"name": "z", "effort": "low", "bestaetigt": True})
        self.assertTrue(r["ok"]); self.assertEqual((r["preset"]["effort"], r["preset"]["modell"]), ("low", "owl:129"))
        self.assertTrue(self.o.agent_preset_loeschen({"name": "z", "bestaetigt": True})["ok"])
        self.assertEqual(self.o.agent_presets({})["presets"], [])
        self.assertIn("preset_loeschen", self.o.ZERSTOEREND)

    def test_befehle_in_der_erlaubten_menge(self):
        for b in ("preset_anlegen", "preset_aendern", "preset_loeschen", "spawn_ergebnis"):
            self.assertIn(b, self.o.AGENT_BEFEHLE); self.assertIn(b, self.o.AGENT_DISPATCH)
        self.assertFalse(self.o.agent_spawn_ergebnis({"sitzung": "gibtsnicht9"})["ok"])

    def test_mcp_werkzeuge_und_bestaetigung(self):
        import overlord_mcp as m
        namen = {t[0]: t for t in m.TOOLS}
        for n in ("preset_anlegen", "preset_aendern", "preset_loeschen", "spawn_ergebnis"):
            self.assertIn(n, namen)
        self.assertIn("bestaetigt", namen["preset_loeschen"][3])
        self.assertTrue({"sandbox", "werkzeuge", "max_turns", "effort", "preset"} <= set(namen["starten"][2]))


class Quelltext(unittest.TestCase):
    def test_fortschrittsauftrag_nur_mit_bash_und_todowrite_und_ohne_sandbox(self):
        i = SRC.index('Fortschritt: Lege zuerst mit TodoWrite')
        kopf = SRC[i - 700:i]
        self.assertIn('"$sandbox" != "1"', kopf)
        self.assertIn('*,Bash,*', kopf); self.assertIn('*,TodoWrite,*', kopf)

    def test_xhigh_alias_und_fehlertext(self):
        self.assertIn('[[ "$effort" != "xhigh" ]] || effort="max"', SRC)
        self.assertIn("erlaubt sind low, medium, high, max", SRC)


class Waechter(unittest.TestCase):
    def test_pausiert_bei_schleife_und_markiert(self):
        import spawn_waechter as w, clau_fortschritt as cf
        t = tempfile.mkdtemp(prefix="clau-sw.")
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        sock = os.path.join(t, "tmux.sock")
        env = {k: v for k, v in os.environ.items() if k != "TMUX"}
        env["TMUX_TMPDIR"] = t
        subprocess.run(["tmux", "new-session", "-d", "-s", "clau-ab12cd34", "cat"], env=env, check=True)
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=env, capture_output=True))
        verlauf = os.path.join(t, "ab12cd34-0000.jsonl")
        with open(verlauf, "w") as f:
            for i in range(20):
                f.write(json.dumps({"type": "assistant", "message": {"id": "m%d" % i, "content": [{"type": "tool_use", "id": "t%d" % i, "name": "Read", "input": {"file_path": "/x"}}]}}) + "\n")
                f.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": "gleich"}]}}) + "\n")
        alt = (cf.finde, w.TMUXDIR, w._tmux)
        os.environ["TMUX_TMPDIR"] = t
        cf.finde = lambda tn: ("x", verlauf)
        w.TMUXDIR = os.path.join(t, "marken")
        def run(*a):
            return subprocess.run(["tmux", *a], capture_output=True, text=True, env=env)
        w._tmux = run
        try:
            self.assertFalse(w.pruefen("clau-ab12cd34", 99, "pausieren"))      # Grenze nicht erreicht
            self.assertTrue(w.pruefen("clau-ab12cd34", 15, "pausieren"))
            m = w.marke_lesen("clau-ab12cd34")
            self.assertGreaterEqual(m["n"], 15); self.assertEqual(m["aktion"], "pausieren")
            self.assertEqual(run("has-session", "-t", "=clau-ab12cd34").returncode, 0)      # pausiert, nicht beendet
            self.assertTrue(w.pruefen("clau-ab12cd34", 15, "beenden"))
            self.assertNotEqual(run("has-session", "-t", "=clau-ab12cd34").returncode, 0)
        finally:
            cf.finde, w.TMUXDIR, w._tmux = alt
            os.environ.pop("TMUX_TMPDIR", None)


class Melden(unittest.TestCase):
    """Wächter meldet dem Master per A2A: je Ereignis einmal, Empfänger-Ermittlung, kein A2A bringt ihn nicht zu Fall."""

    def setUp(self):
        import spawn_waechter as w
        self.w = w
        self.t = tempfile.mkdtemp(prefix="clau-m.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        w.TMUXDIR = self.t
        self.gesendet = []

        class FakeStore:
            bekannt = ("master", "chef")        # hier registrierte Agenten

            def agent(self, name):
                return {"name": name} if name in self.bekannt else None

            def agenten(self):
                return []

            def anmelden(self, name, *a, **k):
                return name

            def senden(self, von, an, text):
                self.gesendet.append((von, an, text))

        self.alt = sys.modules.get("a2a_store")
        store = FakeStore()
        store.gesendet = self.gesendet
        self.store = store
        sys.modules["a2a_store"] = store
        self.addCleanup(lambda: sys.modules.__setitem__("a2a_store", self.alt) if self.alt else sys.modules.pop("a2a_store", None))

    def test_meldet_an_master_und_dedup(self):
        os.environ.pop("CLAU_WAECHTER_AN", None)
        self.assertTrue(self.w.melden("clau-ab12cd34", "stillstand", "Tut nichts mehr"))
        self.assertEqual(len(self.gesendet), 1)
        self.assertEqual(self.gesendet[0][1], "master")
        self.assertIn("stillstand", self.w._gemeldete("clau-ab12cd34"))
        self.assertFalse(self.w.melden("clau-ab12cd34", "stillstand", "Tut nichts mehr"))   # zweimal → nur einmal
        self.assertEqual(len(self.gesendet), 1)
        self.assertTrue(self.w.melden("clau-ab12cd34", "budget", "Budget erschöpft"))        # anderes Ereignis → nochmal

    def test_melden_aus_und_kein_empfaenger(self):
        os.environ["CLAU_WAECHTER_MELDEN"] = "0"
        self.addCleanup(os.environ.pop, "CLAU_WAECHTER_MELDEN", None)
        self.assertFalse(self.w.melden("clau-ab12cd34", "schleife", "x"))
        self.assertEqual(self.gesendet, [])
        del os.environ["CLAU_WAECHTER_MELDEN"]
        # kein „master“ registriert und keine Eltern-Datei → kein Empfänger → nichts gesendet, kein Fehler
        self.store.bekannt = ()
        self.assertFalse(self.w.melden("clau-ff00ff00", "abbruch", "x"))
        self.assertEqual(self.gesendet, [])

    def test_empfaenger_aus_umgebungsvariable(self):
        os.environ["CLAU_WAECHTER_AN"] = "chef"
        self.addCleanup(os.environ.pop, "CLAU_WAECHTER_AN", None)
        self.assertTrue(self.w.melden("clau-ab12cd34", "budget", "x"))
        self.assertEqual(self.gesendet[0][1], "chef")

    def test_hauptpfad_ohne_tmux_meldet_abbruch(self):
        # has-session schlägt fehl (Sitzung weg) → main meldet Abbruch, wenn Status nicht „fertig“
        import spawn_waechter as w
        self.addCleanup(setattr, w, "_tmux", w._tmux)
        w._tmux = lambda *a: subprocess.CompletedProcess(a, 1, "", "")
        alt_s = sys.modules.get("spawn_auswertung")
        fake = type("M", (), {"sitzung": staticmethod(lambda tn: {"status": "abgebrochen"})})
        sys.modules["spawn_auswertung"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("spawn_auswertung", alt_s) if alt_s else sys.modules.pop("spawn_auswertung", None))
        os.environ.pop("CLAU_WAECHTER_AN", None)
        self.assertEqual(w.main(["clau-ab12cd34", "--takt", "0"]), 0)
        self.assertIn("abbruch", w._gemeldete("clau-ab12cd34"))
        self.assertEqual(len(self.gesendet), 1)
        self.assertIn("abgebrochen", self.gesendet[0][2])


class PanelLoeschenOhneFrage(unittest.TestCase):
    """Panel x<Nr> beendet direkt, ohne Ja/Nein-Rückfrage."""

    def test_keine_rueckfrage_mehr(self):
        block = SRC[SRC.index("      x|X) local _n=\"\""):]
        block = block[:block.index("q|Q|0)")]
        self.assertNotIn("beenden? [j/N]", block)
        self.assertNotIn("nicht beendet: $_kn", block)
        self.assertIn("_panel_kick_gruppe", block)          # wird direkt aufgerufen


class ToteAufraeumen(unittest.TestCase):
    def test_frist_dann_schliessen(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
        import spawn_waechter as w
        zu = []
        alt = (w._fenster_tot, w._tmux)
        w._tmux = lambda *a: zu.append(a)
        try:
            w._fenster_tot = lambda tn: True
            seit, z = w.tote_aufraeumen("clau-x", None, 1000.0, 10)
            self.assertEqual((seit, z), (1000.0, False))                 # erst merken
            self.assertEqual(w.tote_aufraeumen("clau-x", 1000.0, 1500.0, 10)[1], False)   # 8 min: noch warten
            self.assertEqual(w.tote_aufraeumen("clau-x", 1000.0, 1601.0, 10)[1], True)    # > 10 min: schliessen
            self.assertEqual(zu[-1][0], "kill-session")
            w._fenster_tot = lambda tn: False                            # lebt wieder (Enter gedrückt) → Zähler zurück
            self.assertEqual(w.tote_aufraeumen("clau-x", 1000.0, 1700.0, 10), (None, False))
            w._fenster_tot = lambda tn: True
            self.assertEqual(w.tote_aufraeumen("clau-x", 1000.0, 9999.0, 0), (None, False))   # 0 = nie
        finally:
            w._fenster_tot, w._tmux = alt


if __name__ == "__main__":
    unittest.main()
