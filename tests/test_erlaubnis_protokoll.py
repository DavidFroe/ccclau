#!/usr/bin/env python3
"""Erlaubnis-Server als --permission-prompt-tool von Claude Code (tool_name + input → JSON allow/deny) und
Modellnamen der Plugin-Sitzung (owl:270 → OWL_MODEL=270, Claude Code bekommt den Platzhalter).
Gespielter Sitzungsdienst auf 127.0.0.1, kein Netz. Aufruf: python3 tests/test_erlaubnis_protokoll.py"""
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)


class Dienst(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        self.server.fragen.append(d)
        data = json.dumps({"antwort": self.server.antwort}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def erlaubnis(args, antwort="2", api=True):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Dienst)
    srv.fragen, srv.antwort = [], antwort
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env = dict(os.environ, CLAU_SITZUNG_MCP_ERLAUBT="kicad,kicad-copilot,pi_sub", CLAU_SITZUNG_ID="s1",
               CLAU_SITZUNGEN_API="http://127.0.0.1:%d" % (srv.server_address[1] if api else 9))
    zeilen = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
              {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "erlaubnis", "arguments": args}},
              {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}]
    r = subprocess.run([sys.executable, os.path.join(REPO, "sitzung_erlaubnis_mcp.py")], env=env, text=True,
                       input="".join(json.dumps(z) + "\n" for z in zeilen), capture_output=True, timeout=30)
    srv.shutdown()
    srv.server_close()
    antworten = {d["id"]: d["result"] for d in map(json.loads, r.stdout.splitlines())}
    res = antworten[2]
    return json.loads(res["content"][0]["text"]), res, srv.fragen, antworten[3]


class Protokoll(unittest.TestCase):
    def test_eigene_werkzeuge_ohne_rueckfrage(self):
        for name in ("mcp__kicad__kicad_projekt_anlegen", "mcp__kicad-copilot__create_doc", "mcp__pi_sub__pi_agent_starten"):
            urteil, res, fragen, _ = erlaubnis({"tool_name": name, "input": {"x": 1}, "tool_use_id": "t1"})
            self.assertEqual(urteil, {"behavior": "allow", "updatedInput": {"x": 1}}, name)
            self.assertFalse(res["isError"])
            self.assertEqual(fragen, [], "keine Rückfrage für eigene Werkzeuge")

    def test_fremdes_werkzeug_fragt_den_nutzer(self):
        urteil, _, fragen, _ = erlaubnis({"tool_name": "WebFetch", "input": {"url": "https://beispiel.de"}}, antwort="1) Erlauben")
        self.assertEqual(urteil["behavior"], "allow")
        self.assertEqual(urteil["updatedInput"], {"url": "https://beispiel.de"})
        self.assertIn("WebFetch", fragen[0]["frage"]["frage"])
        self.assertEqual(fragen[0]["frage"]["optionen"], ["1) Erlauben", "2) Ablehnen"])

    def test_ablehnen_und_fehler(self):
        self.assertEqual(erlaubnis({"tool_name": "Bash", "input": {}}, antwort="2")[0]["behavior"], "deny")
        self.assertEqual(erlaubnis({"tool_name": "Bash", "input": {}}, antwort="")[0]["behavior"], "deny")
        urteil = erlaubnis({"tool_name": "Bash", "input": {}}, api=False)[0]      # Dienst nicht erreichbar → ablehnen
        self.assertEqual(urteil["behavior"], "deny")
        # ein fremder Server mit ähnlichem Namen ist nicht „eigen“
        self.assertEqual(erlaubnis({"tool_name": "mcp__kicadx__a", "input": {}}, antwort="2")[0]["behavior"], "deny")

    def test_schema_ohne_pflichtfeld_frage(self):
        _, _, _, liste = erlaubnis({"tool_name": "mcp__kicad__x", "input": {}})
        schema = liste["tools"][0]["inputSchema"]
        self.assertEqual(schema["required"], [])
        self.assertIn("tool_name", schema["properties"])

    def test_normale_rueckfrage_bleibt(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, "sitzung_erlaubnis_mcp.py")], text=True, capture_output=True,
                           timeout=30, input=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                         "params": {"name": "erlaubnis", "arguments": {}}}) + "\n")
        res = json.loads(r.stdout.splitlines()[0])["result"]
        self.assertTrue(res["isError"])
        self.assertIn("'frage' fehlt", res["content"][0]["text"])


class Modellnamen(unittest.TestCase):
    def test_owl_id_und_platzhalter(self):
        import clau_sitzungen as cs
        self.assertEqual(cs.owl_id("owl:270"), "270")
        self.assertEqual(cs.owl_id("OWL:279"), "279")
        self.assertEqual(cs.owl_id("141"), "141")
        s = SimpleNamespace(d={"modell": "owl:270", "effort": "medium", "plugin": "kicad"})
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(cs, "kontext_fenster", return_value=0):
            os.environ.pop("CLAU_SITZUNGEN_CLAUDE", None)
            args = cs.claude_befehl(s, "/m.json", "/a.md")
            self.assertEqual(args[args.index("--model") + 1], "claude-sonnet-4-6")      # Proxy nimmt OWL_MODEL
            s.d["modell"] = "sonnet"
            args = cs.claude_befehl(s, "/m.json", "/a.md")
            self.assertEqual(args[args.index("--model") + 1], "sonnet")                 # Abo direkt
        with mock.patch.dict(os.environ, {"CLAU_SITZUNGEN_CLAUDE": "/bin/echo"}):
            s.d["modell"] = "owl:270"
            args = cs.claude_befehl(s, "/m.json", "/a.md")
            self.assertEqual(args[args.index("--model") + 1], "owl:270")                # Attrappe: unverändert

    def test_proxy_bekommt_nummer(self):
        import clau_sitzungen as cs
        gesehen = {}
        def popen(cmd, env=None, **k):
            gesehen.update(env)
            return SimpleNamespace(pid=1)
        with mock.patch.object(cs.subprocess, "Popen", side_effect=popen), \
                mock.patch.object(cs, "_global", side_effect=lambda k, d="": "http://qq.beispiel:7077" if k == "OWL_BASE_URL" else d), \
                mock.patch.object(cs, "PROXY_LOG_DIR", "/tmp"):
            proc, port = cs.proxy_starten("owl:270")
        self.assertEqual(gesehen["OWL_MODEL"], "270")

    def test_erlaubnis_kennt_alle_server(self):
        import clau_sitzungen as cs
        with mock.patch.object(cs, "_plugin_eintrag", return_value=None), mock.patch.object(cs, "pi_sub_server", return_value={"command": "x"}), \
                mock.patch.object(cs, "spawn_server", return_value=None):
            servers = cs.mcp_server_bauen("kicad", "s1")
        self.assertEqual(set(servers["clau_sitzung"]["env"]["CLAU_SITZUNG_MCP_ERLAUBT"].split(",")), {"pi_sub"})


if __name__ == "__main__":
    unittest.main()
