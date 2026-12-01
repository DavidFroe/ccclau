"""Core agent loop: Anthropic Messages API with streaming, tool dispatch, permissions, cost.

Ported from nano-claude-code TypeScript (query.ts, services/api/claude.ts, agent.py).
Supports streaming and non-streaming modes, extended thinking, permission gates,
API retry with exponential backoff, max_tokens auto-continuation, Ctrl+C graceful
interrupt, prompt caching, context compaction, and NDJSON stream-json output.
"""

from __future__ import annotations

import copy
import json
import os
import random
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generator

import anthropic
import httpx

from nano_claude_code.config import calc_cost, resolve_api_env
from nano_claude_code.permissions import describe_permission, needs_permission
from nano_claude_code.prompts import build_system_prompt, resolve_model
from nano_claude_code.stream_json import (
    api_message_to_stream_message,
    emit_assistant,
    emit_result,
    emit_stream_delta,
    emit_user_tool_results,
)
from nano_claude_code.tools_impl import anthropic_tool_defs, dispatch_tool


def _persist_session_snapshot(
    session_file: str | None,
    messages: list[dict[str, Any]],
    *,
    turns: int,
    model_id: str,
    total_usage: dict[str, int],
) -> str | None:
    if not session_file:
        return None
    from nano_claude_code.session import save_session

    try:
        path = save_session(
            messages,
            filename=session_file,
            turn_count=turns,
            total_input_tokens=int(total_usage.get("input_tokens", 0)),
            total_output_tokens=int(total_usage.get("output_tokens", 0)),
            model=model_id,
        )
        return path.name
    except Exception as exc:
        print(f"[nano-claude-code] session save failed: {exc}", file=sys.stderr)
        return None


# ── Retry configuration ──────────────────────────────────────────────────

MAX_RETRIES = 5
RETRY_BASE_DELAY = 1.0
RETRY_MAX_DELAY = 60.0

# Geduldig bei Serverneustart/Überlast (Nachtläufe): Wartezeit 5, 10, 20, 40, 60, 60 … s, standardmäßig 12 Versuche (~9 min)
STREAM_RETRY_MAX = int(os.environ.get("NANO_STREAM_RETRIES") or 12)
# Sackgasse (nur gedacht / Token-Limit im Denken / Stream ohne Antwort): so oft Qode selbst mit kurzer Anweisung nachfasst
DEAD_END_NUDGES = int(os.environ.get("NANO_DEADEND_NUDGES") or 2)
_DEAD_END_MARKS = ("nachgedacht", "nur gedacht", "nach dem nachdenken", "token-limit erreicht", "leere antwort")


def _dead_end_text(content) -> bool:
    """Hat der Proxy statt einer Antwort nur seine Ersatzmeldung geliefert (Modell dachte sich fest)?"""
    texts = [getattr(b, "text", "") for b in (content or []) if getattr(b, "type", "") == "text"]
    t = " ".join(texts).strip().lower()
    return t.startswith("[modell ") and any(k in t for k in _DEAD_END_MARKS)


_RETRYABLE_STATUS_CODES = {429, 529, 500, 502, 503, 504}


def _should_retry(exc: Exception) -> bool:
    if isinstance(exc, anthropic.RateLimitError):
        return True
    if isinstance(exc, anthropic.InternalServerError):
        return True
    if isinstance(exc, anthropic.APIStatusError):
        body = getattr(exc, "body", None)
        err = body.get("error", body) if isinstance(body, dict) else {}
        if isinstance(err, dict) and err.get("type") in ("api_error", "overloaded_error"):
            return True      # Fehler-Event mitten im Stream (Proxy: Backend hing/riss ab)
        return getattr(exc, "status_code", 0) in _RETRYABLE_STATUS_CODES
    if isinstance(exc, anthropic.APIConnectionError):
        return True
    return False


def _get_retry_after(exc: Exception) -> float | None:
    if isinstance(exc, anthropic.APIStatusError):
        headers = getattr(exc, "response", None)
        if headers and hasattr(headers, "headers"):
            ra = headers.headers.get("retry-after")
            if ra:
                try:
                    return float(ra)
                except ValueError:
                    pass
    return None


def _retry_delay(attempt: int, exc: Exception) -> float:
    server_delay = _get_retry_after(exc)
    if server_delay is not None:
        return min(server_delay, RETRY_MAX_DELAY)
    delay = RETRY_BASE_DELAY * (2 ** attempt) + random.uniform(0, 1)
    return min(delay, RETRY_MAX_DELAY)


# ── Context window / compaction ───────────────────────────────────────────

CONTEXT_WINDOW_TOKENS = int(os.environ.get("NANO_CONTEXT_WINDOW") or 200_000)
try:
    _pct = float(os.environ.get("NANO_COMPACT_PCT") or 75)     # von clau gesetzt; 0 = nie selbst komprimieren
except ValueError:
    _pct = 75.0
COMPACTION_THRESHOLD = _pct / 100 if _pct > 0 else 1e9
COMPACTION_KEEP_RECENT = 6

_COMPACTION_PROMPT = (
    "The conversation is getting long. Please provide a brief summary of what has been "
    "accomplished so far and what the current task is. Be concise — focus on files changed, "
    "key decisions made, and the current goal. This will replace older messages."
)


def _estimate_message_tokens(messages: list[dict]) -> int:
    """Rough token estimate: ~4 chars per token for text, fixed cost per tool block."""
    total = 0
    for m in messages:
        content = m.get("content", "")
        if isinstance(content, str):
            total += len(content) // 4
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    btype = block.get("type", "")
                    if btype == "text":
                        total += len(block.get("text", "")) // 4
                    elif btype == "tool_use":
                        total += len(json.dumps(block.get("input", {}))) // 4 + 50
                    elif btype == "tool_result":
                        c = block.get("content", "")
                        total += (len(c) if isinstance(c, str) else len(str(c))) // 4
                    elif btype == "image":
                        total += 1000
                    else:
                        total += 100
                elif hasattr(block, "model_dump"):
                    total += 200
                else:
                    total += len(str(block)) // 4
    return total


SHRINK_KEEP_RECENT = 16      # so viele letzte Nachrichten bleiben unverändert
SHRINK_MAX_CHARS = 1500      # ältere Tool-Ergebnisse / Tool-Eingaben / Texte werden darauf gekürzt


def _cut(text: str) -> str:
    if len(text) <= SHRINK_MAX_CHARS:
        return text
    return text[:SHRINK_MAX_CHARS - 300] + f"\n[… gekürzt, {len(text)} Zeichen]\n" + text[-250:]


def shrink_old_tool_results(messages: list[dict]) -> list[dict]:
    """Wie Claude Code: große Tool-Ausgaben und Datei-Inhalte in älteren Nachrichten kürzen (die letzten
    SHRINK_KEEP_RECENT bleiben ganz). Verhindert, dass eine fortgesetzte Sitzung weit über dem Kontextfenster liegt."""
    cut_at = len(messages) - SHRINK_KEEP_RECENT
    if cut_at <= 0:
        return messages
    out = []
    for i, m in enumerate(messages):
        c = m.get("content")
        if i >= cut_at or not isinstance(c, list):
            out.append(m)
            continue
        blocks = []
        for b in c:
            if not isinstance(b, dict):
                blocks.append(b)
                continue
            b = dict(b)
            t = b.get("type")
            if t == "tool_result":
                bc = b.get("content")
                if isinstance(bc, str):
                    b["content"] = _cut(bc)
                elif isinstance(bc, list):
                    b["content"] = [dict(x, text=_cut(x["text"])) if isinstance(x, dict) and isinstance(x.get("text"), str) else x for x in bc]
            elif t == "tool_use" and isinstance(b.get("input"), dict):
                b["input"] = {k: (_cut(v) if isinstance(v, str) else v) for k, v in b["input"].items()}
            elif t == "text" and m.get("role") == "assistant" and isinstance(b.get("text"), str):
                b["text"] = _cut(b["text"])
            blocks.append(b)
        out.append({**m, "content": blocks})
    return out


def _needs_compaction(messages: list[dict], last_input_tokens: int) -> bool:
    if last_input_tokens > 0:
        return last_input_tokens > int(CONTEXT_WINDOW_TOKENS * COMPACTION_THRESHOLD)
    return _estimate_message_tokens(messages) > int(CONTEXT_WINDOW_TOKENS * COMPACTION_THRESHOLD)


_CC_CONT_MARK = "This session is being continued"
PROGRESS_HOOK = None   # optional: Funktion (erledigt, gesamt) für einen Ladebalken beim Komprimieren
CACHE_HOOK = None    # wird mit (cached_tokens|None, input_tokens) gerufen: Prompt-Cache-Treffer des letzten Aufrufs
USAGE_HOOK = None    # wird nach jedem API-Aufruf mit (denk_tokens|None, antwort_tokens|None) gerufen
STATUS_HOOK = None   # optional: Aufrufer (cli) setzt eine Funktion, die den Zustand "compact" in der Statusleiste anzeigt


def _blocks(content) -> list[dict]:
    """Inhalt einer Nachricht als Liste von dict-Blöcken (Strings und SDK-Objekte normalisiert)."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    out: list[dict] = []
    for b in content or []:
        if isinstance(b, dict):
            out.append(b)
        elif hasattr(b, "model_dump"):
            try:
                out.append(b.model_dump())
            except Exception:
                pass
    return out


def _msg_text(m: dict) -> str:
    return " ".join(b.get("text", "") for b in _blocks(m.get("content")) if b.get("type") == "text")


def _msg_digest(m: dict) -> str:
    """Eine Nachricht als kompakter Text für die Zusammenfassung (Nutzerworte großzügig, Tool-Ausgaben knapp)."""
    role = m.get("role", "?")
    parts: list[str] = []
    for b in _blocks(m.get("content")):
        t = b.get("type")
        if t == "text":
            parts.append(b.get("text", "")[: (1500 if role == "user" else 700)])
        elif t == "tool_use":
            inp = json.dumps(b.get("input", {}), ensure_ascii=False)
            parts.append(f"[tool {b.get('name', '?')}: {inp[:300]}]")
        elif t == "tool_result":
            c = b.get("content", "")
            c = c if isinstance(c, str) else str(c)
            parts.append(f"[result: {c[:200]}]")
    return f"[{role}] " + " ".join(parts)


def _is_plain_user(m: dict) -> bool:
    return m.get("role") == "user" and not any(b.get("type") == "tool_result" for b in _blocks(m.get("content")))


def _prog(done: int, total: int) -> None:
    if PROGRESS_HOOK:
        try:
            PROGRESS_HOOK(done, total)
        except Exception:
            pass


def _compact_model(default: str) -> str:
    """Modell fürs Komprimieren: NANO_COMPACT_MODEL (QuiteQue-ID wie 50 → owl-50, oder voller Name); leer = natives Modell."""
    m = (os.environ.get("NANO_COMPACT_MODEL") or "").strip()
    if not m:
        return default
    return f"owl-{m}" if m.isdigit() else m


def _summarize(client, model: str, prompt: str) -> str | None:
    try:
        resp = client.messages.create(
            model=model, max_tokens=1800,
            system="You are a precise assistant that summarizes coding-agent sessions without losing concrete facts "
                   "(file paths, commands, decisions, open problems, the user's wishes).",
            messages=[{"role": "user", "content": prompt}],
        )
        txt = "".join(getattr(b, "text", "") for b in (resp.content or []))
        return txt.strip() or None
    except Exception:
        return None


def compact_messages(
    messages: list[dict],
    client: anthropic.Anthropic,
    model: str,
    system_prompt: str,
) -> list[dict]:
    """Alte Nachrichten verdichten, neuere unverändert lassen.

    Behält eine importierte Claude-Code-Fortsetzungszusammenfassung (erste Nachricht) wörtlich, fasst den Rest
    in Blöcken fortlaufend zusammen (rollierende Zusammenfassung) und lässt den Schwanz (~12 Nachrichten)
    unangetastet, beginnend bei einer echten Nutzernachricht (kein verwaister tool_result)."""
    if len(messages) <= COMPACTION_KEEP_RECENT + 2:
        return messages
    if STATUS_HOOK:
        try:
            STATUS_HOOK("compact")
        except Exception:
            pass

    # Schwanz: mindestens 12 Nachrichten, Start bei einer Nutzernachricht ohne tool_result
    start = max(1, len(messages) - 12)
    while start < len(messages) and not _is_plain_user(messages[start]):
        start += 1
    if start >= len(messages):
        # kein Nutzertext im Schwanz: rückwärts die nächste echte Nutzernachricht suchen
        start = max(1, len(messages) - 12)
        while start > 1 and not _is_plain_user(messages[start]):
            start -= 1
        if not _is_plain_user(messages[start]):
            return messages
    recent, old = messages[start:], messages[:start]
    if not old:
        return messages

    return _summary_head(old, client, model) + recent


def _summary_head(old: list[dict], client: anthropic.Anthropic, model: str, task: str = "") -> list[dict]:
    """Ersatz für die alten Nachrichten. Mit `task` (Komprimieren mitten im Zug): nur eine Nutzernachricht, die den
    laufenden Auftrag wörtlich enthält; danach folgt direkt eine Assistant-Nachricht."""
    def wrap(ctx: str) -> list[dict]:
        if task:
            return [{"role": "user", "content": f"[Context from earlier in our conversation]\n{ctx}\n\n"
                     f"[The request you are currently working on]\n{task}\n\nContinue this work; your latest steps follow."}]
        return [
            {"role": "user", "content": f"[Context from earlier in our conversation]\n{ctx}"},
            {"role": "assistant", "content": "Understood. I have the context from our earlier conversation. Let me continue from where we left off."},
        ]

    pinned = ""
    if _CC_CONT_MARK in _msg_text(old[0])[:200]:
        pinned = _msg_text(old[0])[:8000]
        old = old[1:]

    digests = [_msg_digest(m) for m in old]
    _prog(0, 1)

    def ohne_modell() -> list[dict]:
        # Neueste Auszüge bis ~35k Zeichen (≈ 10k Token) behalten, Ältere weglassen.
        budget, kept = 35_000, []
        for d in reversed(digests):
            if budget - len(d) < 0 and kept:
                break
            kept.append(d[:budget] if budget - len(d) < 0 else d)
            budget -= len(d)
        kept.reverse()
        omitted = len(digests) - len(kept)
        ctx = ""
        if pinned:
            ctx += f"[Continuation note from the earlier session]\n{pinned}\n\n"
        ctx += (f"[Earlier messages, shortened; {omitted} older ones omitted]\n" if omitted else "[Earlier messages, shortened]\n") + "\n".join(kept)
        _prog(1, 1)
        return wrap(ctx)

    if os.environ.get("NANO_COMPACT_LLM") == "0":      # per Menü (clau → Auto-Compact) ausgeschaltet
        return ohne_modell()
    cmodel = _compact_model(model)
    # in Blöcke von ~60k Zeichen packen; höchstens 4 Blöcke (die jüngsten), die Fortsetzungszusammenfassung deckt den Anfang ab
    chunks: list[str] = []
    cur = ""
    for d in digests:
        if cur and len(cur) + len(d) > 60_000:
            chunks.append(cur)
            cur = ""
        cur += d + "\n"
    if cur:
        chunks.append(cur)
    chunks = chunks[-3:]

    summary = ""
    for i, ch in enumerate(chunks):
        prompt = (
            "Summarize this part of a coding-agent session. Keep concrete facts: files created/changed (paths), "
            "commands run and their outcome, decisions made, open problems, the user's requests and the current task.\n\n"
            + (f"Summary of the session so far (update and extend it, do not drop facts):\n{summary}\n\n" if summary else "")
            + (f"Background from the earlier continuation note:\n{pinned[:3000]}\n\n" if pinned and i == 0 else "")
            + f"New part of the conversation:\n{ch}\n\nWrite the updated summary (max ~900 words)."
        )
        _prog(i, len(chunks))
        got = _summarize(client, cmodel, prompt)
        _prog(i + 1, len(chunks))
        if got:
            summary = got
    if not summary:                 # Modell nicht erreichbar/leer: wenigstens die Auszüge behalten
        return ohne_modell()

    ctx = ""
    if pinned:
        ctx += f"[Continuation note from the earlier session]\n{pinned}\n\n"
    ctx += f"[Summary of the work since then]\n{summary}"
    return wrap(ctx)


# ── Platz schaffen während eines Zugs ─────────────────────────────────────
CTX_ERROR_RETRIES = 2
_CTX_ERR_MARKS = ("prompt is too long", "exceed_context", "exceeds the available context", "maximum context length")


def _next_input_tokens(state: "AgentState", overhead: int) -> int:
    """Erwartete Größe der nächsten Anfrage: letzte gemeldete Eingabe + Antwort + neue Nachricht, sonst Schätzung."""
    if state.last_input_tokens > 0 and state.messages:
        return state.last_input_tokens + state.last_output_tokens + _estimate_message_tokens(state.messages[-1:])
    return overhead + _estimate_message_tokens([{**m, "content": _blocks(m.get("content"))} for m in state.messages])


def _cap_results(messages: list[dict], max_chars: int) -> list[dict]:
    """Jedes Tool-Ergebnis auf max_chars kürzen (auch die neuesten)."""
    out = []
    for m in messages:
        c = m.get("content")
        if m.get("role") == "user" and isinstance(c, list):
            blocks = []
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    t = b.get("content")
                    t = t if isinstance(t, str) else "\n".join(x.get("text", "") for x in _blocks(t))
                    if len(t) > max_chars:
                        b = {**b, "content": t[:max_chars * 3 // 4] + f"\n[… gekürzt, {len(t)} Zeichen; bei Bedarf gezielt in Teilen neu lesen]\n" + t[-max_chars // 4:]}
                blocks.append(b)
            m = {**m, "content": blocks}
        out.append(m)
    return out


def make_room(messages: list[dict], client: anthropic.Anthropic, model: str, hard: bool = False) -> list[dict]:
    """Verlauf mitten im Zug verkleinern: alte Teile zusammenfassen, die letzten Schritte behalten
    (Schnitt vor einer Assistant-Nachricht, damit tool_use und tool_result zusammenbleiben).
    hard = das Backend hat die Anfrage schon abgelehnt: weniger behalten, stärker kürzen."""
    budget = int(CONTEXT_WINDOW_TOKENS * (0.15 if hard else 0.30))      # Token für die behaltenen Schritte
    if STATUS_HOOK:
        try:
            STATUS_HOOK("compact")
        except Exception:
            pass
    norm = [{**m, "content": _blocks(m.get("content"))} for m in messages]
    cuts = [i for i, m in enumerate(messages) if i > 0 and m.get("role") == "assistant"]
    cut = None
    for i in reversed(cuts):                       # so viele letzte Schritte wie ins Budget passen, mindestens einen
        if cut is not None and _estimate_message_tokens(norm[i:]) > budget:
            break
        cut = i
    max_chars = max(2000, budget * (1 if hard else 2))
    if cut is None:
        return _cap_results(messages, max_chars)
    old, recent = messages[:cut], _cap_results(messages[cut:], max_chars)
    task = next((_msg_text(m) for m in reversed(old) if _is_plain_user(m)), "")
    return _summary_head(old, client, model, task=task[:6000] or "(see summary)") + recent


# ── Prompt caching ────────────────────────────────────────────────────────

def _build_cached_system(system_prompt: str) -> list[dict]:
    """Wrap system prompt with cache_control for Anthropic prompt caching.

    Returns the system as a list of content blocks with cache breakpoints.
    """
    return [
        {
            "type": "text",
            "text": system_prompt,
            "cache_control": {"type": "ephemeral"},
        }
    ]


def _add_cache_breakpoints(messages: list[dict]) -> list[dict]:
    """Add cache_control breakpoints to the last user message for prompt caching.

    Anthropic allows up to 4 cache breakpoints. We place one on the system prompt
    (handled separately) and one on the most recent user turn.
    """
    if not messages:
        return messages

    result = list(messages)
    for i in range(len(result) - 1, -1, -1):
        msg = result[i]
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            result[i] = {
                **msg,
                "content": [{
                    "type": "text",
                    "text": content,
                    "cache_control": {"type": "ephemeral"},
                }],
            }
        elif isinstance(content, list) and content:
            new_content = list(content)
            last_block = new_content[-1]
            if isinstance(last_block, dict) and "cache_control" not in last_block:
                new_content[-1] = {**last_block, "cache_control": {"type": "ephemeral"}}
            result[i] = {**msg, "content": new_content}
        break
    return result


# ── Usage helpers ─────────────────────────────────────────────────────────


def _usage_dict(u: Any) -> dict[str, Any]:
    if u is None:
        return {"input_tokens": 0, "output_tokens": 0,
                "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    if hasattr(u, "model_dump"):
        d = u.model_dump()
    else:
        d = dict(u) if isinstance(u, dict) else {}
    return {
        "input_tokens": int(d.get("input_tokens") or 0),
        "output_tokens": int(d.get("output_tokens") or 0),
        "cache_creation_input_tokens": int(d.get("cache_creation_input_tokens") or 0),
        "cache_read_input_tokens": int(d.get("cache_read_input_tokens") or 0),
    }


def _accumulate_usage(total: dict[str, int], part: dict[str, Any]) -> None:
    for k in total:
        total[k] += int(part.get(k, 0))


# ── Event types for REPL rendering ───────────────────────────────────────


@dataclass
class TextChunk:
    text: str

@dataclass
class ThinkingChunk:
    text: str

@dataclass
class ToolStart:
    name: str
    inputs: dict

@dataclass
class ToolEnd:
    name: str
    result: str
    permitted: bool = True

@dataclass
class TurnDone:
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0

@dataclass
class PermissionRequest:
    """Yielded when permission is needed. Caller sets .granted before resuming."""
    description: str
    granted: bool = False

@dataclass
class CompactionNotice:
    """Yielded when context compaction occurs."""
    old_count: int
    new_count: int


@dataclass
class AgentState:
    messages: list = field(default_factory=list)
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    turn_count: int = 0
    last_input_tokens: int = 0
    last_output_tokens: int = 0


# ── API call with retry ──────────────────────────────────────────────────


def _api_call_streaming(client: anthropic.Anthropic, kwargs: dict, *, on_retry=None):
    last_exc = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            return client.messages.stream(**kwargs)
        except (anthropic.APIError, anthropic.APIConnectionError) as e:
            last_exc = e
            if attempt < MAX_RETRIES and _should_retry(e):
                delay = _retry_delay(attempt, e)
                if on_retry:
                    on_retry(attempt + 1, MAX_RETRIES, delay, e)
                time.sleep(delay)
                continue
            raise
    raise last_exc  # type: ignore[misc]


def _api_call_create(client: anthropic.Anthropic, kwargs: dict, *, on_retry=None):
    last_exc = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            return client.messages.create(**kwargs)
        except (anthropic.APIError, anthropic.APIConnectionError) as e:
            last_exc = e
            if attempt < MAX_RETRIES and _should_retry(e):
                delay = _retry_delay(attempt, e)
                if on_retry:
                    on_retry(attempt + 1, MAX_RETRIES, delay, e)
                time.sleep(delay)
                continue
            raise
    raise last_exc  # type: ignore[misc]


# ── Streaming agent loop (for interactive REPL) ──────────────────────────

MAX_CONTINUATIONS = 3


def run_streaming(
    user_message: str,
    state: AgentState,
    *,
    client: anthropic.Anthropic,
    model: str,
    system_prompt: str,
    tools: list[dict],
    max_tokens: int = 16_384,
    cwd: Path,
    thinking: bool = False,
    thinking_budget: int = 10_000,
    permission_mode: str = "accept-all",
    enable_cache: bool = True,
) -> Generator:
    """Generator-based streaming agent loop.

    Features: retry, auto-continuation, Ctrl+C interrupt, prompt caching,
    automatic context compaction.
    """
    global CONTEXT_WINDOW_TOKENS
    state.messages = shrink_old_tool_results(state.messages)
    # ── Context compaction check (before adding new message) ──
    if _needs_compaction(state.messages, state.last_input_tokens):
        old_count = len(state.messages)
        state.messages = compact_messages(state.messages, client, model, system_prompt)
        if len(state.messages) < old_count:
            from nano_claude_code.session import META as _META
            _META["compactions"] += 1
        yield CompactionNotice(old_count, len(state.messages))

    state.messages.append({"role": "user", "content": user_message})
    continuations = 0

    cached_system = _build_cached_system(system_prompt) if enable_cache else system_prompt
    stream_retries = 0
    dead_nudges = 0
    ctx_retries = 0
    overhead = (len(system_prompt) + len(json.dumps(tools, default=str))) // 4
    limit = int(CONTEXT_WINDOW_TOKENS * COMPACTION_THRESHOLD)     # Auto-Compact aus: riesig, greift nie

    while True:
        state.turn_count += 1
        out_started = False  # Text/Tool schon an die UI gegeben? Dann kein stilles Neuanfragen mehr

        if _next_input_tokens(state, overhead) > limit and len(state.messages) > 2:
            old_count = len(state.messages)
            state.messages = make_room(state.messages, client, model)
            state.last_input_tokens = state.last_output_tokens = 0
            if len(state.messages) < old_count:
                from nano_claude_code.session import META as _META
                _META["compactions"] += 1
                yield CompactionNotice(old_count, len(state.messages))

        msgs_for_api = _add_cache_breakpoints(state.messages) if enable_cache else state.messages

        kwargs: dict[str, Any] = {
            "model": model, "max_tokens": max_tokens, "system": cached_system,
            "messages": msgs_for_api, "tools": tools,
        }
        if thinking:
            kwargs["thinking"] = {"type": "enabled", "budget_tokens": thinking_budget}

        tool_uses: list[Any] = []
        in_tokens = out_tokens = 0
        cache_creation = cache_read = 0
        final = None
        reasoning_tokens = None   # vom Backend gemeldete Denk-Tokens dieses Aufrufs
        cached_seen = None        # vom Proxy gemeldeter Cache-Treffer (cached_tokens), None = unbekannt

        try:
            stream_ctx = _api_call_streaming(
                client, kwargs,
                on_retry=lambda a, m, d, e: None,
            )
            with stream_ctx as stream:
                for event in stream:
                    etype = getattr(event, "type", None)
                    if etype == "message_delta":
                        _u = getattr(event, "usage", None)
                        _r = getattr(_u, "reasoning_tokens", None)
                        if _r is None and getattr(_u, "model_extra", None):
                            _r = _u.model_extra.get("reasoning_tokens")
                        if isinstance(_r, (int, float)):
                            reasoning_tokens = int(_r)
                        _c = getattr(_u, "cached_tokens", None)
                        if _c is None and getattr(_u, "model_extra", None):
                            _c = _u.model_extra.get("cached_tokens")
                        if isinstance(_c, (int, float)):
                            cached_seen = int(_c)
                    if etype == "content_block_delta":
                        delta = event.delta
                        dtype = getattr(delta, "type", None)
                        if dtype == "text_delta":
                            out_started = True
                            yield TextChunk(delta.text)
                        elif dtype == "thinking_delta":
                            yield ThinkingChunk(delta.thinking)

                final = stream.get_final_message()
                usage = _usage_dict(getattr(final, "usage", None))
                in_tokens = usage["input_tokens"]
                out_tokens = usage["output_tokens"]
                cache_creation = usage["cache_creation_input_tokens"]
                cache_read = usage["cache_read_input_tokens"]
                state.total_input_tokens += in_tokens
                state.total_output_tokens += out_tokens
                state.last_input_tokens = in_tokens + cache_creation + cache_read
                state.last_output_tokens = out_tokens
                if CACHE_HOOK:
                    try:
                        CACHE_HOOK(cached_seen, in_tokens)
                    except Exception:
                        pass
                if USAGE_HOOK:
                    USAGE_HOOK(reasoning_tokens, None if reasoning_tokens is None else max(0, out_tokens - reasoning_tokens))

                for block in final.content:
                    if block.type == "tool_use":
                        tool_uses.append(block)

                state.messages.append({"role": "assistant", "content": final.content})
        except KeyboardInterrupt:
            yield TextChunk("\n[interrupted by user]\n")
            break
        except (anthropic.APIError, httpx.TransportError) as e:
            if (COMPACTION_THRESHOLD < 1e8 and not out_started and ctx_retries < CTX_ERROR_RETRIES
                    and any(k in str(e).lower() for k in _CTX_ERR_MARKS)):
                ctx_retries += 1
                real = re.search(r"> (\d+) maximum", str(e))       # echtes Fenster des Backends übernehmen
                if real and 4000 <= int(real.group(1)) < CONTEXT_WINDOW_TOKENS:
                    CONTEXT_WINDOW_TOKENS = int(real.group(1))
                    limit = int(CONTEXT_WINDOW_TOKENS * COMPACTION_THRESHOLD)
                state.turn_count -= 1
                old_count = len(state.messages)
                yield TextChunk(f"\n[Kontext voll – Qode komprimiert und fragt erneut ({ctx_retries}/{CTX_ERROR_RETRIES})]\n")
                state.messages = make_room(state.messages, client, model, hard=True)
                state.last_input_tokens = state.last_output_tokens = 0
                yield CompactionNotice(old_count, len(state.messages))
                continue
            # Fehler beim Lesen des Streams (503 'Loading model', abgerissene Verbindung):
            # der Retry in _api_call_streaming greift hier nie, weil stream() erst beim Lesen verbindet.
            if (stream_retries < STREAM_RETRY_MAX and (isinstance(e, httpx.TransportError) or _should_retry(e))):
                stream_retries += 1
                state.turn_count -= 1
                wait = min(60, 5 * 2 ** (stream_retries - 1))  # 5, 10, 20, 40, 60, 60 … s
                teil = " – Teilantwort verworfen" if out_started else ""
                yield TextChunk(f"\n[Verbindung zum Modell gestört ({type(e).__name__}){teil} – Wiederholung {stream_retries}/{STREAM_RETRY_MAX} in {wait}s]\n")
                time.sleep(wait)
                continue
            yield TextChunk(f"\n[API Error: {e}]\n")
            break
        stream_retries = ctx_retries = 0

        yield TurnDone(in_tokens, out_tokens, cache_creation, cache_read)

        if final and not tool_uses and dead_nudges < DEAD_END_NUDGES and _dead_end_text(final.content):
            # Sackgasse: Ersatzmeldung wieder aus dem Verlauf nehmen und mit kurzer Anweisung selbst nachfassen
            dead_nudges += 1
            state.messages.pop()
            nudge = ("Dein letztes Nachdenken lieferte keine Antwort. Denke nur kurz nach und führe SOFORT den "
                     "nächsten kleinen Schritt aus (ein Tool-Aufruf oder eine kurze Antwort).")
            last = state.messages[-1] if state.messages else None
            if last and last.get("role") == "user":
                c = last.get("content")
                last["content"] = (c + "\n\n" + nudge) if isinstance(c, str) else list(c or []) + [{"type": "text", "text": nudge}]
            else:
                state.messages.append({"role": "user", "content": nudge})
            yield TextChunk(f"\n[Sackgasse – Qode fasst selbst nach ({dead_nudges}/{DEAD_END_NUDGES})]\n")
            continue

        if final and final.stop_reason == "max_tokens" and not tool_uses:
            continuations += 1
            if continuations <= MAX_CONTINUATIONS:
                yield TextChunk("")
                state.messages.append({
                    "role": "user",
                    "content": "Please continue from where you left off. Do not repeat what you already said.",
                })
                continue
            else:
                yield TextChunk("\n[Reached max continuations limit]\n")
                break

        continuations = 0

        if final is None or final.stop_reason != "tool_use" or not tool_uses:
            break

        tool_results = []
        for tu in tool_uses:
            raw_in = tu.input if isinstance(tu.input, dict) else {}

            yield ToolStart(tu.name, raw_in)

            if needs_permission(tu.name, raw_in, permission_mode):
                desc = describe_permission(tu.name, raw_in)
                req = PermissionRequest(description=desc)
                yield req
                if not req.granted:
                    result = "Denied: user rejected this operation"
                    yield ToolEnd(tu.name, result, permitted=False)
                    tool_results.append({
                        "type": "tool_result", "tool_use_id": tu.id,
                        "content": result, "is_error": True,
                    })
                    continue

            try:
                result = dispatch_tool(cwd, tu.name, raw_in)
            except KeyboardInterrupt:
                result = "Error: operation interrupted by user"
            is_err = isinstance(result, str) and result.startswith("Error:")
            display = result if isinstance(result, str) else f"[{tu.name}: rich content ({len(result)} blocks)]"
            yield ToolEnd(tu.name, display, permitted=True)
            tool_results.append({
                "type": "tool_result", "tool_use_id": tu.id,
                "content": result, "is_error": is_err,
            })

        state.messages.append({"role": "user", "content": tool_results})


# ── Non-streaming agent loop (for harness / --print mode) ────────────────


def run_agent_loop(
    *,
    cwd: Path,
    user_prompt: str,
    model: str | None,
    max_turns: int,
    bare: bool,
    verbose: bool,
    streaming: bool = False,
    thinking: bool = False,
    thinking_budget: int = 10_000,
    initial_messages: list[dict[str, Any]] | None = None,
    session_file: str | None = None,
) -> int:
    """Run the agent loop with stream-json output for the SWE-bench harness."""
    cwd = cwd.resolve()
    model_id = resolve_model(model)
    system = build_system_prompt(cwd=str(cwd), bare=bare)
    tools = anthropic_tool_defs()

    api_env = resolve_api_env()
    if not api_env.get("api_key"):
        emit_result(subtype="error_during_execution", is_error=True, num_turns=0,
                    duration_ms=0, errors=[
                        "No API key found. Set OPENAI_COMPAT_* or ANTHROPIC_API_KEY or OPENROUTER_API_KEY in .env or env",
                    ])
        return 1

    if api_env.get("provider") == "openai_compat":
        from nano_claude_code.openai_compat import run_agent_loop_openai

        return run_agent_loop_openai(
            cwd=cwd,
            user_prompt=user_prompt,
            model=model,
            max_turns=max_turns,
            bare=bare,
            verbose=verbose,
            streaming=streaming,
            thinking=thinking,
            thinking_budget=thinking_budget,
            initial_messages=initial_messages,
            session_file=session_file,
        )

    api_env.pop("provider", None)
    client = anthropic.Anthropic(**api_env)
    if initial_messages is not None:
        messages = copy.deepcopy(initial_messages)
    else:
        messages = [{"role": "user", "content": user_prompt}]
    total_usage: dict[str, int] = {
        "input_tokens": 0, "output_tokens": 0,
        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
    }
    t0 = time.time()
    total_api_ms = 0
    turns = 0
    continuations = 0

    cached_system = _build_cached_system(system)

    for turn in range(max_turns):
        turns = turn + 1
        api_ms_start = time.time()

        msgs_for_api = _add_cache_breakpoints(messages)

        create_kwargs: dict[str, Any] = {
            "model": model_id, "max_tokens": 16_384, "system": cached_system,
            "tools": tools, "messages": msgs_for_api,
        }
        if thinking:
            create_kwargs["thinking"] = {"type": "enabled", "budget_tokens": thinking_budget}

        def on_retry(attempt, max_r, delay, exc):
            print(f"[Retry {attempt}/{max_r} in {delay:.1f}s: {exc}]", file=sys.stderr)

        if streaming:
            resp = _stream_one_turn(client, create_kwargs, verbose=verbose, on_retry=on_retry)
            if resp is None:
                emit_result(subtype="error_during_execution", is_error=True, num_turns=turns,
                            duration_ms=int((time.time() - t0) * 1000),
                            errors=["Streaming API call failed"], usage=total_usage)
                return 1
        else:
            try:
                resp = _api_call_create(client, create_kwargs, on_retry=on_retry)
            except (anthropic.APIError, anthropic.APIConnectionError) as e:
                emit_result(subtype="error_during_execution", is_error=True, num_turns=turns,
                            duration_ms=int((time.time() - t0) * 1000),
                            errors=[str(e)], usage=total_usage)
                return 1

        api_ms = int((time.time() - api_ms_start) * 1000)
        total_api_ms += api_ms

        u = _usage_dict(getattr(resp, "usage", None))
        _accumulate_usage(total_usage, u)

        inner = api_message_to_stream_message(resp)
        emit_assistant(message=inner, request_id=getattr(resp, "id", None))

        blocks = list(resp.content)
        text_parts = [b.text for b in blocks if b.type == "text"]
        tool_uses = [b for b in blocks if b.type == "tool_use"]
        combined_text = "\n".join(text_parts)

        if resp.stop_reason == "max_tokens" and not tool_uses:
            continuations += 1
            if continuations <= MAX_CONTINUATIONS:
                messages.append({"role": "assistant",
                                 "content": [c.model_dump(mode="json") for c in resp.content]})
                messages.append({"role": "user",
                                 "content": "Please continue from where you left off. Do not repeat what you already said."})
                continue

        continuations = 0

        if resp.stop_reason == "end_turn" and not tool_uses:
            messages.append({"role": "assistant",
                             "content": [c.model_dump(mode="json") for c in resp.content]})
            nsf = _persist_session_snapshot(
                session_file, messages, turns=turns, model_id=model_id, total_usage=total_usage,
            )
            emit_result(subtype="success", is_error=False, num_turns=turns,
                        duration_ms=int((time.time() - t0) * 1000),
                        duration_api_ms=total_api_ms,
                        result_text=combined_text.strip() or "(no text)", usage=total_usage,
                        nano_session_file=nsf)
            return 0

        if not tool_uses:
            messages.append({"role": "assistant",
                             "content": [c.model_dump(mode="json") for c in resp.content]})
            nsf = _persist_session_snapshot(
                session_file, messages, turns=turns, model_id=model_id, total_usage=total_usage,
            )
            emit_result(subtype="success", is_error=False, num_turns=turns,
                        duration_ms=int((time.time() - t0) * 1000),
                        duration_api_ms=total_api_ms,
                        result_text=combined_text.strip() or "(no tool calls; stopping)",
                        usage=total_usage,
                        nano_session_file=nsf)
            return 0

        result_blocks: list[dict[str, Any]] = []
        for tu in tool_uses:
            raw_in = tu.input if isinstance(tu.input, dict) else {}
            out = dispatch_tool(cwd, tu.name, raw_in)
            is_err = isinstance(out, str) and out.startswith("Error:")
            result_blocks.append({
                "type": "tool_result", "tool_use_id": tu.id,
                "content": out, "is_error": is_err,
            })

        emit_user_tool_results(result_blocks)
        messages.append({"role": "assistant",
                         "content": [c.model_dump(mode="json") for c in resp.content]})
        messages.append({"role": "user", "content": result_blocks})

    emit_result(subtype="error_max_turns", is_error=True, num_turns=max_turns,
                duration_ms=int((time.time() - t0) * 1000), duration_api_ms=total_api_ms,
                errors=[f"Reached max turns ({max_turns})"], usage=total_usage)
    return 1


def _stream_one_turn(client: anthropic.Anthropic, kwargs: dict[str, Any],
                     *, verbose: bool = False, on_retry=None) -> Any | None:
    try:
        stream_ctx = _api_call_streaming(client, kwargs, on_retry=on_retry)
        with stream_ctx as stream:
            for event in stream:
                etype = getattr(event, "type", None)
                if etype == "content_block_delta":
                    delta = event.delta
                    dtype = getattr(delta, "type", None)
                    if dtype == "text_delta" and verbose:
                        emit_stream_delta(delta_type="text", content=delta.text)
                    elif dtype == "thinking_delta" and verbose:
                        emit_stream_delta(delta_type="thinking", content=delta.thinking)
            return stream.get_final_message()
    except (anthropic.APIError, anthropic.APIConnectionError) as e:
        print(f"[stream error: {e}]", file=sys.stderr)
        return None
