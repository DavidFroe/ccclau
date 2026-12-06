# Vorlagen: Entwicklungs-Subagenten

Fertige `subagent_*.md` für Entwicklungsaufgaben. Der Hauptagent (oder das Menü `s`, T-002) wählt eine Datei und gibt sie einem Subagenten-Lauf mit.
Alle Dateien sind für ccclau angepasst: kein „context manager"/JSON-Protokoll, keine Verweise auf nicht vorhandene Agenten,
Tools eingeschränkt, hinten angehängt: **Arbeitsregeln in ccclau** und **Abgabe** (kurz, kein Commit, objektive Prüfung).

| Datei | Wofür | Tools |
|---|---|---|
| `subagent_surgeon-reviewer.md` | schlanker Review: nur echte Fehler nach Schaden sortiert, Ship/No-Ship | nur lesen + Bash |
| `subagent_code-reviewer.md` | breiter Review (Qualität, Sicherheit, Wartbarkeit) | nur lesen + Bash |
| `subagent_debugger.md` | Fehlerursache finden und beheben | + Write/Edit |
| `subagent_test-automator.md` | Tests schreiben/automatisieren | + Write/Edit |
| `subagent_refactoring-specialist.md` | Umbau ohne Verhaltensänderung | + Write/Edit |
| `subagent_fullstack-developer.md` | Funktion von Oberfläche bis Datenhaltung umsetzen | + Write/Edit |
| `subagent_research-analyst.md` | Recherche mit Quellen (Web) | lesen + WebSearch/WebFetch |

## Herkunft und Lizenz
- Quelle: VoltAgent/awesome-claude-code-subagents, MIT (`LICENSE-VoltAgent-MIT`). `surgeon-reviewer` stammt ursprünglich aus LucianFord/agent-pack (MIT).
- Lizenztexte müssen bei Weitergabe mitgehen. `SHA256SUMS-UPSTREAM` = Prüfsummen der unveränderten Originale (Commit ed74d11).
- Qwen Code (Apache-2.0, `LICENSE-QwenCode-Apache-2.0`) wurde nur als Vorlage für Tool-Aufruf-Stil gelesen, kein Text übernommen.

## Einsatz-Hinweise (aus der Recherche)
- Haupt-Schleife schlank halten; Subagenten nur für unabhängige Reviews, Wegwerf-Recherche und echte Parallelarbeit.
- Aufgabe eng formulieren: Ziel, Dateien, Prüfkriterium („Test X grün"). Harte Regeln gehören in Hooks/Rechte, nicht in den Prompt.
- Lokale Qwen-Modelle: kurze Prompts, Tool-Aufrufe im vorgegebenen Format, nach ca. 20K Token Verlauf frische Sitzung (Quelle: Praxisberichte, unbestätigt).
