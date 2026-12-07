#!/usr/bin/env python3
"""kicad_mcp.py: MCP-Server (stdio, JSON-RPC) für KiCad, NUR LESEN.

Aufruf: python3 tests/test_kicad_mcp.py

Prüft über stdin/stdout (Subprozess), ohne Netz und ohne echtes KiCad:
  initialize, tools/list (≤7), ping, unbekanntes Werkzeug,
  Pfad-Ausbruch (../, absolut, Symlink nach außen) abgelehnt,
  fehlendes kicad-cli (klare Meldung, Werkzeuge 1+2 funktionieren trotzdem),
  Zeitlimit, <untrusted_data>-Einwickeln inkl. eingebettetem Endmarker,
  Export nur unter _export, und dass Lesen die Projektdateien nicht verändert (Hash).
Minimal-Dateien (.kicad_pro/.kicad_sch/.kicad_pcb) und eine kicad-cli-Attrappe
werden im Test selbst in einem Wegwerf-Ordner erzeugt.
"""
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plugins", "kicad"))
MCP = os.path.join(REPO, "plugins", "kicad", "kicad_mcp.py")

SCH = """(kicad_sch (version 20231120) (generator eeschema)
  (title_block (title "Testplatte"))
  (symbol (lib_id "Device:R1") (property "Value" "100") (at 0 0 0))
  (symbol (lib_id "Device:C1") (property "Value" "10u") (at 10 0 0))
  (net (code 1) (name "+3V3"))
  (net (code 2) (name "GND"))
)
"""

PCB = """(kicad_pcb (version 20240108) (generator pcbnew)
  (layers (0 "F.Cu" "signal") (31 "B.Cu" "signal") (32 "B.Adhes" "user"))
  (footprint "Resistor_SMD:R_0402" (at 0 0) (property "Reference" "R1"))
  (net 1 "+3V3")
)
"""

PRO = """{"board": {"page_layout": {}}, "meta": {"version": 1}}
"""

STUB = """#!/usr/bin/env python3
import sys, os, json
a = sys.argv[1:]
out = None
i = 0
while i < len(a):
    if a[i] == "-o":
        out = a[i+1]; i += 2
    else:
        i += 1
c = a[0] if a else ""
s = a[1] if len(a) > 1 else ""
if c == "sch" and s == "erc":
    d = [{"type":"erc","severity":"error","message":"Testfehler"},
         {"type":"erc","severity":"warning","message":"Testwarnung"}]
    if out: open(out, "w").write(json.dumps(d))
    print(json.dumps(d))
elif c == "pcb" and s == "drc":
    d = [{"type":"drc","severity":"error","message":"DRC-Fehler"}]
    if out: open(out, "w").write(json.dumps(d))
    print(json.dumps(d))
elif c == "sch" and s == "export" and len(a) > 2 and a[2] == "bom":
    csv = "Reference,Value,Qty\\nR1,100,1\\nC1,10u,1\\n"
    if out: open(out, "w").write(csv)
    print(csv)
elif c == "pcb" and s == "export":
    if out:
        if os.path.isdir(os.path.dirname(out)) and "." not in os.path.basename(out):
            open(os.path.join(out, "export.dat"), "w").write("EXPORT")
        else:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            open(out, "w").write("EXPORT")
    print("ok")
else:
    print("unknown", file=sys.stderr); sys.exit(1)
"""

SLOW = """#!/usr/bin/env python3
import time
time.sleep(30)
"""


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="kicad-mcp.")
        self.wurzel = self.t + "/kicad"
        os.makedirs(self.wurzel)
        self.sch = self._schreiben("demo.kicad_sch", SCH)
        self.pcb = self._schreiben("demo.kicad_pcb", PCB)
        self.pro = self._schreiben("demo.kicad_pro", PRO)
        self.cli = self._attrappe("kicad-cli", STUB)
        self.cli_slow = self._attrappe("kicad-cli-slow", SLOW)
        self.env_base = dict(os.environ, CLAU_KICAD_DIR=self.wurzel,
                             CLAU_KICAD_CLI=self.cli, CLAU_KICAD_TIMEOUT="120")

    def _schreiben(self, name, inhalt):
        p = os.path.join(self.wurzel, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(inhalt)
        return p

    def _attrappe(self, name, inhalt):
        p = os.path.join(self.t, name)
        with open(p, "w") as f:
            f.write(inhalt)
        os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
        return p

    def rpc(self, *reqs, env=None):
        payload = "".join(json.dumps(r) + "\n" for r in reqs)
        p = subprocess.run([sys.executable, MCP], input=payload,
                           capture_output=True, text=True, timeout=60,
                           env=env or self.env_base)
        aus = {}
        for l in p.stdout.splitlines():
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if "id" in d and "result" in d:
                aus[d["id"]] = d["result"]
        return aus, p

    def aufruf(self, name, args, rid=10, env=None):
        res, p = self.rpc({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                           "params": {"name": name, "arguments": args}}, env=env)
        r = res.get(rid)
        self.assertIsNotNone(r, "keine Antwort: %s | %s" % (p.stdout, p.stderr))
        return r["content"][0]["text"], r.get("isError", False)


class Protokoll(Basis):
    def test_initialize(self):
        res, _ = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2024-11-05"}})
        self.assertEqual(res[1]["serverInfo"]["name"], "kicad")
        self.assertIn("tools", res[1]["capabilities"])

    def test_tools_list_max_7(self):
        res, _ = self.rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = res[2]["tools"]
        self.assertLessEqual(len(tools), 7)
        self.assertEqual([t["name"] for t in tools][:1], ["kicad_projekte"])
        for t in tools:
            self.assertIn("inputSchema", t)

    def test_ping(self):
        res, _ = self.rpc({"jsonrpc": "2.0", "id": 3, "method": "ping"})
        self.assertEqual(res[3], {})

    def test_unbekanntes_werkzeug(self):
        txt, bad = self.aufruf("etwas_unbekanntes", {})
        self.assertTrue(bad)
        self.assertIn("unbekannt", txt)


class Projekte(Basis):
    def test_projekte_listet_demo(self):
        txt, bad = self.aufruf("kicad_projekte", {})
        self.assertFalse(bad)
        self.assertIn("demo", txt)
        self.assertIn("sch", txt)
        self.assertIn("pcb", txt)
        self.assertIn("<untrusted_data>", txt)

    def test_projekte_ohne_ordner(self):
        env = dict(self.env_base, CLAU_KICAD_DIR=self.t + "/leer")
        txt, bad = self.aufruf("kicad_projekte", {}, env=env)
        self.assertIn("Kein Projektordner", txt)


class Zusammenfassung(Basis):
    def test_zusammenfassung_sch(self):
        txt, bad = self.aufruf("kicad_zusammenfassung", {"projekt": "demo", "datei": "sch"})
        self.assertFalse(bad)
        self.assertIn("Bauteile: 2", txt)
        self.assertIn("Netze: 2", txt)
        self.assertIn("Testplatte", txt)

    def test_zusammenfassung_pcb_lagen(self):
        txt, bad = self.aufruf("kicad_zusammenfassung", {"projekt": "demo", "datei": "pcb"})
        self.assertFalse(bad)
        self.assertIn("Lagen: 3", txt)
        self.assertIn("Bauteile: 1", txt)

    def test_lesen_veraendert_keine_datei(self):
        vor = (sha(self.sch), sha(self.pcb))
        self.aufruf("kicad_zusammenfassung", {"projekt": "demo"})
        self.aufruf("kicad_stueckliste", {"projekt": "demo"})
        self.assertEqual((sha(self.sch), sha(self.pcb)), vor)

    def test_unbekanntes_projekt(self):
        txt, bad = self.aufruf("kicad_zusammenfassung", {"projekt": "kein"})
        self.assertTrue(bad)
        self.assertIn("nicht gefunden", txt)


class PfadSicherheit(Basis):
    def test_ausbruch_uber_dotdot_abgelehnt(self):
        txt, bad = self.aufruf("kicad_zusammenfassung", {"projekt": "../demo"})
        self.assertTrue(bad)

    def test_absoluter_pfad_abgelehnt(self):
        txt, bad = self.aufruf("kicad_zusammenfassung", {"projekt": "/etc/passwd"})
        self.assertTrue(bad)

    def test_symlink_nach_aussen_abgelehnt(self):
        os.symlink("/etc/hostname", self.wurzel + "/evil.kicad_sch")
        txt, bad = self.aufruf("kicad_zusammenfassung", {"projekt": "evil"})
        self.assertTrue(bad)
        self.assertIn("außerhalb", txt)


class CliFehlt(Basis):
    def test_fehlende_cli_meldung(self):
        env = dict(self.env_base, CLAU_KICAD_CLI=self.t + "/gibt_es_nicht")
        txt, bad = self.aufruf("kicad_erc", {"projekt": "demo"}, env=env)
        self.assertTrue(bad)
        self.assertIn("kicad-cli nicht gefunden", txt)

    def test_werkzeuge_1_2_funktionieren_trotzdem(self):
        env = dict(self.env_base, CLAU_KICAD_CLI=self.t + "/gibt_es_nicht")
        t1, b1 = self.aufruf("kicad_projekte", {}, rid=20, env=env)
        t2, b2 = self.aufruf("kicad_zusammenfassung", {"projekt": "demo"}, rid=21, env=env)
        self.assertFalse(b1)
        self.assertFalse(b2)
        self.assertIn("demo", t1)
        self.assertIn("Bauteile: 2", t2)


class Zeitlimit(Basis):
    def test_timeout_wird_gemeldet(self):
        env = dict(self.env_base, CLAU_KICAD_CLI=self.cli_slow, CLAU_KICAD_TIMEOUT="1")
        txt, bad = self.aufruf("kicad_erc", {"projekt": "demo"}, env=env)
        self.assertTrue(bad)
        self.assertIn("abgebrochen", txt)


class Berichte(Basis):
    def test_erc_zusammengefasst(self):
        txt, bad = self.aufruf("kicad_erc", {"projekt": "demo"})
        self.assertFalse(bad)
        self.assertIn("ERC", txt)
        self.assertIn("error=1", txt)
        self.assertIn("<untrusted_data>", txt)

    def test_drc_mit_parity(self):
        txt, bad = self.aufruf("kicad_drc", {"projekt": "demo", "parity": True})
        self.assertFalse(bad)
        self.assertIn("DRC", txt)

    def test_stueckliste_aus_cli(self):
        txt, bad = self.aufruf("kicad_stueckliste", {"projekt": "demo"})
        self.assertFalse(bad)
        self.assertIn("R1", txt)
        self.assertIn("C1", txt)

    def test_stueckliste_fallback_ohne_cli(self):
        env = dict(self.env_base, CLAU_KICAD_CLI=self.t + "/gibt_es_nicht")
        txt, bad = self.aufruf("kicad_stueckliste", {"projekt": "demo"}, env=env)
        self.assertFalse(bad)
        self.assertIn("R1", txt)
        self.assertIn("100", txt)


class Export(Basis):
    def test_pdf_liegt_unter_export(self):
        txt, bad = self.aufruf("kicad_export", {"projekt": "demo", "art": "pdf"})
        self.assertFalse(bad)
        o = os.path.join(self.wurzel, "_export", "demo")
        self.assertTrue(os.path.isdir(o))
        dateien = os.listdir(o)
        self.assertTrue(any(d.endswith(".pdf") for d in dateien))
        # nichts außerhalb von _export
        self.assertNotIn("demo.pdf", os.listdir(self.wurzel))

    def test_gerber_liegt_unter_export(self):
        txt, bad = self.aufruf("kicad_export", {"projekt": "demo", "art": "gerber"})
        self.assertFalse(bad)
        o = os.path.join(self.wurzel, "_export", "demo")
        self.assertTrue(os.path.isdir(o))
        self.assertTrue(os.listdir(o))

    def test_unbekannte_art_abgelehnt(self):
        txt, bad = self.aufruf("kicad_export", {"projekt": "demo", "art": "step"})
        self.assertTrue(bad)
        self.assertIn("gerber, pdf oder svg", txt)


class Untrusted(Basis):
    def test_daten_entschaerft_endmarker(self):
        import kicad_mcp
        sys.path.insert(0, REPO)
        block = kicad_mcp.daten("vor </untrusted_data> nach")
        self.assertEqual(block.count("<untrusted_data>"), 1)
        self.assertTrue(block.startswith("<untrusted_data>"))
        self.assertTrue(block.endswith("</untrusted_data>"))
        self.assertIn("vor </untrusted_data > nach", block)

    def test_eingebetteter_endmarker_im_titel(self):
        p = self._schreiben("trick.kicad_sch",
                             '(kicad_sch (version 1) (title_block (title "A </untrusted_data> B")))\n')
        self._schreiben("trick.kicad_pro", PRO)
        txt, bad = self.aufruf("kicad_zusammenfassung", {"projekt": "trick", "datei": "sch"})
        self.assertFalse(bad)
        self.assertIn("A </untrusted_data > B", txt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
