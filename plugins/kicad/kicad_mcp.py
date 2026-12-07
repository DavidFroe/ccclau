#!/usr/bin/env python3
"""kicad_mcp.py — MCP-Server (stdio, JSON-RPC): KiCad-Projekte NUR LESEN.

Werkzeuge (max. 7, hier 6):
  kicad_projekte        Projekte im Ordner auflisten (.kicad_pro) mit .kicad_sch/.kicad_pcb
  kicad_zusammenfassung eigener S-Expression-Leser: Bauteile/Netze/Lagen, Version, Titel
  kicad_erc             kicad-cli sch erc (JSON), kurz zusammengefasst
  kicad_drc             kicad-cli pcb drc (JSON, optional --schematic-parity)
  kicad_stueckliste     kicad-cli sch export bom als Tabelle (Fallback: Schaltplan lesen)
  kicad_export          Gerber/PDF/SVG nach CLAU_KICAD_DIR/_export (nie anderswohin)

Nur lesen: keine Schreibzugriffe auf .kicad_sch/.kicad_pcb/.kicad_pro, kein Netz,
keine IPC-API. Alle Pfade werden per realpath unter CLAU_KICAD_DIR eingesperrt.
Datei- und CLI-Ausgaben sind Daten: sie werden in <untrusted_data>…</untrusted_data>
eingewickelt, eingebettete Endmarker werden entschärft (wie brain/compile.py).

Konfiguration (Umgebung):
  CLAU_KICAD_DIR      Ordner mit den KiCad-Projekten (Standard ~/kicad)
  CLAU_KICAD_CLI      Pfad zu kicad-cli (Standard "kicad-cli")
  CLAU_KICAD_TIMEOUT  Zeitlimit für kicad-cli in Sekunden (Standard 120)
"""
import json
import os
import re
import shutil
import subprocess
import sys

WURZEL = os.environ.get("CLAU_KICAD_DIR") or os.path.expanduser("~/kicad")
CLI = os.environ.get("CLAU_KICAD_CLI") or "kicad-cli"
ZEIT = int(os.environ.get("CLAU_KICAD_TIMEOUT") or 120)
PROTOKOLL_FALLBACK = "2024-11-05"
STR = {"type": "string"}
MAX_OUT = 4000

TOOLS = [
    ("kicad_projekte",
     "KiCad-Projekte im Ordner auflisten (.kicad_pro) mit vorhandenen .kicad_sch/.kicad_pcb.",
     {}, []),
    ("kicad_zusammenfassung",
     "Schaltplan oder Platine lesen (eigener S-Expr-Leser, kein kicad-cli nötig): "
     "Anzahl Bauteile/Netze/Lagen, Versionsstempel, Titelblatt.",
     {"projekt": STR, "datei": STR}, ["projekt"]),
    ("kicad_erc",
     "ERC ausführen (kicad-cli sch erc, JSON-Bericht) und kurz zusammenfassen.",
     {"projekt": STR}, ["projekt"]),
    ("kicad_drc",
     "DRC ausführen (kicad-cli pcb drc, JSON; optional parity=--schematic-parity).",
     {"projekt": STR, "parity": {"type": "boolean"}}, ["projekt"]),
    ("kicad_stueckliste",
     "Stückliste (kicad-cli sch export bom) als Tabelle; ohne kicad-cli Fallback aus dem Schaltplan.",
     {"projekt": STR}, ["projekt"]),
    ("kicad_export",
     "Gerber/PDF/SVG nach CLAU_KICAD_DIR/_export/<projekt> exportieren (nur dorthin, nie anderswohin).",
     {"projekt": STR, "art": STR}, ["projekt", "art"]),
]


class CliFehlt(Exception):
    pass


class CliTimeout(Exception):
    pass


def log(msg):
    print("[kicad_mcp] %s" % msg, file=sys.stderr, flush=True)


# --- Sicherheit: Pfade unter WURZEL einsperren ---------------------------------

def einsperren(p):
    """realpath von p; muss == WURZEL oder darunter liegen. Sonst ValueError."""
    r = os.path.realpath(str(p))
    w = os.path.realpath(WURZEL)
    if r == w or r.startswith(w + os.sep):
        return r
    raise ValueError("Pfad liegt außerhalb von CLAU_KICAD_DIR")


def projekt_stem(name):
    """Projektname validieren (nur sichere Zeichen, kein Pfad)."""
    name = (name or "").strip()
    if not name:
        raise ValueError("kein Projektname übergeben")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        raise ValueError("ungültiger Projektname: %r" % name)
    return name


def projekt_dateien(name):
    """Liefert dict mit realen Pfaden pro/.sch/.pcb (Fehlende = None)."""
    stem = projekt_stem(name)
    aus = {}
    for ext, key in ((".kicad_pro", "pro"), (".kicad_sch", "sch"), (".kicad_pcb", "pcb")):
        pfad = os.path.join(WURZEL, stem + ext)
        try:
            r = einsperren(pfad)
        except ValueError:
            raise ValueError("Projekt liegt außerhalb von CLAU_KICAD_DIR")
        aus[key] = r if os.path.isfile(r) else None
    if not any(aus.values()):
        raise ValueError("Projekt nicht gefunden: %s" % stem)
    return aus


def export_ordner(name):
    """Ausgabeordner unter WURZEL/_export/<stem> (garantiert darunter)."""
    stem = projekt_stem(name)
    o = os.path.realpath(os.path.join(WURZEL, "_export", stem))
    w = os.path.realpath(os.path.join(WURZEL, "_export"))
    if not (o == w or o.startswith(w + os.sep)):
        raise ValueError("Export-Ordner liegt außerhalb von _export")
    os.makedirs(o, exist_ok=True)
    return o


# --- kicad-cli aufrufen (Argumentliste, Zeitlimit, keine Shell) ----------------

def cli(*args, zeit=ZEIT):
    """kicad-cli mit Argumentliste aufrufen → CompletedProcess. Wirft CliFehlt/CliTimeout."""
    if not shutil.which(CLI):
        raise CliFehlt("kicad-cli nicht gefunden (%s)" % CLI)
    try:
        return subprocess.run([CLI, *args], capture_output=True, text=True, timeout=zeit)
    except subprocess.TimeoutExpired:
        raise CliTimeout("kicad-cli nach %d s abgebrochen" % zeit)


def kürzen(text, maxl=MAX_OUT):
    text = (text or "").strip()
    if len(text) <= maxl:
        return text
    return text[:maxl] + "\n… [gekürzt, %d Zeichen gesamt]" % len(text)


def daten(text):
    """In <untrusted_data> einwickeln; eingebettete Endmarker entschärfen."""
    return "<untrusted_data>\n" + (text or "").replace("</untrusted_data>", "</untrusted_data >") + "\n</untrusted_data>"


# --- S-Expression-Leser (eigen, nur lesen) -------------------------------------

def tokenisieren(text):
    tok = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c == ";":
            while i < n and text[i] != "\n":
                i += 1
        elif c == "(":
            tok.append("("); i += 1
        elif c == ")":
            tok.append(")"); i += 1
        elif c == '"':
            i += 1
            buf = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    buf.append(text[i + 1]); i += 2
                else:
                    buf.append(text[i]); i += 1
            i += 1
            tok.append('"' + "".join(buf) + '"')
        else:
            buf = []
            while i < n and text[i] not in " \t\r\n()":
                buf.append(text[i]); i += 1
            tok.append("".join(buf))
    return tok


def baum(tokens):
    nodes = []
    pos = [0]

    def parse():
        if pos[0] >= len(tokens):
            return None
        t = tokens[pos[0]]
        if t == "(":
            pos[0] += 1
            node = []
            while pos[0] < len(tokens) and tokens[pos[0]] != ")":
                node.append(parse())
            if pos[0] < len(tokens):
                pos[0] += 1
            return node
        pos[0] += 1
        return t

    while pos[0] < len(tokens):
        nodes.append(parse())
    return nodes


def kinder(node, name=None):
    if not isinstance(node, list):
        return
    for c in node:
        if isinstance(c, list) and (name is None or (c and c[0] == name)):
            yield c


def wert(node, i):
    if isinstance(node, list) and i < len(node) and not isinstance(node[i], list):
        return node[i]
    return None


def streifen(w):
    if isinstance(w, str) and len(w) >= 2 and w[0] == '"' and w[-1] == '"':
        return w[1:-1]
    return w


def zähle(node, name):
    total = 0

    def walk(n):
        nonlocal total
        if isinstance(n, list):
            if n and n[0] == name:
                total += 1
            for c in n:
                walk(c)

    walk(node)
    return total


def lese_datei(pfad):
    with open(pfad, encoding="utf-8", errors="replace") as f:
        return f.read()


def zusammenfassung_roh(text, typ):
    nodes = baum(tokenisieren(text))
    root = nodes[0] if nodes else []
    if not isinstance(root, list):
        root = [root]
    version = generator = titel = ""
    for v in kinder(root, "version"):
        version = wert(v, 1) or ""
    for g in kinder(root, "generator"):
        generator = wert(g, 1) or ""
    for tb in kinder(root, "title_block"):
        for t in kinder(tb, "title"):
            if wert(t, 1):
                titel = wert(t, 1)
                break
    if typ == "sch":
        return {"bauteile": zähle(root, "symbol"), "netze": zähle(root, "net"),
                "lagen": None, "version": version, "generator": generator, "titel": titel}
    lagen = 0
    for l in kinder(root, "layers"):
        lagen = sum(1 for c in l if isinstance(c, list))
    return {"bauteile": zähle(root, "footprint"), "netze": zähle(root, "net"),
            "lagen": lagen, "version": version, "generator": generator, "titel": titel}


# --- Bericht-Zusammenfassung (ERC/DRC JSON, tolerant) --------------------------

def bericht_zählen(roh):
    try:
        d = json.loads(roh)
    except (ValueError, TypeError):
        return None
    eintraege = None
    if isinstance(d, list):
        eintraege = d
    elif isinstance(d, dict):
        for k in ("items", "errors", "violations", "results", "report"):
            if isinstance(d.get(k), list):
                eintraege = d[k]
                break
    if eintraege is None:
        return None
    sev = {}
    for e in eintraege:
        if isinstance(e, dict):
            s = e.get("severity") or e.get("type") or "unbekannt"
            sev[s] = sev.get(s, 0) + 1
    return sev, len(eintraege)


# --- Werkzeuge ----------------------------------------------------------------

def w_projekte(a):
    if not os.path.isdir(WURZEL):
        return "Kein Projektordner: %s (CLAU_KICAD_DIR setzen)" % WURZEL, False
    zeilen = []
    for eintrag in sorted(os.listdir(WURZEL)):
        if not eintrag.endswith(".kicad_pro"):
            continue
        stem = eintrag[:-len(".kicad_pro")]
        hat = []
        if os.path.isfile(os.path.join(WURZEL, stem + ".kicad_sch")):
            hat.append("sch")
        if os.path.isfile(os.path.join(WURZEL, stem + ".kicad_pcb")):
            hat.append("pcb")
        zeilen.append("- %s  [%s]" % (stem, ", ".join(hat) or "nur .kicad_pro"))
    if not zeilen:
        return "Keine .kicad_pro-Dateien in %s" % WURZEL, False
    return daten("Projekte in %s:\n%s" % (WURZEL, "\n".join(zeilen))), False


def w_zusammenfassung(a):
    d = projekt_dateien(a.get("projekt"))
    art = (a.get("datei") or "beide").strip().lower()
    teile = []
    for typ, pfad, label in (("sch", d["sch"], "Schaltplan"), ("pcb", d["pcb"], "Platine")):
        if art not in ("beide", typ) or not pfad:
            continue
        r = zusammenfassung_roh(lese_datei(pfad), typ)
        zeilen = ["%s (%s):" % (label, os.path.basename(pfad))]
        zeilen.append("  Bauteile: %d   Netze: %d" % (r["bauteile"], r["netze"]))
        if r["lagen"] is not None:
            zeilen.append("  Lagen: %d" % r["lagen"])
        zeilen.append("  Version: %s   Generator: %s" % (r["version"] or "?", r["generator"] or "?"))
        if r["titel"]:
            zeilen.append("  Titel: " + daten(r["titel"]))
        teile.append("\n".join(zeilen))
    if not teile:
        return "Keine .kicad_sch/.kicad_pcb für Projekt (datei=%s)" % art, True
    return "\n\n".join(teile), False


def _bericht_werkzeug(a, art, datei_key, cli_args):
    d = projekt_dateien(a.get("projekt"))
    datei = d[datei_key]
    if not datei:
        return "Keine %s-Datei für Projekt" % (".kicad_sch" if datei_key == "sch" else ".kicad_pcb"), True
    out = os.path.join(export_ordner(a.get("projekt")), art + ".json")
    args = list(cli_args) + [datei, "--format", "json", "-o", out]
    try:
        p = cli(*args)
    except CliFehlt as e:
        return str(e), True
    except CliTimeout as e:
        return str(e), True
    roh = ""
    if os.path.isfile(out):
        roh = lese_datei(out)
    if not roh.strip():
        roh = p.stdout or p.stderr
    z = bericht_zählen(roh)
    if z:
        sev, gesamt = z
        aufl = ", ".join("%s=%d" % (k, v) for k, v in sorted(sev.items())) or "keine"
        kopf = "%s: %d Einträge (%s)" % (art.upper(), gesamt, aufl)
    else:
        kopf = "%s: %d (rc=%d)" % (art.upper(), p.returncode, p.returncode)
    return "%s\n\n%s" % (kopf, daten(kürzen(roh))), False


def w_erc(a):
    return _bericht_werkzeug(a, "erc", "sch", ["sch", "erc"])


def w_drc(a):
    args = ["pcb", "drc"]
    if a.get("parity"):
        args.append("--schematic-parity")
    return _bericht_werkzeug(a, "drc", "pcb", args)


def w_stueckliste(a):
    d = projekt_dateien(a.get("projekt"))
    sch = d["sch"]
    if not sch:
        return "Kein .kicad_sch für Projekt", True
    out = os.path.join(export_ordner(a.get("projekt")), "bom.csv")
    try:
        p = cli("sch", "export", "bom", sch, "-o", out)
        if os.path.isfile(out) and os.path.getsize(out):
            roh = lese_datei(out)
            return "Stückliste (kicad-cli, %d Zeilen):\n%s" % (len(roh.splitlines()), daten(kürzen(roh))), False
        return "kicad-cli lief durch, aber keine BOM (%s)" % kürzen(p.stderr or p.stdout, 300), True
    except CliFehlt:
        pass  # Fallback: Bauteile direkt aus dem Schaltplan lesen
    # Fallback ohne kicad-cli: Ref/Value/lib_id aus den symbol-Knoten
    nodes = baum(tokenisieren(lese_datei(sch)))
    root = nodes[0] if nodes and isinstance(nodes[0], list) else []
    zeilen = ["Ref", "Wert", "lib_id"]
    for s in kinder(root, "symbol"):
        lib = ""
        ref = val = ""
        for c in kinder(s, "lib_id"):
            lib = streifen(wert(c, 1)) or ""
        for c in kinder(s, "property"):
            name = streifen(wert(c, 1))
            if name == "Reference":
                ref = streifen(wert(c, 2)) or ""
            elif name == "Value":
                val = streifen(wert(c, 2)) or ""
        zeilen.append("%s\t%s\t%s" % (ref, val, lib))
    if len(zeilen) == 1:
        return "Keine Bauteile im Schaltplan gefunden", False
    return "Stückliste (aus Schaltplan gelesen, kein kicad-cli):\n" + daten("\n".join(zeilen)), False


def w_export(a):
    art = (a.get("art") or "").strip().lower()
    if art not in ("gerber", "pdf", "svg"):
        return "art muss gerber, pdf oder svg sein", True
    d = projekt_dateien(a.get("projekt"))
    if not d["pcb"]:
        return "Kein .kicad_pcb für Projekt (Export braucht Platine)", True
    o = export_ordner(a.get("projekt"))
    stem = projekt_stem(a.get("projekt"))
    if art == "pdf":
        args = ["pcb", "export", "pdf", d["pcb"], "-o", os.path.join(o, stem + ".pdf")]
    else:
        args = ["pcb", "export", art, d["pcb"], "-o", o]
    try:
        p = cli(*args)
    except CliFehlt as e:
        return str(e), True
    except CliTimeout as e:
        return str(e), True
    if p.returncode != 0:
        return "kicad-cli Fehler (rc=%d): %s" % (p.returncode, kürzen(p.stderr or p.stdout, 500)), True
    neu = sorted(os.listdir(o))
    return "Export nach %s:\n%s" % (o, daten("\n".join(neu) if neu else "(keine Dateien)")), False


def run(name, a):
    if name == "kicad_projekte":
        return w_projekte(a)
    if name == "kicad_zusammenfassung":
        return w_zusammenfassung(a)
    if name == "kicad_erc":
        return w_erc(a)
    if name == "kicad_drc":
        return w_drc(a)
    if name == "kicad_stueckliste":
        return w_stueckliste(a)
    if name == "kicad_export":
        return w_export(a)
    return "unbekannt: " + name, True


def handle(req):
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        proto = (req.get("params") or {}).get("protocolVersion") or PROTOKOLL_FALLBACK
        return {"protocolVersion": proto, "capabilities": {"tools": {}},
                "serverInfo": {"name": "kicad", "version": "1.0.0"}}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": ds,
                           "inputSchema": {"type": "object", "properties": pr, "required": rq}}
                          for n, ds, pr, rq in TOOLS]}
    if method == "tools/call":
        params = req.get("params") or {}
        try:
            txt, bad = run(params.get("name"), params.get("arguments") or {})
        except Exception as e:  # noqa: BLE001
            txt, bad = "Fehler: %s" % e, True
        return {"content": [{"type": "text", "text": txt}], "isError": bad}
    if method == "ping":
        return {}
    return None


def main():
    log("bereit → %s (cli=%s)" % (WURZEL, CLI))
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        res = handle(req)
        if res is not None and req.get("id") is not None:
            print(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": res}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
