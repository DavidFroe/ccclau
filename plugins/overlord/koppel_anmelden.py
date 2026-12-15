#!/usr/bin/env python3
"""ForceCommand des Spezial-Logins 'ccclau' (Server-Modus). Läuft als Benutzer ccclau OHNE Zugriff auf das Home des
eigentlichen Benutzers – deshalb eigenständig (nur Standardbibliothek) und von koppel_linux.sh nach /usr/local/lib/clau-koppeln kopiert.
Aufruf (aus der sshd-Konfiguration, nicht vom Client beeinflussbar):  koppel_anmelden.py <benutzer> <python> <overlord.py> [sudo]
Liest EINE JSON-Zeile (Anfrage des Clients) und reicht sie über die eng gefasste sudo-Regel an overlord.py koppel-anfrage weiter,
das als echter Benutzer die Prüfung und die Bestätigung am Server macht. Antwort: eine JSON-Zeile."""
import json
import os
import re
import subprocess
import sys

MAX_JSON = 4000
WARTEZEIT = 120


def fehler(text):
    print(json.dumps({"ok": False, "fehler": text}))
    return 1


def main(argv):
    if len(argv) < 4:
        return fehler("falsch aufgerufen")
    real, py, ovpy = argv[1:4]
    sudo = argv[4] if len(argv) > 4 else "/usr/bin/sudo"
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", real):
        return fehler("Benutzer ungültig")
    zeile = sys.stdin.readline(MAX_JSON + 1)
    if len(zeile) > MAX_JSON:
        return fehler("Anfrage zu groß")
    try:
        d = json.loads(zeile)
    except ValueError:
        return fehler("Anfrage unlesbar")
    if not isinstance(d, dict):
        return fehler("Anfrage ungültig")
    d["gesehen"] = (os.environ.get("SSH_CONNECTION", "").split() or [""])[0]
    try:
        p = subprocess.run([sudo, "-n", "-u", real, py, ovpy, "koppel-anfrage"], input=json.dumps(d) + "\n",
                           capture_output=True, text=True, timeout=WARTEZEIT + 30)
    except (subprocess.TimeoutExpired, OSError):
        return fehler("Keine Antwort des Servers")
    letzte = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    try:
        json.loads(letzte)
    except ValueError:
        return fehler("Server nicht bereit (sudo-Regel oder clau-Pfad prüfen)")
    print(letzte)
    return 0 if p.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
