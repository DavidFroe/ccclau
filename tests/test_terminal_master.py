#!/usr/bin/env python3
"""Master im normalen Terminal (ohne tmux): Erkennung beim Spawn, Baum mit virtuellem Master, Panel-Nummerierung.
Aufruf: python3 tests/test_terminal_master.py"""
import os, re, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import clau_fortschritt as cf  # noqa: E402
import clau_panel as cp  # noqa: E402

SH = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
FUNK = re.search(r"^_terminal_master_name\(\) \{.*?^\}", SH, re.S | re.M).group(0)


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-tm.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        alt = cf.TMUXDIR
        cf.TMUXDIR = self.t
        self.addCleanup(setattr, cf, "TMUXDIR", alt)
        # Fake-Master: eine Bash-Kopie, die "claude" heißt (comm = claude)
        self.claude = os.path.join(self.t, "claude")
        shutil.copy("/bin/bash", self.claude)

    def _lauf(self, skript):
        return subprocess.run([self.claude, "-c", skript], capture_output=True, text=True, timeout=20)

    def test_erkennt_claude_im_prozessbaum(self):
        r = self._lauf(FUNK + '\nbash -c \'' + FUNK.replace("'", "'\\''") + '\n_terminal_master_name\'; echo "master=$$"')
        m = re.search(r"clau-pid(\d+)", r.stdout)
        self.assertTrue(m, r.stdout + r.stderr)
        self.assertEqual(m.group(1), re.search(r"master=(\d+)", r.stdout).group(1))   # der claude-Prozess selbst

    def test_ohne_claude_kein_master(self):
        # Der Test läuft evtl. selbst unter einer echten claude-Sitzung: den Prüfprozess per Double-Fork abkoppeln (Vorfahre = init)
        aus = os.path.join(self.t, "aus.txt")
        skript = FUNK + "\n_terminal_master_name > " + aus + "; echo fertig >> " + aus
        if os.fork() == 0:
            os.setsid()
            if os.fork() == 0:
                subprocess.run(["bash", "-c", skript], stdout=subprocess.DEVNULL)
            os._exit(0)
        os.wait()
        import time
        for _ in range(100):
            if os.path.exists(aus) and "fertig" in open(aus).read():
                break
            time.sleep(0.1)
        self.assertEqual(open(aus).read().split("fertig")[0].strip(), "")

    def test_baum_setzt_lebenden_terminal_master_als_wurzel(self):
        p = subprocess.Popen([self.claude, "-c", "sleep 30; :"])   # kein exec-Ersatz, Prozess bleibt "claude"
        self.addCleanup(p.kill)
        master = "clau-pid%d" % p.pid
        for sub in ("clau-aaaaaaaa", "clau-bbbbbbbb"):
            open(os.path.join(self.t, sub + ".eltern"), "w").write(master + "\n")
        b = cf.baum2(["clau-aaaaaaaa", "clau-bbbbbbbb", "clau-cccccccc"])
        d = {x["tn"]: x for x in b}
        self.assertEqual(d[master]["tiefe"], 0)
        self.assertEqual(d[master]["kinder"], 2)
        self.assertEqual((d["clau-aaaaaaaa"]["tiefe"], d["clau-bbbbbbbb"]["tiefe"]), (1, 1))
        self.assertEqual(d["clau-cccccccc"]["tiefe"], 0)                      # fremder Master bleibt Wurzel
        namen = [x["tn"] for x in b]
        self.assertEqual(namen.index(master) + 1, namen.index("clau-aaaaaaaa"))  # Subs direkt unter dem Master

    def test_toter_terminal_master_wird_nicht_eingesetzt(self):
        open(os.path.join(self.t, "clau-aaaaaaaa.eltern"), "w").write("clau-pid999999\n")
        b = cf.baum2(["clau-aaaaaaaa"])
        self.assertEqual([(x["tn"], x["tiefe"]) for x in b], [("clau-aaaaaaaa", 0)])

    def test_pid_ohne_claude_zaehlt_nicht(self):
        p = subprocess.Popen(["sleep", "30"])                                    # lebt, ist aber kein claude
        self.addCleanup(p.kill)
        self.assertIsNone(cf.terminal_master_pid("clau-pid%d" % p.pid))

    def test_panel_nummeriert_nur_tmux_master(self):
        eint = [["T", "clau-m1", "0", "0", "laeuft", "master-eins", "10M", "60", "sonnet", "/x"],
                ["O", "-", "0", "0", "bereit", "Terminal (pid 5)", "10M", "60", "sonnet", "/y"],
                ["T", "clau-s1", "1", "0", "laeuft", "sub-a", "10M", "60", "owl:1", "/y"],
                ["T", "clau-s2", "1", "1", "laeuft", "sub-b", "10M", "60", "owl:1", "/y"],
                ["T", "clau-m2", "0", "0", "laeuft", "master-zwei", "10M", "60", "sonnet", "/z"]]
        z = cp.tabelle(eint, farbe=False, zusatz=lambda tn, zu="": ("", [], "", "", "", None))
        text = "\n".join(z)
        zeile = {n: next(l for l in z if n in l) for n in ("master-eins", "Terminal", "sub-a", "sub-b", "master-zwei")}
        self.assertRegex(zeile["master-eins"], r"^\s+1\s")
        self.assertRegex(zeile["Terminal"], r"^\s+-\s")
        self.assertRegex(zeile["master-zwei"], r"^\s+2\s")                       # nicht 3: die Terminal-Zeile zählt nicht
        self.assertIn("├─sub-a", text)
        self.assertIn("└─sub-b", text)

    def test_clau_sh_verdrahtet(self):
        self.assertIn('_el="$(_terminal_master_name)"', SH)
        self.assertIn("clau-pid", SH)
        self.assertIn('[[ "$tn" == clau-pid* ]]', SH)                             # spawn-list blendet ihn aus


if __name__ == "__main__":
    unittest.main()
