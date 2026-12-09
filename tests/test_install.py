#!/usr/bin/env python3
"""Installationswege von install.sh und `clau --install` automatisch prüfen.

Läuft in einem Wegwerf-HOME ohne Netz (CLAU_OFFLINE=1, CLAU_SKIP_SETUP=1,
CLAU_REPO_URL = lokaler Ordner) mit Attrappen (bin/ vorn im PATH) für apt-get,
sudo, git -- nur wo nötig. Es wird nichts am echten System geändert und kein
echtes sudo aufgerufen.   Aufruf: python3 tests/test_install.py
"""
import os
import pty
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def kuratierter_pfad(basis, exclude=(), fakes=None):
    """Ordner mit Symlinks auf alle echten Tools aus /usr/bin,/bin -- außer exclude.

    So ist alles echte verfügbar, aber z.B. git oder apt-get gezielt weggelassen.
    fakes = {name: skripttext} legt eigene Attrappen ab. Gibt den Ordner zurück.
    """
    d = basis + "/pb"
    os.makedirs(d, exist_ok=True)
    for src in ("/usr/bin", "/bin", "/usr/local/bin"):
        if not os.path.isdir(src):
            continue
        for n in sorted(os.listdir(src)):
            if n in exclude:
                continue
            p = os.path.join(src, n)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                try:
                    os.symlink(p, os.path.join(d, n))
                except FileExistsError:
                    pass
    for name, body in (fakes or {}).items():
        fp = os.path.join(d, name)
        # Erst den Symlink auf das echte Programm entfernen, sonst schreibt open(..., "w")
        # durch den Link hindurch in die echte Datei (z. B. /usr/bin/curl)!
        if os.path.lexists(fp):
            os.unlink(fp)
        with open(fp, "w") as f:
            f.write(body)
        os.chmod(fp, 0o755)
    return d


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-install.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)

    def env(self, pfad, **extra):
        e = {
            "HOME": self.t,
            "PATH": pfad,
            "LANG": "C.UTF-8",
            "CLAU_OFFLINE": "1",
            "CLAU_SKIP_SETUP": "1",
            "CLAU_REPO_URL": REPO,
        }
        e.update(extra)
        return e

    def install_self(self, pfad, **extra):
        return subprocess.run(["bash", REPO + "/clau.sh", "--install"],
                              cwd=self.t, env=self.env(pfad, **extra),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)

    def lies(self, pfad):
        with open(pfad, encoding="utf-8") as f:
            return f.read()


class PathEintrag(Basis):
    def test_bashrc_genau_einmal_keine_duplikate(self):
        pb = kuratierter_pfad(self.t)
        r1 = self.install_self(pb)
        self.assertEqual(r1.returncode, 0, r1.stderr[-800:])
        bashrc = self.t + "/.bashrc"
        self.assertTrue(os.path.exists(bashrc))
        self.assertEqual(self.lies(bashrc).count("# clau: PATH"), 1)
        # zweite Installation darf den Eintrag nicht duplizieren
        r2 = self.install_self(pb)
        self.assertEqual(r2.returncode, 0, r2.stderr[-800:])
        self.assertEqual(self.lies(bashrc).count("# clau: PATH"), 1)


class LinkImPath(Basis):
    def test_link_in_beschreibbarem_path_ordner(self):
        pb = kuratierter_pfad(self.t)   # liegt unter dem Wegwerf-HOME und ist beschreibbar
        r = self.install_self(pb)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        link = pb + "/clau"
        self.assertTrue(os.path.islink(link), "erwartet Link %s" % link)
        self.assertTrue(os.readlink(link).endswith("clau.sh"), os.readlink(link))


class InstallShOhneGit(Basis):
    def test_paketinstallation_dann_klon(self):
        # git fehlt; Attrappe apt-get legt ein git an, das an das echte git delegiert
        # (Quoted-Heredoc, damit "$@" wörtlich in die Datei kommt und nicht expandiert wird)
        apt = ("#!/bin/bash\n"
               'echo "apt-get $*" >> "%s/apt.log"\n'
               "cat > \"%s/pb/git\" <<'EOF'\n"
               '#!/bin/bash\nexec /usr/bin/git "$@"\nEOF\n'
               "chmod +x \"%s/pb/git\"\nexit 0\n" % (self.t, self.t, self.t))
        # sudo-Attrappe: als Nicht-root ruft install.sh "sudo apt-get"; das echte sudo nimmt seinen
        # eigenen secure_path und würde das ECHTE apt-get starten (Systemänderung!)
        sudo = '#!/bin/bash\nexec "$@"\n'
        pb = kuratierter_pfad(self.t, exclude={"git", "apt-get", "sudo"},
                              fakes={"apt-get": apt, "sudo": sudo})
        target = self.t + "/clau-target"
        r = subprocess.run(["bash", REPO + "/install.sh"], cwd=self.t,
                           env=self.env(pb, CLAU_TARGET_DIR=target),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-1200:])
        self.assertTrue(os.path.exists(self.t + "/apt.log"), "apt-get-Attrappe wurde nicht aufgerufen")
        self.assertIn("git", self.lies(self.t + "/apt.log"))
        self.assertTrue(os.path.exists(target + "/clau.sh"), "Repo wurde nicht geklont")

    def test_ohne_paketverwaltung_fehler(self):
        pb = kuratierter_pfad(self.t, exclude={"git", "apt-get", "dnf", "pacman", "zypper", "apk", "brew", "sudo"})
        r = subprocess.run(["bash", REPO + "/install.sh"], cwd=self.t,
                           env=self.env(pb, CLAU_TARGET_DIR=self.t + "/x"),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("git", (r.stdout + r.stderr))


class AlteCpu(Basis):
    def cpuinfo(self, flags):
        f = tempfile.NamedTemporaryFile("w", suffix=".cpuinfo", delete=False)
        f.write("processor\t: 0\nflags\t\t: %s\n" % flags)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_ueberspringt_claude_opencode(self):
        pb = kuratierter_pfad(self.t)
        # Attrappen für die Installer: würden sie aufgerufen, legen sie eine Markierung ab
        curl = "#!/bin/bash\ntouch \"%s/curl.gerufen\"; exit 1\n" % self.t
        npm = "#!/bin/bash\ntouch \"%s/npm.gerufen\"; exit 1\n" % self.t
        pb = kuratierter_pfad(self.t, fakes={"curl": curl, "npm": npm})
        r = self.install_self(pb, CLAU_CPUINFO=self.cpuinfo("fpu sse2 ssse3 cx16"))
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("SSE4.2", r.stderr)
        self.assertIn("Qode", r.stderr)
        self.assertFalse(os.path.exists(self.t + "/curl.gerufen"), "curl-Installer wurde aufgerufen")
        self.assertFalse(os.path.exists(self.t + "/npm.gerufen"), "npm-Installer wurde aufgerufen")


class EnsureNanoOhnePip(Basis):
    def test_kein_pip_fehlermeldung(self):
        # kein pip3, kein uv, kein pip in der venv; ohne Terminal wird nicht gefragt.
        # CLAU_OFFLINE=0, sonst bricht _ensure_nano vor der pip-Prüfung ab.
        pb = kuratierter_pfad(self.t, exclude={"pip3", "uv"})
        r = subprocess.run(["bash", "-c",
                            'set -uo pipefail\n'
                            'CLAU_DIR="%s"\n'
                            'CLAU_NANO_NAME=Qode\n'
                            '_is_windows() { return 1; }\n'
                            '_have() { command -v "$1" >/dev/null 2>&1; }\n'
                            '_frage_jn() { return 1; }\n'
                            + self._funktion("_ensure_nano") + "\n"
                            '_ensure_nano; echo "RC=$?"'],
                           cwd=self.t, env=self.env(pb, CLAU_OFFLINE="0"), stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=120)
        out = r.stdout + r.stderr
        self.assertIn("kein pip für die venv", out)
        self.assertIn("RC=1", out)

    def _funktion(self, name):
        with open(REPO + "/clau.sh", encoding="utf-8") as f:
            src = f.read().splitlines()
        i = next(n for n, z in enumerate(src) if z.startswith(name + "() {"))
        j = next(n for n in range(i, len(src)) if src[n] == "}")
        return "\n".join(src[i:j + 1])


class AdresseErgaenzen(Basis):
    def test_ip_wird_zu_url(self):
        master, slave = pty.openpty()
        # „j“ für „Trotzdem speichern?“: die Test-Adresse antwortet nie (netzunabhängig)
        os.write(master, b"203.0.113.7\nj\n")
        e = self.env(kuratierter_pfad(self.t))
        r = subprocess.run(["bash", REPO + "/clau.sh", "--setup-endpoints"],
                           stdin=slave, stdout=slave, stderr=slave, cwd=self.t, env=e, timeout=60)
        os.close(slave)
        self.assertEqual(r.returncode, 0)
        os.close(master)
        glob = self.t + "/.config/clau/clau.conf"
        self.assertIn('OWL_BASE_URL="http://203.0.113.7:7077"', self.lies(glob))


if __name__ == "__main__":
    unittest.main(verbosity=2)
