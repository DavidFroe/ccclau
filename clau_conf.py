#!/usr/bin/env python3
"""Liest die globale clau-Konfiguration (~/.config/clau/clau.conf, Zeilen KEY="Wert").

Reihenfolge: Umgebungsvariable > globale Datei > Vorgabe. Die Datei liegt bewusst nicht im Repo.
"""
import os
import re

PFAD = os.environ.get("CLAU_GLOBAL_CONF") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "clau", "clau.conf")
PLATZHALTER_QQ = "http://quiteque.example:7077"
_ZEILE = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=("((?:[^"\\]|\\.)*)"|[^\s#]*)')


def lesen(pfad=None):
    werte = {}
    try:
        with open(pfad or PFAD, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                m = _ZEILE.match(zeile.strip())
                if m:
                    roh = m.group(3) if m.group(3) is not None else m.group(2)
                    werte[m.group(1)] = re.sub(r'\\(.)', r'\1', roh)
    except OSError:
        pass
    return werte


def get(key, default="", *umgebung):
    """Erst die Umgebung (key und weitere Namen), dann die Datei, dann die Vorgabe."""
    for name in (key,) + umgebung:
        if os.environ.get(name):
            return os.environ[name]
    return lesen().get(key) or default


def qq_url():
    return get("OWL_BASE_URL", PLATZHALTER_QQ, "QUITEQUE_URL").rstrip("/")
