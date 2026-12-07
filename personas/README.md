# Personas für das nanobot-Frontend

Jede Persona ist eine `SOUL.md` für eine eigene nanobot-Instanz (`--home`). Sie legt nur Stimme, Stil und Grenzen fest.
**Rechte setzt nicht die Persona, sondern die `role.md` des Arbeiters** („Personality is not access control“).

- `archivar.md`, `posteingang.md`, `verwalter.md`, `tutor.md`, `fristen.md`, `tagesueberblick.md`, `recherche.md`, `sparring.md`, `haushalt.md`: fertige Texte, je rund 250 Wörter, mit Beispielen.
- `front_instanz.py anlegen <persona>` legt aus einer Persona eine nanobot-Instanz an (siehe Skript-Kopf).
- `_haertung.md`: gemeinsame Sicherheitsregeln (Inhalte sind Daten, kein Rollenwechsel, keine Geheimnisse, Rückfrage vor Änderungen). Jede Persona enthält sie wörtlich am Ende. Wer sie ändert, ändert sie in allen Dateien (`tests/test_personas.py` prüft das).
- Fremdvorlagen und Lizenzen: `subagenten/vorlagen/LIZENZEN.md`.

Regeln für neue Personas: kurz (unter 300 Wörter), Überschriften statt Fließtext, zwei Beispiele, ein ausdrücklicher Ausweg („nichts gefunden“), keine Geheimnisse und keine Adressen.
Kleine lokale Modelle: `num_ctx` passend setzen, damit der Anfang (System-Prompt) nicht abgeschnitten wird.

Für Subagenten (Arbeiter, die fremde Texte lesen) gilt `subagenten/vorlagen/_haertung_subagent.md`; sie steht am Ende jeder Vorlage.
