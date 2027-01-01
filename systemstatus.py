#!/usr/bin/env python3
"""systemstatus.py — Systemspezifikation erfassen (Stufe 1: Statusdatei).

Ermittelt Merkmale dieses Rechners (CPU-Flags, RAM, Befehle, Dienste, QuiteQue)
und schreibt sie nach ~/.config/clau/system.json (Rechte 600). Rein lesend:
nichts wird installiert oder verändert, kein sudo, keine Messung darf hängen
(jede externe Abfrage hat ein Zeitlimit).

Nur Standardbibliothek, Python 3.8+, Linux. Auf anderen Systemen bleiben
unmessbare Merkmale "unbekannt" (null), es wird nicht abgestürzt.

Befehle:
  pruefen            neu messen + schreiben + kurze Tabelle
  zeigen             Tabelle aus der Datei
  erfuellt <ausdr>.. Exit 0 wenn alle erfüllt, sonst 1 (für Skripte)
  fehlt <ausdr>..    nur die nicht erfüllten ausdrucken

Merkmal-Ausdrücke:  sse4_2   docker   ram_mb>=2048
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import hashlib
import urllib.request

# Anzeige-Reihenfolge (id, deutsche Bezeichnung)
MERKMALE = [
    ("sse4_2", "CPU SSE4.2"),
    ("avx", "CPU AVX"),
    ("avx2", "CPU AVX2"),
    ("ram_mb", "RAM gesamt"),
    ("ram_frei_mb", "RAM frei"),
    ("swap_mb", "Swap"),
    ("platte_frei_mb", "Platte frei (Home)"),
    ("python3", "python3"),
    ("pip", "pip"),
    ("venv", "venv"),
    ("node", "node"),
    ("npm", "npm"),
    ("git", "git"),
    ("docker", "docker (Daemon)"),
    ("kvm", "KVM (/dev/kvm)"),
    ("wireguard", "WireGuard"),
    ("wg_privat", "WG privat verbunden"),
    ("wg_gast", "WG Gast verbunden"),
    ("tmux", "tmux"),
    ("sudo", "sudo"),
    ("quiteque", "QuiteQue erreichbar"),
]

_ZEIT_QQ = 3.0
_WG_HANDSHAKE_MAX = 300.0  # Sekunden


def _zeit_docker():
    try:
        return float(os.environ.get("CLAU_DOCKER_TIMEOUT", "10"))
    except ValueError:
        return 10.0


# --- Einzelne Messungen (jede liefert True/False/None oder einen Wert) ---

def _cpu_flags():
    pfad = os.environ.get("CLAU_CPUINFO", "/proc/cpuinfo")
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("flags"):
                    return set(line.split(":", 1)[1].split())
    except OSError:
        return None
    return None


def _meminfo():
    d = {}
    try:
        with open("/proc/meminfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                k, _, rest = line.partition(":")
                parts = rest.split()
                if parts and parts[0].isdigit():
                    d[k.strip()] = int(parts[0])  # kB
    except OSError:
        return None
    return d


def _befehl_da(*namen):
    for n in namen:
        if shutil.which(n):
            return True
    return False


def _venv():
    if not shutil.which("python3"):
        return False
    try:
        r = subprocess.run(["python3", "-c", "import venv"],
                           capture_output=True, timeout=10)
        return r.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _docker():
    if not shutil.which("docker"):
        return False
    try:
        r = subprocess.run(["docker", "info"], capture_output=True, timeout=_zeit_docker())
        return r.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _sysnet():
    """Basispfad für Netz-Schnittstellen (per CLAU_SYSNET überschreibbar, Tests)."""
    return os.environ.get("CLAU_SYSNET", "/sys/class/net")


def _wireguard():
    if shutil.which("wg"):
        return True
    try:
        for n in os.listdir(_sysnet()):
            if n.startswith("wg"):
                return True
    except OSError:
        pass
    return False


def _wg_schnittstelle(ifname):
    """True wenn die Schnittstelle existiert (ohne root, über /sys)."""
    return os.path.exists(os.path.join(_sysnet(), ifname))


def _wg_handshake_alt(ifname, zeit=5.0):
    """Neuester Handshake-Alter in Sekunden.

    None  = nicht ohne Passwort messbar (sudo -n schlägt fehl / Befehl fehlt).
    float = messbar; großer Wert, wenn kein Handshake vorliegt.
    """
    if not (shutil.which("sudo") and shutil.which("wg")):
        return None
    cmd = ["sudo", "-n", "wg", "show", ifname, "latest-handshakes"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=zeit)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if r.returncode != 0:
        return None
    neu = None
    for line in (r.stdout or "").splitlines():
        p = line.split()
        if p and p[0].isdigit():
            v = int(p[0])
            if neu is None or v > neu:
                neu = v
    if neu is None:
        return 1e9  # messbar, aber kein Handshake
    return max(0.0, (time.time() * 1000.0 - neu) / 1000.0)


def _wg_ok(ifname):
    """True/False/None: Schnittstelle existiert UND letzter Handshake < 300 s."""
    if not _wg_schnittstelle(ifname):
        return False
    alt = _wg_handshake_alt(ifname)
    if alt is None:
        return None
    return alt < _WG_HANDSHAKE_MAX


def _qq_adresse():
    u = os.environ.get("OWL_BASE_URL")
    if u:
        return u.rstrip("/")
    conf = os.environ.get("CLAU_GLOBAL_CONF") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
        "clau", "clau.conf")
    try:
        with open(conf, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r'^\s*OWL_BASE_URL=("([^"]*)"|[^\s#]*)', line)
                if m:
                    val = m.group(2) if m.group(2) is not None else m.group(1)
                    return val.rstrip("/")
    except OSError:
        pass
    return None


def _quiteque():
    url = _qq_adresse()
    if not url or not url.startswith("http"):
        return None  # keine Adresse konfiguriert -> unbekannt
    try:
        req = urllib.request.Request(url + "/v1/models", method="GET")
        with urllib.request.urlopen(req, timeout=_ZEIT_QQ) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


def messen():
    """Alle Merkmale messen -> dict (True/False/None oder Zahl)."""
    m = {}
    flags = _cpu_flags()
    for f in ("sse4_2", "avx", "avx2"):
        m[f] = (f in flags) if flags is not None else None

    mi = _meminfo()
    if mi:
        m["ram_mb"] = mi.get("MemTotal", 0) // 1024
        m["ram_frei_mb"] = mi.get("MemAvailable", mi.get("MemFree", 0)) // 1024
        m["swap_mb"] = mi.get("SwapTotal", 0) // 1024
    else:
        m["ram_mb"] = m["ram_frei_mb"] = m["swap_mb"] = None

    try:
        m["platte_frei_mb"] = shutil.disk_usage(os.path.expanduser("~")).free // (1024 * 1024)
    except OSError:
        m["platte_frei_mb"] = None

    m["python3"] = _befehl_da("python3")
    m["pip"] = _befehl_da("pip", "pip3")
    m["venv"] = _venv()
    m["node"] = _befehl_da("node")
    m["npm"] = _befehl_da("npm")
    m["git"] = _befehl_da("git")
    m["docker"] = _docker()
    m["kvm"] = os.path.exists("/dev/kvm")
    m["wireguard"] = _wireguard()
    m["wg_privat"] = _wg_ok(os.environ.get("CLAU_WG_PRIVAT", "wg0"))
    m["wg_gast"] = _wg_ok(os.environ.get("CLAU_WG_GAST", "wg1"))
    m["tmux"] = _befehl_da("tmux")
    m["sudo"] = _befehl_da("sudo")
    m["quiteque"] = _quiteque()
    return m


# --- Statusdatei ---

def status_pfad():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "clau", "system.json")


def _rechner_hash():
    try:
        name = socket.gethostname()
    except OSError:
        name = "unbekannt"
    return hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]


def schreiben(merkmale, pfad=None):
    pfad = pfad or status_pfad()
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    doc = {
        "zeitstempel": _jetzt(),
        "rechner": _rechner_hash(),
        "merkmale": merkmale,
    }
    fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # von Anfang an nur für den Besitzer
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(pfad, 0o600)
    return pfad


def laden(pfad=None):
    pfad = pfad or status_pfad()
    try:
        with open(pfad, encoding="utf-8") as f:
            doc = json.load(f)
        return doc.get("merkmale", {})
    except (OSError, ValueError):
        return None


def _jetzt():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Ausdrücke / Anforderungen ---

def ausdruck_erfuellt(expr, merkmale):
    """Bewertet einen Merkmal-Ausdruck gegen ein Merkmale-Dict."""
    expr = expr.strip()
    for op in (">=", "<=", "==", "!=", ">", "<"):
        if op in expr:
            name, _, roh = expr.partition(op)
            name = name.strip()
            cur = merkmale.get(name)
            if cur is None:
                return False
            try:
                ziel = float(roh.strip())
            except ValueError:
                return False
            if op == ">=":
                return cur >= ziel
            if op == "<=":
                return cur <= ziel
            if op == ">":
                return cur > ziel
            if op == "<":
                return cur < ziel
            if op == "==":
                return cur == ziel
            if op == "!=":
                return cur != ziel
            return False
    return merkmale.get(expr) is True


def _anforderungen_pfad():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "anforderungen.json")


def anforderungen_laden():
    try:
        with open(_anforderungen_pfad(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def pruefe(name, merkmale=None):
    """Liste der fehlenden (nicht erfüllten) Merkmale für eine Harness/Plugin.

    Unbekannter Name -> None. merkmale=None: aus Datei, sonst neu messen.
    """
    anf = anforderungen_laden()
    if name not in anf:
        return None
    if merkmale is None:
        merkmale = laden()
        if merkmale is None:
            merkmale = messen()
    return [a for a in anf[name] if not ausdruck_erfuellt(a, merkmale)]


# --- Ausgabe ---

def _wert_txt(k, v):
    if isinstance(v, bool) or v is None:
        return {True: "ja", False: "nein", None: "?"}[v]
    return str(v)


def tabelle(merkmale):
    zeilen = ["Merkmal              Wert"]
    for k, titel in MERKMALE:
        zeilen.append("%-20s %s" % (titel, _wert_txt(k, merkmale.get(k))))
    return "\n".join(zeilen)


def gpu_abfragen():
    """NVIDIA-GPUs live abfragen -> Liste von Feldlisten; [] wenn nicht messbar."""
    if not shutil.which("nvidia-smi"):
        return []
    cmd = ["nvidia-smi",
           "--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu",
           "--format=csv,noheader,nounits"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=10)
    except (subprocess.TimeoutExpired, OSError):
        return []
    if r.returncode != 0:
        return []
    zeilen = [[f.strip() for f in z.split(",")] for z in r.stdout.splitlines()]
    return [z for z in zeilen if len(z) == 6]


def gpu_tabelle(gpus):
    zeilen = ["GPU  Name                         Last     Speicher (MiB)  Temp"]
    for index, name, last, belegt, gesamt, temp in gpus:
        zeilen.append("%-4s %-28s %-8s %-15s %s" % (
            index, name, last + " %", belegt + " / " + gesamt, temp + " °C"))
    return "\n".join(zeilen)


def _gpu_ausgeben():
    gpus = gpu_abfragen()
    if gpus:
        print()
        print(gpu_tabelle(gpus))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__.strip())
        return 2
    cmd, rest = argv[0], argv[1:]

    if cmd == "pruefen":
        m = messen()
        pfad = schreiben(m)
        print(tabelle(m))
        _gpu_ausgeben()
        print("geschrieben: %s" % pfad)
        return 0

    if cmd == "zeigen":
        m = laden()
        if m is None:
            print("Keine Statusdatei (%s) — zuerst: pruefen" % status_pfad(), file=sys.stderr)
            return 1
        print(tabelle(m))
        _gpu_ausgeben()
        return 0

    if cmd in ("erfuellt", "fehlt"):
        if not rest:
            print("kein Ausdruck angegeben", file=sys.stderr)
            return 2
        m = laden()
        if m is None:
            m = messen()
        fehlend = [a for a in rest if not ausdruck_erfuellt(a, m)]
        if cmd == "fehlt":
            for a in fehlend:
                print(a)
            return 0
        # erfuellt: 0 wenn alle erfüllt
        if fehlend:
            for a in fehlend:
                print("fehlt: %s" % a, file=sys.stderr)
            return 1
        return 0

    print("unbekannter Befehl: %s" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
