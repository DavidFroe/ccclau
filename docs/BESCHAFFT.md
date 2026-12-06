# Beschafftes (Installationen und Datenabrufe)

## 2026-11-20 — Entwicklungs-Subagenten-Vorlagen (Admin & Installer)
- **Was:** 7 Subagenten-Markdowns aus VoltAgent/awesome-claude-code-subagents
  (surgeon-reviewer, code-reviewer, debugger, test-automator, refactoring-specialist, fullstack-developer, research-analyst).
- **Quelle:** https://github.com/VoltAgent/awesome-claude-code-subagents, Commit ed74d11 (flacher Klon, 2026-11-20), `categories/…`
- **Lizenz:** MIT (Copyright 2025 VoltAgent), `subagenten/vorlagen/LICENSE-VoltAgent-MIT`.
- **Zielpfad:** `subagenten/vorlagen/subagent_*.md`, Prüfsummen in `subagenten/vorlagen/SHA256SUMS`.
- **Zweck:** Vorrat an Entwicklungs-Subagenten für das T-002-Menü (Taste `s`).
- **Rückbau:** `rm -r subagenten/vorlagen`.
- **Angepasst (2026-11-20):** context-manager-/JSON-Protokoll und Agentenverweise entfernt, `model: inherit`, Reviewer ohne Write/Edit, ccclau-Regeln + Abgabe angehängt. Original-Prüfsummen: `SHA256SUMS-UPSTREAM`. Übersicht: `subagenten/vorlagen/README.md`.

## 2026-11-20 — Qwen-Code-Lizenz
- `LICENSE` von https://github.com/QwenLM/qwen-code (Apache-2.0) abgelegt als `subagenten/vorlagen/LICENSE-QwenCode-Apache-2.0`.
  Qwen-Code-Prompt (`packages/core/src/core/prompts.ts`, 93 KB) nur gelesen, nicht übernommen.

## Nur gelesen, NICHT ins Repo übernommen
- bmad-code-org/BMAD-METHOD (e435a22): LICENSE ist MIT (GitHub zeigt NOASSERTION), aber Marke „BMad" geschützt (TRADEMARK.md); Skills/Docs, keine Einzel-Subagenten.
- code-yeongyu/oh-my-openagent (e1004d4): „Sustainable Use License", nur eigene/nicht-kommerzielle Nutzung, Weitergabe nur kostenlos. Nicht ins Repo kopieren.
  Modellspezifische Prompts (ultrawork/atlas: gemini, glm, gpt, kimi, codex) — kein Qwen darunter.
- x1xhlol/system-prompts-and-models-of-ai-tools: GPL-3.0, Fremd-Prompts. Nicht übernommen.
