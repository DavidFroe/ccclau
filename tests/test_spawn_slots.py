import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
T = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = T + "/cfg"
os.environ["XDG_CACHE_HOME"] = T + "/cache"
for k in ("TMUX", "TMUX_PANE"):
    os.environ.pop(k, None)
import rollen          # noqa: E402
import spawn_slots as sl    # noqa: E402


class Slots(unittest.TestCase):
    def setUp(self):
        self.akt = set()
        self.alt = (sl._aktiv, sl._lebt)
        sl._aktiv = lambda mid: set(self.akt)
        sl._lebt = lambda tn: True
        os.system("rm -rf %s/cache/clau/slots" % T)
        sl.setzen("owl:144", 0)

    def tearDown(self):
        sl._aktiv, sl._lebt = self.alt

    def test_ohne_limit_immer_frei(self):
        self.assertEqual(sl.nehmen("owl:144", "clau-aaaaaaaa")[0], 0)
        self.assertEqual(sl.nehmen("owl:144", "clau-bbbbbbbb")[0], 0)

    def test_modellvorgabe_ein_slot(self):
        sl.setzen("owl:144", 1)
        self.assertEqual(sl.limit("owl:144"), 1)
        self.assertEqual(sl.nehmen("owl:144", "clau-aaaaaaaa")[0], 0)
        rc, text = sl.nehmen("owl:144", "clau-bbbbbbbb")
        self.assertEqual(rc, 1)
        self.assertIn("voll", text)
        self.assertEqual(sl.nehmen("owl:141", "clau-cccccccc")[0], 0)      # anderes Modell unberuehrt
        self.assertEqual(sl.nehmen("owl:144", "clau-aaaaaaaa")[0], 0)      # derselbe Name darf erneut

    def test_aktive_anfrage_belegt_auch_ohne_reservierung(self):
        sl.setzen("owl:144", 1)
        self.akt = {"11111111"}
        self.assertEqual(sl.nehmen("owl:144", "clau-bbbbbbbb")[0], 1)
        self.akt = set()
        self.assertEqual(sl.nehmen("owl:144", "clau-bbbbbbbb")[0], 0)

    def test_preset_geht_vor_und_wartet(self):
        sl.setzen("owl:144", 1)
        rollen.preset_setzen("zwei", [("harness", "claude"), ("modell", "owl:144"), ("slots", "2")])
        self.assertEqual(sl.limit("owl:144", "zwei"), 2)
        self.assertEqual(sl.nehmen("owl:144", "clau-aaaaaaaa", "zwei")[0], 0)
        self.assertEqual(sl.nehmen("owl:144", "clau-bbbbbbbb", "zwei")[0], 0)
        self.assertEqual(sl.nehmen("owl:144", "clau-cccccccc", "zwei")[0], 1)

    def test_warten_bis_frei_und_zeitablauf(self):
        sl.setzen("owl:144", 1)
        sl.nehmen("owl:144", "clau-aaaaaaaa")
        t = {"x": 1000.0}
        def schlafe(s):
            t["x"] += 60
            if t["x"] > 1100:                  # nach 2 Takten wird die erste Sitzung ungueltig
                sl._lebt = lambda tn: False
        rc, _ = sl.nehmen("owl:144", "clau-bbbbbbbb", warten_min=10, takt=60, schlafe=schlafe, jetzt=lambda: t["x"])
        self.assertEqual(rc, 0)
        sl._lebt = lambda tn: True
        rc, text = sl.nehmen("owl:144", "clau-dddddddd", warten_min=1, takt=60, schlafe=lambda s: t.update(x=t["x"] + 61), jetzt=lambda: t["x"])
        self.assertEqual(rc, 2)

    def test_preset_slots_pruefung(self):
        with self.assertRaises(ValueError):
            rollen.preset_setzen("kaputt", [("harness", "claude"), ("modell", "owl:1"), ("slots", "viele")])


if __name__ == "__main__":
    unittest.main()
