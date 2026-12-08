#!/usr/bin/env python3
"""Eigenes Second Brain je Plugin: CLAU_BRAIN_DIR lenkt Eingang (raw) und Wiki um; ohne bleibt brain/.
Wegwerf-Ordner, kein Netz. Aufruf: python3 tests/test_brain_ordner.py"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class BrainOrdner(unittest.TestCase):
    def lauf(self, code, **env):
        e = dict(os.environ, PYTHONPATH=REPO, **env)
        e.pop("CLAU_BRAIN_DIR", None) if "CLAU_BRAIN_DIR" not in env else None
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=e, timeout=60)

    def test_standard_unveraendert(self):
        r = self.lauf("import brain.ingang as i, brain.suche as s, brain.compile as c; print(i.RAW); print(s.WIKI); print(c.WIKI)")
        raw, wiki, cwiki = r.stdout.split()
        self.assertEqual(raw, os.path.join(REPO, "brain", "raw"))
        self.assertEqual(wiki, os.path.join(REPO, "brain", "wiki"))
        self.assertEqual(cwiki, wiki)

    def test_eigenes_brain(self):
        t = tempfile.mkdtemp(prefix="clau-brain3d.")
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        os.makedirs(os.path.join(t, "wiki"))
        with open(os.path.join(t, "wiki", "haftung.md"), "w") as f:
            f.write("---\ntitel: Erste Schicht haftet nicht\n---\nBett reinigen, Klebestift, z_offset prüfen.\n")
        code = ("from brain import ingang, suche; p = ingang.add_text('PETG haftet mit Klebestift', quelle='test'); "
                "print(p.startswith(%r)); print([t['titel'] for t in suche.suchen('Klebestift', n=3)])" % t)
        r = self.lauf(code, CLAU_BRAIN_DIR=t)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("True", r.stdout)                        # Rohdatei im eigenen Ordner
        self.assertIn("'haftung'", r.stdout)                  # Suche im eigenen Wiki
        self.assertFalse(os.path.exists(os.path.join(REPO, "brain", "wiki", "haftung.md")))


if __name__ == "__main__":
    unittest.main()
