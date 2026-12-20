#!/usr/bin/env python3
"""Live-Modellliste, Filter, engine/Triage, Preset-Assistent gegen einen Fake-QuiteQue. Aufruf: python3 tests/test_modelle_live.py"""
import json, os, shutil, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELLE = {"data": [
    {"numerical_id": "141", "name": "Lokal A", "owned_by": "propellera", "status": "OK", "context_window": 99000,
     "pricing": {"is_free": True}, "thinking": True, "engine": "vllm-x", "triage_cost": 0, "triage_available": True},
    {"numerical_id": "7", "name": "Wolke", "owned_by": "alibaba", "status": "OK", "context_window": 1000000,
     "pricing": {"input_per_mtok": 1.0, "output_per_mtok": 2.0}, "capabilities": ["vision", "tools"]},
    {"numerical_id": "9", "name": "Aus", "owned_by": "propellera", "status": "OFFLINE: weg", "context_window": 8000, "pricing": {"is_free": True}},
    {"numerical_id": "55", "name": "Stimme", "owned_by": "ohrwurm", "status": "OK", "context_window": 0, "pricing": {"is_free": True}},
    {"numerical_id": "12", "name": "Einzel", "owned_by": "x", "status": "OK", "context_window": 50000, "slots": 1, "pricing": {"is_free": True}},
]}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        d = MODELLE if self.path == "/v1/models" else {"total_triage_hits": 5, "total_passthrough": 7}
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-ml.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = dict(os.environ, HOME=self.t, XDG_CACHE_HOME=self.t, XDG_CONFIG_HOME=self.t, OWL_BASE_URL=self.url)

    def py(self, script, *a):
        return subprocess.run([sys.executable, os.path.join(REPO, script), *a], env=self.env, capture_output=True, text=True, timeout=60)

    def test_standard_ohne_ausfaelle_und_ohne_medien(self):
        r = self.py("modelle_live.py", "modelle", "--json")
        d = json.loads(r.stdout)
        self.assertEqual(d["quelle"], "live")
        self.assertEqual(sorted(m["id"] for m in d["modelle"]), ["12", "141", "55", "7"])
        self.assertEqual(d["gesamt"], 5)

    def test_auch_offline_und_filter(self):
        ids = lambda *a: sorted(m["id"] for m in json.loads(self.py("modelle_live.py", "modelle", "--json", *a).stdout)["modelle"])
        self.assertIn("9", ids("--auch-offline"))
        self.assertEqual(ids("--filter", "lokal"), ["141"])
        self.assertEqual(ids("--filter", "text,gratis"), ["12", "141"])
        self.assertEqual(ids("--filter", "vision"), ["7"])
        self.assertEqual(ids("--anbieter", "alibaba"), ["7"])

    def test_engine_leer_wenn_nicht_gemeldet_und_gesetzt_wenn_da(self):
        m = {x["id"]: x for x in json.loads(self.py("modelle_live.py", "modelle", "--json").stdout)["modelle"]}
        self.assertEqual(m["141"]["engine"], "vllm-x")
        self.assertIsNone(m["7"]["engine"])
        self.assertIsNone(m["7"]["slots"])
        cache = json.load(open(os.path.join(self.t, "clau", "owl_models.json")))
        self.assertEqual(cache["data"][0]["engine"], "vllm-x")      # Cache = Rohantwort, engine bleibt erhalten

    def test_cache_nur_als_rueckfall(self):
        self.py("modelle_live.py", "modelle")
        self.env["OWL_BASE_URL"] = "http://127.0.0.1:9"        # nichts hört zu
        r = self.py("modelle_live.py", "modelle", "--json")
        self.assertEqual(json.loads(r.stdout)["quelle"], "cache")

    def test_ohne_cache_und_ohne_netz_fehler(self):
        self.env["OWL_BASE_URL"] = "http://127.0.0.1:9"
        self.assertEqual(self.py("modelle_live.py", "modelle").returncode, 1)

    def test_anbieter_status_mit_triage(self):
        d = json.loads(self.py("modelle_live.py", "anbieter", "--json").stdout)
        self.assertEqual(d["triage"]["triage_treffer"], 5)
        self.assertEqual(d["triage"]["durchgereicht"], 7)
        self.assertIsNone(d["middleware"]["hit_pruefung"])
        a = {x["anbieter"]: x for x in d["anbieter"]}
        self.assertEqual(a["propellera"]["zustand"], "TEIL")

    def test_preset_assistent_prueft_live(self):
        r = self.py("rollen.py", "preset-assistent", "name=lesen", "modell=141", "effort=low", "tools=Read,Glob", "sandbox=ja", "beschreibung=nur lesen")
        d = json.loads(r.stdout)
        self.assertTrue(d["ok"], r.stdout)
        self.assertEqual(d["pruefung"]["quelle"], "live")
        self.assertEqual(d["preset"]["modell"], "owl:141")
        self.assertEqual(d["preset"]["sandbox"], "ja")
        self.assertEqual(d["preset"]["tools"], "Read,Glob")
        bad = self.py("rollen.py", "preset-assistent", "name=tot", "modell=9")           # OFFLINE
        self.assertEqual(bad.returncode, 1)
        self.assertIn("nicht einsatzbereit", json.loads(bad.stdout)["fehler"])
        nix = json.loads(self.py("rollen.py", "preset-assistent", "name=nix", "modell=424242").stdout)
        self.assertFalse(nix["pruefung"]["gefunden"])
        erz = json.loads(self.py("rollen.py", "preset-assistent", "name=tot", "modell=9", "--erzwingen").stdout)
        self.assertTrue(erz["ok"])

    def test_preset_assistent_einzelsession_hinweis_aendern_loeschen_liste(self):
        d = json.loads(self.py("rollen.py", "preset-assistent", "name=eins", "modell=12").stdout)
        self.assertTrue(d["pruefung"]["einzel_session"])
        d = json.loads(self.py("rollen.py", "preset-assistent", "--aktion=aendern", "name=eins", "effort=high").stdout)
        self.assertEqual(d["preset"]["effort"], "high")
        self.assertEqual(d["preset"]["modell"], "owl:12")
        self.assertFalse(json.loads(self.py("rollen.py", "preset-assistent", "name=eins", "modell=12").stdout)["ok"])   # gibt es schon
        self.assertEqual([p["name"] for p in json.loads(self.py("rollen.py", "preset-assistent", "--aktion=liste").stdout)["presets"]], ["eins"])
        self.assertTrue(json.loads(self.py("rollen.py", "preset-assistent", "--aktion=loeschen", "name=eins").stdout)["ok"])
        self.assertEqual(json.loads(self.py("rollen.py", "preset-assistent", "--aktion=liste").stdout)["presets"], [])

    def test_abo_modell_ohne_pruefung_und_ungueltiges(self):
        self.assertTrue(json.loads(self.py("rollen.py", "preset-assistent", "name=abo", "modell=sonnet").stdout)["ok"])
        self.assertFalse(json.loads(self.py("rollen.py", "preset-assistent", "name=Gross", "modell=sonnet").stdout)["ok"])
        self.assertFalse(json.loads(self.py("rollen.py", "preset-assistent", "name=x", "modell=sonnet", "tools=Re ad").stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
