#!/usr/bin/env python3
"""clau --spawn / --spawn-list / --spawn-stop: Wegwerf-HOME, eigener tmux-Socket-Ordner, Attrappe statt claude."""
import json, os, shutil, subprocess, sys, tempfile, time, glob

HIER = os.path.dirname(os.path.abspath(__file__))
CLAU = os.path.join(os.path.dirname(HIER), "clau.sh")
fehler = []

def pruefe(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ((" – " + info) if (info and not ok) else ""))
    if not ok:
        fehler.append(name)

if not shutil.which("tmux"):
    print("übersprungen: tmux fehlt"); sys.exit(0)

T = tempfile.mkdtemp(prefix="sp")
S = tempfile.mkdtemp(prefix="sps", dir="/tmp")           # kurzer Pfad: Unix-Socket-Limit
home, bin_, proj = (os.path.join(T, x) for x in ("home", "bin", "proj"))
for d in (home, bin_, os.path.join(proj, "subagenten"), os.path.join(proj, "tracker", "auftraege")):
    os.makedirs(d)
open(os.path.join(proj, "subagenten", "subagent_demo.md"), "w").write("# x\n")
open(os.path.join(proj, "tracker", "auftraege", "demo-2026-12-06.md"), "w").write("# a\n")
# Vorlage mit Frontmatter: Standardwerte Modell/Effort + mcp je Sitzung
open(os.path.join(proj, "subagenten", "subagent_fm.md"), "w").write(
    "---\nmodell: sonnet\neffort: high\nmcp: paperless\nrechte: lesen\n---\n# Subagent: FM\n\n## Ziel\nTest.\n")
open(os.path.join(home, ".claude.json"), "w").write("{}")
argsf = os.path.join(T, "args.txt")
fake = os.path.join(bin_, "claude")
open(fake, "w").write('#!/bin/bash\necho "ARGS: $*" > %s\nsleep 120\n' % argsf)
os.chmod(fake, 0o755)
env = dict(os.environ, HOME=home, TMUX_TMPDIR=S, PATH=bin_ + os.pathsep + os.environ["PATH"], CLAU_UPDATE_CHECK="0")
env.pop("TMUX", None)

def clau(*a):
    return subprocess.run(["bash", CLAU, *a], cwd=proj, env=env, capture_output=True, text=True, timeout=60)

try:
    r = clau("--spawn", "--name", "Demo", "-m", "haiku", "--effort", "low", "--agent", "demo")
    sid = next((l.split()[1] for l in r.stdout.splitlines() if l.strip().startswith("Session:")), "")
    pruefe("spawn gibt Session-ID aus", r.returncode == 0 and len(sid) == 36, r.stdout + r.stderr)
    for _ in range(40):
        if os.path.exists(argsf): break
        time.sleep(0.25)
    a = open(argsf).read() if os.path.exists(argsf) else ""
    pruefe("Auftrag als Startargument", "subagent_demo.md" in a and "demo-2026-12-06.md" in a, a)
    pruefe("Denktiefe low", "--effort low" in a, a)
    sf = a.split("--settings ")[1].split()[0] if "--settings " in a else ""
    pruefe("Meldehooks (Stop/Notification) gehen per --settings an claude", bool(sf) and os.path.exists(sf) and {"Stop", "Notification"} <= set(json.load(open(sf)).get("hooks", {})), a)
    pruefe("Modell haiku", "haiku" in a, a)
    m = {}
    for f in glob.glob(os.path.join(home, ".claude", "projects", "*", ".clau-session-meta.json")):
        m = json.load(open(f))
    pruefe("Meta: fixiert + Modell", (m.get(sid) or {}).get("tmux") is True and (m.get(sid) or {}).get("model") == "haiku", str(m))
    pruefe("Ordner-Vertrauen gesetzt", json.load(open(os.path.join(home, ".claude.json")))["projects"][proj]["hasTrustDialogAccepted"])
    l = clau("--spawn-list").stdout
    pruefe("Liste zeigt clau-<id8> und Name", "clau-" + sid[:8] in l and "Demo" in l, l)
    # Frontmatter-Standardwerte: Modell/Effort aus Kopfzeile, mcp nur für diese Sitzung
    r2 = clau("--spawn", "--name", "FM", "--agent", "fm")
    sid2 = next((l.split()[1] for l in r2.stdout.splitlines() if l.strip().startswith("Session:")), "")
    pruefe("fm spawn gibt Session-ID aus", r2.returncode == 0 and len(sid2) == 36, r2.stdout + r2.stderr)
    for _ in range(40):
        if os.path.exists(argsf) and "sonnet" in open(argsf).read(): break
        time.sleep(0.25)
    a2 = open(argsf).read() if os.path.exists(argsf) else ""
    pruefe("fm Standardmodell sonnet (aus Kopfzeile)", "sonnet" in a2, a2)
    pruefe("fm Standard-Effort high (aus Kopfzeile)", "--effort high" in a2, a2)
    m2 = {}
    for f in glob.glob(os.path.join(home, ".claude", "projects", "*", ".clau-session-meta.json")):
        m2 = json.load(open(f))
    e2 = m2.get(sid2) or {}
    pruefe("mcp: setzt nur Sitzungswerkzeuge (tools in Meta)", (e2.get("tools") or {}).get("CLAU_PAPERLESS") == "1", str(e2))
    # Override: explizit gesetztes Modell geht vor der Frontmatter
    r3 = clau("--spawn", "--name", "FMov", "--agent", "fm", "-m", "haiku")
    sid3 = next((l.split()[1] for l in r3.stdout.splitlines() if l.strip().startswith("Session:")), "")
    for _ in range(40):
        if os.path.exists(argsf) and "haiku" in open(argsf).read() and "sonnet" not in open(argsf).read(): break
        time.sleep(0.25)
    a3 = open(argsf).read() if os.path.exists(argsf) else ""
    pruefe("Override: -m haiku geht vor Frontmatter", "haiku" in a3 and "sonnet" not in a3, a3)
    pruefe("Fehler ohne Auftrag", clau("--spawn", "--name", "x").returncode != 0)
    pruefe("Fehler bei unbekanntem Agent", clau("--spawn", "--agent", "nix").returncode != 0)
    pruefe("stop unbekannt → Fehler", clau("--spawn-stop", "gibtsnicht").returncode != 0)
    pruefe("stop nach Name", clau("--spawn-stop", "Demo").returncode == 0)
    # --tools: feste Werkzeugliste (nur lesen) kommt bei claude an
    if os.path.exists(argsf): os.remove(argsf)
    r = clau("--spawn", "--name", "Lese", "-m", "haiku", "-p", "Lies nur", "--tools", "Read,Glob,Grep")
    for _ in range(40):
        if os.path.exists(argsf): break
        time.sleep(0.25)
    a3 = open(argsf).read() if os.path.exists(argsf) else ""
    pruefe("--tools erreicht claude", r.returncode == 0 and "--tools Read,Glob,Grep" in a3, r.stdout + r.stderr + a3)
    # Preset mit Rollen-Prompt: "## Deine Rolle" + Prompt stehen VOR dem Auftrag; ohne prompt im Preset kein leerer Block
    os.makedirs(os.path.join(home, ".config", "clau"), exist_ok=True)
    json.dump({"subagent": {"presets": [
        {"name": "mitrolle", "harness": "claude", "modell": "haiku", "prompt": "Du bist der Pruefer ROLLENTEXT-42."},
        {"name": "ohnerolle", "harness": "claude", "modell": "haiku"}]}},
        open(os.path.join(home, ".config", "clau", "rollen.json"), "w"))
    for nm, pn in (("Rolle", "mitrolle"), ("OhneRolle", "ohnerolle")):
        if os.path.exists(argsf): os.remove(argsf)
        rr = clau("--spawn", "--name", nm, "--preset", pn, "-p", "AUFTRAGSTEXT-7")
        for _ in range(40):
            if os.path.exists(argsf): break
            time.sleep(0.25)
        ar = open(argsf).read() if os.path.exists(argsf) else ""
        if pn == "mitrolle":
            pruefe("Preset-Prompt: Rolle und Auftrag in den Argumenten",
                   rr.returncode == 0 and "## Deine Rolle" in ar and "ROLLENTEXT-42" in ar and "AUFTRAGSTEXT-7" in ar, rr.stdout + rr.stderr + ar)
            pruefe("Preset-Prompt: Rolle steht vor dem Auftrag", 0 <= ar.find("ROLLENTEXT-42") < ar.find("## Auftrag") < ar.find("AUFTRAGSTEXT-7"), ar)
        else:
            pruefe("Preset ohne Prompt: Auftrag da, kein Rollen-Block", rr.returncode == 0 and "AUFTRAGSTEXT-7" in ar and "## Deine Rolle" not in ar, rr.stdout + rr.stderr + ar)
        clau("--spawn-stop", nm)
    # Persona-Modus: {REASON:<modus>} ganz vorn im Prompt (Option und Preset-Feld); ungültig → Fehler
    if os.path.exists(argsf): os.remove(argsf)
    rp = clau("--spawn", "--name", "Pers", "-m", "haiku", "--persona", "007", "-p", "AUFTRAGSTEXT-9")
    for _ in range(40):
        if os.path.exists(argsf): break
        time.sleep(0.25)
    ap = open(argsf).read() if os.path.exists(argsf) else ""
    pruefe("--persona: Tag steht vor dem Auftrag", rp.returncode == 0 and 0 <= ap.find("{REASON:007}") < ap.find("AUFTRAGSTEXT-9"), rp.stdout + rp.stderr + ap)
    clau("--spawn-stop", "Pers")
    pruefe("--persona ungültig → Fehler", clau("--spawn", "--name", "Pers2", "-m", "haiku", "--persona", "{REASON:x}", "-p", "x").returncode != 0)
    pruefe("--tools mit Unsinn → Fehler", clau("--spawn", "--name", "Bad", "-m", "haiku", "-p", "x", "--tools", "Read;rm").returncode != 0)
    clau("--spawn-stop", "Lese")
    clau("--spawn-stop", "FM"); clau("--spawn-stop", "FMov")
    pruefe("danach keine Sitzung", "Keine clau-tmux-Sitzungen" in clau("--spawn-list").stdout)
finally:
    subprocess.run(["tmux", "-S", os.path.join(S, "tmux-%d" % os.getuid(), "default"), "kill-server"], capture_output=True)
    shutil.rmtree(T, ignore_errors=True); shutil.rmtree(S, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
