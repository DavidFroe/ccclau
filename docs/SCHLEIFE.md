# Schleifen-Erkennung für Agenten

Kleine und quantisierte Modelle rufen manchmal immer wieder dasselbe Werkzeug auf und bekommen immer dasselbe Ergebnis (z. B. ein `grep` ohne
Treffer, 100× hintereinander). Die Erkennung (`schleife.py`) liest das Ende des Sitzungsverlaufs – ohne Hook, ohne Modell, ohne Zusatzlast.

## Was als Schleife zählt (und was nicht)

* **Ja:** derselbe Aufruf (Werkzeugname + Eingabe) **mit identischem Ergebnis**, direkt hintereinander (Periode 1), oder ein Block aus 2–3 Aufrufen,
  der sich ≥ 4× wiederholt (A-B-A-B …).
* **Nein (kein Fehlalarm):** gleicher Befehl mit wechselndem Ergebnis (Test läuft, Fortschritt); eine Änderung dazwischen (Test – Edit – Test);
  anderes Ziel (`grep x f1`, `grep x f2`); Warte-/Beobachtungsbefehle (`sleep`, `wait`, `watch`, `until`, `tail -f`, `ping` …);
  `TodoWrite`, `ScheduleWakeup`, Postfach-Abfragen (`a2a_posteingang` …), `stufe_fertig`. Vorbei ist vorbei: nur das **Ende** des Verlaufs zählt.

## Eskalation (Schwellen in `schleife.SCHWELLEN`, Hook-Werte in `sparsam.json`)

| Stufe | ab | Wirkung | wo |
|---|---|---|---|
| 1 Hinweis | 5× | „Du wiederholst denselben Aufruf … wähle einen anderen Ansatz“ (einmal, bei 12× noch einmal) | Sparsam-Hook `post` (`schleife_hinweis`) |
| 2 Sperre | 8× | genau dieser identische Aufruf wird abgelehnt, mit Begründung; andere Aufrufe bleiben frei | Sparsam-Hook `pre` (`schleife_sperre`, 0 = aus) |
| 3 Anzeige | 8× | Panel: Phase `↻ Schleife N×`; `--spawn-list`: `↻ Schleife N× (Bash)`; `--spawn-list --json`: Feld `schleife` | alle tmux-Sitzungen |
| 4 Neustart | 15× | nur Stufenlauf (`--stufen`): Sitzung beenden, Stufe mit Übergabe und Hinweis neu starten (höchstens `max_neustarts`, sonst „abgebrochen“) | `stufen.py` |

Stufe 1 und 2 brauchen die Sparsam-Hooks (Subagenten mit `--sparsam`); Anzeige und Neustart funktionieren für jede Sitzung. Ein normaler Agent wird
nie von selbst beendet – bei ihm bleibt es bei der Markierung, du entscheidest (Panel: `x<Nr>`).
`CLAU_SCHLEIFE_MIN` ändert die Grundschwelle (Standard 5, mindestens 3).

## Grenzen

* Erkennt nur **wörtliche** Wiederholungen von Werkzeugaufrufen, keine umformulierten (semantische Schleifen) und keine Textschleifen im Stream.
* Hinweis und Sperre greifen nur dort, wo ccclau Hooks setzen kann; Modelle mit eigenen Harnesses (pi) haben keine.
* Mess-Stand (192 Verläufe): 64 Läufe ab 5 Wiederholungen, die meisten 12–84 lang; deshalb Panel/Neustart erst ab 8/15.
