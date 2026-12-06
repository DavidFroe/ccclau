# Subagenten-Anweisungen

Je eine Datei pro Fleißarbeit. Aufruf: dem Subagenten sagen „Lies `subagenten/<datei>.md` und führe sie aus“.
Jede Datei ist in sich vollständig (Ziel, Dateien, Regeln, Prüfung, Abgabe). Subagenten committen **nicht** –
das macht die Hauptsitzung nach Durchsicht.

| Datei | Aufgabe |
|---|---|
| `subagent_uebersetzung.md` | neue/geänderte UI-Texte in alle 14 Sprachen übersetzen |
| `subagent_tests.md` | Ungetestetes (Session-Browser, Resume fremder Harnesse, /compress, /model) prüfen |
| `subagent_doku.md` | README/Hilfetexte nach Code-Änderungen nachziehen |
| `subagent_review.md` | geänderte Dateien auf Fehler, tote Pfade, Sicherheitsprobleme durchsehen |
| `subagent_maintainer.md` | GitHub/Repo-Pflege: Commits, Release, Aufräumen, Issue-Entwürfe |
| `subagent_tui.md` | Terminal-/grafische Oberfläche prüfen, Test-Oberfläche (tmux/pty) |
| `subagent_triage.md` | Bugtracker: liest `tracker/INBOX.md`, ordnet in `TRACKER.md`, schreibt Aufträge für die anderen Agenten |
| `subagent_clau.md` | clau selbst: Modellwahl, Routing (welches Modell wann/wo), Menüs, Konfiguration, Proxy |
| `subagent_qode.md` | Qode als Coding-Werkzeug: Agent-Schleife, Werkzeuge, Befehle, Sitzungen, Modellanbindung |
| `subagent_plugins.md` | Plugin-Gerüst für MCP-Werkzeuge, Migration von Paperless, MATLAB, SolidCraft, PicoGK, Gitea |
| `subagent_witherag.md` | witheRAG/ClawRAG an QuiteQue anpassen (Header, Pfade, Doku) |
| `subagent_secondbrain.md` | Second Brain: Wiki-Compiler, Ingest nach ClawRAG, `brain_mcp.py` |
| `subagent_kicad.md` | KiCad-Plugin (Schaltpläne/Platinen prüfen, exportieren) |
| `subagent_webui.md` | Open WebUI mit QuiteQue und Dokument-Abruf |
| `subagent_portal.md` | Portal: nginx-Eintrag, Startseite, Anmeldung |
| `subagent_windows.md` | Windows-Installation in Git Bash prüfen |
| `subagent_datenschutz.md` | Repo-Hygiene: Geheimnisse, IPs, Adressen finden und melden |
| `subagent_spawn.md` | `clau --spawn` und MCP `spawn`: Subagenten in tmux angemeldet starten |
| `subagent_overlord.md` | `clau --overlord`: mehrere clau-Systeme auf anderen Rechnern per SSH verwalten |
| `subagent_nanobot.md` | nanobot (Original-Repo) als Frontend-Bot prüfen: Gedächtnis + Telegram, QuiteQue |

## Bugtracker
`tracker/INBOX.md` ← David schreibt frei rein · `tracker/TRACKER.md` ← geordnete Liste · `tracker/auftraege/` ← Aufträge je Agent.
Ablauf: Triage-Agent sortiert → Aufträge → Subagenten arbeiten → Triage trägt Ergebnis ein → Hauptsitzung committet.
| `subagent_admin_installer.md` | Webrecherche, Programme/Tools installieren, Daten für ccclau besorgen (dokumentiert in `docs/BESCHAFFT.md`) |

Gesamtplan und Reihenfolge der Pakete: `DEVPLAN.md` im Wurzelordner.
