#!/usr/bin/env python3
"""ccclauwebui (clau_webui.py): Rahmen, Wiki-Ansicht (maskiert, nur Lesen), Passwortpflicht außerhalb von 127.0.0.1,
Host-Prüfung, start/stop/status mit Pid-Datei. Wegwerf-Ordner. Aufruf: python3 tests/test_webui.py"""
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="webui-test-")
WIKI = os.path.join(TMP, "brain", "wiki")
os.makedirs(WIKI)
open(os.path.join(WIKI, "Alpha.md"), "w", encoding="utf-8").write(
    "---\nquelle: scan.pdf\npaperless_url: https://doc.example/1\n---\n# Alpha\n\nText mit **fett** und `code`, siehe [[Beta]] und "
    "[extern](https://example.org/x) und [böse](javascript:alert(1)) und <script>alert(1)</script>.\n\n- eins\n- zwei\n\n```\n<b>roh</b>\n```\n")
open(os.path.join(WIKI, "Beta.md"), "w", encoding="utf-8").write("# Beta\n\nZweite Seite über Kaffeemaschinen.\n")
open(os.path.join(WIKI, "_struktur.md"), "w").write("# geheim\n")
open(os.path.join(TMP, "geheim.md"), "w").write("# außerhalb\n")
ENV = dict(os.environ, CLAU_BRAIN_DIR=os.path.join(TMP, "brain"), CLAU_WEBUI_STATE=os.path.join(TMP, "state"),
           XDG_CONFIG_HOME=os.path.join(TMP, "cfg"), XDG_DATA_HOME=os.path.join(TMP, "data"),
           CLAU_WEBUI_CHAT_URL="http://127.0.0.1:3999", CLAU_WEBUI_GIT_URL="http://127.0.0.1:3998")
ENV.pop("CLAU_WEBUI_PASSWORT", None)


def frei():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_prozess(port, env=None, *args):
    p = subprocess.Popen([sys.executable, os.path.join(REPO, "clau_webui.py"), "run", "--port", str(port)] + list(args),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env or ENV)
    for _ in range(60):
        time.sleep(0.1)
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return p
        except OSError:
            if p.poll() is not None:
                return p
    return p


def hole(port, pfad, host=None, auth=None):
    h = {}
    if host:
        h["Host"] = host
    if auth:
        h["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
    try:
        with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d%s" % (port, pfad), headers=h), timeout=15) as r:
            return r.status, r.read().decode("utf-8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)


class Offen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = frei()
        cls.p = start_prozess(cls.port)

    @classmethod
    def tearDownClass(cls):
        cls.p.kill()
        cls.p.wait()
        cls.p.stdout.close()
        cls.p.stderr.close()

    def test_rahmen(self):
        c, t, h = hole(self.port, "/?tab=chat")
        self.assertEqual(c, 200)
        for w in ("Chat", "Git", "Wiki"):
            self.assertIn(">%s<" % w, t)
        self.assertIn('src="http://127.0.0.1:3999"', t)
        self.assertIn("frame-src 'self' http://127.0.0.1:3999 http://127.0.0.1:3998", h["Content-Security-Policy"])
        self.assertNotIn("script", h["Content-Security-Policy"].replace("script-src", "x").split("default-src")[0])
        self.assertIn('src="/wiki/"', hole(self.port, "/?tab=gibtsnicht")[1])

    def test_status(self):
        c, t, _ = hole(self.port, "/api/status")
        d = json.loads(t)
        self.assertEqual((d["ident"], d["wiki_seiten"], d["chat"]), ("clau-webui", 2, "http://127.0.0.1:3999"))

    def test_wiki_liste_und_seite(self):
        c, t, _ = hole(self.port, "/wiki/")
        self.assertIn('href="/wiki/Alpha"', t)
        self.assertNotIn("_struktur", t)
        c, t, h = hole(self.port, "/wiki/Alpha")
        self.assertEqual(c, 200)
        self.assertIn("<strong>fett</strong>", t)
        self.assertIn('<a href="/wiki/Beta">Beta</a>', t)
        self.assertIn('href="https://example.org/x"', t)
        self.assertNotIn("javascript:", t)                     # gefährliche Links fallen weg
        self.assertNotIn("<script>", t)                        # Skripte maskiert
        self.assertIn("&lt;script&gt;", t)
        self.assertIn("&lt;b&gt;roh&lt;/b&gt;", t)
        self.assertIn("https://doc.example/1", t)
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")

    def test_wiki_pfadschutz(self):
        for p in ("/wiki/..%2Fgeheim", "/wiki/%2e%2e/geheim", "/wiki/_struktur", "/wiki/.versteckt", "/wiki/Nichts", "/wiki/a/b"):
            self.assertEqual(hole(self.port, p)[0], 404, p)

    def test_suche(self):
        c, t, _ = hole(self.port, "/wiki/?q=Kaffeemaschinen")
        self.assertEqual(c, 200)
        self.assertIn('href="/wiki/Beta"', t)
        c, t, _ = hole(self.port, "/wiki/?q=%3Cscript%3E")
        self.assertNotIn("<script>", t)

    def test_hinweise_und_host(self):
        self.assertIn("CLAU_WEBUI_CHAT_URL", hole(self.port, "/hinweis/chat")[1])
        self.assertEqual(hole(self.port, "/hinweis/xyz")[0], 404)
        self.assertEqual(hole(self.port, "/", host="boese.example")[0], 403)

    def test_nur_lesen(self):
        req = urllib.request.Request("http://127.0.0.1:%d/wiki/Alpha" % self.port, method="POST", data=b"x")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(e.exception.code, 403)          # ohne X-Clau (Schutz vor fremden Seiten)
        req = urllib.request.Request("http://127.0.0.1:%d/wiki/Alpha" % self.port, method="POST", data=b"x", headers={"X-Clau": "1"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(e.exception.code, 404)          # das Wiki nimmt nichts an; Schreib-Pfade gibt es nur für Sitzungen


class Schutz(unittest.TestCase):
    def test_fremde_adresse_braucht_passwort(self):
        p = start_prozess(frei(), None, "--host", "0.0.0.0")
        p.wait(10)
        self.assertEqual(p.returncode, 2)
        self.assertIn("Passwort", p.stderr.read())

    def test_mit_passwort(self):
        env = dict(ENV, CLAU_WEBUI_PASSWORT="geheim123")
        port = frei()
        p = start_prozess(port, env)
        try:
            self.assertEqual(hole(port, "/")[0], 401)
            self.assertEqual(hole(port, "/", auth="clau:falsch")[0], 401)
            self.assertEqual(hole(port, "/", auth="admin:geheim123")[0], 401)
            self.assertEqual(hole(port, "/", auth="clau:geheim123")[0], 200)
            self.assertEqual(hole(port, "/wiki/Alpha")[0], 401)
        finally:
            p.kill()
            p.wait()

    def test_port_belegt(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        try:
            p = start_prozess(s.getsockname()[1])
            p.wait(10)
            self.assertEqual(p.returncode, 3)
            self.assertIn("--port", p.stderr.read())
        finally:
            s.close()


class Lebenslauf(unittest.TestCase):
    def cmd(self, *a):
        return subprocess.run([sys.executable, os.path.join(REPO, "clau_webui.py")] + list(a), env=ENV,
                              capture_output=True, text=True, timeout=60)

    def test_start_status_stop(self):
        port = str(frei())
        self.assertEqual(self.cmd("status").returncode, 1)
        r = self.cmd("start", "--port", port)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        try:
            self.assertEqual(self.cmd("status").returncode, 0)
            self.assertEqual(hole(int(port), "/api/status")[0], 200)
            self.assertIn("läuft schon", self.cmd("start", "--port", port).stdout)
        finally:
            r = self.cmd("stop")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        time.sleep(0.5)
        self.assertEqual(self.cmd("status").returncode, 1)

    def test_stop_beendet_kein_fremdes_programm(self):
        # Pid-Datei zeigt auf einen fremden Prozess, der auf dem Port etwas anderes ausliefert
        port = frei()
        fremd = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(0.8)
            os.makedirs(ENV["CLAU_WEBUI_STATE"], exist_ok=True)
            open(os.path.join(ENV["CLAU_WEBUI_STATE"], "webui.pid"), "w").write("%d\n%d\n" % (fremd.pid, port))
            r = self.cmd("stop")
            self.assertEqual(r.returncode, 1)
            self.assertIsNone(fremd.poll())                    # läuft weiter
        finally:
            fremd.kill()
            fremd.wait()
            try:
                os.unlink(os.path.join(ENV["CLAU_WEBUI_STATE"], "webui.pid"))
            except OSError:
                pass


if __name__ == "__main__":
    unittest.main(verbosity=1)
