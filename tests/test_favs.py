#!/usr/bin/env python3
"""Schnellauswahl im Modellmenü: _favs_aendern (+ - ^ = standard) und _favs_menu speichert global.
Wegwerf-HOME und -Projektordner. Aufruf: python3 tests/test_favs.py"""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LADEN = 'source <(sed -e "s#\\${BASH_SOURCE\\[0\\]}#%s/clau.sh#g" -e "/^load_config\\$/,\\$d" %s/clau.sh) 2>/dev/null; set +e; ' % (REPO, REPO)


class Favs(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-favs.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.proj = os.path.join(self.t, "proj")
        os.makedirs(self.proj)
        self.env = dict(os.environ, HOME=self.t, XDG_CONFIG_HOME=os.path.join(self.t, "config"),
                        XDG_CACHE_HOME=os.path.join(self.t, "cache"))
        self.env.pop("CLAU_MODEL_FAVS", None)

    def sh(self, befehl, eingabe=""):
        return subprocess.run(["bash", "-c", LADEN + befehl], input=eingabe, capture_output=True, text=True,
                              env=self.env, cwd=self.proj, timeout=60)

    def aendern(self, liste, e):
        r = self.sh('_favs_aendern "%s" "%s"; echo "rc=$?"' % (liste, e))
        return r.stdout.strip()

    def test_aendern(self):
        self.assertEqual(self.aendern("270 274", "+281 277 274"), "270 274 281 277\nrc=0")
        self.assertEqual(self.aendern("270 274 350 399", "-350 399"), "270 274\nrc=0")
        self.assertEqual(self.aendern("270 274 281", "^281"), "281 270 274\nrc=0")
        self.assertEqual(self.aendern("270", "=1 2 3"), "1 2 3\nrc=0")
        self.assertTrue(self.aendern("270", "standard").startswith("270 274 277 278 279 281"))
        self.assertEqual(self.aendern("270", "+a;rm"), "rc=1")
        self.assertEqual(self.aendern("270", "*281"), "rc=1")
        self.assertEqual(self.aendern("270", "+"), "rc=1")

    def test_menu_speichert_global(self):
        r = self.sh('load_config; _favs_menu; echo "jetzt=$CLAU_MODEL_FAVS"', "-350 351 382 399 513 120\n+282\n\n")
        self.assertIn("jetzt=270 274 277 278 279 281 141 137 129 142 282", r.stdout)
        with open(os.path.join(self.t, "config", "clau", "clau.conf")) as f:
            self.assertIn('CLAU_MODEL_FAVS="270 274 277 278 279 281 141 137 129 142 282"', f.read())
        r = self.sh('load_config; echo "neu geladen=$CLAU_MODEL_FAVS"')     # neuer Start liest es wieder
        self.assertIn("neu geladen=270 274 277 278 279 281 141 137 129 142 282", r.stdout)

    def test_alte_werkseinstellung_wird_ersetzt(self):
        with open(os.path.join(self.proj, ".clau.conf"), "w") as f:
            f.write('CLAU_MODEL_FAVS="120 350 351 41 42 46 382 399 45 513"\n')
        r = self.sh('load_config; echo "favs=$CLAU_MODEL_FAVS"')
        self.assertIn("favs=270 274 277 278 279 281", r.stdout)
        shutil.rmtree(os.path.join(self.t, "config"), ignore_errors=True)    # frischer Rechner
        with open(os.path.join(self.proj, ".clau.conf"), "w") as f:            # eigene Liste bleibt
            f.write('CLAU_MODEL_FAVS="41 42 45"\n')
        r = self.sh('load_config; echo "favs=$CLAU_MODEL_FAVS"')
        self.assertIn("favs=41 42 45", r.stdout)


if __name__ == "__main__":
    unittest.main()
