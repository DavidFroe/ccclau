#!/usr/bin/env python3
"""Stufenarbeit (stufen.py, stufen_mcp.py): Attrappen statt Modell und tmux. Aufruf: python3 tests/test_stufen.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
T = tempfile.mkdtemp(prefix="stufen.", dir="/tmp")
for _k in ("TMUX", "TMUX_PANE"):          # nie ins echte Terminal tippen (A2A-Ping)
    os.environ.pop(_k, None)
os.environ.update(CLAU_STUFEN_DIR=T + "/job", XDG_CACHE_HOME=T + "/cache", CLAU_A2A_DIR=T + "/a2a", HOME=T, CLAU_A2A_PING="0")
import stufen  # noqa: E402
import a2a_store  # noqa: E402


def plan(**kw):
    d = {"ziel": "Demo", "stufen": [
        {"id": "A", "titel": "Erste", "auftrag": "tu A", "pruefung": "true", "frist_min": 0.02},
        {"id": "B", "titel": "Zweite", "auftrag": "tu B", "pruefung": "true", "frist_min": 0.02},
        {"id": "C", "titel": "Dritte", "auftrag": "tu C", "pruefung": "true", "frist_min": 0.02}]}
    d.update(kw)
    return d


class Basis(unittest.TestCase):
    def setUp(self):
        self.o = tempfile.mkdtemp(dir=T)
        os.environ["CLAU_STUFEN_TAKT"] = "0.02"

    def neu(self, p=None, **kw):
        return stufen.neuer_job(stufen.plan_pruefen(p or plan()), "demo", self.o, master="master", **kw)

    def fertig(self, job, sid, zus="ok", **kw):
        return stufen.stufe_fertig(job, sid, zus, ["x.py"], takt=0.01, **kw)

    def lauf(self, job, starts, **kw):
        l = stufen.Lauf(job, starten=lambda s, p: starts(s, p), lebt=lambda tn: True, beenden=lambda tn: None,
                        melden=lambda *a: None, still=lambda tn: None, **kw)
        return l


class Plan(Basis):
    def test_standardwerte_und_grenzen(self):
        p = stufen.plan_pruefen({"stufen": [{"id": "A", "auftrag": "x"}]})
        self.assertEqual((p["max_auto"], p["stufen"][0]["frist_min"], p["stufen"][0]["auto_weiter"]), (3, 5.0, False))   # ohne Prüftor: nicht auto
        self.assertTrue(stufen.plan_pruefen({"stufen": [{"id": "A", "auftrag": "x", "pruefung": "true"}]})["stufen"][0]["auto_weiter"])
        self.assertTrue(stufen.plan_pruefen({"stufen": [{"id": "A", "auftrag": "x", "auto_weiter": True}]})["stufen"][0]["auto_weiter"])
        for schlecht in ({}, {"stufen": []}, {"stufen": [{"id": "A"}]}, {"stufen": [{"id": "A!", "auftrag": "x"}]},
                         {"stufen": [{"id": "A", "auftrag": "x"}, {"id": "A", "auftrag": "y"}]},
                         {"stufen": [{"id": "A", "auftrag": "x", "frist_min": 999}]}, {"max_auto": 99, "stufen": [{"id": "A", "auftrag": "x"}]}):
            with self.assertRaises(stufen.StufenFehler):
                stufen.plan_pruefen(schlecht)

    def test_sub_sieht_nur_aktuelle_stufe(self):
        job = self.neu()
        s = stufen.laden(job)
        pr = stufen.stufen_prompt(s)
        self.assertIn("tu A", pr)
        self.assertNotIn("tu B", pr)
        self.assertNotIn("tu C", pr)
        self.assertIn("Nicht committen", pr)


class Fertig(Basis):
    def test_gruen_ohne_reaktion_geht_automatisch_weiter(self):
        job = self.neu()
        txt, bad = self.fertig(job, "A", "A erledigt")
        self.assertFalse(bad)
        self.assertIn("auto-weiter nach 0.02 min", txt)
        self.assertEqual(stufen.laden(job)["auto_folge"], 1)
        self.assertIn("auto-weiter", open(stufen._pfad(job, "log.txt")).read())

    def test_rot_keine_weiterfahrt(self):
        p = plan()
        p["stufen"][0]["pruefung"] = "echo kaputt; exit 3"
        job = self.neu(p)
        txt, bad = self.fertig(job, "A")
        self.assertIn("Prüfung rot", txt)
        self.assertIn("kaputt", txt)
        s = stufen.laden(job)
        self.assertEqual(s["stufen"]["A"]["zustand"], "rot")
        self.assertEqual(s["auto_folge"], 0)
        self.assertEqual(stufen.status(job)["zustand"], "rot")

    def test_ohne_pruefung_nur_bei_ausdruecklichem_auto(self):
        p = {"stufen": [{"id": "A", "auftrag": "x", "frist_min": 0.02}]}
        job = self.neu(p)
        self.assertTrue(stufen.laden(job)["plan"]["stufen"][0]["auto_weiter"] is False)
        r = {}
        t = threading.Thread(target=lambda: r.update(v=self.fertig(job, "A")))
        t.start()
        time.sleep(0.5)
        self.assertTrue(t.is_alive())                       # wartet, geht NICHT von selbst weiter
        stufen.signal(job, "weiter")
        t.join(5)
        self.assertIn("Freigegeben vom Master", r["v"][0])

    def test_master_weiter_korrigiere_stopp(self):
        p = plan()
        for st in p["stufen"]:
            st["frist_min"] = 5
        job = self.neu(p)
        r = {}
        t = threading.Thread(target=lambda: r.update(v=self.fertig(job, "A")))
        t.start()
        time.sleep(0.3)
        self.assertEqual(stufen.status(job)["zustand"].startswith("auto-weiter in"), True)
        stufen.signal(job, "korrigiere", "bitte Datei y.py auch")
        t.join(5)
        self.assertIn("korrigiere: bitte Datei y.py auch", r["v"][0])
        self.assertEqual(stufen.laden(job)["stufen"]["A"]["zustand"], "arbeitet")
        t = threading.Thread(target=lambda: r.update(v=self.fertig(job, "A")))
        t.start()
        time.sleep(0.3)
        stufen.signal(job, "stopp")
        t.join(5)
        self.assertIn("angehalten", r["v"][0])
        self.assertEqual(stufen.laden(job)["zustand"], "angehalten")
        with self.assertRaises(stufen.StufenFehler):
            stufen.signal(job, "weiter")                    # nach dem Stopp nichts mehr

    def test_max_auto_dann_pflichtfreigabe(self):
        job = self.neu(plan(max_auto=1))
        self.assertIn("auto-weiter", self.fertig(job, "A")[0])
        l = self.lauf(job, lambda s, p: "clau-aaaaaaaa")
        l.tick(); l.tick()                                   # Stufe B starten
        s = stufen.laden(job)
        self.assertEqual(s["aktuell"], 1)
        r = {}
        t = threading.Thread(target=lambda: r.update(v=self.fertig(job, "B")))
        t.start()
        time.sleep(0.5)
        self.assertTrue(t.is_alive())                        # Limit erreicht: wartet auf den Master
        self.assertEqual(stufen.status(job)["zustand"], "wartet auf Freigabe")
        stufen.signal(job, "weiter")
        t.join(5)

    def test_auto_aus_wartet_unbegrenzt(self):
        job = self.neu()
        stufen.auto_setzen(job, True)
        r = {}
        t = threading.Thread(target=lambda: r.update(v=self.fertig(job, "A")))
        t.start()
        time.sleep(0.5)
        self.assertTrue(t.is_alive())
        stufen.signal(job, "weiter")
        t.join(5)

    def test_falsche_stufe_und_ende(self):
        job = self.neu()
        self.assertTrue(self.fertig(job, "B")[1])
        self.assertTrue(stufen.stufe_fertig("deadbeef", "A", "x")[1])


class Aufsicht(Basis):
    def test_ablauf_drei_stufen_mit_frischem_kontext_und_uebergabe(self):
        job = self.neu()
        prompts = []

        def starten(s, p):
            prompts.append(p)
            return "clau-0000000%d" % len(prompts)
        l = self.lauf(job, starten)
        for _ in range(3):
            l.tick()                                          # startet Stufe
            self.fertig(job, stufen.laden(job)["plan"]["stufen"][stufen.laden(job)["aktuell"]]["id"], "Ergebnis %d" % len(prompts))
            l.tick()                                          # erkennt freigegeben → nächste
        l.tick()
        s = stufen.laden(job)
        self.assertEqual(s["zustand"], "fertig")
        self.assertEqual(len(prompts), 3)                     # je Stufe eine NEUE Sitzung
        self.assertIn("tu B", prompts[1]); self.assertNotIn("tu A", prompts[1].split("## Auftrag dieser Stufe")[1])
        self.assertIn("Stufe A (Erste): Ergebnis 1", prompts[1])    # Übergabe: erledigte Stufen mit Ergebnis
        self.assertIn("x.py", prompts[1])
        self.assertTrue(os.path.exists(self.o + "/.clau-stufen/uebergabe.md"))
        self.assertIn("Stufe B", open(self.o + "/.clau-stufen/uebergabe.md").read())

    def test_haenger_neustart_mit_uebergabe(self):
        job = self.neu()
        starts = []
        beendet = []
        stillstand = {"m": None}
        l = stufen.Lauf(job, starten=lambda s, p: (starts.append(p), "clau-0000000%d" % len(starts))[1], lebt=lambda tn: True,
                        beenden=lambda tn: (beendet.append(tn), stillstand.update(m=None)), melden=lambda *a: None,
                        still=lambda tn: stillstand["m"])
        l.tick()
        self.assertEqual(len(starts), 1)
        l.tick()
        self.assertEqual(len(starts), 1)                      # kein Hänger: nichts passiert
        stillstand["m"] = 25                                  # 25 min ohne Token
        l.tick()
        self.assertEqual(beendet, ["clau-00000001"])
        l.tick()
        self.assertEqual(len(starts), 2)
        self.assertIn("hing 25 min ohne Token", starts[1])
        self.assertIn("Übergabe", starts[1])
        self.assertEqual(stufen.laden(job)["neustarts"], 1)

    def test_kaltstart_wartet_laenger_und_neustart_wird_gemeldet(self):
        job = self.neu()
        starts, beendet, meldungen = [], [], []
        z = {"m": None, "kalt": True}
        l = stufen.Lauf(job, starten=lambda s, p: (starts.append(p), "clau-0000000%d" % len(starts))[1], lebt=lambda tn: True,
                        beenden=lambda tn: beendet.append(tn), melden=lambda *a: meldungen.append(a),
                        still=lambda tn: z["m"], kalt=lambda tn: z["kalt"])
        l.tick()
        z["m"] = 25                                           # 25 min still, aber Kaltstart: Grenze 20 x 3 = 60 min
        l.tick()
        self.assertEqual(beendet, [])
        z["m"] = 61
        l.tick()
        self.assertEqual(beendet, ["clau-00000001"])
        self.assertTrue(any("Schweigen seit 61 min" in a[2] for a in meldungen))   # Master erfaehrt es sofort
        self.assertEqual(len(starts), 2)                      # Neustart beendet und startet im selben Durchlauf
        z.update(m=25, kalt=False)                            # warmes Modell: schon 20 min reichen
        l.tick()
        self.assertEqual(beendet, ["clau-00000001", "clau-00000002"])

    def test_slot_voll_bricht_nicht_ab(self):
        job = self.neu()
        def voll(s, p):
            raise stufen.SlotVoll("Modell voll")
        l = stufen.Lauf(job, starten=voll, lebt=lambda tn: True, beenden=lambda tn: None, melden=lambda *a: None, still=lambda tn: None)
        self.assertTrue(l.tick())
        self.assertEqual(stufen.laden(job)["zustand"], "laeuft")     # wartet, statt "abgebrochen"

    def test_meldung_ohne_a2a_empfaenger_geht_an_eltern_sitzung(self):
        job = self.neu(eltern="clau-pid4242")
        os.environ["XDG_CACHE_HOME"] = self.o + "/cache"
        import spawn_notify
        gemeldet = []
        alt = spawn_notify.ablegen
        spawn_notify.ablegen = lambda m, t, **k: gemeldet.append((m, t))
        try:
            stufen.a2a_melden("stufen-demo", "gibtsnicht", "AUFTRAG ABGEBROCHEN: Gesamtzeit")
        finally:
            spawn_notify.ablegen = alt
        self.assertEqual(len(gemeldet), 1)
        self.assertEqual(gemeldet[0][0], "clau-pid4242")
        self.assertIn("Auftrag demo", gemeldet[0][1])

    def test_beendete_auftraege_werden_gelistet(self):
        job = self.neu()
        stufen.aendern(job, lambda x: x.update(zustand="abgebrochen"))
        self.assertTrue(any(z.startswith("demo\tABGEBROCHEN\t") for z in stufen.beendete_auftraege()))

    def test_zu_viele_neustarts_brechen_ab(self):
        job = self.neu(plan(max_neustarts=1))
        n = {"i": 0}
        l = stufen.Lauf(job, starten=lambda s, p: (n.update(i=n["i"] + 1), "clau-0000000%d" % n["i"])[1], lebt=lambda tn: False,
                        beenden=lambda tn: None, melden=lambda *a: None, still=lambda tn: None)
        for _ in range(8):
            if not l.tick():
                break
        self.assertEqual(stufen.laden(job)["zustand"], "abgebrochen")

    def test_stopp_beendet_sitzung_und_lauf(self):
        job = self.neu()
        beendet = []
        l = stufen.Lauf(job, starten=lambda s, p: "clau-00000001", lebt=lambda tn: True, beenden=beendet.append,
                        melden=lambda *a: None, still=lambda tn: None)
        l.tick()
        r = {}
        t = threading.Thread(target=lambda: r.update(v=self.fertig(job, "A")))
        t.start(); time.sleep(0.3)
        stufen.signal(job, "stopp"); t.join(5)
        self.assertFalse(l.tick())
        self.assertIn("clau-00000001", beendet)
        self.assertEqual(stufen.laden(job)["zustand"], "angehalten")

    def test_gesamtzeit_limit(self):
        job = self.neu(plan(gesamt_min=1))
        l = stufen.Lauf(job, jetzt=lambda: time.time() + 3600, starten=lambda s, p: "clau-00000001", lebt=lambda tn: True,
                        beenden=lambda tn: None, melden=lambda *a: None, still=lambda tn: None)
        self.assertFalse(l.tick())
        self.assertEqual(stufen.laden(job)["zustand"], "abgebrochen")

    def test_hinweis_fuer_panel(self):
        job = self.neu()
        aendern = lambda x: x.update(tn="clau-11111111")
        stufen.aendern(job, aendern)
        self.assertIn("Stufe A/3", stufen.hinweis("clau-11111111"))
        self.assertIn("(auto)", stufen.hinweis("clau-11111111"))
        stufen.aendern(job, lambda x: x["stufen"]["A"].update(zustand="wartet", t=time.time() - 192, auto=False, frist_bis=None))
        self.assertIn("wartet auf Freigabe 3:", stufen.hinweis("clau-11111111"))
        self.assertEqual(stufen.hinweis("clau-22222222"), "")


class Starten(Basis):
    def test_starten_ruft_clau_spawn_mit_stufenoptionen(self):
        fake = self.o + "/fakeclau.sh"
        open(fake, "w").write('#!/bin/bash\nprintf "%s\\n" "$@" > "$FAKE_ARGS"\necho "✓ Gestartet: x"\necho "  tmux:    clau-abcdef12   →  tmux attach"\n')
        os.chmod(fake, 0o755)
        os.environ["FAKE_ARGS"] = self.o + "/args.txt"
        os.environ["CLAU_STUFEN_CLAU"] = fake
        try:
            job = self.neu(modell="owl:141", effort="low", extra=["--sparsam"], eltern="clau-master01")
            tn = stufen._starten(stufen.laden(job), "PROMPT")
        finally:
            os.environ.pop("CLAU_STUFEN_CLAU")
        self.assertEqual(tn, "clau-abcdef12")
        a = open(self.o + "/args.txt").read().split("\n")
        for x in ("--spawn", "-m", "owl:141", "--effort", "low", "--stufen-job", job, "--stufen-stufe", "A", "--eltern", "clau-master01", "--sparsam", "PROMPT"):
            self.assertIn(x, a)

    def test_start_fehler_bricht_auftrag_ab(self):
        job = self.neu()
        l = stufen.Lauf(job, starten=lambda s, p: (_ for _ in ()).throw(stufen.StufenFehler("kein tmux")), lebt=lambda tn: True,
                        beenden=lambda tn: None, melden=lambda *a: None, still=lambda tn: None)
        self.assertFalse(l.tick())
        self.assertEqual(stufen.laden(job)["zustand"], "abgebrochen")


class Gesamt(Basis):
    def test_gesamtfortschritt_und_todo_pflicht(self):
        job = self.neu()
        stufen.aendern(job, lambda x: x.update(tn="clau-33333333"))
        self.assertEqual(stufen.gesamt_prozent(stufen.laden(job)), 0)
        self.assertIn("0%", stufen.hinweis("clau-33333333"))
        stufen.aendern(job, lambda x: x["stufen"]["A"].update(zustand="wartet", t=time.time()))
        self.assertEqual(stufen.gesamt_prozent(stufen.laden(job)), 33)          # Stufe A von 3 fertig gemeldet
        stufen.aendern(job, lambda x: x.update(aktuell=2))
        stufen.aendern(job, lambda x: x["stufen"]["C"].update(zustand="wartet", t=time.time()))
        self.assertEqual(stufen.gesamt_prozent(stufen.laden(job)), 100)
        self.assertIn("TodoWrite", stufen.stufen_prompt(stufen.laden(job)))


class Zeilen(Basis):
    def test_stufen_als_einzelzeilen(self):
        job = self.neu()
        self.assertEqual(stufen.zeilen("clau-44444444"), [])                  # gehört zu keinem Auftrag
        stufen.aendern(job, lambda x: x.update(tn="clau-44444444"))
        z = stufen.zeilen("clau-44444444")
        self.assertEqual(len(z), 4)                                           # Kopf + A, B, C
        self.assertTrue(z[1].startswith("▶ A Erste"))
        self.assertTrue(z[2].startswith("○ B") and z[3].startswith("○ C"))
        stufen.aendern(job, lambda x: (x["stufen"]["A"].update(zustand="freigegeben", zusammenfassung="A gebaut\nzweite Zeile"),
                                       x.update(aktuell=1)))
        stufen.aendern(job, lambda x: x["stufen"]["B"].update(zustand="wartet", t=time.time(), auto=True))
        z = stufen.zeilen("clau-44444444")
        self.assertIn("✓ A Erste – fertig: A gebaut", z[1])
        self.assertNotIn("zweite Zeile", z[1])
        self.assertIn("⏸ B", z[2])
        self.assertIn("auto-weiter", z[2])
        self.assertTrue(z[0].startswith("Stufe B/3"))


class Countdown(Basis):
    def test_balken_schrumpft_und_zaehlt_runter(self):
        st = {"frist_min": 5}
        e = lambda rest: {"auto": True, "frist_bis": 1000 + rest, "t": 1000 - (300 - rest)}    # noqa: E731
        t = [stufen.warte_text(e(r), st, jetzt=1000) for r in (300, 150, 30, 0)]
        self.assertIn("▓▓▓▓▓▓▓▓ 5:00 bis auto-weiter", t[0])
        self.assertIn("▓▓▓▓░░░░ 2:30 bis auto-weiter", t[1])
        self.assertIn("▓░░░░░░░ 0:30", t[2])
        self.assertIn("░░░░░░░░ 0:00", t[3])
        blocks = [x.count("▓") for x in t]
        self.assertEqual(blocks, sorted(blocks, reverse=True))                  # nur kleiner werdend

    def test_ohne_auto_zaehlt_die_wartezeit_hoch(self):
        self.assertIn("wartet auf Freigabe seit 3:12", stufen.warte_text({"auto": False, "t": 800}, {"frist_min": 5}, jetzt=992))
        self.assertIn("seit 0:00", stufen.warte_text({"auto": False}, {"frist_min": 5}, jetzt=5))

    def test_zeilen_und_status_im_panel(self):
        job = self.neu()
        stufen.aendern(job, lambda x: x.update(tn="clau-55555555"))
        n = time.time()
        stufen.aendern(job, lambda x: x["stufen"]["A"].update(zustand="wartet", t=n, auto=True, frist_bis=n + 120))
        self.assertRegex(stufen.zeilen("clau-55555555")[1], r"wartet auf Freigabe [▓░]{8} [12]:\d\d bis auto-weiter")
        self.assertRegex(stufen.panel_info("clau-55555555")[0], r"auto-weiter in [12]:\d\d")


class Stufenzeit(Basis):
    def test_dauer_formate_und_stehenbleiben(self):
        self.assertEqual((stufen.dauer_kurz(59), stufen.dauer_kurz(725), stufen.dauer_kurz(3900), stufen.dauer_kurz(90000)), ("0m", "12m", "1h05m", "1d01h"))
        self.assertIsNone(stufen.stufen_dauer({}))                                       # keine Startzeit → keine Anzeige
        self.assertEqual(stufen.stufen_dauer({"start": 100, "ende": 460}, jetzt=99999), 360)   # beendet: Zeit bleibt stehen
        self.assertEqual(stufen.stufen_dauer({"start": 100}, jetzt=700), 600)                  # läuft: bis jetzt

    def test_start_einmalig_ende_bei_fertigmeldung_korrektur_nimmt_ende_zurueck(self):
        job = self.neu(plan(max_auto=0))
        starts = []
        l = stufen.Lauf(job, starten=lambda s, p: (starts.append(1), "clau-0000000%d" % len(starts))[1], lebt=lambda tn: True,
                        beenden=lambda tn: None, melden=lambda *a: None, still=lambda tn: None, schleife=lambda tn: None)
        l.tick()
        a = stufen.laden(job)["stufen"]["A"]
        self.assertIn("start", a)
        start = a["start"]
        r = {}
        t = threading.Thread(target=lambda: r.update(v=self.fertig(job, "A")))
        t.start(); time.sleep(0.3)
        a = stufen.laden(job)["stufen"]["A"]
        self.assertEqual(a["start"], start)                                              # Start bleibt
        self.assertIn("ende", a)                                                         # Ende = Fertigmeldung
        stufen.signal(job, "korrigiere", "nochmal"); t.join(5)
        self.assertNotIn("ende", stufen.laden(job)["stufen"]["A"])                       # Korrektur: Stufe läuft weiter
        self.assertEqual(stufen.laden(job)["stufen"]["A"]["start"], start)

    def test_zeilen_zeigen_zeit_und_gesamtzeit(self):
        job = self.neu()
        stufen.aendern(job, lambda x: x.update(tn="clau-66666666", start=time.time() - 4000))
        n = time.time()
        stufen.aendern(job, lambda x: (x["stufen"]["A"].update(zustand="freigegeben", start=n - 3900, ende=n - 3900 + 725),
                                       x["stufen"]["B"].update(zustand="arbeitet", start=n - 600), x.update(aktuell=1)))
        z = stufen.zeilen("clau-66666666")
        self.assertIn("A Erste [12m] – fertig", z[1])                                   # abgeschlossen: 12m bleiben stehen
        self.assertRegex(z[2], r"B Zweite \[(9|10)m\] – arbeitet")
        self.assertNotIn("[", z[3])                                                      # C noch nicht gestartet: keine Zeit
        self.assertTrue(4000 <= stufen.laufzeit("clau-66666666") < 4010)
        self.assertIsNone(stufen.laufzeit("clau-77777777"))


class Mcp(Basis):
    def rufe(self, job, zeilen):
        env = dict(os.environ, CLAU_STUFEN_JOB=job) if job else {k: v for k, v in os.environ.items() if k != "CLAU_STUFEN_JOB"}
        r = subprocess.run([sys.executable, os.path.join(REPO, "stufen_mcp.py")], input="\n".join(json.dumps(z) for z in zeilen) + "\n",
                           capture_output=True, text=True, env=env, timeout=30)
        return [json.loads(x) for x in r.stdout.splitlines()]

    def test_ohne_job_keine_werkzeuge(self):
        a = self.rufe("", [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
        self.assertEqual(a[0]["result"]["tools"], [])

    def test_stufe_fertig_per_mcp(self):
        job = self.neu()
        a = self.rufe(job, [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                             "params": {"name": "stufe_fertig", "arguments": {"stufe": "A", "zusammenfassung": "fertig A", "dateien": ["a.py"]}}}])
        self.assertEqual(a[0]["result"]["tools"][0]["name"], "stufe_fertig")
        self.assertIn("auto-weiter", a[1]["result"]["content"][0]["text"])

    def test_master_werkzeuge_in_a2a_mcp(self):
        import a2a_mcp
        namen = [t[0] for t in a2a_mcp.TOOLS]
        for n in ("stufen_status", "stufe_freigeben", "stufe_korrigieren", "stufe_stopp", "stufen_auto"):
            self.assertIn(n, namen)
        job = self.neu()
        txt, bad = a2a_mcp.run("stufen_status", {"name": "demo"})
        self.assertFalse(bad)
        self.assertIn('"stufe": "A"', txt)
        self.assertEqual(a2a_mcp.run("stufe_korrigieren", {"name": "demo"})[1], True)      # ohne Text: Fehler
        self.assertEqual(a2a_mcp.run("stufe_stopp", {"name": "gibtesnicht"})[1], True)
        self.assertFalse(a2a_mcp.run("stufe_freigeben", {"name": "demo"})[1])
        self.assertEqual(stufen.laden(job)["signal"]["art"], "weiter")


class Baum(unittest.TestCase):
    def test_baum_und_subagent_markierung(self):
        import clau_fortschritt as cf
        d = T + "/cache/clau/tmux"
        os.makedirs(d, exist_ok=True)
        cf.TMUXDIR = d
        open(d + "/clau-bbbbbbbb.eltern", "w").write("clau-aaaaaaaa\n")
        open(d + "/clau-cccccccc.eltern", "w").write("clau-bbbbbbbb\n")
        open(d + "/clau-dddddddd.eltern", "w").write("clau-dddddddd\n")     # Selbstverweis wird ignoriert
        open(d + "/clau-eeeeeeee.eltern", "w").write("clau-weg0000\n")      # Master existiert nicht → Wurzel
        b = cf.baum(["clau-aaaaaaaa", "clau-cccccccc", "clau-bbbbbbbb", "clau-dddddddd", "clau-eeeeeeee"])
        self.assertEqual(b, [("clau-aaaaaaaa", 0), ("clau-bbbbbbbb", 1), ("clau-cccccccc", 2), ("clau-dddddddd", 0), ("clau-eeeeeeee", 0)])
        open(d + "/clau-aaaaaaaa.eltern", "w").write("clau-cccccccc\n")    # Schleife A→C→B→A: keine Sitzung geht verloren
        self.assertEqual(sorted(n for n, _ in cf.baum(["clau-aaaaaaaa", "clau-bbbbbbbb", "clau-cccccccc"])),
                         ["clau-aaaaaaaa", "clau-bbbbbbbb", "clau-cccccccc"])

    def test_baum2_reihenfolge_letzt_kinder(self):
        import clau_fortschritt as cf
        d = T + "/cache/clau/tmux2"
        os.makedirs(d, exist_ok=True)
        cf.TMUXDIR = d
        for i, (kind, zeit) in enumerate((("clau-k3333333", 300), ("clau-k1111111", 100), ("clau-k2222222", 200))):
            open("%s/%s.eltern" % (d, kind), "w").write("clau-master01\n")
            os.utime("%s/%s.eltern" % (d, kind), (1000000 + zeit, 1000000 + zeit))
        b = cf.baum2(["clau-k3333333", "clau-andere01", "clau-master01", "clau-k1111111", "clau-k2222222"])
        self.assertEqual([x["tn"] for x in b], ["clau-andere01", "clau-master01", "clau-k1111111", "clau-k2222222", "clau-k3333333"])
        self.assertEqual([x["tiefe"] for x in b], [0, 0, 1, 1, 1])
        self.assertEqual([x["letzt"] for x in b], [False, False, False, False, True])      # nur das jüngste Kind bekommt └
        self.assertEqual(b[1]["kinder"], 3)
        self.assertEqual(b[0]["kinder"], 0)

    def test_titel_aus_verlauf(self):
        import clau_fortschritt as cf
        pd = T + "/proj/-x"
        os.makedirs(pd, exist_ok=True)
        open(pd + "/12345678-aaaa-bbbb-cccc-000000000000.jsonl", "w").write(
            '{"type":"custom-title","customTitle":"alt","sessionId":"x"}\n{"a":1}\n{"type":"custom-title","customTitle":"Katzen \\"Spiel\\"","sessionId":"x"}\n')
        cf.PROJ = T + "/proj"
        self.assertEqual(cf.titel("clau-12345678"), 'Katzen "Spiel"')
        self.assertEqual(cf.titel("clau-99999999"), "")


class Verdrahtung(unittest.TestCase):
    def test_clau_sh(self):
        src = open(REPO + "/clau.sh", encoding="utf-8").read()
        for s in ("--stufen) stufen_plan=", "--eltern) eltern=", "_stufen_server_json()", 'srv["stufen"]', "Sub: %s", "(${kinder[$tn]} Sub)", "LC_CTYPE=C.UTF-8",
                  'stufen.py" zeilen', "CLAU_STUFEN_JOB"):
            self.assertIn(s, src)
        subprocess.run(["bash", "-n", REPO + "/clau.sh"], check=True)


class Texte(unittest.TestCase):
    def test_panel_schluessel_in_allen_sprachen(self):
        import glob
        for f in glob.glob(REPO + "/locales/*.sh") + glob.glob(REPO + "/locales/*.json"):
            t = open(f, encoding="utf-8").read()
            for k in ("clau.panel.overlord", "clau.panel.kick", "clau.panel.keys"):
                self.assertIn(k, t, "%s fehlt in %s" % (k, os.path.basename(f)))


def tearDownModule():
    shutil.rmtree(T, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=1)
