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
        self.assertEqual(len(f), 2)
        self.assertIn("resources/list", f[0])
        self.assertIn("prompts/list", f[1])

    def test_ohne_einrichtung_kein_urteil(self):
        self.assertEqual(plugins.mcp_antwortet(self.skript(STARTET_NICHT)), [])

    def test_mitgelieferte_plugins_antworten(self):
        for n in ("admin", "brain", "overlord"):
            d = os.path.join(REPO, "plugins", n)
            mcp = plugins.vertrag_pruefen(d)[0]["mcp"]
            self.assertEqual(plugins.mcp_antwortet(os.path.join(d, mcp)), [], n)


if __name__ == "__main__":
    unittest.main()
