#!/usr/bin/env python3
"""Sandbox für clau --spawn --sandbox: der Subagent läuft in einer systemd-Transient-Unit (systemd-run).

Was gilt in der Sandbox
  - Dateisystem: alles nur lesbar; beschreibbar sind nur der Arbeitsordner (-f) und das eigene HOME der Sitzung
    (~/.cache/clau/sandbox/<id8>/home). /root, /home, ~/.ssh, ~/.claude und die ccclau-Konfiguration sind nicht zu sehen
    (leere tmpfs-Fläche). Sichtbar bleiben nur der ccclau-Code (nur lesen) und die claude-Installation (nur lesen).
  - Rechte: ohne Capabilities, no-new-privileges, Systemaufruf-Filter, kein Zugriff auf fremde Prozesse (/proc),
    Kernel-Schalter, Hardware (PrivateDevices); auf Wunsch eigener Benutzer (CLAU_SANDBOX_USER / --sandbox-user).
  - Netz: nur loopback, die Adresse der QuiteQue-Middleware und eine Allowlist (z. B. CDN); alles andere gesperrt.
    Grenze: systemd filtert nach Adresse, nicht nach Port – auf loopback sind alle lokalen Dienste erreichbar.
  - Grenzen: Arbeitsspeicher, CPU, Laufzeit, Prozesse, und --max-turns (Wächter zählt die Anfragen im Protokoll).
Es gibt keinen stillen Rückfall: geht systemd-run nicht, bricht der Start mit Fehlermeldung ab.
(bwrap und firejail sind nicht installiert; Docker braucht ein Abbild und kann die Adress-Allowlist nicht – nicht eingebaut.)

Aufruf (von clau.sh):
  sandbox.py run --ordner DIR --id8 ID [--speicher 2G] [--cpu 100%] [--zeit 3600] [--max-turns N]
                 [--erlaubt host,host] [--benutzer NAME] -- BEFEHL ...
  sandbox.py plan  …(wie run)               gibt die Kommandozeile aus, startet nichts
  sandbox.py pruefen                        meldet, ob die Sandbox hier möglich ist (Ausgang 0/1)
"""
import glob
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau")
SANDBOXDIR = os.path.join(CACHE, "sandbox")
# Umgebungsvariablen, die in die Sandbox mitgehen (alles andere nicht); Geheimnisse nie
DURCH = re.compile(r"^(OWL_|CLAU_|QUITEQUE_|EFFORT_LEVEL$|TERM$|LANG$|LC_|COLORTERM$|TZ$)")
GEHEIM = re.compile(r"(KEY|TOKEN|SECRET|PASS|CREDENTIAL)", re.I)
BENUTZER = "clau-sbx"      # eigener unprivilegierter Benutzer (wird bei Bedarf angelegt)
STANDARD = {"speicher": "2G", "cpu": "100%", "zeit": 3600, "max_turns": 0}


class SandboxFehler(Exception):
    pass


def moeglich():
    """(ok, Grund). Braucht root und ein laufendes systemd (PID 1) mit systemd-run."""
    if not shutil.which("systemd-run"):
        return False, "systemd-run fehlt"
    try:
        if open("/proc/1/comm").read().strip() != "systemd":
            return False, "systemd läuft nicht als PID 1"
    except OSError:
        return False, "PID 1 nicht lesbar"
    if os.geteuid() != 0:
        return False, "systemd-run für die Sandbox braucht root (sudo clau …)"
    return True, ""


def _ips(host):
    """Alle Adressen eines Hostnamens (v4/v6), leer wenn nicht auflösbar."""
    if not host:
        return []
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(host, None)})
    except OSError:
        return []


def netz_erlaubt(erlaubt=(), basis_urls=()):
    """Adressliste für IPAddressAllow: loopback + Middleware + Allowlist (Host, IP oder CIDR)."""
    ziele = ["127.0.0.0/8", "::1"]
    for u in basis_urls:
        h = urlparse(u).hostname if "://" in (u or "") else u
        ziele += _ips(h) or ([h] if h and re.match(r"^[0-9a-fA-F:.]+(/\d+)?$", h) else [])
    for e in erlaubt:
        e = e.strip()
        if not e:
            continue
        ziele += [e] if re.match(r"^[0-9a-fA-F:.]+(/\d+)?$", e) else _ips(e)
    out = []
    for z in ziele:
        if z not in out and "<" not in z:
            out.append(z)
    return out


def lange_werte_ablegen(id8, env):
    """Werte mit Zeilenumbruch (z. B. der Auftrag) lassen sich nicht sauber als Umgebungsvariable übergeben:
    sie gehen als Datei im HOME der Sitzung hinein, die Variable heißt dann <NAME>_FILE."""
    home = os.path.join(SANDBOXDIR, id8, "home")
    ziel = os.path.join(home, ".clau-env")
    out = dict(env)
    for k, v in env.items():
        if DURCH.match(k) and not GEHEIM.search(k) and "\n" in v:
            os.makedirs(ziel, exist_ok=True)
            pf = os.path.join(ziel, k)
            with open(pf, "w", encoding="utf-8") as f:
                f.write(v)
            os.chmod(pf, 0o644)
            out.pop(k)
            out[k + "_FILE"] = pf
    return out


def _umgebung(env, home):
    out = {"HOME": home, "CLAU_SANDBOX": "1", "TMPDIR": "/tmp"}
    for k, v in env.items():
        if DURCH.match(k) and not GEHEIM.search(k) and k not in out and "\n" not in v:
            out[k] = v
    return out


def _claude_wurzel():
    """Ordner der claude-Installation (nur lesen eingebunden), falls sie unter /root oder /home liegt."""
    b = shutil.which("claude")
    if not b:
        return []
    p = os.path.realpath(b)
    out = []
    for pfad in (b, p):
        for a in ("/root/", "/home/"):
            if os.path.abspath(pfad).startswith(a):
                teile = os.path.abspath(pfad).split("/")
                out.append("/".join(teile[:4]) if len(teile) > 4 else os.path.dirname(pfad))
    return sorted({x for x in out if os.path.exists(x)})


def plan(ordner, id8, befehl, speicher=None, cpu=None, zeit=None, erlaubt=(), benutzer="", env=None, tty=None,
         basis_urls=(), claude_dir=None, clau_dir=None, einhaengen=None):
    """Kommandozeile (Liste) für systemd-run. Reine Funktion (außer Namensauflösung) – gut testbar."""
    env = dict(os.environ if env is None else env)
    ordner = os.path.realpath(ordner)
    home = os.path.join(SANDBOXDIR, id8, "home")
    speicher = speicher or STANDARD["speicher"]
    cpu = cpu or STANDARD["cpu"]
    zeit = int(zeit or STANDARD["zeit"])
    if tty is None:
        tty = sys.stdin.isatty()
    ro = [p for p in ([clau_dir or HIER] + (claude_dir if claude_dir is not None else _claude_wurzel())) if p]
    basis_urls = list(basis_urls) or [env.get("OWL_BASE_URL", "")]
    ips = netz_erlaubt(erlaubt, basis_urls)
    a = ["systemd-run", "--quiet", "--collect", "--wait", "--unit", "clau-sbx-" + re.sub(r"[^A-Za-z0-9]", "", id8)]
    a += ["--pty"] if tty else ["--pipe"]
    p = [
        "ProtectSystem=strict", "ProtectHome=tmpfs", "PrivateTmp=yes", "PrivateDevices=yes",
        "ProtectProc=invisible", "ProcSubset=pid", "ProtectKernelTunables=yes", "ProtectKernelModules=yes",
        "ProtectKernelLogs=yes", "ProtectControlGroups=yes", "ProtectClock=yes", "ProtectHostname=yes",
        "NoNewPrivileges=yes", "LockPersonality=yes", "RestrictSUIDSGID=yes", "RestrictRealtime=yes",
        "RestrictNamespaces=yes", "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
        "SystemCallFilter=@system-service", "SystemCallErrorNumber=EPERM",
        "TemporaryFileSystem=/etc/ssh:ro",
        "InaccessiblePaths=-/etc/shadow -/etc/gshadow -/etc/sudoers -/etc/sudoers.d -/boot -/var/backups",
        "BindPaths=%s:%s %s" % (einhaengen or mountpunkt(id8), ordner, home),
        "MemoryMax=" + speicher, "MemorySwapMax=0", "CPUQuota=" + cpu, "TasksMax=512",
        "RuntimeMaxSec=%d" % zeit,
        "IPAddressDeny=any", "IPAddressAllow=" + " ".join(ips),
        "WorkingDirectory=" + ordner,
    ]
    if ro:
        p.append("BindReadOnlyPaths=" + " ".join(ro))
    p.append("User=" + (benutzer or BENUTZER))
    p.append("CapabilityBoundingSet=")          # ohne Capabilities (kein CAP_DAC_OVERRIDE, kein CAP_SETUID …)
    for x in p:
        a += ["-p", x]
    for k, v in sorted(_umgebung(env, home).items()):
        a += ["-E", "%s=%s" % (k, v)]
    return a + ["--"] + list(befehl)


def mountpunkt(id8):
    return os.path.join(SANDBOXDIR, id8, "ordner")


def _ids(benutzer):
    import pwd
    try:
        u = pwd.getpwnam(benutzer)
    except KeyError:
        raise SandboxFehler("Benutzer %s gibt es nicht" % benutzer)
    return u.pw_uid, u.pw_gid


def benutzer_anlegen(benutzer):
    try:
        return _ids(benutzer)
    except SandboxFehler:
        pass
    r = subprocess.run(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin",
                        "--home-dir", "/nonexistent", benutzer], capture_output=True, text=True)
    if r.returncode != 0:
        raise SandboxFehler("Benutzer %s ließ sich nicht anlegen: %s" % (benutzer, r.stderr.strip()))
    return _ids(benutzer)


def einhaengen(ordner, id8, benutzer):
    """Ordner mit abgebildeter Besitzer-Kennung einhängen: der Sandbox-Benutzer sieht die Dateien des
    Ordnerbesitzers als seine eigenen (Schreiben landet beim echten Besitzer), ohne dass Rechte oder
    Besitzer im Ordner geändert werden. Dateien anderer Besitzer bleiben nur lesbar."""
    st = os.stat(ordner)
    uid, gid = benutzer_anlegen(benutzer)
    mp = mountpunkt(id8)
    os.makedirs(mp, exist_ok=True)
    r = subprocess.run(["mount", "--bind", "-o", "X-mount.idmap=u:%d:%d:1 g:%d:%d:1" % (st.st_uid, uid, st.st_gid, gid),
                        ordner, mp], capture_output=True, text=True)
    if r.returncode != 0:
        raise SandboxFehler("Ordner ließ sich nicht abgebildet einhängen (Kernel/Dateisystem ohne idmapped mounts?): %s" % r.stderr.strip())
    return mp, uid, gid


def _eingehaengt(mp):
    """os.path.ismount erkennt Bind-Mounts auf demselben Dateisystem nicht – darum mountinfo."""
    mp = os.path.realpath(mp)
    try:
        for z in open("/proc/self/mountinfo"):
            t = z.split()
            if len(t) > 4 and t[4].replace("\\040", " ") == mp:
                return True
    except OSError:
        pass
    return False


def aushaengen(id8):
    mp = mountpunkt(id8)
    if _eingehaengt(mp):
        if subprocess.run(["umount", mp], capture_output=True).returncode != 0:
            subprocess.run(["umount", "-l", mp], capture_output=True)
    try:
        os.rmdir(mp)
    except OSError:
        pass


def bereinigen():
    """Übrig gebliebene Einhängepunkte beendeter Sandbox-Läufe lösen (Unit läuft nicht mehr)."""
    for mp in glob.glob(os.path.join(SANDBOXDIR, "*", "ordner")):
        id8 = os.path.basename(os.path.dirname(mp))
        if _eingehaengt(mp):
            r = subprocess.run(["systemctl", "is-active", "--quiet", "clau-sbx-%s.service" % id8])
            if r.returncode != 0:
                aushaengen(id8)


def vorbereiten(ordner, id8, speicher, cpu, zeit, max_turns, erlaubt, benutzer):
    """Eigenes HOME anlegen (Vertrauensfrage für den Ordner vorab bestätigt), Ordner einhängen, Sitzung eintragen."""
    benutzer = benutzer or BENUTZER
    bereinigen()
    home = os.path.join(SANDBOXDIR, id8, "home")
    os.makedirs(os.path.join(home, ".claude"), exist_ok=True)
    os.makedirs(os.path.join(home, ".cache"), exist_ok=True)
    os.makedirs(os.path.join(home, ".config"), exist_ok=True)
    cj = os.path.join(home, ".claude.json")
    try:
        d = json.load(open(cj))
    except (OSError, ValueError):
        d = {}
    d.setdefault("projects", {}).setdefault(os.path.realpath(ordner), {})["hasTrustDialogAccepted"] = True
    d["hasCompletedOnboarding"] = True
    # Nur unkritische Voreinstellungen aus der echten Claude-Konfiguration übernehmen (kein Konto, keine Schlüssel):
    # Farbschema und die Freigabe des Platzhalter-Schlüssels, mit dem Claude Code am lokalen Proxy anmeldet.
    try:
        echt = json.load(open(os.path.expanduser("~/.claude.json")))
        for k in ("theme", "bypassPermissionsModeAccepted"):
            if k in echt:
                d.setdefault(k, echt[k])
        ok = [x for x in (echt.get("customApiKeyResponses") or {}).get("approved", []) if "dummy" in x]
        d["customApiKeyResponses"] = {"approved": ok, "rejected": []}
    except (OSError, ValueError, AttributeError):
        pass
    json.dump(d, open(cj, "w"), indent=1)
    # Der Bypass-Hinweis von Claude Code gilt hier nicht mehr: die Abschottung ist ja die Sandbox selbst
    sj = os.path.join(home, ".claude", "settings.json")
    try:
        st = json.load(open(sj))
    except (OSError, ValueError):
        st = {}
    st["skipDangerousModePermissionPrompt"] = True
    # Das eigene Sitzungsprotokoll (und die der Sandbox) ist für den Agenten tabu: ein Modell, das sein Protokoll liest, hängt in Schleifen.
    # Grenze: das sind Regeln von Claude Code für seine Werkzeuge (Read/Grep/Glob/Edit/Write und Bash-Aufrufe mit dem Pfad);
    # ein Umweg über eine Shell-Programmierung ist damit nicht ausgeschlossen – das Protokoll gehört ja demselben Benutzer.
    pr = os.path.join(home, ".claude", "projects")
    perm = st.setdefault("permissions", {})
    deny = [x for x in perm.get("deny", []) if isinstance(x, str)]
    for regel in ("Read(%s/**)" % pr, "Edit(%s/**)" % pr, "Write(%s/**)" % pr, "Read(//%s/**)" % pr.lstrip("/"),
                  "Bash(*.claude/projects*)", "Bash(*sandbox/*/home/.claude*)"):
        if regel not in deny:
            deny.append(regel)
    perm["deny"] = deny
    json.dump(st, open(sj, "w"), indent=1)
    mp, uid, gid = einhaengen(os.path.realpath(ordner), id8, benutzer)
    for r, ds, fs in os.walk(home):               # HOME gehört dem Sandbox-Benutzer
        os.chown(r, uid, gid)
        for n in ds + fs:
            os.chown(os.path.join(r, n), uid, gid, follow_symlinks=False)
    os.chmod(os.path.join(SANDBOXDIR, id8), 0o755)      # Zugang bis zum HOME (Benutzer braucht x auf den Eltern)
    os.chmod(SANDBOXDIR, 0o711)
    info = {"id8": id8, "home": home, "ordner": os.path.realpath(ordner), "backend": "systemd-run",
            "speicher": speicher, "cpu": cpu, "zeit_s": zeit, "max_turns": max_turns,
            "erlaubt": list(erlaubt), "benutzer": benutzer, "start": int(time.time())}
    with open(os.path.join(SANDBOXDIR, id8 + ".json"), "w") as f:
        json.dump(info, f, indent=1)
    return home


def _anfragen(home):
    """Anzahl verschiedener assistant-Nachrichten (message.id) in den Protokollen dieses HOME."""
    ids = set()
    for p in glob.glob(os.path.join(home, ".claude", "projects", "*", "*.jsonl")):
        try:
            for z in open(p, encoding="utf-8", errors="replace"):
                if '"assistant"' not in z:
                    continue
                try:
                    o = json.loads(z)
                except ValueError:
                    continue
                m = o.get("message")
                if o.get("type") == "assistant" and isinstance(m, dict) and m.get("id"):
                    ids.add(m["id"])
        except OSError:
            continue
    return len(ids)


def waechter(home, unit, max_turns, ende, takt=5):
    """Beendet die Unit, sobald max_turns Anfragen erreicht sind. Läuft als Thread, bis `ende` gesetzt wird."""
    def lauf():
        while not ende.wait(takt):
            if _anfragen(home) >= max_turns:
                with open(os.path.join(os.path.dirname(home), "ende.txt"), "w") as f:
                    f.write("max-turns erreicht (%d)\n" % max_turns)
                subprocess.run(["systemctl", "stop", unit + ".service"], capture_output=True, timeout=30)
                return
    t = threading.Thread(target=lauf, daemon=True)
    t.start()
    return t


def parse(argv):
    o = {"ordner": "", "id8": "", "erlaubt": [], "benutzer": os.environ.get("CLAU_SANDBOX_USER", ""),
         "speicher": os.environ.get("CLAU_SANDBOX_MEM", STANDARD["speicher"]),
         "cpu": os.environ.get("CLAU_SANDBOX_CPU", STANDARD["cpu"]),
         "zeit": int(os.environ.get("CLAU_SANDBOX_ZEIT", STANDARD["zeit"])),
         "max_turns": int(os.environ.get("CLAU_SANDBOX_MAX_TURNS", STANDARD["max_turns"])), "befehl": []}
    if os.environ.get("CLAU_SANDBOX_ERLAUBT"):
        o["erlaubt"] = os.environ["CLAU_SANDBOX_ERLAUBT"].split(",")
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            o["befehl"] = argv[i + 1:]
            break
        if a in ("--ordner", "--id8", "--speicher", "--cpu", "--zeit", "--max-turns", "--erlaubt", "--benutzer") and i + 1 < len(argv):
            i += 1
            k = a[2:].replace("-", "_")
            o[k] = ([x for x in argv[i].split(",") if x] if k == "erlaubt" else
                    int(argv[i]) if k in ("zeit", "max_turns") else argv[i])
        else:
            raise SandboxFehler("unbekannte Option: %s" % a)
        i += 1
    if not re.fullmatch(r"[0-9a-f]{8}", o["id8"] or ""):
        raise SandboxFehler("--id8 erwartet 8 Hexzeichen")
    if not os.path.isdir(o["ordner"] or ""):
        raise SandboxFehler("--ordner fehlt oder ist kein Ordner")
    if not o["befehl"]:
        raise SandboxFehler("kein Befehl nach --")
    if not re.fullmatch(r"\d+[KMGT]?", o["speicher"]) or not re.fullmatch(r"\d+%", o["cpu"]):
        raise SandboxFehler("--speicher z. B. 2G, --cpu z. B. 100%")
    if o["benutzer"] and not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", o["benutzer"]):
        raise SandboxFehler("ungültiger Benutzername")
    for e in o["erlaubt"]:
        if not re.fullmatch(r"[A-Za-z0-9._:/-]+", e):
            raise SandboxFehler("ungültiger Eintrag in --erlaubt: %r" % e)
    return o


def main(argv):
    if not argv or argv[0] not in ("run", "plan", "pruefen"):
        print(__doc__, file=sys.stderr)
        return 2
    if argv[0] == "pruefen":
        ok, grund = moeglich()
        print("Sandbox möglich (systemd-run)" if ok else "Sandbox nicht möglich: " + grund)
        return 0 if ok else 1
    try:
        o = parse(argv[1:])
        ok, grund = moeglich()
        if not ok and argv[0] == "run":
            raise SandboxFehler("Sandbox nicht möglich: %s – es wird NICHT ohne Sandbox gestartet" % grund)
        if argv[0] == "plan":
            print(" ".join(__import__("shlex").quote(x) for x in plan(
                o["ordner"], o["id8"], o["befehl"], o["speicher"], o["cpu"], o["zeit"], o["erlaubt"], o["benutzer"], tty=False)))
            return 0
        vorbereiten(o["ordner"], o["id8"], o["speicher"], o["cpu"], o["zeit"], o["max_turns"], o["erlaubt"], o["benutzer"])
    except SandboxFehler as e:
        print("--sandbox: %s" % e, file=sys.stderr)
        return 2
    cmd = plan(o["ordner"], o["id8"], o["befehl"], o["speicher"], o["cpu"], o["zeit"], o["erlaubt"], o["benutzer"],
               env=lange_werte_ablegen(o["id8"], dict(os.environ)))
    for sig in (signal.SIGHUP, signal.SIGTERM):     # tmux-Fenster zu / beendet: aufräumen, Unit mitnehmen
        signal.signal(sig, lambda *_: (_ for _ in ()).throw(SystemExit(143)))
    home = os.path.join(SANDBOXDIR, o["id8"], "home")
    ende = threading.Event()
    if o["max_turns"] > 0:
        waechter(home, "clau-sbx-" + o["id8"], o["max_turns"], ende)
    try:
        rc = subprocess.call(cmd)
    finally:
        ende.set()
        subprocess.run(["systemctl", "stop", "clau-sbx-%s.service" % o["id8"]], capture_output=True)
        aushaengen(o["id8"])
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
