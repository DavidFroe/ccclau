#!/usr/bin/env python3
"""Plugin-Einrichtung + Fach-Agent: conf 600, geheim-Isolation, Ordner-Anlegen,
server liefert Werte aus Plugin-conf, Vertragsprüfung, Agent-Trockenlauf.
Aufruf: python3 tests/test_plugin_einrichtung.py
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def aufruf(env, *arg):
    r = subprocess.run([sys.executable, REPO + "/plugins.py", *arg],
                       env=env, capture_output=True, text=True, timeout=30)
    return r


def rechtes(pfad):
    return stat.S_IMODE(os.stat(pfad).st_mode)


class Einrichtung(unittest.TestCase):
    """plugins.py einrichten + server + vertrag mit Wegwerf-HOME und Wegwerf-Plugin-Ordner."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-einr.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.plg = self.t + "/plg"
        os.makedirs(self.plg)
        self.cfg = self.t + "/cfg"
        os.makedirs(self.cfg)
        self.env = dict(os.environ,
                        HOME=self.t,
                        XDG_CONFIG_HOME=self.cfg,
                        CLAU_PLUGINS_DIR=self.plg,
                        CLAU_DIR=REPO)
        # CLAU_PLUGINS_USER auf leeren Ordner → kein echtes Benutzer-Plugin
        self.env["CLAU_PLUGINS_USER"] = self.t + "/plg-user"
        os.makedirs(self.env["CLAU_PLUGINS_USER"])

    def plugin(self, name, einrichtung=None, agent=None, konfig=None, schalter=None):
        o = self.plg + "/" + name
        os.makedirs(o, exist_ok=True)
        with open(o + "/" + name + "_mcp.py", "w") as f:
            f.write("#!/usr/bin/env python3\n")
        d = {"name": name, "titel": name,
             "schalter": schalter or ("CLAU_" + name.upper()),
             "standard": "0", "mcp": name + "_mcp.py",
             "konfig": konfig or [], "dienst": None}
        if einrichtung is not None:
            d["einrichtung"] = einrichtung
        if agent is not None:
            d["agent"] = agent
        with open(o + "/plugin.json", "w") as f:
            json.dump(d, f)
        return o

    def conf_pfad(self, name):
        return self.cfg + "/clau/plugins/" + name + ".conf"

    def geheim_pfad(self, name, key):
        return self.cfg + "/clau/plugins/%s.%s" % (name, key)

    # ── einrichten nicht-interaktiv ──────────────────────────────────────────

    def test_einrichten_schreibt_conf_600(self):
        self.plugin("foo",
                    einrichtung=[
                        {"key": "CLAU_FOO_DIR", "frage": "Ordner", "art": "ordner",
                         "standard": self.t + "/proj"},
                        {"key": "CLAU_FOO_TEXT", "frage": "Text", "art": "text", "standard": "hallo"},
                    ],
                    konfig=["CLAU_FOO_DIR", "CLAU_FOO_TEXT"])
        os.makedirs(self.t + "/proj")
        r = aufruf(self.env, "einrichten", "foo",
                   "--setze", "CLAU_FOO_DIR=" + self.t + "/proj",
                   "--setze", "CLAU_FOO_TEXT=hallo")
        self.assertEqual(r.returncode, 0, r.stderr)
        pfad = self.conf_pfad("foo")
        self.assertTrue(os.path.isfile(pfad), "conf fehlt")
        self.assertEqual(rechtes(pfad), 0o600, "conf nicht 600")
        with open(pfad) as f: inhalt=f.read()
        self.assertIn("CLAU_FOO_DIR=" + self.t + "/proj", inhalt)
        self.assertIn("CLAU_FOO_TEXT=hallo", inhalt)
        # Plugin ist danach noch aus → Hinweis zum Einschalten
        self.assertIn("clau --plugin-on foo", r.stdout)

    # ── geheim-Isolation ─────────────────────────────────────────────────────

    def test_geheim_landet_nur_in_eigener_600_datei(self):
        self.plugin("bar",
                    einrichtung=[
                        {"key": "CLAU_BAR_TOKEN", "frage": "Token", "art": "geheim", "standard": ""},
                        {"key": "CLAU_BAR_DIR", "frage": "Ordner", "art": "ordner",
                         "standard": self.t + "/d"},
                    ],
                    konfig=["CLAU_BAR_TOKEN", "CLAU_BAR_DIR"])
        os.makedirs(self.t + "/d")
        r = aufruf(self.env, "einrichten", "bar",
                   "--setze", "CLAU_BAR_TOKEN=geheimer-wert",
                   "--setze", "CLAU_BAR_DIR=" + self.t + "/d")
        self.assertEqual(r.returncode, 0, r.stderr)
        # geheim in eigener Datei mit 600
        gp = self.geheim_pfad("bar", "CLAU_BAR_TOKEN")
        self.assertTrue(os.path.isfile(gp), "geheim-Datei fehlt")
        self.assertEqual(rechtes(gp), 0o600, "geheim-Datei nicht 600")
        with open(gp) as f: self.assertEqual(f.read().strip(), "geheimer-wert")
        # NICHT in der conf
        with open(self.conf_pfad("bar")) as f: inhalt=f.read()
        self.assertNotIn("geheimer-wert", inhalt, "geheim in conf!")
        self.assertNotIn("CLAU_BAR_TOKEN", inhalt, "geheim-Key in conf!")
        # NICHT in der stdout-Ausgabe
        self.assertNotIn("geheimer-wert", r.stdout)

    # ── Ordner-Prüfung / Anlegen ─────────────────────────────────────────────

    def test_werteliste_lehnt_ungueltigen_wert_ab(self):
        """Feld mit "werte" (z. B. Rollen-Harness): 129 statt claude|pi wird abgelehnt, nichts gespeichert."""
        self.plugin("wl", konfig=["CLAU_WL_H"], einrichtung=[
            {"key": "CLAU_WL_H", "frage": "Harness", "art": "text", "standard": "", "werte": ["claude", "pi"]}])
        r = aufruf(self.env, "einrichten", "wl", "--setze", "CLAU_WL_H=129")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("erlaubt: claude, pi", r.stderr)
        self.assertFalse(os.path.exists(self.cfg + "/clau/plugins/wl.conf"))
        for gut in ("pi", ""):
            r = aufruf(self.env, "einrichten", "wl", "--setze", "CLAU_WL_H=" + gut)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_rollen_harness_hat_werteliste(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("plugins_t", REPO + "/plugins.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _, ein = m._rollen_felder({"name": "x", "rollen": [{"name": "a"}]})
        h = [e for e in ein if e["key"].endswith("_HARNESS")][0]
        self.assertEqual(h["werte"], ["claude", "pi"])
        self.assertFalse(m._wert_erlaubt(h, "129"))
        self.assertTrue(m._wert_erlaubt(h, ""))

    def test_ordner_anlegen_wird_geschaffen(self):
        ziel = self.t + "/neu/unter"
        self.plugin("baz",
                    einrichtung=[
                        {"key": "CLAU_BAZ_DIR", "frage": "Ordner", "art": "ordner",
                         "standard": ziel, "anlegen": True},
                    ],
                    konfig=["CLAU_BAZ_DIR"])
        r = aufruf(self.env, "einrichten", "baz",
                   "--setze", "CLAU_BAZ_DIR=" + ziel)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isdir(ziel), "Ordner wurde nicht angelegt")

    def test_ordner_fehlt_ohne_anlegen_fehler(self):
        ziel = self.t + "/existiert-nicht"
        self.plugin("qux",
                    einrichtung=[
                        {"key": "CLAU_QUX_DIR", "frage": "Ordner", "art": "ordner",
                         "standard": ziel},
                    ],
                    konfig=["CLAU_QUX_DIR"])
        r = aufruf(self.env, "einrichten", "qux",
                   "--setze", "CLAU_QUX_DIR=" + ziel)
        self.assertNotEqual(r.returncode, 0, "sollte fehlschlagen")

    # ── server liefert Werte aus Plugin-conf ─────────────────────────────────

    def test_server_liefert_werte_aus_plugin_conf(self):
        self.plugin("srv",
                    einrichtung=[
                        {"key": "CLAU_SRV_URL", "frage": "URL", "art": "text", "standard": ""},
                    ],
                    konfig=["CLAU_SRV_URL"])
        aufruf(self.env, "einrichten", "srv", "--setze", "CLAU_SRV_URL=http://test:1234")
        # server mit Schalter=1, aber OHNE CLAU_SRV_URL in pairs → kommt aus conf
        r = aufruf(self.env, "server", "srv", "CLAU_SRV=1")
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout.strip())
        self.assertEqual(d["env"].get("CLAU_SRV_URL"), "http://test:1234")

    def test_server_umgebung_ueberschreibt_conf(self):
        self.plugin("srv2",
                    einrichtung=[
                        {"key": "CLAU_SRV2_URL", "frage": "URL", "art": "text", "standard": ""},
                    ],
                    konfig=["CLAU_SRV2_URL"])
        aufruf(self.env, "einrichten", "srv2", "--setze", "CLAU_SRV2_URL=http://conf:1")
        r = aufruf(self.env, "server", "srv2", "CLAU_SRV2=1", "CLAU_SRV2_URL=http://env:2")
        d = json.loads(r.stdout.strip())
        self.assertEqual(d["env"]["CLAU_SRV2_URL"], "http://env:2")

    # ── Vertragsprüfung ──────────────────────────────────────────────────────

    def test_vertrag_lehnt_einrichtung_key_ohne_konfig(self):
        o = self.plugin("vertr",
                        einrichtung=[
                            {"key": "CLAU_VERTR_FEHLT", "frage": "x", "art": "text", "standard": ""},
                        ],
                        konfig=["CLAU_VERTR_ANDERES"])
        sys.path.insert(0, REPO)
        import plugins
        d, fehler = plugins.vertrag_pruefen(o)
        self.assertTrue(any("fehlt in konfig" in f for f in fehler),
                        "erwartet Fehler 'fehlt in konfig': %s" % fehler)

    def test_vertrag_lehnt_agent_md_ausserhalb(self):
        # agent.auftrag mit ../ → außerhalb des Ordners
        o = self.plg + "/au"
        os.makedirs(o)
        with open(o + "/au_mcp.py", "w") as f:
            f.write("#!/usr/bin/env python3\n")
        with open(o + "/plugin.json", "w") as f:
            json.dump({"name": "au", "titel": "au", "schalter": "CLAU_AU", "standard": "0",
                       "mcp": "au_mcp.py", "konfig": [], "dienst": None,
                       "agent": {"harness": "claude", "auftrag": "../au.md"}}, f)
        sys.path.insert(0, REPO)
        import plugins
        d, fehler = plugins.vertrag_pruefen(o)
        self.assertTrue(any("../" in f or "außerhalb" in f or "relativ" in f for f in fehler),
                        "erwartet Fehler bei agent.auftrag mit ../: %s" % fehler)

    # ── Agent-Trockenlauf ────────────────────────────────────────────────────

    def test_agent_trocken_baut_befehlszeile(self):
        arw = self.t + "/arbeit"
        os.makedirs(arw)
        o = self.plugin("agt",
                        einrichtung=[
                            {"key": "CLAU_AGT_DIR", "frage": "Ordner", "art": "ordner",
                             "standard": arw},
                        ],
                        agent={"harness": "claude", "modell": "owl:42",
                               "arbeitsordner": "CLAU_AGT_DIR", "auftrag": "agent.md"},
                        konfig=["CLAU_AGT_DIR"])
        # agent.md muss existieren
        with open(o + "/agent.md", "w") as f:
            f.write("# Test-Agent\n")
        aufruf(self.env, "einrichten", "agt", "--setze", "CLAU_AGT_DIR=" + arw)
        r = aufruf(self.env, "agent", "agt", "--trocken")
        self.assertEqual(r.returncode, 0, r.stderr)
        zeile = r.stdout.strip()
        self.assertTrue(zeile.startswith("cd " + arw + " &&"), "cd fehlt: " + zeile)
        self.assertIn("claude", zeile)
        self.assertIn("--mcp-config", zeile)
        self.assertIn("--strict-mcp-config", zeile)
        self.assertIn("--append-system-prompt-file", zeile)
        self.assertIn("agent.md", zeile)
        self.assertIn("--model", zeile)
        self.assertIn("owl:42", zeile)
        self.assertIn("--effort", zeile)

    def test_clau_plugin_agent_trocken(self):
        # Ganzer Weg über clau.sh (Argumente parsen unter set -u), nur Trockenlauf
        arw = self.t + "/arbeit3"
        os.makedirs(arw)
        o = self.plugin("agt3",
                        einrichtung=[{"key": "CLAU_AGT3_DIR", "frage": "Ordner", "art": "ordner",
                                      "standard": arw}],
                        agent={"harness": "claude", "modell": "owl:7",
                               "arbeitsordner": "CLAU_AGT3_DIR", "auftrag": "agent.md"},
                        konfig=["CLAU_AGT3_DIR"])
        with open(o + "/agent.md", "w") as f:
            f.write("# Test\n")
        aufruf(self.env, "einrichten", "agt3", "--setze", "CLAU_AGT3_DIR=" + arw,
               "--setze", "CLAU_AGT3_AGENT_EFFORT=low")
        env = dict(self.env, CLAU_PLUGIN_AGENT_TROCKEN="1", CLAU_OFFLINE="1", CLAU_SKIP_SETUP="1")
        r = subprocess.run(["bash", REPO + "/clau.sh", "--plugin-agent", "agt3"], cwd=self.t, env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-600:])
        self.assertIn("owl:7", r.stdout)
        self.assertIn("low", r.stdout)

    def test_agent_modell_ueberschreibung(self):
        arw = self.t + "/arbeit2"
        os.makedirs(arw)
        o = self.plugin("agt2",
                        einrichtung=[
                            {"key": "CLAU_AGT2_DIR", "frage": "Ordner", "art": "ordner",
                             "standard": arw},
                        ],
                        agent={"harness": "claude", "modell": "owl:1",
                               "arbeitsordner": "CLAU_AGT2_DIR", "auftrag": "agent.md"},
                        konfig=["CLAU_AGT2_DIR"])
        with open(o + "/agent.md", "w") as f:
            f.write("# Test\n")
        aufruf(self.env, "einrichten", "agt2", "--setze", "CLAU_AGT2_DIR=" + arw)
        r = aufruf(self.env, "agent", "agt2", "-m", "owl:99", "--trocken")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("owl:99", r.stdout)
        self.assertNotIn("owl:1", r.stdout)

    def test_agent_harness_fehler(self):
        o = self.plugin("pih",
                        agent={"harness": "pi", "arbeitsordner": "", "auftrag": ""},
                        konfig=[])
        r = aufruf(self.env, "agent", "pih", "--trocken")
        self.assertNotEqual(r.returncode, 0, "sollte fehlschlagen bei Harness pi")
        self.assertIn("Fehler", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
