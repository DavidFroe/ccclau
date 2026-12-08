#!/usr/bin/env python3
"""Randfälle Plugins und spawn-MCP (ohne Netz, Wegwerf-Ordner).   Aufruf: python3 tests/test_randfaelle.py

Prüft das *tatsächliche* Verhalten von plugins.py und clau_spawn_mcp.py an den Rändern.
Abweichungen vom Soll werden hier als Befund dokumentiert und in
tracker/berichte/randfaelle-2026-12-07.md gemeldet (Quellcode wird nicht geändert).
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGINS = os.path.join(REPO, "plugins.py")

# clau_spawn_mcp hat am Dateiende eine modulare `for line in sys.stdin`-Schleife
# (kein `if __name__ == "__main__"`). Beim Import sofort EOF setzen, sonst blockiert es.
_ALTES_STDIN = sys.stdin
sys.stdin = io.StringIO()
sys.path.insert(0, REPO)
import clau_spawn_mcp as spawn  # noqa: E402
sys.stdin = _ALTES_STDIN


def _pfad_in_ordner(pfad, ordner):
    """True, wenn der auflöste Pfad innerhalb von `ordner` liegt."""
    pfad = os.path.realpath(pfad)
    ordner = os.path.realpath(ordner)
    return pfad == ordner or pfad.startswith(ordner + os.sep)


class PluginsKaputt(unittest.TestCase):
    """plugins.py mit defekter plugin.json: kein Absturz, klare/leere Ausgabe."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="rf-plg.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.plg = os.path.join(self.t, "plg")
        os.makedirs(self.plg)
        # echte Benutzer-Plugins (~/.local/share/clau/plugins) und deren conf ausblenden
        self.env = dict(os.environ, CLAU_PLUGINS_DIR=self.plg, CLAU_PLUGINS_USER=self.t + "/plg-user",
                        XDG_CONFIG_HOME=self.t + "/cfg")

    def aufruf(self, *arg):
        r = subprocess.run([sys.executable, PLUGINS, *arg], env=self.env,
                           capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout, r.stderr

    def _json_schreiben(self, ordner, inhalt):
        o = os.path.join(self.plg, ordner)
        os.makedirs(o, exist_ok=True)
        with open(os.path.join(o, "plugin.json"), "w", encoding="utf-8") as f:
            f.write(inhalt)
        return o

    def test_ungueltiges_json_wird_ignoriert(self):
        self._json_schreiben("kaputt", "{ nicht json")
        rc, aus, _ = self.aufruf("list")
        self.assertEqual(rc, 0)
        self.assertEqual(aus.strip(), "")

    def test_json_kein_dict_wird_ignoriert(self):
        self._json_schreiben("liste", "[1, 2, 3]")
        rc, aus, _ = self.aufruf("list")
        self.assertEqual(rc, 0)
        self.assertEqual(aus.strip(), "")

    def test_fehlende_felder_werden_ignoriert(self):
        # kein "name" / kein "mcp" → Plugin wird übersprungen
        self._json_schreiben("noname", '{"titel":"x","mcp":"x.py"}')
        self._json_schreiben("nomcp", '{"name":"nomcp","titel":"x"}')
        rc, aus, _ = self.aufruf("list")
        self.assertEqual(rc, 0)
        self.assertEqual(aus.strip(), "")

    def test_mcp_auf_nicht_vorhandene_datei(self):
        # list zeigt das Plugin an, server (aktiv) liefert leer, weil Skript fehlt
        self._json_schreiben("nofile", json.dumps(
            {"name": "nofile", "titel": "t", "schalter": "CLAU_NF", "standard": "0",
             "mcp": "fehlt.py", "konfig": []}))
        rc, aus, _ = self.aufruf("list")
        self.assertEqual(rc, 0)
        self.assertIn("nofile", aus)
        rc, aus, _ = self.aufruf("server", "nofile", "CLAU_NF=1")
        self.assertEqual(rc, 0)
        self.assertEqual(aus.strip(), "")

    def test_name_ungleich_ordnername(self):
        # list zeigt den name-Feld-Wert; server wird über den name-Feld-Wert adressiert
        o = self._json_schreiben("ordner_a", json.dumps(
            {"name": "anderer_name", "titel": "t", "schalter": "CLAU_X", "standard": "0",
             "mcp": "anderer_mcp.py", "konfig": []}))
        open(os.path.join(o, "anderer_mcp.py"), "w").close()
        rc, aus, _ = self.aufruf("list")
        self.assertEqual(rc, 0)
        self.assertEqual(aus.strip().split("\t")[0], "anderer_name")
        rc, aus, _ = self.aufruf("server", "anderer_name", "CLAU_X=1")
        self.assertEqual(rc, 0)
        d = json.loads(aus)
        self.assertTrue(d["args"][0].endswith("anderer_mcp.py"))
        # Adressierung über den (falschen) Ordernamen liefert leer
        rc, aus, _ = self.aufruf("server", "ordner_a", "CLAU_X=1")
        self.assertEqual(rc, 0)
        self.assertEqual(aus.strip(), "")

    def test_pfad_trick_kein_absturz(self):
        # mcp zeigt zwei Ebenen nach oben → darf nicht abstürzen
        evil = os.path.join(self.t, "evil.py")
        open(evil, "w").write("#!/usr/bin/env python3\n")
        o = self._json_schreiben("ordner", json.dumps(
            {"name": "trick", "titel": "t", "schalter": "CLAU_TR", "standard": "0",
             "mcp": "../../evil.py", "konfig": []}))
        rc, aus, _ = self.aufruf("server", "trick", "CLAU_TR=1")
        self.assertEqual(rc, 0)

    def test_pfad_trick_wird_verworfen(self):
        """mcp-Pfade außerhalb von Plugin-Ordner/Repo-Wurzel werden nicht ausgegeben."""
        evil = os.path.join(self.t, "evil.py")
        open(evil, "w").write("#!/usr/bin/env python3\n")
        self._json_schreiben("ordner", json.dumps(
            {"name": "trick", "titel": "t", "schalter": "CLAU_TR", "standard": "0",
             "mcp": "../../evil.py", "konfig": []}))
        rc, aus, _ = self.aufruf("server", "trick", "CLAU_TR=1")
        self.assertEqual(rc, 0)
        self.assertEqual(aus.strip(), "")


class PluginsServer(unittest.TestCase):
    """plugins.py server: Schalter an/aus, doppelte Schlüssel, Sonderzeichen in Werten."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="rf-srv.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.plg = os.path.join(self.t, "plg")
        os.makedirs(os.path.join(self.plg, "foo"))
        with open(os.path.join(self.plg, "foo", "foo_mcp.py"), "w") as f:
            f.write("#!/usr/bin/env python3\n")
        with open(os.path.join(self.plg, "foo", "plugin.json"), "w") as f:
            json.dump({"name": "foo", "titel": "t", "schalter": "CLAU_FOO", "standard": "1",
                       "mcp": "foo_mcp.py", "konfig": ["CLAU_FOO_URL", "CLAU_FOO_MSG"]}, f)
        # echte Benutzer-Plugins (~/.local/share/clau/plugins) und deren conf ausblenden
        self.env = dict(os.environ, CLAU_PLUGINS_DIR=self.plg, CLAU_PLUGINS_USER=self.t + "/plg-user",
                        XDG_CONFIG_HOME=self.t + "/cfg")

    def aufruf(self, *arg):
        r = subprocess.run([sys.executable, PLUGINS, *arg], env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_schalter_an_aus(self):
        # standard=1 → ohne Wert aktiv
        self.assertTrue(json.loads(self.aufruf("server", "foo"))["args"])
        # CLAU_FOO=0 → deaktiv, leer
        self.assertEqual(self.aufruf("server", "foo", "CLAU_FOO=0").strip(), "")

    def test_doppelte_schluesselletzter_gewinnt(self):
        # gleicher Schlüssel zweimal → letzter Wert gewinnt (hier: aktiv)
        aus = self.aufruf("server", "foo", "CLAU_FOO=0", "CLAU_FOO=1")
        self.assertTrue(json.loads(aus)["args"])
        # umgekehrt → deaktiv
        self.assertEqual(self.aufruf("server", "foo", "CLAU_FOO=1", "CLAU_FOO=0").strip(), "")

    def test_werte_mit_leerzeichen_und_anfuehrungszeichen(self):
        aus = self.aufruf("server", "foo", "CLAU_FOO=1",
                          "CLAU_FOO_URL=http://x:1/a b", 'CLAU_FOO_MSG=sag "hallo"')
        d = json.loads(aus)
        self.assertEqual(d["env"]["CLAU_FOO_URL"], "http://x:1/a b")
        self.assertEqual(d["env"]["CLAU_FOO_MSG"], 'sag "hallo"')


class AgentenListe(unittest.TestCase):
    """spawn-MCP agenten_liste: leere Ordner, ohne Titel, kaputtes Frontmatter,
    große Datei, Nicht-UTF-8 → kein Absturz; `art` immer gesetzt."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="rf-agl.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.proj = os.path.join(self.t, "proj")
        for u in ("subagenten", "personas", os.path.join("tracker", "auftraege")):
            os.makedirs(os.path.join(self.proj, u))
        self._alt = os.environ.get("CLAU_SPAWN_DIR")
        os.environ["CLAU_SPAWN_DIR"] = self.proj
        self.addCleanup(self._restore_dir)

    def _restore_dir(self):
        if self._alt is None:
            os.environ.pop("CLAU_SPAWN_DIR", None)
        else:
            os.environ["CLAU_SPAWN_DIR"] = self._alt

    def _liste(self):
        return spawn.agenten_liste()

    def test_leere_ordner(self):
        self.assertEqual(self._liste(), [])

    def test_datei_ohne_titel(self):
        open(os.path.join(self.proj, "subagenten", "subagent_notitel.md"), "w").write(
            "Nur Text ohne ueberschrift.\nWeiter.\n")
        d = {a["name"]: a for a in self._liste()}
        self.assertIn("notitel", d)
        self.assertEqual(d["notitel"]["titel"], "")
        self.assertEqual(d["notitel"]["art"], "subagent")

    def test_frontmatter_kaputt(self):
        # Frontmatter wird aufgemacht, aber nie wieder geschlossen
        open(os.path.join(self.proj, "subagenten", "subagent_kaputt.md"), "w").write(
            "---\nmodell: owl:1\nkein_zu\n# Subagent: Kaputt\n\n## Ziel\nTest.\n")
        d = {a["name"]: a for a in self._liste()}
        self.assertIn("kaputt", d)
        self.assertEqual(d["kaputt"]["art"], "subagent")
        # kein Absturz, Titel wird trotzdem gefunden
        self.assertEqual(d["kaputt"]["titel"], "Subagent: Kaputt")

    def test_sehr_grosse_datei(self):
        with open(os.path.join(self.proj, "subagenten", "subagent_gross.md"), "w") as f:
            f.write("# Subagent: Gross\n\n## Ziel\nGroß.\n" + "x" * 2_000_000)
        d = {a["name"]: a for a in self._liste()}
        self.assertIn("gross", d)
        self.assertEqual(d["gross"]["kurz"], "Groß.")

    def test_nicht_utf8(self):
        with open(os.path.join(self.proj, "personas", "latin1.md"), "wb") as f:
            f.write(b"# Persona: Latin\n\nIch bin \xff\xfe hier.\n")
        d = {a["name"]: a for a in self._liste()}
        self.assertIn("latin1", d)
        self.assertEqual(d["latin1"]["art"], "persona")

    def test_art_immer_gesetzt(self):
        open(os.path.join(self.proj, "subagenten", "subagent_a.md"), "w").write("# A\n\n## Ziel\nZ.\n")
        open(os.path.join(self.proj, "personas", "p.md"), "w").write("# P\n\nSatz hier.\n")
        for a in self._liste():
            self.assertIn(a.get("art"), ("subagent", "persona", "vorlage"), str(a))


class StartArgumente(unittest.TestCase):
    """spawn-MCP starten: nur Argumentbau (nichts wirklich starten).
    Bösartige Agentennamen werden als Liste übergeben (keine Shell) und bleiben intakt."""

    def setUp(self):
        self.gesehen = []
        self._alt = spawn._clau
        spawn._clau = lambda *a, cwd=None: (self.gesehen.append(list(a)), ("", False))[1]
        self.addCleanup(setattr, spawn, "_clau", self._alt)

    def _baue(self, agent):
        self.gesehen.clear()
        txt, bad = spawn.run("starten", {"agent": agent, "auftrag": "x"})
        return self.gesehen[0]

    def test_bosartige_namen_bleiben_intakt(self):
        for name in ["; rm -rf /", "$(touch /tmp/rf_pwned)", "a b", "../escape", "a;b"]:
            cmd = self._baue(name)
            # Agentenname steht als eigenes Listenelement, ungebrochen
            self.assertIn(name, cmd)
            self.assertIn("--agent", cmd)
        # keine Shell-Effekte: keine Datei wurde angelegt
        self.assertFalse(os.path.exists("/tmp/rf_pwned"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
