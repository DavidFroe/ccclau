#!/usr/bin/env python3
"""Schleifen-Erkennung (schleife.py) und ihre Eskalation: Hinweis (5), Sperre (8), Panel (8), Neustart im Stufenlauf (15).
Schwerpunkt: KEINE Fehlalarme (andere Ergebnisse, Änderungen dazwischen, Warte-Befehle, Ausnahmen). Aufruf: python3 tests/test_schleife.py"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
T = tempfile.mkdtemp(prefix="schl.", dir="/tmp")
for _k in ("TMUX", "TMUX_PANE"):
    os.environ.pop(_k, None)
os.environ.update(XDG_CACHE_HOME=T + "/cache", CLAU_SPARSAM_CONF=T + "/nix.json", HOME=T, CLAU_A2A_PING="0", CLAU_STUFEN_DIR=T + "/job")
os.environ.pop("CLAU_SCHLEIFE_MIN", None)
import schleife  # noqa: E402
import sparsam_hook as H  # noqa: E402
import stufen  # noqa: E402

_n = [0]


def verlauf(folge, name="v"):
    """folge = [(Werkzeug, Eingabe, Ergebnis), …] → jsonl-Datei wie bei Claude Code."""
    pfad = "%s/%s%d.jsonl" % (T, name, _n[0])
    _n[0] += 1
    with open(pfad, "w") as f:
        for i, (wz, eingabe, erg) in enumerate(folge):
            f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t%d" % i, "name": wz, "input": eingabe}]}}) + "\n")
            f.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": erg}]}}) + "\n")
    return pfad


G = ("Bash", {"command": "grep -n foo datei.html"}, "(no output)")


class Erkennung(unittest.TestCase):
    def test_schwelle_fuenf(self):
        self.assertIsNone(schleife.erkennen(verlauf([G] * 4)))
        r = schleife.erkennen(verlauf([G] * 5))
        self.assertEqual((r["n"], r["periode"], r["name"]), (5, 1, "Bash"))
        self.assertEqual(schleife.erkennen(verlauf([("Read", {"file_path": "x"}, "a")] + [G] * 77))["n"], 77)

    def test_nur_das_ende_zaehlt(self):
        self.assertIsNone(schleife.erkennen(verlauf([G] * 9 + [("Bash", {"command": "ls"}, "a b")])))     # Schleife ist längst vorbei

    def test_andere_ergebnisse_sind_keine_schleife(self):
        f = [("Bash", {"command": "pytest -x"}, "FAILED %d" % i) for i in range(12)]
        self.assertIsNone(schleife.erkennen(verlauf(f)))                        # gleicher Befehl, aber jedes Mal anderes Ergebnis
        self.assertIsNone(schleife.erkennen(verlauf([("Bash", {"command": "curl -s x/status"}, "bauen" if i < 11 else "fertig") for i in range(12)])[:0] or verlauf(
            [("Bash", {"command": "curl -s x/status"}, "bauen %d" % i) for i in range(12)])))

    def test_aenderung_dazwischen_unterbricht(self):
        f = []
        for i in range(8):
            f += [("Bash", {"command": "python3 test.py"}, "1 failed"), ("Edit", {"file_path": "a.py", "new_string": "v%d" % i}, "ok")]
        self.assertIsNone(schleife.erkennen(verlauf(f)))                        # Test – Korrektur – Test: Fortschritt, keine Schleife

    def test_warte_befehle_und_ausnahmen(self):
        for cmd in ("sleep 30; ls out", "while ! test -f x; do sleep 1; done", "tail -f build.log", "watch -n1 ls", "timeout 5 ping -c1 host"):
            self.assertIsNone(schleife.erkennen(verlauf([("Bash", {"command": cmd}, "nichts")] * 20)), cmd)
        for wz in ("TodoWrite", "ScheduleWakeup", "a2a_posteingang", "mcp__a2a__a2a_posteingang", "stufe_fertig"):
            self.assertIsNone(schleife.erkennen(verlauf([(wz, {"x": 1}, "leer")] * 20)), wz)

    def test_perioden_zwei_und_drei(self):
        a, b, c = G, ("Read", {"file_path": "x"}, "inhalt"), ("Bash", {"command": "ls"}, "q")
        r = schleife.erkennen(verlauf([a, b] * 4))
        self.assertEqual((r["periode"], r["n"]), (2, 8))
        self.assertIsNone(schleife.erkennen(verlauf([a, b] * 3)))               # nur 3 Wiederholungen: noch nichts
        r = schleife.erkennen(verlauf([a, b, c] * 4))
        self.assertEqual((r["periode"], r["n"]), (3, 12))

    def test_gleicher_befehl_anderes_ziel_ist_keine_schleife(self):
        f = [("Bash", {"command": "grep -n x f%d.py" % i}, "(no output)") for i in range(20)]
        self.assertIsNone(schleife.erkennen(verlauf(f)))

    def test_schwelle_per_umgebung_und_cache(self):
        p = verlauf([G] * 4)
        os.environ["CLAU_SCHLEIFE_MIN"] = "4"
        try:
            self.assertEqual(schleife.erkennen(p)["n"], 4)
        finally:
            os.environ.pop("CLAU_SCHLEIFE_MIN")
        self.assertIsNone(schleife.erkennen(p))                                  # Schlüssel enthält die Schwelle: kein veralteter Treffer
        with open(p, "a") as f:                                                  # Datei wächst → neu berechnen
            for i in range(10, 13):
                f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t%d" % i, "name": "Bash", "input": G[1]}]}}) + "\n")
                f.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": G[2]}]}}) + "\n")
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.assertEqual(schleife.erkennen(p)["n"], 7)

    def test_kaputte_dateien_machen_keinen_fehler(self):
        self.assertIsNone(schleife.erkennen(T + "/gibtesnicht.jsonl"))
        p = T + "/muell.jsonl"
        open(p, "w").write("kein json\n{\n[1,2]\n" + json.dumps({"message": {"content": "text"}}) + "\n")
        self.assertIsNone(schleife.erkennen(p))


class Hook(unittest.TestCase):
    def k(self):
        return H.konfig()

    def test_sperre_nur_fuer_identischen_aufruf_ab_acht(self):
        sid = "s1"
        d = {"session_id": sid, "tool_name": "Bash", "tool_input": G[1], "cwd": T}
        d["transcript_path"] = verlauf([G] * 7)
        self.assertIsNone(H.pre(d, self.k()))                                    # 7×: noch frei
        d["transcript_path"] = verlauf([G] * 8)
        a = H.pre(d, self.k())
        self.assertEqual(a["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("8×", a["hookSpecificOutput"]["permissionDecisionReason"])
        d2 = dict(d, tool_input={"command": "grep -n bar datei.html"})           # anderer Aufruf → nicht gesperrt
        self.assertIsNone(H.pre(d2, self.k()))
        d3 = dict(d, tool_name="Read", tool_input={"file_path": "x"})
        self.assertIsNone(H.pre(d3, self.k()))

    def test_sperre_gilt_fuer_jedes_werkzeug_und_ist_abschaltbar(self):
        g = ("Grep", {"pattern": "foo"}, "")
        d = {"session_id": "s2", "tool_name": "Grep", "tool_input": g[1], "transcript_path": verlauf([g] * 9)}
        self.assertEqual(H.pre(d, self.k())["hookSpecificOutput"]["permissionDecision"], "deny")
        k = self.k()
        k["schleife_sperre"] = 0
        self.assertIsNone(H.pre(d, k))

    def test_hinweis_bei_5_einmal_und_bei_12_noch_einmal(self):
        sid, aus = "s3", []
        for n in (4, 5, 6, 11, 12, 13):
            d = {"session_id": sid, "tool_name": "Bash", "tool_input": G[1], "transcript_path": verlauf([G] * n)}
            a = H.post(d, self.k())
            aus.append(bool(a and "wiederholst" in a["hookSpecificOutput"]["additionalContext"]))
        self.assertEqual(aus, [False, True, False, False, True, False])
        d = {"session_id": sid, "tool_name": "Bash", "tool_input": {}, "transcript_path": verlauf([G] * 3)}   # Schleife vorbei → Zähler zurück
        H.post(d, self.k())
        self.assertNotIn("schleife_gewarnt", H.stempel_lesen(sid))

    def test_settings_pre_matcher_alle(self):
        os.environ["XDG_CACHE_HOME"] = T + "/cache2"
        s = json.load(open(H.settings_schreiben()))
        self.assertEqual(s["hooks"]["PreToolUse"][0]["matcher"], "*")


class Anzeige(unittest.TestCase):
    def test_panel_ab_acht(self):
        import clau_fortschritt as cf
        for n, erwartet in ((5, None), (7, None), (8, 8), (30, 30)):
            pd = "%s/p%d/-x" % (T, n)
            os.makedirs(pd, exist_ok=True)
            with open(pd + "/aaaa%04d-0000-0000-0000-000000000000.jsonl" % n, "w") as f:
                for i in range(n):
                    f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t%d" % i, "name": "Bash", "input": G[1]}]}}) + "\n")
                    f.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": G[2]}]}}) + "\n")
            cf.PROJ = "%s/p%d" % (T, n)
            r = cf.schleife_info("clau-aaaa%04d" % n)
            self.assertEqual((r or {}).get("n"), erwartet, n)


class Stufenlauf(unittest.TestCase):
    def lauf(self, sl):
        plan = stufen.plan_pruefen({"stufen": [{"id": "A", "auftrag": "x", "pruefung": "true"}]})
        job = stufen.neuer_job(plan, "schl", T)
        starts, beendet = [], []
        l = stufen.Lauf(job, starten=lambda s, p: (starts.append(p), "clau-0000000%d" % len(starts))[1], lebt=lambda tn: True, beenden=beendet.append,
                        melden=lambda *a: None, still=lambda tn: None, schleife=sl)
        return job, l, starts, beendet

    def test_neustart_erst_ab_15(self):
        zustand = {"n": 14}
        job, l, starts, beendet = self.lauf(lambda tn: {"n": zustand["n"], "name": "Bash"} if zustand["n"] else None)
        l.tick(); l.tick()
        self.assertEqual((len(starts), beendet), (1, []))                        # 14 Wiederholungen: noch Geduld
        zustand["n"] = 15
        l.tick()
        self.assertEqual(beendet, ["clau-00000001"])
        zustand["n"] = 0
        l.tick()
        self.assertEqual(len(starts), 2)
        self.assertIn("steckte in einer Schleife (15× derselbe Aufruf Bash", starts[1])
        self.assertIn("anderen Ansatz", starts[1])

    def test_keine_schleife_kein_neustart(self):
        job, l, starts, beendet = self.lauf(lambda tn: None)
        for _ in range(4):
            l.tick()
        self.assertEqual((len(starts), beendet), (1, []))


class Verdrahtung(unittest.TestCase):
    def test_clau_sh_und_doku(self):
        src = open(REPO + "/clau.sh", encoding="utf-8").read()
        self.assertIn('clau_fortschritt.py" schleife "$tn"', src)
        self.assertTrue(os.path.exists(REPO + "/docs/SCHLEIFE.md"))


def tearDownModule():
    shutil.rmtree(T, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=1)
