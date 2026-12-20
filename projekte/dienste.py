"""Gemeinsame Schicht für Kommandozeile, Bot und spätere TUI (docs/PROJEKTE.md, Abschnitt Bedienung).

Eine Funktion je Aktion. Rückgabe ist immer ein JSON-taugliches dict mit `text` (fertiger deutscher
Satz oder Markdown-Liste), `daten` und bei Änderungen `abgleich` (Status aus abgleich.aendern).
Alle Änderungen laufen durch abgleich.aendern mit kurzer deutscher Commit-Nachricht ohne persönliche
Inhalte. Lesen holt vorher, aber höchstens einmal je 60 s, und geht auch ohne Netz.
"""
import datetime
import os
import re
import time

from projekte import Fehler, abgleich, daten_ordner, im_ordner, listen, schreiben, text_lesen
from projekte import prompt as prompt_bau
from projekte import projekt as projekt_ordner

TAGE_STANDARD = 7
LESE_FRIST = 60                                   # Sekunden zwischen zwei hol()-Aufrufen beim Lesen
LESE_MARKE = "clau-gelesen"                       # liegt im .git-Ordner, wird nie committet
LISTE_KENNUNG = {"a": "aufgaben", "w": "wuensche", "t": "kalender"}
LISTE_NAME = {"aufgaben": "Aufgabe", "wuensche": "Wunsch", "kalender": "Termin"}
GEMEINSAM = ("lage", "vorgaben")
KENNUNG_RE = re.compile(r"[a-z][a-z0-9]{4}")
_STATUS = {
    "ok": "",
    "unveraendert": "",
    "offline": "Kein Netz zur Gegenstelle: die Änderung ist hier gesichert und wird später geschoben.",
    "konflikt": "Die Gegenstelle hat einen Konflikt: die Änderung ist hier gesichert, bitte von Hand klären.",
    "nicht_privat": "Die Gegenstelle ist nicht privat: die Änderung bleibt hier und wird nicht geschoben.",
    "pruefung_offen": "Ob die Gegenstelle privat ist, war nicht feststellbar: die Änderung bleibt hier.",
    "ohne_remote": "Das Daten-Repo hat keine Gegenstelle: die Änderung bleibt hier.",
}
_WOCHENTAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_ID_ART = "Kennung erwartet: ein a, w oder t und vier Zeichen, zum Beispiel a7k3m."


# ---------------------------------------------------------------- Vorarbeiten

def _heute():
    return datetime.date.today().isoformat()


def _pruefe_eingerichtet():
    if not os.path.isdir(abgleich.git_ordner()):
        raise Fehler("Das Daten-Repo ist nicht eingerichtet. Erst clau --projekte einrichten <url> verwenden.")


def _anderung(nachricht, funktion, satz):
    """Eine Änderung durch abgleich.aendern. `satz(ergebnis)` ist der deutsche Satz dazu; ein Status
    außer ok und unveraendert wird verständlich angehängt."""
    ergebnis, status = abgleich.aendern(funktion, nachricht)
    meldung = _STATUS.get(status, "")
    return {"text": satz(ergebnis) + ("\n" + meldung if meldung else ""),
            "daten": ergebnis, "abgleich": status}


def _hole_fuer_lesung():
    """Vor dem Lesen bei der Gegenstelle melden, höchstens einmal je 60 s. Ohne Netz geht es weiter."""
    if not os.path.isdir(abgleich.git_ordner()):
        return
    marke = os.path.join(abgleich.git_ordner(), LESE_MARKE)
    try:
        if os.path.exists(marke) and time.time() - os.path.getmtime(marke) < LESE_FRIST:
            return
    except OSError:
        pass
    try:
        abgleich.holen()
    except Fehler:
        pass
    with open(marke, "a", encoding="utf-8"):
        os.utime(marke, None)


# ---------------------------------------------------------------- Zeilen für die Ausgabe

def _aufgabe_zeile(e):
    felder = [e["id"], "P%d" % e["prio"], e.get("frist") or "-"]
    felder.append(listen.dauer_text(e["dauer"]) if "dauer" in e else "-")
    felder.append(e["projekt"] or "-")
    return "- %s | %s" % (" | ".join(felder), e["text"])


def _termin_zeile(e):
    zeit = " " + e["zeit"] if e["zeit"] else ""
    return "- %s | %s%s | %s | %s | %s" % (e["id"], e["datum"] or "-", zeit, listen.dauer_text(e["dauer"]),
                                      e["projekt"] or "-", e["text"])


def _eintrag_zeile(art, e):
    return _termin_zeile(e) if art == "kalender" else _aufgabe_zeile(e)


def _liste(zeilen, leer):
    return "\n".join(zeilen) if zeilen else leer


# ---------------------------------------------------------------- Aktionen

def einrichten(url):
    """Daten-Repo von der gegebenen Adresse einrichten."""
    abgleich.einrichten(url)
    return {"text": "Das Daten-Repo liegt jetzt in %s." % daten_ordner(), "daten": {"ordner": daten_ordner()}}


def status():
    """Zustand des Daten-Repos: Ordner, Gegenstelle, privat, offene Commits, letzter Stand."""
    z = abgleich.zustand()
    if not z["eingerichtet"]:
        return {"text": "Das Daten-Repo ist nicht eingerichtet. Erst clau --projekte einrichten <url> verwenden.",
                "daten": z}
    privat = {True: "privat", False: "öffentlich", None: "seit über einer Stunde nicht geprüft (passiert vor dem nächsten Hochladen)"}[z["privat"]]
    zeilen = ["Ordner: %s" % z["ordner"],
              "Gegenstelle: %s" % (z["url"] or "keine"),
              "Die Gegenstelle ist %s." % privat,
              "Offene Commits: %d" % z["nicht_geschoben"],
              "Letzter Stand: %s" % (z["letzter_stand"] or "keiner")]
    return {"text": "\n".join(zeilen), "daten": z}


def heute(tage=TAGE_STANDARD):
    """Termine und Aufgaben der nächsten Tage samt überfälligen Aufgaben."""
    _hole_fuer_lesung()
    tage = int(tage)
    if tage < 0:
        raise Fehler("Die Zahl der Tage darf nicht negativ sein.")
    datum = _heute()
    stand = listen.anstehend(tage, datum)
    out = ["# %s, %s" % (datum, _WOCHENTAGE[datetime.date.fromisoformat(datum).weekday()])]
    for titel, eintraege, zeile in (("Überfällige Aufgaben", stand["ueberfaellig"], _aufgabe_zeile),
                                    ("Aufgaben mit Frist", stand["aufgaben"], _aufgabe_zeile),
                                    ("Termine", stand["termine"], _termin_zeile)):
        out.append("\n## %s\n%s" % (titel, _liste([zeile(e) for e in eintraege], "keine")))
    return {"text": "\n".join(out), "daten": dict(stand, datum=datum, tage=tage)}


def _pruefe_projekt(name):
    """Ein Eintrag darf sich nur auf ein vorhandenes Projekt beziehen; sonst Fehler mit den Namen."""
    try:
        projekt_ordner.lesen(name)
    except Fehler as e:
        raise Fehler("%s Vorhandene Projekte: %s."
                     % (e, ", ".join(p["name"] for p in projekt_ordner.liste()) or "keine"))


def _liste_zeigen(art, projekt="", alle=False):
    _hole_fuer_lesung()
    if projekt:
        _pruefe_projekt(projekt)
    eintraege = [e for e in listen.lesen(art)[0] if not projekt or e["projekt"] == projekt]
    if not alle:
        eintraege = [e for e in eintraege if not e.get("erledigt")]
    return {"text": _liste([_eintrag_zeile(art, e) for e in eintraege], "Es gibt keine passenden Einträge."),
            "daten": {"liste": art, "projekt": projekt, "alle": bool(alle), "eintraege": eintraege}}


def aufgaben(projekt="", alle=False):
    """Aufgaben, nur offene ohne `alle`, optional die eines Projekts."""
    return _liste_zeigen("aufgaben", projekt, alle)


def wuensche(projekt="", alle=False):
    """Wünsche, nur offene ohne `alle`, optional die eines Projekts."""
    return _liste_zeigen("wuensche", projekt, alle)


def kalender(projekt=""):
    """Kalendereinträge, optional die eines Projekts."""
    return _liste_zeigen("kalender", projekt, False)


def aufgabe_neu(text, prio=3, frist="", dauer="", projekt=""):
    """Neue Aufgabe anlegen."""
    def andern():
        if projekt:
            _pruefe_projekt(projekt)
        return listen.anlegen("aufgaben", text=text, prio=prio, frist=frist, dauer=dauer, projekt=projekt)

    return _anderung("Aufgabe angelegt", andern, lambda e: "Aufgabe %s ist angelegt." % e["id"])


def wunsch_neu(text, prio=3, projekt=""):
    """Neuen Wunsch anlegen."""
    def andern():
        if projekt:
            _pruefe_projekt(projekt)
        return listen.anlegen("wuensche", text=text, prio=prio, projekt=projekt)

    return _anderung("Wunsch angelegt", andern, lambda e: "Wunsch %s ist angelegt." % e["id"])


def termin_neu(text, datum, zeit="", dauer="", projekt="", trotzdem=False):
    """Neuen Termin anlegen; bei einer Überschneidung hilft `trotzdem`."""
    def andern():
        if projekt:
            _pruefe_projekt(projekt)
        return listen.anlegen("kalender", text=text, datum=datum, zeit=zeit, dauer=dauer, projekt=projekt,
                              trotzdem=trotzdem)

    return _anderung("Termin angelegt", andern, lambda e: "Termin %s ist angelegt." % e["id"])


def _art_zu(id):
    art = LISTE_KENNUNG.get((id or "")[:1])
    if not art or not KENNUNG_RE.fullmatch(id or ""):
        raise Fehler(_ID_ART)
    return art


def aendern(id, text=None, prio=None, frist=None, dauer=None, projekt=None, datum=None,
            zeit=None, erledigt=None, trotzdem=False):
    """Felder eines Eintrags ändern; die Liste ergibt sich aus dem ersten Buchstaben der Kennung."""
    art = _art_zu(id)
    felder = {feld: wert for feld, wert in
              (("text", text), ("prio", prio), ("frist", frist), ("dauer", dauer), ("projekt", projekt),
               ("datum", datum), ("zeit", zeit), ("erledigt", erledigt)) if wert is not None}
    if not felder:
        raise Fehler("Es fehlt das Feld, das geändert werden soll.")

    def andern():
        if projekt:
            _pruefe_projekt(projekt)
        return listen.aendern(art, id, trotzdem=trotzdem, **felder)

    return _anderung("%s geändert" % LISTE_NAME[art], andern,
                     lambda e: "%s %s ist geändert." % (LISTE_NAME[art], e["id"]))


def erledigt(id):
    """Eintrag als erledigt ankreuzen."""
    art = _art_zu(id)
    return _anderung("%s erledigt" % LISTE_NAME[art], lambda: listen.aendern(art, id, erledigt=True),
                     lambda e: "%s %s ist erledigt." % (LISTE_NAME[art], e["id"]))


def entfernen(id):
    """Eintrag löschen."""
    art = _art_zu(id)
    return _anderung("%s entfernt" % LISTE_NAME[art], lambda: listen.entfernen(art, id),
                     lambda e: "%s %s ist entfernt." % (LISTE_NAME[art], e["id"]))


def projekte():
    """Alle Projekte mit Titel, Prozesszahl, offenen Aufgaben und letzter Runde."""
    _hole_fuer_lesung()
    liste = projekt_ordner.liste()
    zeilen = ["- %s — %s | %d Prozesse | %d offene Aufgaben | letzte Runde %s" %
              (p["name"], p["titel"] or "ohne Titel", p["prozesse"], p["offene_aufgaben"],
               p["letzte_runde"] or "keine") for p in liste]
    return {"text": _liste(zeilen, "Es gibt noch keine Projekte."), "daten": liste}


def projekt_neu(name, titel, ziel=""):
    """Projektordner mit Superprompt anlegen."""
    return _anderung("Projekt %s angelegt" % name,
                     lambda: {"name": name, "titel": titel, "ordner": projekt_ordner.anlegen(name, titel, ziel)},
                     lambda e: "Projekt %s ist angelegt." % e["name"])


def projekt(name):
    """Ein Projekt mit Titel, Superprompt, Prozessen, Anhängen und letzter Runde."""
    _hole_fuer_lesung()
    p = projekt_ordner.lesen(name)
    zeilen = ["# %s — %s" % (p["name"], p["titel"] or "ohne Titel"),
              "Prozesse: %s" % (", ".join(n for n, _ in p["prozesse"]) or "keine"),
              "Anhänge: %s" % (", ".join(p["anhaenge"]) or "keine"),
              "Letzte Runde: %s" % (p["letzte_runde"] or "keine")]
    return {"text": "\n".join(zeilen), "daten": p}


def superprompt(name, text=None):
    """Superprompt zeigen oder ganz neu schreiben."""
    if text is None:
        _hole_fuer_lesung()
        return {"text": projekt_ordner.lesen(name)["superprompt"].strip() or "Der Superprompt ist leer.",
                "daten": {"name": name}}
    return _anderung("Superprompt von %s geändert" % name, lambda: _superprompt_schreiben(name, text),
                     lambda e: "Der Superprompt von %s hat %d Zeichen." % (e["name"], e["zeichen"]))


def _superprompt_schreiben(name, text):
    projekt_ordner.superprompt_schreiben(name, text)
    return {"name": name, "zeichen": len(text)}


def prozess(name, prozess, text=None):
    """Prozess zeigen oder schreiben (Kopfzeile `im_prompt: nein` nimmt ihn aus dem Prompt)."""
    if text is None:
        _hole_fuer_lesung()
        return {"text": projekt_ordner.prozess_lesen(name, prozess).strip() or "Es gibt keinen Prozess „%s“." % prozess,
                "daten": {"name": name, "prozess": prozess}}
    return _anderung("Prozess %s/%s geändert" % (name, prozess), lambda: _prozess_schreiben(name, prozess, text),
                     lambda e: "Prozess %s ist geschrieben (%d Zeichen)." % (e["prozess"], e["zeichen"]))


def _prozess_schreiben(name, prozess, text):
    projekt_ordner.prozess_schreiben(name, prozess, text)
    return {"name": name, "prozess": prozess, "zeichen": len(text), "pfad": "prozesse/%s.md" % prozess}


def notiz(name, art, text):
    """Notiz an verlauf.md oder entscheidungen.md anhängen."""
    datum = _heute()
    return _anderung("Notiz zu %s" % name, lambda: _notiz_anhaengen(name, art, text, datum),
                     lambda e: "Die Notiz steht in %s." % e["datei"])


def _notiz_anhaengen(name, art, text, datum):
    projekt_ordner.notieren(name, art, text, datum)
    return {"name": name, "art": art, "datum": datum, "datei": "%s.md" % art}


def anhang(name, dateiname, text):
    """Anhang aus Text anlegen; ein vorhandener Name wird zu name-2.md und so weiter."""
    return _anderung("Anhang zu %s angelegt" % name,
                     lambda: {"name": name, "datei": projekt_ordner.anhang_text(name, dateiname, text)},
                     lambda e: "Anhang %s ist angelegt." % e["datei"])


def anhang_datei(name, datei):
    """Datei in den Anhang-Ordner kopieren (nur .md und .txt, höchstens 1 MB)."""
    return _anderung("Anhang zu %s angelegt" % name,
                     lambda: {"name": name, "datei": projekt_ordner.anhang_datei(name, datei)},
                     lambda e: "Anhang %s ist angelegt." % e["datei"])


def datei_entfernen(name, datei):
    """Prozess oder Anhang löschen; im git-Verlauf bleibt er erhalten."""
    def weg():
        projekt_ordner.datei_entfernen(name, datei)
        return {"name": name, "datei": datei}

    return _anderung("Datei aus %s entfernt" % name, weg, lambda e: "%s ist gelöscht." % e["datei"])


def gemeinsam(datei, text=None):
    """lage.md oder vorgaben.md zeigen oder ganz neu schreiben."""
    if datei not in GEMEINSAM:
        raise Fehler("Gemeinsame Dateien sind nur %s." % " und ".join(GEMEINSAM))
    pfad = im_ordner(daten_ordner(), datei + ".md")
    if text is None:
        _hole_fuer_lesung()
        return {"text": text_lesen(pfad).strip() or "Die Datei ist leer.", "daten": {"datei": datei}}
    return _anderung("%s geändert" % datei, lambda: _gemeinsam_schreiben(pfad, text, datei),
                     lambda e: "%s hat %d Zeichen." % (e["datei"] + ".md", e["zeichen"]))


def _gemeinsam_schreiben(pfad, text, datei):
    schreiben(pfad, text if text.endswith("\n") else text + "\n")
    return {"datei": datei, "zeichen": len(text)}


def prompt(name, frage="", speichern=False):
    """Prompt bauen; `prompt` im Ergebnis enthält den vollen Text, `text` nur die Zusammenfassung."""
    _hole_fuer_lesung()
    p = prompt_bau.bauen(name, frage=frage or "", datum=_heute())
    daten = {"name": name, "token": p["token"], "bloecke": [list(b) for b in p["bloecke"]],
             "dateien": p["dateien"], "warnungen": p["warnungen"], "ablage": ""}
    zeilen = ["Der Prompt für %s hat %d Token (geschätzt)." % (name, p["token"]),
              "Blöcke: " + (", ".join("%s=%d" % block for block in p["bloecke"]) or "keine"),
              "Dateien: " + (", ".join(p["dateien"]) or "keine")]
    if p["warnungen"]:
        zeilen.append("Warnungen:\n" + "\n".join("- " + w for w in p["warnungen"]))
    if not speichern:
        return {"text": "\n".join(zeilen), "daten": daten, "prompt": p["text"]}

    def ablegen():
        daten["ablage"] = prompt_bau.ablegen(name, p["text"], _heute())
        return daten

    ergebnis = _anderung("Prompt zu %s abgelegt" % name, ablegen,
                         lambda e: "\n".join(zeilen + ["Abgelegt in %s." % e["ablage"]]))
    ergebnis["prompt"] = p["text"]
    return ergebnis


def antwort(name, text):
    """Antwort einer Modellrunde als runden/<datum>/antwort.md ablegen."""
    return _anderung("Antwort zu %s abgelegt" % name,
                     lambda: {"name": name, "pfad": projekt_ordner.antwort_ablegen(name, text, _heute())},
                     lambda e: "Die Antwort liegt in %s." % os.path.relpath(e["pfad"], daten_ordner()))


# ---------------------------------------------------------------- Die eine Tabelle

TEXT, ZAHL, BOOL = "text", "zahl", "bool"


def _p(name, typ=TEXT, pflicht=False, beschreibung=""):
    return {"name": name, "typ": typ, "pflicht": pflicht, "beschreibung": beschreibung}


_PROJEKT = _p("projekt", TEXT, False, "Projektname, ohne ihn bleibt das Feld leer")
_TEXT = _p("text", TEXT, True, "Der Text; „-“ nimmt ihn von der Standardeingabe")
_PRIO = _p("prio", ZAHL, False, "Wichtigkeit P1 bis P5, Vorgabe 3")
_NAME = _p("name", TEXT, True, "Projektname: a-z, 0-9, - und _, höchstens 40 Zeichen")
_ID = _p("id", TEXT, True, "Kennung des Eintrags, zum Beispiel a7k3m")
_ZEIGEN = "Neuer Text; ohne ihn wird der aktuelle gezeigt"

AKTIONEN = [
    {"name": "einrichten", "beschreibung": "Daten-Repo von einer Adresse einrichten; eine leere Gegenstelle "
     "bekommt das Grundgerüst.",
     "parameter": [_p("url", TEXT, True, "Adresse des privaten Daten-Repos")],
     "funktion": einrichten, "im_bot": False},
    {"name": "status", "beschreibung": "Zustand des Daten-Repos: Ordner, Gegenstelle, privat, offene Commits.",
     "parameter": [], "funktion": status, "im_bot": True},
    {"name": "heute", "beschreibung": "Termine und Aufgaben der nächsten Tage samt überfälligen Aufgaben.",
     "parameter": [_p("tage", ZAHL, False, "Wie viele Tage nach vorn, Vorgabe 7")],
     "funktion": heute, "im_bot": True},
    {"name": "aufgaben", "beschreibung": "Aufgaben als Liste, ohne `alle` nur die offenen.",
     "parameter": [_PROJEKT, _p("alle", BOOL, False, "Auch die erledigten Aufgaben zeigen")],
     "funktion": aufgaben, "im_bot": True},
    {"name": "wuensche", "beschreibung": "Wünsche als Liste, ohne `alle` nur die offenen.",
     "parameter": [_PROJEKT, _p("alle", BOOL, False, "Auch die erledigten Wünsche zeigen")],
     "funktion": wuensche, "im_bot": True},
    {"name": "kalender", "beschreibung": "Kalendereinträge als Liste.",
     "parameter": [_PROJEKT], "funktion": kalender, "im_bot": True},
    {"name": "aufgabe_neu", "beschreibung": "Neue Aufgabe anlegen.",
     "parameter": [_TEXT, _PRIO, _p("frist", TEXT, False, "Frist JJJJ-MM-TT"),
                   _p("dauer", TEXT, False, "Dauer wie 30m, 1h oder 1h30m"), _PROJEKT],
     "funktion": aufgabe_neu, "im_bot": True},
    {"name": "wunsch_neu", "beschreibung": "Neuen Wunsch anlegen.",
     "parameter": [_TEXT, _PRIO, _PROJEKT], "funktion": wunsch_neu, "im_bot": True},
    {"name": "termin_neu", "beschreibung": "Neuen Termin anlegen; bei einer Überschneidung hilft `trotzdem`.",
     "parameter": [_TEXT, _p("datum", TEXT, True, "Datum JJJJ-MM-TT"), _p("zeit", TEXT, False, "Uhrzeit HH:MM"),
                   _p("dauer", TEXT, False, "Dauer wie 30m oder 1h"), _PROJEKT,
                   _p("trotzdem", BOOL, False, "Auch anlegen, wenn sich der Termin überschneidet")],
     "funktion": termin_neu, "im_bot": True},
    {"name": "aendern", "beschreibung": "Felder eines Eintrags ändern; die Liste ergibt sich aus der Kennung.",
     "parameter": [_ID, _p("text", TEXT, False, "Neuer Text"), _PRIO,
                   _p("frist", TEXT, False, "Frist JJJJ-MM-TT"), _p("dauer", TEXT, False, "Dauer wie 30m"),
                   _PROJEKT, _p("datum", TEXT, False, "Datum JJJJ-MM-TT"), _p("zeit", TEXT, False, "Uhrzeit HH:MM"),
                   _p("erledigt", BOOL, False, "Erledigt oder nicht"),
                   _p("trotzdem", BOOL, False, "Ändern auch bei einer Terminüberschneidung")],
     "funktion": aendern, "im_bot": True},
    {"name": "erledigt", "beschreibung": "Eintrag als erledigt ankreuzen.",
     "parameter": [_ID], "funktion": erledigt, "im_bot": True},
    {"name": "entfernen", "beschreibung": "Eintrag löschen.",
     "parameter": [_ID], "funktion": entfernen, "im_bot": True},
    {"name": "projekte", "beschreibung": "Alle Projekte mit Titel, Prozessen, offenen Aufgaben und letzter Runde.",
     "parameter": [], "funktion": projekte, "im_bot": True},
    {"name": "projekt_neu", "beschreibung": "Projekt mit Superprompt anlegen.",
     "parameter": [_NAME, _p("titel", TEXT, True, "Titel für die Überschrift"),
                   _p("ziel", TEXT, False, "Das Ziel in einem Satz")],
     "funktion": projekt_neu, "im_bot": True},
    {"name": "projekt", "beschreibung": "Ein Projekt mit Prozessen, Anhängen und letzter Runde.",
     "parameter": [_NAME], "funktion": projekt, "im_bot": True},
    {"name": "superprompt", "beschreibung": "Superprompt eines Projekts zeigen oder schreiben.",
     "parameter": [_NAME, _p("text", TEXT, False, _ZEIGEN)], "funktion": superprompt, "im_bot": True},
    {"name": "prozess", "beschreibung": "Prozess eines Projekts zeigen oder schreiben.",
     "parameter": [_NAME, _p("prozess", TEXT, True, "Prozessname: a-z, 0-9, - und _"),
                   _p("text", TEXT, False, _ZEIGEN)], "funktion": prozess, "im_bot": True},
    {"name": "notiz", "beschreibung": "Notiz an verlauf.md oder entscheidungen.md anhängen.",
     "parameter": [_NAME, _p("art", TEXT, True, "verlauf oder entscheidungen"), _TEXT],
     "funktion": notiz, "im_bot": True},
    {"name": "anhang", "beschreibung": "Anhang (.md oder .txt) aus Text anlegen; vorhandene Namen bleiben.",
     "parameter": [_NAME, _p("dateiname", TEXT, True, "Dateiname mit .md oder .txt"), _TEXT],
     "funktion": anhang, "im_bot": True},
    {"name": "anhang_datei", "beschreibung": "Datei von der Festplatte in den Anhang-Ordner kopieren.",
     "parameter": [_NAME, _p("datei", TEXT, True, "Pfad der Quelldatei")],
     "funktion": anhang_datei, "im_bot": False},
    {"name": "datei_entfernen", "beschreibung": "Prozess oder Anhang löschen; der git-Verlauf behält ihn.",
     "parameter": [_NAME, _p("datei", TEXT, True, "prozesse/<name>.md oder anhang/<datei>")],
     "funktion": datei_entfernen, "im_bot": False},
    {"name": "gemeinsam", "beschreibung": "lage.md oder vorgaben.md zeigen oder schreiben.",
     "parameter": [_p("datei", TEXT, True, "lage oder vorgaben"), _p("text", TEXT, False, _ZEIGEN)],
     "funktion": gemeinsam, "im_bot": True},
    {"name": "prompt", "beschreibung": "Prompt für ein Projekt bauen: Token je Block, Dateien und Warnungen.",
     "parameter": [_NAME, _p("frage", TEXT, False, "Die Frage an das Modell"),
                   _p("speichern", BOOL, False, "Prompt als runden/<datum>/prompt.md ablegen")],
     "funktion": prompt, "im_bot": True},
    {"name": "antwort", "beschreibung": "Antwort einer Modellrunde als runden/<datum>/antwort.md ablegen.",
     "parameter": [_NAME, _TEXT], "funktion": antwort, "im_bot": True},
]

NAME_AKTION = {a["name"]: a for a in AKTIONEN}


def aktion(name):
    if name not in NAME_AKTION:
        raise Fehler("Den Befehl „%s“ gibt es nicht. --hilfe zeigt alle Befehle." % name)
    return NAME_AKTION[name]


def _bool(wert):
    if isinstance(wert, bool):
        return wert
    text = str(wert).strip().lower()
    if text in ("1", "ja", "wahr", "true", "an"):
        return True
    if text in ("0", "nein", "falsch", "false", "aus", ""):
        return False
    raise Fehler("Erwartet ja oder nein, nicht „%s“." % wert)


def _zahl(wert, name):
    try:
        return int(str(wert).strip())
    except ValueError:
        raise Fehler("Bei „%s“ wird eine ganze Zahl erwartet, nicht „%s“." % (name, wert))


def ausfuehren(name, werte):
    """Eine Aktion ausführen: erst das Daten-Repo, dann die Parameter, dann die Arbeit.

    `werte` ist ein dict, weil mehrere Aktionen einen Parameter `name` haben.
    """
    parameter = aktion(name)["parameter"]
    werte = dict(werte or {})
    if name not in ("einrichten", "status"):
        _pruefe_eingerichtet()
    for p in parameter:
        if werte.get(p["name"]) is None:
            werte.pop(p["name"], None)
            if p["pflicht"]:
                raise Fehler("Der Parameter „%s“ fehlt bei %s." % (p["name"], name))
        elif p["typ"] == BOOL:
            werte[p["name"]] = _bool(werte[p["name"]])
        elif p["typ"] == ZAHL:
            werte[p["name"]] = _zahl(werte[p["name"]], p["name"])
    for unbekannt in werte:
        if unbekannt not in {p["name"] for p in parameter}:
            raise Fehler("Den Parameter „%s“ gibt es bei %s nicht." % (unbekannt, name))
    return NAME_AKTION[name]["funktion"](**werte)
