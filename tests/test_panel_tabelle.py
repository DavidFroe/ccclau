#!/usr/bin/env python3
"""Panel-Tabelle (clau_panel.py): Masternummer, Subs ohne Nummer, durchgehende Baumlinie, Farben, Status aus den Stufen,
Beenden eines Masters samt Subs. Aufruf: python3 tests/test_panel_tabelle.py"""
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import clau_panel as P  # noqa: E402

SRC = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
KEIN = ("", [], "", "")


def eintraege():
    return [["T", "clau-a", "0", "0", "fertig", "katzenspiel", "141M", "1900", "sonnet", "/root"],
            ["T", "clau-b", "1", "0", "fertig", "hausauswahl-A", "94M", "1800", "owl:129", "/x/hausauswahl"],
            ["T", "clau-c", "1", "1", "arbeitet", "gmserver-B", "164M", "1700", "owl:144", "/y"],
            ["T", "clau-d", "0", "0", "arbeitet", "cccclau master", "700M", "450000", "sonnet", "/root/ccclau"]]


ZUS = {"clau-b": ("wartet auf Freigabe", ["Stufe A/2 ▓▓░░░░░░ 20%", "▶ A Haustuer – arbeitet", "○ B Meldung – offen"], "", ""),
       "clau-c": ("arbeitet", ["Stufe B/3 ▓▓▓░░░░░ 42%", "✓ A Kern", "○ C Doku – offen"], "", "↻ Schleife 9×")}
z = lambda tn, zustand="": ZUS.get(tn, KEIN)    # noqa: E731


def ohne_farbe(zeilen):
    return [re.sub(r"\033\[[0-9;]*m", "", x) for x in zeilen]


class Tabelle(unittest.TestCase):
    def setUp(self):
        self.t = P.tabelle(eintraege(), False, z)

    def test_nummern_nur_bei_mastern(self):
        self.assertTrue(re.match(r"\s+1\s+katzenspiel", self.t[1]))
        self.assertTrue(re.match(r"\s+2\s+cccclau master", self.t[-1]))
        for zl in self.t[2:-1]:
            self.assertFalse(re.match(r"\s+\d+\s", zl), zl)                    # Subs und Stufenzeilen ohne Nummer

    def test_baumlinie_durchgehend_und_endpunkt_am_namen(self):
        self.assertIn("├─hausauswahl-A", self.t[2])                           # Linienende direkt am Namen, kein Leerzeichen
        self.assertIn("├─gmserver-B", self.t[6])
        for zl in self.t[3:6]:
            self.assertEqual(zl.strip()[0], "│", zl)                           # Stufenzeilen des ersten Subs: Linie läuft weiter
        self.assertEqual(self.t[-2].strip()[0], "└", self.t[-2])               # letzte Zeile des Blocks schließt mit └
        self.assertTrue(self.t[-1].lstrip().startswith("2"))                    # direkt darunter beginnt Master 2

    def test_status_aus_stufe_und_schleife(self):
        self.assertIn("wartet auf Freigabe", self.t[2])                        # nicht 'fertig'
        self.assertIn("arbeitet · ↻ Schleife 9×", self.t[6])
        self.assertIn("fertig", self.t[1])

    def test_sub_ohne_stufen_endet_mit_corner_am_namen(self):
        t = P.tabelle([eintraege()[0], ["T", "clau-s", "1", "1", "arbeitet", "hausauswahl-A", "94M", "1800", "owl:129", "/x"]], False,
                      lambda tn, zu="": KEIN)
        self.assertIn("└─hausauswahl-A", t[2])

    def test_farben_an_und_aus(self):
        f = P.tabelle(eintraege(), True, z)
        self.assertEqual(ohne_farbe(f), self.t)                                # Farben ändern keinen sichtbaren Text
        g = P.tabelle([["T", "clau-q", "0", "0", "arbeitet", "q", "10M", "60", "x", "/"]], True, z)
        self.assertIn("\033[32marbeitet", g[1])                                 # arbeitet = grün
        self.assertIn("\033[33mwartet auf Freigabe", f[2])                      # wartet = gelb
        self.assertIn("\033[31marbeitet · ↻", f[6])                               # Schleife = rot
        self.assertIn("\033[31m5d05h", f[-1])                                   # sehr alt = rot
        self.assertIn("\033[31m700M", f[-1])                                    # ≥ 600M = rot
        self.assertIn("\033[32m141M", f[1])
        self.assertNotIn("\033[", "\n".join(self.t))

    def test_no_color_umgebung(self):
        env = dict(os.environ, NO_COLOR="1")
        eing = "\n".join("\t".join(e) for e in eintraege()) + "\n"
        r = subprocess.run([sys.executable, REPO + "/clau_panel.py"], input=eing, capture_output=True, text=True, env=env, timeout=60)
        self.assertNotIn("\033[", r.stdout)
        self.assertIn("katzenspiel", r.stdout)
        r = subprocess.run([sys.executable, REPO + "/clau_panel.py"], input=eing, capture_output=True, text=True, timeout=60,
                           env={k: v for k, v in os.environ.items() if k != "NO_COLOR"})
        self.assertIn("\033[", r.stdout)

    def test_ohne_tmux_und_pi_zeilen(self):
        e = eintraege()[:1] + [["H", "ohne tmux:"], ["O", "-", "0", "0", "bereit", "email (terminal, pid 5)", "116M", "3000", "claude", "/h"],
                               ["P", "-", "0", "0", "laeuft", "pi: auftrag (ab12)", "50M", "60", "owl:141", "/p"]]
        t = P.tabelle(e, False, z)
        self.assertEqual(t[2].strip(), "ohne tmux:")
        self.assertTrue(re.match(r"\s+-\s+email", t[3]))                        # nicht nummeriert
        self.assertTrue(re.match(r"\s+-\s+pi: auftrag", t[4]))

    def test_dauer_und_leere_eingabe(self):
        self.assertEqual((P.dauer(59), P.dauer(3 * 3600 + 120), P.dauer(90000)), ("0m", "3h02m", "1d01h"))
        self.assertEqual(len(P.tabelle([], False, z)), 1)                       # nur die Kopfzeile
        t = P.tabelle([["T", "clau-x", "0", "0", "?", "x", "-", "-", "", ""]], False, z)
        self.assertIn(" - ", t[1] + " ")                                        # unbekannte Zeit → '-'

    def test_gesamtzeit_ersetzt_sitzungsalter_und_stufenzeit_rot_ab_einer_stunde(self):
        e = [["T", "clau-b", "1", "1", "arbeitet", "gmserver-C", "145M", "360", "owl:144", "/y"]]
        zl = ["Stufe C/3 ▓▓▓▓▓░░░ 68%", "✓ A Kern [12m] – fertig", "✓ B Http [1h05m] – fertig", "▶ C Doku [25m] – arbeitet"]
        zus = lambda tn, zu="": ("arbeitet", zl, "", "", "", 4100)                       # noqa: E731
        t = P.tabelle(e, False, zus)
        self.assertIn("1h08m", t[1])                                                     # Auftrag: 4100 s, nicht die 360 s der Sitzung
        self.assertNotIn(" 6m ", t[1])
        f = P.tabelle(e, True, zus)
        self.assertNotIn("\033[31m[12m]", f[3])                                         # unter einer Stunde: nicht rot
        self.assertIn("\033[31m[1h05m]", f[4])                                          # ab einer Stunde: rot
        self.assertIn("\033[0m\033[32m", f[4])                                         # danach wieder die Zeilenfarbe
        self.assertEqual(ohne_farbe(f), t[:1] + ohne_farbe(f)[1:])
        self.assertEqual(ohne_farbe(f), P.tabelle(e, False, zus))

    def test_phase_und_tempo_im_status(self):
        e = [["T", "clau-q", "0", "0", "arbeitet", "q", "10M", "60", "x", "/"],
             ["T", "clau-r", "0", "0", "fertig", "r", "10M", "60", "x", "/"]]
        zus = {"clau-q": ("", [], "", "streamt 340T 17/s"), "clau-r": ("", [], "", "")}
        t = P.tabelle(e, False, lambda tn, zu="": zus[tn])
        self.assertIn("arbeitet · streamt 340T 17/s", t[1])
        self.assertNotIn("·", t[2])                                             # ohne Phase kein loser Trenner
        k = P.tabelle(e, True, lambda tn, zu="": zus[tn])
        self.assertIn("\033[32marbeitet · streamt 340T 17/s", k[1])               # ganze Statuszelle in Statusfarbe

    def test_fortschritt_spalte_nur_wenn_vorhanden(self):
        e = [["T", "clau-q", "0", "0", "arbeitet", "q", "10M", "60", "x", "/"]]
        mit = P.tabelle(e, False, lambda tn, zu="": ("", [], "", "", "▓▓░░░░░░ 40% (Text)"))
        self.assertIn("Fortschritt", mit[0])
        self.assertIn("▓▓░░░░░░ 40% (Text)", mit[1])
        ohne = P.tabelle(e, False, lambda tn, zu="": KEIN)
        self.assertNotIn("Fortschritt", ohne[0])

    def test_phase_text_liest_proxy_status(self):
        import clau_phase
        o = (clau_phase.alle_status, clau_phase.phasen, clau_phase.queue_info, clau_phase.text, clau_phase.tempo, clau_phase.tempo_text)
        import clau_fortschritt as cf
        of = cf.finde
        clau_phase.alle_status = lambda: {"abcd1234-0000": {"zustand": "streamt"}}
        clau_phase.queue_info = lambda: None
        clau_phase.phasen = lambda st, q: {"abcd1234-0000": ("streamt", 0)}
        clau_phase.text = lambda *a: "streamt"
        clau_phase.tempo = lambda d: (340, 17.0)
        clau_phase.tempo_text = lambda n, r: " 340T 17/s"
        cf.finde = lambda k: ("abcd1234-0000", "")
        P._PHASEN.clear()
        try:
            self.assertEqual(P.phase_text("clau-abcd1234"), "streamt 340T 17/s")
            clau_phase.text = lambda *a: "ruht"
            clau_phase.tempo_text = lambda n, r: ""
            self.assertEqual(P.phase_text("clau-abcd1234"), "")                  # ruhend → nichts
        finally:
            (clau_phase.alle_status, clau_phase.phasen, clau_phase.queue_info, clau_phase.text, clau_phase.tempo, clau_phase.tempo_text) = o
            cf.finde = of
            P._PHASEN.clear()

    def test_steht_nur_bei_laufenden(self):
        import clau_fortschritt as cf
        orig = cf.still_satz
        cf.still_satz = lambda tn: " ⏸ steht seit 53 min"
        P.phase_text = lambda tn: ""
        try:
            self.assertIn("steht 53 min", P.zusatz_status("clau-zz", "arbeitet")[3])
            self.assertEqual(P.zusatz_status("clau-zz", "fertig")[3], "")
            self.assertEqual(P.zusatz_status("clau-zz", "bereit")[3], "")
        finally:
            cf.still_satz = orig


class Beenden(unittest.TestCase):
    """_panel_kick_gruppe: Master + Subs, nie die eigene Sitzung. Eigener tmux-Server (TMUX_TMPDIR)."""
    FUNK = re.search(r"^_panel_kick_gruppe\(\) \{\n.*?^\}\n", SRC, re.S | re.M).group(0)

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="gk.", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": self.d, "TMUX_TMPDIR": self.d}
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))
        open(self.d + "/f.sh", "w").write(self.FUNK)

    def tm(self, *a):
        return subprocess.run(["tmux", *a], env=self.env, capture_output=True, text=True)

    def lebt(self, n):
        return self.tm("has-session", "-t", "=" + n).returncode == 0

    def kick(self, *namen):
        r = subprocess.run(["bash", "-c", "source %s/f.sh; _panel_kick_gruppe %s" % (self.d, " ".join(shlex.quote(n) for n in namen))],
                           env=self.env, capture_output=True, text=True, timeout=30)
        return r.stdout.strip()

    def test_master_mit_subs(self):
        for n in ("clau-m0000001", "clau-s0000001", "clau-s0000002", "clau-andere01"):
            self.tm("new-session", "-d", "-s", n, "sleep 300")
        a = self.kick("clau-m0000001", "clau-s0000001", "clau-s0000002")
        self.assertIn("✓ beendet: clau-m0000001 (+ 2 Sub)", a)
        self.assertEqual([self.lebt(n) for n in ("clau-m0000001", "clau-s0000001", "clau-s0000002", "clau-andere01")], [False, False, False, True])

    def test_ohne_subs_und_ungueltige_namen(self):
        self.tm("new-session", "-d", "-s", "clau-solo0001", "sleep 300")
        self.assertIn("✓ beendet: clau-solo0001", self.kick("clau-solo0001"))
        self.tm("new-session", "-d", "-s", "fremd", "sleep 300")
        self.assertIn("keine clau-Sitzung", self.kick("clau-m0000009", "fremd"))
        self.assertTrue(self.lebt("fremd"))

    def test_eigene_sitzung_schuetzt_die_ganze_gruppe(self):
        self.tm("new-session", "-d", "-s", "clau-sub00001", "sleep 300")
        aus = self.d + "/aus.txt"
        cmd = "source %s/f.sh; _panel_kick_gruppe clau-master01 clau-sub00001 > %s 2>&1" % (self.d, aus)
        self.tm("new-session", "-d", "-s", "clau-master01", "bash -c %s; sleep 20" % shlex.quote(cmd))
        import time
        for _ in range(60):
            if os.path.exists(aus) and open(aus).read().strip():
                break
            time.sleep(0.1)
        self.assertIn("in der dieses Panel läuft", open(aus).read())
        self.assertTrue(self.lebt("clau-master01") and self.lebt("clau-sub00001"))


class Verdrahtung(unittest.TestCase):
    def test_clau_sh(self):
        panel = SRC[SRC.index("choose_panel() {"):SRC.index("_spawn_list() {")]
        self.assertIn("clau_panel.py", panel)
        self.assertIn('${mast[$((k-1))]', panel)                                # Nummerntaste → Master
        self.assertIn("_panel_kick_gruppe", panel)
        self.assertNotIn("beenden? [j/N]", panel)
        self.assertIn("samt", panel)
        subprocess.run(["bash", "-n", REPO + "/clau.sh"], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=1)
