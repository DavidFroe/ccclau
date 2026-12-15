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
                        CLAU_KOPPEL_RUNDIR=os.path.join(self.t, "run"), PATH=self.bin + os.pathsep + os.environ["PATH"])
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
        self.assertIn('command="/opt/clau/clau.sh --overlord-agent",restrict ' + self.key, inhalt)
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
