# Nur unter Windows über den python3-Platzhalter von clau geladen (plattform.sh): Python schreibt dort CRLF,
# bash behielte das "\r" in jeder $(...)-Ausgabe.
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(newline="\n")
    except Exception:
        pass
