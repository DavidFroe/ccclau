"""Projekte, Kalender, Aufgaben und Superprompt (docs/PROJEKTE.md).

Der Code ist öffentlich, die Daten liegen nur im privaten Daten-Repo (CLAU_DATEN_DIR).
"""
import os
import re
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import clau_conf  # noqa: E402

NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")


class Fehler(Exception):
    """Fehler mit einem deutschen Satz, den der Nutzer direkt sehen darf."""


def daten_ordner():
    """Ordner des Daten-Repos. Wird bei jedem Aufruf neu gelesen (Tests setzen CLAU_DATEN_DIR)."""
    standard = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "clau", "daten")
    return os.path.abspath(os.path.expanduser(clau_conf.get("CLAU_DATEN_DIR", standard)))


def name_pruefen(name, was="Projektname"):
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise Fehler("%s ungültig: nur a-z, 0-9, - und _, höchstens 40 Zeichen." % was)
    return name


def im_ordner(basis, *teile):
    """Pfad unter basis; Fehler, wenn er (auch über Symlinks) hinausführt."""
    wurzel = os.path.realpath(basis)
    ziel = os.path.realpath(os.path.join(wurzel, *teile))
    if ziel != wurzel and not ziel.startswith(wurzel + os.sep):
        raise Fehler("Der Pfad führt aus dem Projektordner heraus.")
    return ziel


def text_lesen(pfad, default=""):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read()
    except FileNotFoundError:
        return default


def im_prompt(text):
    """False, wenn eine der ersten fünf Zeilen `im_prompt: nein` lautet."""
    return not any(re.fullmatch(r"\s*im_prompt:\s*nein\s*", z, re.I) for z in text.splitlines()[:5])


def schreiben(pfad, text):
    """Atomar schreiben (Temp-Datei im selben Ordner, dann ersetzen)."""
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(pfad))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, pfad)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
