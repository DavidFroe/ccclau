#!/usr/bin/env python3
"""providers.save_config läuft auch dort, wo os.fchmod fehlt (Windows). Aufruf: python3 tests/test_windows_fchmod.py"""
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import providers  # noqa: E402


class T(unittest.TestCase):
    def test_ohne_fchmod(self):
        with tempfile.TemporaryDirectory() as t:
            pfad = os.path.join(t, "x", "anbieter.json")
            echt = getattr(os, "fchmod", None)
            if echt:
                del os.fchmod
            try:
                providers.save_config({"a": 1}, pfad)
            finally:
                if echt:
                    os.fchmod = echt
            self.assertEqual(json.load(open(pfad)), {"a": 1})

    def test_mit_fchmod_bleibt_600(self):
        if not hasattr(os, "fchmod"):
            self.skipTest("kein fchmod")
        with tempfile.TemporaryDirectory() as t:
            pfad = os.path.join(t, "anbieter.json")
            providers.save_config({"a": 1}, pfad)
            self.assertEqual(os.stat(pfad).st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
