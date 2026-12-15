#!/usr/bin/env python3
"""Leuchtfeuer + Kopplung (Overlord): Dauer, Passwort, Schlüsselprüfung, authorized_keys, UDP-Leuchtfeuer lokal,
ForceCommand 'annehmen', Einrichtungsskript im Trockenlauf, Koppeln mit Attrappen für ssh/ssh-keyscan.
Kein echtes sshd, kein root.  Aufruf: python3 tests/test_kopplung.py"""
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OV = os.path.join(REPO, "plugins", "overlord")
sys.path.insert(0, OV)
import kopplung  # noqa: E402

SH = os.path.join(OV, "koppel_linux.sh")
OVPY = os.path.join(OV, "overlord.py")
KPY = os.path.join(OV, "kopplung.py")


def neuer_key(pfad):
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-q", "-f", pfad], check=True)
    with open(pfad + ".pub") as f:
        return " ".join(f.read().split()[:2])


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-kopp.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.home = os.path.join(self.t, "home")
        os.makedirs(self.home)
        self.bin = os.path.join(self.t, "bin")
        os.makedirs(self.bin)
        self.env = dict(os.environ, HOME=self.home, XDG_CACHE_HOME=os.path.join(self.t, "cache"),
                        OVERLORD_CONFIG=os.path.join(self.t, "overlord.json"), OVERLORD_LOG=os.path.join(self.t, "ov.log"),
                        OVERLORD_SSH_DIR=os.path.join(self.home, ".ssh"), CLAU_BIN="/opt/clau/clau.sh",
                        CLAU_KOPPEL_RUNDIR=os.path.join(self.t, "run"), CLAU_LEUCHTFEUER_ALT="1", PATH=self.bin + os.pathsep + os.environ["PATH"])
        os.makedirs(self.env["CLAU_KOPPEL_RUNDIR"])
        self.key = neuer_key(os.path.join(self.t, "k"))

    def py(self, *args, stdin=None, env=None, timeout=60):
        return subprocess.run([sys.executable, *args], input=stdin, capture_output=True, text=True,
                              env=env or self.env, timeout=timeout)


class Grundlagen(Basis):
    def test_dauer(self):
        self.assertEqual(kopplung.dauer_lesen("5m"), 300)
        self.assertEqual(kopplung.dauer_lesen("90s"), 90)
        self.assertEqual(kopplung.dauer_lesen("300"), 300)
        self.assertEqual(kopplung.dauer_lesen("15m"), 900)
        for schlecht in ("", "0", "10s", "16m", "abc", "5 h", "-5m", "5m; rm"):
            self.assertIsNone(kopplung.dauer_lesen(schlecht), schlecht)

    def test_passwort(self):
        p = kopplung.passwort_neu()
        self.assertRegex(p, r"^[a-z2-9]{5}-[a-z2-9]{5}$")
        self.assertNotEqual(p, kopplung.passwort_neu())

    def test_key_pruefen(self):
        self.assertEqual(kopplung.key_pruefen(self.key + "\n"), self.key)
        for schlecht in ("", "ssh-rsa AAAA", 'command="x" ' + self.key, self.key + " kommentar", self.key + "\nzweite",
                         "ssh-ed25519 kurz", "ssh-ed25519 " + "A" * 70 + ";rm"):
            self.assertIsNone(kopplung.key_pruefen(schlecht), schlecht)


class Eintragen(Basis):
    def test_eintragen_restrict_und_idempotent(self):
        r = self.py(OVPY, "koppel-eintragen", stdin=self.key + "\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("OK"))
        pfad = os.path.join(self.home, ".ssh", "authorized_keys")
        with open(pfad) as f:
            inhalt = f.read()
        self.assertIn('command="/opt/clau/clau.sh --overlord-agent",restrict,pty ' + self.key, inhalt)
        self.assertEqual(stat.S_IMODE(os.stat(pfad).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(pfad)).st_mode), 0o700)
        self.py(OVPY, "koppel-eintragen", stdin=self.key + "\n")
        with open(pfad) as f:
            self.assertEqual(f.read().count(self.key.split()[1]), 1)

    def test_fremde_zeile_wird_abgelehnt(self):
        r = self.py(OVPY, "koppel-eintragen", stdin='no-pty ' + self.key + "\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".ssh", "authorized_keys")))

    def test_bestehende_datei_bleibt(self):
        pfad = os.path.join(self.home, ".ssh", "authorized_keys")
        os.makedirs(os.path.dirname(pfad))
        with open(pfad, "w") as f:
            f.write("ssh-rsa ALT keep")
        self.py(OVPY, "koppel-eintragen", stdin=self.key + "\n")
        with open(pfad) as f:
            z = f.read().splitlines()
        self.assertEqual(z[0], "ssh-rsa ALT keep")
        self.assertEqual(len(z), 2)


class Leuchtfeuer(Basis):
    def freier_port(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
        s.close()
        return p

    def test_senden_und_suchen(self):
        port = self.freier_port()
        os.environ["CLAU_LEUCHTFEUER_PORT"] = str(port)
        os.environ["CLAU_LEUCHTFEUER_ZIEL"] = "127.0.0.1"
        self.addCleanup(os.environ.pop, "CLAU_LEUCHTFEUER_PORT", None)
        self.addCleanup(os.environ.pop, "CLAU_LEUCHTFEUER_ZIEL", None)
        os.environ["CLAU_KOPPEL_RUNDIR"] = self.env["CLAU_KOPPEL_RUNDIR"]
        self.addCleanup(os.environ.pop, "CLAU_KOPPEL_RUNDIR", None)
        os.environ["XDG_CACHE_HOME"] = self.env["XDG_CACHE_HOME"]
        os.makedirs(self.env["XDG_CACHE_HOME"], exist_ok=True)
        th = threading.Thread(target=kopplung.senden, args=(time.time() + 6, "tester", 0.3), daemon=True)
        th.start()
        gefunden = kopplung.suchen(2.0)
        self.assertEqual(len(gefunden), 1, gefunden)
        g = gefunden[0]
        self.assertEqual((g["ip"], g["user"], g["ssh"]), ("127.0.0.1", "tester", 22))
        self.assertNotIn("pass", json.dumps(g).lower())

    def test_fremde_pakete_werden_ignoriert(self):
        port = self.freier_port()
        os.environ["CLAU_LEUCHTFEUER_PORT"] = str(port)
        self.addCleanup(os.environ.pop, "CLAU_LEUCHTFEUER_PORT", None)

        def stoeren():
            time.sleep(0.4)
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            for daten in (b"quatsch", b'{"k":"anderes"}', b"\xff\xfe", json.dumps({"k": kopplung.KENNUNG, "name": "ok", "fp": "SHA256:kaputt<>"}).encode()):
                s.sendto(daten, ("127.0.0.1", port))
        th = threading.Thread(target=stoeren, daemon=True)
        th.start()
        gefunden = kopplung.suchen(1.5)
        self.assertEqual(len(gefunden), 1)
        self.assertEqual(gefunden[0]["fp"], "")        # ungültiger Fingerabdruck wird nicht übernommen


class Annehmen(Basis):
    def sudo_attrappe(self):
        p = os.path.join(self.bin, "fakesudo")
        with open(p, "w") as f:
            f.write('#!/bin/sh\n[ "$1" = "-n" ] && shift\n[ "$1" = "-u" ] && shift && shift\nexec "$@"\n')
        os.chmod(p, 0o755)
        self.env["CLAU_KOPPEL_SUDO"] = p

    def test_annehmen_ok_und_nur_einmal(self):
        self.sudo_attrappe()
        r = self.py(KPY, "annehmen", "tester", stdin=self.key + "\n")
        self.assertEqual(r.stdout.strip(), "OK tester", r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.env["CLAU_KOPPEL_RUNDIR"], "fertig")))
        r2 = self.py(KPY, "annehmen", "tester", stdin=self.key + "\n")
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("schon gekoppelt", r2.stdout)

    def test_annehmen_lehnt_unsinn_ab(self):
        self.sudo_attrappe()
        for stdin, user in (("kein key\n", "tester"), (self.key + "\n", "root; id"), (self.key + "\n", "")):
            r = self.py(KPY, "annehmen", user, stdin=stdin)
            self.assertNotEqual(r.returncode, 0, (stdin, user))
            self.assertTrue(r.stdout.startswith("FEHLER"), r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.env["CLAU_KOPPEL_RUNDIR"], "fertig")))


class LinuxSkript(Basis):
    def lauf(self, *args, pw="geheim-1234"):
        pre = os.path.join(self.t, "root")
        pwd = os.path.join(self.t, "pw")
        with open(pwd, "w") as f:
            f.write(pw)
        env = dict(self.env, KOPPEL_PREFIX=pre, KOPPEL_TROCKEN="1", CLAU_KOPPEL_RUNDIR=os.path.join(pre, "run", "clau-koppeln"))
        return subprocess.run(["bash", SH, *[a.replace("@PW@", pwd) for a in args]], capture_output=True, text=True, env=env), pre

    def test_auf_schreibt_regeln(self):
        r, pre = self.lauf("auf", "tester", "@PW@", "300", "/usr/bin/python3", "/opt/ov/overlord.py", "/opt/ov/kopplung.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(pre + "/etc/sudoers.d/clau-koppeln") as f:
            self.assertEqual(f.read().strip(), "ccclau ALL=(tester) NOPASSWD: /usr/bin/python3 /opt/ov/overlord.py koppel-eintragen")
        with open(pre + "/etc/ssh/sshd_config.d/clau-koppeln.conf") as f:
            d = f.read()
        for muss in ("Match User ccclau", "PasswordAuthentication yes", "PermitTTY no", "AllowTcpForwarding no",
                     "MaxAuthTries 3", "ForceCommand /usr/bin/python3 /opt/ov/kopplung.py annehmen tester"):
            self.assertIn(muss, d)
        self.assertNotIn("geheim-1234", r.stdout + r.stderr + d)

    def test_ab_raeumt_auf(self):
        self.lauf("auf", "tester", "@PW@", "300", "/usr/bin/python3", "/opt/ov/overlord.py", "/opt/ov/kopplung.py")
        r, pre = self.lauf("ab")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(pre + "/etc/sudoers.d/clau-koppeln"))
        self.assertFalse(os.path.exists(pre + "/etc/ssh/sshd_config.d/clau-koppeln.conf"))

    def test_eingaben_werden_geprueft(self):
        gut = ["/usr/bin/python3", "/opt/ov/overlord.py", "/opt/ov/kopplung.py"]
        faelle = [("root; id", "@PW@", "300", *gut), ("Tester", "@PW@", "300", *gut), ("tester", "@PW@", "10", *gut),
                  ("tester", "@PW@", "5000", *gut), ("tester", "@PW@", "300", "/usr/bin/py thon", gut[1], gut[2]),
                  ("tester", "@PW@", "300", gut[0], "/opt/x\nForceCommand", gut[2]),
                  ("tester", "@PW@", "300", gut[0], gut[1], "relativ.py"), ("tester", "/gibt/es/nicht", "300", *gut)]
        for f in faelle:
            r, pre = self.lauf("auf", *f)
            self.assertNotEqual(r.returncode, 0, f)
            self.assertFalse(os.path.exists(pre + "/etc/ssh/sshd_config.d/clau-koppeln.conf"), f)


class Koppeln(Basis):
    def attrappen(self, user="tester", pw="abcde-fghjk"):
        hostkey = neuer_key(os.path.join(self.t, "host"))
        with open(os.path.join(self.bin, "ssh-keyscan"), "w") as f:
            f.write('#!/bin/sh\necho "127.0.0.1 %s"\n' % hostkey)
        with open(os.path.join(self.bin, "ssh"), "w") as f:
            f.write(f'''#!/bin/bash
for a in "$@"; do last="$a"; done
case "$last" in
  ccclau@*)
    [ -n "$SSH_ASKPASS" ] || {{ echo "kein askpass"; exit 255; }}
    gelesen="$("$SSH_ASKPASS")"
    [ "$gelesen" = "{pw}" ] || {{ echo "Permission denied"; exit 255; }}
    case "$*" in *{pw}*) echo "PASSWORT IN ARGUMENTEN"; exit 255;; esac
    read -r key
    echo "$key" > "{self.t}/empfangen.pub"
    echo "OK {user}" ;;
  *) bash -c "$last" ;;
esac
''')
        for n in ("ssh", "ssh-keyscan"):
            os.chmod(os.path.join(self.bin, n), 0o755)
        out = subprocess.run(["ssh-keygen", "-lf", os.path.join(self.t, "host.pub")], capture_output=True, text=True).stdout
        return out.split()[1]

    def koppeln(self, *args):
        return self.py(OVPY, "koppeln", "127.0.0.1", *args, stdin="", timeout=90)

    def test_erfolg_traegt_rechner_ein_und_schluessel_kam_an(self):
        fp = self.attrappen()
        # Gegenstelle für 'status' nach dem Koppeln: clau-Attrappe
        with open(os.path.join(self.bin, "clau"), "w") as f:
            f.write('#!/bin/sh\necho \'{"ok": true, "clau": "x", "revision": "1", "tmux": false, "sessions": 0}\'\n')
        os.chmod(os.path.join(self.bin, "clau"), 0o755)
        r = self.koppeln("--name", "buero", "--passwort", "abcde-fghjk", "--fingerprint", fp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Gekoppelt: buero", r.stdout)
        self.assertNotIn("abcde-fghjk", r.stdout + r.stderr)
        d = json.load(open(self.env["OVERLORD_CONFIG"]))
        self.assertEqual(d["buero"]["ssh"], "tester@127.0.0.1")
        with open(os.path.join(self.t, "empfangen.pub")) as f:
            gesendet = f.read().strip()
        with open(os.path.join(self.home, ".ssh", "clau_overlord_buero.pub")) as f:
            self.assertEqual(gesendet, " ".join(f.read().split()[:2]))
        with open(os.path.join(self.home, ".ssh", "known_hosts")) as f:
            self.assertIn("ssh-ed25519", f.read())

    def test_falscher_fingerabdruck_bricht_ab(self):
        self.attrappen()
        r = self.koppeln("--name", "buero", "--passwort", "abcde-fghjk", "--fingerprint", "SHA256:" + "A" * 43)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("NICHT übereinstimmen" if False else "stimmt NICHT", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.t, "empfangen.pub")))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".ssh", "known_hosts")))

    def test_ohne_fingerabdruck_und_ohne_terminal_keine_kopplung(self):
        self.attrappen()
        r = self.koppeln("--name", "buero", "--passwort", "abcde-fghjk")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--fingerprint", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.t, "empfangen.pub")))

    def test_falsches_passwort(self):
        fp = self.attrappen()
        r = self.koppeln("--name", "buero", "--passwort", "falsch-falsch", "--fingerprint", fp)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("fehlgeschlagen", r.stderr)
        self.assertNotIn("falsch-falsch", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.env["OVERLORD_CONFIG"]) and "buero" in open(self.env["OVERLORD_CONFIG"]).read())

    def test_ungueltige_namen_und_adressen(self):
        fp = self.attrappen()
        r = self.koppeln("--name", "a b;c", "--passwort", "abcde-fghjk", "--fingerprint", fp)
        self.assertNotEqual(r.returncode, 0)
        r = self.py(OVPY, "koppeln", "-oProxyCommand=x", "--name", "ok", "--passwort", "p", "--fingerprint", fp, stdin="")
        self.assertNotEqual(r.returncode, 0)

    def test_mcp_koppeln_verlangt_fingerabdruck(self):
        self.attrappen()
        anfrage = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "rechner_koppeln",
                              "arguments": {"ip": "127.0.0.1", "passwort": "abcde-fghjk", "name": "buero", "fp": ""}}}) + "\n"
        r = self.py(os.path.join(OV, "overlord_mcp.py"), stdin=anfrage)
        antwort = json.loads(r.stdout.splitlines()[0])
        self.assertTrue(antwort["result"]["isError"], r.stdout)
        self.assertNotIn("abcde-fghjk", r.stdout)


class Netze(Basis):
    """LAN + VPN (WireGuard u. a.): Schnittstellen erkennen, Leuchtfeuer je Schnittstelle, VPN-Netze einzeln anfunken."""
    IP_TEXT = """1: lo    inet 127.0.0.1/8 scope host lo
2: eth0    inet 192.168.137.129/24 brd 192.168.137.255 scope global dynamic eth0
3: wg0    inet 10.8.0.1/24 scope global wg0
4: tailscale0    inet 100.64.1.5/32 scope global tailscale0
5: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0
6: tun0    inet 10.9.0.6 peer 10.9.0.5/32 scope global tun0
7: wlan0    inet 169.254.3.4/16 scope link wlan0
8: bigvpn0    inet 10.0.0.2/16 scope global bigvpn0"""

    def test_erkennung(self):
        s = {e["name"]: e for e in kopplung.schnittstellen_aus_text(self.IP_TEXT)}
        self.assertEqual(set(s), {"eth0", "wg0", "tailscale0", "tun0", "bigvpn0"})   # lo, docker, link-local fehlen
        self.assertFalse(s["eth0"]["vpn"])
        for n in ("wg0", "tailscale0", "tun0"):
            self.assertTrue(s[n]["vpn"], n)
        self.assertEqual((s["tun0"]["ip"], s["tun0"]["prefix"]), ("10.9.0.6", 32))

    def test_windows_namen_mit_leerzeichen(self):
        t = "Ethernet 2 192.168.1.20 24\nWireGuard Tunnel 10.7.0.2 24\nLoopback Pseudo-Interface 1 127.0.0.1 8\nvEthernet (WSL) 172.20.0.1 20\n"
        s = {e["name"]: e for e in kopplung.schnittstellen_aus_windows(t)}
        self.assertEqual(set(s), {"Ethernet 2", "WireGuard Tunnel"})
        self.assertTrue(s["WireGuard Tunnel"]["vpn"])
        self.assertFalse(s["Ethernet 2"]["vpn"])

    def test_sendeplan(self):
        s = [e for e in kopplung.schnittstellen_aus_text(self.IP_TEXT)]
        plan = kopplung.sende_plan(s)
        ziele = [(q, z) for q, z in plan]
        self.assertIn(("192.168.137.129", "192.168.137.255"), ziele)       # LAN: nur gerichteter Rundruf
        self.assertNotIn(("192.168.137.129", "192.168.137.5"), ziele)       # LAN wird nicht einzeln durchprobiert
        self.assertIn(("10.8.0.1", "10.8.0.255"), ziele)
        self.assertIn(("10.8.0.1", "10.8.0.2"), ziele)                      # VPN /24: alle Adressen einzeln
        self.assertIn(("10.8.0.1", "10.8.0.254"), ziele)
        self.assertNotIn(("10.8.0.1", "10.8.0.1"), ziele)                   # nicht an sich selbst
        self.assertFalse([z for q, z in ziele if q == "100.64.1.5" and z != kopplung.MULTICAST])   # /32: nichts durchprobieren
        self.assertFalse([z for q, z in ziele if q == "10.0.0.2" and z.startswith("10.0.") and z not in ("10.0.255.255",)])  # /16 zu groß
        self.assertLessEqual(len(plan), 300)

    def test_anzeige_nennt_vpn(self):
        orig = kopplung.schnittstellen
        kopplung.schnittstellen = lambda: kopplung.schnittstellen_aus_text(self.IP_TEXT)
        self.addCleanup(setattr, kopplung, "schnittstellen", orig)
        ips = kopplung.eigene_ips()
        self.assertIn("192.168.137.129 (eth0)", ips)
        self.assertIn("10.8.0.1 (wg0, VPN)", ips)


class Menue(Basis):
    """Plugin-Menü: Aktionen aus plugin.json erscheinen als Punkte 5, 6, … und rufen nur 'clau <befehl>' auf."""

    def plugin_dir(self, aktionen):
        d = os.path.join(self.t, "plg", "demo")
        os.makedirs(d)
        with open(os.path.join(d, "demo_mcp.py"), "w") as f:
            f.write("# demo\n")
        with open(os.path.join(d, "plugin.json"), "w") as f:
            json.dump({"name": "demo", "titel": "Demo", "schalter": "CLAU_DEMO", "standard": "0", "mcp": "demo_mcp.py",
                       "konfig": [], "aktionen": aktionen}, f)
        self.env.update(CLAU_PLUGINS_DIR=os.path.join(self.t, "plg"), CLAU_PLUGINS_USER=os.path.join(self.t, "leer"),
                        XDG_CONFIG_HOME=os.path.join(self.t, "cfg"))

    def test_nur_gueltige_aktionen(self):
        self.plugin_dir([{"titel": "Gut", "befehl": "--overlord suchen"},
                         {"titel": "Shell", "befehl": "--overlord suchen; rm -rf /"},
                         {"titel": "Subshell", "befehl": "--x $(id)"},
                         {"titel": "Kein Flag", "befehl": "rm -rf /"},
                         {"titel": "x" * 200, "befehl": "--overlord list"},
                         "kaputt", {"titel": 5, "befehl": "--a"}])
        r = self.py(os.path.join(REPO, "plugins.py"), "aktionen", "demo")
        self.assertEqual(r.stdout.strip().splitlines(), ["Gut\t--overlord suchen"])
        r = self.py(os.path.join(REPO, "plugins.py"), "menue-liste")
        self.assertIn("aktionen", r.stdout)

    def test_overlord_hat_leuchtfeuer_aktionen(self):
        env = dict(self.env)
        for k in ("CLAU_PLUGINS_DIR", "CLAU_PLUGINS_USER"):
            env.pop(k, None)
        r = self.py(os.path.join(REPO, "plugins.py"), "aktionen", "overlord", env=env)
        for muss in ("--overlord server an 10m", "--overlord server aus", "--overlord list"):
            self.assertIn(muss, r.stdout)
        for nicht in ("beitreten", "leuchtfeuer", "koppeln"):      # Client-Beitritt gehört nicht ins Plugin
            self.assertNotIn(nicht, r.stdout)

    def test_menuepunkt_ruft_clau_auf(self):
        self.plugin_dir([{"titel": "Suchen", "befehl": "--overlord suchen"}])
        quelle = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read().splitlines()
        a = next(i for i, z in enumerate(quelle) if z.startswith("_plugin_detail_menu() {"))
        b = next(i for i in range(a, len(quelle)) if quelle[i] == "}")
        stub = os.path.join(self.t, "claustub")
        with open(stub, "w") as f:
            f.write('#!/bin/sh\necho "AUFRUF: $*" >> "%s/aufrufe"\n' % self.t)
        os.chmod(stub, 0o755)
        skript = ("PLUGINS_SCRIPT=%s/plugins.py\n_plugin_menu_umschalten() { :; }\n%s\n_plugin_detail_menu demo\n"
                  % (REPO, "\n".join(quelle[a:b + 1])))
        r = subprocess.run(["bash", "-c", skript, stub], input="5\n\n0\n", capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertIn("5) Suchen   (clau --overlord suchen)", r.stdout, r.stdout + r.stderr)
        with open(os.path.join(self.t, "aufrufe")) as f:
            self.assertEqual(f.read().strip(), "AUFRUF: --overlord suchen")


if __name__ == "__main__":
    unittest.main(verbosity=2)
