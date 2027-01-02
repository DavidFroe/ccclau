#!/usr/bin/env python3
"""Legt nanobot-Frontend-Instanzen je Persona an (Gedächtnis + Chat + aktive Plugins).

Befehle:
  anlegen <persona> [--name N]   Instanz unter ~/.local/share/clau/front/<N> anlegen
  liste                          vorhandene Instanzen + Persona
  aktualisieren <name>           aktive Plugins → mcp_servers + Fähigkeiten-Block (SOUL.md)
  starten <name>                 Gateway in tmux clau-front-<name> (nur 127.0.0.1, via front_start.py)
  stoppen <name>                 tmux-Sitzung beenden
  token <name> [--id ID]         Telegram-Token ohne Echo + erlaubte Telegram-ID (allowFrom) eintragen
  token-loeschen <name>          Telegram-Token entfernen (Telegram aus)
  installieren                   nanobot in eigenes venv (~/.local/share/clau/front/venv) installieren
  einrichten                     geführt: installieren, Persona, Name, Token, Telegram-ID, starten
                                 (clau --bot ruft das auf)

aktualisieren läuft bei anlegen und vor starten automatisch: es zieht eine geänderte Persona in SOUL.md nach
(Sicherung der alten Datei) und spiegelt die aktiven
Plugins (gleiche Schalter-Logik wie clau) als MCP-Server in die Config und baut den
Fähigkeiten-Block in SOUL.md zwischen Markern (Härtung bleibt zuletzt). Die eingebauten
nanobot-Werkzeuge exec/file/web bleiben aus; startbare interne Werkzeuge (subagent, cron, …)
sperrt front_start.py.

Nur Standardbibliothek. Die QuiteQue-Adresse kommt aus $OWL_BASE_URL bzw.
~/.config/clau/clau.conf — nie fest im Skript. Kein Token wird bei anlegen geschrieben.
"""
import argparse
import getpass
import hashlib
import ipaddress
import time
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import stat
import subprocess
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)
import app_koppeln  # eine App koppeln (wie WPS)
import claude_schalter
import dauerbetrieb
import plugins  # gemeinsame Plugin-Logik (aktive_plugins, finden)
import rollen  # Modelle je Rolle (nanobot)
from front_start import meta_lesen, meta_schreiben  # clau.json je Bot (nicht in config.json)

PERSONAS = os.path.join(REPO, "personas")
FRONT = os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "front")
VENV_NANOBOT = os.path.join(FRONT, "venv", "bin", "nanobot")
FRONT_START = os.path.join(REPO, "front_start.py")
# Mit dieser nanobot-Version ist front_start.py (Werkzeugsperre) getestet; Quelle: PyPI, sonst git-Commit
NANOBOT_PIP = os.environ.get("CLAU_NANOBOT_PIP") or "nanobot-ai[telegram]==0.4.2"
NANOBOT_GIT = "nanobot-ai[telegram]@git+https://github.com/HKUDS/nanobot@0dc8679edcc6061fbcdf3de13c7e16000e9d1b65"
TELEGRAM_ID_RE = re.compile(r"^-?[0-9]{3,20}$")

NAMEN_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
GW_BASIS = 18790
WS_BASIS = 8765

FAEH_START = "<!-- clau-faehigkeiten:start -->"
FAEH_ENDE = "<!-- clau-faehigkeiten:ende -->"
FAEH_UEBERSCHRIFT = "## Meine Fähigkeiten"
FAEH_LEER = "Zurzeit sind keine Zusatzfähigkeiten aktiv – ich bin Gesprächspartner."
# Abschnitte zwischen diesen Markern sieht nur ein Admin (front_start.prompt_rollen) – Nutzer bleiben bei
# ihrer Aufgabe, der System-Prompt bleibt klein.
NUR_ADMIN = ("<!-- nur-admin -->", "<!-- /nur-admin -->")
FAEH_SITZUNGEN = """<!-- nur-admin -->
### Plugin-Sitzungen (Hintergrund-Claude)

Wofür: Ich steere Claude-Code-Sitzungen im Hintergrund, die in Plugin-Ordnern
arbeiten (KiCad, MATLAB, …). Ich gebe Aufträge, lese die Ausgabe, reiche Rückfragen
an den Nutzer weiter und schalte Sitzungen um.

Regeln:
- Neue Sitzung bei neuem Thema oder anderem Plugin — vorher die alte pausieren und
  den Nutzer in einem Satz informieren, was gerade pausiert wird.
- Rückfragen der Sitzung (Erlaubnis, Auswahl) wörtlich mit den Optionen weitergeben
  und die Antwort des Nutzers zurückleiten.
- Ergebnisse knapp zusammenfassen; auf Wunsch wörtlich/ausführlich.
- Vor dem Löschen eines Sitzungs-Repos immer den Nutzer fragen.
<!-- /nur-admin -->"""
USER_VORLAGE = """# User Profile

## Grundlegendes

- **Sprache**: Deutsch
- **Zeitzone**: Europe/Berlin (MEZ/MESZ)

## Kommunikationsstil

- Kurz und auf den Punkt. Deutsch, freundlich, ohne Floskeln.
- Technisch versiert — Fachbegriffe dürfen verwendet werden.

## Kontext

- Der Besitzer dieses Rechners betreibt ccclau; diese Instanz ist sein Frontend-Bot.
- Es können mehrere freigeschaltete Personen schreiben. Sprich niemanden mit einem Namen an,
  solange du nicht sicher weißt, wer gerade schreibt.
"""

MEM_VORLAGE = """# Langzeit-Gedächtnis

Wichtige Fakten, die über Sitzungen hinweg bleiben. Hier anlegen, wenn der Nutzer etwas
Dauerhaftes sagt (Präferenzen, Fakten, Entscheidungen).
"""


# Höchstzahl Werkzeugschritte je Nachricht für den Bot (nanobot max_tool_iterations, dort Standard 200)
MAX_SCHRITTE = int(os.environ.get("CLAU_FRONT_MAX_SCHRITTE") or 30)

def fehler(msg):
    print("Fehler: " + msg, file=sys.stderr)
    sys.exit(1)


def personas():
    if not os.path.isdir(PERSONAS):
        return []
    return sorted(n[:-3] for n in os.listdir(PERSONAS)
                  if n.endswith(".md") and not n.startswith("_") and n != "README.md")


def persona_pfad(persona):
    return os.path.join(PERSONAS, persona + ".md")


def qq_adresse():
    """QuiteQue-Basisadresse (ohne /v1) aus Umgebung oder clau.conf, sonst leer."""
    for umg in ("OWL_BASE_URL", "QUITEQUE_URL"):
        if os.environ.get(umg):
            return os.environ[umg].rstrip("/")
    pfad = os.environ.get("CLAU_GLOBAL_CONF") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
        "clau", "clau.conf")
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                m = re.match(r'^\s*OWL_BASE_URL=("([^"]*)"|[^\s#]*)', zeile.strip())
                if m:
                    return (m.group(2) if m.group(2) is not None else m.group(1)).rstrip("/")
    except OSError:
        pass
    return ""


def _clau_conf_wert(schluessel):
    pfad = os.environ.get("CLAU_GLOBAL_CONF") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
        "clau", "clau.conf")
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                m = re.match(r'^\s*%s=("([^"]*)"|[^\s#]*)' % re.escape(schluessel), zeile.strip())
                if m:
                    return m.group(2) if m.group(2) is not None else m.group(1)
    except OSError:
        pass
    return ""


def qq_zugang():
    """(OWL-Token, QuiteQue-Nutzer). Token: CLAU_OWL_TOKEN oder ~/.config/clau/owl.token (600);
    Nutzer: CLAU_QQ_USER (Umgebung oder clau.conf), sonst „ccclau“. Token wird nie ausgegeben."""
    tok = os.environ.get("CLAU_OWL_TOKEN", "").strip()
    if not tok:
        pfad = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                            "clau", "owl.token")
        try:
            with open(pfad, encoding="utf-8") as f:
                tok = f.read().strip()
        except OSError:
            tok = ""
    nutzer = os.environ.get("CLAU_QQ_USER") or _clau_conf_wert("CLAU_QQ_USER") or "ccclau"
    return tok, re.sub(r"[^A-Za-z0-9_.@-]", "", nutzer)[:40] or "ccclau"


def _zugang_eintragen(cfg):
    tok, nutzer = qq_zugang()
    pr = cfg.setdefault("providers", {}).setdefault("custom", {})
    pr["api_key"] = tok or "qq-local"
    h = pr.setdefault("extra_headers", {})
    h["X-User"] = nutzer
    h["X-OwlTrail-User"] = nutzer


def instanz_ordner(name):
    return os.path.join(FRONT, name)


def instanz_config(name):
    return os.path.join(instanz_ordner(name), "config.json")


def lese_config(name):
    pfad = instanz_config(name)
    if not os.path.isfile(pfad):
        fehler("keine Instanz '%s' (fehlende config.json)" % name)
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def schreib_config(name, cfg):
    pfad = instanz_config(name)
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(pfad, 0o600)


def schreib_datei(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(inhalt)


def vorhandene():
    """{name: persona} aller Instanzen mit config.json (venv wird ignoriert)."""
    aus = {}
    if not os.path.isdir(FRONT):
        return aus
    for n in sorted(os.listdir(FRONT)):
        home = os.path.join(FRONT, n)
        if not os.path.isfile(os.path.join(home, "config.json")):
            continue
        pfad = os.path.join(home, "PERSONA")
        persona = ""
        if os.path.isfile(pfad):
            with open(pfad, encoding="utf-8") as f:
                persona = f.read().strip()
        aus[n] = persona
    return aus


def belegte_gateway_ports():
    ports = set()
    for name in vorhandene():
        try:
            p = lese_config(name).get("gateway", {}).get("port")
            if isinstance(p, int):
                ports.add(p)
        except (ValueError, OSError):
            pass
    return ports


def port_frei(port, host="127.0.0.1"):
    """True, wenn auf [host] niemand auf dem Port lauscht (ein fremdes Programm kann ihn belegen)."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.settimeout(0.5)
        return s.connect_ex((host, int(port))) != 0
    except OSError:
        return True
    finally:
        s.close()


def freie_ports(ohne=None):
    """Erstes freies (gateway, websocket)-Paar ab den Basisports: nicht von einer anderen Instanz vergeben und nicht von einem
    fremden Programm belegt. ohne = Port(s) der eigenen Instanz, die nicht als vergeben zählen."""
    belegt = belegte_gateway_ports() - set(ohne or ())
    n = 0
    while GW_BASIS + n in belegt or not port_frei(GW_BASIS + n) or not port_frei(WS_BASIS + n):
        n += 1
    return GW_BASIS + n, WS_BASIS + n


def _pairs():
    """Aktuelle Schalter-/Konfig-Werte aus der Umgebung (CLAU_*), wie clau.sh sie setzt.
    Umgebung > Standard; aktive_plugins() löst den Rest über den Plugin-Standard auf."""
    return ["%s=%s" % (k, v) for k, v in os.environ.items() if k.startswith("CLAU_")]


def _persona_text(name):
    """Inhalt der persona.md eines Plugins (geprüft: im Ordner, ≤ 1500 Zeichen), sonst ''."""
    for p in plugins.finden():
        if p["name"] != name:
            continue
        rel = p.get("persona")
        if not rel:
            return ""
        pfad = os.path.join(p["ordner"], rel)
        if not plugins._im_ordner(p["ordner"], rel) or not os.path.isfile(pfad):
            return ""
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    return ""


def _faehigkeiten_block(aktive):
    """Marker-Block: Ueberschrift + Sitzungs-Absatz (immer) + persona.md-Texte der
    aktiven Plugins (oder Leersatz)."""
    teile = [FAEH_SITZUNGEN]
    if aktive:
        teile += [t for t in (_persona_text(n) for n in aktive) if t]
    else:
        teile.append(FAEH_LEER)
    inhalt = "\n\n".join(teile)
    return "%s\n\n%s\n\n%s\n\n%s" % (FAEH_START, FAEH_UEBERSCHRIFT, inhalt, FAEH_ENDE)


def _soul_mit_block(soul, block):
    """Marker-Block in SOUL.md setzen: vorhandener Block wird ersetzt, sonst vor die
    Härtungsregeln ('## Sicherheitsregeln') eingefügt, sonst ans Ende. Rest bleibt unangetastet."""
    if FAEH_START in soul and FAEH_ENDE in soul:
        vor = soul.split(FAEH_START, 1)[0]
        nach = soul.split(FAEH_ENDE, 1)[1]
        return vor + block + nach
    h = "## Sicherheitsregeln"
    if h in soul:
        vor, nach = soul.split(h, 1)
        return vor + block + "\n\n" + h + nach
    return soul.rstrip() + "\n\n" + block + "\n"


def persona_nachziehen(home):
    """Persona-Datei (personas/<persona>.md) in workspace/SOUL.md nachziehen, wenn sie sich seit dem letzten Stand
    geändert hat (Hash in <home>/PERSONA_STAND). Vorher Sicherung SOUL.md.vor-persona-<Zeit>. Name- und Fähigkeiten-Block
    setzen start/aktualisieren danach neu. Ohne das erreichten Persona-Änderungen bestehende Bots nie."""
    try:
        with open(os.path.join(home, "PERSONA"), encoding="utf-8") as f:
            persona = f.read().strip()
        with open(persona_pfad(persona), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    stand_pfad = os.path.join(home, "PERSONA_STAND")
    neu = hashlib.sha256(text.encode("utf-8")).hexdigest()
    try:
        with open(stand_pfad, encoding="utf-8") as f:
            if f.read().strip() == neu:
                return False
    except OSError:
        pass
    soul_pfad = os.path.join(home, "workspace", "SOUL.md")
    if os.path.isfile(soul_pfad):
        shutil.copy2(soul_pfad, soul_pfad + ".vor-persona-" + time.strftime("%Y%m%d-%H%M%S"))
    schreib_datei(soul_pfad, text)
    schreib_datei(stand_pfad, neu + "\n")
    return True


def bot_modell():
    """Modell des Bots: CLAU_FRONT_MODELL > rollen.json (nanobot) > 222.
    Wie in den Sitzungen: QuiteQue-ID, owl:<ID>, Anbieter (owl:qp-…) oder Claude-Abo (sonnet …)."""
    return os.environ.get("CLAU_FRONT_MODELL") or rollen.wert("nanobot", "modell") or "222"


def _modell_art(m):
    """(art, id) eines Bot-Modells: qq (QuiteQue/direkt), anbieter (providers.py), abo (Claude)."""
    mid = m[4:] if m.startswith("owl:") else m
    if mid in ("haiku", "sonnet", "opus", "fable") or mid.startswith("claude-"):
        return "abo", mid
    try:
        import backends
        e = backends.load().get(mid) or {}
        if e.get("extern"):
            return "anbieter", mid
    except Exception:
        pass
    return "qq", mid


# Voller Modellname fürs Claude-Abo (wie claude_cli_model in clau.sh, ohne [1m]-Suffix)
ABO_MODELLE = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-6",
               "opus": "claude-opus-5-6", "fable": "claude-fable-5-1"}


def _abo_oauth_token():
    """OAuth-Token des Claude-Abos aus ~/.claude/.credentials.json (von claude auth login).
    Leer, wenn nicht angemeldet. Token wird nie ausgegeben."""
    if not claude_schalter.an():
        return ""
    pfad = os.path.join(os.path.expanduser("~"), ".claude", ".credentials.json")
    try:
        with open(pfad, encoding="utf-8") as f:
            d = json.load(f)
        return (d.get("claudeAiOauth") or {}).get("accessToken") or ""
    except (OSError, ValueError):
        return ""


def _bot_proxy_starten(m):
    """owl-Proxy für den Bot (Anbieter-Modelle): übersetzt Anthropic→OpenAI wie in den Sitzungen.
    Liefert (proc, port) oder (None, None)."""
    import socket
    script = os.path.join(REPO, "owl_proxy.py")
    if not os.path.isfile(script):
        return None, None
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    art, mid = _modell_art(m)
    base = qq_adresse()
    env = dict(os.environ)
    env.update({
        "OWL_PROXY_PORT": str(port),
        "OWL_MODEL": mid,
        "OWL_BASE_URL": (base or "http://127.0.0.1:1") + "/v1",
        "OWL_PROXY_USER": qq_zugang()[1],
        "OWL_PROXY_TIMEOUT": os.environ.get("CLAU_OWL_TIMEOUT", "1800"),
        "OWL_REG_CWD": instanz_ordner(der_bot()),
    })
    logdir = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~") + "/.cache"),
                          "clau", "front", "proxy")
    os.makedirs(logdir, exist_ok=True)
    log = open(os.path.join(logdir, "bot-%d.log" % port), "w")
    try:
        proc = subprocess.Popen(["python3", script, str(port)],
                                env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
    except OSError:
        log.close()
        return None, None
    # health abwarten (max. 5 s), sonst weiß der Bot nicht, ob der Proxy lebt
    import urllib.request
    for _ in range(50):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=0.5).close()
            return proc, port
        except Exception:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
    proc.terminate()
    log.close()
    return None, None


def _bot_proxy_stoppen(home):
    meta = meta_lesen(home)
    pid = meta.get("proxy_pid")
    if pid:
        try:
            os.kill(int(pid), 15)
        except (OSError, ValueError):
            pass
        meta.pop("proxy_pid", None)
        meta.pop("proxy_port", None)
        meta_schreiben(home, meta)


def _fenster(mid, bisher):
    """Kontextfenster eines QuiteQue-Modells laut Modellliste. [bisher] (der Wert für dasselbe Modell) gilt, wenn die
    Liste nichts sagt. Nie den Wert eines anderen Modells behalten: glaubt der Bot an ein zu großes Fenster, fasst er
    nie zusammen und das Gespräch läuft irgendwann gegen die Wand."""
    try:
        import modelle_live
        return int(modelle_live.pruefen(mid)["modell"]["kontext"]) or bisher or 94000
    except Exception:
        return bisher or 94000


def _modell_eintragen(cfg, home):
    """Modell des Bots in modelPresets/providers eintragen — konform mit Sitzungen/Subagenten:
    QuiteQue-IDs direkt, Anbieter-Modelle (owl:qp-…) über einen lokalen owl-Proxy,
    Claude-Abo direkt gegen die Anthropic-API mit dem OAuth-Token des Abos."""
    m = bot_modell()
    art, mid = _modell_art(m)
    preset = (cfg.get("modelPresets") or {}).get("qq") or {}
    preset.setdefault("supports_images", rollen.wert("nanobot", "bilder") == "ja")
    preset.setdefault("context_window_tokens", 94000)
    preset.setdefault("max_tokens", 8192)
    preset.setdefault("temperature", 0.4)
    preset.pop("api", None)
    _bot_proxy_stoppen(home)
    providers = cfg.setdefault("providers", {})
    providers.pop("botproxy", None)
    providers.pop("anthropic", None)
    if art == "qq":
        bisher = preset.get("context_window_tokens") if preset.get("model") == mid else None
        preset["context_window_tokens"] = _fenster(mid, bisher)
        preset["model"] = mid
        preset["provider"] = "custom"
    elif art == "abo":
        tok = _abo_oauth_token()
        if not tok:
            grund = ("nicht angemeldet (claude auth login)" if claude_schalter.an()
                     else "braucht das Plugin claude (aus)")
            print("Hinweis: Claude-Abo %s — Bot nutzt weiter %s." % (grund, preset.get("model", "?")), file=sys.stderr)
            return
        providers["anthropic"] = {
            "api_key": "abo-oauth",
            "extra_headers": {
                "Authorization": "Bearer " + tok,
                "anthropic-beta": "oauth-2025-04-20",
            },
        }
        preset["model"] = ABO_MODELLE.get(mid, mid)
        preset["provider"] = "anthropic"
        preset["context_window_tokens"] = 200000
    else:
        proc, port = _bot_proxy_starten(m)
        if proc is None:
            print("Hinweis: owl-Proxy für %s ließ sich nicht starten — Bot nutzt weiter %s."
                  % (m, preset.get("model", "?")), file=sys.stderr)
            return
        meta = meta_lesen(home)
        meta["proxy_pid"] = proc.pid
        meta["proxy_port"] = port
        meta_schreiben(home, meta)
        providers["botproxy"] = {
            "api_base": "http://127.0.0.1:%d" % port,
            "api_key": "bot-local",
            # Der Proxy spricht Anthropic Messages (/v1/messages) wie die claude-CLI
            "api": {"supported_apis": ["anthropic_messages"]},
        }
        # owl-<ID>: der Proxy löst das auf das Zielmodell auf (resolve_model)
        preset["model"] = "owl-" + mid
        preset["provider"] = "botproxy"
        preset["context_window_tokens"] = 94000
        try:
            import backends
            e = backends.load().get(mid) or {}
            if e.get("ctx"):
                preset["context_window_tokens"] = int(e["ctx"])
        except Exception:
            pass
    cfg.setdefault("modelPresets", {})["qq"] = preset


def _spawn_eintrag(home):
    """MCP „clau-spawn“ für den Bot (Subagenten starten) – Umgebung wie _spawn_server_json in clau.sh, ohne A2A.
    Nur für Admins (front_start.ADMIN_PRAEFIXE). None, wenn das Skript fehlt."""
    skript = os.path.join(REPO, "clau_spawn_mcp.py")
    if not os.path.isfile(skript):
        return None
    env = {"CLAU_SPAWN_DIR": os.path.join(home, "workspace"), "PATH": os.environ.get("PATH", ""),
           "CLAU_PI_HOME": os.environ.get("CLAU_PI_HOME", "")}
    presets = {}
    try:
        r = subprocess.run([sys.executable, os.path.join(REPO, "rollen.py"), "presets-json"], capture_output=True, text=True, timeout=20)
        presets = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    if presets:
        env["CLAU_SPAWN_PRESETS_JSON"] = json.dumps(presets, ensure_ascii=False)
    env["CLAU_SPAWN_PRESETS_LIVE"] = "1"        # neu angelegte Presets gelten ohne Neustart des Bots
    pi = shutil.which("pi")
    if pi:
        env["CLAU_PI_BIN"] = pi
    return {"type": "stdio", "command": "python3", "args": [skript], "env": env, "tool_timeout": 600}


def aktualisieren(name):
    """Aktive Plugins in die Instanz spiegeln: tools.mcp_servers + Fähigkeiten-Block in SOUL.md.
    Fremde mcp_servers-Einträge (ohne Präfix clau-) bleiben; Einträge deaktivierter Plugins
    (clau-<plugin>) werden entfernt. Läuft bei anlegen und vor starten automatisch."""
    if not NAMEN_RE.match(name):
        fehler("Name ungültig (nur a-z, 0-9, _ und -)")
    cfg = lese_config(name)
    home = instanz_ordner(name)
    aktive = [n for n, _ in plugins.aktive_plugins(_pairs())]

    mcp = cfg.setdefault("tools", {}).setdefault("mcp_servers", {})
    eingang = os.path.join(home, "media")   # hier legt nanobot empfangene Dateien ab
    for n, eintrag in plugins.aktive_plugins(_pairs()):
        eintrag = dict(eintrag)
        eintrag["env"] = dict(eintrag.get("env") or {}, CLAU_BOT_EINGANG=eingang)
        mcp["clau-" + n] = eintrag
    # Plugin-Sitzungen (Claude Code im Hintergrund, Sitzungsdienst) – im Bot immer dabei
    sm = os.path.join(REPO, "sitzungen_mcp.py")
    if os.path.isfile(sm):
        mcp["clau-sitzungen"] = {"type": "stdio", "command": "python3", "args": [sm]}
    # Verwaltung von ccclau (Nutzer/Rollen, Plugins, Neustart) – nur Admins (Sperre in front_start)
    vm = os.path.join(REPO, "verwaltung_mcp.py")
    if os.path.isfile(vm):
        mcp["clau-verwaltung"] = {"type": "stdio", "command": "python3", "args": [vm],
                                  "env": {"CLAU_BOT_NAME": name}}
    # Subagenten (clau --spawn) – nur Admins; ein von Hand angelegter Eintrag „spawn“ wird dadurch ersetzt
    sp = _spawn_eintrag(home)
    if sp:
        mcp["clau-spawn"] = sp
        mcp.pop("spawn", None)
    for key in [k for k in mcp if k.startswith("clau-")
                and k[5:] not in aktive + ["sitzungen", "verwaltung", "spawn"]]:
        del mcp[key]
    # Shell und Dateiwerkzeuge sind an – aber nur Admins dürfen schreiben/ausführen (front_start.werkzeug_rechte);
    # Nutzer dürfen lesen (ihr Rechner, alle Informationen sichtbar).
    t = cfg.setdefault("tools", {})
    t["exec"] = dict(t.get("exec") or {}, enable=True)
    t["file"] = dict(t.get("file") or {}, enable=True)
    t["restrict_to_workspace"] = False
    # Modell des Bots: QuiteQue direkt, Anbieter/Abo über lokalen owl-Proxy (wie Sitzungen/Subagenten)
    _modell_eintragen(cfg, home)
    bilder = rollen.wert("nanobot", "bilder")      # ja/nein: Modell versteht Bilder (owl meldet das nicht)
    if bilder:
        for preset in (cfg.get("modelPresets") or {}).values():
            if isinstance(preset, dict) and "model" in preset:
                preset["supports_images"] = bilder == "ja"
    # Schrittlimit je Nachricht nachziehen (nanobot-Standard 200 → Bot baute große Aufgaben endlos selbst);
    # ein von Hand gesetzter Wert bleibt
    cfg.setdefault("agents", {}).setdefault("defaults", {}).setdefault("max_tool_iterations", MAX_SCHRITTE)
    # „⏳ Moment, ich …“-Zwischenmeldungen zu Werkzeugaufrufen: Standard aus (klingt menschlicher), einstellbar
    cfg.setdefault("channels", {})["sendToolHints"] = rollen.wert("nanobot", "werkzeugmeldungen") == "ja"
    _zugang_eintragen(cfg)   # OWL-Token + QuiteQue-Nutzer (ändern sich ohne Neuanlage)
    schreib_config(name, cfg)

    if persona_nachziehen(home):
        print("Persona neu in SOUL.md übernommen (Sicherung: SOUL.md.vor-persona-…)")
    soul_pfad = os.path.join(home, "workspace", "SOUL.md")
    if os.path.isfile(soul_pfad):
        with open(soul_pfad, encoding="utf-8") as f:
            soul = f.read()
        schreib_datei(soul_pfad, _soul_mit_block(soul, _faehigkeiten_block(aktive)))
    print("aktualisiert '%s': %d aktive Plugin(s) (%s)" %
          (name, len(aktive), ", ".join(aktive) or "keine"))


def config_bauen(name, persona, home, addr, gw_port, ws_port):
    ws = os.path.join(home, "workspace")
    return {
        "agents": {"defaults": {
            "model_preset": "qq",
            "workspace": ws,
            "bot_name": persona,
            # Bremse gegen Endlos-Bauen: große Aufgaben gehören in eine Claude-Code-Sitzung (sitzung_starten)
            "max_tool_iterations": MAX_SCHRITTE,
        }},
        "providers": {"custom": {
            "api_base": addr + "/v1",
            "api_key": "qq-local",
            "extra_headers": {
                "X-OwlTrail-User": "ccclau",
                "X-User": "ccclau",
                "X-Agent-Tool": "clau",
                "X-Request-Context": "front-" + persona,
                "X-Project": "ccclau",
            },
        }},
        "tools": {
            "exec": {"enable": False},
            "file": {"enable": False},
            "web": {"enable": False},
            "cli_apps": {"enable": False},
            "my": {"enable": False},
            "image_generation": {"enabled": False},
            "restrict_to_workspace": True,
            "mcp_servers": {},
        },
        "modelPresets": {"qq": {
            # 222 = Universal: nimmt das gerade geladene lokale Modell (CLAU_FRONT_MODELL überschreibt)
            "model": os.environ.get("CLAU_FRONT_MODELL") or rollen.wert("nanobot", "modell") or "222",
            "provider": "custom",
            "supports_images": rollen.wert("nanobot", "bilder") == "ja",
            "context_window_tokens": 94000,
            "max_tokens": 8192,
            "temperature": 0.4,
        }},
        "gateway": {"host": "127.0.0.1", "port": gw_port},
        "channels": {
            "websocket": {"enabled": True, "host": "127.0.0.1", "port": ws_port},
            "telegram": {
                "enabled": False, "token": "", "useProxy": False, "allowFrom": [],
                "groupPolicy": "mention", "mode": "polling", "replyToMessage": False,
                "reactEmoji": "👀", "connectionPoolSize": 32, "poolTimeout": 5.0,
                "streaming": True, "inlineKeyboards": False, "richMessages": False,
                "streamEditInterval": 0.6, "webhookUrl": "", "webhookListenHost": "127.0.0.1",
                "webhookListenPort": 8081, "webhookPath": "/telegram", "webhookSecretToken": "",
                "webhookMaxConnections": 4,
            },
        },
    }


def anlegen(persona, name=None):
    if persona not in personas():
        fehler("unbekannte Persona '%s' (verfügbar: %s)" % (persona, ", ".join(personas()) or "keine"))
    name = persona if name is None else name
    if not NAMEN_RE.match(name):
        fehler("Name ungültig (nur a-z, 0-9, _ und -, 1 bis 40 Zeichen)")
    home = instanz_ordner(name)
    if os.path.exists(os.path.join(home, "config.json")):
        fehler("Instanz '%s' existiert bereits" % name)
    addr = qq_adresse()
    if not addr:
        fehler("keine QuiteQue-Adresse (OWL_BASE_URL in Umgebung oder clau.conf)")

    ws = os.path.join(home, "workspace")
    with open(persona_pfad(persona), encoding="utf-8") as f:
        soul = f.read()
    schreib_datei(os.path.join(ws, "SOUL.md"), soul)
    schreib_datei(os.path.join(ws, "USER.md"), USER_VORLAGE)
    schreib_datei(os.path.join(ws, "memory", "MEMORY.md"), MEM_VORLAGE)
    schreib_datei(os.path.join(home, "PERSONA"), persona + "\n")
    schreib_datei(os.path.join(home, "PERSONA_STAND"), hashlib.sha256(soul.encode("utf-8")).hexdigest() + "\n")

    gw_port, ws_port = freie_ports()
    cfg = config_bauen(name, persona, home, addr, gw_port, ws_port)
    os.makedirs(home, exist_ok=True)
    schreib_config(name, cfg)
    print("Instanz '%s' (Persona %s) angelegt unter %s" % (name, persona, home))
    print("  Gateway 127.0.0.1:%d, WebSocket 127.0.0.1:%d, Telegram aus (Token fehlt)" % (gw_port, ws_port))
    aktualisieren(name)


def liste():
    inst = vorhandene()
    if not inst:
        print("keine Instanzen unter " + FRONT)
        return
    for name, persona in inst.items():
        try:
            tg = lese_config(name).get("channels", {}).get("telegram", {})
        except SystemExit:
            tg = {}
        laeuft = subprocess.run(["tmux", "has-session", "-t", "=" + tmux_sitzung(name)],
                                capture_output=True).returncode == 0
        tok = "Token ✓" if tg.get("token") else "kein Token"
        ids = ", ".join(str(x) for x in tg.get("allowFrom") or []) or "keine"
        print("%-16s %-12s %-10s erlaubt: %-14s %s" % (name, persona or "?", tok, ids,
                                                         "läuft" if laeuft else "gestoppt"))


def tmux_sitzung(name):
    return "clau-front-" + name


def _warte_auf_adresse(name, sekunden=180):
    """Beim Hochfahren ist die Adresse, an die sich der App-Kanal bindet (VPN), oft noch nicht da."""
    host = lese_config(name).get("channels", {}).get("websocket", {}).get("host") or ""
    try:
        adresse = ipaddress.ip_address(host)
    except ValueError:
        return   # leer oder ein Name: darauf ist nicht zu warten
    if adresse.is_loopback or adresse.is_unspecified:
        return
    ende = time.time() + sekunden
    while time.time() < ende:
        try:
            with socket.socket() as s:
                s.bind((host, 0))
            return
        except OSError:
            time.sleep(2)


def starten(name, falls_noetig=False):
    if not NAMEN_RE.match(name):
        fehler("Name ungültig (nur a-z, 0-9, _ und -)")
    sitzung = tmux_sitzung(name)
    if falls_noetig:   # Autostart: läuft er schon, ist nichts zu tun
        if subprocess.run(["tmux", "has-session", "-t", "=" + sitzung], capture_output=True).returncode == 0:
            return
        _warte_auf_adresse(name)
    aktualisieren(name)
    cfg = lese_config(name)
    home = instanz_ordner(name)
    if subprocess.run(["tmux", "has-session", "-t", "=" + sitzung],
                      capture_output=True).returncode == 0:
        fehler("läuft bereits (tmux '%s')" % sitzung)
    if not os.path.isfile(VENV_NANOBOT):
        fehler("nanobot nicht gefunden unter " + VENV_NANOBOT)
    if not os.path.isfile(FRONT_START):
        fehler("front_start.py nicht gefunden unter " + FRONT_START)
    host = cfg.get("gateway", {}).get("host", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost"):
        fehler("Gateway bindet nicht nur auf localhost (%s)" % host)
    gw = cfg.get("gateway", {}).get("port")
    ws = cfg.get("channels", {}).get("websocket", {}).get("port")
    if (isinstance(gw, int) and not port_frei(gw)) or (isinstance(ws, int) and ws and not port_frei(ws, cfg["channels"]["websocket"].get("host") or "127.0.0.1")):
        neu_gw, neu_ws = freie_ports(ohne=[gw])         # ein anderes Programm hält den Port: auf ein freies Paar ausweichen
        cfg.setdefault("gateway", {})["port"] = neu_gw
        if isinstance(ws, int):
            cfg.setdefault("channels", {}).setdefault("websocket", {})["port"] = neu_ws
        schreib_config(name, cfg)
        print("Port %s/%s ist von einem anderen Programm belegt – der Bot nimmt %s/%s." % (gw, ws, neu_gw, neu_ws))
    _sitzungsdienst_sicherstellen()
    venv_python = os.path.join(os.path.dirname(VENV_NANOBOT), "python")
    logdatei = os.path.join(home, "bot.log")
    start = "exec " + " ".join(shlex.quote(a) for a in [venv_python, FRONT_START, "--home", home, "gateway", "--foreground"]) \
            + " >> " + shlex.quote(logdatei) + " 2>&1"
    open(logdatei, "a").close()
    os.chmod(logdatei, 0o600)
    subprocess.run(["tmux", "new-session", "-d", "-s", sitzung, "sh", "-c", start], check=True)
    time.sleep(float(os.environ.get("CLAU_BOT_STARTPRUEFUNG", "4")))
    if subprocess.run(["tmux", "has-session", "-t", "=" + sitzung], capture_output=True).returncode != 0:
        try:
            with open(logdatei, encoding="utf-8", errors="replace") as f:
                ende = "".join(f.readlines()[-15:])
        except OSError:
            ende = ""
        fehler("Der Bot ist gleich nach dem Start wieder beendet. Letzte Zeilen aus %s:\n%s" % (logdatei, ende.rstrip() or "(leer)"))
    print("gestartet: tmux '%s' (Gateway nur 127.0.0.1, gesperrte Werkzeuge aktiv; Log: %s)" % (sitzung, logdatei))
    dauerbetrieb.bot_autostart(name, True, os.path.join(REPO, "clau.sh"))


def _sitzungsdienst_sicherstellen():
    """Plugin-Sitzungen brauchen den Sitzungsdienst: läuft er nicht, als systemd-Userdienst einrichten.
    Ohne systemd nur ein Hinweis (der Bot läuft trotzdem, nur ohne Hintergrund-Sitzungen)."""
    import urllib.request
    import urllib.error
    api = os.environ.get("CLAU_SITZUNGEN_API", "http://127.0.0.1:17777")
    try:
        urllib.request.urlopen(api + "/liste", timeout=2).close()
        return
    except urllib.error.HTTPError:
        return   # antwortet (z. B. 401 ohne Token) → läuft
    except (urllib.error.URLError, OSError):
        pass
    if os.environ.get("CLAU_KEIN_SITZUNGSDIENST") == "1" or not shutil.which("systemctl"):
        print("Hinweis: Sitzungsdienst läuft nicht (clau --sitzungen-dienst install) – "
              "Plugin-Sitzungen sind bis dahin nicht verfügbar.")
        return
    r = subprocess.run(["bash", os.path.join(REPO, "clau.sh"), "--sitzungen-dienst", "install"],
                       capture_output=True, text=True, timeout=60)
    print("Sitzungsdienst eingerichtet." if r.returncode == 0 else
          "Hinweis: Sitzungsdienst ließ sich nicht starten – Plugin-Sitzungen fehlen.")


def stoppen(name):
    if not NAMEN_RE.match(name):
        fehler("Name ungültig (nur a-z, 0-9, _ und -)")
    sitzung = tmux_sitzung(name)
    if subprocess.run(["tmux", "has-session", "-t", "=" + sitzung],
                      capture_output=True).returncode != 0:
        fehler("läuft nicht (tmux '%s')" % sitzung)
    subprocess.run(["tmux", "kill-session", "-t", "=" + sitzung], check=True)
    _bot_proxy_stoppen(instanz_ordner(name))
    dauerbetrieb.bot_autostart(name, False, os.path.join(REPO, "clau.sh"))
    print("gestoppt: tmux '%s'" % sitzung)


def _handy_token():
    """(token, botname, erlaubte_ids) aus clau „Telegram / Handy“ (~/.config/clau/telegram.conf) oder leer."""
    pfad = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                        "clau", "telegram.conf")
    werte = {}
    try:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                m = re.match(r'^\s*(CLAU_TG_[A-Z_]+)=("([^"]*)"|(\S*))', z)
                if m:
                    werte[m.group(1)] = m.group(3) if m.group(3) is not None else m.group(4)
    except OSError:
        pass
    ids = [i.strip() for i in (werte.get("CLAU_TG_ALLOWED_USER") or "").split(",") if i.strip()]
    return werte.get("CLAU_TG_BOT_TOKEN", ""), werte.get("CLAU_TG_BOT_NAME", ""), ids


def token(name, tg_id=None, tok=""):
    if not NAMEN_RE.match(name):
        fehler("Name ungültig (nur a-z, 0-9, _ und -)")
    cfg = lese_config(name)
    tg = cfg.setdefault("channels", {}).setdefault("telegram", {})
    erlaubt = [str(x) for x in (tg.get("allowFrom") or [])]
    h_tok, h_name, h_ids = _handy_token()
    if tok:
        if tg_id is None and not erlaubt and h_ids:
            tg_id = h_ids[0]
    elif h_tok and sys.stdin.isatty():
        w = input("Token aus „Telegram / Handy“ übernehmen (Bot %s)? [J/n]: "
                  % ("@" + h_name if h_name else "schon gespeichert")).strip().lower()
        if w in ("", "j", "ja", "y", "yes"):
            tok = h_tok
            print("Hinweis: Ein Token kann nur von EINEM Programm gleichzeitig abgefragt werden —"
                  " „Bot starten“ unter Telegram/Handy dann nicht parallel laufen lassen.")
            if tg_id is None and not erlaubt and h_ids:
                tg_id = h_ids[0]
    if not tok:
        tok = getpass.getpass("Telegram-Token für '%s' (von @BotFather, wird nicht angezeigt): " % name)
    if not tok.strip():
        fehler("leerer Token — nichts geschrieben")
    if tg_id is None and not erlaubt:
        print("Wer darf mit dem Bot schreiben? Deine Telegram-ID (Zahl) bekommst du z.B. von @userinfobot.")
        tg_id = input("Telegram-ID: ").strip()
    if tg_id:
        if not TELEGRAM_ID_RE.match(tg_id):
            fehler("Telegram-ID muss eine Zahl sein (nicht @name) — nichts geschrieben")
        if tg_id not in erlaubt:
            erlaubt.append(tg_id)
    if not erlaubt:
        fehler("keine erlaubte Telegram-ID — der Bot würde niemandem antworten; nichts geschrieben")
    tg["token"] = tok.strip()
    tg["allowFrom"] = erlaubt
    tg["enabled"] = True
    schreib_config(name, cfg)
    bn = _telegram_botname(tok.strip())
    if bn:
        meta = meta_lesen(instanz_ordner(name))
        meta["bot_name"] = bn
        meta_schreiben(instanz_ordner(name), meta)
    print("✅ Token OK — Telegram für '%s' eingerichtet (Datei 600); erlaubt: %s" % (name, ", ".join(erlaubt)))
    print("Nur diese ID bekommt Antworten. Weitere: clau --bot token %s --id <ID>" % name)


def token_loeschen(name):
    if not NAMEN_RE.match(name):
        fehler("Name ungültig (nur a-z, 0-9, _ und -)")
    cfg = lese_config(name)
    tg = cfg.setdefault("channels", {}).setdefault("telegram", {})
    tg["token"] = ""
    tg["enabled"] = False
    schreib_config(name, cfg)
    print("Token von '%s' gelöscht, Telegram aus. Läuft der Bot noch: clau --bot stoppen %s" % (name, name))


def venv_anlegen(venv):
    """venv anlegen: erst python -m venv; fehlt dessen Systempaket (python3-venv), mit uv (--seed bringt pip mit). True = pip da."""
    pip = os.path.join(venv, "bin", "pip")
    if subprocess.run([sys.executable, "-m", "venv", venv]).returncode == 0 and os.path.isfile(pip):
        return True
    shutil.rmtree(venv, ignore_errors=True)       # keine halben Reste
    uv = shutil.which("uv")
    if uv:
        print("python -m venv geht hier nicht (Paket python3-venv fehlt) – nehme uv: " + uv)
        if subprocess.run([uv, "venv", "--seed", "--python", sys.executable, venv]).returncode == 0 and os.path.isfile(pip):
            return True
        shutil.rmtree(venv, ignore_errors=True)
    return False


def installieren():
    """nanobot in ein eigenes venv installieren (nicht ins System-Python)."""
    if os.path.isfile(VENV_NANOBOT):
        print("nanobot ist schon installiert: " + VENV_NANOBOT)
        return
    venv = os.path.dirname(os.path.dirname(VENV_NANOBOT))
    os.makedirs(FRONT, exist_ok=True)
    print("Lege venv an: " + venv)
    if not venv_anlegen(venv):
        fehler("venv fehlgeschlagen. Debian/Ubuntu/Mint: sudo apt install python%d.%d-venv  (oder uv installieren) — dann clau --bot erneut"
               % sys.version_info[:2])
    pip = os.path.join(venv, "bin", "pip")
    # Langsame/wackelige Leitungen (Hotspot, Mobilfunk: ~1 s Antwortzeit, 50 KB/s): pip wartet sonst nur
    # 15 s und gibt nach 5 Versuchen auf. Mehr Geduld + mehrere Durchläufe; fertig geladene Pakete
    # bleiben im pip-Cache, ein neuer Durchlauf macht dort weiter. Rund 110 MB insgesamt.
    geduld = ["--timeout", os.environ.get("CLAU_PIP_TIMEOUT", "120"), "--retries", "10",
              "--progress-bar", "on", "--disable-pip-version-check"]
    durchlaeufe = int(os.environ.get("CLAU_PIP_DURCHLAEUFE", "3"))
    print("Lade nanobot (~110 MB). Bei langsamer Leitung dauert das — Abbrüche werden wiederholt.")
    for quelle in (NANOBOT_PIP, NANOBOT_GIT):
        for n in range(1, durchlaeufe + 1):
            print("Installiere %s (Durchlauf %d/%d) …" % (quelle, n, durchlaeufe), flush=True)
            if subprocess.run([pip, "install", *geduld, *quelle.split()]).returncode == 0 \
                    and os.path.isfile(VENV_NANOBOT):
                print("nanobot installiert.")
                return
    fehler("nanobot-Installation fehlgeschlagen — Internetverbindung prüfen (clau --bot installieren "
           "setzt fort, schon geladene Pakete bleiben im Cache)")


def der_bot():
    """Ein Bot pro clau: der vorhandene (bei mehreren der erste), sonst 'bot'."""
    vorh = list(vorhandene())
    return vorh[0] if vorh else "bot"


def status():
    """Kurzstatus für das Menü (Token wird nie ausgegeben)."""
    name = der_bot()
    if not os.path.exists(instanz_config(name)):
        print("   noch nicht eingerichtet — 1) wählen (Telegram ist freiwillig)")
        return
    cfg = lese_config(name)
    tg = cfg.get("channels", {}).get("telegram", {})
    laeuft = subprocess.run(["tmux", "has-session", "-t", "=" + tmux_sitzung(name)],
                            capture_output=True).returncode == 0
    meta = meta_lesen(instanz_ordner(name))
    cfg = lese_config(name)
    tg = cfg.get("channels", {}).get("telegram", {})
    bn = meta.get("bot_name")
    namen = meta.get("nutzer_namen") or {}
    ids = ", ".join("%s%s" % (i, " (%s)" % namen[str(i)] if namen.get(str(i)) else "")
                    for i in tg.get("allowFrom") or []) or "niemand"
    persona = ""
    try:
        with open(os.path.join(instanz_ordner(name), "PERSONA"), encoding="utf-8") as f:
            persona = f.read().strip()
    except OSError:
        pass
    modell = cfg.get("modelPresets", {}).get("qq", {}).get("model", "?")
    print("   %s · Telegram %s · %s · Persona %s · Modell %s" % (
        "Bot @" + bn if bn else "Bot", "✓" if _telegram_an(cfg) else "aus",
        "läuft ●" if laeuft else "gestoppt ○", persona or "?", modell))
    ws = cfg.get("channels", {}).get("websocket", {})
    if ws.get("enabled"):
        print("   Websocket: %s:%s%s" % (ws.get("host", "127.0.0.1"), ws.get("port"),
                                        " · App aus" if meta.get("app") == "aus" else ""))
    if meta.get("apps"):
        print("   Apps gekoppelt: " + ", ".join(
            "%s (%s, %s)" % (a.get("name"), a.get("ip"), time.strftime("%d.%m. %H:%M", time.localtime(a.get("zeit", 0))))
            for a in meta["apps"]))
    if not tg.get("token"):
        return
    print("   Erlaubt: " + ids)
    gr = meta.get("gruppen") or {}
    print("   Gruppen: %s%s" % ("antwortet auf alles" if tg.get("groupPolicy") == "open" else "nur bei @Erwähnung",
                               (" · bekannt: " + ", ".join("%s (%s)" % (t or "?", g) for g, t in gr.items())) if gr else ""))


def umschalten():
    name = der_bot()
    if not os.path.exists(instanz_config(name)):
        fehler("noch kein Bot eingerichtet")
    if subprocess.run(["tmux", "has-session", "-t", "=" + tmux_sitzung(name)],
                      capture_output=True).returncode == 0:
        stoppen(name)
    else:
        starten(name)


def _bot_laeuft(name):
    return subprocess.run(["tmux", "has-session", "-t", "=" + tmux_sitzung(name)],
                          capture_output=True).returncode == 0


def _erlauben(name, uid, anzeigename=""):
    """ID dauerhaft erlauben (allowFrom + Name in clau.json) — über tg_nutzer, damit alles an einer Stelle liegt."""
    import tg_nutzer
    tg_nutzer.hinzufuegen("bot:" + name, uid, anzeigename)


def _koppeln_laufend(name, bis, t0, fenster=None):
    """Bot läuft: nanobot schickt Unbekannten im Direktchat einen Kopplungscode und legt ihn in
    <home>/pairing.json ab. Der erste neue Eintrag nach t0 wird erlaubt — über allowFrom in config.json,
    das der Bot live nachlädt (front_start.freigabe_live). pairing.json wird im Fenster nur gelesen:
    nanobot schreibt sie selbst, gleichzeitiges Schreiben ging verloren."""
    import time
    pfad = os.path.join(instanz_ordner(name), "pairing.json")
    # Scharf schalten: alte offene Anfragen verwerfen — sonst bekäme jemand, der schon vorher geschrieben
    # hat, keinen neuen Eintrag (nanobot verwendet seinen alten Code weiter)
    try:
        with open(pfad, encoding="utf-8") as f:
            d = json.load(f)
        alt = {c: i for c, i in (d.get("pending") or {}).items()
               if i.get("channel") == "telegram" and float(i.get("created_at") or 0) < t0}
        if alt:
            for c in alt:
                d["pending"].pop(c, None)
            fd = os.open(pfad + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
            os.replace(pfad + ".tmp", pfad)
    except (OSError, ValueError):
        pass
    while time.time() < bis and not (fenster and fenster.zu.is_set()):
        try:
            with open(pfad, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        neu = [(c, i) for c, i in (d.get("pending") or {}).items()
               if i.get("channel") == "telegram" and float(i.get("created_at") or 0) >= t0]
        if neu:
            code, info = min(neu, key=lambda x: float(x[1].get("created_at") or 0))
            sender = str(info["sender_id"])
            uid, _, uname = sender.partition("|")
            if fenster and not fenster.nehmen("telegram"):
                break   # eine App war schneller
            return uid, ("@" + uname) if uname else ""
        time.sleep(2)
    return None, None


def _koppeln_gestoppt(name, bis, fenster=None):
    """Bot gestoppt: Nachrichten selbst abholen (Direktchat UND Gruppe). Liefert (uid, name, gruppe)."""
    import time
    import urllib.request
    import urllib.error
    tok = lese_config(name).get("channels", {}).get("telegram", {}).get("token", "")
    if not tok:
        fehler("kein Token — erst einrichten")
    basis = "https://api.telegram.org/bot%s/" % tok
    schon = {str(x).split("|")[0].lstrip("@").lower() for x in
             lese_config(name).get("channels", {}).get("telegram", {}).get("allowFrom") or []}
    offset = None
    try:   # alte Nachrichten überspringen: nur was ab jetzt kommt, zählt
        with urllib.request.urlopen(basis + "getUpdates?timeout=0&offset=-1", timeout=20) as r:
            alt = json.load(r).get("result") or []
        if alt:
            offset = alt[-1]["update_id"] + 1
    except (urllib.error.URLError, OSError, ValueError):
        pass
    warten = 5 if fenster else 25   # mit App-Fenster kurz abfragen, damit es nach dem Koppeln gleich weitergeht
    while time.time() < bis and not (fenster and fenster.zu.is_set()):
        url = basis + "getUpdates?timeout=%d" % max(1, min(warten, int(bis - time.time())))
        if offset is not None:
            url += "&offset=%d" % offset
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                upd = json.load(r).get("result") or []
        except urllib.error.HTTPError as e:
            if e.code == 409:
                fehler("Der Bot läuft inzwischen — Kopplung bitte neu öffnen.")
            time.sleep(3)
            continue
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(3)
            continue
        for u in upd:
            offset = u["update_id"] + 1
            m = u.get("message") or u.get("edited_message") or {}
            fr = m.get("from") or {}
            if not fr.get("id") or fr.get("is_bot"):
                continue
            if str(fr["id"]) in schon or (fr.get("username") or "").lower() in schon:
                continue   # schon eingetragen: zählt nicht, Fenster bleibt offen
            ch = m.get("chat") or {}
            anz = " ".join(x for x in (fr.get("first_name"), fr.get("last_name")) if x)
            if fr.get("username"):
                anz = (anz + " @" + fr["username"]).strip()
            gruppe = (str(ch.get("id")), ch.get("title") or "") if ch.get("type") in ("group", "supergroup") else None
            if fenster and not fenster.nehmen("telegram"):
                return None, None, None   # eine App war schneller
            try:   # Offset bestätigen, damit der Bot die Nachricht später nicht noch einmal sieht
                urllib.request.urlopen(basis + "getUpdates?timeout=0&offset=%d" % offset, timeout=20).close()
            except (urllib.error.URLError, OSError):
                pass
            return str(fr["id"]), anz, gruppe
    return None, None, None


def _telegram_an(cfg):
    tg = cfg.get("channels", {}).get("telegram", {})
    return bool(tg.get("token")) and tg.get("enabled", True)


def zugang_setzen(name, was, wert):
    """Wer darf sich verbinden? was="telegram": wert "an"/"aus". was="app": "aus", "an" (automatisch), app_koppeln.ALLE
    oder eine Adresse dieses Rechners. Was aus ist, kommt gar nicht hinein – auch nicht beim Freischalten."""
    home = instanz_ordner(name)
    cfg = lese_config(name)
    meta = meta_lesen(home)
    if was == "telegram":
        tg = cfg.setdefault("channels", {}).setdefault("telegram", {})
        if wert == "an" and not tg.get("token"):
            fehler("kein Telegram-Token — erst 1)")
        tg["enabled"] = wert == "an"
        schreib_config(name, cfg)
    elif wert == "aus":
        cfg.setdefault("channels", {}).setdefault("websocket", {})["host"] = "127.0.0.1"   # nur noch dieser Rechner
        schreib_config(name, cfg)
        meta["app"] = "aus"
        meta_schreiben(home, meta)
    else:
        if wert == "an":
            funde = [a for _, a in app_koppeln.netz_adressen()]
            if not funde:
                fehler("keine Adresse im eigenen Netz oder VPN gefunden")
            adresse = app_koppeln.ALLE if len(funde) > 1 and app_koppeln.alle_erlaubt() else funde[0]
        else:
            adresse = wert
        app_zugang(name, adresse)    # prüft die Adresse und startet den Bot neu
        meta = meta_lesen(home)
        if wert == "an":
            meta.pop("app", None)
        else:
            meta["app"] = adresse
        meta_schreiben(home, meta)
        _fenster_zu()
        return
    _fenster_zu()
    if _bot_laeuft(name):
        stoppen(name)
        starten(name)


def _fenster_zu():
    """Ein offenes Freischalt-Fenster gilt nach einer Änderung der Zugänge nicht mehr."""
    if shutil.which("tmux") and subprocess.run(["tmux", "kill-session", "-t", "=clau-koppeln"],
                                               capture_output=True).returncode == 0:
        print("Freischalten abgeschaltet — bei Bedarf mit 4) neu scharf schalten.")


def zugaenge():
    """Menü „Zugänge“: Telegram, App und Netzwerkadresse einzeln schalten."""
    name = der_bot()
    if not os.path.exists(instanz_config(name)):
        fehler("noch kein Bot eingerichtet — erst 1)")
    while True:
        cfg = lese_config(name)
        ws = cfg.get("channels", {}).get("websocket", {})
        pref = meta_lesen(instanz_ordner(name)).get("app")
        host = ws.get("host", "127.0.0.1")
        offen = pref != "aus" and host not in ("127.0.0.1", "localhost")
        tg_token = cfg.get("channels", {}).get("telegram", {}).get("token")
        funde = app_koppeln.netz_adressen()
        print("\nZugänge (was aus ist, kommt nicht hinein)")
        print("  1) Telegram: %s" % ("an" if _telegram_an(cfg) else "aus" if tg_token else "aus (kein Token, siehe 1 im Bot-Menü)"))
        print("  2) App:      %s" % ("aus" if pref == "aus" else "an" if offen else "an, ab dem nächsten Freischalten"))
        wahl = []
        if pref != "aus":
            if len(funde) > 1 and app_koppeln.alle_erlaubt():
                wahl.append((app_koppeln.ALLE, "alle Schnittstellen"))
            wahl += [(a, "%s  %s" % (a, s)) for s, a in funde]
            for i, (a, text) in enumerate(wahl, 3):
                print("  %d)    %s %s" % (i, "●" if offen and a == host else "○", text))
        print("  0) Zurück")
        sys.stdout.write("Auswahl: ")
        sys.stdout.flush()
        w = sys.stdin.readline().strip()
        if w == "1" and tg_token:
            zugang_setzen(name, "telegram", "aus" if _telegram_an(cfg) else "an")
        elif w == "2":
            zugang_setzen(name, "app", "an" if pref == "aus" else "aus")
        elif w.isdigit() and 3 <= int(w) < 3 + len(wahl):
            zugang_setzen(name, "app", wahl[int(w) - 3][0])
        elif w in ("", "0"):
            return


def app_adresse():
    """Adresse, auf der eine App den Bot erreicht. Ohne Rückfrage: die einzige bzw. alle. Gefragt wird nur,
    wenn der Rechner auch eine öffentliche Adresse hat. Auf stdout kommt nur die Wahl (leer = ohne App), alles andere
    geht auf stderr (das Menü fängt stdout ab)."""
    name = der_bot()
    if not os.path.exists(instanz_config(name)):
        fehler("noch kein Bot eingerichtet — erst 1)")
    cfg = lese_config(name)
    telegram = _telegram_an(cfg)
    jetzt = cfg.get("channels", {}).get("websocket", {}).get("host")
    funde = app_koppeln.netz_adressen()
    pref = meta_lesen(instanz_ordner(name)).get("app")

    def sag(text, ende="\n"):
        sys.stderr.write(text + ende)
        sys.stderr.flush()

    if pref == "aus":
        if not telegram:
            fehler("App und Telegram sind aus — erst 9) Zugänge")
        print("")
        return
    if pref:    # fest gewählt: nie von selbst auf mehr Adressen ausweichen
        if pref in [a for _, a in funde] or (pref == app_koppeln.ALLE and app_koppeln.alle_erlaubt()):
            print(pref)
            return
        fehler("die gewählte App-Adresse %s geht gerade nicht — 9) Zugänge" % pref)
    if not funde:
        if not telegram:
            fehler("keine Adresse im eigenen Netz oder VPN gefunden")
        sag("Keine Adresse im eigenen Netz oder VPN gefunden — nur Telegram.")
        print("")
        return
    if len(funde) == 1:
        print(funde[0][1])
        return
    if app_koppeln.alle_erlaubt():
        sag("App-Adressen: " + ", ".join("%s (%s)" % (a, s) for s, a in funde))
        print(app_koppeln.ALLE)
        return
    standard = next((i for i, (_, a) in enumerate(funde, 1) if a == jetzt), 1)
    sag("Auf welcher Adresse soll die App den Bot erreichen?")
    for i, (schnittstelle, a) in enumerate(funde, 1):
        sag("   %d) %-15s %s" % (i, a, schnittstelle))
    if telegram:
        sag("   -) ohne App, nur Telegram")
    sag("Auswahl [%d]: " % standard, "")
    w = sys.stdin.readline().strip() or str(standard)
    if w == "-" and telegram:
        print("")
    elif w.isdigit() and 1 <= int(w) <= len(funde):
        print(funde[int(w) - 1][1])
    else:
        fehler("keine gültige Auswahl — nichts geändert")


def app_zugang(name, adresse):
    """Websocket-Kanal für eine App erreichbar machen: Adresse im eigenen Netz und ein Token."""
    if not os.path.exists(instanz_config(name)):
        fehler("noch kein Bot eingerichtet — erst 1)")
    cfg = lese_config(name)
    ws = cfg.setdefault("channels", {}).setdefault("websocket", {})
    bekannte = [a for _, a in app_koppeln.netz_adressen()]
    if adresse == app_koppeln.ALLE:
        if not app_koppeln.alle_erlaubt():
            fehler("„Auf allen“ geht hier nicht: der Rechner hat eine öffentliche Adresse (oder sie lässt sich nicht prüfen)")
    elif adresse not in bekannte and adresse != ws.get("host"):
        fehler("%s ist keine Adresse dieses Rechners im eigenen Netz oder VPN (%s)"
               % (adresse, ", ".join(bekannte) or "keine gefunden"))
    tok = ws.get("token") or ""
    neu = {"enabled": True, "host": adresse, "token": tok if len(tok) >= 16 else secrets.token_urlsafe(32),
           "sendToolHints": ws.get("sendToolHints", True)}
    if all(ws.get(k) == v for k, v in neu.items()):
        return
    ws.update(neu)
    schreib_config(name, cfg)
    print("✅ Bot für die App auf %s:%s erreichbar (mit Token)." % (adresse, ws.get("port")))
    if _bot_laeuft(name):
        stoppen(name)
        starten(name)


def app_sperren():
    """Neuer Token: alle Apps sind abgemeldet."""
    name = der_bot()
    if not os.path.exists(instanz_config(name)):
        fehler("noch kein Bot eingerichtet")
    cfg = lese_config(name)
    cfg.setdefault("channels", {}).setdefault("websocket", {})["token"] = secrets.token_urlsafe(32)
    schreib_config(name, cfg)
    meta = meta_lesen(instanz_ordner(name))
    if meta.pop("apps", None) is not None:
        meta_schreiben(instanz_ordner(name), meta)
    print("🔒 Neuer Token. Alle Apps sind abgemeldet; neu koppeln mit 4).")
    if _bot_laeuft(name):
        stoppen(name)
        starten(name)


def _app_gekoppelt(name, geraet, ip):
    meta = meta_lesen(instanz_ordner(name))
    meta["apps"] = (meta.get("apps") or [])[-9:] + [{"name": geraet, "ip": ip, "zeit": int(time.time())}]
    meta_schreiben(instanz_ordner(name), meta)
    if not _bot_laeuft(name):
        starten(name)
    print("✅ App gekoppelt: %s (%s). Nicht deine? clau --bot → 8) App-Zugang sperren." % (geraet, ip))
    print("🔒 Wieder zu.")


def koppeln(minuten=24 * 60, adresse=None):
    """Kopplungsfenster für <minuten> (Standard 24 Std.): Der erste neue Telegram-Nutzer ODER — mit <adresse> — die
    erste App ist drin, dann geht es wieder zu."""
    name = der_bot()
    if not os.path.exists(instanz_config(name)):
        fehler("noch kein Bot eingerichtet")
    telegram = _telegram_an(lese_config(name))
    if adresse and meta_lesen(instanz_ordner(name)).get("app") == "aus":
        fehler("App-Zugang ist ausgeschaltet — 9) Zugänge")
    if not telegram and not adresse:
        fehler("Telegram ist nicht eingerichtet — für eine App: koppeln --adresse <IP dieses Rechners> (Menü 4)")
    fenster = app_koppeln.Fenster()
    server = None
    if adresse:
        app_zugang(name, adresse)
        if not telegram and not _bot_laeuft(name):
            starten(name)
        ws = lese_config(name)["channels"]["websocket"]
        try:
            server = app_koppeln.server_starten(
                adresse, {"token": ws["token"], "botPort": ws["port"], "rechner": socket.gethostname()}, fenster)
        except OSError as e:
            fehler("Koppeln auf %s:%d geht nicht: %s" % (adresse, app_koppeln.PORT, e))
    t0 = time.time()
    bis = t0 + 60 * max(1, int(minuten))
    bn = meta_lesen(instanz_ordner(name)).get("bot_name")
    dauer = ("%d Std." % (minuten // 60)) if minuten >= 60 and minuten % 60 == 0 else ("%d Min." % minuten)
    print("🔓 Scharf geschaltet für %s (wie WPS). Wer zuerst kommt, ist drin:" % dauer)
    if adresse:
        zeig = " oder ".join(a for _, a in app_koppeln.netz_adressen()) if adresse == app_koppeln.ALLE else adresse
        print("   App: Adresse %s eintragen → „Koppeln“" % zeig)
    uid = gruppe = anz = None
    try:
        if not telegram:
            sys.stdout.flush()
            fenster.zu.wait(max(0, bis - time.time()))
        elif _bot_laeuft(name):
            print("   Telegram: %s im DIREKTCHAT schreiben (Gruppen gehen nur bei gestopptem Bot). Schon "
                  "Eingetragene zählen nicht." % (("@" + bn) if bn else "dem Bot"), flush=True)
            uid, anz = _koppeln_laufend(name, bis, t0, fenster if server else None)
        else:
            print("   Telegram: %s im Direktchat oder in einer Gruppe schreiben. Schon Eingetragene zählen "
                  "nicht." % (("@" + bn) if bn else "dem Bot"), flush=True)
            uid, anz, gruppe = _koppeln_gestoppt(name, bis, fenster if server else None)
    finally:
        if server:
            server.shutdown()
            server.server_close()
    if fenster.sieger == "app":
        _app_gekoppelt(name, *fenster.app)
        return
    if not uid:
        print("Zeit abgelaufen — niemand Neues hat sich gemeldet. Nichts geändert.")
        return
    _erlauben(name, uid, anz)
    if gruppe:
        meta = meta_lesen(instanz_ordner(name))
        meta.setdefault("gruppen", {})[gruppe[0]] = gruppe[1]
        meta_schreiben(instanz_ordner(name), meta)
        print("✅ Gruppe gemerkt: %s %s" % gruppe)
    print("🔒 Wieder zu. Die Person kann dem Bot jetzt schreiben.")


def gruppenmodus(modus=None):
    """Gruppen: 'mention' = antwortet nur bei @Erwähnung, 'open' = auf jede Nachricht erlaubter Nutzer."""
    name = der_bot()
    cfg = lese_config(name)
    tg = cfg.setdefault("channels", {}).setdefault("telegram", {})
    if modus is None:
        modus = "open" if tg.get("groupPolicy", "mention") == "mention" else "mention"
    if modus not in ("open", "mention"):
        fehler("Modus ist open oder mention")
    tg["groupPolicy"] = modus
    schreib_config(name, cfg)
    print("Gruppen: %s" % ("antwortet auf jede Nachricht erlaubter Nutzer" if modus == "open"
                           else "antwortet nur, wenn er mit @Name erwähnt wird"))
    if modus == "open":
        print("Damit er alle Gruppennachrichten sieht: bei @BotFather /setprivacy → Bot wählen → Disable "
              "(oder den Bot in der Gruppe zum Admin machen). Topics/Themen werden je eigenes Gespräch.")
    if _bot_laeuft(name):
        stoppen(name)
        starten(name)


def _telegram_botname(tok):
    """@-Name des Bots per getMe (None bei falschem Token/keiner Verbindung). Token wird nie ausgegeben."""
    import urllib.request
    import urllib.error
    if not re.match(r"^[0-9]{5,20}:[A-Za-z0-9_-]{20,}$", tok or ""):
        return None
    if os.environ.get("CLAU_TELEGRAM_OFFLINE") == "1":   # Tests: kein Netz
        return "testbot"
    try:
        with urllib.request.urlopen("https://api.telegram.org/bot%s/getMe" % tok, timeout=20) as r:
            d = json.load(r)
        return (d.get("result") or {}).get("username") if d.get("ok") else None
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _frage(text, standard=None):
    w = input("%s%s: " % (text, " [%s]" % standard if standard else "")).strip()
    return w or (standard or "")


def einrichten():
    """Geführte Einrichtung des Bots; Telegram ist freiwillig (ohne Token: nur Websocket auf 127.0.0.1)."""
    if not qq_adresse():
        fehler("keine QuiteQue-Adresse (OWL_BASE_URL) — erst clau einrichten")
    installieren()
    name = der_bot()
    # 1) Token: übernehmen oder einfügen; Telegram bestätigt ihn
    tok = ""
    h_tok, h_name, _ = _handy_token()
    if h_tok:
        w = _frage("Token aus der alten Telegram-Einrichtung übernehmen (Bot %s)? (j/n)"
                   % ("@" + h_name if h_name else "schon gespeichert"), "j").lower()
        if w.startswith(("j", "y")):
            tok = h_tok
    if not tok:
        tok = getpass.getpass("Telegram-Token von @BotFather (wird nicht angezeigt; Enter = ohne Telegram): ").strip()
    if tok:
        botname = _telegram_botname(tok)
        if not botname:
            fehler("Telegram kennt diesen Token nicht (oder keine Verbindung) — Token bei @BotFather prüfen")
        print("✅ Token OK — Bot @%s" % botname)
    if not os.path.exists(instanz_config(name)):
        ps = personas()
        print("Persona = Art, wie der Bot spricht: " + ", ".join(ps))
        persona = _frage("Persona", "verwalter" if "verwalter" in ps else (ps[0] if ps else None))
        if persona not in ps:
            fehler("unbekannte Persona")
        anlegen(persona, name)
    if tok:
        token(name, tok=tok)
    telegram = bool(lese_config(name).get("channels", {}).get("telegram", {}).get("token"))
    if not telegram:
        ws = lese_config(name).get("channels", {}).get("websocket", {}).get("port")
        print("✅ Bot ohne Telegram eingerichtet. Zugang: Websocket auf 127.0.0.1:%s (nur dieser Rechner)." % ws)
        print("   Eine App verbinden: clau --bot → 4) Freischalten.")
    if _frage("Jetzt starten? (j/n)", "j").lower().startswith("j"):
        laeuft = subprocess.run(["tmux", "has-session", "-t", "=" + tmux_sitzung(name)],
                                capture_output=True).returncode == 0
        if laeuft:
            stoppen(name)
        starten(name)
        print("%sLog: tmux attach -t %s (raus: Strg+b d)"
              % ("Schreib dem Bot jetzt in Telegram. " if telegram else "", tmux_sitzung(name)))
    print("Später: clau --bot (Menü) · clau --bot starten | stoppen | status")


def main(argv=None):
    p = argparse.ArgumentParser(prog="front_instanz.py", description=__doc__)
    sub = p.add_subparsers(dest="befehl", required=True)

    a = sub.add_parser("anlegen", help="Instanz aus Persona anlegen")
    a.add_argument("persona")
    a.add_argument("--name", default=None)

    sub.add_parser("liste", help="Instanzen auflisten")
    sub.add_parser("status", help="Kurzstatus des Bots (ein Bot pro clau)")
    sub.add_parser("namen", help="Namen der Instanzen (eine Zeile je Instanz)")
    sub.add_parser("umschalten", help="Bot starten, wenn gestoppt – sonst stoppen")
    ko = sub.add_parser("koppeln", help="Kopplungsfenster: der erste Telegram-Nutzer oder die erste App ist drin")
    ko.add_argument("--minuten", type=int, default=24 * 60)
    ko.add_argument("--adresse", default=None, help="auch eine App koppeln: IP dieses Rechners im eigenen Netz/VPN")
    sub.add_parser("app-adresse", help="Adresse für die App wählen (gibt nur die Wahl aus)")
    az = sub.add_parser("app-zugang", help="Websocket-Kanal für eine App erreichbar machen (Adresse + Token)")
    az.add_argument("adresse")
    sub.add_parser("app-sperren", help="neuer Token: alle Apps abmelden")
    sub.add_parser("zugaenge", help="Menü: Telegram, App und Netzwerkadresse schalten")
    gm = sub.add_parser("gruppen", help="Gruppenmodus: open | mention (ohne Wert: umschalten)")
    gm.add_argument("modus", nargs="?", default=None)

    u = sub.add_parser("aktualisieren", help="Aktive Plugins in MCP-Server + Fähigkeiten-Block spiegeln")
    u.add_argument("name")

    s = sub.add_parser("starten", help="Gateway in tmux starten")
    s.add_argument("name", nargs="?", default=None)
    s.add_argument("--falls-noetig", action="store_true", help="nichts tun, wenn er schon läuft (Autostart)")

    t = sub.add_parser("stoppen", help="tmux-Sitzung beenden")
    t.add_argument("name", nargs="?", default=None)

    k = sub.add_parser("token", help="Telegram-Token + erlaubte Telegram-ID eintragen")
    k.add_argument("name", nargs="?", default=None)
    k.add_argument("--id", default=None, help="erlaubte Telegram-ID (Zahl)")

    kl = sub.add_parser("token-loeschen", help="Telegram-Token entfernen (Telegram aus)")
    kl.add_argument("name", nargs="?", default=None)

    sub.add_parser("installieren", help="nanobot in eigenes venv installieren")
    sub.add_parser("einrichten", help="geführte Einrichtung (installieren, anlegen, Token, starten)")

    arg = p.parse_args(argv)
    if arg.befehl in ("starten", "stoppen", "token", "token-loeschen", "aktualisieren") and arg.name is None:
        arg.name = der_bot()   # ein Bot pro clau: Name darf fehlen
    if arg.befehl == "anlegen":
        anlegen(arg.persona, arg.name)
    elif arg.befehl == "liste":
        liste()
    elif arg.befehl == "status":
        status()
    elif arg.befehl == "namen":
        print("\n".join(vorhandene()))
    elif arg.befehl == "umschalten":
        umschalten()
    elif arg.befehl == "koppeln":
        koppeln(arg.minuten, arg.adresse)
    elif arg.befehl == "app-adresse":
        app_adresse()
    elif arg.befehl == "app-zugang":
        app_zugang(der_bot(), arg.adresse)
    elif arg.befehl == "zugaenge":
        zugaenge()
    elif arg.befehl == "app-sperren":
        app_sperren()
    elif arg.befehl == "gruppen":
        gruppenmodus(arg.modus)
    elif arg.befehl == "aktualisieren":
        aktualisieren(arg.name)
    elif arg.befehl == "starten":
        starten(arg.name, arg.falls_noetig)
    elif arg.befehl == "stoppen":
        stoppen(arg.name)
    elif arg.befehl == "token":
        token(arg.name, arg.id)
    elif arg.befehl == "token-loeschen":
        token_loeschen(arg.name)
    elif arg.befehl == "installieren":
        installieren()
    elif arg.befehl == "einrichten":
        einrichten()


if __name__ == "__main__":
    main()
