#!/usr/bin/env python3
"""clau --overlord / --overlord-agent: Wegwerf-HOME, eigener tmux-Socket, Attrappe für ssh + clau.
Keine echten Rechner. Gegenstelle läuft lokal; der SSH-Pfad wird über ein Fake-ssh-Skript
(das den Remote-Befehl lokal ausführt) und einen clau-Shim geprüft."""
import json, os, shutil, subprocess, sys, tempfile, time, uuid

HIER = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HIER)
CLAU = os.path.join(ROOT, "clau.sh")
PY = os.path.join(ROOT, "plugins", "overlord", "overlord.py")
MCP = os.path.join(ROOT, "plugins", "overlord", "overlord_mcp.py")
fehler = []

def pruefe(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ((" – " + str(info)[:300]) if (info and not ok) else ""))
    if not ok:
        fehler.append(name)

def run(cmd, env, cwd=None, inp=None, timeout=60):
    return subprocess.run(cmd, env=env, cwd=cwd, input=inp, capture_output=True, text=True, timeout=timeout)

T = tempfile.mkdtemp(prefix="ov")
S = tempfile.mkdtemp(prefix="ovs", dir="/tmp")          # kurzer Pfad: Unix-Socket-Limit
home, bin_, proj = (os.path.join(T, x) for x in ("home", "bin", "proj"))
for d in (home, bin_, proj):
    os.makedirs(d)
cfg = os.path.join(T, "overlord.json")
logf = os.path.join(T, "overlord.log")
spawnlog = os.path.join(T, "spawn_args.txt")
env = dict(os.environ, HOME=home, TMUX_TMPDIR=S,
           OVERLORD_CONFIG=cfg, OVERLORD_LOG=logf, OVERLORD_SSH_DIR=os.path.join(home, ".ssh"),
           PATH=bin_ + os.pathsep + os.environ["PATH"])
env["XDG_CONFIG_HOME"] = os.path.join(home, ".config")   # Plugin-Zustand nie im echten Benutzerordner
env.pop("TMUX", None)

# clau-Shim: --overlord-agent → echtes clau.sh (Gegenstelle), --spawn → aufzeichnen + Session-ID
open(os.path.join(bin_, "clau"), "w").write(
    '#!/bin/bash\n'
    'if [ "$1" = "--overlord-agent" ]; then exec bash %s "$@"; fi\n'
    'if [ "$1" = "--spawn" ]; then echo "ARGS: $*" >> %s; echo "Session: %s"; exit 0; fi\n'
    'exec bash %s "$@"\n' % (CLAU, spawnlog, uuid.uuid4().hex, CLAU))
os.chmod(os.path.join(bin_, "clau"), 0o755)
# Fake ssh: führt das letzte Argument (den Remote-Befehl) lokal aus
open(os.path.join(bin_, "ssh"), "w").write('#!/bin/bash\nbash -c "${@: -1}"\n')
os.chmod(os.path.join(bin_, "ssh"), 0o755)

def ov(*a):   # python3 overlord.py ...
    return run([sys.executable, PY, *a], env)
def clau(*a): # bash clau.sh ...
    return run(["bash", CLAU, *a], env, cwd=proj)

try:
    # ── Baustein 1: Rechnerliste ─────────────────────────────────────────────
    r = ov("add", "arbeitsplatz", "user@example", "--beschreibung", "Workstation")
    pruefe("add erzeugt Eintrag + Schlüssel", r.returncode == 0 and "✓" in r.stdout
           and os.path.exists(os.path.join(home, ".ssh", "clau_overlord_arbeitsplatz")), r.stdout + r.stderr)
    pruefe("add zeigt öffentlichen Teil", "ssh-ed25519" in r.stdout, r.stdout)
    pruefe("add zeigt ssh-copy-id-Hinweis (Bestätigung)", "ssh-copy-id" in r.stdout, r.stdout)
    ov("add", "server", "root@example")
    r = ov("list")
    pruefe("list zeigt beide Rechner", "arbeitsplatz" in r.stdout and "server" in r.stdout and "Workstation" in r.stdout, r.stdout)
    r = ov("list", "--json")
    pruefe("list --json ist gültiges JSON", r.returncode == 0 and "arbeitsplatz" in json.loads(r.stdout), r.stdout)
    r = ov("authline", "arbeitsplatz")
    pruefe("authline enthält command=…--overlord-agent,restrict + Schlüssel",
           'command="' in r.stdout and "--overlord-agent" in r.stdout and "restrict" in r.stdout
           and "ssh-ed25519" in r.stdout, r.stdout)
    pruefe("authline ohne --clau weist auf den Zielpfad hin", "--clau" in r.stderr, r.stderr)
    r = ov("authline", "arbeitsplatz", "--clau", "/home/ziel/ccclau/clau.sh")
    pruefe("authline --clau setzt den Pfad des Zielrechners",
           'command="/home/ziel/ccclau/clau.sh --overlord-agent",restrict,pty ssh-ed25519' in r.stdout, r.stdout + r.stderr)
    r = ov("remove", "server")
    pruefe("remove entfernt Rechner", r.returncode == 0 and "server" not in ov("list").stdout, r.stdout)

    # ── Baustein 3: Gegenstelle (direkt, eigener tmux-Socket) ────────────────
    r = ov("agent", "status", "{}")
    d = json.loads(r.stdout)
    pruefe("agent status → ok + Felder", d.get("ok") and "clau" in d and "sessions" in d and "tmux" in d, r.stdout)
    # command= in authorized_keys: OpenSSH verwirft die Client-Argumente, der Befehl kommt nur in SSH_ORIGINAL_COMMAND
    forced = lambda orig: run([sys.executable, PY, "agent"], dict(env, SSH_ORIGINAL_COMMAND=orig))
    d = json.loads(forced("clau --overlord-agent status '{}'").stdout)
    pruefe("agent: Befehl aus SSH_ORIGINAL_COMMAND (command=-Zwang)", d.get("ok") and "sessions" in d, str(d))
    r = forced("clau --overlord-agent bosh '{}'")
    pruefe("agent: unerlaubter Befehl aus SSH_ORIGINAL_COMMAND abgelehnt", r.returncode != 0 and "nicht erlaubt" in r.stdout, r.stdout)
    r = forced("rm -rf /")
    pruefe("agent: fremder Befehl in SSH_ORIGINAL_COMMAND wird nicht ausgeführt", r.returncode != 0 and "Befehl fehlt" in r.stdout, r.stdout)
    r = ov("agent", "sessions", "{}")
    pruefe("agent sessions → ok", json.loads(r.stdout).get("ok") is True, r.stdout)
    pruefe("agent: unbekannter Befehl abgelehnt",
           ov("agent", "bosh", "{}").returncode != 0 and "nicht erlaubt" in ov("agent", "bosh", "{}").stdout)
    pruefe("agent: schlechtes JSON abgelehnt",
           "JSON" in ov("agent", "status", "kram").stdout and ov("agent", "status", "kram").returncode != 0)
    pruefe("agent lesen ohne sitzung → Fehler",
           json.loads(ov("agent", "lesen", "{}").stdout).get("ok") is False)
    pruefe("agent stop ohne sitzung → Fehler",
           json.loads(ov("agent", "stop", "{}").stdout).get("ok") is False)

    # ── Baustein 3: spawn delegiert an clau --spawn (Attrappe) ───────────────
    cl = env.copy(); cl["CLAU_BIN"] = os.path.join(bin_, "clau")
    r = run([sys.executable, PY, "agent", "spawn",
            json.dumps({"auftrag": "Test", "ordner": proj, "name": "demo"})], cl)
    d = json.loads(r.stdout)
    spawned = open(spawnlog).read() if os.path.exists(spawnlog) else ""
    pruefe("agent spawn → ok + Session-ID", d.get("ok") and "session" in d, r.stdout)
    pruefe("agent spawn baut clau --spawn korrekt", "--spawn" in spawned and "--name demo" in spawned
           and proj in spawned and "Test" in spawned, spawned)

    # ── SSH-Pfad über Fake-ssh + clau-Shim ────────────────────────────────────
    r = clau("--overlord", "test", "arbeitsplatz")
    pruefe("clau --overlord test → erreichbar", r.returncode == 0 and "erreichbar" in r.stdout, r.stdout + r.stderr)
    r = clau("--overlord", "status-all")
    pruefe("clau --overlord status-all → Tabelle mit Rechner", "arbeitsplatz" in r.stdout and "erreichbar" in r.stdout, r.stdout)
    r = clau("--overlord", "run", "arbeitsplatz", "sessions", "{}")
    pruefe("clau --overlord run sessions → JSON ok", r.returncode == 0 and json.loads(r.stdout).get("ok") is True, r.stdout)
    r = clau("--overlord", "run", "arbeitsplatz", "panel", "{}")
    try:
        pj = json.loads(r.stdout)
    except ValueError:
        pj = {}
    pruefe("Gegenstelle panel: Sitzungen, Läufe ohne tmux, System",
           pj.get("ok") and isinstance(pj.get("sitzungen"), list) and isinstance(pj.get("ohne_tmux"), list)
           and "ram_gesamt_mb" in (pj.get("system") or {}), r.stdout + r.stderr)
    r = clau("--overlord", "panel")
    pruefe("clau --overlord panel zeigt Rechnerblock", "── arbeitsplatz" in r.stdout and "GB" in r.stdout, r.stdout + r.stderr)
    r = clau("--overlord", "run", "arbeitsplatz", "bosh", "{}")
    pruefe("clau --overlord run: fremder Befehl abgelehnt", r.returncode != 0 and "nicht erlaubt" in r.stdout, r.stdout)
    pruefe("Protokolldatei wird geschrieben", os.path.exists(logf) and "arbeitsplatz" in open(logf).read(),
           open(logf).read() if os.path.exists(logf) else "fehlend")

    # ── Baustein 4: MCP-Server ────────────────────────────────────────────────
    def mcp(*methods_args):
        lines = "".join(json.dumps(m) + "\n" for m in methods_args)
        return run([sys.executable, MCP], env, inp=lines)
    r = mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    out = [json.loads(l) for l in r.stdout.splitlines() if l.strip()]
    tools = {t["name"] for t in out[1]["result"]["tools"]}
    pruefe("MCP initialize + tools/list", out[0].get("result", {}).get("serverInfo", {}).get("name") == "overlord", r.stdout)
    erwartet = {"rechner_liste", "rechner_status", "sitzungen", "starten", "senden", "lesen", "stoppen", "aktualisieren"}
    pruefe("MCP hat alle 8 Werkzeuge", erwartet <= tools, str(tools))
    pruefe("MCP hat die 4 Plugin-Werkzeuge", {"plugin_liste", "plugin_schalten", "plugin_aktualisieren", "plugin_installieren"} <= tools, str(tools))

    # ── Plugins der Gegenstelle (für KI-Agenten) ──────────────────────────────
    r = ov("agent", "plugins", "{}")
    d = json.loads(r.stdout)
    namen = {p["name"]: p for p in d.get("plugins", [])}
    pruefe("agent plugins: Liste mit name/an/ort + Katalog", d.get("ok") and "overlord" in namen and "an" in namen["overlord"]
           and "kicad" in d.get("katalog", []), r.stdout[:300])
    r = ov("agent", "plugin_schalten", json.dumps({"plugin": "brain", "an": True}))
    pruefe("agent plugin_schalten an", json.loads(r.stdout).get("ok") is True, r.stdout)
    d = json.loads(ov("agent", "plugins", "{}").stdout)
    pruefe("agent plugins: brain jetzt an", {p["name"]: p for p in d["plugins"]}["brain"]["an"] is True)
    ov("agent", "plugin_schalten", json.dumps({"plugin": "brain", "an": False}))
    d = json.loads(ov("agent", "plugins", "{}").stdout)
    pruefe("agent plugins: brain wieder aus", {p["name"]: p for p in d["plugins"]}["brain"]["an"] is False)
    r = ov("agent", "plugin_schalten", json.dumps({"plugin": "gibtsnicht", "an": True}))
    pruefe("agent plugin_schalten: unbekanntes Plugin abgelehnt", r.returncode != 0 and "nicht installiert" in r.stdout, r.stdout)
    r = ov("agent", "plugin_schalten", json.dumps({"plugin": "../x", "an": True}))
    pruefe("agent plugin_schalten: Pfad im Namen abgelehnt", r.returncode != 0 and "ungültig" in r.stdout, r.stdout)
    r = ov("agent", "plugin_schalten", json.dumps({"plugin": "brain", "an": "ja"}))
    pruefe("agent plugin_schalten: an muss boolesch sein", r.returncode != 0 and "boolesch" not in r.stdout and "true oder false" in r.stdout, r.stdout)
    r = ov("agent", "plugin_installieren", json.dumps({"plugin": "evil"}))
    pruefe("agent plugin_installieren: nur Katalog (keine freie Quelle)", r.returncode != 0 and "nicht im Katalog" in r.stdout, r.stdout)
    r = ov("agent", "plugin_installieren", json.dumps({"plugin": "https://example.org/x.git"}))
    pruefe("agent plugin_installieren: URL abgelehnt", r.returncode != 0 and "ungültig" in r.stdout, r.stdout)
    # ── Kaskade: Overlord über Overlord (hier läuft die „mittlere“ Instanz mit derselben Konfig) ──
    k = json.loads(run([sys.executable, "-c",
        "import sys,json;sys.path.insert(0,%r);import overlord;print(json.dumps(overlord.run_remote('arbeitsplatz/arbeitsplatz','status')))" % os.path.dirname(PY)], env).stdout)
    pruefe("Kaskade arbeitsplatz/arbeitsplatz: status kommt durch", k[0] is True and "revision" in k[1], str(k))
    k = json.loads(run([sys.executable, "-c",
        "import sys,json;sys.path.insert(0,%r);import overlord;print(json.dumps(overlord.run_remote('/'.join(['arbeitsplatz']*6),'status')))" % os.path.dirname(PY)], env).stdout)
    pruefe("Kaskade: zu tief wird abgelehnt", k[0] is False and "zu tief" in json.dumps(k[1]), str(k))
    k = json.loads(run([sys.executable, "-c",
        "import sys,json;sys.path.insert(0,%r);import overlord;print(json.dumps(overlord.run_remote('arbeitsplatz/gibtsnicht','status')))" % os.path.dirname(PY)], env).stdout)
    pruefe("Kaskade: unbekannter Rechner in der Mitte → Fehler", k[0] is False and "unbekannt" in json.dumps(k[1]), str(k))
    r = ov("agent", "weiter", json.dumps({"rechner": "server;rm", "befehl": "status"}))
    pruefe("weiter: ungültiger Rechnername abgelehnt", r.returncode != 0 and "ungültig" in r.stdout, r.stdout)
    r = ov("agent", "weiter", json.dumps({"rechner": "server", "befehl": "weiter"}))
    pruefe("weiter: kein Befehl 'weiter' verschachtelbar", r.returncode != 0 and "nicht erlaubt" in r.stdout, r.stdout)
    d = json.loads(ov("agent", "rechner", "{}").stdout)
    pruefe("rechner: nur Name + Beschreibung, keine SSH-Ziele", d.get("ok") and "user@example" not in json.dumps(d) and any(x["name"] == "arbeitsplatz" for x in d["rechner"]), str(d))
    r = mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "rechner_status", "arguments": {"name": "arbeitsplatz/arbeitsplatz"}}})
    pruefe("MCP: Kaskade über name='arbeitsplatz/arbeitsplatz'", "revision" in r.stdout and '"isError": false' in r.stdout, r.stdout[:300])
    r = mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "plugin_liste", "arguments": {"name": "arbeitsplatz"}}})
    pruefe("MCP plugin_liste über (Fake-)SSH", "overlord" in r.stdout and "katalog" in r.stdout, r.stdout[:300])
    r = mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "rechner_liste", "arguments": {}}})
    pruefe("MCP rechner_liste liefert Konfig", "arbeitsplatz" in r.stdout, r.stdout)
    r = mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "rechner_status", "arguments": {}}})
    pruefe("MCP rechner_status (alle) parallel", "arbeitsplatz" in r.stdout and "ok" in r.stdout, r.stdout)
finally:
    sock = os.path.join(S, "tmux-%d" % os.getuid(), "default")
    subprocess.run(["tmux", "-S", sock, "kill-server"], capture_output=True)
    shutil.rmtree(T, ignore_errors=True); shutil.rmtree(S, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
