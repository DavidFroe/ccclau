# Subagent: KiCad (Plugin)

## Ziel
KiCad als ccclau-Plugin `plugins/kicad/` (MCP-Server `kicad_mcp.py`): Schaltpläne und Platinen lesen, prüfen und kontrolliert ändern.
Vorbild für Aufbau und Brücke: `solidcraft_mcp.py` (CAD über eine Brücke), `matlab_mcp.py` (Programm auf anderem Rechner).

## Vor dem Start klären (sonst `Rückfrage` im Tracker, nichts raten)
- Auf welchem Rechner läuft KiCad, welche Version, ist `kicad-cli` im PATH? (`kicad-cli version`)
- Nur lesen und prüfen (ERC/DRC, Stückliste, Exporte) oder auch Änderungen?

## Mindestumfang (nur lesend/exportierend, sicher)
- `kicad_projekte()` Liste der Projekte im konfigurierten Ordner (`CLAU_KICAD_ROOT` in `clau.conf`)
- `kicad_erc(projekt)` und `kicad_drc(projekt)` über `kicad-cli sch erc` / `kicad-cli pcb drc`, Ergebnis als kurze Tabelle
- `kicad_stueckliste(projekt)` über `kicad-cli sch export bom`
- `kicad_export(projekt, art)` PDF/SVG/Gerber/STEP in einen Ausgabeordner `…/ausgabe/`
- `kicad_netzliste_lesen(projekt)` Netzliste/Bauteile lesen, ohne die Datei zu verändern

## Regeln
- Projektdateien (`.kicad_sch`, `.kicad_pcb`) nie überschreiben; Änderungen nur auf einer Kopie `<name>.ki-vorschlag.*` und als Diff melden.
- Pfade nur unterhalb von `CLAU_KICAD_ROOT` zulassen (kein `..`), Namen nicht in die Shell einsetzen (Liste statt String für `subprocess`).
- Plugin-Format und Schalter wie in `subagent_plugins.md`; Test mit Attrappe für `kicad-cli`, falls KiCad fehlt (melden, dass nicht echt geprüft).
- Wartet auf T-016 (Plugin-Gerüst). Nicht committen.

## Abgabe
Dateien, Testausgabe, welche Werkzeuge echt gegen KiCad liefen und welche nur gegen die Attrappe. Auftrag: `tracker/auftraege/kicad-2026-12-06.md`.
