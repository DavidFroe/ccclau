#!/usr/bin/env python3
"""Screenshot-Werkzeug für Subagenten: Pfadschutz, Kopie, MCP-Protokoll, Grenzen, Sperre, Bilder im Protokoll.
Aufruf: python3 tests/test_screenshot.py  (der echte Render-Test läuft nur mit chrome-headless-shell, root und genug freiem Speicher)"""
import base64, json, os, shutil, sys, tempfile, unittest

TMP = tempfile.mkdtemp(prefix="clau-sh.")
os.environ["XDG_CACHE_HOME"] = TMP
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import screenshot_dienst as sd  # noqa: E402
import spawn_auswertung as sa  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="clau-sh-d.", dir=TMP)
        self.o = os.path.join(self.d, "arbeit")
        os.makedirs(os.path.join(self.o, "sub"))
        open(os.path.join(self.o, "index.html"), "w").write("<h1>x</h1>")
        open(os.path.join(self.o, "sub", "a.html"), "w").write("<p>a</p>")
        open(os.path.join(self.d, "geheim.txt"), "w").write("geheim")
        os.symlink("/etc/passwd", os.path.join(self.o, "link.html"))
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def test_pfadschutz(self):
        self.assertEqual(sd.pfad_pruefen(self.o, "sub/a.html"), os.path.join("sub", "a.html"))
        for schlecht in ("../geheim.txt", "/etc/passwd", "file:///etc/passwd", "http://x/y", "link.html", "fehlt.html", "", "sub/../../geheim.txt"):
            with self.assertRaises(sd.Fehler, msg=schlecht):
                sd.pfad_pruefen(self.o, schlecht)

    def test_kopie_ohne_links_und_git(self):
        os.makedirs(os.path.join(self.o, ".git"))
        open(os.path.join(self.o, ".git", "x"), "w").write("g")
        z = os.path.join(self.d, "kopie")
        os.mkdir(z)
        sd.kopieren(self.o, z)
        self.assertTrue(os.path.isfile(os.path.join(z, "index.html")))
        self.assertTrue(os.path.isfile(os.path.join(z, "sub", "a.html")))
        self.assertFalse(os.path.lexists(os.path.join(z, "link.html")))
        self.assertFalse(os.path.exists(os.path.join(z, ".git")))

    def test_kopie_groessenlimit(self):
        alt = sd.MAX_KOPIE
        sd.MAX_KOPIE = 5
        self.addCleanup(setattr, sd, "MAX_KOPIE", alt)
        z = os.path.join(self.d, "kopie")
        os.mkdir(z)
        with self.assertRaises(sd.Fehler):
            sd.kopieren(self.o, z)

    def _mcp(self, maximum=2):
        z = sd.Zustand("clau-t0000001", self.o, maximum, "geheim")
        z.schreiben()
        return z

    def test_mcp_protokoll_bildblock_und_grenze(self):
        alt = sd.rendern
        sd.rendern = lambda *a, **k: (PNG, (1280, 800, 1500, "index.html"))
        self.addCleanup(setattr, sd, "rendern", alt)
        z = self._mcp(2)
        self.assertEqual(sd.antwort(z, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})["result"]["serverInfo"]["name"], "clau-screenshot")
        self.assertIsNone(sd.antwort(z, {"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual([t["name"] for t in sd.antwort(z, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]], ["screenshot"])
        call = lambda a: sd.antwort(z, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "screenshot", "arguments": a}})["result"]
        r = call({"pfad": "index.html"})
        self.assertNotIn("isError", r)
        self.assertEqual(r["content"][0]["type"], "image")
        self.assertEqual(r["content"][0]["mimeType"], "image/png")
        self.assertEqual(base64.b64decode(r["content"][0]["data"]), PNG)
        self.assertTrue(call({"pfad": "../geheim.txt"})["isError"])             # Fehlaufruf …
        self.assertNotIn("isError", call({"pfad": "sub/a.html"}))               # … verbrauchte kein Kontingent
        r = call({"pfad": "index.html"})
        self.assertTrue(r["isError"])
        self.assertIn("Grenze", r["content"][0]["text"])
        self.assertEqual(json.load(open(z.datei))["aufrufe"], 2)

    def test_sperre_wartet_und_lehnt_ab(self):
        import fcntl
        os.makedirs(sd.CACHE, exist_ok=True)
        f = open(sd.LOCKDATEI, "a+")
        fcntl.flock(f, fcntl.LOCK_EX)
        alt = sd.SPERRE_WARTE_S
        sd.SPERRE_WARTE_S = 1
        self.addCleanup(setattr, sd, "SPERRE_WARTE_S", alt)
        try:
            with self.assertRaises(sd.Fehler) as c:
                with sd.Sperre():
                    pass
            self.assertIn("anderer Screenshot", str(c.exception))
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()
        with sd.Sperre():                                                         # frei → geht
            pass

    @unittest.skipUnless(sd.chrome_pfad() and sd.isolation_moeglich(), "kein chrome-headless-shell/root/systemd")
    def test_zu_wenig_speicher_wird_abgelehnt(self):
        alt = sd.frei_mb
        sd.frei_mb = lambda: 100
        self.addCleanup(setattr, sd, "frei_mb", alt)
        with self.assertRaises(sd.Fehler) as c:
            sd.rendern(self.o, "index.html")
        m = str(c.exception)
        self.assertIn("Arbeitsspeicher", m)
        self.assertIn("100 MB verfügbar", m)          # genaue Zahl in der Meldung
        self.assertIn("30", m)                        # Hinweis: in ~30 s erneut versuchen

    @unittest.skipUnless(sd.chrome_pfad() and sd.isolation_moeglich(), "kein chrome-headless-shell/root/systemd")
    def test_schwelle_250_und_umgebungsvariable(self):
        # 300 MB frei: über der neuen Standard-Schwelle (250) → kein Speicherfehler (kann später an Chrome scheitern, nicht an der Schwelle)
        alt = sd.frei_mb
        sd.frei_mb = lambda: 300
        self.addCleanup(setattr, sd, "frei_mb", alt)
        os.environ.pop("CLAU_SCREENSHOT_MIN_MEM_MB", None)
        try:
            sd.rendern(self.o, "index.html")
        except sd.Fehler as e:
            self.assertNotIn("Arbeitsspeicher", str(e), "300 MB dürfen über der 250-MB-Schwelle nicht abgelehnt werden")
        # neue Variable setzt die Schwelle herauf → 300 MB reichen dann nicht
        os.environ["CLAU_SCREENSHOT_MIN_MEM_MB"] = "500"
        self.addCleanup(os.environ.pop, "CLAU_SCREENSHOT_MIN_MEM_MB", None)
        with self.assertRaises(sd.Fehler) as c:
            sd.rendern(self.o, "index.html")
        self.assertIn("500 MB", str(c.exception))

    @unittest.skipUnless(sd.chrome_pfad() and sd.isolation_moeglich() and sd.frei_mb() >= 250, "kein Chrome/root/systemd oder zu wenig Speicher")
    def test_echter_lauf(self):
        open(os.path.join(self.o, "index.html"), "w").write("<body style='background:#c00'>hallo</body>")
        png, (b, h, w, rel) = sd.rendern(self.o, "index.html", 200, 640, 400)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual((b, h, rel), (640, 400, "index.html"))
        self.assertEqual([x for x in os.listdir(tempfile.gettempdir()) if x.startswith("clau-shot.")], [])   # aufgeräumt

    def test_vision_nach_meldung(self):
        import modelle_live
        self.assertEqual(sd.vision("sonnet"), "ja")
        alt = modelle_live.modelle
        self.addCleanup(setattr, modelle_live, "modelle", alt)
        for f, soll in ((None, "unbekannt"), (["denken"], "unbekannt"), (["denken", "tools"], "unbekannt"), (["text", "vision"], "ja"), (["text"], "nein")):
            modelle_live.modelle = lambda kennung=None, live=True, _f=f: {"modelle": [{"faehigkeiten": _f}]}
            self.assertEqual(sd.vision("owl:7"), soll, f)

    def test_bilder_aus_protokoll(self):
        daten = base64.b64encode(PNG).decode()
        zeilen = [
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": daten}}, {"type": "text", "text": "x"}]}]}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(b"jpg2").decode()}}]}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": daten}}]}]}},   # dasselbe Bild nochmal (Fortsetzung)
            {"type": "assistant", "message": {"id": "m1", "role": "assistant", "usage": {"input_tokens": 1, "output_tokens": 1}, "stop_reason": "end_turn",
                                              "content": [{"type": "tool_use", "id": "a", "name": "mcp__screenshot__screenshot", "input": {"pfad": "index.html"}}]}},
        ]
        p = os.path.join(self.d, "s.jsonl")
        open(p, "w").write("\n".join(json.dumps(z) for z in zeilen) + "\n")
        ziel = os.path.join(self.d, "bilder")
        self.assertEqual(sa.bilder_ablegen(p, ziel), ["001.png", "002.jpg"])
        self.assertEqual(open(os.path.join(ziel, "001.png"), "rb").read(), PNG)
        r = sa.auswerten(p, "", False, live_preis=False)
        self.assertEqual(r["bilder"]["screenshots"], 1)
        self.assertEqual(r["bilder"]["bildbloecke"], 3)

    def test_clau_sh_verdrahtet(self):
        sh = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
        for s in ("--screenshot)", "--screenshot-max)", "CLAU_TMUX_SHOT_URL", "_screenshot_server_json", "screenshot_dienst.py"):
            self.assertIn(s, sh)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
