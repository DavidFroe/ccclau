#!/usr/bin/env python3
"""Spawn-MCP: nach dem Start angelegte Presets gelten sofort (CLAU_SPAWN_PRESETS_LIVE=1); eingeschränkte Auswahl bleibt; presets-json trägt persona/slots."""
import json, os, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        os.makedirs(self.t + "/clau")
        self.cfg = self.t + "/clau/rollen.json"
        self.env = dict(os.environ, XDG_CONFIG_HOME=self.t, HOME=self.t)
        self.env.pop("CLAU_SPAWN_PRESETS_LIVE", None)

    def schreiben(self, namen, extra=None):
        pl = [dict({"name": n, "harness": "claude", "modell": "owl:141"}, **(extra or {})) for n in namen]
        json.dump({"subagent": {"presets": pl}}, open(self.cfg, "w"))

    def enum(self, env):
        p = subprocess.Popen([sys.executable, REPO + "/clau_spawn_mcp.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        def frage(i, m):
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": {}}) + "\n"); p.stdin.flush()
            return json.loads(p.stdout.readline())
        frage(1, "initialize")
        v1 = [t for t in frage(2, "tools/list")["result"]["tools"] if t["name"] == "starten"][0]["inputSchema"]["properties"]["preset"]["enum"]
        self.schreiben(["a", "b"])                                   # NACH dem Start ein Preset dazu
        v2 = [t for t in frage(3, "tools/list")["result"]["tools"] if t["name"] == "starten"][0]["inputSchema"]["properties"]["preset"]["enum"]
        p.stdin.close(); p.wait(timeout=10)
        return v1, v2

    def test_live_nachladen(self):
        self.schreiben(["a"])
        env = dict(self.env, CLAU_SPAWN_PRESETS_JSON=json.dumps({"a": {"harness": "claude", "modell": "owl:141"}}), CLAU_SPAWN_PRESETS_LIVE="1")
        v1, v2 = self.enum(env)
        self.assertEqual(v1, ["a"])
        self.assertEqual(sorted(v2), ["a", "b"])

    def test_eingeschraenkte_auswahl_bleibt(self):
        self.schreiben(["a"])
        env = dict(self.env, CLAU_SPAWN_PRESETS_JSON=json.dumps({"a": {"harness": "claude", "modell": "owl:141"}}))   # ohne LIVE
        v1, v2 = self.enum(env)
        self.assertEqual(v2, ["a"])

    def test_presets_json_hat_persona_und_slots(self):
        self.schreiben(["p"], {"persona": "007", "slots": "1"})
        r = subprocess.run([sys.executable, REPO + "/rollen.py", "presets-json"], capture_output=True, text=True, env=self.env)
        d = json.loads(r.stdout)["p"]
        self.assertEqual((d.get("persona"), d.get("slots")), ("007", "1"))


if __name__ == "__main__":
    unittest.main()
