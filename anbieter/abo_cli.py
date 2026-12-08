"""Abo-Brücke über ein externes CLI (anthropic → offizielles `claude`).

Die Anmeldung macht das externe CLI selbst (dort `/login`). clau prüft nur,
ob das Programm vorhanden ist, zeigt die Anleitung und nutzt es als Brücke.
Kein Token-Auslesen aus fremden Dateien — der Aufruf läuft über die
Standardbibliothek (subprocess) und das CLI verwaltet seine eigenen Daten.
"""
import shutil
import subprocess


def vorhanden(programm="claude"):
    """Pfad zum externen CLI liefern oder None, wenn es nicht gefunden wird."""
    return shutil.which(programm)


def anleitung(programm="claude"):
    """Anleitungstext: die Anmeldung läuft über das externe CLI."""
    return (
        f"Die Abo-Anmeldung läuft über das offizielle '{programm}'-CLI.\n"
        f"  1. '{programm}' starten und dort '/login' wählen (Browser-Anmeldung).\n"
        f"  2. Danach ist '{programm}' angemeldet; clau nutzt es als Brücke.\n"
        "clau liest dabei keine Token aus fremden Dateien."
    )


def pruefen(programm="claude", ausgabe=print):
    """Prüfen, ob das CLI da ist, und die passende Meldung ausgeben.

    Liefert 0, wenn das CLI vorhanden ist, sonst 1.
    """
    pfad = vorhanden(programm)
    if pfad:
        ausgabe(f"✓ '{programm}' gefunden: {pfad}")
        ausgabe("Die Anmeldung läuft dort selbst — clau nutzt es als Brücke.")
        return 0
    ausgabe(f"'{programm}' wurde nicht gefunden. Bitte das offizielle CLI installieren.")
    ausgabe(anleitung(programm))
    return 1


def aufruf(programm="claude", args=(), timeout=30):
    """Das externe CLI ausführen und (stdout, stderr, exit) liefern.

    Nur für kurze, nicht-interaktive Prüfaufrufe gedacht. Fehler werden als
    Exception nach oben gereicht; der Token landet nie in der Ausgabe.
    """
    p = subprocess.run([programm, *args], capture_output=True, text=True, timeout=timeout)
    return p.stdout, p.stderr, p.returncode
