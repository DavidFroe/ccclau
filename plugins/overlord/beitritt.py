#!/usr/bin/env python3
"""beitritt.py — Server-Modus und Beitritt für den Overlord (fest vereinbartes Passwort).

SERVER (der steuernde Rechner):
  clau --overlord server an [DAUER]   Passwort festlegen, Tür für DAUER öffnen (Standard 10m, höchstens 30m). Der Server zeigt eine
                                      Konsole mit den SSH-Meldungen und fragt bei JEDEM neuen Client einmal nach (j/N).
  clau --overlord server aus          sofort schließen
CLIENT (der Rechner, der gesteuert werden soll):
  clau --overlord beitreten [SERVERADRESSE] [--name N] [--fingerprint SHA256:…]
                                      meldet sich mit dem Passwort am Spezial-Login "ccclau" des Servers, lädt NUR Name, IP,
                                      Host-Schlüssel und Systeminfos hoch und bekommt den Schlüssel des Servers zurück. Danach
                                      baut der Server die SSH-Verbindung zum Client mit diesem Schlüssel auf (command=…,restrict).

Sicherheit: Der Login hat keine Shell (ForceCommand) und kann nur diese eine Anfrage stellen. Weil das Passwort frei wählbar
(auch kurz) ist, wird kein Client ohne Bestätigung am Server aufgenommen. Das Zeitfenster ist begrenzt, danach wird alles entfernt.
"""
import getpass
import ipaddress
import json
import os
import platform
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import overlord  # noqa: E402
import kopplung  # noqa: E402

PROTO = 1
STANDARD_DAUER = 600
MAX_SERVER_DAUER = 1800
WARTEZEIT = 120            # so lange wartet die Anfrage auf die Bestätigung am Server
MAX_JSON = 4000
USER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
INFO_FELDER = ("clau", "revision", "os", "rechner", "benutzer", "cpu", "kerne", "ram", "bauform", "modell")


def anfragen_dir():
    return os.environ.get("CLAU_KOPPEL_ANFRAGEN") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "clau", "koppel-anfragen")


def sauber(text, n=100):
    """Einzeiliger, kürzer als n, ohne Steuerzeichen."""
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(text)).strip()[:n]


# ── Systeminfos (Client) ─────────────────────────────────────────────────────

CHASSIS = {1: "Sonstiges", 3: "Desktop", 4: "Desktop (flach)", 5: "Pizzabox", 6: "Mini-Tower", 7: "Tower", 8: "Tragbar",
           9: "Laptop", 10: "Notebook", 11: "Handheld", 13: "All-in-One", 14: "Subnotebook", 15: "Platzsparend",
           16: "Lunchbox", 17: "Server", 23: "Rack-Server", 24: "Geschlossenes PC-Gehäuse", 30: "Tablet", 31: "Convertible",
           32: "Detachable", 35: "Mini-PC", 36: "Stick-PC"}


def _lies(pfad):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _powershell(ausdruck):
    try:
        return subprocess.run(["powershell", "-NoProfile", "-Command", ausdruck], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def systeminfo():
    """Was für ein Rechner ist das? (nur Beschreibung, nichts Persönliches außer Rechner- und Benutzername)"""
    info = {"clau": overlord._clau_release(), "revision": overlord._clau_revision(), "rechner": socket.gethostname(),
            "benutzer": getpass.getuser(), "kerne": str(os.cpu_count() or "")}
    if sys.platform == "win32":
        info["os"] = platform.platform()
        info["cpu"] = os.environ.get("PROCESSOR_IDENTIFIER", platform.processor())
        ram = _powershell("(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory")
        info["ram"] = "%.1f GB" % (int(ram) / 2**30) if ram.isdigit() else ""
        ch = _powershell("(Get-CimInstance Win32_SystemEnclosure).ChassisTypes | Select-Object -First 1")
        info["bauform"] = CHASSIS.get(int(ch), "") if ch.isdigit() else ""
        info["modell"] = sauber(_powershell("$c = Get-CimInstance Win32_ComputerSystem; '{0} {1}' -f $c.Manufacturer, $c.Model"))
    else:
        os_name = ""
        for z in _lies("/etc/os-release").splitlines():
            if z.startswith("PRETTY_NAME="):
                os_name = z.split("=", 1)[1].strip().strip('"')
        info["os"] = "%s (Kernel %s, %s)" % (os_name or platform.system(), platform.release(), platform.machine())
        for z in _lies("/proc/cpuinfo").splitlines():
            if z.startswith("model name"):
                info["cpu"] = z.split(":", 1)[1].strip()
                break
        for z in _lies("/proc/meminfo").splitlines():
            if z.startswith("MemTotal:"):
                kb = re.sub(r"\D", "", z)
                info["ram"] = "%.1f GB" % (int(kb) / 1048576) if kb else ""
                break
        ct = _lies("/sys/class/dmi/id/chassis_type")
        info["bauform"] = CHASSIS.get(int(ct), "Typ %s" % ct) if ct.isdigit() else ""
        hersteller, produkt = _lies("/sys/class/dmi/id/sys_vendor"), _lies("/sys/class/dmi/id/product_name")
        info["modell"] = (hersteller + " " + produkt).strip()
        if re.search(r"KVM|QEMU|VirtualBox|VMware|Hyper-V|Xen|Bochs", info["modell"], re.I):
            info["bauform"] = (info["bauform"] + " · " if info["bauform"] else "") + "virtuelle Maschine"
    return {k: sauber(info.get(k, "")) for k in INFO_FELDER}


def info_pruefen(i):
    """Nur bekannte Felder, nur Text, begrenzt."""
    if not isinstance(i, dict):
        return {}
    return {k: sauber(i.get(k, "")) for k in INFO_FELDER if isinstance(i.get(k, ""), (str, int, float))}


def info_zeilen(i):
    namen = (("rechner", "Rechner"), ("benutzer", "Benutzer"), ("os", "System"), ("modell", "Gerät"), ("bauform", "Bauform"),
             ("cpu", "Prozessor"), ("kerne", "Kerne"), ("ram", "Arbeitsspeicher"), ("clau", "clau"), ("revision", "Revision"))
    return ["  %-16s %s" % (n + ":", i[k]) for k, n in namen if i.get(k)]


# ── Anfrage prüfen (Server-Seite, mehrfach: ForceCommand und echter Benutzer) ─

def anfrage_pruefen(d):
    """Rückgabe: bereinigte Anfrage oder None."""
    if not isinstance(d, dict) or d.get("proto") != PROTO:
        return None
    name, user = str(d.get("name", "")), str(d.get("user", ""))
    if not kopplung.NAME_RE.match(name) or not USER_RE.match(user):
        return None
    try:
        ip = str(ipaddress.ip_address(str(d.get("ip", ""))))
        port = int(d.get("port", 22))
    except ValueError:
        return None
    if not 1 <= port <= 65535:
        return None
    hostkey = kopplung.key_pruefen(d.get("hostkey", ""))
    if not hostkey:
        return None
    gesehen = ""
    try:
        gesehen = str(ipaddress.ip_address(str(d.get("gesehen", "")))) if d.get("gesehen") else ""
    except ValueError:
        return None
    return {"proto": PROTO, "name": name, "user": user, "ip": ip, "port": port, "hostkey": hostkey,
            "gesehen": gesehen, "info": info_pruefen(d.get("info"))}


# ── ForceCommand des Spezial-Logins "ccclau" (Server, ohne Shell) ─────────────

def anmelden(realuser):
    zeile = sys.stdin.readline(MAX_JSON + 1)
    if len(zeile) > MAX_JSON:
        print(json.dumps({"ok": False, "fehler": "Anfrage zu groß"}))
        return 1
    try:
        d = json.loads(zeile)
    except ValueError:
        print(json.dumps({"ok": False, "fehler": "Anfrage unlesbar"}))
        return 1
    if isinstance(d, dict):
        d["gesehen"] = (os.environ.get("SSH_CONNECTION", "").split() or [""])[0]
    if not anfrage_pruefen(d) or not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", realuser or ""):
        print(json.dumps({"ok": False, "fehler": "Anfrage ungültig"}))
        return 1
    sudo = os.environ.get("CLAU_KOPPEL_SUDO") or "sudo"
    try:
        p = subprocess.run([sudo, "-n", "-u", realuser, sys.executable, os.path.join(HERE, "overlord.py"), "koppel-anfrage"],
                           input=json.dumps(d) + "\n", capture_output=True, text=True, timeout=WARTEZEIT + 30)
    except subprocess.TimeoutExpired:
        print(json.dumps({"ok": False, "fehler": "Keine Antwort des Servers"}))
        return 1
    antwort = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    try:
        json.loads(antwort)
    except ValueError:
        antwort = json.dumps({"ok": False, "fehler": "Server nicht bereit"})
    print(antwort)
    return 0 if p.returncode == 0 else 1


# ── als echter Benutzer: Anfrage ablegen und auf die Entscheidung warten ──────

def cmd_koppel_anfrage(warte=WARTEZEIT):
    try:
        d = anfrage_pruefen(json.loads(sys.stdin.readline(MAX_JSON + 1)))
    except ValueError:
        d = None
    if not d:
        print(json.dumps({"ok": False, "fehler": "Anfrage ungültig"}))
        return 1
    verz = anfragen_dir()
    os.makedirs(verz, exist_ok=True)
    os.chmod(verz, 0o700)
    ident = secrets.token_hex(8)
    pfad = os.path.join(verz, ident + ".json")
    with open(pfad + ".tmp", "w") as f:
        json.dump(d, f)
    os.replace(pfad + ".tmp", pfad)
    antwort = os.path.join(verz, ident + ".antwort")
    ende = time.time() + warte
    try:
        while time.time() < ende:
            if os.path.exists(antwort):
                with open(antwort) as f:
                    print(f.read().strip())
                return 0
            time.sleep(0.3)
        print(json.dumps({"ok": False, "fehler": "Keine Bestätigung am Server (Zeit abgelaufen)"}))
        return 1
    finally:
        for p in (pfad, antwort):
            try:
                os.remove(p)
            except OSError:
                pass


# ── Server: Entscheidung, Eintrag, Konsole ────────────────────────────────────

def _fp(hostzeile):
    return kopplung._fp_von_zeile(hostzeile + "\n")


def annehmen_client(anf):
    """Nach der Bestätigung: Schlüssel für diesen Client erzeugen, Host-Schlüssel + Rechner eintragen. Rückgabe: Antwort-Objekt."""
    name = anf["name"]
    d = overlord.load()
    ziel = "%s@%s" % (anf["user"], anf["ip"])
    if name in d and d[name].get("ssh") != ziel:
        return {"ok": False, "fehler": "Name '%s' ist schon vergeben – bitte mit --name einen anderen wählen" % name}
    pub = " ".join(overlord.gen_key(name).split()[:2])
    kh = os.path.join(overlord.ssh_dir(), "known_hosts")
    os.makedirs(overlord.ssh_dir(), exist_ok=True)
    host = anf["ip"] if anf["port"] == 22 else "[%s]:%d" % (anf["ip"], anf["port"])
    zeile = "%s %s" % (host, anf["hostkey"])
    alt = ""
    if os.path.exists(kh):
        with open(kh, encoding="utf-8", errors="replace") as f:
            alt = f.read()
    if zeile not in alt:
        with open(kh, "a", encoding="utf-8") as f:
            f.write(("" if not alt or alt.endswith("\n") else "\n") + zeile + "\n")
    eintrag = {"ssh": ziel, "clau": "clau", "beschreibung": (anf["info"].get("modell") or anf["info"].get("os") or "beigetreten")[:60],
               "info": anf["info"], "beigetreten": datetime.now().isoformat(timespec="seconds")}
    if anf["port"] != 22:
        eintrag["port"] = anf["port"]
    d[name] = eintrag
    overlord.save(d)
    return {"ok": True, "pub": pub, "serveruser": getpass.getuser(), "name": name}


def _frage_terminal(anf, warte=100):
    for z in anfrage_text(anf):
        print(z)
    if not sys.stdin.isatty():
        return False
    sys.stdout.write("  Diesen Rechner hinzufügen und steuern lassen? [j/N]: ")
    sys.stdout.flush()
    r, _, _ = select.select([sys.stdin], [], [], warte)
    if not r:
        print("\n  (keine Eingabe – abgelehnt)")
        return False
    return sys.stdin.readline().strip().lower() in ("j", "ja", "y", "yes")


def anfrage_text(anf):
    eigene = overlord._clau_revision()
    z = ["", "─── Neue Anfrage ───────────────────────────────────────────",
         "  Name:            %s" % anf["name"],
         "  Adresse:         %s:%d   (Benutzer %s)" % (anf["ip"], anf["port"], anf["user"]),
         "  Gesehen von:     %s%s" % (anf["gesehen"] or "?", "" if not anf["gesehen"] or anf["gesehen"] == anf["ip"] else "   ⚠ weicht von der gemeldeten Adresse ab"),
         "  Host-Schlüssel:  %s" % _fp(anf["ip"] + " " + anf["hostkey"])]
    z += info_zeilen(anf["info"])
    rev = anf["info"].get("revision")
    if rev and rev != eigene:
        z.append("  ⚠ andere clau-Version: Client %s, Server %s – bitte den Client aktualisieren (git pull / clau --self-update)" % (rev, eigene))
    return z


def bearbeite_anfragen(frage=None, ausgabe=print):
    """Offene Anfragen einmal durchgehen. frage(anf) → bool (Bestätigung). Rückgabe: Anzahl angenommener."""
    verz = anfragen_dir()
    angenommen = 0
    if not os.path.isdir(verz):
        return 0
    for fn in sorted(os.listdir(verz)):
        if not fn.endswith(".json"):
            continue
        pfad = os.path.join(verz, fn)
        antwort = pfad[:-5] + ".antwort"
        if os.path.exists(antwort):
            continue
        try:
            with open(pfad) as f:
                anf = anfrage_pruefen(json.load(f))
        except (OSError, ValueError):
            anf = None
        if not anf:
            continue
        if (frage or _frage_terminal)(anf):
            res = annehmen_client(anf)
            ausgabe(("  ✓ aufgenommen: %s" % anf["name"]) if res.get("ok") else ("  ✗ %s" % res.get("fehler")))
            angenommen += 1 if res.get("ok") else 0
        else:
            res = {"ok": False, "fehler": "Der Server hat die Aufnahme abgelehnt"}
            ausgabe("  ✗ abgelehnt: %s" % anf["name"])
        with open(antwort + ".tmp", "w") as f:
            json.dump(res, f)
        os.replace(antwort + ".tmp", antwort)
    return angenommen


LOG_RE = re.compile(r"ccclau|Failed password|Accepted password|Invalid user|authentication failure|Connection (closed|reset)|Disconnected from", re.I)


def log_relevant(zeile):
    return bool(LOG_RE.search(zeile)) and "sshd" in zeile


def _log_folgen(stop, ausgabe=print):
    """SSH-Meldungen mitlesen (journalctl oder auth.log) – gefiltert auf Anmeldeversuche."""
    kandidaten = [["sudo", "-n", "journalctl", "-f", "-n", "0", "-o", "short", "-u", "ssh", "-u", "sshd"]]
    if os.access("/var/log/auth.log", os.R_OK):
        kandidaten.insert(0, ["tail", "-F", "-n", "0", "/var/log/auth.log"])
    for cmd in kandidaten:
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            continue
        time.sleep(1.0)
        if p.poll() not in (None, 0):
            continue
        try:
            while not stop.is_set():
                r, _, _ = select.select([p.stdout], [], [], 0.5)
                if r:
                    z = p.stdout.readline()
                    if not z:
                        break
                    if log_relevant(z):
                        ausgabe("  [ssh] " + sauber(z, 170))
        finally:
            p.terminate()
        return
    ausgabe("  (SSH-Protokoll nicht lesbar – dafür wäre 'sudo' ohne Passwortabfrage nötig; Anfragen siehst du trotzdem hier.)")


def konsole(bis, frage=None, ausgabe=print):
    stop = threading.Event()
    threading.Thread(target=_log_folgen, args=(stop, ausgabe), daemon=True).start()
    try:
        while time.time() < bis:
            n = bearbeite_anfragen(frage, ausgabe)
            if n:
                ausgabe("  → prüfe die neue Verbindung …")
            time.sleep(0.5)
        ausgabe("Zeit abgelaufen.")
    except KeyboardInterrupt:
        ausgabe("\nBeendet.")
    finally:
        stop.set()


# ── Server an/aus ────────────────────────────────────────────────────────────

def passwort_pruefen(p):
    return bool(p) and 4 <= len(p) <= 64 and ":" not in p and re.fullmatch(r"[\x21-\x7e]+( [\x21-\x7e]+)*", p) is not None


def server_an(dauer_text):
    if sys.platform == "win32" or sys.platform == "darwin":
        print("Der Server-Modus läuft (noch) nur unter Linux.", file=sys.stderr)
        return 1
    dauer = kopplung.dauer_lesen(dauer_text or str(STANDARD_DAUER), maximum=MAX_SERVER_DAUER)
    if dauer is None:
        print("Dauer ungültig (%d Sekunden bis %d Minuten, z. B. 10m)." % (kopplung.MIN_DAUER, MAX_SERVER_DAUER // 60), file=sys.stderr)
        return 1
    pw = os.environ.get("CLAU_SERVER_PASSWORT", "")
    if not pw:
        if not sys.stdin.isatty():
            print("Kein Terminal – Passwort über CLAU_SERVER_PASSWORT angeben.", file=sys.stderr)
            return 1
        pw = getpass.getpass("Passwort, das die Clients eingeben müssen (z. B. 1234): ")
        if pw != getpass.getpass("Passwort wiederholen: "):
            print("Die Eingaben sind verschieden.", file=sys.stderr)
            return 1
    if not passwort_pruefen(pw):
        print("Passwort ungültig (4 bis 64 sichtbare Zeichen, ohne ':').", file=sys.stderr)
        return 1
    user = getpass.getuser()
    sh = os.path.join(HERE, "koppel_linux.sh")
    if not kopplung._sshd_da():
        print("OpenSSH-Server fehlt.")
        if not kopplung._frage("Jetzt installieren (Paketverwaltung, braucht sudo)?"):
            print("Abgebrochen – ohne OpenSSH-Server geht der Server-Modus nicht.")
            return 1
        if subprocess.run(kopplung._sudo() + ["bash", sh, "installieren"]).returncode != 0:
            print("Installation fehlgeschlagen.", file=sys.stderr)
            return 1
    tmp = tempfile.mkdtemp(prefix="clau-server.")
    try:
        os.chmod(tmp, 0o700)
        pwdatei = os.path.join(tmp, "pw")
        with open(pwdatei, "w") as f:
            f.write(pw)
        os.chmod(pwdatei, 0o600)
        r = subprocess.run(kopplung._sudo() + ["bash", sh, "server-auf", user, pwdatei, str(dauer), sys.executable,
                                               os.path.join(HERE, "overlord.py"), os.path.join(HERE, "beitritt.py"), "server"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if r.returncode != 0:
        print("Einrichtung fehlgeschlagen – der Server-Modus bleibt aus.", file=sys.stderr)
        return 1
    bis = time.time() + dauer
    os.makedirs(os.path.dirname(kopplung.state_pfad()), exist_ok=True)
    with open(kopplung.state_pfad(), "w") as f:
        json.dump({"bis": bis, "pid": os.getpid(), "modus": "server"}, f)
    ips = kopplung.eigene_ips()
    print()
    print("SERVER-MODUS AN für %d Minuten (bis %s) – Rechner können jetzt beitreten." % (max(1, dauer // 60), time.strftime("%H:%M:%S", time.localtime(bis))))
    print("  Adresse(n):     %s" % (", ".join(ips) or "(unbekannt)"))
    print("  Passwort:       das eben festgelegte")
    print("  Fingerabdruck:  %s" % (kopplung.host_fingerprint() or "(unbekannt)"))
    print("Am Client:  clau --overlord beitreten <Adresse>      (Strg+C beendet den Server-Modus)")
    print("Meldungen:")
    try:
        konsole(bis)
    finally:
        server_aus(still=True)
        print("Server-Modus beendet, Login entfernt.")
    return 0


def server_aus(still=False):
    try:
        os.remove(kopplung.state_pfad())
    except OSError:
        pass
    subprocess.run(kopplung._sudo() + ["bash", os.path.join(HERE, "koppel_linux.sh"), "ab"])
    if not still:
        print("Server-Modus aus, Login entfernt.")
    return 0


# ── Client: beitreten ────────────────────────────────────────────────────────

def _sshd_laeuft():
    if sys.platform == "win32":
        return "Running" in _powershell("(Get-Service sshd -ErrorAction SilentlyContinue).Status")
    for cmd in (["systemctl", "is-active", "--quiet", "ssh"], ["systemctl", "is-active", "--quiet", "sshd"]):
        try:
            if subprocess.run(cmd).returncode == 0:
                return True
        except OSError:
            pass
    try:
        return subprocess.run(["pgrep", "-x", "sshd"], capture_output=True).returncode == 0
    except OSError:
        return False


def client_sshd_sicherstellen():
    """OpenSSH-Server muss auf dem Client laufen, damit der Server sich später verbinden kann."""
    if _sshd_laeuft():
        return True
    print("Auf diesem Rechner läuft kein OpenSSH-Server – der Server braucht ihn, um sich später zu verbinden.")
    if not kopplung._frage("Jetzt installieren/starten (Linux: sudo, Windows: Administrator-Rückfrage)?"):
        return False
    if sys.platform == "win32":
        ps1 = os.path.join(HERE, "koppel_windows.ps1").replace("'", "''")
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Start-Process powershell -Verb RunAs -Wait -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','%s','-Aktion','client-sshd')" % ps1])
    else:
        subprocess.run(kopplung._sudo() + ["bash", os.path.join(HERE, "koppel_linux.sh"), "client-sshd"])
    return _sshd_laeuft()


def _eigene_ip_zu(server):
    """Welche eigene Adresse sieht der Server? (richtige Schnittstelle, auch im VPN)"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((socket.gethostbyname(server), 9))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return ""


def _hostkey_lokal():
    pfad = os.path.join(os.environ.get("ProgramData", "C:\\ProgramData"), "ssh", "ssh_host_ed25519_key.pub") if sys.platform == "win32" \
        else os.path.join(os.environ.get("CLAU_SSH_HOSTDIR") or "/etc/ssh", "ssh_host_ed25519_key.pub")
    return kopplung.key_pruefen(" ".join(_lies(pfad).split()[:2]))


def _authkeys_eintragen(pub):
    """Schlüssel des Servers beim lokalen Benutzer eintragen (Windows-Administratoren: eigene Datei)."""
    if sys.platform == "win32":
        admins = _powershell("(net localgroup Administrators) -contains '%s'" % getpass.getuser().replace("'", "''"))
        if admins.strip().lower() == "true":
            os.environ["CLAU_AUTHKEYS_DATEI"] = os.path.join(os.environ.get("ProgramData", "C:\\ProgramData"), "ssh", "administrators_authorized_keys")
    try:
        ok, text = kopplung.koppel_eintragen(pub, kommentar="clau-overlord-server")
    except PermissionError:
        return False, "keine Rechte – bitte in einer Administrator-Eingabeaufforderung wiederholen"
    if ok and os.environ.get("CLAU_AUTHKEYS_DATEI") and sys.platform == "win32":
        subprocess.run(["icacls", os.environ["CLAU_AUTHKEYS_DATEI"], "/inheritance:r", "/grant", "Administrators:F", "/grant", "SYSTEM:F"],
                       capture_output=True)
    return ok, text


def beitreten(argv):
    server, name, fp, ssh_port = "", "", "", 22
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--name" and i + 1 < len(argv):
            name = argv[i + 1]; i += 2
        elif a == "--fingerprint" and i + 1 < len(argv):
            fp = argv[i + 1]; i += 2
        elif a == "--port" and i + 1 < len(argv) and argv[i + 1].isdigit():
            ssh_port = int(argv[i + 1]); i += 2
        else:
            server = server or a; i += 1
    if not server:
        if not sys.stdin.isatty():
            print("Serveradresse fehlt: clau --overlord beitreten <Adresse>", file=sys.stderr)
            return 1
        server = input("Adresse des Servers (IP oder Name): ").strip()
    if not kopplung.HOST_RE.match(server or ""):
        print("Adresse ungültig.", file=sys.stderr)
        return 1
    name = name or re.sub(r"[^A-Za-z0-9_-]", "-", socket.gethostname())[:32] or "client"
    if not kopplung.NAME_RE.match(name):
        print("Name ungültig (Buchstaben, Ziffern, - und _, höchstens 32 Zeichen).", file=sys.stderr)
        return 1
    if fp and not kopplung.FP_RE.match(fp):
        print("Fingerabdruck ungültig.", file=sys.stderr)
        return 1
    if not client_sshd_sicherstellen():
        print("Ohne OpenSSH-Server kann der Server diesen Rechner später nicht erreichen – abgebrochen.", file=sys.stderr)
        return 1
    hostkey = _hostkey_lokal()
    if not hostkey:
        print("Host-Schlüssel dieses Rechners nicht lesbar (ssh_host_ed25519_key.pub) – läuft der OpenSSH-Server?", file=sys.stderr)
        return 1
    # Host-Schlüssel des Servers prüfen
    p = subprocess.run(["ssh-keyscan", "-T", "6", "-p", str(ssh_port), "-t", "ed25519", server], capture_output=True, text=True)
    zeilen = [z for z in p.stdout.splitlines() if z and not z.startswith("#")]
    if not zeilen:
        print("Keine Antwort von %s:%d (Server-Modus an? Adresse richtig? Port 22 erreichbar?)" % (server, ssh_port), file=sys.stderr)
        return 1
    fp_ist = kopplung._fp_von_zeile(zeilen[0] + "\n")
    if fp:
        if fp != fp_ist:
            print("✗ Fingerabdruck stimmt NICHT überein (erwartet %s, gefunden %s) – abgebrochen." % (fp, fp_ist), file=sys.stderr)
            return 1
    else:
        if not sys.stdin.isatty():
            print("Fingerabdruck %s bitte mit der Anzeige am Server vergleichen und mit --fingerprint angeben." % fp_ist, file=sys.stderr)
            return 1
        print("Host-Schlüssel des Servers: %s" % fp_ist)
        if input("Stimmt das mit der Anzeige am Server überein? [j/N]: ").strip().lower() not in ("j", "ja", "y", "yes"):
            print("Abgebrochen.")
            return 1
    pw = os.environ.get("CLAU_BEITRITT_PASSWORT", "")
    if not pw:
        if not sys.stdin.isatty():
            print("Passwort fehlt (am Terminal eingeben oder CLAU_BEITRITT_PASSWORT).", file=sys.stderr)
            return 1
        pw = getpass.getpass("Passwort (am Server festgelegt): ")
    ip = _eigene_ip_zu(server)
    if not ip:
        print("Eigene Adresse nicht ermittelbar.", file=sys.stderr)
        return 1
    anfrage = {"proto": PROTO, "name": name, "user": getpass.getuser(), "ip": ip, "port": 22, "hostkey": hostkey, "info": systeminfo()}
    kh_tmp = tempfile.mkdtemp(prefix="clau-beitritt.")
    try:
        kh = os.path.join(kh_tmp, "known_hosts")
        with open(kh, "w") as f:
            f.write(zeilen[0] + "\n")
        askpass = os.path.join(kh_tmp, "askpass.sh")
        with open(askpass, "w") as f:
            f.write('#!/bin/sh\nprintf "%s\\n" "$CLAU_KOPPEL_PW"\n')
        os.chmod(askpass, 0o700)
        env = dict(os.environ, SSH_ASKPASS=askpass, SSH_ASKPASS_REQUIRE="force", DISPLAY=os.environ.get("DISPLAY", ":0"), CLAU_KOPPEL_PW=pw)
        cmd = ["ssh", "-p", str(ssh_port), "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password,keyboard-interactive",
               "-o", "NumberOfPasswordPrompts=1", "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile=" + kh,
               "-o", "ConnectTimeout=10", "-o", "RequestTTY=no", "%s@%s" % (kopplung.KOPPEL_USER, server)]
        print("Melde mich am Server an – bitte dort die Anfrage bestätigen …")
        r = subprocess.run(cmd, input=json.dumps(anfrage) + "\n", capture_output=True, text=True, env=env, timeout=WARTEZEIT + 40)
    except subprocess.TimeoutExpired:
        print("Zeitüberschreitung.", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(kh_tmp, ignore_errors=True)
    try:
        antwort = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        antwort = {}
    if r.returncode != 0 or not antwort.get("ok"):
        grund = antwort.get("fehler") or (r.stderr or "keine Antwort (Passwort falsch? Server-Modus aus?)").strip()[:200]
        print("✗ Beitritt fehlgeschlagen: %s" % grund.replace(pw, "***"), file=sys.stderr)
        return 1
    pub = kopplung.key_pruefen(antwort.get("pub", ""))
    if not pub:
        print("✗ Der Server hat keinen brauchbaren Schlüssel geschickt.", file=sys.stderr)
        return 1
    ok, text = _authkeys_eintragen(pub)
    if not ok:
        print("✗ Schlüssel konnte nicht eingetragen werden: %s" % text, file=sys.stderr)
        return 1
    print("✓ Beigetreten als '%s'. Der Server (%s) kann diesen Rechner jetzt steuern." % (name, server))
    return 0


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    c = argv[0]
    if c == "anmelden":
        return anmelden(argv[1] if len(argv) > 1 else "")
    if c == "server":
        sub = argv[1] if len(argv) > 1 else "an"
        return server_aus() if sub == "aus" else server_an(argv[2] if len(argv) > 2 else "")
    if c == "beitreten":
        return beitreten(argv[1:])
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
