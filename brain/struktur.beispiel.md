# Second Brain — Bereiche (Vorlage)

Der Wiki-Compiler ordnet jede Seite einem genau einen Bereich zu. Die Bereiche stehen
in `brain/wiki/_struktur.md` (diese Vorlage ist die Ausgangsbasis). Unbekannter Bereich
oder `"sicher": false` vom Modell → die Seite landet in `eingang` zur Durchsicht.

## Bereiche

- **personen** — Menschen, Kontakte, Rollen, Beziehungen
- **projekte** — laufende und abgeschlossene Projekte, Ziele, Meilensteine
- **vertraege** — Verträge, Vereinbarungen, Fristen, Kosten
- **technik** — Hardware, Software, Netz, Geräte, Konfigurationen
- **haushalt** — Wohnung, Finanzen, Alltagsdinge, Termine

## Regeln

- Jeder Seite genau ein `bereich` (kebab-case, aus der Liste oben).
- `thema` ist der kebab-case-Seitenname, `titel` der Menschentitel.
- `sicher` (true/false): wie sicher ist die Einordnung? Unsicher → `eingang`.
- `quelle`-Links (z. B. Paperless) bleiben an der Seite erhalten.
