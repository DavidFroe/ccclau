# Fremdvorlagen und Lizenzen

Die Dateien in den Unterordnern sind **unveränderte Kopien** fremder Vorlagen mit deren Lizenzdatei. Eigene Anpassungen liegen in `personas/` und `subagenten/subagent_*.md`.
Lizenzen am 2026-12-06 über die GitHub-API geprüft. Beim Weitergeben die jeweilige `LICENSE` (und `NOTICE`) mitgeben.

| Ordner | Quelle | Lizenz | Dateien |
|---|---|---|---|
| `soul-templates/` | github.com/bchop-studio/soul-templates | MIT | Personas 01, 04, 06 |
| `agent-supagents/` | github.com/fmind/agent-supagents | MIT | `reviewer.md` (nur lesend) |
| `prove-it-review/` | github.com/KemalG-u/prove-it-review | Apache-2.0 (mit NOTICE) | `prove-it-reviewer.md` |
| `fabric/` | github.com/danielmiessler/fabric | MIT | `system.md` von 7 Patterns (summarize, create_summary, label_and_rate, create_tags, review_code, improve_writing, extract_wisdom) |

Nicht übernommen: `f/prompts.chat` (GitHub erkennt keine eindeutige Lizenz, erst die Lizenzdatei prüfen), Klotzkette/claude-fuer-deutsches-recht (nur juristisch; Apache-2.0 oder MIT, bei Bedarf später).
Keine der Fremdvorlagen schützt vor Prompt-Injection: Die Sicherheitsregeln aus `personas/_haertung.md` müssen beim Einsatz ergänzt werden.
