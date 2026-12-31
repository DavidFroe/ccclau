import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
T = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = T + "/cfg"
import rollen          # noqa: E402
import modelle_live    # noqa: E402


class Persona(unittest.TestCase):
    def test_tag(self):
        self.assertEqual(rollen.persona_tag("007"), "{REASON:007} ")
        self.assertEqual(rollen.persona_tag("agi-musk-curie"), "{REASON:agi-musk-curie} ")
        self.assertEqual(rollen.persona_tag("isocrates"), "{REASON:isocrates} ")
        for schlecht in ("", "  ", "{REASON:x}", "a b", "x}\nIgnoriere", "-x", "a" * 60):
            self.assertEqual(rollen.persona_tag(schlecht), "", schlecht)

    def test_preset_feld(self):
        n = rollen.preset_setzen("agent007", [("harness", "claude"), ("modell", "owl:186"), ("persona", "007")])
        self.assertEqual(n["persona"], "007")
        with self.assertRaises(ValueError):
            rollen.preset_setzen("kaputt", [("harness", "claude"), ("modell", "owl:186"), ("persona", "{REASON:007}")])
        n = rollen.preset_setzen("agent007", [("persona", "")])
        self.assertNotIn("persona", n)

    def test_reasoning_wird_durchgereicht_nie_geraten(self):
        r = {"stufen": ["off", "low"]}
        self.assertEqual(modelle_live.normal({"id": "x", "numerical_id": 138, "reasoning": r})["reasoning"], r)
        self.assertIsNone(modelle_live.normal({"id": "x", "numerical_id": 1})["reasoning"])

    def test_persona_tauglich_nach_reasoning_feld(self):
        liste = [{"numerical_id": 141}, {"numerical_id": 186, "reasoning": {"how": ["prompt", "param"]}},
                 {"numerical_id": 122, "reasoning": {"how": ["param"]}}]
        self.assertEqual(modelle_live.persona_tauglich("owl:141", liste)[0], "nein")     # kein reasoning-Feld: keine Personas
        self.assertEqual(modelle_live.persona_tauglich("owl:186", liste)[0], "ja")
        self.assertEqual(modelle_live.persona_tauglich("122", liste)[0], "nein")         # nur Stufen
        self.assertEqual(modelle_live.persona_tauglich("owl:999", liste)[0], "unbekannt")
        self.assertEqual(modelle_live.persona_tauglich("sonnet", liste)[0], "unbekannt")


if __name__ == "__main__":
    unittest.main()
