#!/usr/bin/env python3
"""App koppeln (wie WPS): wählbare Adressen, der kleine Server und das gemeinsame Fenster mit Telegram.
Wegwerf-HOME, nur 127.0.0.1, ohne tmux und nanobot. Aufruf: python3 tests/test_app_koppeln.py
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import app_koppeln as ak  # noqa: E402

IP = """1: lo    inet 127.0.0.1/8 scope host lo
2: eno1    inet 192.168.1.111/24 brd 192.168.1.255 scope global eno1
3: eno2    inet 192.168.1.109/24 brd 192.168.1.255 scope global eno2
4: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0
5: br-e6785344c1cb    inet 172.18.0.1/16 scope global br-e6785344c1cb
6: wg0    inet 11.0.0.8/24 scope global wg0
7: eth9    inet 93.184.216.34/24 scope global eth9
8: br0    inet 10.1.2.3/24 scope global br0
9: veth18f7f08@if8    inet 10.9.9.9/24 scope global veth18f7f08
"""
OHNE_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def anfrage(port, geraet="Pixel", kopf="1", host=None, weg="/koppeln"):
    k = {"Content-Type": "application/json"}
    if kopf:
        k["X-Clau-Koppeln"] = kopf
    if host:
        k["Host"] = host
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, weg), json.dumps({"geraet": geraet}).encode(), k)
    try:
        with OHNE_PROXY.open(r, timeout=10) as a:
            return a.status, json.load(a)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


class Adressen(unittest.TestCase):
    def test_nur_eigenes_netz_und_vpn(self):
        self.assertEqual(ak.netz_adressen(IP), [("wg0", "11.0.0.8"), ("eno1", "192.168.1.111"),
                                                ("eno2", "192.168.1.109"), ("br0", "10.1.2.3")])

    def test_alle_nur_ohne_oeffentliche_adresse(self):
        self.assertFalse(ak.alle_erlaubt(IP))       # eth9 ist öffentlich
        self.assertTrue(ak.alle_erlaubt("\n".join(z for z in IP.splitlines() if "eth9" not in z)))
        self.assertFalse(ak.alle_erlaubt(""))

    def test_host_kopf(self):
        for gut in ("192.168.1.111:8769", "propeller:8769", "propeller.local", "pc.fritz.box:8769"):
            self.assertTrue(ak.eigener_name(gut), gut)
        for schlecht in ("boese.example.com:8769", "192.168.1.111.nip.io", ""):
            self.assertFalse(ak.eigener_name(schlecht), schlecht)


class Server(unittest.TestCase):
    def setUp(self):
        self.fenster = ak.Fenster()
        self.port = freier_port()
        s = ak.server_starten("127.0.0.1", {"token": "geheim-test", "botPort": 8765, "rechner": "pc"},
                              self.fenster, self.port)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)

    def test_genau_eine_app(self):
        status, d = anfrage(self.port, "Pixel\x1b[31m 9")
        self.assertEqual((status, d["token"], d["botPort"]), (200, "geheim-test", 8765))
        self.assertEqual(self.fenster.app, ("Pixel[31m 9", "127.0.0.1"))   # ohne Steuerzeichen
        self.assertTrue(self.fenster.zu.is_set())
        status, d = anfrage(self.port)
        self.assertEqual(status, 409)
        self.assertNotIn("token", d)

    def test_suche_verbraucht_nichts(self):
        def suche(kopf="1"):
            r = urllib.request.Request("http://127.0.0.1:%d/koppeln" % self.port, headers={"X-Clau-Koppeln": kopf})
            try:
                with OHNE_PROXY.open(r, timeout=10) as a:
                    return a.status, json.load(a)
            except urllib.error.HTTPError as e:
                return e.code, json.load(e)
        self.assertEqual(suche(), (200, {"scharf": True, "rechner": "pc"}))
        self.assertEqual(suche("0")[0], 403)
        self.assertIsNone(self.fenster.sieger)
        self.assertEqual(anfrage(self.port)[0], 200)
        self.assertEqual(suche()[0], 409)

    def test_fremde_anfragen(self):
        for args in ({"kopf": None}, {"host": "boese.example.com"}, {"weg": "/"}):
            status, d = anfrage(self.port, **args)
            self.assertEqual(status, 403, args)
            self.assertNotIn("token", d)
        self.assertIsNone(self.fenster.sieger)   # das Fenster bleibt offen

    def test_telegram_war_zuerst(self):
        self.assertTrue(self.fenster.nehmen("telegram"))
        self.assertEqual(anfrage(self.port)[0], 409)


class MitBot(unittest.TestCase):
    """koppeln() mit echter config.json; Start des Bots ist ersetzt."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-koppeln.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.port = freier_port()
        self.env = {"HOME": self.t, "XDG_CONFIG_HOME": self.t + "/cfg", "OWL_BASE_URL": "http://qq.test:7077",
                    "PATH": os.environ["PATH"], "LANG": "C.UTF-8", "CLAU_KOPPEL_PORT": str(self.port),
                    "PYTHONDONTWRITEBYTECODE": "1", "TMUX_TMPDIR": self.t}
        r = subprocess.run([sys.executable, os.path.join(REPO, "front_instanz.py"), "anlegen", "archivar", "--name", "bot"],
                           env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.home = os.path.join(self.t, ".local", "share", "clau", "front", "bot")

    def lese(self, datei):
        with open(os.path.join(self.home, datei), encoding="utf-8") as f:
            return json.load(f)

    def lauf(self, code):
        skript = ("import sys; sys.path.insert(0, %r); import app_koppeln, front_instanz as fi\n"
                  "app_koppeln.netz_adressen = lambda ausgabe=None: [('test', '127.0.0.1')]\n"
                  "fi.starten = lambda name: print('START', name)\n"
                  "fi._bot_laeuft = lambda name: False\n%s") % (REPO, code)
        return subprocess.Popen([sys.executable, "-c", skript], env=self.env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_app_koppelt_ohne_telegram(self):
        p = self.lauf("fi.koppeln(1, '127.0.0.1')")
        self.addCleanup(p.kill)
        for _ in range(100):
            try:
                status, d = anfrage(self.port, "Testhandy")
                break
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        aus, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 0, aus + err)
        ws = self.lese("config.json")["channels"]["websocket"]
        self.assertEqual((status, ws["host"], d["token"], d["botPort"]), (200, "127.0.0.1", ws["token"], ws["port"]))
        self.assertGreaterEqual(len(ws["token"]), 32)
        self.assertNotIn(ws["token"], aus + err)                      # nie auf dem Bildschirm
        self.assertEqual(self.lese("clau.json")["apps"][0]["name"], "Testhandy")
        self.assertIn("App gekoppelt: Testhandy", aus)
        self.assertIn("START bot", aus)

    def mit_telegram(self):
        cfg = self.lese("config.json")
        cfg["channels"]["telegram"].update(token="123456:" + "x" * 30, enabled=True, allowFrom=["111"])
        with open(os.path.join(self.home, "config.json"), "w") as f:
            json.dump(cfg, f)
        return self.lauf("fi._bot_laeuft = lambda name: True\nfi.stoppen = lambda name: None\n"
                         "fi.koppeln(1, '127.0.0.1')")

    def warte_auf_server(self):
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    return
            time.sleep(0.1)
        self.fail("Koppel-Server kam nicht")

    def test_app_vor_telegram(self):
        p = self.mit_telegram()
        self.addCleanup(p.kill)
        self.warte_auf_server()
        self.assertEqual(anfrage(self.port)[0], 200)
        aus, err = p.communicate(timeout=30)
        self.assertIn("App gekoppelt", aus, err)
        self.assertEqual(self.lese("config.json")["channels"]["telegram"]["allowFrom"], ["111"])

    def test_telegram_vor_app(self):
        p = self.mit_telegram()
        self.addCleanup(p.kill)
        self.warte_auf_server()
        time.sleep(0.5)
        with open(os.path.join(self.home, "pairing.json"), "w") as f:
            json.dump({"pending": {"NEU": {"channel": "telegram", "sender_id": "222|anna",
                                           "created_at": time.time()}}}, f)
        aus, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 0, aus + err)
        self.assertEqual(self.lese("config.json")["channels"]["telegram"]["allowFrom"], ["111", "222"], aus)
        self.assertNotIn("apps", self.lese("clau.json"))
        with self.assertRaises((urllib.error.URLError, OSError)):
            anfrage(self.port)

    def test_sperren_setzt_neuen_token(self):
        self.lauf("fi.app_zugang('bot', '127.0.0.1')").communicate(timeout=30)
        alt = self.lese("config.json")["channels"]["websocket"]["token"]
        self.lauf("fi.app_sperren()").communicate(timeout=30)
        self.assertNotEqual(self.lese("config.json")["channels"]["websocket"]["token"], alt)

    def test_alle_adressen(self):
        self.lauf("app_koppeln.alle_erlaubt = lambda ausgabe=None: True; fi.app_zugang('bot', '0.0.0.0')").communicate(timeout=30)
        ws = self.lese("config.json")["channels"]["websocket"]
        self.assertEqual(ws["host"], "0.0.0.0")
        self.assertGreaterEqual(len(ws["token"]), 16)

    def test_fremde_adresse_wird_abgelehnt(self):
        p = self.lauf("app_koppeln.alle_erlaubt = lambda ausgabe=None: False; fi.app_zugang('bot', '0.0.0.0')")
        p.communicate(timeout=30)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(self.lese("config.json")["channels"]["websocket"]["host"], "127.0.0.1")

    def test_app_aus(self):
        self.lauf("fi.app_zugang('bot', '127.0.0.1'); fi.zugang_setzen('bot', 'app', 'aus')").communicate(timeout=30)
        self.assertEqual(self.lese("config.json")["channels"]["websocket"]["host"], "127.0.0.1")
        self.assertEqual(self.lese("clau.json")["app"], "aus")
        for code in ("fi.app_adresse()", "fi.koppeln(1, '127.0.0.1')"):     # ohne Telegram: nichts zum Freischalten
            p = self.lauf(code)
            aus, err = p.communicate("", timeout=30)
            self.assertNotEqual(p.returncode, 0, aus + err)

    def test_telegram_aus_bleibt_aus(self):
        pfad = os.path.join(self.home, "config.json")
        cfg = self.lese("config.json")
        cfg["channels"]["telegram"].update(token="x" * 20, enabled=True)
        with open(pfad, "w") as f:
            json.dump(cfg, f)
        self.lauf("fi.zugang_setzen('bot', 'telegram', 'aus')").communicate(timeout=30)
        self.assertFalse(self.lese("config.json")["channels"]["telegram"]["enabled"])
        p = self.lauf("fi.koppeln(1)")
        aus, err = p.communicate("", timeout=30)
        self.assertNotEqual(p.returncode, 0, aus + err)

    def test_feste_adresse_wird_nicht_erweitert(self):
        p = self.lauf(self.ZWEI + "app_koppeln.alle_erlaubt = lambda ausgabe=None: True\n"
                      "fi.zugang_setzen('bot', 'app', '11.0.0.8'); fi.app_adresse()")
        aus, err = p.communicate("", timeout=30)
        self.assertEqual(aus.strip().splitlines()[-1], "11.0.0.8", aus + err)

    def test_menue_zugaenge(self):
        p = self.lauf("fi.zugaenge()")
        aus, err = p.communicate("2\n0\n", timeout=30)
        self.assertEqual(p.returncode, 0, err)
        self.assertIn("App:      aus", aus)

    def test_eine_adresse_ohne_rueckfrage(self):
        p = self.lauf("fi.app_adresse()")
        aus, err = p.communicate("", timeout=30)
        self.assertEqual(aus, "127.0.0.1\n", err)

    ZWEI = "app_koppeln.netz_adressen = lambda ausgabe=None: [('wg0', '11.0.0.8'), ('eno1', '192.168.1.5')]\n"

    def test_mehrere_adressen_nimmt_alle_ohne_rueckfrage(self):
        p = self.lauf(self.ZWEI + "app_koppeln.alle_erlaubt = lambda ausgabe=None: True; fi.app_adresse()")
        aus, err = p.communicate("", timeout=30)
        self.assertEqual(aus, "0.0.0.0\n", err)

    def test_mit_oeffentlicher_adresse_wird_gefragt(self):
        p = self.lauf(self.ZWEI + "app_koppeln.alle_erlaubt = lambda ausgabe=None: False; fi.app_adresse()")
        aus, err = p.communicate("2\n", timeout=30)
        self.assertEqual(aus, "192.168.1.5\n", err)


if __name__ == "__main__":
    unittest.main()
