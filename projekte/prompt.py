"""Baut den täglichen Prompt für ein Projekt (docs/PROJEKTE.md).

Schreibt nichts; `ablegen` ist der einzige Teil, der etwas im Daten-Repo hinterlässt.
"""
import datetime
import os
import re

import clau_conf
from projekte import REPO, Fehler, daten_ordner, im_ordner, im_prompt, name_pruefen, schreiben, text_lesen
from projekte import arsenal, listen

TAGE = 14
GRENZE = 272000
_VERTRAG = os.path.join(REPO, "projekte", "vertrag.md")
_DATEN_DATEIEN = ("vorgaben.md", "lage.md")
_TOKEN_FACTOR = 3.5
# api_key, api-key, token=…, Passwort: … — der Wert selbst wird nie ausgegeben
_SCHLUESSEL = re.compile(r"(?i)\b(?:api[ _-]?[a-z]*[ _-]?(?:key|token)|token|secret|passwort|password|kennwort|pin)\b\s*[:=]\s*\S"
                         r"|\b(?:sk-|ghp_|github_pat_|xox[bp]-|AKIA)[A-Za-z0-9_-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY")
_WOCHENTAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


def _token(text):
    return int(len(text) / _TOKEN_FACTOR)


def _block(titel, text):
    if titel == "vertrag.md":          # der Auftrag selbst, keine Unterlage
        return text.strip()
    if titel in ("arsenal", "heute"):
        return "<%s>\n%s\n</%s>" % (titel, text.strip(), titel)
    return '<datei name="%s">\n%s\n</datei>' % (titel, text.strip())


def _ordner_dateien(basis, unter):
    """(Dateiname, Text) eines Unterordners alphabetisch; Prozesse mit `im_prompt: nein` fehlen."""
    try:
        namen = sorted(os.listdir(im_ordner(basis, unter)))
    except OSError:
        return []
    aus = []
    for datei in namen:
        pfad = im_ordner(im_ordner(basis, unter), datei)
        if not datei.endswith((".md", ".txt")) or not os.path.isfile(pfad):
            continue
        text = text_lesen(pfad)
        if unter == "prozesse" and not im_prompt(text):
            continue
        aus.append(("%s/%s" % (unter, datei), text))
    return aus


def _stabil(name, modelle):
    """(Titel, Text) aller Blöcke, die nichts mit dem Tag zu tun haben; leere Dateien fehlen."""
    basis = os.path.join(daten_ordner(), "projekte", name)
    out = [("vertrag.md", text_lesen(_VERTRAG)), ("arsenal", arsenal.text(modelle))]
    out.append(("superprompt.md", text_lesen(im_ordner(basis, "superprompt.md"))))
    out += [(datei, text_lesen(im_ordner(daten_ordner(), datei))) for datei in _DATEN_DATEIEN]
    for unter in ("prozesse", "anhang"):
        out += _ordner_dateien(basis, unter)
    out += [(datei, text_lesen(im_ordner(basis, datei))) for datei in ("entscheidungen.md", "verlauf.md")]
    return [(titel, text) for titel, text in out if text.strip()]


def _aufgabe(e):
    zeile = "%s | P%d" % (e["id"], e["prio"])
    dauer = listen.dauer_text(e["dauer"]) if "dauer" in e else ""
    for feld, wert in (("Frist", e.get("frist", "")), ("Dauer", dauer), ("Projekt", e["projekt"])):
        if wert:
            zeile += " | %s %s" % (feld, wert)
    return "%s — %s" % (zeile, e["text"])


def _termin(e):
    zeit = " " + e["zeit"] if e["zeit"] else ""
    dauer = " | %s" % listen.dauer_text(e["dauer"]) if e["dauer"] else ""
    projekt = " | %s" % e["projekt"] if e["projekt"] else ""
    return "- %s%s%s%s — %s" % (e["datum"], zeit, dauer, projekt, e["text"])


def _tag(name, frage, datum, modelle):
    """Der Teil des Prompts, der jeden Tag anders aussieht."""
    wochentag = _WOCHENTAGE[datetime.date.fromisoformat(datum).weekday()]
    aus = ["Datum: %s, %s" % (datum, wochentag)]
    termine = listen.anstehend(TAGE, datum)["termine"]      # alle Projekte teilen sich den Kalender
    alle = sorted((e for e in listen.lesen("aufgaben")[0] if not e["erledigt"]),
                  key=lambda e: (e["frist"] or "9999", e["prio"]))
    spaet = [e for e in alle if e["frist"] and e["frist"] < datum]
    offen = [e for e in alle if e not in spaet]
    for titel, eintraege in (("überfällige Aufgaben dieses Projekts", [e for e in spaet if e["projekt"] == name]),
                             ("überfällige Aufgaben übriger Projekte", [e for e in spaet if e["projekt"] != name]),
                             ("offene Aufgaben dieses Projekts", [e for e in offen if e["projekt"] == name]),
                             ("offene Aufgaben übriger Projekte", [e for e in offen if e["projekt"] != name])):
        if eintraege:
            aus.append("\n## %s\n%s" % (titel, "\n".join(_aufgabe(e) for e in eintraege)))
    if termine:
        aus.append("\n## Termine der nächsten %d Tage\n%s" % (TAGE, "\n".join(_termin(e) for e in termine)))
    wuensche = [e for e in listen.lesen("wuensche")[0] if not e["erledigt"]]
    if wuensche:
        aus.append("\n## Wünsche\n%s" % "\n".join(_aufgabe(e) for e in wuensche))
    weg = arsenal.nicht_erreichbar(modelle)
    if weg:
        aus.append("\n## Modelle, die gerade nicht antworten\n%s" % ", ".join(weg))
    if frage:
        aus.append("\n## Frage\n%s" % frage.strip())
    return "\n".join(aus)


def _grenze():
    try:
        return int(clau_conf.get("CLAU_FRONTIER_GRENZE", str(GRENZE)))
    except ValueError:
        return GRENZE


def _warnungen(dateien, token):
    aus = []
    grenze = _grenze()
    if token >= grenze:
        aus.append("Der Prompt überschreitet die Grenze von %d Token (geschätzt %d)." % (grenze, token))
    for art in ("kalender", "aufgaben", "wuensche"):
        for nr, _, grund in listen.lesen(art)[1]:
            aus.append("%s.md:%d fehlt im Prompt, die Zeile passt nicht: %s" % (art, nr, grund))
    for name, text in dateien:
        for nr, zeile in enumerate(text.splitlines(), 1):
            if _SCHLUESSEL.search(zeile):
                aus.append("%s:%d enthält etwas wie einen Schlüssel oder ein Passwort (Wert nicht angezeigt)." % (name, nr))
    return aus


def bauen(name, frage="", datum=None):
    """Prompt für ein Projekt: {text, stabil, bloecke, token, dateien, warnungen}. Schreibt nichts."""
    name_pruefen(name)
    if not os.path.isdir(im_ordner(daten_ordner(), "projekte", name)):
        raise Fehler("Das Projekt „%s“ gibt es nicht." % name)
    datum = datetime.date.today().isoformat() if datum is None else listen.datum_wert(datum)
    modelle = arsenal.modelle_holen()
    bloecke = _stabil(name, modelle) + [("heute", _tag(name, frage, datum, modelle))]
    texte = [(titel, _block(titel, text)) for titel, text in bloecke]
    stabil = "\n\n".join(block for titel, block in texte if titel != "heute")
    dateien = [titel for titel, _ in bloecke if titel not in ("arsenal", "heute")]
    token = sum(_token(block) for _, block in texte)
    return {"text": "\n\n".join(block for _, block in texte), "stabil": stabil,
            "bloecke": [(titel, _token(block)) for titel, block in texte], "token": token,
            "dateien": dateien,
            "warnungen": ([] if modelle else ["Die Modellliste von QuiteQue fehlt: keine Verbindung."])
            + _warnungen(bloecke, token)}


def ablegen(name, ergebnis, datum):
    """Legt den Prompt als runden/<datum>/prompt.md ab; vorhandene Dateien bleiben, es folgt -2, -3 …"""
    name_pruefen(name)
    datum = listen.datum_wert(datum)
    ordner = im_ordner(daten_ordner(), "projekte", name, "runden", datum)
    pfad = os.path.join(ordner, "prompt.md")
    nr = 1
    while os.path.exists(pfad):
        nr += 1
        pfad = os.path.join(ordner, "prompt-%d.md" % nr)
    schreiben(pfad, ergebnis if ergebnis.endswith("\n") else ergebnis + "\n")
    return pfad
