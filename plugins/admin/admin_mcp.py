#!/usr/bin/env python3
"""admin_mcp.py — MCP-Server (stdio, JSON-RPC): Admin, NUR LESEN / BERATEN.

Diagnose und Wissensbasis, wie Systeme eingerichtet werden (Optimierung,
Speichermanagement, Vorbereitung von clau mit allen Werkzeugen). Grundlage für
die Voraussetzungen der anderen Plugins. Stufe 2: rein lesend/beratend — es wird
nichts installiert, geändert oder ausgeführt.

Werkzeuge (hier 7):
  system_status             systemstatus.py messen und als Tabelle zeigen
  fehlende_voraussetzungen  für alle Harnesses/Plugins (anforderungen.json + "braucht") was fehlt
  rezept_suchen             Volltextsuche in der Wissensbasis (Markdown, SQLite FTS5)
  rezept_zeigen             ein Rezept ausgeben (in <untrusted_data>)
  diagnose                  Speicher/Swap/größte Prozesse/Platte/Docker/Dienste (nur lesen)
  vorschlag                 zu einem fehlenden Merkmal passende Rezepte + Befehle als TEXT (nichts ausführen)
  wg_status                 WireGuard-Schnittstellen/Peers zeigen (wg show all dump, nur lesen)

Kein Netz, keine Zusatzpakete — nur die Standardbibliothek. Gemeinsamer Repo-Code
(systemstatus) kommt über den Repo-Wurzel-Pfad. Datei-/CLI-Ausgaben sind Daten:
<untrusted_data>…</untrusted_data>, eingebettete Endmarker werden entschärft.
Der private Schlüssel aus 'wg show' wird verworfen und nie ausgegeben.

Konfiguration (Umgebung):
  CLAU_ADMIN_WISSEN   Ordner der Wissensbasis (Standard <repo>/plugins/admin/wissen)
  CLAU_ADMIN_INDEX    Ordner für den FTS5-Index (Standard: ~/.cache/clau/admin)
  CLAU_ADMIN_TIMEOUT  Zeitlimit für externe Abfragen in Sekunden (Standard 10)
  CLAU_ADMIN_WG_PRUEFEN  (optional) Liste "name=host:port", je TCP-Prüfung 3 s
                         (Standard leer — es wird sich nicht nach außen verbinden)
"""
import json
import os
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)
try:
    import systemstatus as ss
except Exception:  # noqa: BLE001 — Modul fehlt → Werkzeuge degradieren
    ss = None

WISSEN = os.environ.get("CLAU_ADMIN_WISSEN") or os.path.join(REPO, "plugins", "admin", "wissen")
INDEXDIR = os.environ.get("CLAU_ADMIN_INDEX") or os.path.join(
    os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "clau", "admin")
ZEIT = int(os.environ.get("CLAU_ADMIN_TIMEOUT") or 10)
PROTOKOLL_FALLBACK = "2024-11-05"
STR = {"type": "string"}
MAX_OUT = 4000
HINWEIS = "Ausführen nur nach Bestätigung, ggf. mit sudo-Sitzung (CLAU_SUDO)."

TOOLS = [
    ("system_status",
     "Systemstatus messen (systemstatus.py) und als Tabelle zeigen: CPU, RAM, Swap, Platte, Befehle, Dienste.",
     {}, []),
    ("fehlende_voraussetzungen",
     "Für alle Harnesses/Plugins (anforderungen.json + 'braucht') auflisten, welche Anforderungen fehlen.",
     {}, []),
    ("rezept_suchen",
     "Volltextsuche in der Wissensbasis (Markdown-Rezepte). Liefert Titel, Merkmal, System, Risiko, Auszug.",
     {"frage": STR}, ["frage"]),
    ("rezept_zeigen",
     "Ein Rezept der Wissensbasis ausgeben (Volltext, in <untrusted_data>).",
     {"name": STR}, ["name"]),
    ("diagnose",
     "Nur lesen: Speicher/Swap, größte Prozesse, Plattenplatz, laufende Docker-Container, fehlgeschlagene Dienste.",
     {}, []),
    ("vorschlag",
     "Zu einem fehlenden Merkmal die passenden Rezepte + Befehle als TEXT (nichts wird ausgeführt).",
     {"merkmal": STR}, ["merkmal"]),
    ("wg_status",
     "WireGuard zeigen (nur lesen): je Schnittstelle Name, Port, Peers; je Peer "
     "gekürzter öffentlicher Schlüssel, erlaubte IPs, Handshake-Alter, rx/tx. "
     "Der private Schlüssel wird verworfen. Optional Erreichbarkeit prüfen. "
     "quelle: auto (Std.), lokal oder api (clauski-api, für Rechner ohne eigenes WG).",
     {"quelle": {"type": "string", "enum": ["auto", "lokal", "api"]}}, []),
]


class FtsIndex:
    """FTS5-Index über die Wissensbasis-Rezepte; inkrementell über die Datei-Änderungszeit."""

    def __init__(self, wissen):
        self.wissen = wissen
        os.makedirs(INDEXDIR, exist_ok=True)
        self.db = sqlite3.connect(os.path.join(INDEXDIR, "wissen.sqlite"))
        self.db.execute("CREATE TABLE IF NOT EXISTS rezept "
                        "(name TEXT PRIMARY KEY, pfad TEXT, mtime REAL, titel TEXT, "
                        "merkmal TEXT, system TEXT, risiko TEXT, text TEXT)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS rezept_fts "
                        "USING fts5(name UNINDEXED, titel, text)")
        self.db.commit()

    def _dateien(self):
        aus = {}
        if not os.path.isdir(self.wissen):
            return aus
        for name in sorted(os.listdir(self.wissen)):
            if not name.endswith(".md") or name.startswith("_"):
                continue
            pfad = os.path.join(self.wissen, name)
            aus[name[:-3]] = (pfad, os.path.getmtime(pfad))
        return aus

    def _eintrag(self, name, pfad, mtime, roh):
        meta, body = parse_rezept(roh, name)
        fts_text = " ".join([meta["titel"], meta["merkmal"], meta["system"], body])
        self.db.execute("DELETE FROM rezept_fts WHERE name=?", (name,))
        self.db.execute("DELETE FROM rezept WHERE name=?", (name,))
        self.db.execute("INSERT INTO rezept VALUES (?,?,?,?,?,?,?,?)",
                        (name, pfad, mtime, meta["titel"], meta["merkmal"],
                         meta["system"], meta["risiko"], roh))
        self.db.execute("INSERT INTO rezept_fts (name, titel, text) VALUES (?,?,?)",
                        (name, meta["titel"], fts_text))

    def aktualisieren(self):
        dateien = self._dateien()
        alt = {r[0]: r[1] for r in self.db.execute("SELECT name, mtime FROM rezept")}
        for name, (pfad, mtime) in dateien.items():
            if alt.get(name) == mtime:
                continue
            with open(pfad, encoding="utf-8", errors="replace") as f:
                roh = f.read()
            self._eintrag(name, pfad, mtime, roh)
        for name in set(alt) - set(dateien):
            self.db.execute("DELETE FROM rezept_fts WHERE name=?", (name,))
            self.db.execute("DELETE FROM rezept WHERE name=?", (name,))
        self.db.commit()

    def alle(self):
        return [r for r in self.db.execute(
            "SELECT name, titel, merkmal, system, risiko FROM rezept ORDER BY name")]

    def suche(self, frage, n=5):
        match = _match(frage)
        if match is None:
            return []
        sql = ("SELECT r.name, r.titel, r.merkmal, r.system, r.risiko, "
               "snippet(rezept_fts, 2, '⟪', '⟫', ' … ', 14) AS auszug, "
               "bm25(rezept_fts) AS rang "
               "FROM rezept_fts JOIN rezept r ON r.name = rezept_fts.name "
               "WHERE rezept_fts MATCH ? ORDER BY rang LIMIT ?")
        aus = []
        for name, titel, merkmal, system, risiko, auszug, _rang in self.db.execute(sql, (match, n)):
            if not auszug:
                auszug = titel[:140]
            aus.append({"name": name, "titel": titel, "merkmal": merkmal,
                        "system": system, "risiko": risiko, "auszug": auszug})
        return aus

    def roh(self, name):
        row = self.db.execute("SELECT text FROM rezept WHERE name=?", (name,)).fetchone()
        return row[0] if row else None

    def schliessen(self):
        self.db.close()


_IDX = None


def _index():
    global _IDX
    if _IDX is None:
        _IDX = FtsIndex(WISSEN)
        _IDX.aktualisieren()
    return _IDX


def parse_rezept(roh, name):
    """Kopfzeilen (titel/merkmal/system/risiko) vor der ersten Leerzeile + Rest als Body."""
    meta = {"titel": "", "merkmal": "", "system": "", "risiko": ""}
    body = []
    kopf = True
    for line in roh.splitlines():
        if kopf:
            m = re.match(r"^(titel|merkmal|system|risiko):\s*(.*)$", line.strip())
            if m:
                meta[m.group(1)] = m.group(2).strip()
                continue
            if line.strip() == "":
                kopf = False
                continue
            kopf = False
        body.append(line)
    if not meta["titel"]:
        meta["titel"] = name
    return meta, "\n".join(body).strip()


def _match(frage):
    """Sicheren FTS5-MATCH-Ausdruck (Wörter als Phrasen, ODER-verknüpft)."""
    tokens = re.findall(r"[\w']+", frage or "", flags=re.UNICODE)
    gesehene, aus = set(), []
    for t in tokens:
        if t.lower() in gesehene:
            continue
        gesehene.add(t.lower())
        aus.append(t)
    if not aus:
        return None
    return " OR ".join('"' + t.replace('"', "") + '"' for t in aus)


def log(msg):
    print("[admin_mcp] %s" % msg, file=sys.stderr, flush=True)


def kürzen(text, maxl=MAX_OUT):
    text = (text or "").strip()
    if len(text) <= maxl:
        return text
    return text[:maxl] + "\n… [gekürzt, %d Zeichen gesamt]" % len(text)


def daten(text):
    """In <untrusted_data> einwickeln; eingebettete Endmarker entschärfen."""
    return "<untrusted_data>\n" + (text or "").replace("</untrusted_data>", "</untrusted_data >") + "\n</untrusted_data>"


def _merkmale():
    if ss is None:
        return None
    m = ss.laden()
    if m is None:
        m = ss.messen()
    return m


# --- Werkzeuge ----------------------------------------------------------------

def w_system_status(a):
    if ss is None:
        return "systemstatus-Modul nicht verfügbar", True
    m = _merkmale()
    return daten(ss.tabelle(m)), False


def w_fehlende(a):
    if ss is None:
        return "systemstatus-Modul nicht verfügbar", True
    m = _merkmale()
    if m is None:
        return "Kein Systemstatus (einmal 'clau --systemstatus' ausführen).", True
    mappe = {}
    for name, lst in ss.anforderungen_laden().items():
        mappe[name] = lst
    plugins_dir = os.path.join(REPO, "plugins")
    if os.path.isdir(plugins_dir):
        for fo in sorted(os.listdir(plugins_dir)):
            pj = os.path.join(plugins_dir, fo, "plugin.json")
            if not os.path.isfile(pj):
                continue
            try:
                with open(pj, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and isinstance(d.get("braucht"), list):
                mappe[d.get("name", fo)] = d["braucht"]
    zeilen = []
    for name in sorted(mappe):
        fehlt = [x for x in mappe[name] if isinstance(x, str) and not ss.ausdruck_erfuellt(x, m)]
        zeilen.append("%-12s %s" % (name, "fehlt: " + ", ".join(fehlt) if fehlt else "ok"))
    return daten("Voraussetzungen (aus Systemstatus):\n" + "\n".join(zeilen)), False


def w_rezept_suchen(a):
    frage = (a.get("frage") or "").strip()
    if not frage:
        return "keine Suchfrage übergeben", True
    idx = _index()
    treffer = idx.suche(frage, n=5)
    if not treffer:
        return "nichts gefunden für: %s" % frage, False
    zeilen = []
    for t in treffer:
        zeilen.append("- %s  [merkmal: %s | system: %s | risiko: %s]\n    %s"
                      % (t["titel"], t["merkmal"] or "?", t["system"] or "?",
                         t["risiko"] or "?", t["auszug"]))
    return daten("Treffer für '%s':\n%s" % (frage, "\n".join(zeilen))), False


def w_rezept_zeigen(a):
    name = (a.get("name") or "").strip()
    if not name:
        return "kein Rezeptname übergeben", True
    idx = _index()
    roh = idx.roh(name)
    if roh is None:
        # Fallback: Titel-Teilstring
        for r in idx.alle():
            if name.lower() in r[1].lower():
                roh = idx.roh(r[0])
                break
    if roh is None:
        return "Rezept nicht gefunden: %s" % name, True
    return daten(roh), False


def _lesen_befehl(cmd, zeit=ZEIT):
    """Externen Befehl nur lesend ausführen (Argumentliste, Zeitlimit, keine Shell)."""
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=zeit)
        return (r.stdout or r.stderr).strip()
    except subprocess.TimeoutExpired:
        return "(Zeitlimit %d s überschritten)" % zeit
    except OSError:
        return None


def w_diagnose(a):
    teile = []
    # Speicher/Swap
    mi = ss._meminfo() if ss else None
    if mi:
        teile.append("Speicher: gesamt %d MB, frei %d MB, Swap %d MB"
                     % (mi.get("MemTotal", 0) // 1024,
                        mi.get("MemAvailable", mi.get("MemFree", 0)) // 1024,
                        mi.get("SwapTotal", 0) // 1024))
    else:
        teile.append("Speicher: unbekannt")
    # Plattenplatz
    try:
        du = shutil.disk_usage(os.path.expanduser("~"))
        teile.append("Platte (Home): %d MB frei von %d MB" % (du.free // (1024 * 1024), du.total // (1024 * 1024)))
    except OSError:
        teile.append("Platte: unbekannt")
    # Größte Prozesse
    proz = _lesen_befehl(["ps", "-eo", "pid,comm,rss", "--sort=-rss", "--no-headers"], zeit=ZEIT)
    if proz is not None:
        teile.append("Größte Prozesse (PID, Name, RSS kB):\n" + daten(kürzen("\n".join(proz.splitlines()[:8]))))
    # Docker-Container
    docker = _lesen_befehl(["docker", "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}"], zeit=ZEIT)
    if docker is None:
        teile.append("Docker: nicht verfügbar oder kein Daemon")
    elif docker.strip():
        teile.append("Laufende Docker-Container:\n" + daten(kürzen(docker)))
    else:
        teile.append("Docker: kein laufender Container")
    # Dienste (fehlgeschlagene)
    diene = _lesen_befehl(["systemctl", "list-units", "--type=service", "--state=failed", "--no-legend"], zeit=ZEIT)
    if diene is None:
        teile.append("Dienste: systemctl nicht verfügbar")
    elif diene.strip():
        teile.append("Fehlgeschlagene Dienste:\n" + daten(kürzen(diene)))
    else:
        teile.append("Dienste: keine fehlgeschlagenen")
    return "\n\n".join(teile), False


def w_vorschlag(a):
    merkmal = (a.get("merkmal") or "").strip()
    if not merkmal:
        return "kein Merkmal übergeben", True
    idx = _index()
    treffer = [r for r in idx.alle() if merkmal in (r[2] or "").split()]
    if not treffer:
        return ("Kein Rezept für Merkmal '%s' in der Wissensbasis.\n%s" % (merkmal, HINWEIS)), False
    teile = ["Vorschlag für fehlendes Merkmal '%s':" % merkmal]
    for r in treffer:
        roh = idx.roh(r[0]) or ""
        teile.append("\n— %s (system: %s, risiko: %s) —\n%s"
                     % (r[1], r[3] or "?", r[4] or "?", daten(kürzen(roh))))
    teile.append("\n" + HINWEIS)
    return "\n".join(teile), False


def _key_kurz(key):
    key = (key or "").strip()
    if not key:
        return "?"
    return key[:8] + "…" if len(key) > 8 else key


def _tcp_pruefen(host, port, zeit=3.0):
    try:
        port = int(port)
    except (ValueError, TypeError):
        return False
    try:
        with socket.create_connection((host, port), timeout=zeit):
            return True
    except OSError:
        return False


def _wg_show():
    """'wg show all dump' lesen (sudo -n bevorzugt, sonst ohne). None wenn nicht lesbar."""
    if not shutil.which("wg"):
        return None
    basis = ["wg", "show", "all", "dump"]
    vorw = (["sudo", "-n"] + basis) if shutil.which("sudo") else None
    for cmd in ([vorw, basis] if vorw else [basis]):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=ZEIT)
        except (subprocess.TimeoutExpired, OSError):
            continue
        if r.returncode == 0 and (r.stdout or "").strip():
            return r.stdout.strip()
    return None


def _alter_txt(epoch):
    """Handshake-Alter in Sekunden (Epoch) -> kurzer Text ('nie' bei 0/None)."""
    try:
        s = int(epoch)
    except (ValueError, TypeError):
        return None
    if s <= 0:
        return "nie"
    alt = max(0, int(time.time()) - s)
    if alt < 60:
        return "%d s" % alt
    if alt < 3600:
        return "%d min" % (alt // 60)
    if alt < 86400:
        return "%d h" % (alt // 3600)
    return "%d d" % (alt // 86400)


def _wg_parse(roh):
    """'wg show all dump' (tab-separiert) auswerten -> Liste Schnittstellen.

    Interface-Zeile hat 5 Felder (name, PRIVKEY, pubkey, listen port, fw mark);
    der private Schlüssel wird verworfen. Peer-Zeilen haben 9 Felder in fester
    Reihenfolge; Feld 2 ist der geheime Preshared Key und wird nie gelesen."""
    ifs = {}
    for line in (roh or "").splitlines():
        f = [x.strip() for x in line.split("\t")]
        if len(f) == 5:
            name = f[0]
            if name:
                if name not in ifs:
                    ifs[name] = {"name": name, "port": None, "peers": []}
                ifs[name]["port"] = None if f[3] == "(none)" else f[3]
        elif len(f) >= 8:
            name = f[0]
            if not name:
                continue
            if name not in ifs:
                ifs[name] = {"name": name, "port": None, "peers": []}
            # Feste Spalten (wg(8) dump): 1 pubkey, 2 PRESHARED KEY (geheim, wird übersprungen!),
            # 3 endpoint, 4 allowed-ips, 5 handshake, 6 rx, 7 tx, 8 keepalive
            def feld(k):
                v = f[k] if len(f) > k else ""
                return None if v in ("", "(none)", "0") and k != 4 else (v or None)
            ifs[name]["peers"].append({
                "key": f[1],
                "ips": None if f[4] in ("", "(none)") else f[4],
                "endpoint": feld(3),
                "handshake": feld(5) if (feld(5) or "").isdigit() else None,
                "rx": f[6] if f[6].isdigit() else None,
                "tx": f[7] if f[7].isdigit() else None,
            })
    return list(ifs.values())


def _wg_api_token():
    """Token aus CLAU_ADMIN_WG_API_TOKENDATEI lesen (nur bei Rechten 600).
    Liefert (token, fehler) — genau einer ist nicht-None."""
    pfad = os.environ.get("CLAU_ADMIN_WG_API_TOKENDATEI", "").strip()
    if not pfad:
        return None, "CLAU_ADMIN_WG_API_TOKENDATEI nicht gesetzt"
    if not os.path.isfile(pfad):
        return None, "Tokendatei nicht gefunden: %s" % pfad
    modus = os.stat(pfad).st_mode
    if modus & (stat.S_IRGRP | stat.S_IROTH | stat.S_IWGRP | stat.S_IWOTH | stat.S_IXGRP | stat.S_IXOTH):
        return None, "Tokendatei hat zu offene Rechte (600 erforderlich): %s" % pfad
    try:
        with open(pfad, encoding="utf-8") as f:
            tok = f.read().strip()
    except OSError as e:
        return None, "Tokendatei nicht lesbar: %s" % e
    if not tok:
        return None, "Tokendatei ist leer"
    return tok, None


_API_MAX = 1_000_000  # 1 MB


def _wg_api_get(url, token, zeit=8):
    """GET an url mit Bearer-Token; liefert (dict, fehler). Max. 1 MB Antwort."""
    if not url.startswith(("http://", "https://")):
        return None, "nur http/https erlaubt"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=zeit) as r:
            roh = r.read(_API_MAX + 1)
    except urllib.error.HTTPError as e:
        if e.code == 401 or e.code == 403:
            return None, "Token abgelehnt (HTTP %d)" % e.code
        return None, "API-Antwort HTTP %d" % e.code
    except urllib.error.URLError as e:
        return None, "API nicht erreichbar – WireGuard verbunden? (%s)" % e.reason
    except socket.timeout:
        return None, "API nicht erreichbar – Zeitlimit %d s überschritten" % zeit
    except OSError as e:
        return None, "API nicht erreichbar – WireGuard verbunden? (%s)" % e
    if len(roh) > _API_MAX:
        return None, "API-Antwort zu groß (> 1 MB)"
    try:
        return json.loads(roh.decode("utf-8")), None
    except (ValueError, UnicodeDecodeError):
        return None, "API-Antwort ist kein gültiges JSON"


def _wg_api_status():
    """clauski-api abfragen: /api/status + /api/dns → (ifs_liste, fehler)."""
    basis = os.environ.get("CLAU_ADMIN_WG_API", "").strip().rstrip("/")
    if not basis:
        return None, "CLAU_ADMIN_WG_API nicht gesetzt"
    tok, fehler = _wg_api_token()
    if fehler:
        return None, fehler
    status, fehler = _wg_api_get(basis + "/api/status", tok)
    if fehler:
        return None, fehler
    dns, _ = _wg_api_get(basis + "/api/dns", tok)
    # IP → Name-Mappe aus DNS-Antwort
    ip_name = {}
    if isinstance(dns, dict):
        for gruppe in ("privat", "gast"):
            for eintrag in dns.get(gruppe) or []:
                if isinstance(eintrag, dict) and eintrag.get("ip") and eintrag.get("name"):
                    ip_name[eintrag["ip"]] = eintrag["name"]
    # Schnittstellen aus /api/status in internes Format bringen
    ifs = []
    for s in (status.get("schnittstellen") if isinstance(status, dict) else []) or []:
        if not isinstance(s, dict):
            continue
        peers = []
        for p in s.get("peers") or []:
            if not isinstance(p, dict):
                continue
            hs = p.get("handshake")
            peers.append({
                "key": p.get("public_key", ""),
                "endpoint": p.get("endpoint"),
                "ips": p.get("allowed_ips"),
                "handshake": int(hs) if isinstance(hs, (int, float)) and hs > 0 else None,
                "rx": str(p["rx"]) if isinstance(p.get("rx"), (int, float)) else None,
                "tx": str(p["tx"]) if isinstance(p.get("tx"), (int, float)) else None,
                "_name": ip_name.get(p.get("endpoint", "").split(":")[0], ""),
            })
        ifs.append({
            "name": s.get("name", "?"),
            "port": s.get("port"),
            "peers": peers,
        })
    return ifs, None


def _wg_format(ifs, quelle_text=""):
    """Interne Schnittstellen-Liste in Ausgabe-Text umwandeln."""
    teile = []
    if quelle_text:
        teile.append("Quelle: %s" % quelle_text)
        teile.append("")
    for ifd in ifs:
        n = len(ifd["peers"])
        teile.append("Schnittstelle %s (Port %s, %d Peer%s)"
                     % (ifd["name"], ifd["port"] or "?", n, "" if n == 1 else "s"))
        for p in ifd["peers"]:
            name_hint = " (%s)" % p["_name"] if p.get("_name") else ""
            teile.append("  Peer %s%s" % (_key_kurz(p["key"]), name_hint))
            if p["endpoint"]:
                teile.append("    Endpoint: %s" % p["endpoint"])
            if p["ips"]:
                teile.append("    erlaubte IPs: %s" % p["ips"])
            if p["handshake"]:
                alt = _alter_txt(p["handshake"])
                teile.append("    Handshake: %s" % (alt or p["handshake"]))
            if p["rx"] or p["tx"]:
                teile.append("    rx: %s  tx: %s" % (p["rx"] or "?", p["tx"] or "?"))
    return "\n".join(teile)


def w_wg_status(a):
    quelle = (a.get("quelle") or "auto").strip().lower()
    if quelle not in ("auto", "lokal", "api"):
        return "unbekannte quelle: %s (auto, lokal oder api)" % quelle, True

    # lokal versuchen
    roh = None
    if quelle in ("auto", "lokal"):
        roh = _wg_show()

    if roh is not None:
        ifs = _wg_parse(roh)
        if ifs:
            for ifd in ifs:
                for p in ifd["peers"]:
                    p["_name"] = ""
            teile = [_wg_format(ifs, "lokal (wg show)")]
            pruefen = os.environ.get("CLAU_ADMIN_WG_PRUEFEN", "")
            if pruefen.strip():
                teile.append("")
                teile.append("Erreichbarkeit:")
                for eintrag in pruefen.split(","):
                    eintrag = eintrag.strip()
                    if not eintrag or "=" not in eintrag:
                        continue
                    name, ziel = eintrag.split("=", 1)
                    host, _, port = ziel.partition(":")
                    ok = _tcp_pruefen(host, port)
                    teile.append("  %s (%s): %s" % (name, ziel,
                                                    "erreichbar" if ok else "nicht erreichbar"))
            return daten("\n".join(teile)), False
        if quelle == "lokal":
            return "keine WireGuard-Schnittstellen gefunden", False

    # API versuchen
    if quelle in ("auto", "api"):
        ifs, fehler = _wg_api_status()
        if fehler:
            if quelle == "api":
                return "API-Fehler: %s" % fehler, True
            return "wg nicht verfügbar oder nicht ohne Passwort lesbar", False
        if not ifs:
            return "keine WireGuard-Schnittstellen gefunden (API)", False
        return daten(_wg_format(ifs, "clauski-api")), False

    return "wg nicht verfügbar oder nicht ohne Passwort lesbar", False


def run(name, a):
    if name == "system_status":
        return w_system_status(a)
    if name == "fehlende_voraussetzungen":
        return w_fehlende(a)
    if name == "rezept_suchen":
        return w_rezept_suchen(a)
    if name == "rezept_zeigen":
        return w_rezept_zeigen(a)
    if name == "diagnose":
        return w_diagnose(a)
    if name == "vorschlag":
        return w_vorschlag(a)
    if name == "wg_status":
        return w_wg_status(a)
    return "unbekannt: " + name, True


def handle(req):
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        proto = (req.get("params") or {}).get("protocolVersion") or PROTOKOLL_FALLBACK
        return {"protocolVersion": proto, "capabilities": {"tools": {}},
                "serverInfo": {"name": "admin", "version": "1.0.0"}}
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
    if method == "resources/list":
        return {"resources": []}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "prompts/list":
        return {"prompts": []}
    if method == "ping":
        return {}
    return None


def main():
    log("bereit → wissen=%s index=%s" % (WISSEN, INDEXDIR))
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        res = handle(req)
        if req.get("id") is None:
            continue   # Benachrichtigung: keine Antwort
        if res is None:
            # Unbekannte Methode (resources/list, prompts/list …): Fehler zurück, sonst wartet der Client ewig
            out = {"jsonrpc": "2.0", "id": req["id"],
                   "error": {"code": -32601, "message": "Methode nicht unterstützt: %s" % req.get("method")}}
        else:
            out = {"jsonrpc": "2.0", "id": req["id"], "result": res}
        print(json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
