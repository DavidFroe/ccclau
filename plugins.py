#!/usr/bin/env python3
"""clau-Plugins: plugin.json lesen und MCP-Server-Einträge bauen.

Zwei Plugin-Orte pro Benutzer:
  eingebaut:  $CLAU_PLUGINS_DIR (Default <Repo>/plugins)
  benutzer:   $CLAU_PLUGINS_USER (Default ~/.local/share/clau/plugins)
Eingebaut wird zuerst gelesen; gleicher Plugin-Name im Benutzerordner → Warnung
auf stderr, das eingebaute gewinnt.

Ein Plugin ist ein Ordner <ort>/<name>/ mit plugin.json:
  {"name": "paperless", "titel": "...", "schalter": "CLAU_PAPERLESS", "standard": "0",
   "mcp": "paperless_mcp.py", "konfig": ["CLAU_PAPERLESS_URL"], "dienst": null}

Aufruf (von clau.sh, kein jq nötig):
  plugins.py list                  Zeile pro Plugin: name<TAB>titel<TAB>schalter<TAB>standard
  plugins.py konfig NAME           Konfig-Schlüssel des Plugins, je einer pro Zeile
  plugins.py server NAME [SCHL=WERT ...]
                                   MCP-Server-JSON (stdio), leer wenn das Plugin fehlt,
                                   der Schalter nicht "1" ist oder das Skript nicht existiert.
                                   SCHL=WERT: aktuelle Werte aus clau.sh (Schalter + Konfig).
  plugins.py repo-list             Alle Plugins menschenlesbar (Ort, Schalter, an/aus, Herkunft+Commit)
  plugins.py add QUELLE [NAME] [--yes]
                                   Git-Repo/Pfad als Benutzer-Plugin installieren (Vertrag prüfen,
                                   Bestätigung j/N, ohne Terminal nur mit --yes).
  plugins.py update [NAME]         git pull --ff-only für Benutzer-Repo-Plugins (alle oder eines),
                                   Vertrag danach erneut prüfen (sonst zurück auf alten Commit).
  plugins.py remove NAME [--yes]   Benutzer-Plugin entfernen (nur Benutzer-Plugins).
"""
import builtins
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

CLAU_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGINS = os.environ.get("CLAU_PLUGINS_DIR") or os.path.join(CLAU_DIR, "plugins")
PLUGINS_USER = os.environ.get("CLAU_PLUGINS_USER") or os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "plugins")

NAME_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
LIZENZ_DATEIEN = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENZE", "LICENZE.md", "COPYING", "COPYING.md")


def _orte():
    """(ort, basis) in Reihenfolge: eingebaut zuerst, dann benutzer."""
    aus = []
    if os.path.isdir(PLUGINS):
        aus.append(("eingebaut", PLUGINS))
    if os.path.isdir(PLUGINS_USER):
        aus.append(("benutzer", PLUGINS_USER))
    return aus


def _git_laufen(ordner, *arg):
    try:
        r = subprocess.run(["git", "-C", ordner, *arg], capture_output=True, text=True, timeout=15)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _git_head(ordner):
    return _git_laufen(ordner, "rev-parse", "HEAD")


def _git_origin(ordner):
    return _git_laufen(ordner, "config", "--get", "remote.origin.url")


def finden():
    aus = []
    gesehen = set()
    for ort, basis in _orte():
        if not os.path.isdir(basis):
            continue
        for name in sorted(os.listdir(basis)):
            ordner = os.path.join(basis, name)
            pfad = os.path.join(ordner, "plugin.json")
            if not os.path.isfile(pfad):
                continue
            try:
                with open(pfad, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict) or not d.get("name") or not d.get("mcp"):
                continue
            pname = d["name"]
            if pname in gesehen:
                if ort == "benutzer":
                    print("Warnung: Plugin '%s' liegt eingebaucht und im Benutzerordner — eingebautes gewinnt." % pname, file=sys.stderr)
                continue
            d.setdefault("standard", "0")
            d.setdefault("konfig", [])
            d["ordner"] = ordner
            d["skript"] = os.path.join(ordner, d["mcp"])
            if not _skript_erlaubt(d["skript"], d["ordner"]):
                continue
            d["ort"] = ort
            d["repo"] = os.path.exists(os.path.join(ordner, ".git"))
            gesehen.add(pname)
            aus.append(d)
    return aus


def werte(pairs):
    d = {}
    for p in pairs:
        if "=" in p:
            k, v = p.split("=", 1)
            d[k] = v
    return d


def list():
    for p in finden():
        print("%s\t%s\t%s\t%s" % (p["name"], p.get("titel", p["name"]), p["schalter"], p["standard"]))


def konfig(name):
    for p in finden():
        if p["name"] == name:
            for k in p["konfig"]:
                print(k)
            return


def _skript_erlaubt(skript, ordner):
    """Das MCP-Skript muss im Plugin-Ordner oder direkt in der Repo-Wurzel liegen
    (Altlast: ../../x.py); alles andere (../../evil.py) wird verworfen."""
    s = os.path.realpath(skript)
    for erlaubt in (os.path.realpath(ordner), os.path.realpath(CLAU_DIR)):
        if erlaubt == os.path.realpath(ordner):
            if s.startswith(erlaubt + os.sep):
                return True
        elif os.path.dirname(s) == erlaubt:
            return True
    return False


def server(name, pairs):
    w = werte(pairs)
    for p in finden():
        if p["name"] != name:
            continue
        if w.get(p["schalter"], p["standard"]) != "1":
            return
        if not os.path.isfile(p["skript"]):
            return
        env = {k: w[k] for k in p["konfig"] if w.get(k)}
        # Repo-Wurzel für gemeinsame Module (clau_conf u.a.), die neben plugins/ liegen
        env["PYTHONPATH"] = CLAU_DIR + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        print(json.dumps({"type": "stdio",
                          "command": os.environ.get("CLAU_PYTHON_EXE") or "python3",
                          "args": [p["skript"]],
                          "env": env}, ensure_ascii=False))
        return


# ── Vertrag ────────────────────────────────────────────────────────────────

def _mcp_im_ordner(ordner, mcp):
    """mcp muss relativ im Plugin-Ordner liegen, kein ../, kein absoluter Pfad."""
    if not mcp or mcp.startswith("/") or os.path.isabs(mcp):
        return False
    if ".." in mcp.split("/"):
        return False
    return os.path.realpath(os.path.join(ordner, mcp)).startswith(os.path.realpath(ordner) + os.sep)


def vertrag_pruefen(ordner):
    """Prüft den Plugin-Vertrag. Liefert (d, fehlerliste); d=None wenn unbrauchbar."""
    fehler = []
    pfad = os.path.join(ordner, "plugin.json")
    if not os.path.isfile(pfad):
        return None, ["plugin.json fehlt"]
    try:
        with open(pfad, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None, ["plugin.json ist kein gültiges JSON"]
    if not isinstance(d, dict):
        return None, ["plugin.json ist kein Objekt"]
    name = d.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        fehler.append("name muss [a-z0-9_-]{1,40} sein (ist %r)" % (name,))
    mcp = d.get("mcp")
    if not isinstance(mcp, str) or not mcp:
        fehler.append("mcp fehlt")
    elif not _mcp_im_ordner(ordner, mcp):
        fehler.append("mcp muss im Plugin-Ordner liegen (kein ../, kein absoluter Pfad)")
    schalter = d.get("schalter")
    if not isinstance(schalter, str) or not schalter.startswith("CLAU_"):
        fehler.append("schalter muss mit CLAU_ beginnen (ist %r)" % (schalter,))
    return d, fehler


def _lizenz_zeigen(ordner):
    for datei in LIZENZ_DATEIEN:
        pfad = os.path.join(ordner, datei)
        if os.path.isfile(pfad):
            try:
                with open(pfad, encoding="utf-8", errors="replace") as f:
                    zeilen = [z.rstrip() for z in f.readlines()[:5]]
            except OSError:
                return
            print("Lizenz (%s):" % datei)
            for z in zeilen:
                print("  %s" % z)
            return


def _bestätigen(prompt, ja):
    if ja:
        return True
    if not sys.stdin.isatty():
        print("Ohne Terminal: Installation nur mit --yes möglich.", file=sys.stderr)
        return False
    a = input("%s [j/N]: " % prompt).strip().lower()
    return a in ("j", "ja", "y", "yes")


# ── repo-list ──────────────────────────────────────────────────────────────

def _fehlend(p, merkmale):
    """Unerfüllte Anforderungen eines Plugins: Feld "braucht" in plugin.json, sonst anforderungen.json.
    None = unbekannt (kein Systemstatus gemessen)."""
    if merkmale is None:
        return None
    try:
        sys.path.insert(0, CLAU_DIR)
        import systemstatus
    except ImportError:
        return None
    braucht = p.get("braucht")
    if not isinstance(braucht, builtins.list):
        braucht = systemstatus.anforderungen_laden().get(p["name"], [])
    return [a for a in braucht if isinstance(a, str) and not systemstatus.ausdruck_erfuellt(a, merkmale)]


def _merkmale():
    try:
        sys.path.insert(0, CLAU_DIR)
        import systemstatus
        return systemstatus.laden()
    except Exception:
        return None


def repo_list():
    merkmale = _merkmale()
    if merkmale is None:
        print("(Systemstatus unbekannt – einmal 'clau --systemstatus' ausführen, dann werden Abhängigkeiten geprüft)")
    for p in finden():
        w = p["schalter"]
        aktuell = os.environ.get(w, p["standard"])
        zustand = "an" if aktuell == "1" else "aus"
        zeile = "%-16s [%s]  %-18s %s" % (p["name"], p["ort"], p["schalter"], zustand)
        if p.get("repo"):
            commit = _git_head(p["ordner"])[:8] or "?"
            herkunft = _git_origin(p["ordner"]) or "(lokal)"
            zeile += "  %s @ %s" % (herkunft, commit)
        fehlt = _fehlend(p, merkmale)
        if fehlt:
            zeile += "  ⚠ abhängig, fehlt: %s → Admin-Plugin nutzen (clau --systemstatus)" % ", ".join(fehlt)
        print(zeile)


# ── add ────────────────────────────────────────────────────────────────────

def add(quelle, name, ja):
    tmp = tempfile.mkdtemp(prefix="clau-plugin-add.")
    dest = os.path.join(tmp, "clone")
    try:
        if quelle.startswith("-"):
            print("Quelle ungültig: %r" % quelle, file=sys.stderr)
            return 1
        r = subprocess.run(["git", "-c", "protocol.ext.allow=never", "clone", "--depth", "1", "--", quelle, dest],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("Klonen fehlgeschlagen: %s" % r.stderr.strip(), file=sys.stderr)
            return 1
        d, fehler = vertrag_pruefen(dest)
        if fehler:
            print("Vertrag verletzt — nichts installiert:", file=sys.stderr)
            for f in fehler:
                print("  - %s" % f, file=sys.stderr)
            return 1
        plugin_name = name or d["name"]
        if not NAME_RE.match(plugin_name):
            print("Name ungültig: %r (muss [a-z0-9_-]{1,40} sein)" % plugin_name, file=sys.stderr)
            return 1
        _lizenz_zeigen(dest)
        commit = _git_head(dest)
        herkunft = _git_origin(dest) or quelle
        print("Plugin:    %s" % plugin_name)
        print("Titel:     %s" % d.get("titel", plugin_name))
        print("Schalter:  %s (Standard %s)" % (d.get("schalter", "?"), d.get("standard", "0")))
        print("MCP:       %s" % d.get("mcp"))
        print("Herkunft:  %s" % herkunft)
        print("Commit:    %s" % (commit[:12] or "?"))
        if os.path.exists(os.path.join(PLUGINS_USER, plugin_name)):
            print("Ziel existiert bereits: %s" % os.path.join(PLUGINS_USER, plugin_name), file=sys.stderr)
            return 1
        if not _bestätigen("Jetzt installieren?", ja):
            print("Abgebrochen — nichts installiert.")
            return 1
        os.makedirs(PLUGINS_USER, exist_ok=True)
        shutil.move(dest, os.path.join(PLUGINS_USER, plugin_name))
        print("Installiert: %s" % os.path.join(PLUGINS_USER, plugin_name))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── update ─────────────────────────────────────────────────────────────────

def update(name=None):
    gefunden = False
    for p in finden():
        if p["ort"] != "benutzer" or not p.get("repo"):
            continue
        if name and p["name"] != name:
            continue
        gefunden = True
        ordner = p["ordner"]
        alt = _git_head(ordner)
        r = subprocess.run(["git", "-C", ordner, "pull", "--ff-only"], capture_output=True, text=True)
        if r.returncode != 0:
            print("Update %s fehlgeschlagen: %s" % (p["name"], r.stderr.strip()), file=sys.stderr)
            continue
        neu = _git_head(ordner)
        print("%s: %s → %s" % (p["name"], (alt[:8] or "?"), (neu[:8] or "?")))
        d, fehler = vertrag_pruefen(ordner)
        if fehler:
            print("Vertrag verletzt nach Update — zurück auf %s" % (alt[:8] or "?"), file=sys.stderr)
            subprocess.run(["git", "-C", ordner, "reset", "--hard", alt], capture_output=True)
            print("Zurückgesetzt auf %s" % (alt[:8] or "?"))
        else:
            print("Vertrag in Ordnung.")
    if name and not gefunden:
        print("Kein Benutzer-Repo-Plugin mit Namen '%s'." % name, file=sys.stderr)
        return 1
    return 0


# ── remove ─────────────────────────────────────────────────────────────────

def _benutzer_plugin(name):
    if not os.path.isdir(PLUGINS_USER):
        return None
    for fo in sorted(os.listdir(PLUGINS_USER)):
        o = os.path.join(PLUGINS_USER, fo)
        pj = os.path.join(o, "plugin.json")
        if not os.path.isfile(pj):
            continue
        try:
            with open(pj, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("name") == name:
            return o
    return None


def remove(name, ja):
    o = _benutzer_plugin(name)
    if o is None:
        print("Kein Benutzer-Plugin mit Namen '%s' (eingebaute Plugins können nicht entfernt werden)." % name, file=sys.stderr)
        return 1
    if not _bestätigen("Plugin '%s' (%s) entfernen?" % (name, o), ja):
        print("Abgebrochen.")
        return 1
    shutil.rmtree(o)
    print("Entfernt: %s" % o)
    return 0


def _args_add(arg):
    """add QUELLE [NAME] [--yes] zerlegen → (quelle, name, ja)."""
    ja = "--yes" in arg
    rest = [a for a in arg if a != "--yes"]
    if not rest:
        return None, None, ja
    quelle = rest[0]
    name = rest[1] if len(rest) > 1 else None
    return quelle, name, ja


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:])
    if cmd == "list":
        list()
    elif cmd == "konfig" and args:
        konfig(args[0])
    elif cmd == "server" and args:
        server(args[0], args[1:])
    elif cmd == "repo-list":
        repo_list()
    elif cmd == "add":
        quelle, name, ja = _args_add(args)
        if not quelle:
            print("add erwartet: <git-url oder Pfad> [name] [--yes]", file=sys.stderr)
            sys.exit(1)
        sys.exit(add(quelle, name, ja))
    elif cmd == "update":
        sys.exit(update(args[0] if args else None))
    elif cmd == "remove":
        ja = "--yes" in args
        rest = [a for a in args if a != "--yes"]
        if not rest:
            print("remove erwartet: <name> [--yes]", file=sys.stderr)
            sys.exit(1)
        sys.exit(remove(rest[0], ja))
    else:
        print("Unbekannter Befehl: %s" % cmd, file=sys.stderr)
        sys.exit(1)
