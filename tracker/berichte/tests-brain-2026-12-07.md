# Testbericht — front_instanz, brain_mcp, Suche (2026-12-07)

Auftrag: `tracker/auftraege/tests-2026-12-07-brain.md`. Alle Tests ohne Netz, in
Wegwerf-HOME/-Ordner. Neue Datei `tests/test_brain_mcp.py`, Ergänzungen in
`tests/test_front.py` und `tests/test_suche.py`. Nicht committet.

Gesamt: **54 Tests grün** (brain_mcp 14, suche 16, front 24). Zwei Befunde im
Quellcode (sicher, aber nicht das erwartete Fehlerbild) — siehe unten, nicht behoben.

## brain_mcp (JSON-RPC über stdin)

| Punkt | Ergebnis | Beleg | Fehler |
|---|---|---|---|
| initialize | ok | `rpc(initialize)` → `protocolVersion`, `serverInfo.name=brain`, `capabilities.tools` | — |
| tools/list | ok | `rpc(tools/list)` → genau `wissen_suchen`, `frage` in properties+required | — |
| tools/call mit Treffer | ok | `aufruf("Kaffee")` → isError=false, "kaffee" im Text | — |
| ohne Treffer | ok | `aufruf("xyzquux")` → isError=false, "nichts gefunden", kein `<untrusted_data>` | — |
| leere Frage | ok | `aufruf("")`/`aufruf("   ")` → isError=true, "Keine Frage" | — |
| überlange Frage | ok | `aufruf("Kaffee "+Wort*200)` → antwortet, kein Absturz | — |
| n außerhalb 1..20 | ok | `aufruf("Kaffee", n=0/999/-5)` → isError=false (wird eingeglättet) | — |
| unbekanntes Werkzeug | ok | `tools/call name=etwas_unbekanntes` → isError=true, "unbekannt" | — |
| Treffer in `<untrusted_data>` | ok | `aufruf("Kaffee")` → ≥1 Öffnung + ≥1 Schließung | — |
| eingebettetes `</untrusted_data>` im Wiki-Text | ok | Seite mit `…</untrusted_data>…` → Daten intakt, genau 1 Öffnung, Schließung am Ende (eingebettetes Tag ist Daten) | — |

## Suche (brain/suche.py)

| Punkt | Ergebnis | Beleg | Fehler |
|---|---|---|---|
| Umlaute / Groß-Klein | ok | `fts("KAFFEE")`/`fts("kaffee")`/`fts("KaffeE")` → alle "kaffee" | — |
| Sonderzeichen `"`,`*`,`NEAR`,`-` | ok | `fts`/`suchen` mit `Kaffee "`, `Kaffee *`, `Kaffee NEAR Tee`, `Kaffee -`, `*** ""`, `"*NEAR-` → keine SQL-/FTS-Fehler | — |
| geänderte Datei → Index aktuell | ok (bestehend) | `test_inkrement_geaenderte_seite_wird_neu_gesucht` | — |
| gelöschte Datei verschwindet | ok (bestehend) | `test_geloeschte_seite_wird_entfernt` | — |
| Wiki wird nie verändert | ok | SHA-256 aller Wiki-Dateien vor/nach `suchen` identisch | — |

## front (front_instanz.py)

| Punkt | Ergebnis | Beleg | Fehler |
|---|---|---|---|
| Pfad-Trick `../x`, `a/b` | ok | `anlegen --name '../x'`/`a/b`/`x/../../etc` → rc≠0, "ungültig" | — |
| Punkt im Namen | ok | `--name a.b` → rc≠0 | — |
| leerer Name | **Befund** | `--name ""` → rc=0, fällt auf Persona-Namen zurück | s. u. (1) |
| sehr langer Name (300 Z) | **Befund** | `--name a*300` → rc≠0, aber unbehaltener Traceback | s. u. (2) |
| zweites `anlegen` überschreibt nicht | ok (bestehend) | `test_doppelte_instanz` → "existiert bereits" | — |
| Token nur in config.json | ok | `token` via stdin → Token nur in `config.json`, in keiner anderen Instanz-Datei | — |
| config-Rechte 600 | ok | `stat` config.json → `0o600` (nach anlegen und nach token) | — |
| `liste` zeigt Token nicht | ok | nach `token` → "GEHEIMER_TOKEN_77" nicht im `liste`-Output | — |
| leerer Token abgelehnt | ok | `token` mit stdin `\n` → rc≠0, "leerer Token" | — |

## Befunde im Quellcode (nicht behoben)

1. **Leerer Instanz-Name wird nicht abgelehnt.** `front_instanz.py:216`
   `name = name or persona` — `--name ""` fällt still auf den Persona-Namen
   zurück und legt die Instanz an. Sicher (kein Verzeichnis-Ausbruch), aber
   nicht die im Auftrag erwartete Ablehnung. Erwartet wäre eine saubere
   `fehler("…")`-Ablehnung bei leerem `--name`.

2. **Sehr langer Name → unbehalteter Traceback.** Die regex `^[a-z0-9_-]+$`
   (`front_instanz.py:28`) lässt Namen über 255 Zeichen durch. Das Schreiben
   bricht dann in `schreib_datei`/`os.makedirs` mit `OSError: [Errno 36] File
   name too long` ab (`front_instanz.py:229` → `:117`). Ergebnis: keine Instanz,
   kein Ausbruch — aber ein rohes Traceback statt einer sauberen Fehlermeldung.
   Ein Längen-Check (z. B. ≤255) vor dem Anlegen würde das sauber abfangen.

Beide Fälle sind sicher (kein Ausbruch aus dem front-Ordner, keine Instanz mit
ungültigem Namen), daher nur Befund, kein Sicherheitsfehler.

## Ausführung

```
python3 tests/test_brain_mcp.py   # Ran 14 tests — OK
python3 tests/test_suche.py       # Ran 16 tests — OK
python3 tests/test_front.py       # Ran 24 tests — OK
```
