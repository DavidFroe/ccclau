#!/usr/bin/env python3
"""Plugin-Gerüst: plugins/<name>/plugin.json werden gelesen, im Menü x gelistet und beim Start eingehängt.   Aufruf: python3 tests/test_plugins.py

Läuft in einem Wegwerf-HOME mit dem echten clau.sh (Funktionen daraus herausgeschnitten, da clau.sh beim Einlesen startet).
Ein fiktives Plugin mit eigenem MCP-Skript prüft den generischen Pfad; das echte Paperless-Plugin prüft die Migration.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

# Funktionen, die für den MCP-Config-Pfad gebraucht werden (aus clau.sh herausschneiden)
FUNKTIONEN = ("_plugins_liste", "_plugin_server_json", "_plugins_server_eintraege", "_plugins_alle_json",
              "_owl_mcp_config", "_owl_mcp_config_base")

STUBS = """
team_active() { [[ "${_TEAM:-0}" == "1" ]]; }; team_pi_active() { false; }
_owl_activity_env() { :; }; effective_backend() { echo claude; }
_gitea_enabled() { false; }; _pi_sub_server_json() { :; }; _gitea_server_json() { :; }
_pi_team_server_json() { echo "{}"; }; team_exec_model() { echo 121; }; _spawn_server_json() { :; }; _a2a_server_json() { :; }
"""


def kopf():
    """Variablen und Funktionen aus dem echten clau.sh, ohne es zu starten."""
    with open(REPO + "/clau.sh", encoding="utf-8") as f:
        src = f.read().splitlines()
    teile = []
    start = next(i for i, z in enumerate(src) if z.startswith("PLUGINS_SCRIPT="))
    ende = next(i for i, z in enumerate(src) if z.startswith("CLAU_GLOBAL_CONF="))
    teile.append("\n".join(src[start:ende]))
    for name in FUNKTIONEN:
        a = next(i for i, z in enumerate(src) if z.startswith(name + "() {"))
        b = next(i for i in range(a, len(src)) if src[i] == "}")
        teile.append("\n".join(src[a:b + 1]))
    return ("set -euo pipefail\nCLAU_DIR=%r\n"
            "OWL_PROXY_SCRIPT=\"$CLAU_DIR/owl_proxy.py\"\n"
            "WEBSEARCH_MCP_SCRIPT=\"$CLAU_DIR/websearch_mcp.py\"\n"
            "MATLAB_MCP_SCRIPT=\"$CLAU_DIR/matlab_mcp.py\"\n"
            "SOLIDCRAFT_MCP_SCRIPT=\"$CLAU_DIR/solidcraft_mcp.py\"\n"
            "PICOGK_MCP_SCRIPT=\"$CLAU_DIR/picogk_mcp.py\"\n"
            "LLM_STATUS_MCP_SCRIPT=\"$CLAU_DIR/llm_status_mcp.py\"\n"
            "CLAU_TEAM_DIR=\"$CLAU_DIR/team\"\n"
            "PI_TEAM_MCP_SCRIPT=\"$CLAU_DIR/pi_team_mcp.py\"\n"
            "PI_SUB_MCP_SCRIPT=\"$CLAU_DIR/pi_sub_mcp.py\"\n"
            "GITEA_MGR_SCRIPT=\"$CLAU_DIR/gitea_mgr.py\"\n"
            "GITEA_MCP_SCRIPT=\"$CLAU_DIR/plugins/gitea/gitea_mcp.py\"\n"
            "CLAU_API_SCRIPT=\"$CLAU_DIR/clau_api.py\"\n"
            "CLAU_GUI_SCRIPT=\"$CLAU_DIR/clau_gui.py\"\n"
            "OWL_BASE_URL=\"${OWL_BASE_URL:-http://quiteque.example:7077}\"\n"
            "QQ_USER=\"${CLAU_QQ_USER:-ccclau}\"\n"
            % REPO) + "\n".join(teile) + "\n" + STUBS + "\n"


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-plugin.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.proj = self.t + "/proj"
        os.makedirs(self.proj)
        self.env = {"HOME": self.t, "PATH": os.environ["PATH"], "XDG_CONFIG_HOME": self.t + "/cfg", "LANG": "C.UTF-8",
                    "CLAU_PLUGINS_USER": self.t + "/plg-user"}

    def bash(self, skript, env=None):
        e = dict(self.env, **(env or {}))
        r = subprocess.run(["bash", "-c", kopf() + skript], cwd=self.proj, env=e, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return r.stdout

    def mcp(self, umgebung, env=None):
        """_owl_mcp_config ausführen und als dict zurückgeben."""
        aus = self.bash("export %s\n_owl_mcp_config" % umgebung, env=env)
        return json.loads(aus.strip().splitlines()[-1])

    def plugin_anlegen(self, name, schalter, konfig=(), ordner=None):
        """Ein Plugin-Ordner mit plugin.json und MCP-Skript (unter self.t, nicht im Repo)."""
        o = ordner or (self.t + "/plg/" + name)
        os.makedirs(o, exist_ok=True)
        with open(o + "/%s_mcp.py" % name, "w") as f:
            f.write("#!/usr/bin/env python3\nimport sys\n")
        with open(o + "/plugin.json", "w") as f:
            json.dump({"name": name, "titel": name, "schalter": schalter, "standard": "0",
                       "mcp": "%s_mcp.py" % name, "konfig": list(konfig), "dienst": None}, f)
        return o

    def env_plugins(self):
        """CLAU_PLUGINS_DIR auf einen Ordner zeigen, der die Plugins enthält."""
        return dict(self.env, CLAU_PLUGINS_DIR=self.t + "/plg")


class Helfe(unittest.TestCase):
    """plugins.py direkt (kein clau.sh)."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-plugin-h.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.plg = self.t + "/plg"
        os.makedirs(self.plg)
        # echte Benutzer-Plugins (~/.local/share/clau/plugins) und deren conf ausblenden
        self.env = dict(os.environ, CLAU_PLUGINS_DIR=self.plg, CLAU_PLUGINS_USER=self.t + "/plg-user",
                        XDG_CONFIG_HOME=self.t + "/cfg")

    def anlegen(self, name, schalter, konfig=()):
        o = self.plg + "/" + name
        os.makedirs(o, exist_ok=True)
        with open(o + "/%s_mcp.py" % name, "w") as f:
            f.write("#!/usr/bin/env python3\n")
        with open(o + "/plugin.json", "w") as f:
            json.dump({"name": name, "titel": name, "schalter": schalter, "standard": "0",
                       "mcp": "%s_mcp.py" % name, "konfig": list(konfig)}, f)

    def aufruf(self, *arg):
        r = subprocess.run([sys.executable, REPO + "/plugins.py", *arg], env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_liste_und_konfig(self):
        self.anlegen("foo", "CLAU_FOO", ["CLAU_FOO_URL"])
        zeilen = self.aufruf("list").strip().splitlines()
        self.assertEqual(len(zeilen), 1)
        name, titel, schalter, standard = zeilen[0].split("\t")
        self.assertEqual((name, schalter, standard), ("foo", "CLAU_FOO", "0"))
        self.assertEqual(self.aufruf("konfig", "foo").strip(), "CLAU_FOO_URL")

    def test_server_nur_wenn_aktiv_und_skript_da(self):
        self.anlegen("foo", "CLAU_FOO", ["CLAU_FOO_URL"])
        # inaktiv → leer
        self.assertEqual(self.aufruf("server", "foo", "CLAU_FOO=0").strip(), "")
        # aktiv → JSON mit Skript und Konfig-Wert
        d = json.loads(self.aufruf("server", "foo", "CLAU_FOO=1", "CLAU_FOO_URL=http://x:1"))
        self.assertTrue(d["args"][0].endswith("foo_mcp.py"))
        self.assertEqual(d["env"]["CLAU_FOO_URL"], "http://x:1")
        # Skript gelöscht → leer, auch wenn aktiv
        os.remove(self.plg + "/foo/foo_mcp.py")
        self.assertEqual(self.aufruf("server", "foo", "CLAU_FOO=1").strip(), "")

    def test_kaputte_plugin_json_wird_ignoriert(self):
        os.makedirs(self.plg + "/kaputt")
        with open(self.plg + "/kaputt/plugin.json", "w") as f:
            f.write("{ nicht json")
        self.assertEqual(self.aufruf("list").strip(), "")


class Einhaengen(Basis):
    """Generisches Plugin wird in der MCP-Config eingehängt, wenn der Schalter '1' ist."""

    def test_aktiv_wird_einhaengen(self):
        self.plugin_anlegen("foo", "CLAU_FOO", ["CLAU_FOO_URL"])
        d = self.mcp("CLAU_FOO=1 CLAU_FOO_URL=http://x:1 CLAU_WEBSEARCH=0", env=self.env_plugins())
        self.assertIn("foo", d["mcpServers"])
        self.assertTrue(d["mcpServers"]["foo"]["args"][0].endswith("foo_mcp.py"))
        self.assertEqual(d["mcpServers"]["foo"]["env"]["CLAU_FOO_URL"], "http://x:1")

    def test_inaktiv_kommt_nicht_dazu(self):
        self.plugin_anlegen("foo", "CLAU_FOO")
        d = self.mcp("CLAU_FOO=0 CLAU_WEBSEARCH=0", env=self.env_plugins())
        self.assertNotIn("foo", d["mcpServers"])

    def test_kommt_zu_bestehenden_servern_dazu(self):
        self.plugin_anlegen("foo", "CLAU_FOO")
        d = self.mcp("CLAU_FOO=1 CLAU_WEBSEARCH=1 CLAU_PAPERLESS=0", env=self.env_plugins())
        self.assertIn("websearch", d["mcpServers"])
        self.assertIn("foo", d["mcpServers"])


class Paperless(Basis):
    """Das echte Paperless-Plugin: alter Schalter CLAU_PAPERLESS=1 bindet den Server wie vorher ein."""

    def test_alt_schalter_bindet_paperless_ein(self):
        d = self.mcp("CLAU_PAPERLESS=1 CLAU_PAPERLESS_URL=http://p.test:8010 CLAU_WEBSEARCH=0")
        self.assertIn("paperless", d["mcpServers"])
        self.assertTrue(d["mcpServers"]["paperless"]["args"][0].endswith("plugins/paperless/paperless_mcp.py"))
        self.assertEqual(d["mcpServers"]["paperless"]["env"]["CLAU_PAPERLESS_URL"], "http://p.test:8010")

    def test_aus_bindet_nichts_ein(self):
        d = self.mcp("CLAU_PAPERLESS=0 CLAU_WEBSEARCH=0")
        self.assertNotIn("paperless", d["mcpServers"])

    def test_team_pfad_auch(self):
        d = self.mcp("_TEAM=1 CLAU_PAPERLESS=1 CLAU_PAPERLESS_URL=http://p.test:8010 CLAU_WEBSEARCH=0")
        self.assertIn("llm_status", d["mcpServers"])
        self.assertIn("paperless", d["mcpServers"])


class Matlab(Basis):
    """Das echte MATLAB-Plugin: alter Schalter CLAU_MATLAB=1 bindet den Server wie vorher ein."""

    def test_alt_schalter_bindet_matlab_ein(self):
        d = self.mcp("CLAU_MATLAB=1 CLAU_WEBSEARCH=0")
        self.assertIn("matlab", d["mcpServers"])
        self.assertTrue(d["mcpServers"]["matlab"]["args"][0].endswith("plugins/matlab/matlab_mcp.py"))

    def test_aus_bindet_nichts_ein(self):
        d = self.mcp("CLAU_MATLAB=0 CLAU_WEBSEARCH=0")
        self.assertNotIn("matlab", d["mcpServers"])


class Solidcraft(Basis):
    """Das echte SolidCraft-Plugin: alter Schalter CLAU_SOLIDCRAFT=1 bindet den Server wie vorher ein."""

    def test_alt_schalter_bindet_solidcraft_ein(self):
        d = self.mcp("CLAU_SOLIDCRAFT=1 CLAU_WEBSEARCH=0")
        self.assertIn("solidcraft", d["mcpServers"])
        self.assertTrue(d["mcpServers"]["solidcraft"]["args"][0].endswith("plugins/solidcraft/solidcraft_mcp.py"))

    def test_aus_bindet_nichts_ein(self):
        d = self.mcp("CLAU_SOLIDCRAFT=0 CLAU_WEBSEARCH=0")
        self.assertNotIn("solidcraft", d["mcpServers"])


class Picogk(Basis):
    """Das echte PicoGK-Plugin: alter Schalter CLAU_PICOGK=1 bindet den Server wie vorher ein."""

    def test_alt_schalter_bindet_picogk_ein(self):
        d = self.mcp("CLAU_PICOGK=1 CLAU_WEBSEARCH=0")
        self.assertIn("picogk", d["mcpServers"])
        self.assertTrue(d["mcpServers"]["picogk"]["args"][0].endswith("plugins/picogk/picogk_mcp.py"))

    def test_aus_bindet_nichts_ein(self):
        d = self.mcp("CLAU_PICOGK=0 CLAU_WEBSEARCH=0")
        self.assertNotIn("picogk", d["mcpServers"])


class Menu(Basis):
    """Menü x zeigt gefundene Plugins zusätzlich zu den festen Punkten, ohne Duplikate."""

    def menu_text(self, umgebung, env=None):
        skript = ("export %s\n" % umgebung +
                  "PLUGINS_MENU_FIXED=(CLAU_WEBSEARCH CLAU_PAPERLESS CLAU_MATLAB CLAU_SOLIDCRAFT CLAU_PICOGK CLAU_PI_SUB CLAU_GITEA_PROJECT)\n" +
                  "pn=8; while IFS=$'\\t' read -r pname ptitel pschalter pstandard; do "
                  "[[ -n \"$pname\" ]] || continue; pfixed=0; "
                  "for f in \"${PLUGINS_MENU_FIXED[@]}\"; do [[ \"$pschalter\" == \"$f\" ]] && pfixed=1; done; "
                  "[[ \"$pfixed\" -eq 1 ]] && continue; "
                  "echo \"MENÜPUNKT $pname ${!pschalter:-$pstandard}\"; pn=$((pn+1)); done < <(_plugins_liste)")
        return self.bash(skript, env=env)

    def test_neues_plugin_erscheint(self):
        self.plugin_anlegen("foo", "CLAU_FOO")
        out = self.menu_text("CLAU_FOO=1", env=self.env_plugins())
        self.assertIn("MENÜPUNKT foo 1", out)

    def test_paperless_kein_duplikat(self):
        # Paperless hat einen festen Punkt (CLAU_PAPERLESS) → darf nicht zusätzlich erscheinen
        out = self.menu_text("CLAU_PAPERLESS=1")
        self.assertNotIn("MENÜPUNKT paperless", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
