"""Aufgaben, Wünsche und Kalender als Markdown-Zeilen (docs/PROJEKTE.md).

Felder durch " | " getrennt, der Text steht zuletzt und darf selbst "|" enthalten.
Leere Felder sind "-". Fremde Zeilen bleiben beim Schreiben unverändert an ihrem Platz.
"""
import datetime
import os
import random
import re

from projekte import Fehler, daten_ordner, name_pruefen, schreiben, text_lesen

ZEICHEN = "abcdefghjkmnpqrstuvwxyz23456789"
_KENNUNG_RE = re.compile(r"^- (\[[ x]\] )?([awt][a-z0-9]{4}) \| ")
_LISTEN = {
    "aufgaben": ("aufgaben.md", "a"),
    "wuensche": ("wuensche.md", "w"),
    "kalender": ("kalender.md", "t"),
}
_FELDER = {
    "aufgaben": ("erledigt", "prio", "frist", "dauer", "projekt", "text"),
    "wuensche": ("erledigt", "prio", "projekt", "text"),
    "kalender": ("datum", "zeit", "dauer", "projekt", "text"),
}


def _pfad(art):
    if art not in _LISTEN:
        raise Fehler("Unbekannte Liste: %r." % art)
    return os.path.join(daten_ordner(), _LISTEN[art][0])


def _kennung(buchstabe):
    return buchstabe + "".join(random.choice(ZEICHEN) for _ in range(4))


def dauer_minuten(wert):
    """'30m', '1h', '1h30m' oder '' -> Minuten; None bei ungültigem Wert."""
    if not wert:
        return 0
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?", wert)
    if not m or not (m.group(1) or m.group(2)):
        return None
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def dauer_text(minuten):
    if not minuten:
        return "-"
    stunden, rest = divmod(minuten, 60)
    if stunden and rest:
        return "%dh%dm" % (stunden, rest)
    if stunden:
        return "%dh" % stunden
    return "%dm" % rest


def datum_wert(wert):
    if not isinstance(wert, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", wert):
        raise Fehler("Datum ungültig: erwartet JJJJ-MM-TT.")
    try:
        datetime.date.fromisoformat(wert)
    except ValueError:
        raise Fehler("Datum ungültig: %s gibt es nicht." % wert)
    return wert


def zeit_wert(wert):
    if not isinstance(wert, str) or not re.fullmatch(r"\d{2}:\d{2}", wert):
        raise Fehler("Uhrzeit ungültig: erwartet HH:MM.")
    stunde, minute = map(int, wert.split(":"))
    if stunde > 23 or minute > 59:
        raise Fehler("Uhrzeit ungültig: %s." % wert)
    return wert


def text_wert(wert):
    if not isinstance(wert, str) or "\n" in wert or "\r" in wert:
        raise Fehler("Text darf keinen Zeilenumbruch enthalten.")
    return wert


def _wert_pruefen(art, feld, wert):
    if feld == "prio":
        if isinstance(wert, int) and 1 <= wert <= 5:
            return wert
        if isinstance(wert, str) and re.fullmatch(r"P[1-5]", wert):
            return int(wert[1])
        raise Fehler("Wichtigkeit ungültig: P1 bis P5.")
    if feld == "frist":
        return "" if wert in ("", "-") else datum_wert(wert)
    if feld == "dauer":
        if isinstance(wert, int):
            if wert < 0:
                raise Fehler("Dauer ungültig.")
            return wert
        if isinstance(wert, str):
            minuten = dauer_minuten("" if wert == "-" else wert)
            if minuten is None:
                raise Fehler("Dauer ungültig: erwartet 30m, 1h oder 1h30m.")
            return minuten
        raise Fehler("Dauer ungültig.")
    if feld == "datum":
        return "" if wert in ("", "-") else datum_wert(wert)
    if feld == "zeit":
        return "" if wert in ("", "-") else zeit_wert(wert)
    if feld == "projekt":
        return "" if wert in ("", "-") else name_pruefen(wert)
    if feld == "erledigt":
        return bool(wert)
    if not text_wert(wert).strip():
        raise Fehler("Der Text fehlt.")
    return wert.strip()


def _vollstaendig(art, eintrag):
    if not eintrag["text"]:
        raise Fehler("Der Text fehlt.")
    if art in ("aufgaben", "wuensche") and eintrag["prio"] is None:
        raise Fehler("Wichtigkeit fehlt.")
    if art == "kalender" and not eintrag["datum"]:
        raise Fehler("Datum fehlt.")


def _zeile_zerlegen(art, zeile):
    """(eintrag, None) oder (None, grund); grund nur, wenn die Zeile wie ein Eintrag aussieht."""
    m = _KENNUNG_RE.match(zeile)
    haengt = " | " in zeile and re.match(r"- \[[ x]\] |- t\S* \| ", zeile)
    if not m and not haengt:
        return None, None
    if not m:
        return None, "Kennung fehlt."
    haken, kennung = m.group(1), m.group(2)
    if art == "kalender":
        if haken:
            return None, "Kalendereintrag hat kein Häkchen-Feld."
        felder = zeile[m.end():].split(" | ", 3)
        if len(felder) < 4:
            return None, "Zu wenige Felder."
        datum, dauer, projekt, text = felder
        eintrag = {"id": kennung, "datum": "", "zeit": "", "dauer": 0, "projekt": "", "text": ""}
        if datum != "-":
            teile = datum.split(" ")
            try:
                eintrag["datum"] = datum_wert(teile[0])
            except Fehler:
                return None, "Datum ungültig."
            if len(teile) == 2:
                try:
                    eintrag["zeit"] = zeit_wert(teile[1])
                except Fehler:
                    return None, "Uhrzeit ungültig."
            elif len(teile) > 2:
                return None, "Uhrzeit ungültig."
    elif art == "aufgaben":
        if haken is None:
            return None, "Eintrag braucht '- [ ]' oder '- [x]'."
        felder = zeile[m.end():].split(" | ", 4)
        if len(felder) < 5:
            return None, "Zu wenige Felder."
        prio, frist, dauer, projekt, text = felder
        eintrag = {"id": kennung, "erledigt": haken == "[x] ", "prio": None, "frist": "", "dauer": 0, "projekt": "", "text": ""}
        if not re.fullmatch(r"P[1-5]", prio):
            return None, "Wichtigkeit ungültig."
        eintrag["prio"] = int(prio[1])
        if frist not in ("-", ""):
            try:
                eintrag["frist"] = datum_wert(frist)
            except Fehler:
                return None, "Frist ungültig."
    else:
        if haken is None:
            return None, "Eintrag braucht '- [ ]' oder '- [x]'."
        felder = zeile[m.end():].split(" | ", 2)
        if len(felder) < 3:
            return None, "Zu wenige Felder."
        prio, projekt, text = felder
        eintrag = {"id": kennung, "erledigt": haken == "[x] ", "prio": None, "projekt": "", "text": ""}
        if not re.fullmatch(r"P[1-5]", prio):
            return None, "Wichtigkeit ungültig."
        eintrag["prio"] = int(prio[1])
    if art != "wuensche":
        minuten = dauer_minuten("" if dauer in ("-", "") else dauer)
        if minuten is None:
            return None, "Dauer ungültig."
        eintrag["dauer"] = minuten
    if projekt not in ("-", ""):
        try:
            name_pruefen(projekt)
        except Fehler:
            return None, "Projektname ungültig."
        eintrag["projekt"] = projekt
    eintrag["text"] = "" if text == "-" else text
    return eintrag, None


def _zeile_bauen(art, eintrag):
    leer = lambda wert: wert if wert else "-"
    if art == "aufgaben":
        return "- [%s] %s | P%d | %s | %s | %s | %s" % (
            "x" if eintrag["erledigt"] else " ", eintrag["id"], eintrag["prio"],
            leer(eintrag["frist"]), dauer_text(eintrag["dauer"]),
            leer(eintrag["projekt"]), leer(eintrag["text"]))
    if art == "wuensche":
        return "- [%s] %s | P%d | %s | %s" % (
            "x" if eintrag["erledigt"] else " ", eintrag["id"], eintrag["prio"], leer(eintrag["projekt"]), leer(eintrag["text"]))
    datum = eintrag["datum"]
    if eintrag["zeit"]:
        datum += " " + eintrag["zeit"]
    return "- %s | %s | %s | %s | %s" % (
        eintrag["id"], leer(datum), dauer_text(eintrag["dauer"]),
        leer(eintrag["projekt"]), leer(eintrag["text"]))


def _zeitpunkt(eintrag):
    return datetime.datetime.fromisoformat(eintrag["datum"] + " " + eintrag["zeit"])


def _ueberschneidung(art, eintrag, eigene_id=None):
    """Der erste Termin, mit dem sich eintrag überschneidet; nur mit Uhrzeit und Dauer."""
    if art != "kalender" or not eintrag["zeit"] or not eintrag["dauer"]:
        return None
    start = _zeitpunkt(eintrag)
    ende = start + datetime.timedelta(minutes=eintrag["dauer"])
    for other in lesen(art)[0]:
        if other["id"] == eigene_id or not other["zeit"] or not other["dauer"]:
            continue
        os_start = _zeitpunkt(other)
        os_ende = os_start + datetime.timedelta(minutes=other["dauer"])
        if start < os_ende and os_start < ende:
            return other
    return None


def lesen(art):
    """Einträge und kaputte Zeilen der Liste; fehlende Datei ergibt leere Listen."""
    eintraege, kaputt, gesehen = [], [], set()
    for nr, zeile in enumerate(text_lesen(_pfad(art)).split("\n"), 1):
        eintrag, grund = _zeile_zerlegen(art, zeile)
        if eintrag is None:
            if grund:
                kaputt.append((nr, zeile, grund))
            continue
        if eintrag["id"] in gesehen:
            kaputt.append((nr, zeile, "doppelte Kennung %s" % eintrag["id"]))
            continue
        gesehen.add(eintrag["id"])
        eintraege.append(eintrag)
    return eintraege, kaputt


def anlegen(art, trotzdem=False, **felder):
    """Hängt einen Eintrag an; prüft Felder und Kalender-Überschneidungen."""
    for name in felder:
        if name not in _FELDER[art]:
            raise Fehler("Feld %s gibt es für diese Liste nicht." % name)
    if art == "aufgaben":
        eintrag = {"id": _kennung("a"), "erledigt": False, "prio": None, "frist": "", "dauer": 0, "projekt": "", "text": ""}
    elif art == "wuensche":
        eintrag = {"id": _kennung("w"), "erledigt": False, "prio": None, "projekt": "", "text": ""}
    else:
        eintrag = {"id": _kennung("t"), "datum": "", "zeit": "", "dauer": 0, "projekt": "", "text": ""}
    for feld, wert in felder.items():
        eintrag[feld] = _wert_pruefen(art, feld, wert)
    _vollstaendig(art, eintrag)
    treffer = _ueberschneidung(art, eintrag)
    if treffer and not trotzdem:
        raise Fehler("Überschneidung mit dem Termin '%s'." % treffer["text"])
    pfad = _pfad(art)
    alt = text_lesen(pfad)
    if alt and not alt.endswith("\n"):
        alt += "\n"
    schreiben(pfad, alt + _zeile_bauen(art, eintrag) + "\n")
    return eintrag


def aendern(art, kennung, trotzdem=False, **felder):
    """Ändert nur diese Zeile; gleiche Prüfungen wie anlegen."""
    pfad = _pfad(art)
    zeilen = text_lesen(pfad).split("\n")
    index = None
    for i, zeile in enumerate(zeilen):
        m = _KENNUNG_RE.match(zeile)
        if m and m.group(2) == kennung:
            index = i
            break
    if index is None:
        raise Fehler("Eintrag %s nicht gefunden." % kennung)
    eintrag, _ = _zeile_zerlegen(art, zeilen[index])
    if eintrag is None:
        raise Fehler("Eintrag %s ist beschädigt." % kennung)
    for name in felder:
        if name not in _FELDER[art]:
            raise Fehler("Feld %s gibt es für diese Liste nicht." % name)
    for feld, wert in felder.items():
        eintrag[feld] = _wert_pruefen(art, feld, wert)
    _vollstaendig(art, eintrag)
    treffer = _ueberschneidung(art, eintrag, eigene_id=kennung)
    if treffer and not trotzdem:
        raise Fehler("Überschneidung mit dem Termin '%s'." % treffer["text"])
    zeilen[index] = _zeile_bauen(art, eintrag)
    schreiben(pfad, "\n".join(zeilen))
    return eintrag


def entfernen(art, kennung):
    """Löscht die Zeile des Eintrags und gibt ihn zurück."""
    pfad = _pfad(art)
    zeilen = text_lesen(pfad).split("\n")
    for i, zeile in enumerate(zeilen):
        m = _KENNUNG_RE.match(zeile)
        if m and m.group(2) == kennung:
            eintrag, _ = _zeile_zerlegen(art, zeile)
            if eintrag is None:
                raise Fehler("Eintrag %s ist beschädigt." % kennung)
            zeilen.pop(i)
            schreiben(pfad, "\n".join(zeilen))
            return eintrag
    raise Fehler("Eintrag %s nicht gefunden." % kennung)


def anstehend(tage, heute):
    """Termine und Aufgaben von heute bis heute + tage, plus überfällige Aufgaben."""
    if isinstance(heute, datetime.date):
        heute = heute.isoformat()
    else:
        heute = datum_wert(heute)
    ende = (datetime.date.fromisoformat(heute) + datetime.timedelta(days=tage)).isoformat()
    termine, aufgaben, ueberfaellig = [], [], []
    for eintrag in lesen("kalender")[0]:
        if eintrag["datum"] and heute <= eintrag["datum"] <= ende:
            termine.append(eintrag)
    for eintrag in lesen("aufgaben")[0]:
        if eintrag["erledigt"] or not eintrag["frist"]:
            continue
        if heute <= eintrag["frist"] <= ende:
            aufgaben.append(eintrag)
        elif eintrag["frist"] < heute:
            ueberfaellig.append(eintrag)
    termine.sort(key=lambda e: (e["datum"], e["zeit"]))
    aufgaben.sort(key=lambda e: (e["frist"], e["prio"]))
    ueberfaellig.sort(key=lambda e: (e["frist"], e["prio"]))
    return {"termine": termine, "aufgaben": aufgaben, "ueberfaellig": ueberfaellig}