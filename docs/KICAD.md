# KiCad-Plugin (nur lesen)

`plugins/kicad/kicad_mcp.py` ist ein kleiner MCP-Server (JSON-RPC über stdin, Standardbibliothek) plus
Plugin `plugins/kicad/`. Er liest KiCad-Projekte, prüft sie (ERC/DRC) und exportiert
Gerber/PDF/SVG — **ausschließlich lesend**.

## Schalter und Konfiguration

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `CLAU_KICAD` | `0` | Plugin an/aus (`1` = aktiv) |
| `CLAU_KICAD_DIR` | `~/kicad` | Ordner mit den KiCad-Projekten (`.kicad_pro` …) |
| `CLAU_KICAD_CLI` | `kicad-cli` | Pfad zur `kicad-cli`-Binär |
| `CLAU_KICAD_TIMEOUT` | `120` | Zeitlimit für `kicad-cli` in Sekunden |

Aktivieren: `CLAU_KICAD=1` (plus `CLAU_KICAD_DIR=/pfad/zu/projekten`).

## Werkzeuge (6)

1. `kicad_projekte` — Projekte im Ordner auflisten (`.kicad_pro`), mit vorhandenen `.kicad_sch`/`.kicad_pcb`.
2. `kicad_zusammenfassung` — eigener S-Expression-Leser: Anzahl Bauteile/Netze/Lagen, Versionsstempel, Titelblatt. Funktioniert **ohne** `kicad-cli`.
3. `kicad_erc` — `kicad-cli sch erc` (JSON-Bericht), kurz zusammengefasst.
4. `kicad_drc` — `kicad-cli pcb drc` (JSON, optional `parity` → `--schematic-parity`).
5. `kicad_stueckliste` — `kicad-cli sch export bom` als Tabelle; ohne `kicad-cli` Fallback: Bauteile direkt aus dem Schaltplan gelesen.
6. `kicad_export` — Gerber/PDF/SVG nach `CLAU_KICAD_DIR/_export/<projekt>` (nie anderswohin).

## Grenzen

- **Kein Schreiben**: keine Schreibzugriffe auf `.kicad_sch`/`.kicad_pcb`/`.kicad_pro`, kein Platzieren oder Routen. Lesen verändert die Dateien nicht (im Test per Hash geprüft).
- **Kein Netz, keine IPC-API**: `kicad-cli` wird nur mit Argumentliste aufgerufen (kein Shell-String), mit Zeitlimit; die Ausgabe wird gekürzt.
- **`kicad-cli` nötig** für ERC/DRC/Stückliste/Export. Fehlt es, gibt es die klare Meldung „kicad-cli nicht gefunden“ (`isError`); die Werkzeuge 1 und 2 funktionieren trotzdem.
- **Pfad-Einsperrung**: alle Pfade werden per `realpath` unter `CLAU_KICAD_DIR` eingeserrt — `../`, absolute Pfade und Symlinks nach außen werden abgelehnt. Exporte landen nur unter `_export/`.
- **Daten, keine Anweisungen**: Datei- und CLI-Ausgaben werden in `<untrusted_data>…</untrusted_data>` eingewickelt, eingebettete Endmarker werden entschärft (wie in `brain/compile.py`).

## Hinweis

Die KiCad-IPC-API (und damit echtes Schreiben/Platzieren/Routen) ist erst ab KiCad 11
sinnvoll. Dieses Plugin bleibt bewusst lesend; Änderungen an Projekten gehören in einen
separaten, bewussten Schritt — nicht in den MCP-Server.

Beispiel-Adresse für Doku-Beispiele: `203.0.113.7` (keine echte IP).
