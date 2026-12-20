"""Was auf diesem Rechner aktiv ist: Plugins, Subagenten-Vorlagen, Modelle und Presets.

Liefert einen Markdown-Text ohne Datum, ohne Pfade, Adressen oder Schlüssel. Was sich nicht
ermitteln lässt, fehlt einfach. Kein Netz (docs/PROJEKTE.md).
"""
import os
import re

from projekte import REPO, Fehler, im_ordner, text_lesen

_URL = re.compile(r"(?:https?|ftp|ssh|file)://\S+|\b(?:[\w-]+\.)+[a-z]{2,}(?::[0-9]{2,5})?\b")
_PFAD = re.compile(r"(?:^|[\s(=:])/(?:[^\s:]+|\Z)")
_SCHLUESSEL = re.compile(r"(?i)\b(?:api[ _-]?(?:key|token)|secret|passwort|password|token)\b\s*[:=]")


def _sauber(zeile):
    """Ein Wert, der in den Prompt darf: keine Adresse, kein Pfad, kein Schlüssel."""
    if _URL.search(zeile) or _PFAD.search(zeile) or _SCHLUESSEL.search(zeile):
        return ""
    return zeile.strip()


def _erster_satz(txt):
    for zeile in txt.splitlines():
        s = zeile.strip()
        if not s or s.startswith(("#", "<!--", "- ", "* ", "|", "---")):
            continue
        return re.split(r"(?<=[.!?])\s+", s, maxsplit=1)[0].strip()
    return ""


def _titel(txt):
    for zeile in txt.splitlines():
        if zeile.startswith("# "):
            return zeile[2:].strip()
    return ""


def _datei(ordner, *teile):
    """Text einer Datei unter ordner; leer, wenn sie fehlt oder aus dem Ordner herausführt."""
    try:
        return text_lesen(im_ordner(ordner, *teile))
    except (Fehler, OSError):
        return ""


def _plugins():
    """`- name — Titel: erster Satz der Persona` je aktivem Plugin."""
    aus = []
    try:
        import plugins
        for p in plugins.finden():
            if plugins.aktiv(p["name"]) != "1":
                continue
            persona = _datei(p["ordner"], p.get("persona") or "")
            zeile = "- %s — %s" % (p["name"], (p.get("titel") or p["name"]).strip())
            satz = _sauber(_erster_satz(persona))
            if satz:
                zeile += ": %s" % satz
            aus.append(zeile)
    except Exception:
        return []
    return sorted(aus)


def _subagenten():
    """`- name — Titel: kurze Beschreibung` je Vorlage in subagenten/ und subagenten/kurz/."""
    aus = []
    for ordner, muster, strip in (("subagenten", r"subagent_.+\.md", "subagent_"),
                                  ("subagenten/kurz", r".+_kurz\.md", "")):
        basis = os.path.join(REPO, ordner)
        try:
            namen = sorted(os.listdir(basis))
        except OSError:
            continue
        for datei in namen:
            if not re.fullmatch(muster, datei):
                continue
            txt = _datei(REPO, ordner, datei)
            name = datei[:-3]
            if strip and name.startswith(strip):
                name = name[len(strip):]
            beschreibung = _sauber(_titel(txt) or _erster_satz(txt))
            aus.append("- %s%s" % (name, " — " + beschreibung if beschreibung else ""))
    return sorted(set(aus))


def _modelle():
    """`- rolle: feld=wert, …` — gesetzte Werte, sonst die Standardangabe."""
    try:
        import rollen
        aus = []
        for rolle in rollen.ROLLEN:
            werte = []
            for feld in rollen.ERLAUBT[rolle]:
                wert = _sauber(rollen.wert(rolle, feld) or str(rollen.STANDARD[rolle].get(feld, "")))
                if wert:
                    werte.append("%s=%s" % (feld, wert))
            if werte:
                aus.append("- %s: %s" % (rolle, ", ".join(werte)))
    except Exception:
        return []
    return sorted(aus)


def _presets():
    """`- name: harness modell (effort) info` je Subagenten-Preset."""
    try:
        import rollen
        aus = []
        for p in rollen.presets():
            name = _sauber(str(p.get("name", "")))
            if not name:
                continue
            felder = [_sauber(str(p[k])) for k in ("harness", "modell", "effort") if p.get(k)]
            info = _sauber(str(p.get("info") or ""))
            zeile = "- %s: %s" % (name, " ".join(f for f in felder if f))
            if info:
                zeile += " (%s)" % info
            aus.append(zeile.rstrip(": "))
    except Exception:
        return []
    return sorted(aus)


def text():
    """Markdown mit Plugins, Subagenten-Vorlagen, Modellen je Rolle und Presets. Leer, wenn nichts zu zeigen ist."""
    bloecke = [("Plugins", _plugins()), ("Subagenten-Vorlagen", _subagenten()),
              ("Modelle je Rolle", _modelle()), ("Presets", _presets())]
    teile = ["## %s\n\n%s" % (titel, "\n".join(zeilen)) for titel, zeilen in bloecke if zeilen]
    return "\n\n".join(teile) + "\n" if teile else ""
