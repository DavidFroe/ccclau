#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
clau_sitzungen.py — Dienst: Plugin-Sitzungen (nanobot steuert Claude Code).

Verwaltet Claude-Code-Sitzungen im Stream-JSON-Modus: ein Plugin pro Sitzung,
Prozess starten/lesen, Zustände, Verlauf (JSONL), Parallelitäts-Grenze (MAX),
Leerlauf-Pause, Kontext-Rücksetzung. Nur lokal (127.0.0.1). Nur Python-Standardbibliothek.

Sitzung = {id, plugin, titel, claude_session_id, modell, effort, zustand,
           letzte_aktivitaet, kontext_tokens, ...}
Gespeichert: ~/.local/share/clau/sitzungen/<id>.json (600), Verlauf daneben als .jsonl.
"""

import json
import shutil
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

CLAU_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CLAU_DIR)
import claude_schalter  # noqa: E402
SITZUNGEN_DIR = os.environ.get(
    "CLAU_SITZUNGEN_DIR",
    os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "sitzungen"))
PROXY_LOG_DIR = os.path.join(
    os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~") + "/.cache"),
    "clau", "sitzungen", "proxy")

ZUSTAEND = ("laeuft", "wartet_auf_antwort", "bereit", "pausiert", "beendet")

# Modell-Kontext (Token) für die 70-%-Schwelle; Default 200k.
MODELL_KONTEXT = {
    "owl:351": 1000000, "owl:361": 1000000,
    "claude-sonnet-4-6": 200000, "claude-opus-4-1": 200000,
    "sonnet": 200000, "opus": 200000, "haiku": 200000,
}
KONTEXT_DEFAULT = 200000


def jetzt_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _umg_zahl(name, standard):
    v = os.environ.get(name, "")
    try:
        return int(v) if v.strip() else standard
    except ValueError:
        return standard


def _rollen_zahl(rolle, feld):
    try:
        import rollen
        return rollen.zahl(rolle, feld)
    except Exception:
        return None


def max_sitzungen():
    """Gleichzeitige Harness-Sitzungen (der Bot zählt nicht mit): Umgebung CLAU_SITZUNGEN_MAX, sonst
    Einstellung subagent/parallel (clau → Rollen), Standard 1."""
    if os.environ.get("CLAU_SITZUNGEN_MAX", "").strip():
        return max(1, _umg_zahl("CLAU_SITZUNGEN_MAX", 1))
    return max(1, _rollen_zahl("subagent", "parallel") or 1)


def debug_stufe():
    """Meldestufe an den Nutzer: 0 alles, 1 jeder Denkschritt, 2 jeder erledigte Punkt, 3 nur Endbericht."""
    if os.environ.get("CLAU_SITZUNG_DEBUG", "").strip().isdigit():
        return min(3, int(os.environ["CLAU_SITZUNG_DEBUG"]))
    v = _rollen_zahl("subagent", "debug")
    return 3 if v is None else v


def status_minuten():
    """Abstand der Statusmeldung „ich bin noch dran“ in Minuten (0 = aus)."""
    if os.environ.get("CLAU_SITZUNG_STATUS_MIN", "").strip().isdigit():
        return int(os.environ["CLAU_SITZUNG_STATUS_MIN"])
    v = _rollen_zahl("nanobot", "statusmeldung")
    return 20 if v is None else v


def leerlauf_sekunden():
    return _umg_zahl("CLAU_SITZUNG_LEERLAUF", 7200)


def kontext_max(modell):
    """Absolutes Limit (Token). CLAU_SITZUNG_KONTEXT_MAX setzt absolut,
    sonst 70 % des Modell-Kontexts."""
    abs_wert = os.environ.get("CLAU_SITZUNG_KONTEXT_MAX", "").strip()
    if abs_wert.isdigit():
        return int(abs_wert)
    basis = MODELL_KONTEXT.get(modell) or kontext_fenster(modell) or KONTEXT_DEFAULT
    return int(basis * 0.70)


def rechte_fuer(plugin):
    """weit (Standard) oder normal — CLAU_<NAME>_RECHTE."""
    v = os.environ.get("CLAU_%s_RECHTE" % plugin.upper(), "weit").strip().lower()
    return v if v in ("weit", "normal") else "weit"


# ── Datei-Helfer (600, atomar) ─────────────────────────────────────────────

def _schreib_600(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    tmp = pfad + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(inhalt)
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)


def _schreib_json_600(pfad, daten):
    _schreib_600(pfad, json.dumps(daten, ensure_ascii=False, indent=2) + "\n")


def _lese_json(pfad):
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def sitzung_pfad(sid):
    return os.path.join(SITZUNGEN_DIR, sid + ".json")


def verlauf_pfad(sid):
    return os.path.join(SITZUNGEN_DIR, sid + ".jsonl")


PROJEKT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
PROJEKT_NOTIZ_MAX = 6000


def projektordner_fuer(plugin, projekt):
    """Projektordner <agent.arbeitsordner des Plugins>/<projekt>. Liefert (pfad, fehler); der Pfad liegt sicher
    unterhalb der Wurzel (kein .., keine Symlinks hinaus)."""
    if not PROJEKT_RE.match(projekt or "") or projekt in (".", ".."):
        return None, "Projektname ungültig: %r" % (projekt,)
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import plugins
        p = _plugin_eintrag(plugin) or {}
        ref = (p.get("agent") or {}).get("arbeitsordner", "")
        wurzel = os.path.expanduser(plugins._conf_laden(plugin).get(ref, "")) if ref else ""
    except Exception:
        wurzel = ""
    if not wurzel or not os.path.isdir(wurzel):
        return None, "Das Plugin '%s' hat keinen eingestellten Projektordner." % plugin
    pfad = os.path.realpath(os.path.join(wurzel, projekt))
    if os.path.dirname(pfad) != os.path.realpath(wurzel) or not os.path.isdir(pfad):
        return None, "Projektordner '%s' nicht gefunden (es gibt nur Projekte mit eigenem Ordner)." % projekt
    return pfad, None


def arbeitsordner_fuer(sid):
    return os.path.join(SITZUNGEN_DIR, sid, "arbeit")


# ── Sitzung ────────────────────────────────────────────────────────────────

class Sitzung:
    def __init__(self, daten):
        self.d = dict(daten)
        self.lock = threading.RLock()
        self.proc = None
        self.proxy_proc = None
        self.proxy_port = None
        self.reader = None
        self.zug_fertig = threading.Event()
        self.offene_frage = None
        self.frage_event = threading.Event()
        self.frage_antwort = None
        self._schliesse = False
        self.arbeit_seit = None         # Beginn des laufenden Auftrags (monotone Zeit)
        self.letzte_meldung = 0.0       # wann zuletzt etwas an den Nutzer ging
        self.rolle = None               # zuletzt gestartete Fachrolle (Preset) in diesem Auftrag
        self.plan_stand = None          # (Zeitstempel, erledigte Zeilen) von PLAN.md

    # -- Persistenz --
    @property
    def sid(self):
        return self.d["id"]

    def speichern(self):
        with self.lock:
            _schreib_json_600(sitzung_pfad(self.sid), self.oeffentlich())

    def oeffentlich(self):
        """Sicherer Snapshot ohne Prozess-/Proxy-Interna und Secrets."""
        d = {k: v for k, v in self.d.items()}
        d["offene_frage"] = self.offene_frage
        return d

    def setze(self, **kw):
        with self.lock:
            self.d.update(kw)
            self.d["letzte_aktivitaet"] = jetzt_iso()

    # -- Verlauf (JSONL) --
    def verlauf_hinzufuegen(self, rolle, text, kurz=None):
        text = (text or "").strip()
        if not text:
            return
        eintrag = {"t": jetzt_iso(), "rolle": rolle,
                   "text": text[:2000], "kurz": (kurz or text)[:200]}
        try:
            pfad = verlauf_pfad(self.sid)
            os.makedirs(os.path.dirname(pfad), exist_ok=True)
            with open(pfad, "a", encoding="utf-8") as f:
                f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
            os.chmod(pfad, 0o600)
        except OSError:
            pass

    def verlauf_lesen(self, n=20):
        pfad = verlauf_pfad(self.sid)
        if not os.path.isfile(pfad):
            return []
        zeilen = []
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                z = z.strip()
                if z:
                    try:
                        zeilen.append(json.loads(z))
                    except ValueError:
                        pass
        return zeilen[-n:]

    # -- Zustand-Hilfen --
    def ist_live(self):
        return self.proc is not None and self.proc.poll() is None


# ── Proxy (owl) ────────────────────────────────────────────────────────────

def _freier_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# Modelle, die Claude Code direkt beim Anbieter nutzt (Abo-Anmeldung, „claude auth login“) – ohne owl-Proxy
DIREKT_MODELLE = ("sonnet", "opus", "haiku", "fable")


def _rolle(feld):
    """Modelle je Rolle (rollen.py, ~/.config/clau/rollen.json) – Rolle „subagent“."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import rollen
        return rollen.wert("subagent", feld)
    except Exception:
        return ""


def standard_modell():
    return os.environ.get("CLAU_SITZUNGEN_MODELL") or _rolle("modell") or "sonnet"


def standard_effort():
    return os.environ.get("CLAU_SITZUNGEN_EFFORT") or _rolle("effort") or "medium"


def direkt(modell):
    return (modell or "").strip().lower() in DIREKT_MODELLE


def _global(schluessel, standard=""):
    """Wert aus der Umgebung, sonst aus ~/.config/clau/clau.conf. Der Sitzungsdienst läuft als systemd-Dienst
    ohne clau-Umgebung – ohne das gingen owl-Aufrufe unter „ccclau“ statt unter dem eingestellten Nutzer raus."""
    v = os.environ.get(schluessel, "")
    if v:
        return v
    pfad = os.environ.get("CLAU_GLOBAL_CONF") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "clau", "clau.conf")
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                m = re.match(r'^\s*%s=("([^"]*)"|[^\s#]*)' % re.escape(schluessel), zeile.strip())
                if m:
                    return (m.group(2) if m.group(2) is not None else m.group(1)) or standard
    except OSError:
        pass
    return standard


def owl_id(modell):
    """„owl:270“ → „270“: so erwartet owl_proxy das Zielmodell (OWL_MODEL)."""
    m = (modell or "").strip()
    return m[4:] if m.lower().startswith("owl:") else m


# Name, den Claude Code über den owl-Proxy anfragt (der Proxy nimmt OWL_MODEL) – wie owl_cli_model() in clau.sh
PLATZHALTER_MODELL = "claude-sonnet-4-6"


def proxy_starten(modell):
    """Startet einen owl-Proxy für das Modell. Liefert (proc, port) oder (None, None)."""
    script = os.path.join(CLAU_DIR, "owl_proxy.py")
    if not os.path.isfile(script):
        return None, None
    port = _freier_port()
    base = _global("OWL_BASE_URL").rstrip("/")
    if not base:
        return None, None
    env = dict(os.environ)
    env.update({
        "OWL_PROXY_PORT": str(port),
        "OWL_MODEL": owl_id(modell),
        "OWL_BASE_URL": base + "/v1",
        "OWL_PROXY_USER": _global("CLAU_QQ_USER", "ccclau"),
        "OWL_PROXY_TIMEOUT": os.environ.get("CLAU_OWL_TIMEOUT", "1800"),
    })
    os.makedirs(PROXY_LOG_DIR, exist_ok=True)
    log = open(os.path.join(PROXY_LOG_DIR, "proxy-%d.log" % port), "w")
    try:
        proc = subprocess.Popen(["python3", script, str(port)],
                                env=env, stdout=log, stderr=subprocess.STDOUT)
    except OSError:
        log.close()
        return None, None
    return proc, port


COMPACT_RESERVE = 33000     # wie clau.sh: Claude Code zieht von der Compact-Grenze noch ~33k ab


def kontext_fenster(modell):
    """Kontextfenster (Token) eines owl-/Anbieter-Modells wie clau.sh: backends.py ctx, sonst Modellliste im Cache
    (owl_models.json). 0 = unbekannt (dann gilt Claude Codes eigener Standard von 200k)."""
    owl = owl_id(modell)
    if not owl or direkt(modell):
        return 0
    try:
        r = subprocess.run([sys.executable, os.path.join(CLAU_DIR, "backends.py"), "ctx", owl],
                           capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
        if r.stdout.strip().isdigit() and int(r.stdout.strip()) > 0:
            return int(r.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"),
                         "clau", "owl_models.json")
    try:
        with open(cache, encoding="utf-8") as f:
            for m in json.load(f).get("data", []):
                if str(m.get("numerical_id")) == owl and int(m.get("context_window") or 0) > 0:
                    return int(m["context_window"])
    except (OSError, ValueError, AttributeError):
        pass
    return 0


def compact_fenster(cw):
    """Wert für CLAUDE_CODE_AUTO_COMPACT_WINDOW (wie clau.sh _apply_compact_window): Zielschwelle (80 % des Fensters,
    CLAU_AUTO_COMPACT_PCT) + Reserve, höchstens das Fenster, zwischen 100k und 1M. 0 = nicht setzen."""
    if cw <= 0:
        return 0
    pct = _umg_zahl("CLAU_AUTO_COMPACT_PCT", 80)
    w = min(cw * pct // 100 + COMPACT_RESERVE, cw)
    return max(100000, min(w, 1000000))


def prozess_umgebung(port, cw=0):
    env = dict(os.environ)
    if cw and compact_fenster(cw):
        env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = str(compact_fenster(cw))
    if port:
        env["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:%d" % port
        env["ANTHROPIC_API_KEY"] = "sk-ant-api03-owl-dummy-key-not-real"
    env["API_TIMEOUT_MS"] = "3600000"
    env["CLAUDE_STREAM_IDLE_TIMEOUT_MS"] = "1800000"
    env["CLAUDE_STREAM_FIRST_BYTE_TIMEOUT_MS"] = "1800000"
    env["CLAUDE_CODE_MAX_RETRIES"] = "10"
    return env


# ── Git (Hoheit des Dienstes) + Gitea-Repo ─────────────────────────────────

def _git(arw, *args, timeout=60):
    return subprocess.run(["git", "-C", arw, *args], capture_output=True,
                          text=True, timeout=timeout)


def git_init_fuer(arw):
    """Arbeitsordner als lokales Git-Repo (einmalig) + lokale Identität."""
    if not os.path.isdir(os.path.join(arw, ".git")):
        _git(arw, "init", "-q")
    _git(arw, "config", "user.email", "clau@localhost")
    _git(arw, "config", "user.name", "clau")


def sicherungspunkt(arw, meldung):
    """Commit des aktuellen Stands; leere Commits werden vermieden.
    Liefert die Commit-Hash oder None (nichts zu committen)."""
    _git(arw, "add", "-A")
    st = _git(arw, "status", "--porcelain")
    if not st.stdout.strip():
        return None
    c = _git(arw, "commit", "-q", "-m", meldung)
    if c.returncode != 0:
        return None
    return _git(arw, "rev-parse", "HEAD").stdout.strip() or None


def git_commits(arw, n=20):
    """Letzte n Commits als Liste {nr, hash, zeit, meldung} (nr 1 = neueste)."""
    c = _git(arw, "log", "-n", str(n), "--pretty=format:%H%x1f%ct%x1f%s")
    out = []
    for i, line in enumerate(c.stdout.splitlines(), 1):
        if not line.strip():
            continue
        p = line.split("\x1f")
        if len(p) < 3:
            continue
        out.append({"nr": i, "hash": p[0], "zeit": p[1], "meldung": p[2]})
    return out


def git_dateien_von(arw, hash_):
    c = _git(arw, "show", "--name-only", "--pretty=format:", hash_)
    return [l for l in c.stdout.splitlines() if l.strip()]


def git_unterschied(arw, hash_):
    c = _git(arw, "show", "--stat", "--oneline", hash_)
    return c.stdout.strip() or c.stderr.strip()


def git_zuruecksetzen(arw, hash_):
    """Stellt den Stand von hash_ per NEUEM Commit wieder her (niemals reset --hard)."""
    r = _git(arw, "checkout", hash_, "--", ".")
    if r.returncode != 0:
        return None, r.stderr.strip()[-200:] or "checkout fehlgeschlagen"
    return sicherungspunkt(arw, "Zurücksetzen auf %s" % hash_[:8]), None


def gitea_repo_fuer(arw):
    """Legt das Gitea-Repo für den Arbeitsordner an (best-effort).
    {} wenn Gitea nicht verfügbar — die Sitzung läuft dann ohne Repo weiter."""
    try:
        import gitea_mgr
    except Exception:
        return {}
    try:
        info = gitea_mgr.project(arw, "claude")
    except Exception:
        return {}
    if not info or not info.get("repo"):
        return {}
    return {"repo": info.get("repo"), "repo_url": info.get("repo_url", "")}


def gitea_lease_halten():
    """Dienst hält eine Gitea-Lease (best-effort), damit Gitea mitläuft."""
    try:
        import gitea_mgr
        gitea_mgr.up(os.getpid())
    except Exception:
        pass


# ── Dateiablage (Nutzer-Dateien über den Bot) ──────────────────────────────

def media_ordner():
    return os.environ.get("CLAU_SITZUNG_MEDIA_DIR") or os.path.join(
        os.path.expanduser("~"), ".local", "share", "clau", "nanobot", "media")


def datei_max_bytes():
    return _umg_zahl("CLAU_SITZUNG_DATEI_MAX_MB", 50) * 1024 * 1024


ORDNER_STANDARD = {
    "eingang": "Unsortiertes vom Nutzer",
    "datenblaetter": "PDF-Datenblätter",
    "bilder": "Fotos, Skizzen, Screenshots",
    "bibliothek-quellen": "Vorlagen für Symbole/Footprints",
    "export": "Ergebnisse",
}


def ordner_struktur(plugin):
    """Ordnerstruktur aus plugin.json-Feld 'ordner', sonst Standard."""
    p = _plugin_eintrag(plugin)
    if p is not None:
        try:
            with open(os.path.join(p["ordner"], "plugin.json"), encoding="utf-8") as f:
                o = json.load(f).get("ordner")
            if isinstance(o, dict) and o:
                return o
        except (OSError, ValueError):
            pass
    return ORDNER_STANDARD


def _kein_symlink_pfad(pfad):
    """True, wenn auf dem Weg zu pfad ein Symlink liegt (verboten)."""
    real_home = os.path.realpath(os.path.dirname(pfad))
    cur = os.path.dirname(pfad)
    while len(cur) > 1:
        if os.path.islink(cur):
            return True
        cur = os.path.dirname(cur)
    return False


def _quelle_pruefen(quelle):
    """Validiert die Quelle (nur media-Ordner, kein Symlink, max. Größe). Liefert src-Pfad."""
    med = os.path.realpath(media_ordner())
    src_raw = os.path.join(med, os.path.basename(quelle))
    if os.path.islink(src_raw) or _kein_symlink_pfad(src_raw):
        return None, "Symlinks sind nicht erlaubt."
    src = os.path.realpath(src_raw)
    if not src.startswith(med + os.sep) or src == med:
        return None, "Quelle liegt nicht im media-Ordner des Bots."
    if not os.path.isfile(src):
        return None, "Datei nicht gefunden: %s" % quelle
    if os.path.getsize(src) > datei_max_bytes():
        return None, "Datei zu groß (max %d MB)." % (datei_max_bytes() // (1024 * 1024))
    return src, None


def _ziel_pfad(arw, unterordner, name):
    """Baut den Zielpfad (relativ, kein ..), legt Ordner an, vermeidet Überschreiben (-1, -2 …)."""
    if unterordner and (unterordner.startswith("/") or ".." in unterordner.split("/")):
        return None, "Ungültiger Unterordner: %s" % unterordner
    basis = os.path.basename(name) if name else os.path.basename(name)
    ziel_ord = os.path.join(arw, *([unterordner] if unterordner else []))
    os.makedirs(ziel_ord, exist_ok=True)
    stamm, ext = os.path.splitext(basis)
    ziel = os.path.join(ziel_ord, basis)
    i = 1
    while os.path.exists(ziel):
        ziel = os.path.join(ziel_ord, "%s-%d%s" % (stamm, i, ext))
        i += 1
    return ziel, None


# ── Befehl + MCP-Config + agent.md ─────────────────────────────────────────

def _plugin_eintrag(name):
    import plugins
    for p in plugins.finden():
        if p["name"] == name:
            return p
    return None


def plugin_einstellung(plugin, key):
    """Wert aus der Einrichtung des Plugins (clau --plugin-setup / plugins.py einrichten), sonst „“.
    Modelle je Plugin – Schlüssel mit Plugin-Präfix (Vertrag: CLAU_…), gefunden über die Endung:
    CLAU_<X>_SITZUNG_MODELL, …_SUB_HARNESS (pi), …_SUB_MODELL, …_SUB_MODELL_GROSS."""
    try:
        import plugins
        for d in plugins._einrichtung_defs(plugin):
            k = d.get("key") or ""
            if k == key or (k.startswith("CLAU_") and k.endswith("_" + key)
                            and not (key == "SUB_MODELL" and k.endswith("_SUB_MODELL_GROSS"))):
                return (plugins._aktiver_wert(plugin, d) or "").strip()
        return ""
    except Exception:
        return ""


def _claude_frei():
    return bool(os.environ.get("CLAU_SITZUNGEN_CLAUDE")) or claude_schalter.an()   # Attrappe der Tests zählt


def abo_claude_da():
    """Claude Code installiert und mit Abo angemeldet (claude auth status → loggedIn)? Ergebnis wird je Prozess gemerkt."""
    if "abo" in _ABO_MERKER:
        return _ABO_MERKER["abo"]
    ok = False
    exe = os.environ.get("CLAU_SITZUNGEN_CLAUDE") or "claude"
    if _claude_frei() and shutil.which(exe):
        try:
            r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
            try:
                ok = bool(json.loads(r.stdout).get("loggedIn"))
            except ValueError:
                ok = r.returncode == 0 and "logged in" in r.stdout.lower() and "not logged" not in r.stdout.lower()
        except (OSError, subprocess.TimeoutExpired):
            ok = False
    _ABO_MERKER["abo"] = ok
    return ok


_ABO_MERKER = {}


def standard_team_modell_pi():
    """Standardmodell für pi-Rollen: Modell der Rolle „subagent“ (clau --rollen), sonst das erste pi-Preset."""
    m = _rolle("modell")
    if m and not direkt(m):
        return m
    try:
        import rollen
        for p in rollen.presets():
            if p.get("harness") == "pi" and p.get("modell"):
                return p["modell"]
    except Exception:
        pass
    return ""


def rollen_laden(plugin):
    """Team-Rollen des Plugins (plugin.json „rollen“) mit aufgelöster Einstellung:
    Einstellung des Admins > Vorgabe im Plugin > automatisch (Claude Code mit Abo → sonnet; sonst pi mit dem
    Standardmodell; beides nicht da → Rolle entfällt). Liefert Liste von
    {name, titel, beschreibung, harness, modell, effort, nur_lesen, prompt}."""
    p = _plugin_eintrag(plugin)
    if not p or not p.get("rollen"):
        return []
    import plugins
    conf = plugins._conf_laden(plugin)
    aus = []
    for r in p["rollen"]:
        wert = lambda feld: (conf.get(plugins.rolle_schluessel(plugin, r["name"], feld)) or "").strip()  # noqa: E731
        harness = wert("HARNESS") or r.get("harness") or ""
        modell = wert("MODELL") or r.get("modell") or ""
        if harness == "claude" and not modell:
            modell = "sonnet" if abo_claude_da() else standard_team_modell_pi()
        elif harness == "pi" and not modell:
            modell = standard_team_modell_pi()
        elif not harness:
            if modell and not direkt(modell):
                harness = "pi"                                   # owl-Modell ohne Harness-Angabe: schlankes pi
            elif abo_claude_da():
                harness, modell = "claude", modell or "sonnet"   # Abo-Modell, Claude Code
            else:
                harness, modell = "pi", standard_team_modell_pi()
        if not modell or (harness == "pi" and direkt(modell)):
            continue
        pfad = wert("PROMPT") or r["prompt"]
        pfad = os.path.expanduser(pfad)
        if not os.path.isabs(pfad):
            pfad = os.path.join(p["ordner"], pfad)
        try:
            with open(pfad, encoding="utf-8", errors="replace") as f:
                text = f.read(plugins.ROLLE_PROMPT_MAX).strip()
        except OSError:
            continue
        aus.append({"name": r["name"], "titel": r.get("titel") or r["name"], "beschreibung": r["beschreibung"],
                    "harness": harness, "modell": modell, "effort": r.get("effort") or ("low" if not direkt(modell) else "medium"),
                    "nur_lesen": bool(r.get("nur_lesen")), "prompt": text,
                    "info": "%s: %s" % (r.get("titel") or r["name"], r["beschreibung"])})
    return aus


def sub_presets(plugin):
    """Erlaubte Subagenten-Presets des Plugins: die Rollen des Plugins (rollen_laden) und die Presets aus dem
    Einrichtungsfeld …_SUB_PRESETS (Namen mit Komma) aus der globalen Liste (rollen.py presets). Unbekannte Namen fallen weg."""
    rl = rollen_laden(plugin)
    namen = [n.strip() for n in plugin_einstellung(plugin, "SUB_PRESETS").replace(" ", ",").split(",") if n.strip()]
    if not namen:
        return rl
    try:
        import rollen
        alle = {p["name"]: p for p in rollen.presets()}
    except Exception:
        return rl
    return rl + [alle[n] for n in namen if n in alle and n not in [r["name"] for r in rl]]


def pi_sub_server(plugin):
    """MCP-Eintrag pi-Subagenten für die Sitzung, sonst None: aus den pi-Presets des Plugins oder
    (älter) SUB_HARNESS=pi + SUB_MODELL. Baut clau selbst (pi-Konfiguration, Nutzer-Header)."""
    pis = [p for p in sub_presets(plugin) if p.get("harness") == "pi"]
    env = dict(os.environ, CLAU_QQ_USER=_global("CLAU_QQ_USER", "ccclau"), OWL_BASE_URL=_global("OWL_BASE_URL"))
    if pis:
        modell, gross = pis[0]["modell"], ""
        env["CLAU_PI_SUB_PRESETS"] = " ".join("%s=%s" % (p["name"], p["modell"]) for p in pis)
        env["CLAU_PI_SUB_PROMPTS_JSON"] = json.dumps({p["name"]: p["prompt"] for p in pis if p.get("prompt")}, ensure_ascii=False)
        env["CLAU_PI_SUB_NUR_LESEN"] = ",".join(p["name"] for p in pis if p.get("nur_lesen"))
    elif not sub_presets(plugin) and plugin_einstellung(plugin, "SUB_HARNESS") == "pi":
        modell, gross = plugin_einstellung(plugin, "SUB_MODELL"), plugin_einstellung(plugin, "SUB_MODELL_GROSS")
    else:
        return None
    if not modell:
        return None
    clau = os.path.join(CLAU_DIR, "clau.sh")
    try:
        r = subprocess.run(["bash", clau, "--pi-sub-json", modell, gross],
                           capture_output=True, text=True, timeout=120, env=env, stdin=subprocess.DEVNULL)
        zeile = [z for z in r.stdout.splitlines() if z.startswith("{")]
        srv = json.loads(zeile[-1]) if zeile else None
        if srv is not None and any(p.get("prompt") or p.get("nur_lesen") for p in pis):   # Rollen-Prompts kommen aus dem Plugin
            srv.setdefault("env", {}).update({k: env[k] for k in ("CLAU_PI_SUB_PROMPTS_JSON", "CLAU_PI_SUB_NUR_LESEN")})
        return srv
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def spawn_server(plugin):
    """MCP-Eintrag clau-spawn mit allen Presets des Plugins (pi und claude — spawn.starten
    startet beide, der Harness im Preset entscheidet intern)."""
    alle = sub_presets(plugin)
    if not alle:
        return None
    presets = {p["name"]: {k: p[k] for k in ("harness", "modell", "effort", "info", "prompt", "nur_lesen", "pruefung") if p.get(k)} for p in alle}
    env = {"CLAU_SPAWN_PRESETS_JSON": json.dumps(presets, ensure_ascii=False),
           "CLAU_QQ_USER": _global("CLAU_QQ_USER", "ccclau"), "OWL_BASE_URL": _global("OWL_BASE_URL"),
           "PATH": os.environ.get("PATH", ""), "HOME": os.path.expanduser("~")}
    # pi-Presets laufen über spawn.starten als pi-Prozess: Binary und Konfig mitgeben
    if any(p.get("harness") == "pi" for p in alle):
        pi_home = os.environ.get("CLAU_PI_HOME") or os.path.join(
            os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"), "clau", "pi")
        env["CLAU_PI_HOME"] = pi_home
        for cand in (os.environ.get("CLAU_PI_BIN"), os.path.join(pi_home, "install", "pi", "pi"), shutil.which("pi")):
            if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
                env["CLAU_PI_BIN"] = cand
                break
    return {"type": "stdio", "command": sys.executable, "args": [os.path.join(CLAU_DIR, "clau_spawn_mcp.py")],
            "env": env}


def mcp_server_bauen(plugin, sid):
    """MCP-Server für die Sitzung: nur dieses Plugin (wiederverwendet) + Erlaubnis-MCP."""
    servers = {}
    p = _plugin_eintrag(plugin)
    if p is not None:
        import plugins
        conf = plugins._conf_laden(plugin)
        pairs = [p["schalter"] + "=1"]
        for k, v in conf.items():
            if k != "AKTIV" and v != "":
                pairs.append("%s=%s" % (k, v))
        srv = plugins._server_json_erzwungen(plugin, pairs)
        if srv:
            servers[plugin] = srv
        # zusätzliche MCP-Server nur für diese Sitzung (plugin.json "sitzung_mcp"), z. B. ein Schaltplan-Zeichner
        umg = dict(kv.split("=", 1) for kv in pairs[1:])
        for e in plugins.sitzung_mcp(plugin):
            if e["name"] not in servers:
                servers[e["name"]] = {"type": "stdio", "command": "bash", "args": [e["skript"]], "env": umg}
    pi = pi_sub_server(plugin)
    if pi:
        servers["pi_sub"] = pi
    sp = spawn_server(plugin)
    if sp:
        servers["clau_spawn"] = sp
    # Erlaubnis-Server zuletzt: kennt die Namen aller anderen Server und erlaubt deren Werkzeuge ohne Rückfrage
    servers["clau_sitzung"] = {
        "type": "stdio",
        "command": os.environ.get("CLAU_PYTHON_EXE") or "python3",
        "args": [os.path.join(CLAU_DIR, "sitzung_erlaubnis_mcp.py")],
        "env": {"CLAU_SITZUNGEN_API": api_adresse(), "CLAU_SITZUNG_ID": sid,
                "CLAU_SITZUNG_MCP_ERLAUBT": ",".join(k for k in servers)},
    }
    return servers


def mcp_config_pfad_bauen(plugin, sid):
    servers = mcp_server_bauen(plugin, sid)
    pfad = os.path.join(SITZUNGEN_DIR, sid, "mcp.json")
    _schreib_json_600(pfad, {"mcpServers": servers})
    return pfad


def agent_md_pfad_bauen(plugin, sid, projekt_ordner=None):
    """Angehängter System-Prompt: Plugin-Persona + Plan-Pflicht + Rückfragen-Regeln."""
    p = _plugin_eintrag(plugin)
    teile = []
    if p is not None and p.get("persona") and os.path.isfile(os.path.join(p["ordner"], p["persona"])):
        with open(os.path.join(p["ordner"], p["persona"]), encoding="utf-8") as f:
            teile.append(f.read().strip())
    if projekt_ordner:
        notiz = ""
        try:
            with open(os.path.join(projekt_ordner, "PROJEKT.md"), encoding="utf-8", errors="replace") as f:
                notiz = f.read(PROJEKT_NOTIZ_MAX).strip()
        except OSError:
            pass
        teile.append(
            "## Projekt: %s\n"
            "Dein Arbeitsordner IST der Projektordner (PLAN.md legst du dort ab). Zwei Notizdateien gehören dazu: "
            "PROJEKT.md (Dauerhaftes, steht unten) und TAGEBUCH.md (was wann gemacht wurde, nur bei Bedarf lesen, "
            "nur anhängen).\n\n%s" % (os.path.basename(projekt_ordner),
                                       notiz or "(PROJEKT.md gibt es noch nicht – bei der ersten Arbeit anlegen.)"))
    team = rollen_laden(plugin)
    if team:
        zeilen = []
        for r in team:
            wie = 'clau_spawn: starten(preset="%s", auftrag=…)' % r["name"]
            zeilen.append("- **%s** (%s, %s%s): %s → %s" % (r["name"], r["harness"], r["modell"],
                                                          ", nur lesen" if r["nur_lesen"] else "", r["beschreibung"], wie))
        teile.append("## Dein Team (Fachrollen)\nDu planst und löst die schweren Aufgaben selbst; Teilaufgaben gibst du an "
                     "diese Rollen ab (spart deinen Kontext und Kosten); die Rolle bringt ihren Prompt mit. "
                     "Der Auftrag muss vollständig sein (Ziel, Dateien, Fertig-Kriterium), die Rolle kennt deinen Verlauf nicht. "
                     "Prüfe ihr Ergebnis, bevor du es übernimmst.\n" + "\n".join(zeilen))
    teile.append(
        "## Arbeitsweise (Sitzung)\n"
        "Du arbeitest in einer Plugin-Sitzung. Lege VOR der Arbeit einen Plan an: "
        "`PLAN.md` im Arbeitsordner (Ziel, Schritte als Checkliste, offene Fragen) "
        "und ein Ticket je größerem Schritt. Hake Schritte ab, committe Fortschritt "
        "mit kurzen Meldungen. Der Sitzungsdienst legt automatisch Sicherungscommits "
        "vor und nach jedem Auftrag an — du musst nicht selbst sichern.\n"
        "Rückfragen: Wenn du den Nutzer fragen musst (Erlaubnis, Auswahl), nutze das "
        "Werkzeug `erlaubnis`. Schreibe die Frage klar und, bei Auswahl, die Optionen "
        "als nummerierte Liste.\n"
        "## Git-Regeln (verbindlich)\n"
        "Verwende NIEMALS `git reset --hard`, `git push --force`, `git clean -fdx` "
        "oder `rm -rf` außerhalb von `export/`. Historie wird nicht umgeschrieben; "
        "Zurücksetzen macht der Dienst per neuem Commit. Es gibt kein externes Push — "
        "nur das lokale Gitea-Repo.\n"
        "## Vorhandenes Wissen\n"
        "Bevor du etwas neu erfindest, schau in den vorhandenen Gitea-Repos (Topic "
        "deines Plugins) nach ähnlichen Projekten, Symbolen, Footprints. Schreibe nur "
        "ins eigene Sitzungs-Repo; andere Repos nur lesen.")
    try:
        import plugins
        for e in plugins.sitzung_mcp(plugin):
            if e["anleitung"]:
                with open(e["anleitung"], encoding="utf-8") as f:
                    teile.append(f.read().strip())
    except OSError:
        pass
    presets = sub_presets(plugin)
    if presets:
        zeilen = []
        for p in presets:
            zeilen.append("- %s: %s + %s%s → `starten` von clau_spawn (preset=%s)" % (
                p["name"], p["harness"], p["modell"],
                (" – " + p["info"]) if p.get("info") else "", p["name"]))
        teile.append(
            "## Unteragenten — gib Aufgaben ab, um Token zu sparen\n"
            "Du planst und löst die schweren Aufgaben selbst. Abgegrenzte Teilaufgaben (Recherche, Datenblatt "
            "auswerten, Dateien prüfen, Routinearbeit, einzelne Änderungen) gibst du an Unteragenten ab: "
            "`starten` von clau_spawn mit preset=<Name> und vollständigem auftrag (Ziel, Dateien, Fertig-Kriterium — "
            "der Unteragent kennt deinen Verlauf nicht). Das spart deinen Kontext und Kosten; Modell und Rolle "
            "kommen aus dem Preset. Erlaubt sind nur diese Presets:\n" + "\n".join(zeilen) +
            "\nNimm das günstigste passende. Mehrere unabhängige pi-Aufträge: alle nacheinander starten, dann "
            "einmal `pi_agent_abwarten`. Prüfe das Ergebnis, bevor du es übernimmst. "
            "Was Überblick über das ganze Projekt braucht, machst du selbst.")
    elif plugin_einstellung(plugin, "SUB_HARNESS") == "pi" and plugin_einstellung(plugin, "SUB_MODELL"):
        gross = plugin_einstellung(plugin, "SUB_MODELL_GROSS")
        teile.append(
            "## Unteragenten (pi)\n"
            "Abgegrenzte Teilaufgaben (Recherche, Datenblatt auswerten, Dateien prüfen, Routinearbeit) gibst du mit "
            "`pi_agent_starten` an schlanke Unteragenten (Modell %s) ab, mehrere parallel, danach einmal "
            "`pi_agent_abwarten`. Das spart Kontext und Kosten.%s Was Überblick über das ganze Projekt braucht, "
            "machst du selbst." % (plugin_einstellung(plugin, "SUB_MODELL"),
                                   (" Nur wenn eine Teilaufgabe zu schwer ist: `gross: true` (Modell %s)." % gross)
                                   if gross else ""))
    pfad = os.path.join(SITZUNGEN_DIR, sid, "agent.md")
    _schreib_600(pfad, "\n\n".join(teile) + "\n")
    return pfad


def claude_befehl(sitzung, mcp_pfad, agent_pfad):
    exe_attrappe = os.environ.get("CLAU_SITZUNGEN_CLAUDE")
    exe = exe_attrappe or "claude"
    d = sitzung.d
    # Claude Code traut dem Platzhalter nur 200k zu; mit „[1m]“ 1M (wie _owl_cc_model in clau.sh). Der Proxy schneidet den Zusatz ab.
    cw_gross = not exe_attrappe and not direkt(d["modell"]) and kontext_fenster(d["modell"]) > 200000
    args = [exe, "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose",
            "--model", d["modell"] if (direkt(d["modell"]) or exe_attrappe) else
            PLATZHALTER_MODELL + ("[1m]" if cw_gross else ""),
            "--effort", d["effort"],
            "--append-system-prompt-file", agent_pfad,
            "--mcp-config", mcp_pfad,
            "--strict-mcp-config",
            "--permission-prompt-tool", "mcp__clau_sitzung__erlaubnis"]
    if rechte_fuer(d["plugin"]) == "weit":
        args += ["--permission-mode", "acceptEdits",
                 "--allowedTools", "Bash,Read,Write,Edit,Glob,Grep"]
    else:
        args += ["--permission-mode", "manual"]
    if d.get("claude_session_id"):
        args += ["--resume", d["claude_session_id"]]
    return args


# ── Manager ────────────────────────────────────────────────────────────────

class Manager:
    def __init__(self):
        self.sitzungen = {}
        self.lock = threading.RLock()
        self._waeche = None

    # -- Register --
    def alle(self):
        with self.lock:
            return [s for s in self.sitzungen.values()]

    def live_anzahl(self):
        with self.lock:
            return sum(1 for s in self.sitzungen.values()
                       if s.d["zustand"] in ("laeuft", "wartet_auf_antwort", "bereit"))

    def hole(self, sid):
        with self.lock:
            return self.sitzungen.get(sid)

    def laden(self):
        """Alle gespeicherten Sitzungen laden; tote Prozesse → pausiert."""
        if not os.path.isdir(SITZUNGEN_DIR):
            return
        for name in sorted(os.listdir(SITZUNGEN_DIR)):
            if not name.endswith(".json"):
                continue
            try:
                d = _lese_json(os.path.join(SITZUNGEN_DIR, name))
            except (OSError, ValueError):
                continue
            s = Sitzung(d)
            if s.d.get("zustand") in ("laeuft", "wartet_auf_antwort", "bereit"):
                s.d["zustand"] = "pausiert"  # Prozess überlebt Neustart nicht
                s.speichern()
            with self.lock:
                self.sitzungen[s.sid] = s

    # -- Aktionen --
    def starten(self, plugin, titel, modell=None, effort=None, projekt=None):
        projekt_pfad = None
        if projekt:
            projekt_pfad, fehler = projektordner_fuer(plugin, projekt)
            if fehler:
                return None, fehler
        with self.lock:
            if self.live_anzahl() >= max_sitzungen():
                aktiv = [s.d["id"] for s in self.sitzungen.values()
                         if s.d["zustand"] in ("laeuft", "wartet_auf_antwort", "bereit")]
                return None, "Kontingent voll (max %d). Erst Sitzung %s pausieren oder beenden." % (
                    max_sitzungen(), aktiv[0] if aktiv else "?")
            if _plugin_eintrag(plugin) is None:
                return None, "Unbekanntes Plugin '%s'." % plugin
            if not _claude_frei():
                return None, "Eine Plugin-Sitzung %s." % claude_schalter.SATZ
            sid = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
            d = {
                "id": sid, "plugin": plugin, "titel": titel or plugin,
                "claude_session_id": None, "modell": modell or plugin_einstellung(plugin, "SITZUNG_MODELL") or standard_modell(),
                "effort": effort or standard_effort(), "zustand": "laeuft",
                "letzte_aktivitaet": jetzt_iso(), "kontext_tokens": 0,
                "letzte_antwort": "", "auftraege": 0,
            }
            if projekt_pfad:
                d["projekt"], d["projekt_ordner"] = projekt, projekt_pfad
            s = Sitzung(d)
            self.sitzungen[sid] = s
        s.speichern()
        arw = arbeitsordner_fuer(sid)
        os.makedirs(arw, exist_ok=True)
        git_init_fuer(arw)
        repo = gitea_repo_fuer(arw)
        if repo:
            s.setze(repo=repo["repo"], repo_url=repo["repo_url"])
            s.speichern()
        ok, fehler = self._prozess_starten(s, arw)
        if not ok:
            s.setze(zustand="pausiert")
            s.speichern()
            return None, fehler
        return s, None

    def _prozess_starten(self, s, arw):
        cwd = s.d.get("projekt_ordner") or arw
        if not os.path.isdir(cwd):
            return False, "Projektordner '%s' gibt es nicht mehr." % cwd
        mcp_pfad = mcp_config_pfad_bauen(s.d["plugin"], s.sid)
        agent_pfad = agent_md_pfad_bauen(s.d["plugin"], s.sid, s.d.get("projekt_ordner"))
        attrappe = os.environ.get("CLAU_SITZUNGEN_CLAUDE")
        if attrappe or direkt(s.d["modell"]):
            s.proxy_proc, s.proxy_port = None, None   # direkt über die Abo-Anmeldung von Claude Code
        else:
            s.proxy_proc, s.proxy_port = proxy_starten(s.d["modell"])
            if s.proxy_port is None:
                return False, "Proxy-Start fehlgeschlagen (OWL_BASE_URL fehlt?)."
            time.sleep(0.5)
        args = claude_befehl(s, mcp_pfad, agent_pfad)
        env = prozess_umgebung(s.proxy_port, kontext_fenster(s.d["modell"]) if s.proxy_port else 0)
        try:
            s.proc = subprocess.Popen(args, cwd=cwd, env=env,
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, bufsize=1)
        except OSError as e:
            return False, "claude-Start fehlgeschlagen: %s" % e
        s.zug_fertig.clear()
        s.reader = threading.Thread(target=self._lesen, args=(s,), daemon=True)
        s.reader.start()
        return True, None

    def _lesen(self, s):
        """Liest stream-json vom Prozess; aktualisiert Zustand/Verlauf/Kontext."""
        proc = s.proc
        try:
            for zeile in proc.stdout:
                zeile = zeile.strip()
                if not zeile:
                    continue
                try:
                    ev = json.loads(zeile)
                except ValueError:
                    continue
                self._ereignis(s, ev)
        except Exception:
            pass
        finally:
            rc = proc.wait()
            if s.d["zustand"] in ("laeuft", "wartet_auf_antwort") and not s._schliesse:
                s.setze(zustand="pausiert")
                s.speichern()
                try:
                    self._melden(s, "⚠️ Die Sitzung »%s« wurde unerwartet angehalten (Ausgabe des Harness endete)." % s.d.get("titel", ""))
                except Exception:
                    pass
            s.zug_fertig.set()

    # -- Meldungen an den Nutzer (Telegram) --
    def melder(self):
        if getattr(self, "_melder", None) is None:
            import sitzung_melder
            self._melder = sitzung_melder.Melder()
        return self._melder

    def _tun_text(self, s):
        """„Schaltungsentwickler konstruiert“ – nach der zuletzt gestarteten Fachrolle, sonst „arbeitet“."""
        titel, verb = "", "arbeitet"
        if s.rolle:
            try:
                p = _plugin_eintrag(s.d["plugin"]) or {}
                for r in p.get("rollen") or []:
                    if r["name"] == s.rolle:
                        titel, verb = r.get("titel") or r["name"], r.get("taetigkeit") or "arbeitet"
            except Exception:
                pass
        return ("%s %s" % (titel, verb)).strip()

    def _melden(self, s, text):
        s.letzte_meldung = time.monotonic()
        s.verlauf_hinzufuegen("meldung", text)      # der Bot kann nachlesen, was der Nutzer bekommen hat
        self.melder().melden(text)

    def _plan_geaendert(self, s):
        """Neu abgehakte Punkte in PLAN.md (Projektordner) – für Stufe 2."""
        ordner = s.d.get("projekt_ordner")
        if not ordner:
            return []
        pfad = os.path.join(ordner, "PLAN.md")
        try:
            mt = os.stat(pfad).st_mtime
            if s.plan_stand and s.plan_stand[0] == mt:
                return []
            with open(pfad, encoding="utf-8", errors="replace") as f:
                erl = {z.strip()[5:].strip() for z in f if z.strip().lower().startswith(("- [x]", "* [x]"))}
        except OSError:
            return []
        alt = s.plan_stand[1] if s.plan_stand else None
        s.plan_stand = (mt, erl)
        return sorted(erl - alt) if alt is not None else []

    def _melde_ereignis(self, s, ev):
        import sitzung_melder as sm
        stufe = debug_stufe()
        if ev.get("type") == "assistant" and isinstance(ev.get("message", {}).get("content"), list):
            roll = {r["name"] for r in ((_plugin_eintrag(s.d["plugin"]) or {}).get("rollen") or [])}
            for b in ev["message"]["content"]:
                if not (isinstance(b, dict) and b.get("type") == "tool_use"):
                    continue
                pre = (b.get("input") or {}).get("preset")
                if pre in roll:
                    s.rolle = pre
                # Subagenten-Starts immer melden (auch Stufe 3): wer wird mit welchem Preset/Modell losgeschickt
                name = b.get("name") or ""
                if name.endswith(("pi_agent_starten", "starten")) and ("pi_agent" in name or "spawn" in name):
                    inp = b.get("input") or {}
                    auftrag = sm.kurz(str(inp.get("auftrag") or ""), 100)
                    self._melden(s, "🤖 Subagent gestartet: Preset %s%s\n   Auftrag: %s" % (
                        inp.get("preset") or "(keins)",
                        " · Modell " + inp["modell"] if inp.get("modell") else "", auftrag))
        vorn = "%s: " % self._tun_text(s)
        for art_stufe, art, text in sm.ereignis_texte(ev):
            if art == "ende":
                self._melden(s, "✅ Fertig: %s\n%s" % (s.d.get("titel", ""), text))
                s.arbeit_seit = None
            elif stufe <= art_stufe:
                sym = {"denken": "💭", "text": "💬", "werkzeug": "🔧", "ergebnis": "↩️"}.get(art, "•")
                self._melden(s, "%s %s%s" % (sym, vorn, text))
        if stufe <= 2 and ev.get("type") == "user":
            for punkt in self._plan_geaendert(s):
                self._melden(s, "☑️ %sPunkt erledigt: %s" % (vorn, punkt))

    def _status_pruefen(self):
        minuten = status_minuten()
        if minuten <= 0:
            return
        jetzt = time.monotonic()
        import sitzung_melder as sm
        for s in self.alle():
            if s.d["zustand"] != "laeuft" or not s.arbeit_seit or not s.ist_live():
                continue
            if jetzt - max(s.arbeit_seit, s.letzte_meldung) >= minuten * 60:
                self._melden(s, "⏳ Ich bin seit %s an »%s« (%s). Bin noch dran." % (
                    sm.dauer_text(jetzt - s.arbeit_seit), s.d.get("titel", ""), self._tun_text(s)))

    def _ereignis(self, s, ev):
        try:
            self._melde_ereignis(s, ev)
        except Exception:
            pass
        typ = ev.get("type")
        if typ == "system" and ev.get("subtype") == "init":
            if ev.get("session_id"):
                s.setze(claude_session_id=ev["session_id"])
                s.speichern()
        elif typ == "assistant":
            msg = ev.get("message", {})
            text = _text_aus(msg)
            if text:
                s.setze(letzte_antwort=text)
                s.verlauf_hinzufuegen("assistent", text)
            usage = msg.get("usage") or ev.get("usage") or {}
            tok = _nutzung_tokens(usage)
            if tok:
                s.setze(kontext_tokens=tok)
        elif typ == "user":
            # Werkzeug-Ergebnisse etc. — kurz notieren
            text = _text_aus(ev.get("message", {}))
            if text and not _ist_werkzeug_ergebnis(ev):
                s.verlauf_hinzufuegen("nutzer", text)
        elif typ == "result":
            res = ev.get("result", "")
            if res:
                s.setze(letzte_antwort=res)
                s.verlauf_hinzufuegen("assistent", res)
            usage = ev.get("usage") or {}
            tok = _nutzung_tokens(usage)
            if tok:
                s.setze(kontext_tokens=tok)
            s.setze(auftraege=s.d.get("auftraege", 0))
            if s.offene_frage is None:
                s.setze(zustand="bereit")
            s.speichern()
            s.zug_fertig.set()

    def senden(self, sid, text, warten_s=120):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        if not s.ist_live():
            return None, "Sitzung läuft nicht (zustand %s). Zuerst fortsetzen." % s.d["zustand"]
        s.setze(zustand="laeuft", auftraege=s.d.get("auftraege", 0) + 1)
        s.speichern()
        s.arbeit_seit = s.letzte_meldung = time.monotonic()
        s.rolle = None
        s.verlauf_hinzufuegen("nutzer", text)
        arw = arbeitsordner_fuer(sid)
        n = s.d["auftraege"]
        vor_hash = sicherungspunkt(arw, "Sicherung vor Auftrag %d: %s" % (n, text[:60]))
        s.zug_fertig.clear()
        try:
            s.proc.stdin.write(json.dumps(
                {"type": "user", "message": {"role": "user", "content": text}},
                ensure_ascii=False) + "\n")
            s.proc.stdin.flush()
        except (OSError, ValueError) as e:
            return None, "Senden fehlgeschlagen: %s" % e
        fertig = s.zug_fertig.wait(timeout=max(1, warten_s))
        if not fertig:
            return {"status": "laeuft_noch", "id": sid}, None
        nach_hash = sicherungspunkt(arw, "Nach Auftrag %d" % n)
        if s.offene_frage is not None:
            return {"status": "frage_offen", "id": sid,
                    "frage": s.offene_frage}, None
        return {"status": "fertig", "id": sid,
                "antwort": s.d.get("letzte_antwort", ""),
                "sicherung": {"vor": vor_hash, "nach": nach_hash}}, None

    def ausgabe(self, sid, art="letzte", n=20):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        if art == "letzte":
            return {"id": sid, "text": s.d.get("letzte_antwort", "")}, None
        if art == "nutzer":
            vz = [v for v in s.verlauf_lesen(100) if v["rolle"] == "nutzer"]
            return {"id": sid, "text": vz[-1]["text"] if vz else ""}, None
        if art == "zusammenfassung":
            vz = s.verlauf_lesen(n)
            return {"id": sid, "text": _zusammenfassung(vz)}, None
        if art == "verlauf":
            return {"id": sid, "verlauf": s.verlauf_lesen(n)}, None
        return None, "Unbekannte Art '%s'." % art

    # -- Gitea-Repo + git-Hoheit (Sicherungspunkte/Zurücksetzen) --
    def repo(self, sid):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        arw = arbeitsordner_fuer(sid)
        out = {"id": sid, "repo": s.d.get("repo", ""), "repo_url": s.d.get("repo_url", ""),
               "commits": git_commits(arw, 10)}
        plan = os.path.join(arw, "PLAN.md")
        if os.path.isfile(plan):
            try:
                with open(plan, encoding="utf-8") as f:
                    out["plan"] = f.read()[:8000]
            except OSError:
                pass
        return out, None

    def repo_datei(self, sid, pfad, max_kb=64):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        arw = arbeitsordner_fuer(sid)
        ziel = os.path.realpath(os.path.join(arw, pfad))
        if not ziel.startswith(os.path.realpath(arw) + os.sep):
            return None, "Pfad liegt außerhalb des Arbeitsordners."
        if not os.path.isfile(ziel):
            return None, "Datei nicht gefunden: %s" % pfad
        if os.path.getsize(ziel) > max_kb * 1024:
            return None, "Datei zu groß (max %d KB)." % max_kb
        with open(ziel, encoding="utf-8", errors="replace") as f:
            return {"id": sid, "pfad": pfad, "inhalt": f.read()}, None

    def repo_loeschen(self, sid, bestaetigt=False):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        repo = s.d.get("repo", "")
        if not repo:
            return None, "Sitzung hat kein Gitea-Repo."
        if not bestaetigt:
            return {"id": sid, "vorschau": True,
                    "hinweis": "Wird gelöscht (nur Gitea-Repo + Fork, NICHT der lokale Ordner): %s" % repo,
                    "repo": repo}, None
        try:
            import gitea_mgr
            gitea_mgr.api("DELETE", "/repos/%s" % repo)
        except Exception as e:
            return None, "Löschen fehlgeschlagen: %s" % e
        s.setze(repo="", repo_url="")
        s.speichern()
        return {"id": sid, "ok": True, "geloescht": repo}, None

    def verlauf(self, sid, n=20):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        arw = arbeitsordner_fuer(sid)
        out = []
        for c in git_commits(arw, n):
            c["dateien"] = git_dateien_von(arw, c["hash"])
            out.append(c)
        return {"id": sid, "punkte": out}, None

    def unterschied(self, sid, punkt):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        arw = arbeitsordner_fuer(sid)
        h = self._punkt_hash(arw, punkt)
        if not h:
            return None, "Punkt nicht gefunden: %s" % punkt
        return {"id": sid, "punkt": punkt, "unterschied": git_unterschied(arw, h)}, None

    def zuruecksetzen(self, sid, punkt, bestaetigt=False):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        arw = arbeitsordner_fuer(sid)
        h = self._punkt_hash(arw, punkt)
        if not h:
            return None, "Punkt nicht gefunden: %s" % punkt
        if not bestaetigt:
            return {"id": sid, "vorschau": True, "punkt": punkt,
                    "hinweis": "Stellt den Stand von %s per neuem Commit wieder her (rückgängig machbar)." % h[:8]}, None
        if s.ist_live():
            self.pausieren(sid)
        new_hash, fehler = git_zuruecksetzen(arw, h)
        if fehler:
            return None, fehler
        return {"id": sid, "ok": True, "neuer_commit": new_hash,
                "hinweis": "Stand von %s per neuem Commit wiederhergestellt." % h[:8]}, None

    def _punkt_hash(self, arw, punkt):
        """Akzeptiert eine Nr (aus verlauf) oder einen (kurzen) Hash."""
        if punkt.isdigit():
            c = git_commits(arw, 200)
            for e in c:
                if e["nr"] == int(punkt):
                    return e["hash"]
            return None
        for e in git_commits(arw, 200):
            if e["hash"].startswith(punkt):
                return e["hash"]
        return punkt if len(punkt) >= 7 else None

    # -- Dateiablage (Nutzer-Dateien) --
    def datei_ablegen(self, sid, quelle, unterordner="", name=None):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        src, fehler = _quelle_pruefen(quelle)
        if fehler:
            return None, fehler
        arw = arbeitsordner_fuer(sid)
        ziel, fehler = _ziel_pfad(arw, unterordner, name or os.path.basename(src))
        if fehler:
            return None, fehler
        import shutil
        shutil.copyfile(src, ziel)
        os.chmod(ziel, 0o600)
        rel = os.path.relpath(ziel, arw)
        sicherungspunkt(arw, "Eingang: %s" % os.path.basename(ziel))
        return {"id": sid, "zielpfad": rel, "absolut": ziel}, None

    def ordner(self, sid):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        arw = arbeitsordner_fuer(sid)
        struktur = ordner_struktur(s.d["plugin"])
        auswahl = {}
        for key, beschreibung in struktur.items():
            d = os.path.join(arw, key)
            dateien = []
            if os.path.isdir(d):
                dateien = sorted(os.listdir(d))[:100]
            auswahl[key] = {"beschreibung": beschreibung, "dateien": dateien}
        return {"id": sid, "arbeitsordner": arw, "struktur": auswahl}, None

    # -- Gitea lesen (alle lokalen Repos) --
    def _gitea(self, methode, pfad):
        import gitea_mgr
        code, data = gitea_mgr.api(methode, pfad)
        return code, data

    def repos_liste(self, thema=""):
        code, data = self._gitea("GET", "/repos/search?limit=100")
        if code != 200:
            return None, "Gitea nicht erreichbar (HTTP %d)." % code
        liste = data if isinstance(data, list) else []
        if thema:
            liste = [r for r in liste if thema in (r.get("topics") or [])
                     or thema in (r.get("name", "") + (r.get("description") or "")).lower()]
        out = [{"name": r.get("full_name"), "beschreibung": r.get("description", ""),
                "topics": r.get("topics") or [],
                "aenderung": r.get("updated_at", "")} for r in liste]
        return {"repos": out}, None

    def repos_suchen(self, text):
        code, data = self._gitea("GET", "/repos/search?q=%s&limit=50" % text)
        if code != 200:
            return None, "Gitea nicht erreichbar (HTTP %d)." % code
        liste = data if isinstance(data, list) else []
        out = [{"name": r.get("full_name"), "beschreibung": r.get("description", ""),
                "topics": r.get("topics") or []} for r in liste]
        return {"treffer": out}, None

    def repo_datei(self, repo, pfad, ref="", max_kb=256):
        code, data = self._gitea("GET", "/repos/%s/raw/%s" % (repo, pfad))
        if code != 200:
            return None, "Datei nicht lesbar (HTTP %d)." % code
        if isinstance(data, dict) and "content" in data:
            inhalt = data.get("content", "")
        else:
            inhalt = str(data)
        if len(inhalt.encode("utf-8")) > max_kb * 1024:
            return None, "Datei zu groß (max %d KB)." % max_kb
        return {"repo": repo, "pfad": pfad, "inhalt": inhalt}, None

    def repo_baum(self, repo, pfad=""):
        code, data = self._gitea("GET", "/repos/%s/contents/%s" % (repo, pfad))
        if code != 200:
            return None, "Pfad nicht lesbar (HTTP %d)." % code
        if isinstance(data, list):
            out = [{"name": e.get("name"), "typ": e.get("type")} for e in data]
        else:
            out = [{"name": data.get("name"), "typ": data.get("type")}]
        return {"repo": repo, "pfad": pfad, "eintraege": out}, None

    def repo_klonen(self, sid, repo):
        """Schreibgeschützter Klon unter <arbeitsordner>/referenz/<repo>."""
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        arw = arbeitsordner_fuer(sid)
        name = repo.split("/")[-1]
        ziel = os.path.join(arw, "referenz", name)
        if os.path.isdir(os.path.join(ziel, ".git")):
            r = _git(ziel, "pull", "--ff-only")
            return {"id": sid, "ordner": ziel, "aktualisiert": r.returncode == 0}, None
        os.makedirs(os.path.dirname(ziel), exist_ok=True)
        import gitea_mgr
        st = gitea_mgr.server_state()
        port = st["port"] if st else 3300
        url = "http://127.0.0.1:%d/%s.git" % (port, repo)
        r = _git(arw, "clone", url, ziel, timeout=120)
        if r.returncode != 0:
            return None, "Klonen fehlgeschlagen: %s" % r.stderr.strip()[-200:]
        # nur lesen: remote entfernen, damit kein Push
        _git(ziel, "remote", "remove", "origin")
        ign = os.path.join(arw, ".gitignore")
        if not os.path.exists(ign):
            with open(ign, "w") as f:
                f.write("referenz/\n")
        return {"id": sid, "ordner": ziel}, None

    # -- Fragen (Erlaubnis) --
    def frage_ablegen(self, sid, frage, zeitlimit_s=1800):
        """Vom Erlaubnis-MCP: Frage ablegen und auf Antwort warten (blockiert)."""
        s = self.hole(sid)
        if s is None:
            return "Fehler: unbekannte Sitzung."
        with s.lock:
            s.offene_frage = frage
            s.frage_event.clear()
            s.frage_antwort = None
        s.setze(zustand="wartet_auf_antwort")
        s.speichern()
        s.verlauf_hinzufuegen("frage", frage.get("frage", ""))
        try:
            self._melden(s, "❓ %s fragt: %s" % (self._tun_text(s), str(frage.get("frage", ""))[:600]))
        except Exception:
            pass
        ok = s.frage_event.wait(timeout=max(1, zeitlimit_s))
        with s.lock:
            antwort = s.frage_antwort
            s.offene_frage = None
        if not ok:
            s.setze(zustand="bereit")
            s.speichern()
            return "Ablehnen (Zeitlimit erreicht)."
        s.setze(zustand="bereit")
        s.speichern()
        return antwort or ""

    def frage(self, sid):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        return {"id": sid, "frage": s.offene_frage}, None

    def antworten(self, sid, antwort):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        with s.lock:
            if s.offene_frage is None:
                return None, "Keine offene Frage."
            s.frage_antwort = antwort
            s.frage_event.set()
        s.verlauf_hinzufuegen("antwort", antwort)
        return {"id": sid, "ok": True}, None

    # -- Lebenszyklus --
    def pausieren(self, sid):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        self._prozess_stoppen(s)
        s.setze(zustand="pausiert")
        s.speichern()
        return {"id": sid, "ok": True}, None

    def fortsetzen(self, sid):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        if s.ist_live():
            return {"id": sid, "ok": True, "hinweis": "läuft bereits"}, None
        with self.lock:
            if s.d["zustand"] != "pausiert" or self.live_anzahl() >= max_sitzungen():
                return None, "Nicht fortsetzbar (zustand %s / Kontingent)." % s.d["zustand"]
        arw = arbeitsordner_fuer(sid)
        os.makedirs(arw, exist_ok=True)
        ok, fehler = self._prozess_starten(s, arw)
        if not ok:
            return None, fehler
        s.setze(zustand="laeuft")
        s.speichern()
        return {"id": sid, "ok": True}, None

    def beenden(self, sid):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        self._prozess_stoppen(s)
        s.setze(zustand="beendet")
        s.speichern()
        return {"id": sid, "ok": True}, None

    def einstellen(self, sid, modell=None, effort=None):
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        if modell:
            s.setze(modell=modell)
        if effort:
            s.setze(effort=effort)
        s.speichern()
        return {"id": sid, "ok": True,
                "hinweis": "wirkt beim nächsten Neustart mit --resume"}, None

    def neu_aufsetzen(self, sid):
        """Frische Claude-Sitzung mit Zusammenfassung der alten als erste Nachricht."""
        s = self.hole(sid)
        if s is None:
            return None, "Unbekannte Sitzung '%s'." % sid
        zusammen = _zusammenfassung(s.verlauf_lesen(40)) or "(keine Zusammenfassung)"
        self._prozess_stoppen(s)
        s.setze(claude_session_id=None, kontext_tokens=0)
        arw = arbeitsordner_fuer(sid)
        os.makedirs(arw, exist_ok=True)
        ok, fehler = self._prozess_starten(s, arw)
        if not ok:
            return None, fehler
        s.setze(zustand="laeuft")
        s.speichern()
        self.senden(sid, "Neues Thema. Hier die Zusammenfassung bisher: " + zusammen,
                    warten_s=5)
        return {"id": sid, "ok": True}, None

    def _prozess_stoppen(self, s):
        s._schliesse = True
        if s.reader:
            s.reader.join(timeout=3)
        if s.proc and s.proc.poll() is None:
            try:
                s.proc.terminate()
                s.proc.wait(timeout=5)
            except Exception:
                try:
                    s.proc.kill()
                except Exception:
                    pass
        s.proc = None
        if s.proxy_proc and s.proxy_proc.poll() is None:
            try:
                s.proxy_proc.terminate()
                s.proxy_proc.wait(timeout=5)
            except Exception:
                pass
        s.proxy_proc = None
        s.proxy_port = None

    # -- Leerlauf-Wächter --
    def waechter_start(self):
        if self._waeche and self._waeche.is_alive():
            return
        self._waeche = threading.Thread(target=self._waechter, daemon=True)
        self._waeche.start()

    def _waechter(self):
        while True:
            time.sleep(30)
            try:
                self._leerlauf_pruefen()
                self._status_pruefen()
            except Exception:
                pass

    def _leerlauf_pruefen(self):
            limit = leerlauf_sekunden()
            for s in self.alle():
                if s.d["zustand"] not in ("laeuft", "bereit", "wartet_auf_antwort"):
                    continue
                if not s.ist_live():
                    continue
                letze = s.d.get("letzte_aktivitaet", "")
                try:
                    t = datetime.strptime(letze, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if (datetime.now(timezone.utc) - t).total_seconds() > limit:
                    self.pausieren(s.sid)


# ── stream-json-Helfer ─────────────────────────────────────────────────────

def _text_aus(msg):
    if not isinstance(msg, dict):
        return ""
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        teile = []
        for b in c:
            if isinstance(b, dict) and b.get("type") == "text":
                teile.append(b.get("text", ""))
        return " ".join(t for t in teile if t)
    return ""


def _ist_werkzeug_ergebnis(ev):
    msg = ev.get("message", {})
    c = msg.get("content")
    if isinstance(c, list):
        return any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)
    return False


def _nutzung_tokens(usage):
    if not isinstance(usage, dict):
        return 0
    # Kontext ≈ input + output des aktuellen Zugs (Annäherung)
    try:
        return int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    except (TypeError, ValueError):
        return 0


def _zusammenfassung(verlauf):
    if not verlauf:
        return ""
    teile = []
    for v in verlauf[-6:]:
        teile.append("[%s] %s" % (v["rolle"], v.get("kurz", "")))
    return " | ".join(t for t in teile if t)


# ── API-Adresse (für Erlaubnis-MCP) ────────────────────────────────────────

def api_adresse():
    return os.environ.get("CLAU_SITZUNGEN_API", "http://127.0.0.1:%d" % dienst_port())


def dienst_port():
    return _umg_zahl("CLAU_SITZUNGEN_PORT", 17777)


# Zugangsschlüssel der lokalen API: ohne ihn könnte jede Webseite im Browser dieses Rechners
# (Anfragen an 127.0.0.1) oder ein fremder lokaler Benutzer Aufträge an Claude-Sitzungen schicken.
TOKEN_HEADER = "X-Clau-Sitzungen-Token"


def token_datei():
    return os.environ.get("CLAU_SITZUNGEN_TOKEN_DATEI") or os.path.join(
        os.environ.get("CLAU_SITZUNGEN_DIR",
                       os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "sitzungen")),
        "api.token")


def api_token():
    try:
        with open(token_datei(), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def api_token_erzeugen():
    """Schlüssel anlegen (600), falls er fehlt; liefert ihn."""
    import secrets
    t = api_token()
    if t:
        return t
    pfad = token_datei()
    os.makedirs(os.path.dirname(pfad), mode=0o700, exist_ok=True)
    t = secrets.token_hex(24)
    fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(t + "\n")
    return t


# ── HTTP-Server (nur lokal) ────────────────────────────────────────────────

def http_start(manager, port=None):
    import http.server
    from urllib.parse import urlparse, parse_qs

    import hmac
    port = port or dienst_port()
    mgr = manager
    schluessel = api_token_erzeugen()
    erlaubte_hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, code, daten):
            body = json.dumps(daten, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _koerper(self):
            laenge = int(self.headers.get("Content-Length", 0) or 0)
            if laenge <= 0:
                return {}
            roh = self.rfile.read(laenge)
            try:
                return json.loads(roh.decode("utf-8"))
            except ValueError:
                return {}

        def _antwort(self, ergebnis, fehler):
            if fehler:
                self._json(400, {"fehler": fehler})
            else:
                self._json(200, ergebnis or {"ok": True})

        def _erlaubt(self):
            # Host prüfen (gegen DNS-Rebinding) + Schlüssel (eigener Header erzwingt im Browser einen
            # CORS-Vorabcheck, den dieser Server nie beantwortet)
            if self.headers.get("Host", "") not in erlaubte_hosts or not hmac.compare_digest(
                    self.headers.get(TOKEN_HEADER, ""), schluessel):
                self._json(403, {"fehler": "nicht erlaubt"})
                return False
            return True

        def do_GET(self):
            if not self._erlaubt():
                return
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path == "/liste":
                daten = [s.oeffentlich() for s in mgr.alle()]
                self._json(200, {"sitzungen": daten})
            elif u.path == "/ausgabe":
                er, fe = mgr.ausgabe(q.get("id", ""), q.get("art", "letzte"),
                                     int(q.get("n", 20) or 20))
                self._antwort(er, fe)
            elif u.path == "/frage":
                er, fe = mgr.frage(q.get("id", ""))
                self._antwort(er, fe)
            elif u.path == "/repo":
                er, fe = mgr.repo(q.get("id", ""))
                self._antwort(er, fe)
            elif u.path == "/repo_datei":
                er, fe = mgr.repo_datei(q.get("id", ""), q.get("pfad", ""))
                self._antwort(er, fe)
            elif u.path == "/verlauf":
                er, fe = mgr.verlauf(q.get("id", ""), int(q.get("n", 20) or 20))
                self._antwort(er, fe)
            elif u.path == "/unterschied":
                er, fe = mgr.unterschied(q.get("id", ""), q.get("punkt", ""))
                self._antwort(er, fe)
            else:
                self._json(404, {"fehler": "unbekannt"})

        def do_POST(self):
            if not self._erlaubt():
                return
            u = urlparse(self.path)
            d = self._koerper()
            if u.path == "/starten":
                s, fe = mgr.starten(d.get("plugin", ""), d.get("titel", ""),
                                    d.get("modell"), d.get("effort"), d.get("projekt") or None)
                self._antwort({"id": s.sid} if s else None, fe)
            elif u.path == "/senden":
                er, fe = mgr.senden(d.get("id", ""), d.get("text", ""),
                                    int(d.get("warten_s", 120) or 120))
                self._antwort(er, fe)
            elif u.path == "/antworten":
                er, fe = mgr.antworten(d.get("id", ""), d.get("antwort", ""))
                self._antwort(er, fe)
            elif u.path == "/pausieren":
                er, fe = mgr.pausieren(d.get("id", ""))
                self._antwort(er, fe)
            elif u.path == "/fortsetzen":
                er, fe = mgr.fortsetzen(d.get("id", ""))
                self._antwort(er, fe)
            elif u.path == "/beenden":
                er, fe = mgr.beenden(d.get("id", ""))
                self._antwort(er, fe)
            elif u.path == "/einstellen":
                er, fe = mgr.einstellen(d.get("id", ""), d.get("modell"), d.get("effort"))
                self._antwort(er, fe)
            elif u.path == "/neu_aufsetzen":
                er, fe = mgr.neu_aufsetzen(d.get("id", ""))
                self._antwort(er, fe)
            elif u.path == "/repo_loeschen":
                er, fe = mgr.repo_loeschen(d.get("id", ""), bool(d.get("bestaetigt")))
                self._antwort(er, fe)
            elif u.path == "/zuruecksetzen":
                er, fe = mgr.zuruecksetzen(d.get("id", ""), d.get("punkt", ""),
                                           bool(d.get("bestaetigt")))
                self._antwort(er, fe)
            elif u.path == "/datei_ablegen":
                er, fe = mgr.datei_ablegen(d.get("id", ""), d.get("quelle", ""),
                                           d.get("unterordner", ""), d.get("name"))
                self._antwort(er, fe)
            elif u.path == "/ordner":
                er, fe = mgr.ordner(d.get("id", ""))
                self._antwort(er, fe)
            elif u.path == "/repos_liste":
                er, fe = mgr.repos_liste(d.get("thema", ""))
                self._antwort(er, fe)
            elif u.path == "/repos_suchen":
                er, fe = mgr.repos_suchen(d.get("text", ""))
                self._antwort(er, fe)
            elif u.path == "/repo_datei":
                er, fe = mgr.repo_datei(d.get("repo", ""), d.get("pfad", ""), d.get("ref", ""))
                self._antwort(er, fe)
            elif u.path == "/repo_baum":
                er, fe = mgr.repo_baum(d.get("repo", ""), d.get("pfad", ""))
                self._antwort(er, fe)
            elif u.path == "/repo_klonen":
                er, fe = mgr.repo_klonen(d.get("id", ""), d.get("repo", ""))
                self._antwort(er, fe)
            elif u.path == "/frage_warten":
                # Vom Erlaubnis-MCP: blockt bis Antwort/Zeitlimit
                antwort = mgr.frage_ablegen(d.get("id", ""), d.get("frage", {}),
                                            int(d.get("zeitlimit_s", 1800) or 1800))
                self._json(200, {"antwort": antwort})
            else:
                self._json(404, {"fehler": "unbekannt"})

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    return srv


# ── CLI ────────────────────────────────────────────────────────────────────

def _http_aufruf(pfad, daten=None, methode=None):
    import urllib.request
    url = api_adresse() + pfad
    if daten is not None:
        req = urllib.request.Request(url, data=json.dumps(daten).encode("utf-8"),
                                     headers={"Content-Type": "application/json",
                                              TOKEN_HEADER: api_token()},
                                     method=methode or "POST")
    else:
        req = urllib.request.Request(url, method=methode or "GET", headers={TOKEN_HEADER: api_token()})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except ValueError:
            return {"fehler": "HTTP %d" % e.code}


def main(argv):
    import sys
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    bef = argv[0]
    if bef == "dienst":
        mgr = Manager()
        mgr.laden()
        mgr.waechter_start()
        srv = http_start(mgr)
        print("Sitzungsdienst laeuft auf %s (max %d)" % (api_adresse(), max_sitzungen()))
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if bef == "liste":
        print(json.dumps(_http_aufruf("/liste"), ensure_ascii=False, indent=2))
        return 0
    if bef == "starten":
        d = {}
        i = 1
        while i < len(argv):
            if argv[i] == "--plugin":
                d["plugin"] = argv[i + 1]; i += 2
            elif argv[i] == "--titel":
                d["titel"] = argv[i + 1]; i += 2
            elif argv[i] == "--modell":
                d["modell"] = argv[i + 1]; i += 2
            elif argv[i] == "--effort":
                d["effort"] = argv[i + 1]; i += 2
            else:
                i += 1
        print(json.dumps(_http_aufruf("/starten", d), ensure_ascii=False))
        return 0
    if bef == "senden":
        d = {"id": argv[1], "text": argv[2]}
        print(json.dumps(_http_aufruf("/senden", d), ensure_ascii=False))
        return 0
    print("unbekannter Befehl: %s" % bef, file=sys.stderr)
    return 1


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
