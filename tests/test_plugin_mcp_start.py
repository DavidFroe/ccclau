#!/usr/bin/env python3
"""Plugin-MCPs beim Start: dauerhaft eingeschaltetes Plugin (clau --plugin-on) landet in der
MCP-Config, auch ohne Schalter in der Umgebung; Claude-Modelle bekommen --mcp-config am Ende
der Argumente. Lädt nur die Funktionen aus clau.sh, alles in Wegwerf-Ordnern.
Aufruf: python3 tests/test_plugin_mcp_start.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNKTIONEN = ["_plugins_liste", "_plugin_server_json", "_plugins_server_eintraege",
              "_plugins_alle_json", "_plugin_mcp_args", "_mit_plugin_mcp"]


def lade():
    # je Funktion ein eigenes sed (Bereiche dürfen sich nicht überlappen);
    # Einzeiler "name() { …; }" haben kein schließendes "}" am Zeilenanfang
    teile = []
    for f in FUNKTIONEN:
        teile.append('source <(sed -n "/^%s() {.*}$/p;/^%s() {$/,/^}/p" "$CLAU_DIR/clau.sh")' % (f, f))
    return "; ".join(teile)


class PluginMcpStart(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-mcpstart.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        pl = os.path.join(self.t, "pl")
        d = os.path.join(pl, "dauer")
        os.makedirs(d)
        with open(os.path.join(d, "plugin.json"), "w") as f:
            json.dump({"name": "dauer", "titel": "T", "schalter": "CLAU_DAUER", "standard": "0",
                       "mcp": "m.py", "konfig": []}, f)
        open(os.path.join(d, "m.py"), "w").close()
        self.env = {k: v for k, v in os.environ.items() if k != "CLAU_DAUER"}
        self.env.update(HOME=self.t, XDG_CONFIG_HOME=os.path.join(self.t, "cfg"),
                        CLAU_PLUGINS_USER=pl, CLAU_PLUGINS_DIR=os.path.join(self.t, "leer"),
                        CLAU_DIR=REPO)
        os.makedirs(self.env["CLAU_PLUGINS_DIR"])

    def bash(self, code, extra=None):
        env = dict(self.env, **(extra or {}))
        skript = 'PLUGINS_SCRIPT="$CLAU_DIR/plugins.py"; %s; %s' % (lade(), code)
        r = subprocess.run(["bash", "-c", skript], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def einschalten(self, wert):
        r = subprocess.run([sys.executable, REPO + "/plugins.py", "setze-aktiv", "dauer", wert],
                           env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_aus_ohne_zustand(self):
        self.assertEqual(self.bash("_plugins_alle_json").strip(), "{}")

    def test_dauerhaft_an_ohne_umgebung(self):
        self.einschalten("1")
        d = json.loads(self.bash("_plugins_alle_json"))
        self.assertIn("dauer", d)

    def test_umgebung_uebersteuert(self):
        self.einschalten("1")
        d = json.loads(self.bash("_plugins_alle_json", {"CLAU_DAUER": "0"}))
        self.assertNotIn("dauer", d)

    def test_mcp_config_am_ende(self):
        self.einschalten("1")
        out = self.bash('_mit_plugin_mcp --model sonnet "mein prompt"; '
                        'printf "%s\\n" "${CLAUDE_ARGS_MIT_PLUGINS[@]}"').splitlines()
        self.assertEqual(out[:3], ["--model", "sonnet", "mein prompt"])
        self.assertEqual(out[3], "--mcp-config")
        self.assertIn("dauer", json.loads(out[4])["mcpServers"])

    def test_ohne_plugin_unveraendert(self):
        out = self.bash('_mit_plugin_mcp --model sonnet; printf "%s\\n" "${CLAUDE_ARGS_MIT_PLUGINS[@]}"')
        self.assertEqual(out.splitlines(), ["--model", "sonnet"])


if __name__ == "__main__":
    unittest.main()
