"""Projektordner im Daten-Repo: Superprompt, Prozesse, Anhänge, Verlauf und Runden (docs/PROJEKTE.md)."""
import os
import re

from projekte import (NAME_RE, Fehler, daten_ordner, im_ordner, im_prompt,
                      name_pruefen, schreiben, text_lesen)
from projekte import listen

MAX_ANHANG = 1024 * 1024
_VORLAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vorlage_superprompt.md")
_UEBERSCHRIFT = re.compile(r"^#{1,6}\s+(.*)")
_ANHANG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(md|txt)")


def _projekt_ordner(name):
    return im_ordner(daten_ordner(), "projekte", name_pruefen(name))


def _vorhanden(ordner):
    if not os.path.isdir(ordner):
        raise Fehler("Das Projekt „%s“ gibt es nicht." % os.path.basename(ordner))


def _titel(text):
    """Die erste Überschrift eines Markdown-Textes, "" wenn keine."""
    for zeile in text.splitlines():
        m = _UEBERSCHRIFT.match(zeile)
        if m:
            return m.group(1).strip()
    return ""


def _runden(ordner):
    basis = os.path.join(ordner, "runden")
    if not os.path.isdir(basis):
        return []
    return sorted(d for d in os.listdir(basis)
                  if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) and os.path.isdir(os.path.join(basis, d)))


def _uebersicht(name, offen):
    ordner = _projekt_ordner(name)
    prozesse = im_ordner(ordner, "prozesse")
    anzahl = len([d for d in os.listdir(prozesse) if d.endswith(".md")]) if os.path.isdir(prozesse) else 0
    runden = _runden(ordner)
    return {"name": name, "titel": _titel(text_lesen(im_ordner(ordner, "superprompt.md"))),
            "prozesse": anzahl, "offene_aufgaben": offen.get(name, 0),
            "letzte_runde": runden[-1] if runden else ""}


def liste():
    """Alle Projekte mit Titel, Prozesszahl, offenen Aufgaben und letzter Runde."""
    basis = os.path.join(daten_ordner(), "projekte")
    if not os.path.isdir(basis):
        return []
    offen = {}
    for eintrag in listen.lesen("aufgaben")[0]:
        if not eintrag["erledigt"] and eintrag["projekt"]:
            offen[eintrag["projekt"]] = offen.get(eintrag["projekt"], 0) + 1
    ergebnis = []
    for name in sorted(os.listdir(basis)):
        if NAME_RE.fullmatch(name) and os.path.isdir(os.path.join(basis, name)):
            ergebnis.append(_uebersicht(name, offen))
    return ergebnis


def anlegen(name, titel, ziel=""):
    """Legt den Projektordner mit superprompt.md aus der Vorlage an."""
    titel, ziel = " ".join((titel or "").split()), (ziel or "").strip()
    if not titel:
        raise Fehler("Der Titel fehlt.")
    ordner = _projekt_ordner(name)
    if os.path.exists(ordner):
        raise Fehler("Projekt %s gibt es schon." % name)
    text = text_lesen(_VORLAGE).replace("{titel}", titel).replace("{ziel}", ziel)
    schreiben(os.path.join(ordner, "superprompt.md"), text)
    for unter in ("prozesse", "anhang", "runden"):
        os.makedirs(os.path.join(ordner, unter), exist_ok=True)
    return ordner


def lesen(name):
    """Alles über ein Projekt: Titel, Superprompt, Prozesse, Anhänge, letzte Runde."""
    ordner = _projekt_ordner(name)
    _vorhanden(ordner)
    prozesse_ordner = im_ordner(ordner, "prozesse")
    prozesse = []
    if os.path.isdir(prozesse_ordner):
        for datei in sorted(os.listdir(prozesse_ordner)):
            if datei.endswith(".md"):
                prozesse.append((datei[:-3], im_prompt(text_lesen(im_ordner(prozesse_ordner, datei)))))
    anhang_ordner = im_ordner(ordner, "anhang")
    anhaenge = sorted(os.listdir(anhang_ordner)) if os.path.isdir(anhang_ordner) else []
    runden = _runden(ordner)
    superprompt = text_lesen(im_ordner(ordner, "superprompt.md"))
    return {"name": name, "titel": _titel(superprompt), "superprompt": superprompt,
            "prozesse": prozesse, "anhaenge": anhaenge,
            "letzte_runde": runden[-1] if runden else ""}


def superprompt_schreiben(name, text):
    """Überschreibt superprompt.md."""
    ordner = _projekt_ordner(name)
    _vorhanden(ordner)
    schreiben(im_ordner(ordner, "superprompt.md"), text)


def _prozess_pfad(name, prozess):
    ordner = _projekt_ordner(name)
    _vorhanden(ordner)
    name_pruefen(prozess, "Prozessname")
    return im_ordner(ordner, "prozesse", prozess + ".md")


def prozess_lesen(name, prozess):
    """Text eines Prozesses, "" wenn er nicht existiert."""
    return text_lesen(_prozess_pfad(name, prozess))


def prozess_schreiben(name, prozess, text):
    """Schreibt einen Prozess (Kopfzeile `im_prompt: nein` nimmt ihn aus dem Prompt)."""
    pfad = _prozess_pfad(name, prozess)
    schreiben(pfad, text)


def _anhang_ordner(name):
    ordner = _projekt_ordner(name)
    _vorhanden(ordner)
    return im_ordner(ordner, "anhang")


def _anhang_name(dateiname):
    if not isinstance(dateiname, str) or not _ANHANG_RE.fullmatch(dateiname):
        raise Fehler("Anhang-Dateiname ungültig: Buchstaben ohne Umlaute, Ziffern, . _ -, Endung .md oder .txt.")
    return dateiname


def _freier_name(ordner, dateiname):
    """Dateiname, der noch frei ist; vorhandene werden zu name-2.md, name-3.md ..."""
    basis, endung = os.path.splitext(dateiname)
    kandidat, n = dateiname, 1
    while os.path.exists(os.path.join(ordner, kandidat)):
        n += 1
        kandidat = "%s-%d%s" % (basis, n, endung)
    return kandidat


def anhang_text(name, dateiname, text):
    """Hängt einen Anhang an; vorhandene Namen werden nie überschrieben."""
    ordner = _anhang_ordner(name)
    dateiname = _anhang_name(dateiname)
    if len(text.encode("utf-8")) > MAX_ANHANG:
        raise Fehler("Anhang ist größer als 1 MB.")
    pfad = im_ordner(ordner, _freier_name(ordner, dateiname))
    schreiben(pfad, text)
    return os.path.basename(pfad)


def anhang_datei(name, quelle):
    """Kopiert eine Datei in den Anhang-Ordner; gleiche Prüfungen wie anhang_text."""
    ordner = _anhang_ordner(name)
    dateiname = _anhang_name(os.path.basename(quelle))
    if not os.path.isfile(quelle):
        raise Fehler("Quelldatei %s gibt es nicht." % quelle)
    if os.path.getsize(quelle) > MAX_ANHANG:
        raise Fehler("Anhang ist größer als 1 MB.")
    ziel = im_ordner(ordner, _freier_name(ordner, dateiname))
    with open(quelle, "rb") as src, open(ziel, "wb") as dst:
        dst.write(src.read())
    return os.path.basename(ziel)


def datei_entfernen(name, datei):
    """Löscht einen Prozess oder Anhang (`prozesse/x.md`, `anhang/y.txt`); im git-Verlauf bleibt er erhalten."""
    ordner = _projekt_ordner(name)
    _vorhanden(ordner)
    unter, _, kurz = str(datei).partition("/")
    if unter not in ("prozesse", "anhang") or not _ANHANG_RE.fullmatch(kurz):
        raise Fehler("Löschen geht nur für prozesse/<name>.md und anhang/<datei>.")
    pfad = im_ordner(ordner, unter, kurz)
    if not os.path.isfile(pfad):
        raise Fehler("%s gibt es in %s nicht." % (datei, name))
    os.unlink(pfad)


def notieren(name, art, text, datum):
    """Hängt einen Eintrag mit Datum an verlauf.md oder entscheidungen.md an."""
    if art not in ("verlauf", "entscheidungen"):
        raise Fehler("Notieren gibt es nur für 'verlauf' und 'entscheidungen'.")
    ordner = _projekt_ordner(name)
    _vorhanden(ordner)
    pfad = im_ordner(ordner, art + ".md")
    alt = text_lesen(pfad)
    if alt and not alt.endswith("\n\n"):
        alt = alt.rstrip("\n") + "\n\n"
    schreiben(pfad, "%s## %s\n\n%s\n" % (alt, listen.datum_wert(datum), text))


def antwort_ablegen(name, text, datum):
    """Legt runden/<datum>/antwort.md an; vorhandene wird nie überschrieben."""
    datum = listen.datum_wert(datum)
    ordner = _projekt_ordner(name)
    _vorhanden(ordner)
    runden_ordner = im_ordner(ordner, "runden", datum)
    pfad = im_ordner(runden_ordner, _freier_name(runden_ordner, "antwort.md"))
    schreiben(pfad, text)
    return pfad