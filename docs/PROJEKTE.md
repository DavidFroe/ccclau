# Projekte, Kalender und Superprompt

Fester Teil von ccclau. Ein sehr starkes Modell (Frontier) plant, ccclau führt aus, der Mensch ist eine eingeplante
Ressource. Stufe 1 (dieses Dokument): Daten-Repo, Kalender, Aufgaben, Projekte und Prompt-Bau. Den fertigen Prompt
kopiert man von Hand in ein Modell und liest die Antwort wieder ein. Der Aufruf per API und die Ausführung über
`stufen.py` folgen später.

Der Code ist öffentlich, die Daten liegen nur im privaten Daten-Repo. Ohne eingerichtetes Daten-Repo ändert sich an
ccclau nichts.

## Daten-Repo

Ordner: `CLAU_DATEN_DIR` (Umgebung > `clau.conf`), Standard `~/.local/share/clau/daten`.

```
.gitattributes          Listen mit merge=union
kalender.md  aufgaben.md  wuensche.md  lage.md  vorgaben.md
projekte/<name>/
  superprompt.md        Ziel, Nicht-Ziele, Erfolg, Geld, Zeit, Vorlieben
  prozesse/*.md         eine Datei je Prozess; Kopfzeile `im_prompt: nein` nimmt sie aus dem Prompt
  anhang/*.md
  entscheidungen.md  verlauf.md
  runden/JJJJ-MM-TT/    prompt.md  antwort.md
```

Projekt- und Prozessnamen: `[a-z0-9][a-z0-9_-]{0,39}`.

## Zeilenformat der Listen

Felder durch ` | ` getrennt, der Text steht zuletzt und darf selbst `|` enthalten. Leeres Feld = `-`.

```
aufgaben.md   - [ ] a7k3m | P1 | 2026-12-22 | 30m | bewerbung | Unterlagen abschicken
wuensche.md   - [ ] w2p9x | P3 | - | Fortschritt auch im Web zeigen
kalender.md   - t4h8c | 2026-12-22 10:00 | 1h | bewerbung | Gespräch
```

- Aufgaben: Kennung, Wichtigkeit P1–P5, Frist, Dauer, Projekt, Text. Erledigt = `[x]`.
- Wünsche: Kennung, Wichtigkeit, Projekt, Text.
- Kalender: Kennung, Datum mit oder ohne Uhrzeit, Dauer, Projekt, Text.
- Dauer: `30m`, `1h`, `1h30m` oder `-`.
- Kennung: Buchstabe der Liste (`a`, `w`, `t`) und vier zufällige Zeichen aus `abcdefghjkmnpqrstuvwxyz23456789`. Zufällig,
  damit zwei Rechner gleichzeitig anlegen können.
- Alle anderen Zeilen (Überschriften, Freitext, kaputte Einträge) bleiben beim Schreiben unverändert an ihrem Platz.

## Module (Paket `projekte/`, nur Standardbibliothek)

Alle Fehler, die der Nutzer sehen soll: `projekte.Fehler("deutscher Satz")`. Dateien werden atomar geschrieben
(`projekte.schreiben`). Nur `abgleich` ruft git auf.

### `listen.py`
Arbeitet nur auf Dateien im Datenordner. `art` ist `aufgaben`, `wuensche` oder `kalender`.

- `lesen(art) -> (eintraege, kaputt)`: Einträge als dict. Schlüssel Aufgaben: `id, erledigt, prio, frist, dauer, projekt,
  text`; Wünsche: `id, erledigt, prio, projekt, text`; Kalender: `id, datum, zeit, dauer, projekt, text`. Leere Felder sind
  `""`, `prio` ist int, `dauer` ist Minuten als int oder `0`. `kaputt` ist eine Liste `(zeilennummer, zeile, grund)`: Zeilen,
  die wie ein Eintrag aussehen (`- [ ] …` oder `- t…` mit ` | `), aber nicht passen, dazu doppelte Kennungen.
- `anlegen(art, trotzdem=False, **felder) -> eintrag`: prüft Felder, hängt an. Kalender: überschneidet sich ein Termin mit
  Uhrzeit und Dauer mit einem vorhandenen, `Fehler` mit dessen Text, außer bei `trotzdem=True`. Aneinander grenzende
  Termine überschneiden sich nicht.
- `aendern(art, id, trotzdem=False, **felder) -> eintrag`: ändert nur diese Zeile; gleiche Prüfungen.
- `entfernen(art, id) -> eintrag`
- `anstehend(tage, heute) -> {"termine": […], "aufgaben": […], "ueberfaellig": […]}`: Termine von heute bis heute + `tage`,
  offene Aufgaben mit Frist in diesem Zeitraum, offene Aufgaben mit vergangener Frist. Jeweils nach Datum, dann `prio`.

### `abgleich.py`
- `einrichten(url) -> str`: klont nach `daten_ordner()`. Leeres Repo: Grundgerüst anlegen, commit, push. Vorhandener Ordner
  mit anderem Inhalt: `Fehler`, nichts anfassen.
- `holen() -> str`: `fetch` und `rebase` auf den Upstream. Ergebnis `ok`, `offline` oder `konflikt`. Bei Konflikt
  `rebase --abort`: lokale Commits bleiben, nichts geht verloren.
- `aendern(funktion, nachricht) -> (ergebnis, status)`: Dateisperre nehmen, `holen`, `funktion()` aufrufen, alle Änderungen
  committen, `schieben`. Status `ok`, `offline`, `konflikt`, `nicht_privat`, `pruefung_offen`, `ohne_remote` oder
  `unveraendert`. Wirft `funktion`, werden ihre halben Änderungen zurückgenommen und der Fehler weitergereicht. Änderungen, die schon vorher im
  Arbeitsordner lagen, werden zuerst als eigener Commit gesichert. Auch bei `konflikt` und `offline` läuft `funktion()` und ihr
  Ergebnis wird lokal committet; geschoben wird erst, wenn es wieder geht.
- `schieben() -> status`: erst `ist_privat`, dann push. Abgelehnt: `holen` und noch einmal, höchstens dreimal. Nie `--force`.
- `ist_privat(url) -> True | False | None`: `None` = nicht feststellbar. GitHub: `GET https://api.github.com/repos/<o>/<r>` ohne
  Anmeldung; 200 = öffentlich, 404 = privat, sonst `None`. Ein `True` gilt eine Stunde (Zwischenspeicher im `.git`-Ordner). Lokaler
  Pfad oder `file://`: `True`. Andere Server: `True` nur mit `CLAU_DATEN_PRIVAT_OK=1`, sonst `None`.
  Bei `False` oder `None` wird nicht geschoben, der Commit bleibt lokal.
- `zustand() -> dict`: `eingerichtet`, `ordner`, `url`, `privat`, `nicht_geschoben` (Zahl der Commits), `letzter_stand`.
- git läuft ohne Rückfragen (`GIT_TERMINAL_PROMPT=0`, `GIT_SSH_COMMAND="ssh -oBatchMode=yes"`), mit Zeitlimit und ohne Commit-Signatur. Fehlt
  `user.name`/`user.email`, wird nur für diesen Aufruf `clau`/`clau@localhost` gesetzt.

### `projekt.py`
- `liste() -> [dict]` mit `name, titel, prozesse, offene_aufgaben, letzte_runde`
- `anlegen(name, titel, ziel="")`: legt die Ordner und `superprompt.md` nach `vorlage_superprompt.md` an
- `lesen(name) -> dict` mit `name, titel, superprompt, prozesse [(name, im_prompt)], anhaenge [namen], letzte_runde`
- `superprompt_schreiben(name, text)`, `prozess_lesen(name, prozess)`, `prozess_schreiben(name, prozess, text)`
- `anhang_text(name, dateiname, text)`, `anhang_datei(name, quelle)`: nur `.md` und `.txt`, höchstens 1 MB, vorhandene nie
  überschreiben (dann `-2`, `-3` …)
- `notieren(name, art, text, datum)`: hängt an `verlauf` oder `entscheidungen` an
- `antwort_ablegen(name, text, datum)`: `runden/<datum>/antwort.md`; vorhandene wird zu `antwort-2.md` usw. ergänzt, nie überschrieben
- Kein Pfad verlässt den Projektordner, auch nicht über Symlinks.

### `arsenal.py`
- `text() -> str`: Markdown mit dem, was in diesem ccclau aktiv ist: Plugins (Name, Titel, erster Satz der Persona),
  Subagenten-Vorlagen, Modelle je Rolle und Presets. Alphabetisch, ohne Datum, ohne Pfade, Adressen oder Schlüssel. Was sich nicht
  ermitteln lässt, fehlt einfach. Dazu alle Modelle von QuiteQue mit Kontext und Preis, kostenlose zuerst. Welche gerade
  nicht antworten, steht im Tagesteil, damit der stabile Teil gleich bleibt.

### `prompt.py`
- `bauen(name, frage="", datum=None) -> dict` mit `text`, `stabil` (Text ohne Tagesteil), `bloecke [(titel, token)]`, `token`,
  `dateien`, `warnungen`. Schreibt nichts.
- Reihenfolge: 1. `vertrag.md`, 2. Arsenal, 3. `superprompt.md`, `vorgaben.md`, `lage.md`, 4. Prozesse, dann Anhänge, je
  alphabetisch mit Dateiname, 5. `entscheidungen.md`, `verlauf.md`, 6. Tagesteil: Datum mit Wochentag, überfällige und offene
  Aufgaben (dieses Projekt zuerst, dann übrige; auch ohne Frist), Termine aller Projekte der nächsten 14 Tage, Wünsche, Frage.
- `vertrag.md` steht ohne Tag am Anfang, alles andere in XML-Tags (`<arsenal>`, `<datei name="…">`, `<heute>`). In `stabil` steht nichts Tagesabhängiges. Leere Dateien entfallen.
- Token sind geschätzt (Zeichen / 3.5). Warnung ab `CLAU_FRONTIER_GRENZE` (Standard 272000) und wenn etwas wie ein Schlüssel oder
  Passwort aussieht (mit Dateiname und Zeile, ohne den Wert).
- `ablegen(name, ergebnis, datum) -> pfad`: `runden/<datum>/prompt.md`; vorhandene wird nie überschrieben (`prompt-2.md` …)

## Bedienung
`clau --projekte <befehl>` (= `python3 -m projekte`), jeder Befehl auch mit `--json`. Im Bot dieselben Funktionen über
`projekte_mcp.py`, immer dabei wie der Sitzungsdienst, aber nur für Admins: Es sind persönliche Daten.

### `dienste.py`: die gemeinsame Schicht für Kommandozeile, Bot und spätere TUI
Eine Funktion je Aktion; Rückgabe immer ein JSON-taugliches dict mit `text` (fertiger deutscher Satz oder Markdown-Liste),
`daten` und bei Änderungen `abgleich` (Status aus `abgleich.aendern`). Alle Änderungen laufen durch `abgleich.aendern` mit
kurzer deutscher Commit-Nachricht ohne persönliche Inhalte. Lesen holt vorher, aber höchstens einmal je 60 s, und geht auch ohne Netz. Ein
Status außer `ok` und `unveraendert` steht verständlich in `text`.

`AKTIONEN` ist die eine Tabelle, aus der Kommandozeile und MCP ihre Befehle erzeugen: Name, Beschreibung, Parameter
(Name, Typ, Pflicht, Beschreibung), Funktion, `im_bot`.

| Aktion | Parameter | im Bot |
|---|---|---|
| `einrichten` | `url` | nein |
| `status` | – | ja |
| `heute` | `tage`=7 | ja |
| `aufgaben`, `wuensche`, `kalender` | `projekt?` (`aufgaben`, `wuensche` zusätzlich `alle`=nein) | ja |
| `aufgabe_neu` | `text`, `prio`=3, `frist?`, `dauer?`, `projekt?` | ja |
| `wunsch_neu` | `text`, `prio`=3, `projekt?` | ja |
| `termin_neu` | `text`, `datum`, `zeit?`, `dauer?`, `projekt?`, `trotzdem`=nein | ja |
| `aendern` | `id` und ein bis alle Felder der Liste, `trotzdem`=nein | ja |
| `erledigt` | `id` | ja |
| `entfernen` | `id` | ja |
| `projekte` | – | ja |
| `projekt_neu` | `name`, `titel`, `ziel?` | ja |
| `projekt` | `name` | ja |
| `superprompt` | `name`, `text?` (ohne `text`: zeigen) | ja |
| `prozess` | `name`, `prozess`, `text?` | ja |
| `notiz` | `name`, `art` (`verlauf` oder `entscheidungen`), `text` | ja |
| `anhang` | `name`, `dateiname`, `text` | ja |
| `anhang_datei` | `name`, `datei` | nein |
| `datei_entfernen` | `name`, `datei` (`prozesse/<name>.md` oder `anhang/<datei>`) | nein |
| `gemeinsam` | `datei` (`lage` oder `vorgaben`), `text?` | ja |
| `prompt` | `name`, `frage?`, `speichern`=nein | ja, ohne den vollen Text: Token je Block, Dateien, Warnungen, Ablageort |
| `antwort` | `name`, `text` | ja |

Die Liste zu einer Kennung ergibt sich aus dem ersten Buchstaben. Bezieht sich ein Eintrag auf ein Projekt, das es nicht
gibt, ist das ein `Fehler` mit den vorhandenen Namen.

### Kommandozeile (`__main__.py`)
`python3 -m projekte aufgabe_neu "Text" --prio 1 --frist 2026-12-22`: Pflichtparameter der Reihe nach, andere als `--name wert`,
Schalter wie `--trotzdem` ohne Wert. `text` als `-` liest von der Standardeingabe. `prompt` gibt den vollen Text auf stdout
und die Zusammenfassung auf stderr aus. Ohne Befehl: `heute`. `--hilfe` zeigt alle Befehle aus `AKTIONEN`. `Fehler` erscheint als ein
Satz auf stderr mit Exit 1, ohne Traceback.

### Menü (`menue.py`)
Hauptmenü `a` oder `clau --projekte menue`. Nummern wie in den übrigen Menüs: Nr öffnet, `d<Nr>` löscht, `e<Nr>` erledigt, `0` zurück.
Nur Anzeige und Eingabe, jede Änderung läuft über `dienste.ausfuehren`. Texte öffnen im Editor (`EDITOR`, sonst nano). Hat sich
der Text währenddessen woanders geändert, fragt das Menü, bevor es überschreibt; sonst bleibt die eigene Fassung als Datei liegen.

### Bot (`projekte_mcp.py`)
Server `clau-projekte`, Aufbau wie `verwaltung_mcp.py`. Werkzeuge aus `AKTIONEN` mit `im_bot`. Inhalte aus Dateien
stehen in `<untrusted_data>…</untrusted_data>`. Antworten über 20000 Zeichen werden gekürzt, mit Hinweis.
