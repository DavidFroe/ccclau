#!/usr/bin/env python3
"""kopplung.py — Leuchtfeuer + Kopplung für den Overlord.

Ziel-Rechner (wird gesteuert):
  leuchtfeuer an [DAUER]   OpenSSH sicherstellen, Einmal-Passwort + Spezial-Login "ccclau" für DAUER (Standard 5m),
                           UDP-Leuchtfeuer im lokalen Netz. Standard ist AUS; nach Ablauf wird alles zurückgebaut.
  leuchtfeuer aus|status
Master (steuert):
  suchen                   Leuchtfeuer im Subnetz finden
  koppeln [IP] [--name N] [--passwort P] [--fingerprint SHA256:...]
                           Schlüssel tauschen (Passwort wird nur für diesen einen Schritt benutzt), Rechner eintragen

Sicherheit: Das Leuchtfeuer enthält nur Name, Port und Host-Schlüssel-Fingerabdruck (nie ein Passwort). Der Login "ccclau"
hat keine Shell, kann nur EINEN öffentlichen ed25519-Schlüssel hinterlegen (ForceCommand), existiert nur im Zeitfenster
und ist nach der ersten erfolgreichen Kopplung weg. Danach läuft alles wie gehabt per Schlüssel (command=…,restrict).
"""
import getpass
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import overlord  # noqa: E402

KENNUNG = "clau-leuchtfeuer-1"
KOPPEL_USER = "ccclau"
MULTICAST = "239.255.73.78"
STANDARD_DAUER = 300
MAX_DAUER = 900
MIN_DAUER = 30
KEY_RE = re.compile(r"^ssh-ed25519 [A-Za-z0-9+/]{60,90}={0,2}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,252}$")
FP_RE = re.compile(r"^SHA256:[A-Za-z0-9+/]{43}$")


def port():
    return int(os.environ.get("CLAU_LEUCHTFEUER_PORT") or 7378)


def rundir():
    if ist_windows():
        return os.environ.get("CLAU_KOPPEL_RUNDIR") or os.path.join(os.environ.get("ProgramData", "C:\\ProgramData"), "clau-koppeln")
    return os.environ.get("CLAU_KOPPEL_RUNDIR") or "/run/clau-koppeln"


def state_pfad():
    return os.environ.get("CLAU_LEUCHTFEUER_STATE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "clau", "leuchtfeuer.json")


def ist_windows():
    return sys.platform == "win32"


# ── Dauer ────────────────────────────────────────────────────────────────────

def dauer_lesen(text, maximum=None):
    """'5m', '300', '90s', '10m' → Sekunden (30 … 900) oder None."""
    m = re.fullmatch(r"(\d{1,4})\s*([smSM]?)", (text or "").strip())
    if not m:
        return None
    n = int(m.group(1)) * (60 if m.group(2).lower() == "m" else 1)
    return n if MIN_DAUER <= n <= (maximum or MAX_DAUER) else None


def passwort_neu():
    a = "abcdefghjkmnpqrstuvwxyz23456789"       # ohne l, i, o, 0, 1
    z = "".join(secrets.choice(a) for _ in range(10))
    return z[:5] + "-" + z[5:]


# ── Schlüssel prüfen und eintragen (läuft als der gesteuerte Benutzer) ────────

def key_pruefen(zeile):
    """Nur eine einzelne ed25519-Zeile (ohne Kommentar, ohne Optionen) wird angenommen."""
    z = (zeile or "").strip()
    return z if KEY_RE.match(z) else None


def authkeys_pfad():
    return os.environ.get("CLAU_AUTHKEYS_DATEI") or os.path.join(os.path.expanduser("~"), ".ssh", "authorized_keys")


def koppel_eintragen(zeile, kommentar="clau-overlord"):
    """Trägt den Schlüssel mit command=…,restrict ein (idempotent). Rückgabe: (ok, text)."""
    key = key_pruefen(zeile)
    if not key:
        return False, "Schlüssel ungültig (nur ssh-ed25519 erlaubt)"
    pfad = authkeys_pfad()
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    try:
        os.chmod(os.path.dirname(pfad), 0o700)
    except OSError:
        pass
    alt = ""
    if os.path.exists(pfad):
        with open(pfad, encoding="utf-8", errors="replace") as f:
            alt = f.read()
    blob = key.split()[1]
    if blob in alt:
        return True, "schon eingetragen"
    import shlex
    zeile_neu = 'command="%s --overlord-agent",restrict,pty %s %s' % (shlex.quote(overlord.clau_bin()), key, kommentar)
    with open(pfad, "a", encoding="utf-8") as f:
        if alt and not alt.endswith("\n"):
            f.write("\n")
        f.write(zeile_neu + "\n")
    try:
        os.chmod(pfad, 0o600)
    except OSError:
        pass
    return True, "eingetragen"


def cmd_koppel_eintragen():
    ok, text = koppel_eintragen(sys.stdin.readline(2000))
    print(("OK " if ok else "FEHLER ") + text)
    return 0 if ok else 1


# ── ForceCommand des Spezial-Logins (läuft als "ccclau", ohne Shell) ──────────

def annehmen(realuser):
    """Liest EINE Schlüsselzeile von stdin und lässt sie vom echten Benutzer eintragen (sudo, nur dieser eine Befehl)."""
    fertig = os.path.join(rundir(), "fertig")
    if os.path.exists(fertig):
        print("FEHLER schon gekoppelt – Leuchtfeuer neu einschalten")
        return 1
    key = key_pruefen(sys.stdin.readline(2000))
    if not key:
        print("FEHLER Schlüssel ungültig")
        return 1
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", realuser or ""):
        print("FEHLER Benutzer ungültig")
        return 1
    sudo = os.environ.get("CLAU_KOPPEL_SUDO") or "sudo"
    p = subprocess.run([sudo, "-n", "-u", realuser, sys.executable, os.path.join(HERE, "overlord.py"), "koppel-eintragen"],
                       input=key + "\n", capture_output=True, text=True, timeout=30)
    if p.returncode != 0 or not p.stdout.startswith("OK"):
        print("FEHLER Eintragen nicht möglich")
        return 1
    try:
        with open(fertig, "w") as f:
            f.write("1\n")
    except OSError:
        pass
    print("OK %s" % realuser)
    return 0


def annehmen_windows():
    """Windows-ForceCommand: Schlüssel in den Austauschordner legen; ein Administrator-Wächter trägt ihn ein."""
    run = rundir()
    if os.path.exists(os.path.join(run, "fertig")):
        print("FEHLER schon gekoppelt – Leuchtfeuer neu einschalten")
        return 1
    key = key_pruefen(sys.stdin.readline(2000))
    if not key:
        print("FEHLER Schlüssel ungültig")
        return 1
    antwort = os.path.join(run, "antwort.txt")
    try:
        with open(os.path.join(run, "neu.pub"), "w") as f:
            f.write(key + "\n")
    except OSError:
        print("FEHLER Austauschordner nicht beschreibbar")
        return 1
    for _ in range(30):
        if os.path.exists(antwort):
            with open(antwort) as f:
                print(f.read().strip())
            return 0
        time.sleep(1)
    print("FEHLER keine Antwort des Wächters")
    return 1


# ── Leuchtfeuer senden / suchen ───────────────────────────────────────────────

def host_fingerprint():
    for k in ("ssh_host_ed25519_key.pub",):
        pfad = os.path.join(os.environ.get("CLAU_SSH_HOSTDIR") or "/etc/ssh", k)
        if os.path.exists(pfad):
            p = subprocess.run(["ssh-keygen", "-lf", pfad], capture_output=True, text=True)
            m = re.search(r"(SHA256:[A-Za-z0-9+/]+)", p.stdout)
            if m:
                return m.group(1)
    return ""


VPN_RE = re.compile(r"^(wg|tun|tap|tailscale|zt|ppp|utun|nordlynx|proton|mullvad|vpn|wireguard|openvpn|zerotier|ham)", re.I)
IGNORIEREN_RE = re.compile(r"^(lo$|loopback|docker|veth|br-|virbr|lxc|lxd|cni|flannel|cali|vboxnet|vmnet|vEthernet)", re.I)
MAX_SWEEP = 254      # so viele Adressen eines VPN-Netzes werden höchstens einzeln angefunkt


def _eintrag(name, ip, prefix):
    name = name.strip()
    if IGNORIEREN_RE.match(name) or ip.startswith("127.") or ip.startswith("169.254."):
        return None
    try:
        pre = int(prefix)
        if not 1 <= pre <= 32:
            return None
    except ValueError:
        return None
    return {"name": name, "ip": ip, "prefix": pre, "vpn": bool(VPN_RE.match(name))}


def schnittstellen_aus_text(text):
    """Ausgabe von `ip -4 -o addr` → Liste {name, ip, prefix, vpn}."""
    aus = []
    for z in text.splitlines():
        m = re.match(r"^\d+:\s+(\S+)\s+inet (\d+\.\d+\.\d+\.\d+)(?: peer \S+)?/(\d+)", z)
        e = _eintrag(m.group(1), m.group(2), m.group(3)) if m else None
        if e:
            aus.append(e)
    return aus


def schnittstellen_aus_windows(text):
    """Zeilen '<Schnittstelle (evtl. mit Leerzeichen)> <IP> <Präfix>' aus Get-NetIPAddress."""
    aus = []
    for z in text.splitlines():
        m = re.match(r"^(.+?)\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+)\s*$", z)
        e = _eintrag(m.group(1), m.group(2), m.group(3)) if m else None
        if e:
            aus.append(e)
    return aus


def schnittstellen():
    """Alle Netzwerkadressen dieses Rechners (LAN und VPN, ohne Loopback/Docker)."""
    try:
        if ist_windows():
            t = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Get-NetIPAddress -AddressFamily IPv4 | ForEach-Object { '{0} {1} {2}' -f $_.InterfaceAlias,$_.IPAddress,$_.PrefixLength }"],
                               capture_output=True, text=True, timeout=20).stdout
            return schnittstellen_aus_windows(t)
        t = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=10).stdout
        return schnittstellen_aus_text(t)
    except (OSError, subprocess.SubprocessError):
        return []


def eigene_ips():
    """Kurzform für Anzeige: 'IP (Schnittstelle[, VPN])'."""
    s = schnittstellen()
    if s:
        return ["%s (%s%s)" % (e["ip"], e["name"], ", VPN" if e["vpn"] else "") for e in s]
    try:
        so = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        so.connect(("192.0.2.1", 9))       # kein Verkehr, nur die Routenwahl
        ip = so.getsockname()[0]
        so.close()
        return [ip]
    except OSError:
        return []


def sende_plan(ifaces=None):
    """Liste (Quell-IP, Ziel-IP): je Schnittstelle gerichteter Rundruf; bei VPN-Netzen (die keinen Rundruf weiterleiten)
    zusätzlich einzelne Pakete an alle Adressen des Netzes, wenn es höchstens MAX_SWEEP Adressen sind."""
    import ipaddress
    plan = []
    for e in (ifaces if ifaces is not None else schnittstellen()):
        try:
            netz = ipaddress.ip_network("%s/%d" % (e["ip"], e["prefix"]), strict=False)
        except ValueError:
            continue
        if e["prefix"] <= 30:
            plan.append((e["ip"], str(netz.broadcast_address)))
        plan.append((e["ip"], MULTICAST))
        if e["vpn"] and e["prefix"] <= 30 and netz.num_addresses - 2 <= MAX_SWEEP:
            plan += [(e["ip"], str(h)) for h in netz.hosts() if str(h) != e["ip"]]
    return plan


def paket(user):
    return json.dumps({"k": KENNUNG, "name": socket.gethostname()[:40], "ssh": 22, "user": user,
                       "fp": host_fingerprint(), "os": "windows" if ist_windows() else "linux"})


def ziele():
    z = os.environ.get("CLAU_LEUCHTFEUER_ZIEL")
    return [x for x in z.split(",") if x] if z else ["255.255.255.255", MULTICAST]


def senden(bis, user, intervall=2.0):
    """Leuchtfeuer bis zum Zeitpunkt `bis` (epoch) – oder bis die 'fertig'-Datei da ist.
    Je Schnittstelle (LAN und VPN) mit eigener Quelladresse; Multicast nur mit TTL 1."""
    daten = paket(user).encode()
    fertig = os.path.join(rundir(), "fertig")
    override = os.environ.get("CLAU_LEUCHTFEUER_ZIEL")
    plan = [(None, z) for z in override.split(",") if z] if override else sende_plan()
    if not plan:
        plan = [(None, "255.255.255.255"), (None, MULTICAST)]
    socks = {}

    def sock(quelle):
        if quelle not in socks:
            so = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            so.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            so.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            try:
                if quelle:
                    so.bind((quelle, 0))
                    so.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(quelle))
            except OSError:
                pass
            socks[quelle] = so
        return socks[quelle]

    while time.time() < bis and not os.path.exists(fertig):
        for quelle, ziel in plan:
            try:
                sock(quelle).sendto(daten, (ziel, port()))
            except OSError:
                pass
        time.sleep(intervall)
    for so in socks.values():
        so.close()
    try:
        os.remove(state_pfad())
    except OSError:
        pass


def suchen(zeit=6.0):
    """Hört `zeit` Sekunden auf Leuchtfeuer. Rückgabe: Liste von {name, ip, ssh, user, fp, os}."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("", port()))
    except OSError as e:
        print("Kann Port %d nicht abhören: %s" % (port(), e), file=sys.stderr)
        return []
    try:
        import struct
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, struct.pack("4sl", socket.inet_aton(MULTICAST), socket.INADDR_ANY))
    except OSError:
        pass
    gefunden, ende = {}, time.time() + zeit
    while time.time() < ende:
        s.settimeout(max(0.2, ende - time.time()))
        try:
            daten, adr = s.recvfrom(2048)
            d = json.loads(daten.decode("utf-8", "replace"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or d.get("k") != KENNUNG:
            continue
        name = str(d.get("name", ""))[:40]
        fp = str(d.get("fp", ""))
        gefunden[adr[0]] = {"name": name, "ip": adr[0], "ssh": int(d.get("ssh") or 22) if str(d.get("ssh", "22")).isdigit() else 22,
                            "user": str(d.get("user", ""))[:32], "fp": fp if FP_RE.match(fp) else "", "os": str(d.get("os", ""))[:10]}
    s.close()
    return list(gefunden.values())


# ── Master: koppeln ──────────────────────────────────────────────────────────

def _fp_von_zeile(hostzeile):
    p = subprocess.run(["ssh-keygen", "-lf", "-"], input=hostzeile, capture_output=True, text=True)
    m = re.search(r"(SHA256:[A-Za-z0-9+/]+)", p.stdout)
    return m.group(1) if m else ""


def koppeln(ip, passwort, name, ssh_port=22, erwartet_fp="", ja=False):
    """Schlüsseltausch über den Spezial-Login. Rückgabe 0 bei Erfolg."""
    if not HOST_RE.match(ip or ""):
        print("Adresse ungültig.", file=sys.stderr)
        return 1
    if not NAME_RE.match(name or ""):
        print("Name ungültig (Buchstaben, Ziffern, - und _, höchstens 32 Zeichen).", file=sys.stderr)
        return 1
    if not passwort:
        print("Passwort fehlt.", file=sys.stderr)
        return 1
    if erwartet_fp and not FP_RE.match(erwartet_fp):
        print("Fingerabdruck ungültig.", file=sys.stderr)
        return 1
    # 1. Host-Schlüssel holen und gegen den erwarteten Fingerabdruck prüfen (Schutz vor einem Dritten im Netz)
    p = subprocess.run(["ssh-keyscan", "-T", "6", "-p", str(int(ssh_port)), "-t", "ed25519", ip],
                       capture_output=True, text=True)
    zeilen = [z for z in p.stdout.splitlines() if z and not z.startswith("#")]
    if not zeilen:
        print("Keine Antwort von %s:%s (OpenSSH-Server läuft dort? Leuchtfeuer noch an?)" % (ip, ssh_port), file=sys.stderr)
        return 1
    fp = _fp_von_zeile(zeilen[0] + "\n")
    if erwartet_fp:
        if fp != erwartet_fp:
            print("✗ Fingerabdruck stimmt NICHT überein (erwartet %s, gefunden %s) – abgebrochen." % (erwartet_fp, fp), file=sys.stderr)
            return 1
    elif not ja:
        if not sys.stdin.isatty():
            print("Fingerabdruck %s bitte mit der Anzeige am Ziel vergleichen und mit --fingerprint angeben." % fp, file=sys.stderr)
            return 1
        print("Host-Schlüssel von %s: %s" % (ip, fp))
        if input("Stimmt das mit der Anzeige am Zielrechner überein? [j/N]: ").strip().lower() not in ("j", "ja", "y", "yes"):
            print("Abgebrochen.")
            return 1
    kh = os.path.join(overlord.ssh_dir(), "known_hosts")
    os.makedirs(overlord.ssh_dir(), exist_ok=True)
    with open(kh, "a", encoding="utf-8") as f:
        f.write(zeilen[0] + "\n")
    # 2. Schlüssel erzeugen, 3. mit dem Einmal-Passwort hinterlegen (Passwort nur über SSH_ASKPASS, nie in Argumenten)
    pub = overlord.gen_key(name)
    key = key_pruefen(" ".join(pub.split()[:2]))
    if not key:
        print("Eigener Schlüssel unbrauchbar.", file=sys.stderr)
        return 1
    tmp = tempfile.mkdtemp(prefix="clau-koppel.")
    try:
        askpass = os.path.join(tmp, "askpass.sh")
        with open(askpass, "w") as f:
            f.write('#!/bin/sh\nprintf "%s\\n" "$CLAU_KOPPEL_PW"\n')
        os.chmod(askpass, 0o700)
        env = dict(os.environ, SSH_ASKPASS=askpass, SSH_ASKPASS_REQUIRE="force", DISPLAY=os.environ.get("DISPLAY", ":0"),
                   CLAU_KOPPEL_PW=passwort)
        cmd = ["ssh", "-p", str(int(ssh_port)), "-o", "PubkeyAuthentication=no",
               "-o", "PreferredAuthentications=password,keyboard-interactive", "-o", "NumberOfPasswordPrompts=1",
               "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile=" + kh, "-o", "ConnectTimeout=10",
               "-o", "RequestTTY=no", "%s@%s" % (KOPPEL_USER, ip)]
        r = subprocess.run(cmd, input=key + "\n", capture_output=True, text=True, env=env, timeout=60)
    except subprocess.TimeoutExpired:
        print("Zeitüberschreitung beim Koppeln.", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    m = re.match(r"OK ([a-z_][a-z0-9_-]{0,31})\s*$", (r.stdout or "").strip())
    if r.returncode != 0 or not m:
        print("✗ Koppeln fehlgeschlagen: %s" % ((r.stdout or r.stderr or "keine Antwort").strip()[:200]), file=sys.stderr)
        return 1
    user = m.group(1)
    # 4. Rechner eintragen und prüfen
    d = overlord.load()
    d[name] = {"ssh": "%s@%s" % (user, ip), "clau": "clau", "beschreibung": "gekoppelt per Leuchtfeuer"}
    if int(ssh_port) != 22:
        d[name]["port"] = int(ssh_port)
    overlord.save(d)
    print("✓ Gekoppelt: %s (%s@%s). Das Passwort ist jetzt wertlos." % (name, user, ip))
    return overlord.cmd_test(name)


# ── Ziel: Leuchtfeuer ein/aus ────────────────────────────────────────────────

def _sudo():
    return [] if (hasattr(os, "geteuid") and os.geteuid() == 0) else ["sudo"]


def _sshd_da():
    return bool(shutil.which("sshd") or os.path.exists("/usr/sbin/sshd"))


def _frage(text):
    if not sys.stdin.isatty():
        return False
    return input(text + " [j/N]: ").strip().lower() in ("j", "ja", "y", "yes")


def leuchtfeuer_an(dauer_text):
    dauer = dauer_lesen(dauer_text or str(STANDARD_DAUER))
    if dauer is None:
        print("Dauer ungültig (%d Sekunden bis %d Minuten, z. B. 5m)." % (MIN_DAUER, MAX_DAUER // 60), file=sys.stderr)
        return 1
    if sys.platform == "darwin":
        print("macOS wird (noch) nicht unterstützt.", file=sys.stderr)
        return 1
    user = getpass.getuser()
    pw = passwort_neu()
    tmp = tempfile.mkdtemp(prefix="clau-koppel.")
    try:
        os.chmod(tmp, 0o700)
        pwdatei = os.path.join(tmp, "pw")
        with open(pwdatei, "w") as f:
            f.write(pw)
        os.chmod(pwdatei, 0o600)
        if ist_windows():
            ps1 = os.path.join(HERE, "koppel_windows.ps1")
            args = ["-File", ps1, "-Aktion", "auf", "-RealUser", user, "-PwFile", pwdatei, "-Dauer", str(dauer),
                    "-OverlordPy", os.path.join(HERE, "overlord.py"), "-KoppelPy", os.path.join(HERE, "kopplung.py"),
                    "-Python", sys.executable]
            quote = ",".join("'" + a.replace("'", "''") + "'" for a in args)
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Start-Process powershell -Verb RunAs -Wait -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass'," + quote + ")"])
        else:
            sh = os.path.join(HERE, "koppel_linux.sh")
            if not _sshd_da():
                print("OpenSSH-Server fehlt.")
                if not _frage("Jetzt installieren (Paketverwaltung, braucht sudo)?"):
                    print("Abgebrochen – ohne OpenSSH-Server geht die Kopplung nicht.")
                    return 1
                if subprocess.run(_sudo() + ["bash", sh, "installieren"]).returncode != 0:
                    print("Installation fehlgeschlagen.", file=sys.stderr)
                    return 1
            r = subprocess.run(_sudo() + ["bash", sh, "auf", user, pwdatei, str(dauer), sys.executable,
                                          os.path.join(HERE, "overlord.py"), os.path.join(HERE, "kopplung.py")])
        if r.returncode != 0:
            print("Einrichtung des Kopplungs-Logins fehlgeschlagen – Leuchtfeuer bleibt aus.", file=sys.stderr)
            return 1
    finally:
        try:
            if os.path.exists(os.path.join(tmp, "pw")):
                with open(os.path.join(tmp, "pw"), "w") as f:
                    f.write("x" * 16)
        except OSError:
            pass
        shutil.rmtree(tmp, ignore_errors=True)
    bis = time.time() + dauer
    os.makedirs(os.path.dirname(state_pfad()), exist_ok=True)
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "kopplung.py"), "senden", str(bis), user],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True) if not ist_windows() else subprocess.Popen(
        [sys.executable, os.path.join(HERE, "kopplung.py"), "senden", str(bis), user],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=0x00000008 | 0x00000200)
    with open(state_pfad(), "w") as f:
        json.dump({"bis": bis, "pid": p.pid}, f)
    print()
    print("Leuchtfeuer AN für %d Minuten (bis %s)." % (max(1, dauer // 60), time.strftime("%H:%M:%S", time.localtime(bis))))
    ips = eigene_ips()
    print("  Adresse(n):     %s" % (", ".join(ips) or "(unbekannt)"))
    if any("VPN" in x for x in ips):
        print("  VPN:            Der Rundruf geht auch in VPN-Netze bis %d Adressen; sonst am Master mit der VPN-Adresse koppeln." % MAX_SWEEP)
    print("  Passwort:       %s     (einmalig; am Master eingeben)" % pw)
    print("  Fingerabdruck:  %s" % (host_fingerprint() or "(unbekannt)"))
    print("Am Master:  clau --overlord suchen    oder    clau --overlord koppeln <Adresse>")
    return 0


def leuchtfeuer_aus(still=False):
    try:
        with open(state_pfad()) as f:
            st = json.load(f)
        os.kill(int(st.get("pid")), 15)
    except (OSError, ValueError, TypeError):
        pass
    try:
        os.remove(state_pfad())
    except OSError:
        pass
    if ist_windows():
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Start-Process powershell -Verb RunAs -Wait -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','%s','-Aktion','ab')"
                        % os.path.join(HERE, "koppel_windows.ps1").replace("'", "''")])
    else:
        subprocess.run(_sudo() + ["bash", os.path.join(HERE, "koppel_linux.sh"), "ab"])
    if not still:
        print("Leuchtfeuer aus, Kopplungs-Login entfernt.")
    return 0


def leuchtfeuer_status():
    try:
        with open(state_pfad()) as f:
            st = json.load(f)
        rest = int(float(st["bis"]) - time.time())
        if rest > 0:
            print("Leuchtfeuer AN, noch %d s." % rest)
            return 0
    except (OSError, ValueError, KeyError, TypeError):
        pass
    print("Leuchtfeuer aus.")
    return 0


# ── Kommandozeile ────────────────────────────────────────────────────────────

def cmd_suchen():
    print("Suche Leuchtfeuer (6 Sekunden) …")
    liste = suchen(6.0)
    if not liste:
        print("Nichts gefunden. Am Ziel: clau --overlord leuchtfeuer an   – oder direkt: clau --overlord koppeln <IP>")
        return 1
    for i, g in enumerate(liste, 1):
        print("  %d) %-20s %-16s %s  %s" % (i, g["name"], g["ip"], g["os"], g["fp"][:20] + "…" if g["fp"] else "(ohne Fingerabdruck)"))
    return 0


def cmd_koppeln(argv):
    ip, name, pw, fp, ja = "", "", "", "", False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--name" and i + 1 < len(argv):
            name = argv[i + 1]; i += 2
        elif a == "--passwort" and i + 1 < len(argv):
            pw = argv[i + 1]; i += 2
        elif a == "--fingerprint" and i + 1 < len(argv):
            fp = argv[i + 1]; i += 2
        elif a == "--ja":
            ja = True; i += 1
        else:
            ip = ip or a; i += 1
    if not ip:
        liste = suchen(6.0)
        if not liste:
            print("Kein Leuchtfeuer gefunden – bitte die Adresse angeben: clau --overlord koppeln <IP>", file=sys.stderr)
            return 1
        for n, g in enumerate(liste, 1):
            print("  %d) %s (%s)" % (n, g["name"], g["ip"]))
        wahl = input("Nummer [1]: ").strip() or "1" if sys.stdin.isatty() else "1"
        if not wahl.isdigit() or not 1 <= int(wahl) <= len(liste):
            return 1
        g = liste[int(wahl) - 1]
        ip, fp, name = g["ip"], g["fp"], (name or re.sub(r"[^A-Za-z0-9_-]", "-", g["name"]) or "ziel")
    else:
        # IP angegeben: ein evtl. laufendes Leuchtfeuer nur für den Fingerabdruck befragen
        for g in suchen(3.0):
            if g["ip"] == ip:
                fp = fp or g["fp"]
                name = name or re.sub(r"[^A-Za-z0-9_-]", "-", g["name"])
    name = name or "ziel"
    if not pw:
        if not sys.stdin.isatty():
            print("Passwort fehlt (--passwort oder am Terminal).", file=sys.stderr)
            return 1
        pw = getpass.getpass("Passwort (steht am Zielrechner): ").strip()
    return koppeln(ip, pw, name, erwartet_fp=fp, ja=ja)


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    c = argv[0]
    if c == "senden" and len(argv) >= 3:
        senden(float(argv[1]), argv[2])
        return 0
    if c == "annehmen-win":
        return annehmen_windows()
    if c == "annehmen":
        return annehmen(argv[1] if len(argv) > 1 else "")
    if c == "leuchtfeuer":
        sub = argv[1] if len(argv) > 1 else "status"
        if sub == "an":
            return leuchtfeuer_an(argv[2] if len(argv) > 2 else "")
        if sub == "aus":
            return leuchtfeuer_aus()
        return leuchtfeuer_status()
    if c == "suchen":
        return cmd_suchen()
    if c == "koppeln":
        return cmd_koppeln(argv[1:])
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
