# Fremdvorlagen und Lizenzen

Die Dateien in den Unterordnern sind fremde Vorlagen (unverändert, Ausnahme `voltagent/`, siehe Tabelle) mit deren Lizenzdatei. Eigene Anpassungen liegen in `personas/` und `subagenten/subagent_*.md`.
Lizenzen am 2026-12-06 über die GitHub-API geprüft. Beim Weitergeben die jeweilige `LICENSE` (und `NOTICE`) mitgeben.

| Ordner | Quelle | Lizenz | Dateien |
|---|---|---|---|
| `soul-templates/` | github.com/bchop-studio/soul-templates | MIT | Personas 01, 04, 06 |
| `agent-supagents/` | github.com/fmind/agent-supagents | MIT | `reviewer.md` (nur lesend) |
| `prove-it-review/` | github.com/KemalG-u/prove-it-review | Apache-2.0 (mit NOTICE) | `prove-it-reviewer.md` |
| `fabric/` | github.com/danielmiessler/fabric | MIT | `system.md` von 7 Patterns (summarize, create_summary, label_and_rate, create_tags, review_code, improve_writing, extract_wisdom) |
| `voltagent/` | github.com/VoltAgent/awesome-claude-code-subagents (Commit ed74d11), `surgeon-reviewer` ursprünglich LucianFord/agent-pack | MIT (Copyright 2025 VoltAgent) | 7 Entwicklungs-Subagenten, **für ccclau angepasst** (Prüfsummen der Originale: `SHA256SUMS-UPSTREAM`); Herkunft und Rückbau: `docs/BESCHAFFT.md` |

Nicht übernommen: oh-my-openagent („Sustainable Use License“), x1xhlol/system-prompts (GPL-3.0), BMAD (Markenschutz), Qwen-Code-Prompt (nur gelesen); `f/prompts.chat` (GitHub erkennt keine eindeutige Lizenz, erst die Lizenzdatei prüfen), Klotzkette/claude-fuer-deutsches-recht (nur juristisch; Apache-2.0 oder MIT, bei Bedarf später).
Keine der Fremdvorlagen schützt vor Prompt-Injection: Die Sicherheitsregeln aus `personas/_haertung.md` müssen beim Einsatz ergänzt werden.

## Änderungen an den Vorlagen

An jede übernommene Vorlage ist am Ende der Abschnitt „Sicherheitsregeln für Subagenten“ (`_haertung_subagent.md`) angehängt. Der übrige Text bleibt wie in der Quelle bzw. wie in `voltagent/README.md` beschrieben angepasst.

Die deutschen Kurzfassungen in `subagenten/kurz/` sind neu formulierte, gekürzte Fassungen der VoltAgent-Vorlagen (MIT, Lizenztext in `voltagent/LICENSE`).
