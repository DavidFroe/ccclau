#!/usr/bin/env python3
"""clau_spawn_mcp.py — MCP-Server (stdio): Subagenten-Sitzungen via `clau --spawn` starten und verwalten.
Dünner Aufsatz auf clau.sh (Befehle --spawn / --spawn-list / --spawn-stop) plus Vorlagen-Katalog
(alle subagenten/subagent_*.md und team/agents/*.md, mit Frontmatter-Standardwerten).
Registrieren: claude mcp add clau-spawn -- python3 /pfad/clau_spawn_mcp.py"""
import json
import os
import re
import subprocess
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
CLAU = os.path.join(HIER, "clau.sh")
NUR_LESEN_TOOLS = "Read,Glob,Grep"
STR = {"type": "string"}
LST = {"type": "array", "items": STR}

# Erlaubte Presets (vom Sitzungsdienst gesetzt): {"cc-141": {"modell": "owl:141", "effort": "low", "info": …}}.
# Sind welche gesetzt, nimmt starten Modell/Effort nur daraus.
try:
    PRESETS = json.loads(os.environ.get("CLAU_SPAWN_PRESETS_JSON") or "{}")
except ValueError:
    PRESETS = {}

_CTX_FEST = {"haiku": 200000, "sonnet": 1000000, "opus": 1000000, "owl:141": 97000}


def _ctx_text(modell):
    """Kontextfenster als '1M'/'128k' – aus den eingerichteten Anbietern oder bekannten Claude-Werten; sonst leer."""
    n = _CTX_FEST.get(modell, 0)
    if not n and modell.startswith("owl:"):
        try:
            sys.path.insert(0, HIER)
            import providers
            n = int((providers.entries().get(modell[4:]) or {}).get("ctx") or 0)
        except Exception:
            n = 0
    if not n:
        return ""
    return ("%dM" % (n // 1000000) if n >= 1000000 and n % 1000000 == 0 else "%dk" % (n // 1000)) + " Kontext"


def _faehig(n, p):
    """Eine Zeile je Preset: Name = Info [Harness · Modell · Kontext · Denktiefe · Werkzeuge] – damit der Hauptagent weiß, was der Helfer kann."""
    lesen = bool(p.get("nur_lesen"))
    if p.get("harness") == "pi":
        wz = "Lesen, Suchen, Bash; kein Schreiben/Ändern" if lesen else "Lesen, Suchen, Bash, Schreiben/Ändern; keine MCPs/Skills"
        teile = ["pi", p["modell"], _ctx_text(p["modell"])]
    else:
        wz = ("nur Lesen/Suchen (Read, Glob, Grep), kein Bash" if lesen
              else "alle Claude-Code-Werkzeuge samt der MCPs/Skills dieses Rechners")
        teile = ["claude", p["modell"], _ctx_text(p["modell"])] + (["Denktiefe " + p["effort"]] if p.get("effort") else [])
    return "%s = %s [%s · %s]" % (n, p.get("info") or p["modell"], " · ".join(t for t in teile if t), wz)


TOOLS = [
    ("starten", "Subagenten-Sitzung in tmux starten (clau --spawn), fertig bei clau angemeldet. "
     "Mit agent: nutzt die Vorlage subagenten/subagent_<agent>.md (Standardwerte aus ihrer Kopfzeile); "
     "auftrag-Text ohne Auftragsdatei → 'Lies … und führe diese Aufgabe aus: <auftrag>'. "
     + ("Modell, Effort und Rollen-Prompt kommen aus dem Preset (Vorgabe dieses Rechners, nicht änderbar)."
        if PRESETS else "Ausdrücklich gesetzte modell/effort/ordner gehen vor den Vorlagen-Werten.")
     + " Gibt Session-ID und tmux-Name zurück.",
     {"agent": STR, "name": STR, "auftrag": STR, "ordner": STR,
      **({"preset": {"type": "string", "enum": list(PRESETS), "description":
          "Unteragent (Name = Info [Harness · Modell · Kontext · Denktiefe · Werkzeuge]): " + "; ".join(_faehig(n, p) for n, p in PRESETS.items())
          + ". Modell, Effort und Rollen-Prompt kommen aus dem Preset."}} if PRESETS else
         {"modell": {"type": "string", "description": "z.B. owl:141, haiku, sonnet"},
          "effort": {"type": "string", "enum": ["low", "medium", "high", "max"]}})}, ["preset"] if PRESETS else []),
    ("liste", "Laufende Subagenten-Sitzungen (clau --spawn-list) mit tmux-Name, Status und Fortschritt.", {}, []),
    ("status", "Status einer Sitzung (id8, clau-<id8> oder Anzeigename) aus der Spawn-Liste.", {"sitzung": STR}, ["sitzung"]),
    ("stopp", "Eine Subagenten-Sitzung beenden (clau --spawn-stop), nur die genannte.", {"sitzung": STR}, ["sitzung"]),
    ("agenten_liste", "Vorlagen-Katalog (kompakt: Name, Art, Herkunft, ein Satz). Den vollen Text lädt der Subagent selbst über "
     "starten(agent=…). Mit voll=true zusätzlich Titel, Standardwerte aus der Kopfzeile, Datei und Auftrag.",
     {"voll": {"type": "boolean"}}, []),
    ("vorlage_anlegen", "Neue Vorlage subagenten/subagent_<name>.md nach Standardgerüst (Ziel, Regeln, Prüfung, Abgabe) anlegen. "
     "Namen nur [a-z0-9_]; vorhandene Vorlagen werden nicht überschrieben (bestaetigen=true nötig).",
     {"name": STR, "ziel": STR, "regeln": STR, "pruefung": STR, "abgabe": STR,
      "bestaetigen": {"type": "boolean"}}, ["name", "ziel"]),
]


def _proj():
    return os.environ.get("CLAU_SPAWN_DIR") or os.getcwd()


def _clau(*a, cwd=None):
    p = subprocess.run(["bash", CLAU] + list(a), cwd=cwd or _proj(), capture_output=True, text=True, timeout=120)
    return (p.stdout + p.stderr).strip() or "(leer)", p.returncode != 0


# ── Vorlagen-Katalog ──────────────────────────────────────────────────────────
def _frontmatter(txt):
    m = re.match(r"^---\n(.*?)\n---\n", txt, re.S)
    if not m:
        return {}
    d = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            d[k.strip()] = v.strip()
    return d


def _kurzbeschreibung(txt):
    m = re.search(r"^##\s*Ziel\s*\n+(.*)$", txt, re.M)
    if not m:
        return ""
    satz = re.split(r"(?<=[.!?])\s+", m.group(1).strip(), maxsplit=1)
    return satz[0].strip() if satz else ""


def _erster_satz(txt):
    im_fm = False
    for line in txt.splitlines():
        s = line.strip()
        if s == "---":
            im_fm = not im_fm
            continue
        if im_fm or not s or s.startswith(("#", "<!--", "- ", "* ")):
            continue
        satz = re.split(r"(?<=[.!?])\s+", s, maxsplit=1)
        return satz[0].strip() if satz else ""
    return ""


def _titel(txt):
    for line in txt.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def agenten_liste():
    proj = _proj()
    import glob as g
    out = []
    # Startbare Subagenten-Vorlagen (art: subagent)
    for herkunft, glob, strip in (
            ("subagenten", os.path.join(proj, "subagenten", "subagent_*.md"), "subagent_"),
            ("subagenten/kurz", os.path.join(proj, "subagenten", "kurz", "*_kurz.md"), ""),
            ("team/agents", os.path.join(proj, "team", "agents", "*.md"), "")):
        for f in sorted(g.glob(glob)):
            txt = open(f, encoding="utf-8", errors="replace").read()
            name = os.path.basename(f)[:-3]
            name = name[len(strip):] if strip else name
            fm = _frontmatter(txt)
            auf = sorted(g.glob(os.path.join(proj, "tracker", "auftraege", name + "-*.md")))
            out.append({"name": name, "titel": _titel(txt), "kurz": _kurzbeschreibung(txt),
                        "herkunft": herkunft, "datei": os.path.relpath(f, proj),
                        "standards": {k: fm[k] for k in ("modell", "effort", "ordner", "mcp", "rechte", "beschreibung") if k in fm},
                        "auftrag": os.path.basename(auf[-1]) if auf else "", "art": "subagent"})
    # Personas (nur Verweis, keine Startvorlage; _haertung.md und README.md ausgenommen)
    for f in sorted(g.glob(os.path.join(proj, "personas", "*.md"))):
        base = os.path.basename(f)
        if base in ("_haertung.md", "README.md"):
            continue
        txt = open(f, encoding="utf-8", errors="replace").read()
        out.append({"name": base[:-3], "titel": _titel(txt), "kurz": _erster_satz(txt),
                    "herkunft": "personas", "datei": os.path.relpath(f, proj), "art": "persona"})
    # Fremdvorlagen (nur Verweis; Lizenz in LIZENZEN.md)
    for herkunft, glob in (
            ("vorlagen/voltagent", os.path.join(proj, "subagenten", "vorlagen", "voltagent", "subagent_*.md")),
            ("vorlagen/fabric", os.path.join(proj, "subagenten", "vorlagen", "fabric", "*.md"))):
        for f in sorted(g.glob(glob)):
            txt = open(f, encoding="utf-8", errors="replace").read()
            name = os.path.basename(f)[:-3]
            if name.startswith("subagent_"):
                name = name[len("subagent_"):]
            out.append({"name": name, "titel": _titel(txt), "kurz": _erster_satz(txt),
                        "herkunft": herkunft, "datei": os.path.relpath(f, proj), "art": "vorlage"})
    return out


def vorlage_anlegen(a):
    name = a["name"]
    if not re.fullmatch(r"[a-z0-9_]+", name):
        return "Ungültiger Name (nur [a-z0-9_]): " + name, True
    proj = _proj()
    f = os.path.join(proj, "subagenten", "subagent_" + name + ".md")
    if os.path.exists(f) and not a.get("bestaetigen"):
        return "Vorlage existiert schon: " + f + " (bestaetigen=true zum Überschreiben)", True
    os.makedirs(os.path.dirname(f), exist_ok=True)
    txt = "# Subagent: " + name + "\n\n## Ziel\n" + a.get("ziel", "") + "\n"
    if a.get("regeln"):
        txt += "\n## Regeln\n" + a["regeln"] + "\n"
    if a.get("pruefung"):
        txt += "\n## Prüfung\n" + a["pruefung"] + "\n"
    if a.get("abgabe"):
        txt += "\n## Abgabe\n" + a["abgabe"] + "\n"
    open(f, "w", encoding="utf-8").write(txt)
    return "✓ Angelegt: " + f, False


def _pi_finden():
    """pi-Programm suchen: gesetzter Pfad, PATH, dann die üblichen Installationsorte."""
    import shutil
    home = os.path.expanduser("~")
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    kandidaten = [os.environ.get("CLAU_PI_BIN") or "",
                  os.path.join(os.environ.get("CLAU_PI_HOME") or "", "install", "pi", "pi") if os.environ.get("CLAU_PI_HOME") else "",
                  os.path.join(data, "clau", "pi", "install", "pi", "pi"),
                  os.path.join(home, ".local", "bin", "pi"), "/usr/local/bin/pi"]
    for k in kandidaten:
        if k and os.path.isfile(k) and os.access(k, os.X_OK):
            return k
    return shutil.which("pi")


def _pi_starten(preset, p, a):
    """pi-Preset über denselben Weg wie pi_sub: schlanker pi-Prozess, synchron mit Bericht.
    Vereinheitlicht: der Hauptagent nutzt immer spawn.starten, der Harness im Preset entscheidet."""
    import atomic_setup
    bin_pi = _pi_finden()
    if not bin_pi:
        return ("pi nicht gefunden. Gesucht: $CLAU_PI_BIN, PATH, $CLAU_PI_HOME/install/pi/pi, "
                "~/.local/share/clau/pi/install/pi/pi, ~/.local/bin/pi. Installieren: clau --pi-install"), True
    if not os.environ.get("PI_CODING_AGENT_DIR"):
        os.environ["PI_CODING_AGENT_DIR"] = os.path.join(
            os.environ.get("CLAU_PI_HOME") or os.path.join(
                os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"),
                "clau", "pi"), "agent")
    # pi-Konfiguration nachziehen (Anbieter-Modelle kommen erst mit sync in models.json)
    try:
        atomic_setup.AGENT_DIR = os.environ["PI_CODING_AGENT_DIR"]
        atomic_setup.sync()
    except Exception:
        pass
    marg = atomic_setup.model_arg(p["modell"])
    if not marg:
        return ("Modell %s ist für pi nicht auflösbar (nicht in der pi-Konfiguration). Anbieter/Modell im clau-Menü prüfen "
                "(Endpunkte k) oder das Preset auf ein anderes Modell stellen." % p["modell"]), True
    tools = "read,bash,grep,find,ls" if (a.get("nur_lesen") or p.get("nur_lesen")) else "read,bash,edit,write,grep,find,ls"
    sys_add = ("Du bist ein Unteragent und erledigst genau den übergebenen Auftrag im Arbeitsordner. Keine Rückfragen: "
               "bei Unklarheit die vernünftigste Annahme treffen. Ändere nur Dateien, die zum Auftrag gehören. "
               "Beende mit einem knappen Bericht: was getan, geänderte Dateien, offene Punkte.")
    rolle = p.get("prompt")
    if rolle:
        sys_add += "\n\n## Deine Rolle\n" + rolle
    cmd = [bin_pi, "-p", "--no-session", "-ne", "-ns", "-np", "--model", marg,
           "--tools", tools, "--append-system-prompt", sys_add, "--", a.get("auftrag") or ""]
    # Status-Datei fürs Panel (gleiches Format wie pi_sub_mcp)
    import time as _time
    log_dir = os.environ.get("CLAU_PI_SUB_LOG_DIR") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "clau", "pi-sub")
    jid = "s%d-%d" % (os.getpid(), int(_time.time()))
    stand = {"id": jid, "status": "läuft", "modell": "%s (%s)" % (preset, p["modell"]),
             "auftrag": (a.get("auftrag") or "")[:120], "t0": _time.time(), "t1": None,
             "cwd": a.get("ordner") or _proj(), "pid": os.getpid(), "log": ""}
    def _stand(st):
        stand["status"] = st
        if st in ("fertig", "fehler", "timeout"):
            stand["t1"] = _time.time()
        try:
            os.makedirs(log_dir, exist_ok=True)
            tmp = os.path.join(log_dir, jid + ".json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(stand, f, ensure_ascii=False)
            os.replace(tmp, os.path.join(log_dir, jid + ".json"))
        except OSError:
            pass
    _stand("läuft")
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=int(os.environ.get("CLAU_PI_SUB_TIMEOUT", "1800") or 1800),
                           env=dict(os.environ, PI_OFFLINE="1", PI_TELEMETRY="0"),
                           cwd=a.get("ordner") or _proj())
    except subprocess.TimeoutExpired:
        _stand("timeout")
        return "pi-Auftrag: Timeout", True
    except OSError as e:
        _stand("fehler")
        return "pi konnte nicht gestartet werden (%s): %s" % (bin_pi, e), True
    out = (r.stdout or "").strip()
    pruef_rc = 0
    if p.get("pruefung") and r.returncode == 0:
        # Harte Prüfung durch die Harness: der Befehl läuft nach dem Auftrag, nicht auf Zuruf des Modells
        try:
            pr = subprocess.run(["bash", "-c", p["pruefung"]], capture_output=True, text=True, timeout=600,
                                cwd=a.get("ordner") or _proj())
            pruef_rc = pr.returncode
            out += "\n\n[Prüfung %s: %s]\n%s" % ("grün" if pruef_rc == 0 else "ROT (Exit %d)" % pruef_rc, p["pruefung"],
                                                  ((pr.stdout or "") + (pr.stderr or "")).strip()[-1500:])
        except (subprocess.TimeoutExpired, OSError) as e:
            pruef_rc = 1
            out += "\n\n[Prüfung ROT: %s: %s]" % (p["pruefung"], e)
    _stand("fertig" if r.returncode == 0 and pruef_rc == 0 else "fehler")
    if r.returncode:
        out += ("\n[stderr]\n" + (r.stderr or "")[-2000:]) if r.stderr else ""
    return ("preset %s (pi, %s):\n%s" % (preset, p["modell"], out or "(keine Ausgabe)")), r.returncode != 0 or pruef_rc != 0


def run(name, a):
    if name == "starten":
        if PRESETS:
            n = a.get("preset") or next(iter(PRESETS))
            if n not in PRESETS:
                return "unbekanntes Preset %r, erlaubt: %s" % (n, ", ".join(PRESETS)), True
            p = PRESETS[n]
            if p.get("harness") == "pi":
                return _pi_starten(n, p, a)
            # Preset-Vorgabe: Modell/Effort immer aus dem Preset, ausdrücklich gesetzte Werte fliegen raus
            a = dict(a, modell=p["modell"], effort=p.get("effort") or "")
            rolle = p.get("prompt")      # Rollen-Prompt des Presets gehört immer dazu
            if a.get("auftrag"):
                teile = []
                if rolle:
                    teile.append("## Deine Rolle\n%s" % rolle)
                teile.append("## Auftrag\n%s" % a["auftrag"])
                if p.get("nur_lesen") or a.get("nur_lesen"):
                    a["nur_lesen_hart"] = True
                    teile.append("## Rechte\nNur lesen: Du darfst keine Dateien anlegen, ändern oder löschen.")
                if p.get("pruefung"):
                    teile.append("## Abgabe-Regel\nFühre vor der Abgabe aus: `%s`. Melde nur dann „fertig“, wenn der Befehl "
                                 "mit Exit-Code 0 endet; sonst behebe den Fehler oder melde ihn mit der Ausgabe." % p["pruefung"])
                a["auftrag"] = "\n\n".join(teile)
        cmd = ["--spawn"]
        if a.get("agent"):
            cmd += ["--agent", a["agent"]]
        if a.get("name"):
            cmd += ["--name", a["name"]]
        if a.get("auftrag"):
            cmd += ["-p", a["auftrag"]]
        if a.get("modell"):
            cmd += ["-m", a["modell"]]
        if a.get("effort"):
            cmd += ["--effort", a["effort"]]
        if a.get("ordner"):
            cmd += ["-f", a["ordner"]]
        if a.get("nur_lesen_hart"):
            cmd += ["--tools", NUR_LESEN_TOOLS]      # echte Sperre: nur lesende Built-in-Werkzeuge
        return _clau(*cmd, cwd=a.get("ordner") or None)
    if name == "liste":
        return _clau("--spawn-list")
    if name == "status":
        txt, bad = _clau("--spawn-list")
        w = a["sitzung"]
        hit = [l for l in txt.splitlines() if w in l or ("clau-" + w) in l]
        return ("\n".join(hit) or "keine Sitzung '" + w + "'"), bad or not hit
    if name == "stopp":
        return _clau("--spawn-stop", a["sitzung"])
    if name == "agenten_liste":
        liste = agenten_liste()
        if not a.get("voll"):
            liste = [{"name": x["name"], "art": x.get("art", ""), "herkunft": x.get("herkunft", ""),
                      "kurz": (x.get("kurz") or "")[:100]} for x in liste]
        return json.dumps(liste, ensure_ascii=False, indent=1), False
    if name == "vorlage_anlegen":
        return vorlage_anlegen(a)
    return "unbekannt: " + name, True


def reply(i, res=None, err=None):
    m = {"jsonrpc": "2.0", "id": i}
    m["error" if err else "result"] = err or res
    sys.stdout.write(json.dumps(m, ensure_ascii=False) + "\n")
    sys.stdout.flush()


for line in sys.stdin:
    try:
        r = json.loads(line)
    except ValueError:
        continue
    m, i = r.get("method"), r.get("id")
    if m == "initialize":
        reply(i, {"protocolVersion": r["params"].get("protocolVersion", "2024-11-05"),
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "clau-spawn", "version": "1.0"}})
    elif m == "tools/list":
        reply(i, {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": req}}
                            for n, d, p, req in TOOLS]})
    elif m == "tools/call":
        try:
            txt, bad = run(r["params"]["name"], r["params"].get("arguments") or {})
        except Exception as e:
            txt, bad = "Fehler: %r" % e, True
        reply(i, {"content": [{"type": "text", "text": txt}], "isError": bad})
    elif m == "ping":
        reply(i, {})   # nanobot prüft so, ob der Server lebt – ein Fehler hier ließ jeden Werkzeugaufruf scheitern
    elif m == "resources/list":
        reply(i, {"resources": []})
    elif m == "resources/templates/list":
        reply(i, {"resourceTemplates": []})
    elif m == "prompts/list":
        reply(i, {"prompts": []})
    elif i is not None:
        reply(i, err={"code": -32601, "message": "unbekannt"})
