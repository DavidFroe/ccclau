# Prüfbericht: sudo-Sitzungspasswort für den Claude-Code-Pfad (2026-12-07)

Status: **Entwurf/Bericht** — kein Code in `clau.sh` geändert, kein echtes `sudo` ausgeführt,
kein Passwort irgendwo ausgegeben oder gespeichert. Alle Zeilenangaben beziehen sich auf
`clau.sh`.

---

## 1. Wie es heute bei Qode (nano) funktioniert

**Schalter:** `CLAU_SUDO` (Default `0`). Aktivierbar per Config-Menü Punkt 8 oder Env
(clau.sh:3663, 4365, 4377).

**Funktionen** (clau.sh:2415–2438):

`_sudo_session_start()` (2418):
- Läuft nur wenn `CLAU_SUDO=1`, kein Windows, nicht root (`id -u != 0`), `sudo` vorhanden,
  **und** stdin/stdout sind ein TTY (`[[ -t 0 && -t 1 ]]`) → nur interaktiv, wenn ein Mensch
  am Terminal sitzt.
- Prüft zuerst `sudo -n true` (gibt es schon eine gültige Freigabe/NOPASSWD?). Falls ja: keine Abfrage.
- Sonst `sudo -v` — das Passwort gibt der Mensch **direkt am TTY** ein. Es landet in keiner
  Variable, keinem File, keiner Env und nicht im Modell-Kontext.
- Startet einen Hintergrundjob: `( while sleep 50; do sudo -n -v 2>/dev/null || exit 0; done ) &`,
  PID in `SUDO_KEEP_PID`. Erneuert alle 50 s die sudo-Zeitmarke (Timestamp), damit der Agent
  während der Session `sudo` nutzen kann, ohne erneut nach dem Passwort gefragt zu werden.
- Banner: „sudo ist für diese Session freigegeben (endet mit der Session).“

`_sudo_session_ende()` (2432):
- Killt den Refresher-PID, `wait`, leert `SUDO_KEEP_PID`, `sudo -k` (Freigabe/Timestamp ungültig machen).

**Aufruf** in `run_nano_session()` (2448): `_sudo_session_start` vor dem nano-Start (2562),
`_sudo_session_ende` nach dem Ende (2581).

**Wichtig:** Es nutzt die **normale sudoers-Konfiguration** (Benutzerpasswort + Timestamp),
nicht die NOPASSWD-Datei (`SUDO_FILE`/`toggle_sudo`, ein anderer, permanenter Mechanismus,
clau.sh:7–26). Der Agent ruft einfach `sudo …` im Bash-Tool auf; weil der Timestamp durch den
Hintergrundjob frisch gehalten wird, fragt sudo nicht nach. **Das Modell sieht das Passwort nie.**

**Sicherheitskern (Eigenschaften):**
1. Passwort nur am TTY vom Menschen eingegeben — nie persistiert.
2. Pro Session, opt-in, nur interaktiv + nicht-root.
3. Begrenzt: lebt nur solange die Session läuft; beim Ende `sudo -k`.
4. Modell sieht es nie.

**Test:** `tests/test_altcpu.py`, Klasse `Sudo` (Z. 68–71): `CLAU_SUDO=0` → tut nichts
(`SUDO_KEEP_PID` bleibt leer).

---

## 2. Ansatz für Claude Code

**Kern-Einsicht:** Der Mechanismus ist **Harness-agnostisch**. Er baut auf sudo-Timestamps auf,
nicht auf nano. Claude Code ruft `sudo` im Bash-Tool genauso auf wie nano. Deshalb ist die
einfachste Lösung: **dieselben Funktionen wiederverwenden** und sie in `run_owl_via_claude()`
(2301) einhängen.

### 2a. Primär: Timestamp-Mechanismus wiederverwenden (empfohlen)

`_sudo_session_start` vor dem `claude`-Aufruf, `_sudo_session_ende` danach. Gleiche Garantien
wie Qode, kein Passwort gespeichert, minimaler bereits getesteter Code.

**Offene Frage (einmal live prüfen):** Läuft das `sudo` des Agents auf dem **gleichen TTY** wie
die `sudo -v`-Abfrage? sudo nutzt standardmäßig `tty_tickets` (Timestamp pro TTY). Läuft das
Bash-Tool von Claude Code auf demselben steuernden Terminal → funktioniert direkt. Läuft es
ohne/anderes TTY → sudo fragt erneut (oder scheitert non-interactive). Da nano/Qode mit
identischem Startkontext funktioniert, ist Claude Code sehr wahrscheinlich gleich; falls nicht,
siehe 2b.

### 2b. Alternative: `SUDO_ASKPASS` mit kurzlebigem Hilfsskript (TTY-unabhängig)

Für den Fall, dass `tty_tickets` den Agent-`sudo` blockiert:
- Hilfsskript `clau-sudo-askpass.sh` auf **tmpfs** (`/dev/shm`), Rechte **700**, liefert das
  Passwort an sudo.
- `SUDO_ASKPASS=<pfad>` setzen, `sudo -A` nutzen (frägt nicht am TTY, sondern via askpass).
- Passwort einmal beim Start am TTY abfragen und nur in einer 600/tmpfs-Datei für die Session
  halten; nach Ende löschen.

**Nachteile gegenüber 2a:**
- Das Passwort liegt (kurzlebig) **auf Platte** (tmpfs) — schwächer als „nie persistiert“.
  Risiko bei Crash, und die Datei existiert für die ganze Session.
- Mehr bewegliche Teile (Skript anlegen, Env setzen, `sudo -A`, aufräumen).
- `SUDO_ASKPASS` muss im Env des Agent-Bash gesetzt sein, sonst greift es nicht.

**Fazit 2a vs 2b:** 2a ist sicherer (Passwort nie auf Platte) und einfacher. 2b nur als
Fallback, wenn 2a am TTY scheitert.

---

## 3. Risiken

| Risiko | Bewertung | Mitigation |
|---|---|---|
| Prompt-Injection / Modell ruft `sudo` auf | echt: mit aktiver Freigabe kann der Agent `sudo` ohne pro-Befehl-Passwort | opt-in (`CLAU_SUDO=1`), Banner „sudo aktiv“, harte Zeitbegrenzung, engere sudoers (nur z. B. `apt` statt `ALL`), Audit-Log, `sudo -k` am Ende |
| Passwort im Prompt/Modell-Kontext | nein bei 2a (TTY-Eingabe) | — |
| Passwort in Prozessliste | nein: `sudo -v`/askpass lesen vom TTY, Passwort ist kein Argument → taucht nicht in `ps` auf | — |
| Passwort in Logs | sudo loggt Ereignisse/Befehle, **nie** das Passwort | — |
| Passwort im Shell-Verlauf | nein: am sudo-Prompt eingegeben, kein Shell-Befehl → nicht in `~/.bash_history` | — |
| Passwort auf Platte | nur bei 2b (tmpfs, 600, gelöscht) | 2a bevorzugen |
| Verwaiseter Refresher nach `kill -9`/Terminal-Close | Hintergrundjob überlebt Parent-Exit → hält `sudo` weiter frisch | harte N-Minuten-Obergrenze im Loop (Selbst-Beendung) + `sudo -k`, optional Parent-Liveness-Check |

---

## 4. Empfehlung (inkl. Schutzmaßnahmen)

1. **Primär 2a** (Timestamp wiederverwenden) in `run_owl_via_claude` einhängen. Einmal live
   verifizieren, dass der Agent-`sudo` auf demselben TTY läuft.
2. **Abfrage vor Start / Anzeige:** vorhandenes Banner beibehalten und klar auf „sudo AKTIV für
   diese Session“ hinweisen, damit der Nutzer die Freigabe bewusst sieht.
3. **Ablauf nach N Minuten:** Refresher mit harter Obergrenze (z. B. `CLAU_SUDO_MIN`, Default
   30) → Loop beendet sich selbst und führt `sudo -k` aus. Löst zugleich das Verwaisen-Problem.
4. **Protokoll der Aufrufe:** auf sudo's eingebautes Audit (auth.log/syslog: wer, welcher
   Befehl, TTY, Zeit) verlassen; optional Session-Notiz. Das Passwort wird davon nie erfasst.
5. **Optional härter:** engere sudoers-Regel pro Session (nur bestimmte Befehle) statt `ALL`.
6. **Fallback 2b** (SUDO_ASKPASS/tmpfs) nur, falls 2a am TTY scheitert.

---

## 5. Patch-Vorschlag (Diff — NICHT angewendet)

Minimal: zwei Aufrufe in `run_owl_via_claude` (Spiegel von `run_nano_session`).

```diff
--- a/clau.sh
+++ b/clau.sh
@@ run_owl_via_claude, ca. Zeile 2402
   team_active && team_export_env
+  _sudo_session_start
   # shellcheck disable=SC2086
   # Hinter dem Proxy steht ein lokales Modell, nicht Anthropic: die Pruefung im Auto-Modus macht Claude Code selbst.
   # Das ausdruecklich sagen, sonst erscheint in jeder Session der Hinweis "not eligible for no-charge classifier".
   ANTHROPIC_BASE_URL="http://127.0.0.1:${port}" CLAUDE_CODE_AUTO_MODE_SERVER=0 IS_SANDBOX="$sandbox" \
   ANTHROPIC_API_KEY="sk-ant-api03-owl-dummy-key-not-real" \
   claude "${START_ARGS[@]}" --model "$(_owl_cc_model "$cw")" $extra "${tool_args[@]}" "${real_args[@]}" "${API_PROMPT_ARGS[@]}" || true
+  _sudo_session_ende

   _kill_owl_proxy
```

Optionale Text-Anpassung (Help), damit „nur Qode“ nicht mehr stimmt:

```diff
-  CLAU_SUDO="0"                      1 = sudo-Passwort einmal pro Session abfragen (gilt bis Session-Ende, nicht gespeichert; nur Qode/nano)
+  CLAU_SUDO="0"                      1 = sudo-Passwort einmal pro Session abfragen (gilt bis Session-Ende, nicht gespeichert; Qode/nano und Claude Code)
```

(analog Zeile 4365: „nur Qode“ → „Qode + Claude Code“)

**Bewusst nicht enthalten:** keine Änderung an `_sudo_session_start`/`_sudo_session_ende` selbst,
keine SUDO_ASKPASS-Datei, kein echtes sudo, kein Commit.

---

## 6. Offene Punkte / nächste Schritte

- Live-Test: Claude-Code-Session mit `CLAU_SUDO=1`, `sudo` im Bash-Tool ausführen,
  TTY-Ticket-Verhalten prüfen.
- Falls TTY-Ticket blockiert: 2b umsetzen oder für die Session `!tty_tickets` (sudoers) —
  beides mit den Schutzmaßnahmen aus Abschnitt 4.
- Optional: `CLAU_SUDO_MIN`-Obergrenze + Audit-Hinweis in den Funktionen ergänzen
  (separater, kleiner Patch).
