#!/usr/bin/env python3
"""clau-Plugins: plugin.json lesen und MCP-Server-Einträge bauen.

Zwei Plugin-Orte pro Benutzer:
  eingebaut:  $CLAU_PLUGINS_DIR (Default <Repo>/plugins)
  benutzer:   $CLAU_PLUGINS_USER (Default ~/.local/share/clau/plugins)
Eingebaut wird zuerst gelesen; gleicher Plugin-Name im Benutzerordner → Warnung
auf stderr, das eingebaute gewinnt.

Ein Plugin ist ein Ordner <ort>/<name>/ mit plugin.json:
  {"name": "paperless", "titel": "...", "schalter": "CLAU_PAPERLESS", "standard": "0",
   "mcp": "paperless_mcp.py", "konfig": ["CLAU_PAPERLESS_URL"], "dienst": null,
   "persona": "persona.md"}
  "persona" ist optional: Datei im Plugin-Ordner (Pfadprüfung wie mcp, ≤ 1500 Zeichen),
  die der Persona des nanobot-Frontends die Fähigkeiten des Plugins beschreibt.

Aufruf (von clau.sh, kein jq nötig):
  plugins.py list                  Zeile pro Plugin: name<TAB>titel<TAB>schalter<TAB>standard
  plugins.py menue-liste           Für das Plugins-Menü: name<TAB>titel<TAB>an|aus<TAB>ort<TAB>merkmale
  plugins.py konfig NAME           Konfig-Schlüssel des Plugins, je einer pro Zeile
  plugins.py server NAME [SCHL=WERT ...]
                                   MCP-Server-JSON (stdio), leer wenn das Plugin fehlt,
                                   der Schalter nicht "1" ist oder das Skript nicht existiert.
                                   SCHL=WERT: aktuelle Werte aus clau.sh (Schalter + Konfig).
  plugins.py repo-list             Alle Plugins menschenlesbar (Ort, Schalter, an/aus, Herkunft+Commit)
  plugins.py add QUELLE [NAME] [--befehl "…"] [--yes]
                                   Git-Repo/Pfad als Benutzer-Plugin installieren (Vertrag prüfen,
                                   Bestätigung j/N, ohne Terminal nur mit --yes). Ohne plugin.json im
                                   Repo (fremder MCP-Server): Startbefehl erkennen oder per --befehl
                                   ("uvx --from {ordner} prog stdio"); plugin.json wird erzeugt.
  plugins.py update [NAME]         git pull --ff-only für Benutzer-Repo-Plugins (alle oder eines),
                                   Vertrag danach erneut prüfen (sonst zurück auf alten Commit).
  plugins.py remove NAME [--yes]   Benutzer-Plugin entfernen (nur Benutzer-Plugins).
"""
import builtins
import getpass
import json
import shlex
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
ARTE = ("ordner", "datei", "text", "janein", "geheim")
EFFORTS = ("low", "medium", "high")


# ── Einrichtung/Speicher: ~/.config/clau/plugins/<name>.conf (600) ──────────
# Werte je Plugin (inkl. AKTIV) in einer conf-Datei; geheim-Werte in eigener
# Datei <name>.<key> (600), nie in der conf und nie in Ausgaben.

def _conf_dir():
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(xdg, "clau", "plugins")


def _conf_pfad(name):
    return os.path.join(_conf_dir(), name + ".conf")


def _geheim_pfad(name, key):
    return os.path.join(_conf_dir(), "%s.%s" % (name, key))


def _conf_laden(name):
    d = {}
    pfad = _conf_pfad(name)
    if os.path.isfile(pfad):
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                z = z.strip()
                if not z or z.startswith("#") or "=" not in z:
                    continue
                k, v = z.split("=", 1)
                d[k] = v
    return d


def _conf_schreiben(name, werte):
    """werte in die conf-Datei (600) mergen; bestehende Zeilen bleiben erhalten."""
    os.makedirs(_conf_dir(), exist_ok=True)
    alt = _conf_laden(name)
    alt.update(werte)
    pfad = _conf_pfad(name)
    tmp = pfad + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        for k, v in alt.items():
            f.write("%s=%s\n" % (k, v))
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)


def _geheim_schreiben(name, key, wert):
    os.makedirs(_conf_dir(), exist_ok=True)
    pfad = _geheim_pfad(name, key)
    tmp = pfad + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(wert + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)


def _geheim_laden(name, key):
    pfad = _geheim_pfad(name, key)
    if os.path.isfile(pfad):
        with open(pfad, encoding="utf-8") as f:
            return f.read().strip()
    return ""


def _plugin(name):
    for p in finden():
        if p["name"] == name:
            return p
    return None


def aktiv(name):
    """Dauerhafter/globaler Aktivzustand aus der Plugin-conf (AKTIV), sonst Standard.
    Umgebung/.clau.conf wird hier NICHT betrachtet (hat Vorrang und wird vom Aufrufer geprüft)."""
    p = _plugin(name)
    if p is None:
        return ""
    c = _conf_laden(name).get("AKTIV")
    if c in ("0", "1"):
        return c
    return p.get("standard", "0")


def setze_aktiv(name, wert):
    _conf_schreiben(name, {"AKTIV": "1" if wert == "1" else "0"})


def _einrichtung_defs(name):
    p = _plugin(name)
    return (p.get("einrichtung") or []) if p else []


def _aktiver_wert(name, d):
    """Aktueller Wert eines Einrichtungs-Felds (geheim aus eigener Datei, sonst conf/Standard)."""
    key = d["key"]
    if d.get("art") == "geheim":
        return _geheim_laden(name, key) or d.get("standard", "")
    return _conf_laden(name).get(key, d.get("standard", ""))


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
        r = subprocess.run([_git_exe() or "git", "-C", ordner, *arg], capture_output=True, text=True, timeout=15)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _git_head(ordner):
    return _git_laufen(ordner, "rev-parse", "HEAD")


def _git_origin(ordner):
    return _git_laufen(ordner, "config", "--get", "remote.origin.url")


# ── Git robust (Linux, Mac, Windows) ─────────────────────────────────────────

# Kurznamen für bekannte Plugins: `clau --plugin-add kicad`. HTTPS als Grundadresse (geht ohne SSH-Schlüssel; Windows: Git
# Credential Manager fragt bei privaten Repos selbst); wo ein SSH-Schlüssel für GitHub da ist, nimmt _git_run zuerst den.
KATALOG = {
    "claude": "https://github.com/DavidFroe/clay-plugin-claude.git",     # privat: ohne Zugriff läuft alles mit pi
    "kicad": "https://github.com/DavidFroe/clau-plugin-kicad.git",
    "propeller": "https://github.com/DavidFroe/propeller.git",
    "matlab": "https://github.com/DavidFroe/matlab_mcp.git",
    "rechner": "https://github.com/DavidFroe/clau-plugin-admin.git",
    "excel": "https://github.com/haris-musa/excel-mcp-server.git",
}

# Fremde MCP-Server (Repo ohne plugin.json): Startbefehl je Kurzname. {ordner} = der geklonte Repo-Ordner.
KATALOG_BEFEHL = {
    "excel": "uvx --from {ordner} excel-mcp-server stdio",
}
# Nur diese Programme darf ein fremder MCP-Server als Startbefehl nutzen.
START_PROGRAMME = ("uvx", "uv", "npx", "node", "python3")

_SCP_GITHUB = re.compile(r"^(?:ssh://)?git@github\.com[:/](.+?)(?:\.git)?/?$")


def _git_exe():
    """Pfad zu git oder None. Sucht auch die üblichen Windows-Orte (PATH ist dort oft unvollständig)."""
    g = shutil.which("git")
    if g:
        return g
    if os.name == "nt":
        for basis in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                      os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
            if not basis:
                continue
            for unter in (("Git", "cmd", "git.exe"), ("PortableGit", "cmd", "git.exe")):
                k = os.path.join(basis, *unter)
                if os.path.isfile(k):
                    return k
    return None


def _git_env():
    """Ohne Terminal darf git nie auf eine Eingabe warten (hängt sonst ewig)."""
    env = dict(os.environ)
    if not sys.stdin.isatty():
        env.setdefault("GIT_TERMINAL_PROMPT", "0")
        env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o ConnectTimeout=15")
    return env


def _github_https(args):
    """True, wenn der git-Aufruf ein https://github.com-Repo betrifft: Klon-Adresse oder der origin des Ordners bei fetch/pull."""
    if "clone" in args:
        return any(isinstance(a, str) and a.startswith("https://github.com/") for a in args)
    if args[:1] == ["-C"] and len(args) > 2 and args[2] in ("fetch", "pull"):
        return (_git_origin(args[1]) or "").startswith("https://github.com/")
    return False


def _git_run(args, timeout=300, cwd=None):
    """git ausführen → (Rückgabewert, stderr). Fehlendes git/Zeitüberschreitung werden Meldungen, keine Abstürze.
    Bei GitHub-HTTPS-Adressen (Katalog) zuerst per SSH-Schlüssel (ohne Abfrage, privates Repo geht dann ohne Anmeldung),
    erst wenn das scheitert wie angegeben über HTTPS."""
    if _github_https(args):
        rc, err = _git_run1(args, timeout, cwd, ssh=True)
        if rc == 0:
            return rc, err
    return _git_run1(args, timeout, cwd)


def _git_run1(args, timeout=300, cwd=None, ssh=False):
    exe = _git_exe()
    if not exe:
        return 127, ("git wurde nicht gefunden. Windows: Git for Windows installieren "
                     "(https://git-scm.com) oder das Setup install.cmd erneut ausführen.")
    # core.autocrlf=false: Skripte behalten LF (CRLF zerstört #!-Zeilen); longpaths: lange Windows-Pfade.
    voll = [exe, "-c", "protocol.ext.allow=never", "-c", "core.autocrlf=false", "-c", "core.longpaths=true"]
    env = _git_env()
    if ssh:
        voll += ["-c", "url.git@github.com:.insteadOf=https://github.com/"]
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes -o ConnectTimeout=10"
    try:
        r = subprocess.run(voll + [*args], capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
        return r.returncode, (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "git: Zeitüberschreitung nach %d s (Netz oder Anmeldung hängt)." % timeout
    except OSError as e:
        return 126, "git konnte nicht gestartet werden: %s" % e


def _rmtree(pfad):
    """Verzeichnis löschen, auch unter Windows (schreibgeschützte .git-Dateien)."""
    def _frei(func, p, _exc):
        try:
            os.chmod(p, 0o700)
            func(p)
        except OSError:
            pass
    shutil.rmtree(pfad, onerror=_frei)


def _quelle_aufloesen(quelle):
    """Kurzname → URL aus dem Katalog; sonst unverändert."""
    if quelle in KATALOG:
        return KATALOG[quelle]
    return quelle


def _https_alternative(quelle):
    m = _SCP_GITHUB.match(quelle)
    return "https://github.com/%s.git" % m.group(1) if m else None


def _klonen(quelle, ziel):
    """Flach klonen. Scheitert eine SSH-GitHub-URL an fehlendem Schlüssel, einmal per HTTPS versuchen."""
    rc, err = _git_run(["clone", "--depth", "1", "--", quelle, ziel])
    if rc == 0:
        return 0, ""
    alt = _https_alternative(quelle)
    if alt and ("publickey" in err or "Host key" in err or "Permission denied" in err or "Could not read" in err):
        print("SSH-Anmeldung nicht möglich — versuche HTTPS: %s" % alt, file=sys.stderr)
        if os.path.isdir(ziel):
            _rmtree(ziel)
        rc2, err2 = _git_run(["clone", "--depth", "1", "--", alt, ziel])
        if rc2 == 0:
            return 0, ""
        err = err2 or err
    if "Authentication failed" in err or "could not read Username" in err or ("not found" in err.lower() and "github" in quelle):
        err += ("\nHinweis: Das Repo ist evtl. privat. Am Terminal anmelden (Windows: Git Credential Manager, "
                "fragt im Browser) oder einen Zugang einrichten; ohne Terminal geht keine Abfrage.")
    return rc, err


ROLLE_FELDER = ("HARNESS", "MODELL", "PROMPT")
ROLLE_HARNESSE = ("claude", "pi")
ROLLE_PROMPT_MAX = 4000


def rolle_schluessel(plugin, rolle, feld):
    """Einstellungs-Schlüssel einer Rolle: CLAU_<PLUGIN>_ROLLE_<ROLLE>_<HARNESS|MODELL|PROMPT>."""
    return "CLAU_%s_ROLLE_%s_%s" % (re.sub(r"\W", "_", plugin).upper(), re.sub(r"\W", "_", rolle).upper(), feld)


def _rollen_felder(d):
    """Aus plugin.json "rollen" erzeugte Einstellungsfelder (3 je Rolle): (konfig-Keys, einrichtung-Einträge)."""
    keys, ein = [], []
    for r in d.get("rollen") or []:
        if not isinstance(r, dict) or not isinstance(r.get("name"), str):
            continue
        titel = r.get("titel") or r["name"]
        texte = {
            "HARNESS": "Rolle %s – Harness: claude (Claude Code) oder pi; leer = automatisch (Claude Code mit Abo, sonst pi)" % titel,
            "MODELL": "Rolle %s – Modell (z. B. sonnet, owl:270); leer = automatisch (Abo-Modell bzw. Standardmodell)" % titel,
            "PROMPT": "Rolle %s – Prompt-Datei (leer = mitgelieferter Prompt)" % titel,
        }
        for feld in ROLLE_FELDER:
            k = rolle_schluessel(d.get("name", ""), r["name"], feld)
            keys.append(k)
            e = {"key": k, "frage": texte[feld], "art": "text", "standard": ""}
            if feld == "HARNESS":
                e["werte"] = builtins.list(ROLLE_HARNESSE)       # nur claude oder pi (oder leer = automatisch)
            ein.append(e)
    return keys, ein


def _rollen_erweitern(d):
    """Hängt die Rollen-Felder an konfig und einrichtung (einmalig)."""
    keys, ein = _rollen_felder(d)
    if keys:
        d["konfig"] = builtins.list(d.get("konfig") or []) + [k for k in keys if k not in (d.get("konfig") or [])]
        d["einrichtung"] = builtins.list(d.get("einrichtung") or []) + [
            e for e in ein if e["key"] not in [x.get("key") for x in (d.get("einrichtung") or []) if isinstance(x, dict)]]
    return d


def _rollen_pruefen(d, ordner):
    """Feld 'rollen': Liste von {name, titel, taetigkeit? (z. B. \"konstruiert\" – für Meldungen an den Nutzer), beschreibung, prompt (Datei im Plugin), harness?, modell?, nur_lesen?}."""
    r = d.get("rollen")
    if r is None:
        return []
    if not isinstance(r, builtins.list):
        return ["rollen muss eine Liste sein"]
    fehler, namen = [], set()
    for i, e in enumerate(r):
        if not isinstance(e, dict):
            fehler.append("rollen[%d] muss ein Objekt sein" % i)
            continue
        n = e.get("name")
        if not isinstance(n, str) or not NAME_RE.match(n):
            fehler.append("rollen[%d].name muss [a-z0-9_-]{1,40} sein (ist %r)" % (i, n))
        elif n in namen:
            fehler.append("rolle %s doppelt" % n)
        else:
            namen.add(n)
        if not isinstance(e.get("beschreibung"), str) or not e.get("beschreibung"):
            fehler.append("rollen[%d].beschreibung fehlt (ein Satz: wofür die Rolle da ist)" % i)
        pr = e.get("prompt")
        if not isinstance(pr, str) or not pr or not _im_ordner(ordner, pr):
            fehler.append("rollen[%d].prompt muss eine Datei im Plugin-Ordner sein" % i)
        elif not os.path.isfile(os.path.join(ordner, pr)):
            fehler.append("rollen[%d].prompt-Datei fehlt: %s" % (i, pr))
        else:
            with open(os.path.join(ordner, pr), encoding="utf-8", errors="replace") as f:
                if len(f.read()) > ROLLE_PROMPT_MAX:
                    fehler.append("rollen[%d].prompt zu lang (> %d Zeichen)" % (i, ROLLE_PROMPT_MAX))
        if e.get("harness") not in (None, "") and e.get("harness") not in ROLLE_HARNESSE:
            fehler.append("rollen[%d].harness muss claude oder pi sein" % i)
        for feld in ("modell", "titel", "taetigkeit"):
            if feld in e and not isinstance(e[feld], str):
                fehler.append("rollen[%d].%s muss ein String sein" % (i, feld))
        if "nur_lesen" in e and not isinstance(e["nur_lesen"], bool):
            fehler.append("rollen[%d].nur_lesen muss true/false sein" % i)
        if e.get("sparsam") not in (None, "", "auto", "ja", "nein"):
            fehler.append("rollen[%d].sparsam muss auto, ja oder nein sein" % i)
        for feld in ("kompakt", "forge"):
            if e.get(feld) not in (None, "", "ja", "nein"):
                fehler.append("rollen[%d].%s muss ja oder nein sein" % (i, feld))
    return fehler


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
            if not isinstance(d, dict) or not d.get("name") or not (d.get("mcp") or d.get("start")):
                continue
            pname = d["name"]
            if pname in gesehen:
                if ort == "benutzer":
                    print("Warnung: Plugin '%s' liegt eingebaut und im Benutzerordner — eingebautes gewinnt." % pname, file=sys.stderr)
                continue
            d.setdefault("standard", "0")
            d.setdefault("konfig", [])
            d["ordner"] = ordner
            if d.get("start"):
                # Fremder MCP-Server: kein eigenes Skript, Startbefehl statt mcp
                d["skript"] = ""
                if _start_eintrag(d) is None:
                    continue
            else:
                d["skript"] = os.path.join(ordner, d["mcp"])
                if not _skript_erlaubt(d["skript"], d["ordner"]):
                    continue
            _rollen_erweitern(d)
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


AKTION_BEFEHL_RE = re.compile(r"^--[a-z][a-z-]{1,30}( [A-Za-z0-9._:@=/+-]{1,60}){0,6}$")


def _aktionen(p):
    """Menü-Aktionen eines Plugins (plugin.json "aktionen": [{"titel", "befehl"}]). Der Befehl läuft nur als
    `clau <befehl>` (Option mit Wörtern, keine Shell-Zeichen); ungültige Einträge werden übergangen."""
    aus = []
    for a in (p.get("aktionen") if isinstance(p.get("aktionen"), builtins.list) else []):
        if not isinstance(a, dict):
            continue
        t, b = a.get("titel"), a.get("befehl")
        if isinstance(t, str) and isinstance(b, str) and 0 < len(t) <= 80 and "\t" not in t and "\n" not in t \
                and len(b) <= 120 and AKTION_BEFEHL_RE.match(b):
            aus.append((t, b))
    return aus[:12]


def aktionen(name):
    """aktionen NAME → je Zeile: titel<TAB>befehl"""
    p = _plugin(name)
    for t, b in (_aktionen(p) if p else []):
        print("%s\t%s" % (t, b))


def menue_liste():
    """Für das Plugins-Menü: name<TAB>titel<TAB>an|aus<TAB>ort<TAB>merkmale (Komma).
    Zustand wie beim Start: Umgebung > AKTIV(conf) > Standard.
    Merkmale: einrichtung (hat Felder), unvollstaendig, agent, dienst, repo, fehlt:<Anforderungen>."""
    merkmale = _merkmale()
    for p in finden():
        aktuell = os.environ.get(p["schalter"]) or _conf_laden(p["name"]).get("AKTIV") or p["standard"]
        mk = []
        if p.get("einrichtung"):
            mk.append("einrichtung")
            if any(_aktiver_wert(p["name"], d) == "" for d in p["einrichtung"]):
                mk.append("unvollstaendig")
        if p.get("agent"):
            mk.append("agent")
        if p.get("dienst"):
            mk.append("dienst")
        if p.get("repo"):
            mk.append("repo")
        if _aktionen(p):
            mk.append("aktionen")
        fehlt = _fehlend(p, merkmale)
        if fehlt:
            mk.append("fehlt:" + ",".join(fehlt))
        print("%s\t%s\t%s\t%s\t%s" % (p["name"], p.get("titel", p["name"]),
                                      "an" if aktuell == "1" else "aus", p["ort"], ",".join(mk)))


def konfig(name):
    for p in finden():
        if p["name"] == name:
            for k in p["konfig"]:
                print(k)
            return


def dienst(name):
    """systemd-Einheit des Plugins (Feld 'dienst'), leer wenn keine."""
    for p in finden():
        if p["name"] == name:
            d = p.get("dienst")
            print(d if isinstance(d, str) and d else "")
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


def _start_pruefen(start):
    """Fehlerliste für das Feld 'start' ({"command": "uvx", "args": [...]})."""
    if not isinstance(start, dict):
        return ["start muss ein Objekt {command, args} sein"]
    cmd, args = start.get("command"), start.get("args", [])
    if cmd not in START_PROGRAMME:
        return ["start.command muss eines von %s sein (ist %r)" % (", ".join(START_PROGRAMME), cmd)]
    if not isinstance(args, builtins.list) or not all(isinstance(a, str) for a in args):
        return ["start.args muss eine Liste von Texten sein"]
    return []


def _start_eintrag(p):
    """MCP-Server-Eintrag (ohne env) für ein Plugin mit 'start'; {ordner} wird ersetzt. None wenn ungültig."""
    s = p.get("start")
    if _start_pruefen(s):
        return None
    return {"type": "stdio", "command": s["command"],
            "args": [a.replace("{ordner}", p["ordner"]) for a in s.get("args", [])]}


def _server_eintrag(p, w):
    """MCP-Server-JSON (dict) für ein Plugin, wenn es aktiv ist und das Skript existiert.
    Gleiche Schalter-/Konfig-Logik wie clau.sh: Schalter aus w (Umgebung/clau.conf),
    sonst dauerhafter Zustand (AKTIV in der Plugin-conf), sonst Standard.
    None wenn inaktiv oder Skript fehlt."""
    # Rangfolge: Umgebung/.clau.conf (w) > Plugin-conf > Standard; w selbst bleibt unverändert.
    w = dict(w)
    conf = _conf_laden(p["name"])
    for k, v in conf.items():
        if k != "AKTIV" and k not in w and v != "":
            w[k] = v
    if p["schalter"] not in w and conf.get("AKTIV") in ("0", "1"):
        w[p["schalter"]] = conf["AKTIV"]
    if w.get(p["schalter"], p["standard"]) != "1":
        return None
    if p.get("start"):
        e = _start_eintrag(p)
        if e:
            e["env"] = {k: w[k] for k in p["konfig"] if w.get(k)}
        return e
    if not os.path.isfile(p["skript"]):
        return None
    env = {k: w[k] for k in p["konfig"] if w.get(k)}
    # Repo-Wurzel für gemeinsame Module (clau_conf u.a.), die neben plugins/ liegen
    env["PYTHONPATH"] = CLAU_DIR + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return {"type": "stdio",
            "command": os.environ.get("CLAU_PYTHON_EXE") or "python3",
            "args": [p["skript"]],
            "env": env}


def server(name, pairs):
    w = werte(pairs)
    for p in finden():
        if p["name"] != name:
            continue
        eintrag = _server_eintrag(p, w)
        if eintrag:
            print(json.dumps(eintrag, ensure_ascii=False))
        return


def aktive_plugins(pairs):
    """Alle aktiven Plugins mit MCP: Liste von (name, server-eintrag-dict).
    Dieselbe Schalter-/Konfig-Logik wie server() bzw. clau.sh (wiederverwendet, nicht dupliziert)."""
    w = werte(pairs)
    aus = []
    for p in finden():
        eintrag = _server_eintrag(p, w)
        if eintrag is not None:
            aus.append((p["name"], eintrag))
    return aus


# ── Vertrag ────────────────────────────────────────────────────────────────

def _im_ordner(ordner, pfad):
    """Datei muss relativ im Plugin-Ordner liegen, kein ../, kein absoluter Pfad.
    (Gilt für mcp und persona.)"""
    if not pfad or pfad.startswith("/") or os.path.isabs(pfad):
        return False
    if ".." in pfad.split("/"):
        return False
    return os.path.realpath(os.path.join(ordner, pfad)).startswith(os.path.realpath(ordner) + os.sep)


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
    if d.get("start") and not mcp:
        fehler.extend(_start_pruefen(d["start"]))
    elif not isinstance(mcp, str) or not mcp:
        fehler.append("mcp fehlt")
    elif not _im_ordner(ordner, mcp):
        fehler.append("mcp muss im Plugin-Ordner liegen (kein ../, kein absoluter Pfad)")
    if "persona" in d:
        persona = d["persona"]
        if not isinstance(persona, str) or not persona:
            fehler.append("persona muss ein Dateiname sein (leer erlaubt nur wenn Feld fehlt)")
        elif not _im_ordner(ordner, persona):
            fehler.append("persona muss im Plugin-Ordner liegen (kein ../, kein absoluter Pfad)")
        else:
            ppfad = os.path.join(ordner, persona)
            if not os.path.isfile(ppfad):
                fehler.append("persona-Datei fehlt: %s" % persona)
            else:
                try:
                    with open(ppfad, encoding="utf-8", errors="replace") as f:
                        if len(f.read()) > 1500:
                            fehler.append("persona.md zu lang (> 1500 Zeichen)")
                except OSError:
                    fehler.append("persona-Datei nicht lesbar: %s" % persona)
    schalter = d.get("schalter")
    if not isinstance(schalter, str) or not schalter.startswith("CLAU_"):
        fehler.append("schalter muss mit CLAU_ beginnen (ist %r)" % (schalter,))
    fehler.extend(_rollen_pruefen(d, ordner))
    _rollen_erweitern(d)
    fehler.extend(_einrichtung_pruefen(d, ordner))
    fehler.extend(_agent_pruefen(d, ordner))
    fehler.extend(_sitzung_mcp_pruefen(d, ordner))
    if isinstance(mcp, str) and mcp and _im_ordner(ordner, mcp) and os.path.isfile(os.path.join(ordner, mcp)):
        fehler.extend(mcp_antwortet(os.path.join(ordner, mcp)))
    return d, fehler


MCP_PFLICHT = ("tools/list", "resources/list", "prompts/list", "ping")
MCP_ERGEBNIS_PFLICHT = ("ping",)   # hier reicht kein Fehler: nanobot wertet einen ping-Fehler als „Server kaputt“


def mcp_antwortet(skript, zeit=15):
    """Startet den MCP-Server kurz und prüft: Jede Anfrage bekommt eine Antwort (Ergebnis oder Fehler).
    Clients wie nanobot fragen beim Start resources/list und prompts/list ab und warten sonst ewig.
    Startet der Server ohne Einrichtung gar nicht (z. B. fehlende URL), wird nicht bemängelt."""
    zeilen = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                          "clientInfo": {"name": "clau-vertrag", "version": "1"}}},
              {"jsonrpc": "2.0", "method": "notifications/initialized"}]
    zeilen += [{"jsonrpc": "2.0", "id": i + 2, "method": m} for i, m in enumerate(MCP_PFLICHT)]
    eingabe = "".join(json.dumps(z) + "\n" for z in zeilen)
    try:
        r = subprocess.run([sys.executable, skript], input=eingabe, capture_output=True, text=True,
                           timeout=zeit, cwd=os.path.dirname(skript))
        ausgabe = r.stdout
    except subprocess.TimeoutExpired as e:
        ausgabe = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
    except OSError:
        return []
    ids, ergebnis = set(), set()
    for z in ausgabe.splitlines():
        try:
            o = json.loads(z)
        except ValueError:
            continue
        if isinstance(o, dict) and ("result" in o or "error" in o):
            ids.add(o.get("id"))
            if "result" in o:
                ergebnis.add(o.get("id"))
    if 1 not in ids:
        return []   # startet ohne Einrichtung nicht → kein Urteil
    fehler = ["MCP antwortet nicht auf %s (muss Ergebnis oder JSON-RPC-Fehler liefern, sonst hängt z. B. "
              "der Telegram-Bot beim Start)" % m for i, m in enumerate(MCP_PFLICHT) if i + 2 not in ids]
    fehler += ["MCP muss %s mit einem Ergebnis beantworten (leeres {} genügt), nicht mit einem Fehler – sonst "
               "meldet nanobot jeden Werkzeugaufruf als fehlgeschlagen" % m
               for i, m in enumerate(MCP_PFLICHT) if m in MCP_ERGEBNIS_PFLICHT and i + 2 in ids and i + 2 not in ergebnis]
    return fehler


SITZUNG_MCP_RESERVIERT = ("clau_sitzung", "pi_sub", "clau_spawn")


def _sitzung_mcp_pruefen(d, ordner):
    """Feld 'sitzung_mcp': zusätzliche MCP-Server nur für Claude-Code-Sitzungen des Plugins.
    Liste von {name, skript, anleitung?}; skript (bash) und anleitung (Markdown) liegen im Plugin-Ordner."""
    sm = d.get("sitzung_mcp")
    if sm is None:
        return []
    if not isinstance(sm, builtins.list):
        return ["sitzung_mcp muss eine Liste sein"]
    fehler, namen = [], set()
    for i, e in enumerate(sm):
        if not isinstance(e, dict):
            fehler.append("sitzung_mcp[%d] muss ein Objekt sein" % i)
            continue
        n = e.get("name")
        if not isinstance(n, str) or not NAME_RE.match(n) or n in SITZUNG_MCP_RESERVIERT or n == d.get("name") or n in namen:
            fehler.append("sitzung_mcp[%d].name ungültig, reserviert oder doppelt: %r" % (i, n))
        namen.add(n)
        for feld, pflicht in (("skript", True), ("anleitung", False)):
            w = e.get(feld)
            if w is None and not pflicht:
                continue
            if not isinstance(w, str) or not w or not _im_ordner(ordner, w):
                fehler.append("sitzung_mcp[%d].%s muss im Plugin-Ordner liegen" % (i, feld))
            elif not os.path.isfile(os.path.join(ordner, w)):
                fehler.append("sitzung_mcp[%d].%s fehlt: %s" % (i, feld, w))
    return fehler


def sitzung_mcp(name):
    """Zusätzliche Sitzungs-MCP-Server eines Plugins: [{name, skript (absolut), anleitung (absolut oder '')}]."""
    p = _plugin(name)
    if p is None:
        return []
    aus = []
    for e in p.get("sitzung_mcp") or []:
        if not isinstance(e, dict) or not isinstance(e.get("skript"), str) or not _im_ordner(p["ordner"], e["skript"]):
            continue
        skript = os.path.join(p["ordner"], e["skript"])
        if not os.path.isfile(skript) or not NAME_RE.match(str(e.get("name") or "")):
            continue
        anl = e.get("anleitung")
        anl = os.path.join(p["ordner"], anl) if isinstance(anl, str) and _im_ordner(p["ordner"], anl) else ""
        aus.append({"name": e["name"], "skript": skript, "anleitung": anl if anl and os.path.isfile(anl) else ""})
    return aus


def _einrichtung_pruefen(d, ordner):
    """Feld 'einrichtung': Liste von {key, frage, art, standard, anlegen}.
    Jeder Key muss auch in 'konfig' stehen; art muss bekannt sein."""
    fehler = []
    ein = d.get("einrichtung")
    if ein is None:
        return fehler
    if not isinstance(ein, builtins.list):
        return ["einrichtung muss eine Liste sein"]
    konfig = d.get("konfig") or []
    for i, e in enumerate(ein):
        if not isinstance(e, dict):
            fehler.append("einrichtung[%d] muss ein Objekt sein" % i)
            continue
        key = e.get("key")
        if not isinstance(key, str) or not key.startswith("CLAU_"):
            fehler.append("einrichtung[%d].key muss mit CLAU_ beginnen (ist %r)" % (i, key))
        elif key not in konfig:
            fehler.append("einrichtung-Key %s fehlt in konfig" % key)
        art = e.get("art", "text")
        if art not in ARTE:
            fehler.append("einrichtung[%d].art unbekannt: %r (erlaubt: %s)" % (i, art, ", ".join(ARTE)))
        if "anlegen" in e and not isinstance(e["anlegen"], bool):
            fehler.append("einrichtung[%d].anlegen muss true/false sein" % i)
        w = e.get("werte")
        if w is not None and not (isinstance(w, builtins.list) and w and all(isinstance(x, str) and x for x in w)):
            fehler.append("einrichtung[%d].werte muss eine nichtleere Liste von Strings sein" % i)
    return fehler


def _agent_pruefen(d, ordner):
    """Feld 'agent': {harness, modell, arbeitsordner, auftrag}. auftrag (agent.md)
    muss im Plugin-Ordner liegen (kein ../, kein absoluter Pfad)."""
    fehler = []
    a = d.get("agent")
    if a is None:
        return fehler
    if not isinstance(a, dict):
        return ["agent muss ein Objekt sein"]
    harness = a.get("harness", "claude")
    if harness != "claude":
        fehler.append("agent.harness 'noch nicht unterstützt': nur 'claude' (ist %r)" % harness)
    auftrag = a.get("auftrag")
    if auftrag is not None:
        if not isinstance(auftrag, str) or auftrag.startswith("/") or os.path.isabs(auftrag):
            fehler.append("agent.auftrag muss ein relativer Pfad im Plugin-Ordner sein")
        elif ".." in auftrag.split("/"):
            fehler.append("agent.auftrag darf kein ../ enthalten")
        elif not os.path.isfile(os.path.join(ordner, auftrag)):
            fehler.append("agent.auftrag existiert nicht: %s" % auftrag)
    arw = a.get("arbeitsordner")
    if arw is not None and not isinstance(arw, str):
        fehler.append("agent.arbeitsordner muss ein String sein")
    return fehler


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
        # Rangfolge wie beim Start: Umgebung > dauerhafter Zustand (AKTIV) > Standard
        aktuell = os.environ.get(w) or _conf_laden(p["name"]).get("AKTIV") or p["standard"]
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

def _repo_name(quelle):
    """Plugin-Name aus der Quelle ableiten (letzter Pfadteil, ohne .git, ohne -mcp[-server]-Endung nicht gekürzt)."""
    n = re.sub(r"\.git$", "", quelle.rstrip("/")).replace("\\", "/").split("/")[-1].split(":")[-1].lower()
    n = re.sub(r"[^a-z0-9_-]", "-", n).strip("-")
    return n[:40]


def _start_erkennen(dest):
    """Startbefehl für ein fremdes Repo ohne plugin.json erraten (nur anzeigen, nichts ausführen).
    Python (pyproject.toml mit [project.scripts]) → uvx --from {ordner} <script> [stdio]. Sonst None."""
    py = os.path.join(dest, "pyproject.toml")
    if not os.path.isfile(py):
        return None
    try:
        import tomllib
        with open(py, "rb") as f:
            skripte = (tomllib.load(f).get("project") or {}).get("scripts") or {}
    except Exception:
        return None
    if not skripte:
        return None
    skript = sorted(skripte)[0]
    befehl = "uvx --from {ordner} %s" % skript
    for rd in ("README.md", "README.rst", "README"):
        try:
            with open(os.path.join(dest, rd), encoding="utf-8", errors="replace") as f:
                if re.search(re.escape(skript) + r"\s+stdio\b", f.read()):
                    return befehl + " stdio"
        except OSError:
            pass
    return befehl


def _befehl_zerlegen(befehl):
    """'uvx --from {ordner} x stdio' → {"command": "uvx", "args": [...]} oder None (Programm nicht erlaubt)."""
    try:
        teile = shlex.split(befehl)
    except ValueError:
        return None
    if not teile or teile[0] not in START_PROGRAMME:
        return None
    return {"command": teile[0], "args": teile[1:]}


def _extern_plugin_json(name, titel, start):
    return {"name": name, "titel": titel, "schalter": "CLAU_" + name.upper().replace("-", "_"),
            "standard": "0", "start": start, "konfig": [], "dienst": None}


def add(quelle, name, ja, befehl=None):
    kurz = quelle
    quelle = _quelle_aufloesen(quelle)
    if befehl is None and kurz in KATALOG_BEFEHL:
        befehl = KATALOG_BEFEHL[kurz]
    # Zwischenordner neben dem Zielordner (gleiches Dateisystem → Verschieben ist atomar, auch auf Windows)
    try:
        os.makedirs(os.path.dirname(PLUGINS_USER), exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".clau-plugin-add.", dir=os.path.dirname(PLUGINS_USER))
    except OSError:
        tmp = tempfile.mkdtemp(prefix="clau-plugin-add.")
    dest = os.path.join(tmp, "clone")
    try:
        if quelle.startswith("-"):
            print("Quelle ungültig: %r" % quelle, file=sys.stderr)
            return 1
        rc, err = _klonen(quelle, dest)
        if rc != 0:
            print("Klonen fehlgeschlagen: %s" % err, file=sys.stderr)
            return 1
        extern = befehl is not None or not os.path.isfile(os.path.join(dest, "plugin.json"))
        if extern:
            # Fremder MCP-Server ohne plugin.json: plugin.json selbst erzeugen, nichts ausführen.
            if befehl is None:
                befehl = _start_erkennen(dest)
                if befehl is None:
                    print("Kein plugin.json und kein Startbefehl erkennbar — nichts installiert.\n"
                          "Startbefehl angeben, z. B.: --befehl \"uvx --from {ordner} <programm> stdio\"", file=sys.stderr)
                    return 1
            start = _befehl_zerlegen(befehl)
            if start is None:
                print("Startbefehl ungültig oder Programm nicht erlaubt (%s): %r" % (", ".join(START_PROGRAMME), befehl), file=sys.stderr)
                return 1
            plugin_name = name or kurz if kurz in KATALOG else (name or _repo_name(quelle))
            if not NAME_RE.match(plugin_name or ""):
                print("Name ungültig: %r (muss [a-z0-9_-]{1,40} sein)" % plugin_name, file=sys.stderr)
                return 1
            d = _extern_plugin_json(plugin_name, "%s (fremder MCP-Server)" % plugin_name, start)
            fehler = _start_pruefen(start)
            if fehler:
                print("Vertrag verletzt — nichts installiert:", file=sys.stderr)
                for f in fehler:
                    print("  - %s" % f, file=sys.stderr)
                return 1
        else:
            d, fehler = vertrag_pruefen(dest)
            if fehler:
                print("Vertrag verletzt — nichts installiert:", file=sys.stderr)
                for f in fehler:
                    print("  - %s" % f, file=sys.stderr)
                return 1
        plugin_name = name or d["name"]
        if extern and kurz in KATALOG and not name:
            plugin_name = kurz
        if not NAME_RE.match(plugin_name):
            print("Name ungültig: %r (muss [a-z0-9_-]{1,40} sein)" % plugin_name, file=sys.stderr)
            return 1
        _lizenz_zeigen(dest)
        commit = _git_head(dest)
        herkunft = _git_origin(dest) or quelle
        print("Plugin:    %s" % plugin_name)
        print("Titel:     %s" % d.get("titel", plugin_name))
        print("Schalter:  %s (Standard %s)" % (d.get("schalter", "?"), d.get("standard", "0")))
        if extern:
            print("Start:     %s %s" % (d["start"]["command"], " ".join(d["start"]["args"])))
            print("ACHTUNG:   Fremdcode – der Server läuft mit deinen Rechten, sobald das Plugin eingeschaltet wird.")
        else:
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
        ziel = os.path.join(PLUGINS_USER, plugin_name)
        shutil.move(dest, ziel)
        if extern:
            with open(os.path.join(ziel, "plugin.json"), "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
            # plugin.json gehört nicht ins Fremd-Repo: git pull soll nie daran scheitern
            try:
                with open(os.path.join(ziel, ".git", "info", "exclude"), "a", encoding="utf-8") as f:
                    f.write("\nplugin.json\n")
            except OSError:
                pass
        print("Installiert: %s" % os.path.join(PLUGINS_USER, plugin_name))
        print("Weiter: clau --plugin-setup %s   (danach ggf. clau --plugin-on %s)" % (plugin_name, plugin_name))
        return 0
    finally:
        _rmtree(tmp)


# ── update ─────────────────────────────────────────────────────────────────

def update(name=None, ja=False):
    gefunden = False
    fehlgeschlagen = 0
    for p in finden():
        if p["ort"] != "benutzer" or not p.get("repo"):
            continue
        if name and p["name"] != name:
            continue
        gefunden = True
        ordner = p["ordner"]
        alt = _git_head(ordner)
        if p.get("start"):
            # Fremdcode: neuen Stand erst holen und anzeigen, übernehmen nur nach Bestätigung
            rc, err = _git_run(["-C", ordner, "fetch", "--depth", "1", "origin"])
            if rc != 0:
                print("Update %s fehlgeschlagen: %s" % (p["name"], err), file=sys.stderr)
                fehlgeschlagen += 1
                continue
            neu = (_git_laufen(ordner, "rev-parse", "FETCH_HEAD") or "").strip()
            if not neu or neu == alt:
                print("%s: aktuell (%s)" % (p["name"], alt[:8] or "?"))
                continue
            print("%s: neuer Stand %s (installiert %s) – Fremdcode!" % (p["name"], neu[:8], alt[:8] or "?"))
            if not _bestätigen("Fremden Code jetzt übernehmen?", ja):
                print("Nicht übernommen (Update nur mit Bestätigung oder --yes).")
                continue
            rc, err = _git_run(["-C", ordner, "reset", "--hard", "FETCH_HEAD"])
            print("%s: %s → %s" % (p["name"], alt[:8] or "?", _git_head(ordner)[:8] or "?") if rc == 0
                  else "Update %s fehlgeschlagen: %s" % (p["name"], err))
            fehlgeschlagen += 0 if rc == 0 else 1
            continue
        rc, err = _git_run(["-C", ordner, "pull", "--ff-only"])
        if rc != 0:
            print("Update %s fehlgeschlagen: %s" % (p["name"], err), file=sys.stderr)
            fehlgeschlagen += 1
            continue
        neu = _git_head(ordner)
        print("%s: %s → %s" % (p["name"], (alt[:8] or "?"), (neu[:8] or "?")))
        d, fehler = vertrag_pruefen(ordner)
        if fehler:
            print("Vertrag verletzt nach Update — zurück auf %s" % (alt[:8] or "?"), file=sys.stderr)
            _git_run(["-C", ordner, "reset", "--hard", alt])
            print("Zurückgesetzt auf %s" % (alt[:8] or "?"))
        else:
            print("Vertrag in Ordnung.")
    if name and not gefunden:
        print("Kein Benutzer-Repo-Plugin mit Namen '%s'." % name, file=sys.stderr)
        return 1
    return 1 if fehlgeschlagen else 0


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
    _rmtree(o)
    print("Entfernt: %s" % o)
    return 0


# ── einrichten ───────────────────────────────────────────────────────────────

def _wert_bitten(d, aktuell, interaktiv):
    """Fragwert für ein Einrichtungs-Feld. Liefert (wert, ok)."""
    key, frage, art = d["key"], d.get("frage", d["key"]), d.get("art", "text")
    std = d.get("standard", "")
    if not interaktiv:
        return (aktuell if aktuell != "" else std), True
    hinweis = "[%s]: " % (aktuell if aktuell != "" else std)
    if art == "geheim":
        v = getpass.getpass("%s %s" % (frage, hinweis))
    else:
        v = input("%s %s" % (frage, hinweis)).strip()
    if v == "":
        v = aktuell if aktuell != "" else std
    return v, True


def _wert_erlaubt(d, wert):
    """Hat das Feld eine Werteliste ("werte"), ist nur ein Wert daraus (oder leer) zulässig."""
    return not d.get("werte") or wert == "" or wert in d["werte"]


def _ordner_sichern(name, d, wert, interaktiv):
    """ordner/datei: Pfad expandieren; muss existieren oder (anlegen) nach Rückfrage anlegen."""
    wert = os.path.expanduser(wert)
    if os.path.exists(wert):
        return wert, True
    if d.get("anlegen") and d.get("art") == "ordner":
        if not interaktiv:
            os.makedirs(wert, exist_ok=True)
            return wert, True
        a = input("Ordner %s existiert nicht — anlegen? [j/N]: " % wert).strip().lower()
        if a in ("j", "ja", "y", "yes"):
            os.makedirs(wert, exist_ok=True)
            return wert, True
        return wert, False
    print("Fehler: %s existiert nicht: %s" % (d.get("art", "?"), wert), file=sys.stderr)
    return wert, False


def einrichten(name, setze, interaktiv):
    """Einrichtungswerte abfragen/übernehmen und speichern. Rückgabe 0/1."""
    p = _plugin(name)
    if p is None:
        print("Kein Plugin mit Namen '%s'." % name, file=sys.stderr)
        return 1
    defs = p.get("einrichtung") or []
    setze_d = {}
    for s in setze:
        if "=" in s:
            k, v = s.split("=", 1)
            setze_d[k] = v
    if not defs and not p.get("agent"):
        print("Plugin '%s' hat kein einrichtung/agent-Feld — nichts zu konfigurieren." % name)
        return 0
    werte = {}
    for d in defs:
        key = d["key"]
        if key in setze_d:
            wert = setze_d[key]
        else:
            aktuell = _aktiver_wert(name, d)
            wert, _ = _wert_bitten(d, aktuell, interaktiv)
            while interaktiv and not _wert_erlaubt(d, wert):
                print("Ungültig: %s – erlaubt: %s (oder leer)." % (wert, ", ".join(d["werte"])), file=sys.stderr)
                wert, _ = _wert_bitten(d, aktuell, interaktiv)
        if not _wert_erlaubt(d, wert):
            print("Ungültig für %s: %r – erlaubt: %s (oder leer)." % (key, wert, ", ".join(d["werte"])), file=sys.stderr)
            return 1
        if d.get("art") in ("ordner", "datei"):
            wert, ok = _ordner_sichern(name, d, wert, interaktiv)
            if not ok:
                return 1
        werte[key] = wert
    # Fach-Agent: Modell + Effort (Nachtrag)
    if p.get("agent"):
        pre = "CLAU_%s_AGENT_" % name.upper()
        for feld, std, frage in (("MODELL", "", "Modell für den Fach-Agenten"),
                                 ("EFFORT", "medium", "Effort für den Fach-Agenten (low|medium|high)")):
            key = pre + feld
            if key in setze_d:
                werte[key] = setze_d[key]
            else:
                aktuell = _conf_laden(name).get(key, "")
                v, _ = _wert_bitten({"key": key, "frage": frage, "art": "text", "standard": std},
                                    aktuell, interaktiv)
                if feld == "EFFORT" and v not in EFFORTS:
                    print("Effort muss low|medium|high sein (ist %r)." % v, file=sys.stderr)
                    return 1
                werte[key] = v
    # speichern: geheim in eigene Datei, Rest in conf
    for d in defs:
        key = d["key"]
        if d.get("art") == "geheim":
            _geheim_schreiben(name, key, werte[key])
    nicht_geheim = {k: v for k, v in werte.items() if not any(
        e["key"] == k and e.get("art") == "geheim" for e in defs)}
    _conf_schreiben(name, nicht_geheim)
    print("Einrichtung gespeichert: %s" % _conf_pfad(name))
    # Nach der Einrichtung ist ein neues Plugin noch aus – sagen bzw. anbieten.
    if aktiv(name) != "1":
        if interaktiv:
            a = input("Plugin '%s' ist aus — jetzt dauerhaft einschalten? [J/n]: " % name).strip().lower()
            if a in ("", "j", "ja", "y", "yes"):
                setze_aktiv(name, "1")
                print("Plugin %s eingeschaltet (dauerhaft)." % name)
                return 0
        print("Plugin '%s' ist aus. Einschalten: clau --plugin-on %s" % (name, name))
    return 0


# ── Fach-Agent: Befehlszeile bauen ───────────────────────────────────────────

def _agent_modell(name, arg_modell):
    """Priorität: -m > Plugin-conf CLAU_<NAME>_AGENT_MODELL > agent.modell > CLAU_MODEL (Umgebung)."""
    if arg_modell:
        return arg_modell
    conf = _conf_laden(name)
    if conf.get("CLAU_%s_AGENT_MODELL" % name.upper()):
        return conf["CLAU_%s_AGENT_MODELL" % name.upper()]
    p = _plugin(name)
    a = (p.get("agent") or {}) if p else {}
    if a.get("modell"):
        return a["modell"]
    return os.environ.get("CLAU_MODEL", "")


def _agent_befehl(name, arg_modell, harness):
    """Baut die Befehlszeile für den Fach-Agenten. Liefert (cd_ordner, [claude-args])."""
    p = _plugin(name)
    if p is None:
        return None, None
    a = p.get("agent") or {}
    import claude_schalter
    if not claude_schalter.an():
        return None, "Fehler: Der Fach-Agent %s." % claude_schalter.SATZ
    if (a.get("harness", "claude") != "claude") or (harness and harness != "claude"):
        return None, "Fehler: Harness nur 'claude' unterstützt (ist %r)." % (harness or a.get("harness", "claude"))
    conf = _conf_laden(name)
    modell = _agent_modell(name, arg_modell)
    effort = conf.get("CLAU_%s_AGENT_EFFORT" % name.upper(), "medium")
    # Arbeitsordner: agent.arbeitsordner = Name eines Konfig-Schlüssels, dessen Wert der Pfad ist
    ref = a.get("arbeitsordner", "")
    arw = conf.get(ref, "") if ref else ""
    arw = os.path.expanduser(arw) or "."
    # nur dieses Plugin als MCP-Server (Schalter erzwungen, Werte aus conf)
    pairs = [p["schalter"] + "=1"]
    for k, v in conf.items():
        if k != "AKTIV" and v != "":
            pairs.append("%s=%s" % (k, v))
    srv = _server_json_erzwungen(name, pairs)
    cfg = tempfile.NamedTemporaryFile("w", prefix="clau-agent-mcp-", suffix=".json", delete=False)
    json.dump({"mcpServers": {name: srv}}, cfg, ensure_ascii=False)
    cfg.close()
    args = ["claude", "--mcp-config", cfg.name, "--strict-mcp-config"]
    auftrag = a.get("auftrag")
    if auftrag:
        args += ["--append-system-prompt-file", os.path.join(p["ordner"], auftrag)]
    if modell:
        args += ["--model", modell]
    args += ["--effort", effort]
    return arw, args


def _server_json_erzwungen(name, pairs):
    """Server-JSON für ein Plugin, unabhängig vom Schalter (für den Fach-Agenten)."""
    w = werte(pairs)
    for p in finden():
        if p["name"] != name:
            continue
        if p.get("start"):
            e = _start_eintrag(p)
            if e:
                e["env"] = {k: w[k] for k in p["konfig"] if w.get(k)}
            return e
        if not os.path.isfile(p["skript"]):
            return None
        env = {k: w[k] for k in p["konfig"] if w.get(k)}
        env["PYTHONPATH"] = CLAU_DIR + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        return {"type": "stdio",
                "command": os.environ.get("CLAU_PYTHON_EXE") or "python3",
                "args": [p["skript"]], "env": env}
    return None


def agent(name, arg_modell, harness, trocken, argv=False):
    arw, args = _agent_befehl(name, arg_modell, harness)
    if isinstance(args, str):  # Fehlermeldung, keine Befehlsliste
        print(args, file=sys.stderr)
        return 1
    if args is None:  # Plugin nicht gefunden
        print("Fehler: kein Plugin '%s'." % name, file=sys.stderr)
        return 1
    if trocken:
        print("cd %s && %s" % (shlex.quote(arw), " ".join(shlex.quote(x) for x in args)))
        return 0
    if argv:
        # Für clau.sh: Arbeitsordner und Argumente je eine Zeile (kein eval nötig)
        if any("\n" in x for x in [arw] + args):
            print("Fehler: Zeilenumbruch in Pfad/Argument.", file=sys.stderr)
            return 1
        print(arw)
        for x in args:
            print(x)
        return 0
    return None  # nicht trocken → clau.sh übernimmt die Ausführung


def _args_einrichten(arg):
    """einrichten NAME [--setze K=V ...] zerlegen → (name, [setze])."""
    setze = []
    rest = []
    i = 0
    while i < len(arg):
        if arg[i] == "--setze":
            i += 1
            if i < len(arg):
                setze.append(arg[i])
        else:
            rest.append(arg[i])
        i += 1
    name = rest[0] if rest else None
    return name, setze


def _args_agent(arg):
    """agent NAME [-m MODELL] [--harness H] [--trocken|--argv] zerlegen."""
    name, modell, harness, trocken = None, None, None, False
    if "--argv" in arg:
        trocken = "argv"
    i = 0
    while i < len(arg):
        a = arg[i]
        if a == "-m":
            i += 1
            modell = arg[i] if i < len(arg) else None
        elif a == "--harness":
            i += 1
            harness = arg[i] if i < len(arg) else None
        elif a == "--trocken":
            trocken = True
        elif a == "--argv":
            pass
        elif not a.startswith("-") and name is None:
            name = a
        i += 1
    return name, modell, harness, trocken


def _args_add(arg):
    """add QUELLE [NAME] [--befehl "…"] [--yes] zerlegen → (quelle, name, ja, befehl)."""
    ja = "--yes" in arg
    befehl = None
    rest = []
    it = iter([a for a in arg if a != "--yes"])
    for a in it:
        if a == "--befehl":
            befehl = next(it, None)
        else:
            rest.append(a)
    if not rest:
        return None, None, ja, befehl
    quelle = rest[0]
    name = rest[1] if len(rest) > 1 else None
    return quelle, name, ja, befehl


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:])
    if cmd == "list":
        list()
    elif cmd == "konfig" and args:
        konfig(args[0])
    elif cmd == "dienst" and args:
        dienst(args[0])
    elif cmd == "server" and args:
        server(args[0], args[1:])
    elif cmd == "repo-list":
        repo_list()
    elif cmd == "aktionen" and args:
        aktionen(args[0])
    elif cmd == "menue-liste":
        menue_liste()
    elif cmd == "add":
        quelle, name, ja, befehl = _args_add(args)
        if not quelle:
            print("add erwartet: <git-url oder Pfad> [name] [--befehl \"…\"] [--yes]", file=sys.stderr)
            sys.exit(1)
        sys.exit(add(quelle, name, ja, befehl))
    elif cmd == "update":
        _rest = [a for a in args if a != "--yes"]
        sys.exit(update(_rest[0] if _rest else None, "--yes" in args))
    elif cmd == "remove":
        ja = "--yes" in args
        rest = [a for a in args if a != "--yes"]
        if not rest:
            print("remove erwartet: <name> [--yes]", file=sys.stderr)
            sys.exit(1)
        sys.exit(remove(rest[0], ja))
    elif cmd == "einrichten":
        name, setze = _args_einrichten(args)
        if not name:
            print("einrichten erwartet: <name> [--setze KEY=WERT ...]", file=sys.stderr)
            sys.exit(1)
        interaktiv = sys.stdin.isatty() and not setze
        sys.exit(einrichten(name, setze, interaktiv))
    elif cmd == "agent":
        name, modell, harness, trocken = _args_agent(args)
        if not name:
            print("agent erwartet: <name> [-m MODELL] [--harness claude] [--trocken]", file=sys.stderr)
            sys.exit(1)
        r = agent(name, modell, harness, trocken is True, argv=(trocken == "argv"))
        sys.exit(0 if r is None else r)
    elif cmd == "aktiv":
        if not args:
            print("aktiv erwartet: <name>", file=sys.stderr)
            sys.exit(1)
        print(aktiv(args[0]))
    elif cmd == "setze-aktiv":
        if len(args) < 2:
            print("setze-aktiv erwartet: <name> <0|1>", file=sys.stderr)
            sys.exit(1)
        setze_aktiv(args[0], args[1])
    else:
        print("Unbekannter Befehl: %s" % cmd, file=sys.stderr)
        sys.exit(1)
