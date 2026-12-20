#!/usr/bin/env python3
"""Plugins aus eigenen Git-Repos: add/list/update/remove, Vertrag, Dedup.   Aufruf: python3 tests/test_plugin_repos.py

Ohne Netz, Wegwerf-HOME, CLAU_PLUGINS_USER im Wegwerf-Ordner. Ein lokales Git-Repo wird
aus einem kleinen Test-Plugin gebaut und per Pfad bzw. file:// installiert.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGINS = os.path.join(REPO, "plugins.py")
# Das KiCad-Plugin lebt im eigenen Repo (clau-plugin-kicad); für die Tests reicht ein
# kleines Plugin mit demselben Namen/Schalter.
KICAD_JSON = {"name": "kicad", "titel": "KiCad (Test)", "schalter": "CLAU_KICAD", "standard": "0",
              "mcp": "kicad_mcp.py", "konfig": ["CLAU_KICAD_DIR"]}


def git(*arg, cwd):
    """git mit fester Identität (Test-Env hat evtl. kein user.name/email)."""
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *arg],
                          cwd=cwd, capture_output=True, text=True)


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-plugrepo.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.user = self.t + "/user"      # CLAU_PLUGINS_USER (Ziel für add)
        self.built = self.t + "/built"    # CLAU_PLUGINS_DIR (eingebaut, kontrolliert)
        os.makedirs(self.user)
        os.makedirs(self.built)
        self.env = dict(os.environ,
                        HOME=self.t,
                        CLAU_PLUGINS_USER=self.user,
                        CLAU_PLUGINS_DIR=self.built)

    def aufruf(self, *arg, stdin=subprocess.DEVNULL):
        r = subprocess.run([sys.executable, PLUGINS, *arg], env=self.env,
                           capture_output=True, text=True, timeout=60, stdin=stdin)
        return r.returncode, r.stdout, r.stderr

    def head(self, ordner):
        return git("rev-parse", "HEAD", cwd=ordner).stdout.strip()

    def kicad_repo(self, sub):
        """Lokales Git-Repo mit einem kleinen kicad-Plugin (ein Commit)."""
        src = self.t + "/src/" + sub
        os.makedirs(src)
        with open(os.path.join(src, "plugin.json"), "w") as f:
            json.dump(KICAD_JSON, f)
        with open(os.path.join(src, "kicad_mcp.py"), "w") as f:
            f.write("# Test-Attrappe\n")
        git("init", "-q", cwd=src)
        git("add", "-A", cwd=src)
        git("commit", "-qm", "v1", cwd=src)
        return src

    def commit_mehr(self, src, msg="v2"):
        """Neuen Commit ins Quell-Repo schreiben (für Update-Test)."""
        with open(os.path.join(src, "NOTIZ.txt"), "a") as f:
            f.write(msg + "\n")
        git("add", "-A", cwd=src)
        git("commit", "-qm", msg, cwd=src)

    def eingebautes_anlegen(self, name, mcp="eb_mcp.py"):
        """Minimal-Plugin im eingebauten Ort (für Dedup-Test)."""
        o = self.built + "/" + name
        os.makedirs(o, exist_ok=True)
        with open(os.path.join(o, mcp), "w") as f:
            f.write("#!/usr/bin/env python3\n")
        with open(os.path.join(o, "plugin.json"), "w") as f:
            json.dump({"name": name, "titel": name, "schalter": "CLAU_" + name.upper(),
                       "standard": "0", "mcp": mcp, "konfig": []}, f)
        return o


class Installieren(Basis):
    def test_add_pfad_und_list_mit_commit(self):
        src = self.kicad_repo("a")
        commit = self.head(src)
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        self.assertTrue(os.path.isdir(self.user + "/kicad"))
        # repo-list zeigt es als benutzer mit Herkunft + Commit
        rc, aus, err = self.aufruf("repo-list")
        self.assertEqual(rc, 0, err)
        self.assertIn("kicad", aus)
        self.assertIn("[benutzer]", aus)
        self.assertIn(commit[:8], aus)

    def test_add_file_url(self):
        src = self.kicad_repo("b")
        url = "file://" + src
        rc, aus, err = self.aufruf("add", url, "--yes")
        self.assertEqual(rc, 0, err)
        self.assertTrue(os.path.isfile(self.user + "/kicad/kicad_mcp.py"))

    def test_server_liefert_pfad_im_benutzerordner(self):
        self.kicad_repo("c")
        rc, aus, err = self.aufruf("add", self.t + "/src/c", "--yes")
        self.assertEqual(rc, 0, err)
        # kein eingebautes kicad → das Benutzer-Plugin wird eingebunden
        rc, aus, err = self.aufruf("server", "kicad", "CLAU_KICAD=1")
        self.assertEqual(rc, 0, err)
        d = json.loads(aus)
        self.assertTrue(d["args"][0].startswith(self.user + os.sep), d["args"][0])
        self.assertTrue(d["args"][0].endswith("kicad_mcp.py"))


class UpdateTest(Basis):
    def test_update_neuer_commit(self):
        src = self.kicad_repo("d")
        alt = self.head(src)
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        self.commit_mehr(src)
        neu = self.head(src)
        self.assertNotEqual(alt, neu)
        rc, aus, err = self.aufruf("update", "kicad")
        self.assertEqual(rc, 0, err)
        self.assertIn(alt[:8], aus)
        self.assertIn(neu[:8], aus)
        # Installiertes Repo ist nun auf dem neuen Commit
        self.assertEqual(self.head(self.user + "/kicad"), neu)

    def test_update_vertrag_kaputt_zuruecksetzen(self):
        src = self.kicad_repo("e")
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        alt = self.head(self.user + "/kicad")
        # neuen Commit mit kaputtem Vertrag (mcp zeigt nach oben)
        with open(os.path.join(src, "plugin.json"), "w") as f:
            json.dump({"name": "kicad", "titel": "t", "schalter": "CLAU_KICAD",
                       "standard": "0", "mcp": "../evil.py", "konfig": []}, f)
        git("add", "-A", cwd=src)
        git("commit", "-qm", "kaputt", cwd=src)
        rc, aus, err = self.aufruf("update", "kicad")
        self.assertEqual(rc, 0, err)
        # zurück auf den alten (gültigen) Commit
        self.assertEqual(self.head(self.user + "/kicad"), alt)


class VertragAblehnen(Basis):
    def _repo_mit_json(self, sub, d):
        src = self.t + "/src/" + sub
        os.makedirs(src)
        with open(os.path.join(src, "foo_mcp.py"), "w") as f:
            f.write("#!/usr/bin/env python3\n")
        with open(os.path.join(src, "plugin.json"), "w") as f:
            json.dump(d, f)
        git("init", "-q", cwd=src)
        git("add", "-A", cwd=src)
        git("commit", "-qm", "c", cwd=src)
        return src

    def test_mcp_punkt_punkt_wird_abgelehnt(self):
        src = self._repo_mit_json("x1", {"name": "evil", "titel": "t", "schalter": "CLAU_EVIL",
                                         "standard": "0", "mcp": "../../evil.py", "konfig": []})
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 1, aus)
        self.assertFalse(os.path.exists(self.user + "/evil"))
        self.assertFalse(os.path.exists(self.user + "/kicad"))

    def test_falscher_name_wird_abgelehnt(self):
        src = self._repo_mit_json("x2", {"name": "Bad Name!", "titel": "t", "schalter": "CLAU_BAD",
                                         "standard": "0", "mcp": "foo_mcp.py", "konfig": []})
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 1, aus)
        self.assertFalse(os.path.exists(self.user + "/Bad Name!"))

    def test_kein_plugin_json_wird_abgelehnt(self):
        src = self.t + "/src/x3"
        os.makedirs(src)
        with open(os.path.join(src, "foo_mcp.py"), "w") as f:
            f.write("#!/usr/bin/env python3\n")
        git("init", "-q", cwd=src)
        git("add", "-A", cwd=src)
        git("commit", "-qm", "c", cwd=src)
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 1, aus)
        self.assertEqual(os.listdir(self.user), [])

    def test_list_zeigt_fehlende_anforderung(self):
        cfg = self.t + "/cfg"
        os.makedirs(cfg + "/clau")
        with open(cfg + "/clau/system.json", "w") as f:
            json.dump({"merkmale": {"docker": False, "sse4_2": True}}, f)
        env = dict(self.env, XDG_CONFIG_HOME=cfg, CLAU_PLUGINS_DIR=os.path.join(REPO, "plugins"))
        r = subprocess.run([sys.executable, PLUGINS, "repo-list"], env=env, capture_output=True, text=True, timeout=60)
        zeile = [z for z in r.stdout.splitlines() if z.startswith("picogk")][0]
        self.assertIn("fehlt: docker", zeile)

    def test_quelle_als_git_option_wird_nicht_ausgefuehrt(self):
        marker = self.t + "/angriff"
        rc, aus, err = self.aufruf("add", "--upload-pack=touch " + marker, "--yes")
        self.assertNotEqual(rc, 0)
        self.assertFalse(os.path.exists(marker))
        rc, aus, err = self.aufruf("add", "ext::sh -c touch% " + marker, "--yes")
        self.assertNotEqual(rc, 0)
        self.assertFalse(os.path.exists(marker))


class Bestaetigung(Basis):
    def test_ohne_yes_und_ohne_terminal_keine_installation(self):
        src = self.kicad_repo("y")
        rc, aus, err = self.aufruf("add", src)   # kein --yes, stdin=DEVNULL (kein TTY)
        self.assertEqual(rc, 1, aus)
        self.assertFalse(os.path.exists(self.user + "/kicad"))
        self.assertIn("nur mit --yes", err)


class Entfernen(Basis):
    def test_remove_nur_benutzer_plugins(self):
        src = self.kicad_repo("z")
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        self.assertTrue(os.path.isdir(self.user + "/kicad"))
        # eingebauten kicad anlegen → remove kicad darf ihn NICHT löschen
        self.eingebautes_anlegen("kicad")
        rc, aus, err = self.aufruf("remove", "kicad", "--yes")
        self.assertEqual(rc, 0, err)
        self.assertFalse(os.path.exists(self.user + "/kicad"))
        self.assertTrue(os.path.isdir(self.built + "/kicad"))

    def test_remove_unbekannt_fehlschlag(self):
        rc, aus, err = self.aufruf("remove", "ghost", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("eingebaute", err)


class Dedup(Basis):
    def test_eingebautes_gewinnt_bei_namensgleichheit(self):
        self.eingebautes_anlegen("kicad")
        src = self.kicad_repo("dup")
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        # list: kicad nur einmal, der eingebaute Titel/Schalter
        rc, aus, err = self.aufruf("list")
        self.assertEqual(rc, 0, err)
        zeilen = [z for z in aus.strip().splitlines() if z.split("\t")[0] == "kicad"]
        self.assertEqual(len(zeilen), 1)
        self.assertIn("eingebautes gewinnt", err)
        # server kicad → eingebauter Pfad
        rc, aus, err = self.aufruf("server", "kicad", "CLAU_KICAD=1")
        d = json.loads(aus)
        self.assertTrue(d["args"][0].startswith(self.built + os.sep), d["args"][0])


class Robust(Basis):
    """Git-Installation stabil: fehlendes git, Kurzname, SSH→HTTPS, LF, schreibgeschütztes Löschen."""

    def _modul(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("plugins_t", PLUGINS)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_ohne_git_klare_meldung_kein_absturz(self):
        src = self.kicad_repo("r1")
        leer = self.t + "/leer"
        os.makedirs(leer)
        self.env["PATH"] = leer          # kein git im Suchpfad
        r = subprocess.run([sys.executable, PLUGINS, "add", src, "--yes"], env=self.env,
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 1)
        self.assertIn("git wurde nicht gefunden", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse(os.path.exists(self.user + "/kicad"))

    def test_kurzname_im_katalog(self):
        m = self._modul()
        self.assertEqual(m._quelle_aufloesen("kicad"), m.KATALOG["kicad"])
        self.assertTrue(m.KATALOG["kicad"].startswith("https://"))
        self.assertEqual(m._quelle_aufloesen("/irgendein/pfad"), "/irgendein/pfad")

    def test_https_alternative_fuer_github_ssh(self):
        m = self._modul()
        self.assertEqual(m._https_alternative("git@github.com:A/b.git"), "https://github.com/A/b.git")
        self.assertEqual(m._https_alternative("ssh://git@github.com/A/b"), "https://github.com/A/b.git")
        self.assertIsNone(m._https_alternative("https://example.org/x.git"))
        self.assertIsNone(m._https_alternative("/tmp/pfad"))

    def test_ssh_ohne_schluessel_faellt_auf_https_zurueck(self):
        m = self._modul()
        aufrufe = []

        def falsch(args, timeout=300, cwd=None):
            aufrufe.append(args[-2])
            if args[-2].startswith("git@"):
                return 128, "git@github.com: Permission denied (publickey)."
            return 0, ""
        m._git_run = falsch
        rc, err = m._klonen("git@github.com:A/b.git", self.t + "/z")
        self.assertEqual(rc, 0)
        self.assertEqual(aufrufe, ["git@github.com:A/b.git", "https://github.com/A/b.git"])

    def test_klon_behaelt_lf(self):
        src = self.kicad_repo("r2")
        with open(src + "/skript.sh", "wb") as f:
            f.write(b"#!/bin/sh\necho hi\n")
        git("add", "-A", cwd=src)
        git("commit", "-qm", "sh", cwd=src)
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        with open(self.user + "/kicad/skript.sh", "rb") as f:
            self.assertNotIn(b"\r", f.read())

    def test_entfernen_schreibgeschuetzt(self):
        src = self.kicad_repo("r3")
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        for wurzel, _d, dateien in os.walk(self.user + "/kicad/.git"):
            for n in dateien:
                os.chmod(os.path.join(wurzel, n), 0o444)
        rc, aus, err = self.aufruf("remove", "kicad", "--yes")
        self.assertEqual(rc, 0, err)
        self.assertFalse(os.path.exists(self.user + "/kicad"))

    def test_keine_zwischenordner_uebrig(self):
        src = self.kicad_repo("r4")
        self.aufruf("add", src, "--yes")
        self.aufruf("add", self.t + "/gibt-es-nicht", "--yes")
        reste = [n for n in os.listdir(self.t) if n.startswith(".clau-plugin-add.")]
        self.assertEqual(reste, [])

    def test_update_fehler_gibt_rueckgabewert_1(self):
        src = self.kicad_repo("r5")
        rc, aus, err = self.aufruf("add", src, "--yes")
        self.assertEqual(rc, 0, err)
        shutil.rmtree(src)               # Quelle weg → pull scheitert
        rc, aus, err = self.aufruf("update", "kicad")
        self.assertEqual(rc, 1)
        self.assertIn("fehlgeschlagen", err)

    def test_github_https_zuerst_per_ssh_dann_https(self):
        m = self._modul()
        aufrufe = []

        def fake(args, timeout=300, cwd=None, ssh=False):
            aufrufe.append(ssh)
            return (128, "Permission denied (publickey)") if ssh else (0, "")
        m._git_run1 = fake
        rc, _ = m._git_run(["clone", "--depth", "1", "--", "https://github.com/A/b.git", self.t + "/z"])
        self.assertEqual((rc, aufrufe), (0, [True, False]))            # erst SSH (scheitert), dann die HTTPS-Adresse
        aufrufe.clear()
        m._git_run1 = lambda args, timeout=300, cwd=None, ssh=False: (aufrufe.append(ssh), (0, ""))[1]
        m._git_run(["clone", "--", "https://github.com/A/b.git", self.t + "/y"])
        self.assertEqual(aufrufe, [True])                                # SSH klappt: kein zweiter Versuch
        aufrufe.clear()
        m._git_run(["clone", "--", "https://example.org/x.git", self.t + "/w"])
        self.assertEqual(aufrufe, [False])                               # fremde Hosts: nie SSH

    def test_ssh_aufruf_hat_keine_abfrage_und_umschreibung(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugins.py"), encoding="utf-8").read()
        for teil in ("url.git@github.com:.insteadOf=https://github.com/", "GIT_TERMINAL_PROMPT", "BatchMode=yes -o ConnectTimeout=10"):
            self.assertIn(teil, src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
