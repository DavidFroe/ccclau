#!/usr/bin/env python3
"""clau <Nr> setzt die Session sofort fort (kein Aktionsmenü); CLAU_SESSION_MENUE=1 bringt das Menü zurück. Aufruf: python3 tests/test_session_direkt.py"""
import os, re, subprocess, tempfile, unittest

CLAU = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "clau.sh")
SRC = open(CLAU, encoding="utf-8").read()


def funktion(name):
    m = re.search(r"^%s\(\) \{\n.*?^\}\n" % re.escape(name), SRC, re.S | re.M)
    return m.group(0)


class Direkt(unittest.TestCase):
    def lauf(self, direkt, tmux=0):
        code = "\n".join([
            funktion("_session_menu"),
            "load_config(){ :; }; _session_preselect(){ :; }; _tmux_running(){ return %d; }" % (0 if tmux else 1),
            '_tmux_wrap(){ echo "WRAP $*"; }; run_resume_id(){ echo "RESUME $1"; }',
            "_claude_projects_dir(){ echo /x; }; _project_hash_for(){ echo h; }; _flush_input(){ :; }",
            'SA_DIREKT=%s; unset TMUX' % ("1" if direkt else ""),
            "_session_menu $'m\\x1fx\\x1fSID1\\x1f0\\x1fname\\x1fmod\\x1fprev\\x1f0\\x1fclaude' < /dev/null",
        ])
        r = subprocess.run(["bash", "-c", code], capture_output=True, text=True, timeout=30)
        return r.stdout

    def test_direkt_setzt_fort_ohne_menue(self):
        out = self.lauf(True)
        self.assertIn("RESUME SID1", out)
        self.assertNotIn("Weiterarbeiten", out)
        self.assertNotIn("Auswahl [", out)

    def test_direkt_haengt_sich_an_laufende_tmux_an(self):
        out = self.lauf(True, tmux=1)
        self.assertIn("WRAP resume SID1 name", out)
        self.assertIn("RESUME SID1", out)

    def test_ohne_direkt_bleibt_das_menue(self):
        self.assertIn("Weiterarbeiten", self.lauf(False))

    def test_verdrahtung(self):
        self.assertIn('[[ "${CLAU_SESSION_MENUE:-0}" == "1" ]] || SA_DIREKT=1', SRC)
        self.assertIn("clau 7                          Session 7 sofort fortsetzen", SRC)


if __name__ == "__main__":
    unittest.main()
