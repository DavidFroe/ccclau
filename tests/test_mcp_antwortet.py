#!/usr/bin/env python3
"""Plugin-Vertrag: MCP-Server müssen auch resources/list und prompts/list beantworten
(nanobot wartet sonst beim Start ewig). Aufruf: python3 tests/test_mcp_antwortet.py"""
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import plugins  # noqa: E402

SCHWEIGT = '''import sys, json
for l in sys.stdin:
    r = json.loads(l)
    if r.get("method") in ("initialize", "tools/list"):
        print(json.dumps({"jsonrpc": "2.0", "id": r["id"], "result": {}}), flush=True)
'''
STARTET_NICHT = "import sys\nsys.exit(3)\n"


PING_FEHLER = r'''
import json, sys
for z in sys.stdin:
    r = json.loads(z)
    if r.get("id") is None:
        continue
    m = r["method"]
    res = {"initialize": {"protocolVersion": "2024-11-05", "capabilities": {}},
           "tools/list": {"tools": []}, "resources/list": {"resources": []}, "prompts/list": {"prompts": []}}.get(m)
    out = {"jsonrpc": "2.0", "id": r["id"]}
    out.update({"result": res} if res is not None else {"error": {"code": -32601, "message": "unbekannt"}})
    print(json.dumps(out), flush=True)
'''


class McpAntwortet(unittest.TestCase):
    def skript(self, text):
        t = tempfile.mkdtemp(prefix="clau-mcp.")
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        p = os.path.join(t, "x_mcp.py")
        with open(p, "w") as f:
            f.write(text)
        return p

    def test_schweigender_server_verletzt_vertrag(self):
        f = plugins.mcp_antwortet(self.skript(SCHWEIGT))
        self.assertEqual(len(f), 3)
        self.assertIn("resources/list", f[0])
        self.assertIn("prompts/list", f[1])
        self.assertIn("ping", f[2])

    def test_ohne_einrichtung_kein_urteil(self):
        self.assertEqual(plugins.mcp_antwortet(self.skript(STARTET_NICHT)), [])

    def test_ping_mit_fehler_verletzt_vertrag(self):
        f = plugins.mcp_antwortet(self.skript(PING_FEHLER))
        self.assertEqual(len(f), 1, f)
        self.assertIn("ping", f[0])

    def test_alle_mcp_skripte_im_repo(self):
        """Alle MCP-Server (Repo-Wurzel und plugins/) beantworten initialize, Listen und ping richtig –
        sonst scheitert im Telegram-Bot jeder Werkzeugaufruf (Fehler „unbekannt“ beim Sitzungsdienst)."""
        import glob
        skripte = glob.glob(os.path.join(REPO, "*_mcp.py")) + glob.glob(os.path.join(REPO, "plugins", "*", "*_mcp.py"))
        self.assertGreater(len(skripte), 5)
        for s in skripte:
            self.assertEqual(plugins.mcp_antwortet(s), [], os.path.relpath(s, REPO))

    def test_mitgelieferte_plugins_antworten(self):
        for n in ("admin", "brain", "overlord"):
            d = os.path.join(REPO, "plugins", n)
            mcp = plugins.vertrag_pruefen(d)[0]["mcp"]
            self.assertEqual(plugins.mcp_antwortet(os.path.join(d, mcp)), [], n)


if __name__ == "__main__":
    unittest.main()
