# Subagent: Spawn (`clau --spawn`: Subagenten-Sitzungen in tmux starten)

## Ziel
`clau --spawn` startet eine Claude-Code-Sitzung (Harness claude) in tmux, **fertig bei clau angemeldet**, mit Auftrag, Modell und Denktiefe.
Dazu ein MCP-Werkzeug `spawn`, damit ein Hauptagent Subagenten selbst starten kann (baut auf T-002/T-003/T-011 auf, siehe `tracker/auftraege/clau-2026-11-20.md`).

## Aufruf (Soll)
```
clau --spawn --name <name> [-m owl:141] [--effort low|medium|high|max] [-f <ordner>] (-p "<Auftrag>" | --prompt-file <datei>) [--agent <subagenten-name>]
```
`--agent plugins` heißt: Auftrag = „Lies subagenten/subagent_plugins.md und führe tracker/auftraege/plugins-<datum>.md aus. Nicht committen.“
Ausgabe: Session-ID, tmux-Name, Anhängen-Befehl (`tmux attach -t clau-<id8>`). Weitere Befehle: `--spawn-list` (laufende Subagenten + Status), `--spawn-stop <name|id8>`.

## Was von Hand schon nötig war (jetzt automatisch machen)
1. **tmux-Name** muss `clau-<erste 8 Zeichen der Session-ID>` sein, sonst fehlt in der Sitzungsliste das ⧉ (`_tmux_name`, `_tmux_running` in `clau.sh`).
2. **Fixieren**: `.clau-session-meta.json` des Projektordners braucht `"tmux": true` (`clau --tmux-pin <SID> on`).
3. **Modell** gemerkt: Eintrag `"model": "owl:141"`, `"engine": "claude"`; sonst zeigt die Liste `owl:?`.
4. **Ordner-Vertrauensfrage** („Yes, I trust this folder“) beim ersten Start in einem Ordner: automatisch bestätigen oder vorher im Claude-Konfig setzen, nicht per Tastendruck raten.
5. **Auftrag einspeisen**: prüfen, ob die Session-ID vorher gesetzt werden kann (`NEW_SESSION_ARGS=(--session-id …)`) und der Startauftrag als Argument mitgeht (`_START_PROMPT`). Dann braucht man kein `tmux send-keys`. Nur wenn das nicht geht: warten, bis die Eingabezeile bereit ist, dann einspeisen.
6. **Mehrere gleichzeitig im selben Ordner**: `.clau-session-meta.json` und `.clau.conf` nicht gleichzeitig überschreiben (Sperre oder atomares Schreiben).

## Randbedingungen
- Modell 141 (Sabi) bedient nur **eine** Sitzung gleichzeitig: die übrigen warten in der Queue. `--spawn` warnt, wenn mehr Sitzungen mit demselben Ein-Sitzungs-Modell gestartet werden (siehe `OWL_MODEL_SLOTS`/Kommentar „(1 Session)“ in `clau.sh`) und nennt Ausweichmodelle.
- `clau` läuft als root im Bypass-Modus ohne Rückfragen: `--spawn` schreibt das ins Protokoll und gibt es in der Ausgabe an.
- Gitea-Projekt-MCP scheitert als root (`mustNotRunAsRoot`): für Spawn-Sitzungen `CLAU_GITEA_PROJECT=0` setzen, wenn der Dienst nicht läuft.
- Nicht aus tmux heraus verschachteln: `env -u TMUX tmux new-session -d …`.

## Regeln
- Tests **nur** mit eigenem tmux-Socket (`tmux -L spawn-test …`), nie `kill-server` auf dem Standard-Socket, nie fremde `clau-*`-Sitzungen anfassen.
- Test mit Attrappe statt echtem Modell (`claude` durch ein Skript ersetzen, das Argumente ausgibt), plus ein echter Lauf mit `-m owl:141 --effort low` und Auftrag „antworte nur mit OK“.
- `tests/test_spawn.py` (Muster `tests/test_abbruch.py`): Name, Meta-Eintrag, Modell, Fixierung, Auftrag angekommen, Aufräumen.
- `clau.sh` hat keinen Main-Guard: Funktionen per `sed -n` herausschneiden. `bash -n clau.sh`, alle Tests in `tests/` müssen laufen.
- Nicht committen.

## Abgabe
Geänderte Dateien, Testausgabe, ein Beispielaufruf mit Ausgabe, offene Punkte. Auftrag: `tracker/auftraege/spawn-2026-12-06.md`.
