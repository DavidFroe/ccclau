#!/usr/bin/env python3
"""Bot-Ports: fremd belegte Ports werden übersprungen, Startprüfung meldet ein sofortiges Ende. Aufruf: python3 tests/test_front_ports.py"""
import os, socket, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import front_instanz as F


class Ports(unittest.TestCase):
    def lauscher(self, port=0):
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port)); s.listen(1); self.addCleanup(s.close)
        return s.getsockname()[1]

    def test_port_frei_erkennt_belegten_port(self):
        p = self.lauscher()
        self.assertFalse(F.port_frei(p))
        s = socket.socket(); s.bind(("127.0.0.1", 0)); freier = s.getsockname()[1]; s.close()
        self.assertTrue(F.port_frei(freier))

    def test_freie_ports_ueberspringt_fremd_belegten_gateway_port(self):
        with mock.patch.object(F, "belegte_gateway_ports", lambda: set()), \
                mock.patch.object(F, "port_frei", lambda p: p not in (F.GW_BASIS,)):
            self.assertEqual(F.freie_ports(), (F.GW_BASIS + 1, F.WS_BASIS + 1))

    def test_freie_ports_ueberspringt_belegten_websocket_port(self):
        with mock.patch.object(F, "belegte_gateway_ports", lambda: set()), \
                mock.patch.object(F, "port_frei", lambda p: p != F.WS_BASIS):
            self.assertEqual(F.freie_ports(), (F.GW_BASIS + 1, F.WS_BASIS + 1))

    def test_ohne_zaehlt_eigener_port_nicht_als_vergeben(self):
        with mock.patch.object(F, "belegte_gateway_ports", lambda: {F.GW_BASIS}), mock.patch.object(F, "port_frei", lambda p: True):
            self.assertEqual(F.freie_ports(), (F.GW_BASIS + 1, F.WS_BASIS + 1))
            self.assertEqual(F.freie_ports(ohne=[F.GW_BASIS]), (F.GW_BASIS, F.WS_BASIS))

    def test_starten_verdrahtung(self):
        src = open(F.__file__, encoding="utf-8").read()
        for teil in ("ist von einem anderen Programm belegt", "bot.log", "gleich nach dem Start wieder beendet", "CLAU_BOT_STARTPRUEFUNG"):
            self.assertIn(teil, src)


if __name__ == "__main__":
    unittest.main()
