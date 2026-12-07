# Auftrag an plugins — KiCad-Plugin als eigenes Repo vorbereiten (2026-12-07)

Erst `plugins/README.md` (Vertrag + Abschnitt „Plugin als eigenes Repo“), `plugins/kicad/`, `tests/test_kicad_mcp.py`, `docs/KICAD.md`, `plugins.py` (Vertragsprüfung `vertrag_pruefen`) lesen.

## Ziel
Ein fertiger Repo-Inhalt für `clau-plugin-kicad` im Ordner `/root/clau-plugin-kicad/` (eigenes `git init -b main`, EIN Commit „KiCad-Plugin für clau (nur lesen)“, Autor per `git -c user.name=DavidFroe -c user.email=noreply@users.noreply.github.com`). Noch NICHT pushen (David legt das GitHub-Repo an).

## Inhalt
- `plugin.json` (name `kicad`, Schalter `CLAU_KICAD`, mcp `kicad_mcp.py`, konfig wie bisher, `braucht: []`), `kicad_mcp.py` (aus `plugins/kicad/`, unverändert lauffähig ohne clau-Repo: nur Standardbibliothek)
- `tests/test_kicad_mcp.py` angepasst, so dass er IM Plugin-Repo läuft (Pfade relativ zum Repo), `python3 -m unittest discover -s tests` grün
- `README.md` (Deutsch, kurz: was, Werkzeuge, Installation `clau --plugin-add git@github.com:DavidFroe/clau-plugin-kicad.git`, Einschalten `CLAU_KICAD=1` + `CLAU_KICAD_DIR`, Grenzen: nur lesen, kicad-cli nötig), `docs/KICAD.md` übernehmen
- `LICENSE` MIT (Copyright 2026 DavidFroe), `.gitignore` (`__pycache__/`, `_export/`)
- Prüfen: `python3 <clau-repo>/plugins.py add /root/clau-plugin-kicad --yes` mit `CLAU_PLUGINS_USER` in einem Wegwerf-Ordner installiert sauber, Vertrag ok, dann wieder entfernen.

## Im clau-Repo (Arbeitsordner, nicht committen)
Kurzer Abschnitt in `plugins/README.md`: „Ausgelagerte Plugins“ mit Tabelle (kicad → clau-plugin-kicad, Status: vorbereitet). Das eingebaute `plugins/kicad` NICHT löschen (Umstellung erst, wenn das Repo auf GitHub liegt).

## Regeln
Nicht pushen, im clau-Repo nicht committen. Keine IPs/Tokens/echten E-Mail-Adressen. Nichts außerhalb von `/root/clau-plugin-kicad`, dem Klon und Wegwerf-Ordnern ändern. Fortschritt mit `clau --fortschritt set` melden.
