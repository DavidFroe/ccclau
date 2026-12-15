#!/usr/bin/env python3
"""Server-Modus + Beitritt (festes Passwort, Bestätigung je Client): Anfrage prüfen, Systeminfos, Server-Seite
(ForceCommand → Anfrage → Bestätigung → Eintrag), Client (ssh-Attrappe), Skript im Trockenlauf, Abschaltung der alten Fassung.
Kein echtes sshd, kein root.  Aufruf: python3 tests/test_beitritt.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OV = os.path.join(REPO, "plugins", "overlord")
sys.path.insert(0, OV)
import beitritt  # noqa: E402
import kopplung  # noqa: E402

OVPY = os.path.join(OV, "overlord.py")
BPY = os.path.join(OV, "beitritt.py")
ANM = os.path.join(OV, "koppel_anmelden.py")
SH = os.path.join(OV, "koppel_linux.sh")


def neuer_key(pfad):
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-q", "-f", pfad], check=True)
    with open(pfad + ".pub") as f:
        return " ".join(f.read().split()[:2])


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-beitr.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.home = os.path.join(self.t, "home")
        self.bin = os.path.join(self.t, "bin")
        os.makedirs(self.home)
        os.makedirs(self.bin)
        self.env = dict(os.environ, HOME=self.home, XDG_CACHE_HOME=os.path.join(self.t, "cache"),
                        OVERLORD_CONFIG=os.path.join(self.t, "overlord.json"), OVERLORD_LOG=os.path.join(self.t, "ov.log"),
                        OVERLORD_SSH_DIR=os.path.join(self.home, ".ssh"), CLAU_BIN="/opt/clau/clau.sh",
                        CLAU_KOPPEL_ANFRAGEN=os.path.join(self.t, "anfragen"), PATH=self.bin + os.pathsep + os.environ["PATH"])
        self.hostkey = neuer_key(os.path.join(self.t, "host"))
        # Module im Prozess auf die Wegwerf-Umgebung zeigen lassen
        for k in ("HOME", "OVERLORD_CONFIG", "OVERLORD_LOG", "OVERLORD_SSH_DIR", "CLAU_BIN", "CLAU_KOPPEL_ANFRAGEN"):
            self.addCleanup(lambda k=k, alt=os.environ.get(k): os.environ.__setitem__(k, alt) if alt is not None else os.environ.pop(k, None))
            os.environ[k] = self.env[k]

    def anfrage(self, **kw):
        d = {"proto": 1, "name": "buero", "user": "tester", "ip": "10.8.0.7", "port": 22, "hostkey": self.hostkey,
             "info": {"os": "Linux Mint", "ram": "16.0 GB", "bauform": "Laptop", "revision": "999 (abc)", "x": "ignoriert"}}
        d.update(kw)
        return d

    def py(self, *args, stdin=None, env=None, timeout=60):
        return subprocess.run([sys.executable, *args], input=stdin, capture_output=True, text=True, env=env or self.env, timeout=timeout)


class Pruefen(Basis):
    def test_gueltig(self):
        a = beitritt.anfrage_pruefen(self.anfrage(gesehen="10.8.0.7"))
        self.assertEqual((a["name"], a["ip"], a["port"], a["gesehen"]), ("buero", "10.8.0.7", 22, "10.8.0.7"))
        self.assertNotIn("x", a["info"])             # nur bekannte Felder

    def test_ungueltig(self):
        for kw in ({"name": "a b"}, {"name": "x;rm"}, {"user": "root; id"}, {"user": ""}, {"ip": "nicht-ip"},
                   {"ip": "10.0.0.1; id"}, {"port": 0}, {"port": 70000}, {"proto": 2}, {"hostkey": "ssh-rsa AAAA"},
                   {"hostkey": 'command="x" ' + self.hostkey}, {"gesehen": "kaputt"}):
            self.assertIsNone(beitritt.anfrage_pruefen(self.anfrage(**kw)), kw)
        self.assertIsNone(beitritt.anfrage_pruefen("kein objekt"))

    def test_info_wird_bereinigt(self):
        i = beitritt.info_pruefen({"os": "a\nb\x1b[31m" + "x" * 300, "ram": "8 GB", "evil": "nein", "kerne": 4})
        self.assertEqual(set(i), set(beitritt.INFO_FELDER))
        self.assertNotIn("\n", i["os"])
        self.assertNotIn("\x1b", i["os"])
        self.assertLessEqual(len(i["os"]), 100)
        self.assertEqual(i["kerne"], "4")

    def test_systeminfo(self):
        i = beitritt.systeminfo()
        self.assertEqual(set(i), set(beitritt.INFO_FELDER))
        for k in ("clau", "revision", "rechner", "benutzer", "os"):
            self.assertTrue(i[k], k)

    def test_passwort(self):
        for gut in ("1234", "abcd", "mit leerzeichen", "ä" and "Pass-Wort!1"):
            self.assertTrue(beitritt.passwort_pruefen(gut), gut)
        for schlecht in ("", "123", "a:b123", "x" * 65, "zeile\nzwei", " 1234", "1234 "):
            self.assertFalse(beitritt.passwort_pruefen(schlecht), repr(schlecht))


class ServerSeite(Basis):
    def sudo_attrappe(self):
        p = os.path.join(self.bin, "fakesudo")
        with open(p, "w") as f:
            f.write('#!/bin/sh\n[ "$1" = "-n" ] && shift\n[ "$1" = "-u" ] && shift && shift\nexec "$@"\n')
        os.chmod(p, 0o755)
        self.env["CLAU_KOPPEL_SUDO"] = p

    def test_ganzer_weg_mit_bestaetigung(self):
        self.sudo_attrappe()
        antwort = {}

        def client():
            r = self.py(ANM, "tester", sys.executable, OVPY, self.env["CLAU_KOPPEL_SUDO"], stdin=json.dumps(self.anfrage()) + "\n",
                        env=dict(self.env, SSH_CONNECTION="10.8.0.7 5555 10.8.0.1 22"))
            antwort["r"] = r
        th = threading.Thread(target=client)
        th.start()
        fragen = []
        ende = time.time() + 30
        angenommen = 0
        while time.time() < ende and not angenommen:
            angenommen = beitritt.bearbeite_anfragen(lambda a: fragen.append(a) or True, ausgabe=lambda *_: None)
            time.sleep(0.2)
        th.join(30)
        self.assertEqual(angenommen, 1)
        self.assertEqual(fragen[0]["gesehen"], "10.8.0.7")
        res = json.loads(antwort["r"].stdout.strip().splitlines()[-1])
        self.assertTrue(res["ok"], antwort["r"].stdout + antwort["r"].stderr)
        self.assertTrue(kopplung.KEY_RE.match(res["pub"]))
        d = json.load(open(self.env["OVERLORD_CONFIG"]))
        self.assertEqual(d["buero"]["ssh"], "tester@10.8.0.7")
        self.assertEqual(d["buero"]["info"]["bauform"], "Laptop")
        with open(os.path.join(self.home, ".ssh", "clau_overlord_buero.pub")) as f:
            self.assertEqual(" ".join(f.read().split()[:2]), res["pub"])
        with open(os.path.join(self.home, ".ssh", "known_hosts")) as f:
            self.assertIn("10.8.0.7 " + self.hostkey, f.read())
        self.assertEqual(os.listdir(self.env["CLAU_KOPPEL_ANFRAGEN"]), [])        # aufgeräumt

    def test_ablehnen(self):
        self.sudo_attrappe()
        antwort = {}
        th = threading.Thread(target=lambda: antwort.update(r=self.py(ANM, "tester", sys.executable, OVPY, self.env["CLAU_KOPPEL_SUDO"], stdin=json.dumps(self.anfrage()) + "\n")))
        th.start()
        ende = time.time() + 30
        while time.time() < ende and th.is_alive():
            beitritt.bearbeite_anfragen(lambda a: False, ausgabe=lambda *_: None)
            time.sleep(0.2)
        th.join(30)
        res = json.loads(antwort["r"].stdout.strip().splitlines()[-1])
        self.assertFalse(res["ok"])
        self.assertIn("abgelehnt", res["fehler"])
        self.assertFalse(os.path.exists(self.env["OVERLORD_CONFIG"]))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".ssh", "clau_overlord_buero")))

    def test_name_schon_vergeben(self):
        os.makedirs(os.path.dirname(self.env["OVERLORD_CONFIG"]), exist_ok=True)
        json.dump({"buero": {"ssh": "anderer@10.9.9.9", "clau": "clau"}}, open(self.env["OVERLORD_CONFIG"], "w"))
        a = beitritt.anfrage_pruefen(self.anfrage())
        res = beitritt.annehmen_client(a)
        self.assertFalse(res["ok"])
        self.assertIn("vergeben", res["fehler"])

    def test_gleicher_rechner_darf_erneut_beitreten(self):
        a = beitritt.anfrage_pruefen(self.anfrage())
        self.assertTrue(beitritt.annehmen_client(a)["ok"])
        self.assertTrue(beitritt.annehmen_client(a)["ok"])
        with open(os.path.join(self.home, ".ssh", "known_hosts")) as f:
            self.assertEqual(f.read().count("10.8.0.7 "), 1)

    def test_force_command_lehnt_unsinn_ab(self):
        self.sudo_attrappe()
        for stdin, user in (("kein json\n", "tester"), (json.dumps(self.anfrage(user="a b")) + "\n", "tester"),
                            (json.dumps(self.anfrage()) + "\n", "root; id"), ("x" * 5000 + "\n", "tester"), ("[1,2]\n", "tester")):
            r = self.py(ANM, user, sys.executable, OVPY, self.env["CLAU_KOPPEL_SUDO"], stdin=stdin)
            self.assertNotEqual(r.returncode, 0, (stdin[:30], user))
            self.assertFalse(json.loads(r.stdout.strip().splitlines()[-1])["ok"])
        self.assertEqual(self.py(ANM, "tester").returncode, 1)          # falsch aufgerufen

    def test_zu_viele_offene_anfragen(self):
        os.makedirs(self.env["CLAU_KOPPEL_ANFRAGEN"], exist_ok=True)
        for i in range(beitritt.MAX_OFFEN):
            open(os.path.join(self.env["CLAU_KOPPEL_ANFRAGEN"], "x%d.json" % i), "w").write("{}")
        r = self.py("-c", "import sys; sys.path.insert(0, %r); import beitritt, json, io; "
                    "sys.stdin = io.StringIO(json.dumps(%r)); raise SystemExit(beitritt.cmd_koppel_anfrage(warte=1))" % (OV, self.anfrage()))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Zu viele", r.stdout)

    def test_ohne_konsole_keine_antwort_timeout_kurz(self):
        r = self.py("-c", "import sys; sys.path.insert(0, %r); import beitritt, json, io; "
                    "sys.stdin = io.StringIO(json.dumps(%r)); raise SystemExit(beitritt.cmd_koppel_anfrage(warte=1))" % (OV, self.anfrage()))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Zeit abgelaufen", r.stdout)

    def test_anzeige_warnt_bei_anderer_version_und_adresse(self):
        a = beitritt.anfrage_pruefen(self.anfrage(gesehen="203.0.113.9"))
        text = "\n".join(beitritt.anfrage_text(a))
        self.assertIn("andere clau-Version", text)
        self.assertIn("weicht von der gemeldeten Adresse ab", text)
        self.assertIn("Laptop", text)
        self.assertIn("16.0 GB", text)

    def test_log_filter(self):
        ok = ["Dec 15 12:00:01 host sshd[123]: Failed password for ccclau from 10.8.0.7 port 5555 ssh2",
              "Dec 15 12:00:02 host sshd[123]: Accepted password for ccclau from 10.8.0.7 port 5555 ssh2",
              "Dec 15 12:00:03 host sshd[124]: Invalid user admin from 1.2.3.4 port 22"]
        for z in ok:
            self.assertTrue(beitritt.log_relevant(z), z)
        self.assertFalse(beitritt.log_relevant("Dec 15 12:00:03 host cron[1]: irgendwas"))
        self.assertFalse(beitritt.log_relevant("Dec 15 sshd[1]: Server listening on 0.0.0.0 port 22"))


class Skript(Basis):
    def lauf(self, *args, pw="1234"):
        pre = os.path.join(self.t, "root")
        pwd = os.path.join(self.t, "pw")
        with open(pwd, "w") as f:
            f.write(pw)
        env = dict(self.env, KOPPEL_PREFIX=pre, KOPPEL_TROCKEN="1")
        return subprocess.run(["bash", SH, *[a.replace("@PW@", pwd) for a in args]], capture_output=True, text=True, env=env), pre

    def test_server_auf(self):
        r, pre = self.lauf("server-auf", "tester", "@PW@", "600", "/usr/bin/python3", "/opt/ov/overlord.py", "/opt/ov/beitritt.py", "server")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(pre + "/etc/sudoers.d/clau-koppeln").read().strip(),
                         "ccclau ALL=(tester) NOPASSWD: /usr/bin/python3 /opt/ov/overlord.py koppel-anfrage")
        d = open(pre + "/etc/ssh/sshd_config.d/clau-koppeln.conf").read()
        self.assertRegex(d, r"ForceCommand \S*python3 /usr/local/lib/clau-koppeln/koppel_anmelden\.py tester /usr/bin/python3 /opt/ov/overlord\.py")
        self.assertNotIn("/opt/ov/beitritt.py", d)          # nichts aus dem Home des Benutzers im ForceCommand
        self.assertTrue(os.access(pre + "/usr/local/lib/clau-koppeln/koppel_anmelden.py", os.X_OK))
        for muss in ("Match User ccclau", "PasswordAuthentication yes", "PermitTTY no", "AllowTcpForwarding no", "MaxAuthTries 3"):
            self.assertIn(muss, d)
        self.assertNotIn("1234", r.stdout + r.stderr + d)

    def test_dauer_bis_30_minuten(self):
        gut = ["tester", "@PW@", "1800", "/usr/bin/python3", "/opt/ov/overlord.py", "/opt/ov/beitritt.py", "server"]
        self.assertEqual(self.lauf("server-auf", *gut)[0].returncode, 0)
        schlecht = list(gut); schlecht[2] = "1801"
        self.assertNotEqual(self.lauf("server-auf", *schlecht)[0].returncode, 0)

    def test_server_auf_braucht_server_marke(self):
        r, _ = self.lauf("server-auf", "tester", "@PW@", "600", "/usr/bin/python3", "/opt/ov/overlord.py", "/opt/ov/beitritt.py", "x")
        self.assertNotEqual(r.returncode, 0)

    def test_ab_entfernt_auch_das_anmelde_programm(self):
        self.lauf("server-auf", "tester", "@PW@", "600", "/usr/bin/python3", "/opt/ov/overlord.py", "/opt/ov/beitritt.py", "server")
        r, pre = self.lauf("ab")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(pre + "/usr/local/lib/clau-koppeln"))

    def test_client_sshd_trocken(self):
        r, _ = self.lauf("client-sshd")
        self.assertEqual(r.returncode, 0, r.stderr)


class Client(Basis):
    def attrappen(self, pw="1234", antwort=None, hostdir=None):
        hk = neuer_key(os.path.join(self.t, "srvhost"))
        with open(os.path.join(self.bin, "ssh-keyscan"), "w") as f:
            f.write('#!/bin/sh\necho "10.8.0.1 %s"\n' % hk)
        srv_pub = neuer_key(os.path.join(self.t, "srvkey"))
        antwort = antwort or {"ok": True, "pub": srv_pub, "serveruser": "chef", "name": "buero"}
        with open(os.path.join(self.bin, "ssh"), "w") as f:
            f.write(f'''#!/bin/bash
for a in "$@"; do last="$a"; done
case "$last" in ccclau@*) ;; *) exit 1;; esac
[ "$("$SSH_ASKPASS")" = "{pw}" ] || {{ echo "Permission denied" >&2; exit 255; }}
case "$*" in *{pw}*) echo "PASSWORT IN ARGUMENTEN" >&2; exit 255;; esac
read -r zeile
echo "$zeile" > "{self.t}/empfangen.json"
echo '{json.dumps(antwort)}'
''')
        os.chmod(os.path.join(self.bin, "ssh"), 0o755)
        os.chmod(os.path.join(self.bin, "ssh-keyscan"), 0o755)
        # eigener Host-Schlüssel des Clients
        hostdir = hostdir or os.path.join(self.t, "etcssh")
        os.makedirs(hostdir, exist_ok=True)
        shutil.copy(os.path.join(self.t, "host.pub"), os.path.join(hostdir, "ssh_host_ed25519_key.pub"))
        # sshd "läuft": pgrep-Attrappe
        with open(os.path.join(self.bin, "pgrep"), "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(os.path.join(self.bin, "pgrep"), 0o755)
        with open(os.path.join(self.bin, "systemctl"), "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(os.path.join(self.bin, "systemctl"), 0o755)
        self.env["CLAU_SSH_HOSTDIR"] = hostdir
        self.env["CLAU_BEITRITT_PASSWORT"] = pw
        return subprocess.run(["ssh-keygen", "-lf", os.path.join(self.t, "srvhost.pub")], capture_output=True, text=True).stdout.split()[1], srv_pub

    def beitreten(self, *args, env=None):
        return self.py(OVPY, "beitreten", "10.8.0.1", *args, stdin="", env=env)

    def test_erfolg(self):
        fp, srv_pub = self.attrappen()
        r = self.beitreten("--name", "buero", "--fingerprint", fp)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Beigetreten als 'buero'", r.stdout)
        self.assertNotIn("1234", r.stdout + r.stderr)
        gesendet = json.load(open(os.path.join(self.t, "empfangen.json")))
        self.assertEqual((gesendet["name"], gesendet["proto"], gesendet["hostkey"]), ("buero", 1, self.hostkey))
        for k in ("os", "rechner", "benutzer", "cpu", "ram", "bauform", "clau", "revision"):
            self.assertIn(k, gesendet["info"], k)
        self.assertNotIn("passwort", json.dumps(gesendet).lower())
        with open(os.path.join(self.home, ".ssh", "authorized_keys")) as f:
            z = f.read()
        self.assertIn('command="/opt/clau/clau.sh --overlord-agent",restrict,pty ' + srv_pub, z)

    def test_falsches_passwort(self):
        fp, _ = self.attrappen()
        env = dict(self.env, CLAU_BEITRITT_PASSWORT="falsch")
        r = self.beitreten("--fingerprint", fp, env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("fehlgeschlagen", r.stderr)
        self.assertNotIn("falsch\n", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".ssh", "authorized_keys")))

    def test_server_lehnt_ab(self):
        fp, _ = self.attrappen(antwort={"ok": False, "fehler": "Der Server hat die Aufnahme abgelehnt"})
        r = self.beitreten("--fingerprint", fp)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("abgelehnt", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".ssh", "authorized_keys")))

    def test_falscher_fingerabdruck(self):
        self.attrappen()
        r = self.beitreten("--fingerprint", "SHA256:" + "A" * 43)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("stimmt NICHT", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.t, "empfangen.json")))

    def test_ohne_fingerabdruck_ohne_terminal(self):
        self.attrappen()
        r = self.beitreten()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--fingerprint", r.stderr)

    def test_schlechter_schluessel_vom_server(self):
        fp, _ = self.attrappen(antwort={"ok": True, "pub": 'command="x" ssh-ed25519 AAAA'})
        r = self.beitreten("--fingerprint", fp)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".ssh", "authorized_keys")))

    def test_ungueltige_eingaben(self):
        fp, _ = self.attrappen()
        for args in (("--name", "a b;c"), ("--fingerprint", "kaputt")):
            self.assertNotEqual(self.beitreten(*args).returncode, 0, args)
        r = self.py(OVPY, "beitreten", "-oProxyCommand=x", "--fingerprint", fp, stdin="")
        self.assertNotEqual(r.returncode, 0)


class Abgeschaltet(Basis):
    def test_alte_befehle_sind_aus(self):
        env = dict(self.env)
        env.pop("CLAU_LEUCHTFEUER_ALT", None)
        for c in (("leuchtfeuer", "an", "5m"), ("suchen",), ("koppeln", "1.2.3.4"), ("koppel-eintragen",)):
            r = self.py(OVPY, *c, stdin="", env=env)
            self.assertNotEqual(r.returncode, 0, c)
            self.assertIn("Deaktiviert", r.stderr)

    def test_mcp_ohne_alte_werkzeuge(self):
        env = dict(self.env)
        env.pop("CLAU_LEUCHTFEUER_ALT", None)
        anfrage = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
        r = self.py(os.path.join(OV, "overlord_mcp.py"), stdin=anfrage, env=env)
        namen = {t["name"] for t in json.loads(r.stdout.splitlines()[0])["result"]["tools"]}
        self.assertNotIn("rechner_suchen", namen)
        self.assertNotIn("rechner_koppeln", namen)
        self.assertIn("plugin_liste", namen)
        self.assertIn("panel", namen)


class Hinweis(Basis):
    def test_hinweis_enthaelt_server_und_clients_mit_infos(self):
        json.dump({"buero": {"ssh": "tester@10.8.0.7", "clau": "clau", "beschreibung": "x",
                             "info": {"os": "Linux Mint 22", "cpu": "Intel i7", "kerne": "8", "ram": "16.0 GB", "bauform": "Laptop",
                                      "modell": "Dell XPS", "revision": "400 (abc)"}}}, open(self.env["OVERLORD_CONFIG"], "w"))
        r = self.py(OVPY, "hint")
        for muss in ("Overlord (Server)", "Dieser Server:", "buero: tester@10.8.0.7", "Linux Mint 22", "Intel i7", "8 Kerne", "16.0 GB",
                     "Laptop", "clau Rev 400", "server an", "plugin_liste", "Bestätigung", "`panel`", "ohne tmux"):
            self.assertIn(muss, r.stdout, muss)

    def test_hinweis_ohne_rechner_erklaert_den_weg(self):
        r = self.py(OVPY, "hint")
        self.assertIn("noch keine Rechner angemeldet", r.stdout)
        self.assertIn("An einem Overlord anmelden", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
