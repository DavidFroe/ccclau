# Auftrag an doku — README/Doku gegen den aktuellen Stand abgleichen (2026-12-07)

Erst `subagenten/subagent_doku.md` lesen. Dann `README.md`, `personas/README.md`, `LIZENZEN.md`, `tracker/auftraege/` und den Code (`clau.sh --help`, `plugins/*/plugin.json`, `front_instanz.py`, `brain/`, `brain_mcp.py`, `overlord.py`, `clau_spawn_mcp.py`).

## Ziel
Dokumentation und Code stimmen überein. Nichts Erfundenes: jede Aussage am Code/--help belegen.

## Erwartet
1. Liste der Abweichungen (Datei:Zeile): fehlende Features (Plugins brain/paperless/…, front_instanz.py, Second Brain compile/suche, Qode auf alten CPUs/`_cpu_alt`, sudo-Session für Qode, Personas 9, spawn-Katalog mit `art`), veraltete Aussagen, tote Links, falsche Befehle.
2. Behebung direkt in den Dokus (nur Markdown): kurze deutsche Abschnitte, kein Marketing. Neuer Abschnitt „Installation auf älteren CPUs (ohne SSE4.2)“ und „Second Brain (Überblick)“ in der README, wenn dort noch nichts steht.
3. Keine privaten IPs/Tokens/Pfade (Beispiel-IP 203.0.113.7, `$HOME` statt fester Pfade).
4. Kurzer Bericht `tracker/berichte/doku-abgleich-2026-12-07.md`: was geändert, was unklar blieb.

## Regeln
Nicht committen, nur Markdown ändern (kein Code). `tests/test_*.py` bleiben grün. Fortschritt mit `clau --fortschritt set` melden.
