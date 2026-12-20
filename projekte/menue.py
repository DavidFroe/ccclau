"""Nummern-Menü für Projekte, Aufgaben, Kalender und Master-Prompt (Hauptmenü a, `clau --projekte menue`).

Nur Anzeige und Eingabe: Jede Aktion läuft über dienste.py, also mit denselben Prüfungen und demselben Abgleich wie
Kommandozeile und Bot. Bedienung wie die übrigen ccclau-Menüs: Nummer wählen, d<Nr> löscht, 0 geht zurück.
"""
import datetime
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from i18n import clip
from projekte import Fehler, abgleich, daten_ordner, dienste, im_ordner, listen, text_lesen

KURZ = 15
ARTEN = {"aufgaben": ("Aufgaben", "aufgabe_neu"), "wuensche": ("Wünsche", "wunsch_neu"),
         "kalender": ("Kalender", "termin_neu")}
FELDNAMEN = {"text": "Text", "prio": "Wichtigkeit (1 = am wichtigsten, bis 5)", "frist": "Frist", "datum": "Datum",
             "zeit": "Uhrzeit (14:30)", "dauer": "Dauer (30m, 1h, 1h30m)", "projekt": "Projekt"}
FELDER = {"aufgaben": ("text", "prio", "frist", "dauer", "projekt"), "wuensche": ("text", "prio", "projekt"),
          "kalender": ("text", "datum", "zeit", "dauer", "projekt")}


class Ende(Exception):
    """Eingabe zu Ende (Strg-D oder Pipe leer): das ganze Menü verlassen."""


# ---------------------------------------------------------------- Eingabe und Ausgabe

def _frage(text):
    try:
        return input(text).strip()
    except EOFError:
        print()
        raise Ende()


def _zeile(text=""):
    sauber = re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", str(text))
    print(clip(sauber, max(40, shutil.get_terminal_size((120, 40)).columns - 1)))


def _ja(text):
    return _frage("%s [j/N] " % text).lower() in ("j", "ja")


def _tu(aktion, **werte):
    """Aktion ausführen und den Satz dazu zeigen. Rückgabe: Ergebnis oder None bei einem Fehler."""
    try:
        ergebnis = dienste.ausfuehren(aktion, werte)
    except Fehler as e:
        if str(e).startswith("Überschneidung") and not werte.get("trotzdem"):
            print("  %s" % e)
            return _tu(aktion, **dict(werte, trotzdem=True)) if _ja("  Trotzdem eintragen?") else None
        print("  ❌ %s" % e)
        return None
    if "abgleich" in ergebnis:
        print("  ✅ %s" % ergebnis["text"].replace("\n", "\n  "))
    return ergebnis


def datum_eingabe(text, heute=None):
    """heute, morgen, 24.12., 24.12.2026 oder JJJJ-MM-TT → JJJJ-MM-TT. Ohne Jahr gilt das nächste solche Datum."""
    heute = heute or datetime.date.today()
    t = text.strip().lower()
    if t in ("heute", "morgen", "übermorgen"):
        return (heute + datetime.timedelta(days=("heute", "morgen", "übermorgen").index(t))).isoformat()
    m = re.fullmatch(r"(\d{1,2})\.\s*(\d{1,2})\.?\s*(\d{4}|\d{2})?", t)
    if not m:
        return text.strip()
    jahr = int(m[3]) if m[3] else heute.year
    jahr += 2000 if jahr < 100 else 0
    for versuch in ((jahr,) if m[3] else (jahr, jahr + 1)):
        try:
            d = datetime.date(versuch, int(m[2]), int(m[1]))
        except ValueError:
            continue
        if m[3] or d >= heute:
            return d.isoformat()
    raise Fehler("Das Datum %s gibt es nicht." % text.strip())


def _editor(text, name):
    """Text im Editor bearbeiten. None, wenn es keinen Editor oder kein Terminal gibt."""
    wahl = os.environ.get("EDITOR") or os.environ.get("VISUAL")
    befehl = shlex.split(wahl) if wahl else [e for e in ("nano", "vim", "vi") if shutil.which(e)][:1]
    if not befehl or not sys.stdin.isatty():
        print("  Zum Bearbeiten braucht es ein Terminal und einen Editor (nano).")
        return None
    ordner = tempfile.mkdtemp(prefix="clau-projekte.")
    pfad = os.path.join(ordner, name)
    try:
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(text)
        print("  Editor: %s. Speichern und schließen übernimmt den Text." % befehl[0])
        if subprocess.call(befehl + [pfad]) != 0:
            print("  Der Editor wurde mit einem Fehler beendet, nichts geändert.")
            return None
        return text_lesen(pfad)
    except OSError as e:
        print("  ❌ Der Editor startet nicht: %s" % e)
        return None
    finally:
        shutil.rmtree(ordner, ignore_errors=True)


def _blaettern(text):
    if sys.stdin.isatty() and sys.stdout.isatty() and shutil.which("less"):
        subprocess.run(["less"], input=text.encode("utf-8"), check=False)
    else:
        print(text)


def _bearbeiten(lesen, aktion, dateiname, **werte):
    """Datei zeigen, im Editor ändern, speichern. Wurde sie inzwischen woanders geändert, wird gefragt."""
    _holen()
    alt = lesen()
    neu = _editor(alt, dateiname)
    if neu is None:
        return
    if neu.rstrip() == alt.rstrip():
        print("  Nichts geändert.")
        return
    _holen()
    if lesen() != alt:
        print("  Achtung: Der Text wurde inzwischen woanders geändert (zum Beispiel am Handy).")
        if not _ja("  Mit deiner Fassung überschreiben?"):
            sicher = os.path.join(tempfile.mkdtemp(prefix="clau-projekte-meine."), dateiname)
            with open(sicher, "w", encoding="utf-8") as f:
                f.write(neu)
            print("  Nicht gespeichert. Deine Fassung liegt in %s" % sicher)
            return
    _tu(aktion, text=neu, **werte)


def _holen():
    try:
        abgleich.holen()
    except Fehler:
        pass


def _nummer(wahl, anzahl, buchstabe=""):
    """Index zu „5“ bzw. „d5“, None, wenn die Eingabe nicht so aussieht oder es die Nummer nicht gibt."""
    m = re.fullmatch(re.escape(buchstabe) + r"(\d{1,4})", wahl.lower())
    if not m or not 1 <= int(m[1]) <= anzahl:
        return None
    return int(m[1]) - 1


# ---------------------------------------------------------------- Aufgaben, Wünsche, Kalender

def _eintrag_text(art, e, mit_projekt):
    heute = datetime.date.today().isoformat()
    if art == "kalender":
        teile = ["%s %-5s" % (e["datum"], e["zeit"] or "")]
    else:
        teile = ["P%d" % e["prio"]]
        if art == "aufgaben":
            spaet = e["frist"] and e["frist"] < heute and not e["erledigt"]
            teile.append("%-11s" % ((e["frist"] or "ohne Frist") + ("!" if spaet else "")))
    if mit_projekt:
        teile.append("%-12s" % (e["projekt"] or "-"))
    return ("✓ " if e.get("erledigt") else "") + "  ".join(teile + [e["text"]])


def _eintraege(art, projekt, alle):
    ergebnis = _tu(art, projekt=projekt) if art == "kalender" else _tu(art, projekt=projekt, alle=alle)
    eintraege = ergebnis["daten"]["eintraege"] if ergebnis else []
    if art == "kalender":
        heute = datetime.date.today().isoformat()
        return sorted((e for e in eintraege if alle or e["datum"] >= heute), key=lambda e: (e["datum"], e["zeit"] or ""))
    return sorted(eintraege, key=lambda e: (e["erledigt"], e.get("frist") or "9999", e["prio"]))


def _wert_fragen(feld, alt=""):
    """Einen Feldwert abfragen: None = unverändert, "" = geleert."""
    if feld == "projekt":
        print("  Projekte: %s" % (", ".join(p["name"] for p in dienste.projekte()["daten"]) or "keine"))
    if feld in ("frist", "datum"):
        hinweis = "24.12., morgen oder 2026-12-24"
    else:
        hinweis = ""
    zusatz = "; ".join(x for x in (hinweis, "jetzt: %s" % alt if alt != "" else "", "- = leer" if alt != "" else "") if x)
    wert = _frage("  %s%s: " % (FELDNAMEN[feld], " [%s]" % zusatz if zusatz else ""))
    if not wert:
        return None
    if wert == "-":
        return ""
    return datum_eingabe(wert) if feld in ("frist", "datum") else wert


def _neu(art, projekt):
    werte = {"projekt": projekt} if projekt else {}
    for feld in FELDER[art]:
        if feld in werte:
            continue
        wert = _wert_fragen(feld)
        if feld in ("text", "datum") and not wert:
            print("  Abgebrochen.")
            return
        if wert:
            werte[feld] = wert
    _tu(ARTEN[art][1], **werte)


def _eintrag_menue(art, e):
    felder = FELDER[art]
    while True:
        print()
        for nr, feld in enumerate(felder, 1):
            wert = listen.dauer_text(e[feld]) if feld == "dauer" and e.get(feld) else e.get(feld) or "-"
            _zeile("  %d) %s: %s" % (nr, FELDNAMEN[feld].split(" (")[0], wert))
        offen = art != "kalender"
        if offen:
            print("  e) %s" % ("wieder öffnen" if e["erledigt"] else "erledigt"))
        print("  d) löschen   0) Zurück")
        wahl = _frage("Auswahl: ").lower()
        i = _nummer(wahl, len(felder))
        if wahl == "d":
            _tu("entfernen", id=e["id"])
            return
        if wahl == "e" and offen:
            _tu("aendern", id=e["id"], erledigt=not e["erledigt"])
            return
        if i is None:
            return
        feld = felder[i]
        alt = listen.dauer_text(e[feld]) if feld == "dauer" and e.get(feld) else e.get(feld) or ""
        try:
            wert = _wert_fragen(feld, alt)
        except Fehler as fehler:
            print("  ❌ %s" % fehler)
            continue
        if wert is None:
            continue
        ergebnis = _tu("aendern", id=e["id"], **{feld: wert})
        if ergebnis:
            e = ergebnis["daten"]


def liste_menue(art, projekt=""):
    alle = mehr = False
    while True:
        eintraege = _eintraege(art, projekt, alle)
        print()
        print("%s%s%s:" % (ARTEN[art][0], " von %s" % projekt if projekt else "", " (alle)" if alle else ""))
        for nr, e in enumerate(eintraege, 1):
            if nr > KURZ and not mehr:
                print("  … %d weitere, m zeigt alle" % (len(eintraege) - KURZ))
                break
            _zeile("  %2d) %s" % (nr, _eintrag_text(art, e, not projekt)))
        if not eintraege:
            print("  (keine)")
        print("  Nr) ändern   n) neu   %sd<Nr>) löschen   m) mehr/weniger   v) %s   0) Zurück" % (
            "" if art == "kalender" else "e<Nr>) erledigt   ",
            ("ohne vergangene" if alle else "auch vergangene") if art == "kalender"
            else ("nur offene" if alle else "auch erledigte")))
        wahl = _frage("Auswahl: ").lower()
        i, weg, fertig = (_nummer(wahl, len(eintraege), b) for b in ("", "d", "e"))
        try:
            if i is not None:
                _eintrag_menue(art, eintraege[i])
            elif weg is not None:
                _tu("entfernen", id=eintraege[weg]["id"])
            elif fertig is not None and art != "kalender":
                _tu("erledigt", id=eintraege[fertig]["id"])
            elif wahl == "n":
                _neu(art, projekt)
            elif wahl == "m":
                mehr = not mehr
            elif wahl == "v":
                alle = not alle
            elif wahl in ("", "0"):
                return
            else:
                print("  Das gibt es hier nicht: %s" % wahl)
        except Fehler as e:
            print("  ❌ %s" % e)


# ---------------------------------------------------------------- Ein Projekt

def _prozesse_menue(name):
    while True:
        prozesse = dienste.projekt(name)["daten"]["prozesse"]
        print("\nProzesse von %s:" % name)
        for nr, (prozess, drin) in enumerate(prozesse, 1):
            _zeile("  %2d) %s%s" % (nr, prozess, "" if drin else "   (nicht im Master-Prompt)"))
        print("  Nr) bearbeiten   n) neu   d<Nr>) löschen   0) Zurück")
        wahl = _frage("Auswahl: ").lower()
        i, weg = _nummer(wahl, len(prozesse)), _nummer(wahl, len(prozesse), "d")
        if weg is not None:
            _tu("datei_entfernen", name=name, datei="prozesse/%s.md" % prozesse[weg][0])
            continue
        if i is not None:
            prozess = prozesse[i][0]
        elif wahl == "n":
            prozess = _frage("  Name (a-z, 0-9, -): ").lower()
            if not prozess:
                continue
        else:
            return
        _bearbeiten(lambda: dienste.projekt_ordner.prozess_lesen(name, prozess), "prozess", prozess + ".md",
                    name=name, prozess=prozess)


def _anhaenge_menue(name):
    while True:
        anhaenge = dienste.projekt(name)["daten"]["anhaenge"]
        print("\nAnhänge von %s:" % name)
        for nr, datei in enumerate(anhaenge, 1):
            _zeile("  %2d) %s" % (nr, datei))
        print("  Nr) ansehen   n) Datei hinzufügen (.md, .txt)   d<Nr>) löschen   0) Zurück")
        wahl = _frage("Auswahl: ")
        i, weg = _nummer(wahl, len(anhaenge)), _nummer(wahl, len(anhaenge), "d")
        if weg is not None:
            _tu("datei_entfernen", name=name, datei="anhang/%s" % anhaenge[weg])
        elif i is not None:
            _blaettern(text_lesen(im_ordner(daten_ordner(), "projekte", name, "anhang", anhaenge[i])))
        elif wahl.lower() == "n":
            pfad = _frage("  Pfad der Datei: ").strip("'\"")
            if pfad:
                _tu("anhang_datei", name=name, datei=os.path.abspath(os.path.expanduser(pfad)))
        else:
            return


def _notizen(name, art):
    text = text_lesen(im_ordner(daten_ordner(), "projekte", name, art + ".md"))
    print()
    print(text.strip() or "(noch nichts eingetragen)")
    neu = _frage("Neuer Eintrag (leer = zurück): ")
    if neu:
        _tu("notiz", name=name, art=art, text=neu)


def _prompt_zeigen(name):
    frage = _frage("  Frage an das Modell (leer = keine): ")
    ergebnis = _tu("prompt", name=name, frage=frage)
    if not ergebnis:
        return
    daten = ergebnis["daten"]
    print("  Geschätzt %d Token:" % daten["token"])
    for block, token in daten["bloecke"]:
        _zeile("    %6d  %s" % (token, block))
    for warnung in daten["warnungen"]:
        _zeile("  ! %s" % warnung)
    while True:
        wahl = _frage("  1) ganz ansehen   2) im Daten-Repo ablegen   0) Zurück: ")
        if wahl == "1":
            _blaettern(ergebnis["prompt"])
        elif wahl == "2":
            _tu("prompt", name=name, frage=frage, speichern=True)
            return
        else:
            return


def projekt_menue(name):
    while True:
        p = dienste.projekt(name)["daten"]
        offen = len(_eintraege("aufgaben", name, False))
        print()
        _zeile("%s: %s" % (name, p["titel"] or "ohne Titel"))
        print("  1) Superprompt bearbeiten      Ziel, Erfolg, Geld und Zeit, Vorlieben")
        print("  2) Aufgaben                    %d offen" % offen)
        print("  3) Prozesse                    %d" % len(p["prozesse"]))
        print("  4) Anhänge                     %d" % len(p["anhaenge"]))
        print("  5) Entscheidungen")
        print("  6) Verlauf")
        print("  7) Master-Prompt ansehen       so bekommt ihn das große Modell")
        print("  0) Zurück")
        wahl = _frage("Auswahl [0-7]: ")
        if wahl == "1":
            _bearbeiten(lambda: dienste.projekt_ordner.lesen(name)["superprompt"], "superprompt", "superprompt.md",
                        name=name)
        elif wahl == "2":
            liste_menue("aufgaben", name)
        elif wahl == "3":
            _prozesse_menue(name)
        elif wahl == "4":
            _anhaenge_menue(name)
        elif wahl in ("5", "6"):
            _notizen(name, "entscheidungen" if wahl == "5" else "verlauf")
        elif wahl == "7":
            _prompt_zeigen(name)
        elif wahl in ("", "0"):
            return
        else:
            print("  Das gibt es hier nicht: %s" % wahl)


def _projekt_neu():
    titel = _frage("  Titel (z. B. Umzug planen): ")
    if not titel:
        return
    vorschlag = titel.lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        vorschlag = vorschlag.replace(alt, neu)
    vorschlag = re.sub(r"[^a-z0-9]+", "-", vorschlag).strip("-")[:40].strip("-")
    name = _frage("  Kurzname [%s]: " % vorschlag) or vorschlag
    ziel = _frage("  Ziel in einem Satz: ")
    if _tu("projekt_neu", name=name, titel=titel, ziel=ziel):
        projekt_menue(name)


# ---------------------------------------------------------------- Start

def _einrichten():
    print("\nKalender, Aufgaben und Projekte liegen in einem privaten GitHub-Repo. Es ist noch keins eingerichtet.")
    url = _frage("Adresse (git@github.com:<konto>/<repo>.git, leer = zurück): ")
    return bool(url) and _tu("einrichten", url=url) is not None


def _hauptmenue():
    while True:
        projekte = dienste.projekte()["daten"]
        stand = dienste.heute(14)["daten"]
        print("\nProjekte, Aufgaben und Kalender")
        _zeile("  %d Aufgaben überfällig · %d mit Frist in 14 Tagen · %d Termine in 14 Tagen" % (
            len(stand["ueberfaellig"]), len(stand["aufgaben"]), len(stand["termine"])))
        print("Projekte:")
        for nr, p in enumerate(projekte, 1):
            _zeile("  %2d) %-14s %s   (%d offen)" % (nr, p["name"], p["titel"], p["offene_aufgaben"]))
        if not projekte:
            print("  (keine, mit n anlegen)")
        print("  Nr) öffnen   n) neues Projekt   a) alle Aufgaben   k) Kalender   w) Wünsche")
        print("  l) Meine Lage   v) Meine Vorgaben (Geld, Zeit, Vorlieben)   s) Stand des Repos   0) Zurück")
        wahl = _frage("Auswahl: ").lower()
        i = _nummer(wahl, len(projekte))
        if i is not None:
            projekt_menue(projekte[i]["name"])
        elif wahl == "n":
            _projekt_neu()
        elif wahl in ("a", "k", "w"):
            liste_menue({"a": "aufgaben", "k": "kalender", "w": "wuensche"}[wahl])
        elif wahl in ("l", "v"):
            datei = "lage" if wahl == "l" else "vorgaben"
            _bearbeiten(lambda: text_lesen(im_ordner(daten_ordner(), datei + ".md")), "gemeinsam", datei + ".md",
                        datei=datei)
        elif wahl == "s":
            print(dienste.status()["text"])
        elif wahl in ("", "0"):
            return
        else:
            print("  Das gibt es hier nicht: %s" % wahl)


def starten():
    try:
        if not os.path.isdir(abgleich.git_ordner()) and not _einrichten():
            return 0
        while True:
            try:
                _hauptmenue()
                return 0
            except Fehler as e:
                print("  ❌ %s" % e)
                if not sys.stdin.isatty():
                    return 1
    except (Ende, KeyboardInterrupt):
        print()
        return 0
