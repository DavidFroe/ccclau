"""CLI: Full interactive REPL + non-interactive print mode with all slash commands.

Ported from nano-claude-code TypeScript (main.tsx, screens/REPL.tsx, cli/print.ts).
Features: streaming, slash commands, session save/load, cost tracking, permissions,
rich markdown rendering, extended thinking, and stream-json harness output.
"""

from __future__ import annotations

import argparse
import atexit
import json
import os
import readline
import re
import sys
import time
from pathlib import Path
from typing import Any

from nano_claude_code.i18n import _
from nano_claude_code.agent import (
    AgentState,
    CompactionNotice,
    PermissionRequest,
    TextChunk,
    ThinkingChunk,
    ToolEnd,
    ToolStart,
    TurnDone,
    run_agent_loop,
    run_streaming,
    shrink_old_tool_results,
)
from nano_claude_code.config import (
    HISTORY_FILE,
    MODELS,
    PERMISSION_MODES,
    SESSIONS_DIR,
    calc_cost,
    ensure_dirs,
    load_config,
    load_dotenv,
    resolve_api_env,
    save_config,
)
from nano_claude_code.permissions import describe_permission, needs_permission
from nano_claude_code.prompts import build_system_prompt, resolve_model
from nano_claude_code.session import (
    auto_save_session,
    list_sessions,
    list_sessions_with_info,
    load_latest_session,
    load_session,
    rename_session,
    save_session,
    search_sessions,
)
from nano_claude_code.agents import clear_agent_cache, get_agents, tools_summary
from nano_claude_code.skills import (
    clear_skill_cache,
    format_skill_listing,
    get_skills,
    get_user_invocable_skills,
)
from nano_claude_code.tools_impl import anthropic_tool_defs, get_todos


# ── Optional rich rendering ───────────────────────────────────────────────

try:
    from rich.console import Console
    from rich.markdown import Markdown

    _RICH = True
    _console = Console()
except ImportError:
    _RICH = False
    _console = None


# ── ANSI helpers ──────────────────────────────────────────────────────────

_C = {
    "cyan": "\033[36m", "green": "\033[32m", "yellow": "\033[33m",
    "red": "\033[31m", "blue": "\033[34m", "magenta": "\033[35m",
    "bold": "\033[1m", "dim": "\033[2m", "reset": "\033[0m",
}


def _clr(text: str, *keys: str) -> str:
    return "".join(_C.get(k, "") for k in keys) + str(text) + _C["reset"]


def _info(msg: str) -> None:
    print(_clr(msg, "cyan"))


def _ok(msg: str) -> None:
    print(_clr(msg, "green"))


def _warn(msg: str) -> None:
    print(_clr(f"Warning: {msg}", "yellow"))


def _err(msg: str) -> None:
    print(_clr(f"Error: {msg}", "red"), file=sys.stderr)


# ── Tool description for display ─────────────────────────────────────────

def _tool_desc(name: str, inputs: dict) -> str:
    if name == "Read":
        return f"Read({inputs.get('file_path', '')})"
    if name == "Write":
        return f"Write({inputs.get('file_path', '')})"
    if name == "Edit":
        return f"Edit({inputs.get('file_path', '')})"
    if name == "Bash":
        return f"Bash({inputs.get('command', '')[:80]})"
    if name == "Glob":
        return f"Glob({inputs.get('pattern', '')})"
    if name == "Grep":
        return f"Grep({inputs.get('pattern', '')})"
    if name == "WebFetch":
        return f"WebFetch({inputs.get('url', '')[:60]})"
    if name == "WebSearch":
        return f"WebSearch({inputs.get('query', '')})"
    if name == "NotebookEdit":
        return f"NotebookEdit({inputs.get('target_notebook', '')}:{inputs.get('cell_idx', '')})"
    if name == "TodoWrite":
        todos = inputs.get("todos", [])
        return f"TodoWrite({len(todos)} items)"
    if name == "Agent":
        return f"Agent({inputs.get('description', inputs.get('prompt', '')[:40])})"
    return f"{name}(...)"


# ── Permission prompt ─────────────────────────────────────────────────────

def _ask_permission(desc: str, config: dict) -> bool:
    try:
        print()
        ans = input(_clr(f"  Allow: {desc} [y/N/a(ccept-all)] ", "yellow")).strip().lower()
        if ans == "a":
            config["permission_mode"] = "accept-all"
            _ok("  Permission mode set to accept-all for this session.")
            return True
        return ans in ("y", "yes")
    except (KeyboardInterrupt, EOFError):
        print()
        return False


# ── Markdown rendering ────────────────────────────────────────────────────

_accumulated_text: list[str] = []


def _stream_text(chunk: str) -> None:
    print(chunk, end="", flush=True)
    _accumulated_text.append(chunk)


def _flush_response() -> None:
    full = "".join(_accumulated_text)
    _accumulated_text.clear()
    if _RICH and full.strip() and any(c in full for c in ("#", "*", "`", "_", "[")):
        print()
        _console.print(Markdown(full))
        return
    print()


# ── Slash commands ────────────────────────────────────────────────────────
# Modeled after nano-claude-code TypeScript commands.ts
#
# Categories:
#   Session    : /clear /new /compact /save /load /export /history
#   Model      : /model /thinking /verbose
#   Navigation : /cwd /files /diff /status /context /cost /todos
#   System     : /permissions /config /init /doctor
#   Agent      : /btw /review
#   Misc       : /copy /bug /help /exit /quit

def _cmd_help(_args: str, _state: AgentState, _config: dict) -> bool:
    print(_clr("\n  " + _("nano.cmd.session"), "bold"))
    print("    " + _("nano.cmd.session.clear"))
    print("    " + _("nano.cmd.session.compact"))
    print("    " + _("nano.cmd.session.save"))
    print("    " + _("nano.cmd.session.load"))
    print("    " + _("nano.cmd.session.export"))
    print("    " + _("nano.cmd.session.history"))
    print("    " + _("nano.cmd.session.rename"))
    print(_clr("\n  " + _("nano.cmd.model"), "bold"))
    print("    " + _("nano.cmd.model.model"))
    print("    " + _("nano.cmd.model.thinking"))
    print("    " + _("nano.cmd.model.verbose"))
    print(_clr("\n  " + _("nano.cmd.nav"), "bold"))
    print("    " + _("nano.cmd.nav.cwd"))
    print("    " + _("nano.cmd.nav.files"))
    print("    " + _("nano.cmd.nav.diff"))
    print("    " + _("nano.cmd.nav.status"))
    print("    " + _("nano.cmd.nav.context"))
    print("    " + _("nano.cmd.nav.cost"))
    print("    " + _("nano.cmd.nav.tools"))
    print("    " + _("nano.cmd.nav.preprompt"))
    print("    " + _("nano.cmd.nav.todos"))
    print(_clr("\n  " + _("nano.cmd.sys"), "bold"))
    print("    " + _("nano.cmd.sys.permissions"))
    print("    " + _("nano.cmd.sys.config"))
    print("    " + _("nano.cmd.sys.init"))
    print("    " + _("nano.cmd.sys.doctor"))
    print(_clr("\n  " + _("nano.cmd.agent"), "bold"))
    print("    " + _("nano.cmd.agent.btw"))
    print("    " + _("nano.cmd.agent.review"))
    print("    " + _("nano.cmd.agent.skills"))
    print("    " + _("nano.cmd.agent.agents"))
    print(_clr("\n  " + _("nano.cmd.misc"), "bold"))
    print("    " + _("nano.cmd.misc.copy"))
    print("    " + _("nano.cmd.misc.bug"))
    print("    " + _("nano.cmd.misc.help"))
    print("    " + _("nano.cmd.misc.exit"))
    print()
    return True


def _cmd_clear(_args: str, state: AgentState, _config: dict) -> bool:
    state.messages.clear()
    state.turn_count = 0
    _ok(_("nano.msg.cleared"))
    return True


def _cmd_model(args: str, _state: AgentState, config: dict) -> bool:
    """Modell wählen: öffnet dasselbe Menü wie clau (clau --pick-model). Der Proxy erkennt "owl-<ID>" und
    leitet die Anfragen ab sofort an dieses Modell; Kontextfenster und Anzeige werden mitgezogen."""
    import shlex
    import subprocess
    import tempfile
    cmd = os.environ.get("NANO_PICK_MODEL_CMD", "").strip()
    if not cmd:
        _info(_("nano.msg.model_current", config['model']))
        _info("Modellwahl nur über clau (starten mit clau → Qode).")
        return True
    out = tempfile.mktemp(prefix="qode-model-")
    spec = args.strip()
    if spec and not spec.startswith("owl:") and spec.replace("-", "").isalnum():
        spec = "owl:" + spec
    try:
        subprocess.run(shlex.split(cmd) + [out] + ([spec] if spec else []), check=False)
        line = open(out, encoding="utf-8").read().strip()
    except Exception:
        _info("Modellwahl abgebrochen.")
        return True
    finally:
        try:
            os.remove(out)
        except OSError:
            pass
    chosen, _, ctx = line.partition("\t")
    if not chosen.startswith("owl:"):
        _info(f"{chosen or '(nichts)'}: Qode läuft nur mit owl-Modellen — nicht gewechselt.")
        return True
    owl_id = chosen[4:]
    config["model"] = f"owl-{owl_id}"
    os.environ["NANO_MODEL_LABEL"] = chosen
    if ctx.strip().isdigit():
        os.environ["NANO_CONTEXT_WINDOW"] = ctx.strip()
        try:
            import nano_claude_code.agent as _ag
            import nano_claude_code.openai_compat as _oc
            _ag.CONTEXT_WINDOW_TOKENS = _oc.CONTEXT_WINDOW_TOKENS = int(ctx)
        except Exception:
            pass
    _ok(f"Modell: {chosen}" + (f"  (Kontext {int(ctx)//1000}k)" if ctx.strip().isdigit() else ""))
    return True


def _cmd_compress(args: str, _state: AgentState, _config: dict) -> bool:
    """Wer komprimiert? harness = Qode selbst (Auto-Compact) · claw = QuiteQue-claw-compactor (Qode nur als
    Notbremse bei 95 %) · beide. Gilt sofort für diese Sitzung (Proxy-Schalter + Schwelle)."""
    import json as _json
    import re as _re
    import urllib.request
    modes = {"1": "harness", "2": "claw", "3": "beide", "harness": "harness", "claw": "claw", "beide": "beide"}
    cur = os.environ.get("NANO_COMPACT_MODE", "harness")
    arg = args.strip().lower()
    if arg not in modes:
        print(f"  Wer komprimiert?  (jetzt: {cur})")
        print("    1) harness  Qode selbst (integriertes Auto-Compact)")
        print("    2) claw     QuiteQue claw-compactor kürzt jede Anfrage, Qode nur als Notbremse bei 95 %")
        print("    3) beide    claw-compactor + Auto-Compact")
        try:
            arg = input("  Auswahl [1-3, Enter=abbrechen]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            arg = ""
        if arg not in modes:
            return True
    mode = modes[arg]
    # Proxy-Schalter über den Steuerport (Token steht in der Registry-Datei des Proxys)
    port = (_re.search(r":(\d+)", os.environ.get("ANTHROPIC_BASE_URL", "")) or [None, ""])[1]
    ok = False
    try:
        reg = _json.load(open(os.path.expanduser(f"~/.cache/clau/proxies/{port}.json")))
        rq = urllib.request.Request(f"http://127.0.0.1:{reg['steuerung']}/claw", method="POST",
                                    data=_json.dumps({"aktiv": mode != "harness"}).encode(),
                                    headers={"X-Clau-Token": reg["token"], "Content-Type": "application/json"})
        urllib.request.urlopen(rq, timeout=5).read()
        ok = True
    except Exception as e:
        _info(f"claw-compactor ließ sich nicht umschalten ({e}).")
    try:
        import nano_claude_code.agent as _ag
        pct = 95.0 if mode == "claw" else float(os.environ.get("NANO_COMPACT_PCT_BASE") or 80)
        _ag.COMPACTION_THRESHOLD = pct / 100
    except Exception:
        pass
    os.environ["NANO_COMPACT_MODE"] = mode
    try:
        from nano_claude_code.screen import SCREEN as _S
        _S.update_info(forge=mode)
    except Exception:
        pass
    _ok(f"Komprimieren: {mode}" + ("" if ok or mode == "harness" else "  (nur Schwelle geändert)"))
    return True


def _cmd_config(args: str, _state: AgentState, config: dict) -> bool:
    if not args.strip():
        display = {k: v for k, v in config.items() if k != "api_key"}
        print(json.dumps(display, indent=2))
    elif "=" in args:
        key, _, val = args.partition("=")
        key, val_str = key.strip(), val.strip()
        parsed_val: Any
        if val_str.lower() in ("true", "false"):
            parsed_val = val_str.lower() == "true"
        elif val_str.isdigit():
            parsed_val = int(val_str)
        else:
            parsed_val = val_str
        config[key] = parsed_val
        save_config(config)
        _ok(_("nano.msg.config_set", key, parsed_val))
    else:
        k = args.strip()
        v = config.get(k, "(not set)")
        _info(f"{k} = {v}")
    return True


def _cmd_save(args: str, state: AgentState, config: dict) -> bool:
    filename = args.strip() or None
    title = config.get("_session_title")
    try:
        path = save_session(
            state.messages, filename=filename,
            turn_count=state.turn_count,
            total_input_tokens=state.total_input_tokens,
            total_output_tokens=state.total_output_tokens,
            model=config.get("model", ""),
            title=title,
        )
        _ok(_("nano.msg.session_saved", path))
        if title:
            _info(_("nano.msg.session_title", title))
    except Exception as e:
        _err(str(e))
    return True


def _cmd_load(args: str, state: AgentState, config: dict) -> bool:
    query = args.strip()
    if not query:
        infos = list_sessions_with_info()
        if not infos:
            _info(_("nano.msg.no_sessions"))
            return True
        _info(_("nano.msg.saved_sessions"))
        for info in infos[:20]:
            title = info.get("title", "")
            fname = info.get("filename", "?")
            turns = info.get("turn_count", 0)
            msgs = info.get("message_count", 0)
            saved = info.get("saved_at", "")[:16]
            title_str = f"  {_clr(title, 'bold')}" if title else ""
            print(f"  {_clr(fname, 'cyan')}  {msgs}msg {turns}t  {_clr(saved, 'dim')}{title_str}")
        _info("\n" + _("nano.msg.load_hint"))
        return True

    if query.endswith(".json"):
        try:
            data = load_session(query)
            state.messages = data.get("messages", [])
            state.turn_count = data.get("turn_count", 0)
            state.total_input_tokens = data.get("total_input_tokens", 0)
            state.total_output_tokens = data.get("total_output_tokens", 0)
            config["_session_title"] = data.get("title", "")
            title = data.get("title", "")
            _ok(_("nano.msg.session_loaded", len(state.messages), state.turn_count))
            if title:
                _info(_("nano.msg.session_title", title))
            return True
        except Exception as e:
            _err(str(e))
            return True

    results = search_sessions(query)
    if not results:
        _info(_("nano.msg.no_match_query", query))
        return True

    if len(results) == 1:
        info = results[0]
        try:
            data = load_session(info["filename"])
            state.messages = data.get("messages", [])
            state.turn_count = data.get("turn_count", 0)
            state.total_input_tokens = data.get("total_input_tokens", 0)
            state.total_output_tokens = data.get("total_output_tokens", 0)
            config["_session_title"] = data.get("title", "")
            _ok(_("nano.msg.session_loaded_name", info.get('title', info['filename'])))
            return True
        except Exception as e:
            _err(str(e))
            return True

    _info(_("nano.msg.multi_match", query))
    for info in results[:15]:
        title = info.get("title", "")
        fname = info.get("filename", "?")
        print(f"  {_clr(fname, 'cyan')}  {_clr(title, 'bold')}")
    _info("  " + _("nano.msg.load_specific"))
    return True


def _cmd_export(args: str, state: AgentState, _config: dict) -> bool:
    """Export conversation as a markdown file."""
    if not state.messages:
        _info(_("nano.msg.export_empty"))
        return True
    filename = args.strip() or f"conversation_{int(__import__('time').time())}.md"
    lines: list[str] = ["# Nano Claude Code — Conversation Export\n"]
    for m in state.messages:
        role = m.get("role", "unknown").upper()
        content = m.get("content", "")
        if isinstance(content, list):
            parts = []
            for b in content:
                if isinstance(b, dict):
                    if b.get("type") == "text":
                        parts.append(b.get("text", ""))
                    elif b.get("type") == "tool_use":
                        parts.append(f"**[Tool: {b.get('name', '?')}]**\n```json\n{json.dumps(b.get('input', {}), indent=2)}\n```")
                    elif b.get("type") == "tool_result":
                        parts.append(f"**[Tool Result]**\n```\n{str(b.get('content', ''))[:500]}\n```")
            content = "\n\n".join(parts)
        lines.append(f"## {role}\n\n{content}\n\n---\n")
    try:
        Path(filename).write_text("\n".join(lines))
        _ok(f"Exported to {filename}")
    except Exception as e:
        _err(str(e))
    return True


def _cmd_history(_args: str, state: AgentState, _config: dict) -> bool:
    if not state.messages:
        _info("(empty conversation)")
        return True
    for i, m in enumerate(state.messages):
        role = m.get("role", "?")
        content = m.get("content", "")
        if isinstance(content, str):
            print(f"[{i}] {_clr(role.upper(), 'bold')}: {content[:150]}")
        elif isinstance(content, list):
            types = []
            for b in content:
                if isinstance(b, dict):
                    types.append(b.get("type", "?"))
                else:
                    types.append(getattr(b, "type", "?"))
            print(f"[{i}] {_clr(role.upper(), 'bold')}: [{', '.join(types)}]")
    return True


def _cmd_context(_args: str, state: AgentState, config: dict) -> bool:
    msg_chars = sum(len(str(m.get("content", ""))) for m in state.messages)
    est_tokens = msg_chars // 4
    _info(f"Messages: {len(state.messages)}")
    _info(f"Estimated context: ~{est_tokens:,} tokens")
    _info(f"Model: {config['model']}")
    _info(f"Turns: {state.turn_count}")
    return True


def _msg_text(m: dict) -> str:
    """Nachricht als Text (Inhaltsbloecke zusammengesetzt) — nur fuer Groessenanzeige in /preprompt."""
    c = m.get("content", "")
    if isinstance(c, str):
        return c
    out = []
    for b in c or []:
        d = b if isinstance(b, dict) else {k: getattr(b, k, None) for k in ("type", "text", "name", "input", "content", "thinking")}
        t = d.get("type")
        if t == "text":
            out.append(str(d.get("text") or ""))
        elif t == "thinking":
            out.append(str(d.get("thinking") or ""))
        elif t == "tool_use":
            out.append(f"[Tool {d.get('name')}] " + json.dumps(d.get("input"), ensure_ascii=False, default=str))
        elif t == "tool_result":
            cc = d.get("content")
            out.append("[Ergebnis] " + (cc if isinstance(cc, str) else json.dumps(cc, ensure_ascii=False, default=str)))
        else:
            out.append(json.dumps(d, ensure_ascii=False, default=str))
    return "\n".join(out)


def _cmd_preprompt(args: str, state: AgentState, config: dict) -> bool:
    """/preprompt: was vor deiner Frage mitgeschickt wird, in Teilen, mit Groessen (Kontext sparen)."""
    from nano_claude_code.prompts import prompt_sections
    cwd = str(Path.cwd())
    secs = prompt_sections(cwd, bare=config.get("bare", False))
    tools = anthropic_tool_defs()
    tjson = {t["name"]: json.dumps(t, ensure_ascii=False) for t in tools}
    tk = lambda n: n // 4          # grobe Schaetzung: 1 Token ~ 4 Zeichen
    window = int(os.environ.get("NANO_CONTEXT_WINDOW") or 200_000)
    parts = args.split(None, 1)
    sub = parts[0].lower() if parts else ""
    rest = parts[1].strip() if len(parts) > 1 else ""

    def show(title: str, text: str) -> None:
        print(_clr(f"── {title} · {len(text):,} Zeichen · ~{tk(len(text)):,} Tokens ──", "bold"))
        print(text if text.strip() else "(leer)")

    if sub in ("system", "alles"):
        show("System-Prompt komplett", "".join(t for _k, _n, t in secs))
        return True
    keys = {k: (n, t) for k, n, t in secs}
    alias = {"claude.md": "memory", "claudemd": "memory", "mem": "memory", "skill": "skills", "agent": "agents"}
    if sub in alias:
        sub = alias[sub]
    if sub in keys:
        show(keys[sub][0], keys[sub][1])
        return True
    if sub == "tools":
        rows = sorted(tjson.items(), key=lambda kv: -len(kv[1]))
        tot = sum(len(v) for v in tjson.values())
        print(_clr(f"── Tool-Schemas: {len(rows)} Tools · ~{tk(tot):,} Tokens (groesste zuerst) ──", "bold"))
        for n, v in rows:
            print(f"  {n:<44} ~{tk(len(v)):>6,}")
        print("  " + _("nano.msg.view_tool"))
        return True
    if sub == "tool":
        hit = [n for n in tjson if n.lower() == rest.lower()] or [n for n in tjson if rest.lower() in n.lower()]
        if not rest or not hit:
            _err("Verwendung: /preprompt tool <Name>  (Liste: /preprompt tools)")
            return True
        for n in hit[:3]:
            show(f"Tool {n}", json.dumps(next(t for t in tools if t["name"] == n), ensure_ascii=False, indent=1))
        return True
    if sub in ("msgs", "messages", "verlauf"):
        if not state.messages:
            _info("(noch keine Nachrichten)")
            return True
        tot = 0
        for i, m in enumerate(state.messages):
            t = _msg_text(m)
            tot += len(t)
            print(f"  [{i:>3}] {m.get('role', '?'):<10} ~{tk(len(t)):>6,}  {t[:70].replace(chr(10), ' ')}")
        print(f"  Summe Verlauf: ~{tk(tot):,} Tokens   ·  Einzeln: /preprompt msg <Nr>")
        return True
    if sub == "msg":
        try:
            m = state.messages[int(rest)]
        except (ValueError, IndexError):
            _err("Verwendung: /preprompt msg <Nr>  (Nummern: /preprompt msgs)")
            return True
        show(f"Nachricht {rest} ({m.get('role', '?')})", _msg_text(m))
        return True
    if sub:
        _err("Unbekannter Teil. Moeglich: system, basis, git, memory, agents, skills, extra, tools, tool <Name>, msgs, msg <Nr>")
        return True
    # Uebersicht
    n_sys = sum(len(t) for _k, _n, t in secs)
    n_tools = sum(len(v) for v in tjson.values())
    n_msg = sum(len(_msg_text(m)) for m in state.messages)
    fixed = tk(n_sys + n_tools)
    print(_clr("── Vorspann, der bei JEDER Anfrage mitgeht ──", "bold"))
    for k, n, t in secs:
        print(f"  {k:<8} {n:<44} ~{tk(len(t)):>6,}")
    print(f"  {'tools':<8} {'Tool-Schemas (' + str(len(tools)) + ' Stueck)':<44} ~{tk(n_tools):>6,}")
    print(f"  {'':<8} {'Vorspann gesamt':<44} ~{fixed:>6,}  = {100 * fixed // max(window, 1)}% von {window:,}")
    print(f"  {'msgs':<8} {'Verlauf (' + str(len(state.messages)) + ' Nachrichten)':<44} ~{tk(n_msg):>6,}")
    print(f"  {'':<8} {'alles zusammen':<44} ~{fixed + tk(n_msg):>6,}  = {100 * (fixed + tk(n_msg)) // max(window, 1)}%")
    print("  Details: /preprompt system | basis | git | memory | agents | skills | extra | tools | tool <Name> | msgs | msg <Nr>")
    print("  Sparen: NANO_TOOLS=Read,Edit,Bash,Grep (weniger Tools), CLAUDE.md kuerzen, ungenutzte Skills/Subagenten entfernen, MCP-Server abschalten (clau Menue x)")
    return True


def _blocks(m: dict) -> list[dict]:
    c = m.get("content", "")
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    out = []
    for b in c or []:
        out.append(b if isinstance(b, dict) else {k: getattr(b, k, None) for k in ("type", "text", "name", "input", "id")})
    return out


_CC_NOISE = ("<command-name>", "<command-message>", "<command-args>", "<local-command-stdout>",
             "<local-command-stderr>", "<local-command-caveat>")


def _is_cc_noise(text: str) -> bool:
    """Interne Claude-Code-Zeilen (/exit, 'Bye!', Befehls-Markup) aus importierten Sitzungen."""
    return str(text or "").lstrip().startswith(_CC_NOISE)


# Von Qode selbst eingefügte Nutzernachrichten: beim Wiederanzeigen nicht als Eingabe darstellen
_OWN_NOTES = (("Dein letztes Nachdenken lieferte keine Antwort", "[Sackgasse – Qode fasste selbst nach]"),
              ("Please continue from where you left off", ""),
              ("[Context from earlier in our conversation]", "[ältere Nachrichten sind zusammengefasst – Einzelheiten nicht mehr vorhanden]"))


def _show_recent_history(state: AgentState, messages: list | None = None) -> None:
    """Beim Fortsetzen den Verlauf so anzeigen wie beim Ausführen (gleiche Tool-Zeilen, Ergebnisse, Diffs).
    Gezeigt werden die letzten NANO_RESUME_MESSAGES Nachrichten (Standard 200, 0 = nichts)."""
    from nano_claude_code import ui
    msgs = messages if messages is not None else state.messages
    try:
        limit = int(os.environ.get("NANO_RESUME_MESSAGES") or 200)
    except ValueError:
        limit = 200
    if limit <= 0 or not msgs:
        return
    first = max(0, len(msgs) - limit)
    results = {b.get("tool_use_id"): b.get("content") for m in msgs for b in _blocks(m) if b.get("type") == "tool_result"}
    if first:
        print(ui.c(f"  ── Verlauf ab Nachricht {first} von {len(msgs)} · /history zeigt alle ──", ui.GREY))
    out = ui.TextOut()
    after_summary = False
    for m in msgs[first:]:
        role = m.get("role")
        for b in _blocks(m):
            t = b.get("type")
            text = str(b.get("text") or "").strip()
            if t == "text" and text and role == "user":
                if _is_cc_noise(text):
                    continue
                note = next((n for mark, n in _OWN_NOTES if text.startswith(mark)), None)
                after_summary = text.startswith(_OWN_NOTES[2][0])
                if note is None:
                    print("\n" + ui.c("❯ ", ui.BOLD, ui.ACCENT) + ui.c(text, ui.GREY))
                elif note:
                    print("\n" + ui.c("  " + note, ui.GREY))
            elif t == "text" and text and role == "assistant":
                if after_summary and text.startswith("Understood. I have the context"):
                    continue
                out.write(text)
                out.end_block()
            elif t == "tool_use":
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                name = b.get("name") or "?"
                print(ui.tool_line(_tool_desc(name, inp)))
                res = results.get(b.get("id"))
                if res is not None:
                    if isinstance(res, list):
                        res = "\n".join(str(x.get("text", "")) for x in res if isinstance(x, dict))
                    print(ui.tool_result(name, inp, res, not str(res).startswith("Denied:")))
    print()


def _cmd_kopf(_args: str, _state: AgentState, _config: dict) -> bool:
    """/kopf: Kopf (Modell, Tools, Session) oben ein- oder ausblenden."""
    from nano_claude_code.screen import SCREEN
    if not SCREEN.active:
        _info("Den Kopf gibt es nur in der Oberfläche mit festem Eingabefeld.")
    elif not SCREEN.toggle_header():
        _info("Fenster zu klein für den Kopf.")
    return True


def _cmd_tools(_args: str, _state: AgentState, _config: dict) -> bool:
    """/tools: alle aktiven Tools, eingebaute und je MCP-Server, mit Token-Größe der Schemas."""
    defs = anthropic_tool_defs()
    size = lambda t: len(json.dumps(t, ensure_ascii=False)) // 4
    builtin = [t for t in defs if not t["name"].startswith("mcp__")]
    print(_clr(f"── Eingebaute Tools ({len(builtin)}) ──", "bold"))
    for t in builtin:
        first = (t.get("description") or "").strip().splitlines()[0][:60] if t.get("description") else ""
        print(f"  {t['name']:<14} ~{size(t):>5,}  {first}")
    srv: dict[str, list[dict]] = {}
    for t in defs:
        if t["name"].startswith("mcp__"):
            p = t["name"].split("__")
            srv.setdefault(p[1] if len(p) >= 3 else t["name"], []).append(t)
    for name, ts in srv.items():
        print(_clr(f"── MCP-Server {name} ({len(ts)} Tools, ~{sum(size(t) for t in ts):,} Tokens) ──", "bold"))
        for t in ts:
            short = t["name"].split("__", 2)[-1]
            print(f"  {short:<28} ~{size(t):>5,}")
    if not srv:
        print(_clr("── MCP: keine Server aktiv ──", "bold"))
    allow = os.environ.get("NANO_TOOLS")
    print(f"  Summe: {len(defs)} Tools, ~{sum(size(t) for t in defs):,} Tokens bei jeder Anfrage"
          + (f"  (NANO_TOOLS={allow})" if allow else ""))
    print("  Ein-/Ausschalten: außerhalb von nano in clau, Menü x (Tools, MCP, Skills). Wirkt ab der nächsten Session. Details: /preprompt tools")
    return True


def _cmd_cost(_args: str, state: AgentState, config: dict) -> bool:
    cost = calc_cost(config["model"], state.total_input_tokens, state.total_output_tokens)
    _info(f"Input tokens:  {state.total_input_tokens:,}")
    _info(f"Output tokens: {state.total_output_tokens:,}")
    _info(f"Turns: {state.turn_count}")
    _info(f"Est. cost: ${cost:.4f} USD")
    return True


def _cmd_verbose(_args: str, _state: AgentState, config: dict) -> bool:
    config["verbose"] = not config.get("verbose", False)
    _ok(f"Verbose mode: {'ON' if config['verbose'] else 'OFF'}")
    return True


def _cmd_thinking(_args: str, _state: AgentState, config: dict) -> bool:
    config["thinking"] = not config.get("thinking", False)
    _ok(f"Extended thinking: {'ON' if config['thinking'] else 'OFF'}")
    return True


def _cmd_permissions(args: str, _state: AgentState, config: dict) -> bool:
    if not args.strip():
        _info(f"Permission mode: {config.get('permission_mode', 'auto')}")
        _info(f"Available: {', '.join(PERMISSION_MODES)}")
    else:
        mode = args.strip()
        if mode not in PERMISSION_MODES:
            _err(f"Unknown mode: {mode}. Choose: {', '.join(PERMISSION_MODES)}")
        else:
            config["permission_mode"] = mode
            save_config(config)
            _ok(f"Permission mode: {mode}")
    return True


def _cmd_cwd(args: str, _state: AgentState, _config: dict) -> bool:
    if not args.strip():
        _info(f"CWD: {os.getcwd()}")
    else:
        try:
            os.chdir(args.strip())
            clear_skill_cache()
            clear_agent_cache()
            _ok(f"Changed to: {os.getcwd()}")
        except Exception as e:
            _err(str(e))
    return True


def _cmd_todos(_args: str, _state: AgentState, _config: dict) -> bool:
    todos = get_todos()
    if not todos:
        _info("No active todos.")
        return True
    for t in todos:
        status = t.get("status", "pending")
        marker = {"pending": "○", "in_progress": "●", "completed": "✓", "cancelled": "✗"}.get(status, "?")
        print(f"  {marker} [{status}] {t.get('id', '?')}: {t.get('content', '')}")
    return True


def _cmd_compact(args: str, state: AgentState, _config: dict) -> bool:
    keep = 4
    if args.strip().isdigit():
        keep = max(2, int(args.strip()))
    if len(state.messages) <= keep:
        _info("Conversation is already short, nothing to compact.")
        return True
    old_len = len(state.messages)
    state.messages = state.messages[-keep:]
    from nano_claude_code.session import META as _META
    _META["compactions"] += 1
    _ok(f"Compacted: {old_len} → {len(state.messages)} messages (kept last {keep})")
    return True


def _cmd_diff(_args: str, _state: AgentState, _config: dict) -> bool:
    """Show uncommitted git changes."""
    import subprocess
    try:
        staged = subprocess.run(
            ["git", "diff", "--cached", "--stat"],
            capture_output=True, text=True, timeout=10,
        )
        unstaged = subprocess.run(
            ["git", "diff", "--stat"],
            capture_output=True, text=True, timeout=10,
        )
        untracked = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            capture_output=True, text=True, timeout=10,
        )
        has_output = False
        if staged.stdout.strip():
            print(_clr("\n  Staged changes:", "green", "bold"))
            print(staged.stdout)
            has_output = True
        if unstaged.stdout.strip():
            print(_clr("\n  Unstaged changes:", "yellow", "bold"))
            print(unstaged.stdout)
            has_output = True
        if untracked.stdout.strip():
            print(_clr("\n  Untracked files:", "dim"))
            for f in untracked.stdout.strip().splitlines()[:30]:
                print(f"    {f}")
            has_output = True
        if not has_output:
            _info("Working tree clean — no uncommitted changes.")
    except FileNotFoundError:
        _err("git not found.")
    except subprocess.TimeoutExpired:
        _err("git command timed out.")
    return True


def _cmd_status(_args: str, _state: AgentState, config: dict) -> bool:
    """Show version, model, provider, and environment info."""
    from nano_claude_code import __version__
    api_env = resolve_api_env(config.get("api_key"))
    provider = api_env.get("provider", "unknown")

    print(_clr("\n  Nano Claude Code Status", "bold"))
    print(f"    Version:      v{__version__}")
    print(f"    Python:       {sys.version.split()[0]}")
    print(f"    Provider:     {provider}")
    print(f"    Base URL:     {api_env.get('base_url', '(default)')}")
    print(f"    Model:        {config['model']}")
    print(f"    Permissions:  {config.get('permission_mode', 'auto')}")
    print(f"    Thinking:     {'ON' if config.get('thinking') else 'OFF'}")
    print(f"    CWD:          {os.getcwd()}")

    import subprocess
    try:
        branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            stderr=subprocess.DEVNULL, text=True, timeout=5,
        ).strip()
        print(f"    Git branch:   {branch}")
    except Exception:
        print("    Git:          (not a repo)")

    dotenv_files = _find_dotenv_files_for_display()
    if dotenv_files:
        print(f"    .env loaded:  {', '.join(dotenv_files)}")
    print()
    return True


def _find_dotenv_files_for_display() -> list[str]:
    from nano_claude_code.config import _find_dotenv_files
    return [str(p) for p in _find_dotenv_files()]


def _cmd_files(_args: str, state: AgentState, _config: dict) -> bool:
    """List files mentioned in the conversation (from tool calls)."""
    files: dict[str, str] = {}
    for m in state.messages:
        content = m.get("content", "")
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                inp = b.get("input", {})
                name = b.get("name", "")
                fp = inp.get("file_path") or inp.get("path") or inp.get("target_notebook") or ""
                if fp:
                    files[fp] = name
                pattern = inp.get("pattern") or inp.get("glob") or ""
                if pattern and name in ("Glob", "Grep"):
                    files[pattern] = name
    if not files:
        _info("No files referenced in conversation.")
        return True
    _info(f"Files referenced ({len(files)}):")
    for fp, tool in sorted(files.items()):
        print(f"  {_clr(tool, 'dim'):20s}  {fp}")
    return True


def _cmd_init(_args: str, _state: AgentState, _config: dict) -> bool:
    """Create a CLAUDE.md file in the current directory."""
    target = Path.cwd() / "CLAUDE.md"
    if target.exists():
        _warn(f"CLAUDE.md already exists at {target}")
        try:
            ans = input(_clr("  Overwrite? [y/N] ", "yellow")).strip().lower()
            if ans not in ("y", "yes"):
                _info("Cancelled.")
                return True
        except (KeyboardInterrupt, EOFError):
            print()
            return True

    template = """\
# CLAUDE.md

## Project Overview
<!-- Describe the project in a few sentences -->

## Tech Stack
<!-- List main technologies, frameworks, versions -->

## Key Commands
```bash
# Build
# Test
# Lint
# Run
```

## Code Conventions
<!-- Describe naming conventions, patterns, etc. -->

## Important Notes
<!-- Anything the agent should know about this project -->
"""
    try:
        target.write_text(template)
        _ok(f"Created {target}")
        _info("Edit this file to give the agent context about your project.")
    except Exception as e:
        _err(str(e))
    return True


def _cmd_doctor(_args: str, _state: AgentState, config: dict) -> bool:
    """Diagnose installation, environment, and API connectivity."""
    import subprocess
    from nano_claude_code import __version__

    print(_clr("\n  Doctor — Diagnostics", "bold"))

    print(f"\n  {_clr('Package', 'bold')}")
    print(f"    nano-claude-code v{__version__}")
    print(f"    Python {sys.version.split()[0]}")
    print(f"    Platform: {sys.platform}")

    print(f"\n  {_clr('Dependencies', 'bold')}")
    for mod_name in ["anthropic", "openai", "httpx", "rich"]:
        try:
            mod = __import__(mod_name)
            ver = getattr(mod, "__version__", "?")
            print(f"    {mod_name}: {_clr(ver, 'green')}")
        except ImportError:
            label = "(optional)" if mod_name == "rich" else "(MISSING!)"
            print(f"    {mod_name}: {_clr(label, 'red' if 'MISS' in label else 'yellow')}")

    print(f"\n  {_clr('API Configuration', 'bold')}")
    api_env = resolve_api_env(config.get("api_key"))
    provider = api_env.get("provider", "none")
    has_key = bool(api_env.get("api_key"))
    print(f"    Provider: {provider}")
    print(f"    API key:  {'set' if has_key else _clr('NOT SET', 'red')}")
    print(f"    Base URL: {api_env.get('base_url', '(default)')}")

    from nano_claude_code.config import _find_dotenv_files
    dotenv_files = _find_dotenv_files()
    if dotenv_files:
        print(f"    .env files: {', '.join(str(p) for p in dotenv_files)}")
    else:
        print(f"    .env files: {_clr('none found', 'yellow')}")

    print(f"\n  {_clr('Tools', 'bold')}")
    for tool in ["git", "rg", "gh"]:
        try:
            out = subprocess.run(
                [tool, "--version"], capture_output=True, text=True, timeout=5,
            )
            ver = out.stdout.strip().split("\n")[0][:60]
            print(f"    {tool}: {_clr(ver, 'green')}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print(f"    {tool}: {_clr('not found', 'yellow')}")

    if has_key:
        print(f"\n  {_clr('API Connectivity', 'bold')}")
        try:
            if provider == "openai_compat":
                from openai import OpenAI

                oai = OpenAI(api_key=api_env["api_key"], base_url=api_env["base_url"])
                resp = oai.chat.completions.create(
                    model=config["model"],
                    max_tokens=16,
                    messages=[{"role": "user", "content": "Reply with exactly: OK"}],
                )
                snippet = (resp.choices[0].message.content or "").strip()[:80]
                print(f"    {_clr('API connection OK', 'green')} (model: {config['model']})")
                if snippet:
                    print(f"    {_clr('Sample reply:', 'dim')} {snippet!r}")
            else:
                import anthropic as anth

                test_env = {k: v for k, v in api_env.items() if k != "provider"}
                client = anth.Anthropic(**test_env)
                client.messages.create(
                    model=config["model"],
                    max_tokens=10,
                    messages=[{"role": "user", "content": "Say OK"}],
                )
                print(f"    {_clr('API connection OK', 'green')} (model: {config['model']})")
        except Exception as e:
            print(f"    {_clr(f'API error: {e}', 'red')}")

    print()
    return True


def _cmd_btw(args: str, state: AgentState, config: dict) -> bool:
    """Side question — runs in a sub-agent without derailing main conversation."""
    question = args.strip()
    if not question:
        _err("Usage: /btw <your question>")
        return True

    _info(f"[btw] Asking side question...")
    import anthropic as anth
    api_env = resolve_api_env(config.get("api_key"))
    if not api_env.get("api_key"):
        _err(_("nano.msg.no_api_key"))
        return True
    api_env.pop("provider", None)
    client = anth.Anthropic(**api_env)
    model = config["model"]

    from nano_claude_code.prompts import build_system_prompt
    system = build_system_prompt(cwd=str(Path.cwd()), bare=True)
    tools = anthropic_tool_defs()

    sub_msgs: list[dict[str, Any]] = [{"role": "user", "content": question}]
    max_turns = 5

    print(_clr("\n╭─ /btw ───────────────────────────────", "dim"))
    for _turn in range(max_turns):
        try:
            resp = client.messages.create(
                model=model, max_tokens=config.get("max_tokens", 16384),
                system=system, tools=tools, messages=sub_msgs,
            )
        except Exception as e:
            _err(f"[btw] API error: {e}")
            break

        text_parts = []
        tool_uses = []
        for block in resp.content:
            if getattr(block, "type", "") == "text":
                text_parts.append(block.text)
            elif getattr(block, "type", "") == "tool_use":
                tool_uses.append(block)

        if text_parts:
            text = "\n".join(text_parts)
            print(text)

        if resp.stop_reason != "tool_use" or not tool_uses:
            break

        sub_msgs.append({"role": "assistant", "content": resp.content})
        tool_results = []
        for tu in tool_uses:
            from nano_claude_code.tools_impl import dispatch_tool
            raw_in = tu.input if isinstance(tu.input, dict) else json.loads(tu.input)
            print(_clr(f"  [{_tool_desc(tu.name, raw_in)}]", "dim"))
            result = dispatch_tool(Path.cwd(), tu.name, raw_in)
            tool_results.append({
                "type": "tool_result", "tool_use_id": tu.id,
                "content": result[:4000] if isinstance(result, str) else str(result)[:4000],
            })
        sub_msgs.append({"role": "user", "content": tool_results})

    print(_clr("╰───────────────────────────────────────", "dim"))
    print()
    return True


def _cmd_review(args: str, _state: AgentState, _config: dict) -> str:
    """Review a PR or uncommitted changes — returns prompt for the agent."""
    pr_ref = args.strip()
    if pr_ref:
        return f"Review the pull request {pr_ref}. Use `gh pr view {pr_ref}` and `gh pr diff {pr_ref}` to inspect it. Give a thorough code review with specific feedback."
    return "Review my uncommitted changes. Use `git diff` and `git diff --cached` to see the changes. Give a thorough code review with specific feedback on code quality, potential bugs, and suggestions."


def _cmd_copy(_args: str, state: AgentState, _config: dict) -> bool:
    """Copy the last assistant response to clipboard."""
    import subprocess
    last_text = ""
    for m in reversed(state.messages):
        if m.get("role") != "assistant":
            continue
        content = m.get("content", "")
        if isinstance(content, str):
            last_text = content
            break
        if isinstance(content, list):
            parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
            last_text = "\n".join(parts)
            break
    if not last_text:
        _info("No assistant response to copy.")
        return True

    try:
        if sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=last_text, text=True, check=True)
        elif sys.platform == "linux":
            for cmd in [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]:
                try:
                    subprocess.run(cmd, input=last_text, text=True, check=True)
                    break
                except FileNotFoundError:
                    continue
            else:
                _err("Install xclip or xsel for clipboard support on Linux.")
                return True
        else:
            _err(f"Clipboard not supported on {sys.platform}")
            return True
        _ok(f"Copied {len(last_text)} chars to clipboard.")
    except Exception as e:
        _err(f"Clipboard error: {e}")
    return True


def _cmd_rename(args: str, state: AgentState, config: dict) -> bool:
    """Set a display title for the current session."""
    new_title = args.strip()
    if not new_title:
        current = config.get("_session_title", "")
        if current:
            _info(f"Current title: {current}")
        else:
            _info("No title set. Usage: /rename <title>")
        return True
    config["_session_title"] = new_title
    _ok(f"Session title set: {new_title}")
    return True


def _cmd_skills(_args: str, _state: AgentState, _config: dict) -> bool:
    """List available skills from .claude/skills/ directories."""
    clear_skill_cache()
    skills = get_skills()
    if not skills:
        _info("No skills found.")
        _info("  Create skills in .claude/skills/<name>/SKILL.md")
        _info("  or in ~/.claude/skills/<name>/SKILL.md")
        return True
    _info(f"Available skills ({len(skills)}):\n")
    for name, s in sorted(skills.items()):
        desc = s.get("description", "")
        ctx = s.get("context", "inline")
        source = Path(s.get("source_dir", "")).name
        invocable = s.get("user_invocable", True)
        marker = "⚡" if ctx == "fork" else "📝"
        line = f"  {marker} /{name}"
        if desc:
            line += f"  — {desc}"
        if not invocable:
            line += _clr("  (model-only)", "dim")
        print(line)
    print()
    _info("  Skills are loaded from .claude/skills/*/SKILL.md directories.")
    _info("  Use /skill-name or the Skill tool to execute them.")
    return True


def _cmd_agents(_args: str, _state: AgentState, _config: dict) -> bool:
    """List Agent tool profiles (built-in + .claude/agents/*.md)."""
    clear_agent_cache()
    agents = get_agents()
    _info(f"Sub-agents ({len(agents)}):\n")

    for _k, ag in sorted(agents.items(), key=lambda x: x[1].agent_type.lower()):
        line = f"  • {ag.agent_type}  — {tools_summary(ag)}"
        if ag.source != "built-in":
            line += _clr(f"  [{ag.source}]", "dim")
        print(line)
        print(_clr(f"    {ag.when_to_use[:200]}{'…' if len(ag.when_to_use) > 200 else ''}", "dim"))
    print()
    _info("  Add markdown agents under .claude/agents/*.md or ~/.claude/agents/.")
    _info("  Use the Agent tool with subagent_type set to the profile name.")
    return True


def _cmd_bug(args: str, _state: AgentState, _config: dict) -> bool:
    """Open a bug report / feedback."""
    _info("Report bugs at: https://github.com/anthropics/claude-code/issues")
    if args.strip():
        _info(f"Your feedback: {args.strip()}")
        _info("(Noted — please also file on GitHub for tracking)")
    return True


def _cmd_exit(_args: str, _state: AgentState, _config: dict) -> bool:
    _ok("Goodbye!")
    sys.exit(0)


# ── Command registry ─────────────────────────────────────────────────────

_COMMANDS: dict[str, Any] = {
    # Session
    "help": _cmd_help,
    "clear": _cmd_clear, "new": _cmd_clear, "reset": _cmd_clear,
    "compact": _cmd_compact,
    "save": _cmd_save, "load": _cmd_load,
    "export": _cmd_export,
    "history": _cmd_history,
    # Model
    "model": _cmd_model,
    "compress": _cmd_compress,
    "thinking": _cmd_thinking,
    "verbose": _cmd_verbose,
    # Navigation
    "cwd": _cmd_cwd,
    "files": _cmd_files,
    "diff": _cmd_diff,
    "status": _cmd_status,
    "context": _cmd_context,
    "preprompt": _cmd_preprompt,
    "tools": _cmd_tools,
    "kopf": _cmd_kopf,
    "cost": _cmd_cost,
    "todos": _cmd_todos,
    # System
    "permissions": _cmd_permissions, "allowed-tools": _cmd_permissions,
    "config": _cmd_config, "settings": _cmd_config,
    "init": _cmd_init,
    "doctor": _cmd_doctor,
    # Agent
    "btw": _cmd_btw,
    "review": _cmd_review,
    # Skills & sub-agents
    "skills": _cmd_skills,
    "agents": _cmd_agents,
    # Session title
    "rename": _cmd_rename,
    # Misc
    "copy": _cmd_copy,
    "bug": _cmd_bug, "feedback": _cmd_bug,
    "exit": _cmd_exit, "quit": _cmd_exit,
}


def _handle_slash(line: str, state: AgentState, config: dict) -> bool | str:
    """Handle slash commands. Returns True if handled, False if not a command,
    or a string prompt to inject into the conversation."""
    if line.strip().lower() in ("exit", "quit", ":q"):   # auch ohne Schrägstrich beenden
        return _cmd_exit("", state, config)
    if not line.startswith("/"):
        return False
    parts = line[1:].split(None, 1)
    if not parts:
        return False
    cmd = parts[0].lower()
    args = parts[1] if len(parts) > 1 else ""
    handler = _COMMANDS.get(cmd)
    if handler:
        return handler(args, state, config)

    # Check if it matches a user-invocable skill name
    skills = get_skills()
    skill = skills.get(cmd)
    if skill and skill.get("user_invocable", True):
        from nano_claude_code.skills import expand_skill_prompt
        prompt = expand_skill_prompt(skill, args)
        _info(f"[skill: /{cmd}]")
        return prompt

    # Eingefügter Text/Pfad (/home/x, lange Hashes, mehrzeilig) ist kein Befehl: ganz normal ans Modell
    if "\n" in line.strip() or not re.fullmatch(r"[a-z][\w:.-]{0,31}", cmd):
        return False
    _err(f"Unknown command: /{cmd}. Type /help for commands or /skills to list skills.")
    return True


# ── Slash command metadata (for dropdown display) ────────────────────────

_CMD_META: dict[str, tuple[str, str]] = {
    "help":        ("Misc",       "Show all available commands"),
    "clear":       ("Session",    "Clear conversation history"),
    "new":         ("Session",    "Start a new conversation"),
    "reset":       ("Session",    "Reset conversation (alias for /clear)"),
    "compact":     ("Session",    "Keep last N messages (default 4)"),
    "save":        ("Session",    "Save session to file"),
    "load":        ("Session",    "Load a saved session"),
    "export":      ("Session",    "Export conversation as markdown"),
    "history":     ("Session",    "Print conversation message summary"),
    "model":       ("Model",      "Choose model (same menu as clau)"),
    "compress":    ("Session",    "Who compresses: harness / claw / both"),
    "thinking":    ("Model",      "Toggle extended thinking mode"),
    "verbose":     ("Model",      "Toggle verbose output"),
    "cwd":         ("Navigate",   "Show or change working directory"),
    "files":       ("Navigate",   "List files mentioned in conversation"),
    "diff":        ("Navigate",   "Show uncommitted git changes"),
    "status":      ("System",     "Version, model, provider info"),
    "context":     ("Navigate",   "Show token usage estimate"),
    "cost":        ("Navigate",   "Show API cost for this session"),
    "tools":       ("Navigate",   "List active tools and MCP servers"),
    "kopf":        ("Navigate",   "Kopf ein-/ausblenden (Strg+O)"),
    "preprompt":   ("Navigate",   "Show what is sent before your message (parts, sizes)"),
    "todos":       ("Navigate",   "Show current task list"),
    "permissions": ("System",     "Get/set permission mode"),
    "allowed-tools": ("System",   "Alias for /permissions"),
    "config":      ("System",     "Show or set config values"),
    "settings":    ("System",     "Alias for /config"),
    "init":        ("System",     "Create CLAUDE.md template"),
    "doctor":      ("System",     "Diagnose installation and API"),
    "btw":         ("Agent",      "Side question via sub-agent"),
    "review":      ("Agent",      "Review PR or uncommitted changes"),
    "skills":      ("Agent",      "List available skills"),
    "agents":      ("Agent",      "List sub-agent profiles"),
    "rename":      ("Session",    "Set display title for current session"),
    "copy":        ("Misc",       "Copy last response to clipboard"),
    "bug":         ("Misc",       "Report a bug / feedback"),
    "feedback":    ("Misc",       "Alias for /bug"),
    "exit":        ("Misc",       "Exit nano-claude-code"),
    "quit":        ("Misc",       "Exit nano-claude-code"),
}

_ARG_COMPLETIONS: dict[str, list[str]] = {
    "/model": MODELS,
    "/preprompt": ["system", "basis", "git", "memory", "agents", "skills", "extra", "tools", "tool ", "msgs", "msg "],
    "/permissions": list(PERMISSION_MODES),
    "/allowed-tools": list(PERMISSION_MODES),
    "/config": ["model=", "permission_mode=", "verbose=", "thinking=", "thinking_budget=", "max_tokens="],
    "/settings": ["model=", "permission_mode=", "verbose=", "thinking=", "thinking_budget=", "max_tokens="],
}


# ── prompt_toolkit-based input with dropdown ──────────────────────────────

def _build_prompt_session():
    """Build a prompt_toolkit PromptSession with slash command dropdown."""
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.formatted_text import HTML
    from prompt_toolkit.styles import Style

    ensure_dirs()

    style = Style.from_dict({
        "completion-menu":              "bg:#1a1a2e #e0e0e0",
        "completion-menu.completion":   "bg:#1a1a2e #c0c0c0",
        "completion-menu.completion.current": "bg:#16213e #00d4ff bold",
        "completion-menu.meta":         "bg:#1a1a2e #888888",
        "completion-menu.meta.current": "bg:#16213e #00aacc",
        "scrollbar.background":         "bg:#333333",
        "scrollbar.button":             "bg:#555555",
        "prompt":                       "#888888",
        "prompt.cwd":                   "#666666",
        "prompt.arrow":                 "#00d4ff bold",
    })

    class SlashCompleter(Completer):
        def get_completions(self, document, complete_event):
            text = document.text_before_cursor.lstrip()

            if " " in text and text.startswith("/"):
                cmd = text.split()[0]
                partial = text.split(None, 1)[1] if len(text.split(None, 1)) > 1 else ""
                candidates = _ARG_COMPLETIONS.get(cmd, [])
                for c in candidates:
                    if c.startswith(partial):
                        yield Completion(c, start_position=-len(partial))
                return

            if not text.startswith("/"):
                return

            prefix = text
            seen = set()
            for cmd_name, (category, description) in _CMD_META.items():
                full = f"/{cmd_name}"
                if full in seen:
                    continue
                if full.startswith(prefix):
                    seen.add(full)
                    yield Completion(
                        full,
                        start_position=-len(prefix),
                        display=HTML(f"<b>{full}</b>"),
                        display_meta=HTML(f"<style fg='#888888'>{category}</style>  {description}"),
                    )

    session = PromptSession(
        completer=SlashCompleter(),
        history=FileHistory(str(HISTORY_FILE)),
        style=style,
        complete_while_typing=True,
        complete_in_thread=True,
    )
    return session


def _setup_readline() -> None:
    """Fallback readline setup for when prompt_toolkit is unavailable."""
    ensure_dirs()
    try:
        readline.read_history_file(str(HISTORY_FILE))
    except FileNotFoundError:
        pass
    readline.set_history_length(1000)
    atexit.register(readline.write_history_file, str(HISTORY_FILE))

    all_cmds = sorted({f"/{c}" for c in _COMMANDS})

    def completer(text: str, idx: int) -> str | None:
        buf = readline.get_line_buffer().lstrip()
        if " " in buf:
            cmd = buf.split()[0]
            arg_prefix = buf.split(None, 1)[1] if len(buf.split(None, 1)) > 1 else ""
            candidates = _ARG_COMPLETIONS.get(cmd, [])
            matches = [a for a in candidates if a.startswith(arg_prefix)]
        else:
            matches = [c for c in all_cmds if c.startswith(text)]
        return matches[idx] if idx < len(matches) else None

    readline.set_completer(completer)
    readline.set_completer_delims(" \t")
    if "libedit" in (readline.__doc__ or ""):
        readline.parse_and_bind("bind ^I rl_complete")
    else:
        readline.parse_and_bind("tab: complete")


# ── Interactive REPL ──────────────────────────────────────────────────────

def run_repl(config: dict, resume_state: dict | None = None) -> int:
    from nano_claude_code.screen import SCREEN
    try:
        return _run_repl(config, resume_state)
    finally:
        SCREEN.watch_stop()
        SCREEN.stop()


def _slash_complete(text: str):
    """Vorschläge für das Eingabefeld: (neuer Text, Beschreibung)."""
    t = text.lstrip()
    if " " in t:
        cmd, _, partial = t.partition(" ")
        return [(f"{cmd} {c}", "") for c in _ARG_COMPLETIONS.get(cmd, []) if c.startswith(partial)]
    return [(f"/{n}", f"{cat} · {desc}") for n, (cat, desc) in _CMD_META.items() if f"/{n}".startswith(t)]


def _load_history() -> list[str]:
    out: list[str] = []
    try:
        cur: list[str] = []
        for ln in HISTORY_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith("+"):
                cur.append(ln[1:])
            elif cur:
                out.append("\n".join(cur)); cur = []
        if cur:
            out.append("\n".join(cur))
    except OSError:
        pass
    return out[-500:]


def _save_history(text: str) -> None:
    try:
        ensure_dirs()
        with open(HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n# {time.strftime('%Y-%m-%d %H:%M:%S')}\n" + "".join(f"+{l}\n" for l in text.split("\n")))
    except OSError:
        pass


def _run_repl(config: dict, resume_state: dict | None = None) -> int:
    import anthropic as anth

    api_env = resolve_api_env(config.get("api_key"))
    if not api_env.get("api_key"):
        _err(_("nano.msg.no_api_key_create"))
        _err("")
        _err("  # OpenAI-compatible (Azure AI / Kimi / MiniMax, etc.)")
        _err("  OPENAI_COMPAT_BASE_URL=https://....../openai/v1/")
        _err("  OPENAI_COMPAT_API_KEY=...")
        _err("  OPENAI_COMPAT_MODEL=Kimi-K2.5")
        _err("")
        _err("  # Direct Anthropic")
        _err('  ANTHROPIC_API_KEY=sk-ant-xxx')
        _err("")
        _err("  # OR OpenRouter")
        _err('  OPENROUTER_API_KEY=sk-or-xxx')
        _err("")
        _err("Or export the variable in your shell.")
        return 1

    provider = api_env.get("provider", "anthropic")
    openai_client = None
    if provider == "openai_compat":
        from openai import OpenAI

        openai_client = OpenAI(
            api_key=api_env["api_key"],
            base_url=api_env["base_url"],
        )
    else:
        api_env.pop("provider", None)
        client = anth.Anthropic(**api_env)

    if resume_state:
        state = AgentState(
            messages=resume_state.get("messages", []),
            total_input_tokens=resume_state.get("total_input_tokens", 0),
            total_output_tokens=resume_state.get("total_output_tokens", 0),
            turn_count=resume_state.get("turn_count", 0),
        )
    else:
        state = AgentState()
    state.messages = shrink_old_tool_results(state.messages)
    tools = anthropic_tool_defs()

    # Try prompt_toolkit for rich dropdown, fallback to readline
    pt_session = None
    try:
        pt_session = _build_prompt_session()
    except Exception:
        _setup_readline()

    model = config["model"]
    perm_mode = config.get("permission_mode", "auto")

    # Load session title from resume data or CLI --name
    session_title = config.get("_session_title", "")
    if not session_title and resume_state:
        session_title = resume_state.get("title", "")
        if session_title:
            config["_session_title"] = session_title

    # Count available skills
    try:
        skill_count = len(get_skills())
    except Exception:
        skill_count = 0

    provider_label = {
        "anthropic": _clr("Anthropic", "green"),
        "openrouter": _clr("OpenRouter", "magenta"),
        "openai_compat": _clr("OpenAI-compat", "cyan"),
        "proxy": _clr(api_env.get("base_url", "proxy"), "yellow"),
    }.get(provider, _clr(provider, "yellow"))

    from nano_claude_code import ui

    from nano_claude_code.session import META as _META
    _META["compactions"] = int((resume_state or {}).get("compactions", 0) or 0)
    _META["starts"] = int((resume_state or {}).get("starts", 0) or 0) + 1
    _resumed = (_("nano.banner.resumed_info", len(state.messages), state.turn_count, _META["compactions"], _META["starts"])
                if (resume_state and state.messages) else "")
    from nano_claude_code.screen import SCREEN
    from nano_claude_code import agent as _agent_mod

    def _api_label() -> str:
        lab = os.environ.get("NANO_API_LABEL", "").strip()
        if lab:
            return lab
        base = str(api_env.get("base_url", "") or "")
        host = re.sub(r"^https?://", "", base).rstrip("/")
        return {"anthropic": "Anthropic API", "openrouter": "OpenRouter"}.get(provider, host or provider)

    def _model_label(m: str) -> str:
        # clau meldet das echte Backend-Modell (z.B. "owl:121"); der API-Name ist hier nur ein Platzhalter (claude-sonnet-4-6)
        return os.environ.get("NANO_MODEL_LABEL", "").strip() or m

    def _effort_label() -> str:
        # clau kennt die tatsächliche Denktiefe (Proxy-Einstellung OWL_REASONING_EFFORT, sonst Voreinstellung des Modells);
        # nanos eigener /thinking-Schalter wirkt über den Proxy nicht und wäre eine falsche Anzeige
        lab = os.environ.get("NANO_EFFORT_LABEL", "").strip()
        if lab:
            return lab
        if config.get("thinking"):
            return f"thinking {int(config.get('thinking_budget', 10_000)) // 1000}k"
        return "off"

    def _ctx_used() -> int:
        return state.last_input_tokens or (_agent_mod._estimate_message_tokens(state.messages) if state.messages else 0)

    try:
        _tool_names = [t.get("name", "") for t in tools]
    except Exception:
        _tool_names = []
    try:
        _skill_names = sorted(get_skills().keys())
    except Exception:
        _skill_names = []
    def _preprompt_info() -> str:
        # Fester Anteil vor jeder Frage: System-Prompt (inkl. CLAUDE.md, Skills …) + Tool-Schemas, grob 1 Token ~ 4 Zeichen
        try:
            from nano_claude_code.prompts import prompt_sections
            from nano_claude_code.screen import _fmt_k
            sy = sum(len(t) for _k, _n, t in prompt_sections(str(Path.cwd()), bare=config.get("bare", False))) // 4
            tl = sum(len(json.dumps(t, ensure_ascii=False)) for t in anthropic_tool_defs()) // 4
            win = max(1, int(os.environ.get("NANO_CONTEXT_WINDOW") or 200_000))
            return f"~{_fmt_k(sy + tl)} tok ({(sy + tl) * 100 // win}%) · system {_fmt_k(sy)} · tools {_fmt_k(tl)}"
        except Exception:
            return ""

    _screen_on = SCREEN.start(
        {"preprompt": _preprompt_info(), "model": _model_label(model), "api": _api_label(), "effort": _effort_label(), "mode": perm_mode,
         "folder": ui._home_short(Path.cwd()), "tools": _tool_names, "skills": _skill_names,
         "session": session_title, "resumed": _resumed},
        ctx_used=_ctx_used, ctx_max=_agent_mod.CONTEXT_WINDOW_TOKENS)
    if _screen_on:
        _agent_mod.STATUS_HOOK = SCREEN.set_state
        _agent_mod.USAGE_HOOK = SCREEN.call_done
        _agent_mod.CACHE_HOOK = SCREEN.set_cache
        _agent_mod.PROGRESS_HOOK = SCREEN.set_progress
        SCREEN.start_ticker()
        print(ui.c("  /help for commands · Tab completes · PgUp scrolls back · Ctrl+O header · Esc interrupts · Ctrl+C twice exits", ui.GREY))
        hist = _load_history()
    else:
        ui.print_banner(model, provider, len(tools), skill_count=skill_count,
                        session_title=session_title, resumed=_resumed)
    if resume_state and state.messages:
        try:
            _show_recent_history(state, resume_state.get("messages"))      # ungekürzt, wie gespeichert
        except Exception as _e:
            print(ui.c(f"  (letzter Verlauf nicht darstellbar: {type(_e).__name__}: {_e})", ui.GREY))
    ui.STATUS.update(model=model, mode=perm_mode, ctx="")

    # Befehle während der Arbeit: sofort ausführen statt einzureihen. Was den Gesprächsverlauf oder das laufende
    # Geschehen anfasst (exit, /clear, /compact, …), beendet den Zug und läuft danach als Erstes.
    _DEFER = {"exit", "quit", "clear", "new", "reset", "compact", "load", "btw", "review", "init", "bug", "feedback"}

    def _live_command(line: str):
        cmd = line[1:].split(None, 1)[0].lower() if len(line) > 1 else ""
        if cmd in _DEFER:
            return "defer"
        res = _handle_slash(line, state, config)
        return res if isinstance(res, str) else "done"

    if _screen_on:
        SCREEN.live_cmd = _live_command

    last_ctrl_c = 0.0
    start_prompt = os.environ.pop("NANO_START_PROMPT", "").strip()     # Startauftrag von clau, einmalig
    while True:
        try:
            cwd_short = Path.cwd().name
            if _screen_on:
                SCREEN.update_info(model=_model_label(config.get("model", model)), mode=config.get("permission_mode", perm_mode),
                                   effort=_effort_label(), session=config.get("_session_title", ""))
                SCREEN.ctx_max = _agent_mod.CONTEXT_WINDOW_TOKENS      # nach /model oder gelerntem Backend-Fenster
                SCREEN.set_state("idle")
                if start_prompt:
                    user_input, start_prompt = start_prompt, ""
                else:
                    user_input = SCREEN.read_line(hist, _slash_complete).strip()
                if user_input:
                    hist.append(user_input)
                    _save_history(user_input)
                    print("\n" + ui.c("❯ ", ui.BOLD, ui.ACCENT) + ui.c(user_input, ui.GREY))
            elif start_prompt:
                user_input, start_prompt = start_prompt, ""
                print(ui.prompt_plain() + user_input)
            elif pt_session:
                from prompt_toolkit.formatted_text import HTML
                from prompt_toolkit.formatted_text import ANSI
                ui.STATUS.update(model=config.get("model", model), mode=config.get("permission_mode", perm_mode))
                user_input = pt_session.prompt(
                    ANSI(ui.prompt_plain()),
                    bottom_toolbar=lambda: ANSI(ui.c(ui.status_text(), ui.GREY)),
                ).strip()
            else:
                user_input = input(ui.prompt_plain()).strip()
            last_ctrl_c = 0.0
        except EOFError:
            print(_clr("\nGoodbye!", "green"))
            return 0
        except KeyboardInterrupt:
            now = time.time()
            if now - last_ctrl_c < 1.0:
                print(_clr("\nGoodbye!", "green"))
                return 0
            last_ctrl_c = now
            print(_clr("\n  (press Ctrl+C again to exit, or type /quit)", "dim"))
            continue

        if not user_input:
            continue
        slash_result = _handle_slash(user_input, state, config)
        if slash_result is True:
            continue
        if isinstance(slash_result, str):
            user_input = slash_result

        model = config.get("model", model)
        verbose = config.get("verbose", False)
        thinking = config.get("thinking", False)
        perm_mode = config.get("permission_mode", "auto")
        thinking_budget = config.get("thinking_budget", 10_000)

        system_prompt = build_system_prompt(cwd=str(Path.cwd()), bare=config.get("bare", False))

        print()
        textout = ui.TextOut()
        spinner = ui.Spinner()
        turn_t0 = time.monotonic()

        thinking_started = False
        msg_count_before = len(state.messages)
        interrupted = False
        try:
            if openai_client is not None:
                from nano_claude_code.openai_compat import run_streaming_openai

                event_iter = run_streaming_openai(
                    user_input, state,
                    client=openai_client, model=model, system_prompt=system_prompt,
                    tools=tools, cwd=Path.cwd(),
                    thinking=thinking, thinking_budget=thinking_budget,
                    permission_mode=perm_mode,
                )
            else:
                event_iter = run_streaming(
                    user_input, state,
                    client=client, model=model, system_prompt=system_prompt,
                    tools=tools, cwd=Path.cwd(),
                    thinking=thinking, thinking_budget=thinking_budget,
                    permission_mode=perm_mode,
                )
            def _lab(ev):
                if isinstance(ev, ToolStart):
                    return f"Running {ev.name}"
                if isinstance(ev, ToolEnd):
                    return "Thinking"
                return None
            spinner.label = "Thinking"
            try:
                from nano_claude_code import verben as _vb0
                _vb0.neuer_zug()
            except Exception:
                pass
            _cur_inputs: dict = {}
            _cur_name = ""
            if _screen_on:
                SCREEN.set_state("prefill")
                SCREEN.watch_start()
            for event in ui.with_spinner(event_iter, spinner, _lab):
                if isinstance(event, CompactionNotice):
                    if _screen_on:
                        SCREEN.ctx_max = _agent_mod.CONTEXT_WINDOW_TOKENS
                        SCREEN.set_state("prefill")      # Komprimieren fertig: ab jetzt wartet nano auf das Modell
                    print(_clr(
                        f"\n  ✔ Verlauf komprimiert: {event.old_count} → {event.new_count} Nachrichten",
                        "green",
                    ))
                elif isinstance(event, TextChunk):
                    if _screen_on:
                        SCREEN.set_state("streaming"); SCREEN.add_out(len(event.text))
                    textout.write(event.text)
                elif isinstance(event, ThinkingChunk):
                    if _screen_on:
                        SCREEN.set_state("reasoning"); SCREEN.add_out(len(event.text), think=True)
                    if verbose:
                        if not thinking_started:
                            print(_clr("\n  [thinking]", "dim"))
                            thinking_started = True
                        print(_clr(event.text, "dim"), end="", flush=True)
                elif isinstance(event, ToolStart):
                    textout.end_block()
                    _cur_inputs = event.inputs if isinstance(event.inputs, dict) else {}
                    _cur_name = event.name
                    if _screen_on:
                        SCREEN.set_state(f"tool:{event.name}")
                    desc = _tool_desc(event.name, event.inputs)
                    print(ui.tool_line(desc), flush=True)
                    if verbose:
                        preview = json.dumps(event.inputs, ensure_ascii=False)[:200]
                        print(_clr(f"    inputs: {preview}", "dim"))
                elif isinstance(event, PermissionRequest):
                    spinner.stop()
                    textout.end_block()
                    event.granted = ui.ask_permission(event.description, config)
                    if _screen_on:
                        SCREEN.set_state(f"tool:{_cur_name}" if event.granted else "prefill")
                    perm_mode = config.get("permission_mode", perm_mode)
                elif isinstance(event, ToolEnd):
                    print(ui.tool_result(event.name, _cur_inputs, event.result, event.permitted), flush=True)
                    if _screen_on:
                        SCREEN.set_state("prefill")
                    if verbose and event.permitted and isinstance(event.result, str) and not event.result.startswith("Error:"):
                        preview = event.result[:500].replace("\n", "\n    ")
                        print(_clr(f"    {preview}", "dim"))
                elif isinstance(event, TurnDone):
                    ui.STATUS["ctx"] = f"ctx {event.input_tokens/1000:.1f}k"
                    if verbose:
                        cost = calc_cost(model, event.input_tokens, event.output_tokens)
                        cache_info = ""
                        if event.cache_read_tokens > 0 or event.cache_creation_tokens > 0:
                            cache_info = (
                                f" | cache: {event.cache_read_tokens} read"
                                f" / {event.cache_creation_tokens} created"
                            )
                        print(_clr(
                            f"\n  [tokens: +{event.input_tokens} in / +{event.output_tokens} out"
                            f"{cache_info} | ~${cost:.4f}]",
                            "dim",
                        ))
        except KeyboardInterrupt:
            interrupted = True
            print(_clr("\n  (interrupted — current turn cancelled)", "yellow"))
            if len(state.messages) > msg_count_before:
                state.messages = state.messages[:msg_count_before]

        spinner.stop()
        if _screen_on:
            SCREEN.watch_stop()
            SCREEN.set_state("idle")
        textout.end_block()
        try:
            from nano_claude_code import verben as _vb
            _sec = int(time.monotonic() - turn_t0)
            _dauer = f"{_sec // 60}m {_sec % 60:02d}s" if _sec >= 60 else f"{_sec}s"
            print(ui.c(f"  ✻ {_vb.fertig_wort()} · {_dauer}", ui.GREY))
        except Exception:
            print(ui.c(f"  ({int(time.monotonic() - turn_t0)}s)", ui.GREY))

        # Auto-generate session title on first real interaction
        if not config.get("_session_title") and state.messages:
            from nano_claude_code.session import generate_session_title
            title = generate_session_title(state.messages)
            if title and title != "(untitled session)":
                config["_session_title"] = title

        auto_save_session(
            state.messages,
            turn_count=state.turn_count,
            total_input_tokens=state.total_input_tokens,
            total_output_tokens=state.total_output_tokens,
            model=model,
            title=config.get("_session_title"),
        )
        if _SNAPSHOT_NAME:
            try:
                save_session(
                    state.messages, filename=_SNAPSHOT_NAME, turn_count=state.turn_count,
                    total_input_tokens=state.total_input_tokens, total_output_tokens=state.total_output_tokens,
                    model=model, title=config.get("_session_title"),
                )
            except Exception:
                pass


# ── Print mode (non-interactive text) ─────────────────────────────────────

def _run_print_text(prompt: str, config: dict, max_turns: int = 50) -> int:
    import anthropic as anth

    api_env = resolve_api_env(config.get("api_key"))
    if not api_env.get("api_key"):
        _err(_("nano.msg.no_api_key_export"))
        return 1

    provider = api_env.get("provider", "anthropic")
    openai_client = None
    if provider == "openai_compat":
        from openai import OpenAI

        openai_client = OpenAI(api_key=api_env["api_key"], base_url=api_env["base_url"])
    else:
        api_env.pop("provider", None)
        client = anth.Anthropic(**api_env)
    state = AgentState()
    tools = anthropic_tool_defs()
    model = config["model"]

    system_prompt = build_system_prompt(cwd=str(Path.cwd()), bare=config.get("bare", False))

    if openai_client is not None:
        from nano_claude_code.openai_compat import run_streaming_openai

        event_iter = run_streaming_openai(
            prompt, state,
            client=openai_client, model=model, system_prompt=system_prompt,
            tools=tools, cwd=Path.cwd(),
            thinking=config.get("thinking", False),
            thinking_budget=config.get("thinking_budget", 10_000),
            permission_mode="accept-all",
        )
    else:
        event_iter = run_streaming(
            prompt, state,
            client=client, model=model, system_prompt=system_prompt,
            tools=tools, cwd=Path.cwd(),
            thinking=config.get("thinking", False),
            thinking_budget=config.get("thinking_budget", 10_000),
            permission_mode="accept-all",
        )
    for event in event_iter:
        if isinstance(event, TextChunk):
            print(event.text, end="", flush=True)
        elif isinstance(event, ToolStart):
            desc = _tool_desc(event.name, event.inputs)
            print(f"\n[{desc}]", file=sys.stderr)
        elif isinstance(event, ToolEnd):
            if event.result.startswith("Error:"):
                print(f"[{event.name} error: {event.result[:120]}]", file=sys.stderr)
        elif isinstance(event, TurnDone):
            if config.get("verbose"):
                print(f"\n[tokens: +{event.input_tokens} in / +{event.output_tokens} out]",
                      file=sys.stderr)

    print()
    return 0


# ── Argument parser ───────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="nano-claude-code",
        description="Nano Claude Code — Python coding agent (ported from nano-claude-code)",
        add_help=True,
    )
    p.add_argument("prompt", nargs="*", help="Initial prompt (positional, for scripting)")
    p.add_argument("-p", "--print", dest="print_prompt", default=None,
                   help="Non-interactive prompt (same flag as Claude Code)")
    p.add_argument("--model", default=None, help="Anthropic model id")
    p.add_argument("--max-turns", type=int, default=50)
    p.add_argument("--output-format", default="text", choices=["text", "json", "stream-json"],
                   help="Output format: text (interactive), json, or stream-json (harness)")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--thinking", action="store_true", help="Enable extended thinking")
    p.add_argument("--thinking-budget", type=int, default=10_000,
                   help="Token budget for extended thinking")
    p.add_argument("--dangerously-skip-permissions", action="store_true",
                   help="Bypass all permission checks")
    p.add_argument("--no-session-persistence", action="store_true",
                   help="Disable session persistence (no-op)")
    p.add_argument("--bare", action="store_true",
                   help="Lean system prompt (closer to Claude Code --bare)")
    p.add_argument("--accept-all", action="store_true",
                   help="Never ask permission (accept all operations)")
    p.add_argument("--streaming", action="store_true",
                   help="Use streaming API for print mode")
    p.add_argument("--permission-mode", default=None, choices=PERMISSION_MODES,
                   help="Permission mode: auto, accept-all, manual")
    p.add_argument("--resume", nargs="?", const="latest", default=None,
                   help="Resume a previous session. Use --resume for latest, or --resume <filename>")
    p.add_argument("--session-file", default=None,
                   help="Persist harness/json conversation to this filename under the sessions directory")
    p.add_argument("-n", "--name", default=None,
                   help="Set a display name/title for this session (shown in /load)")
    p.add_argument("--version", action="store_true", help="Print version and exit")
    p.add_argument("--mascot", default=None, help=argparse.SUPPRESS)  # entfernt, bleibt als No-op für alte Aufrufe
    return p


# ── Main entry ────────────────────────────────────────────────────────────

_SNAPSHOT_NAME: str | None = None   # Sitzungs-Stand unter der Claude-Code-ID (komprimiert, inkl. der Arbeit in nano)


def _load_resume_session(resume_arg: str) -> dict | None:
    """Load a session for --resume. 'latest' loads the most recent session.

    Also supports searching by title if the arg is not a filename.
    """
    if resume_arg == "latest":
        return load_latest_session()
    from nano_claude_code.cc_import import load_cc_session, find_cc_session, _UUID
    global _SNAPSHOT_NAME
    if _UUID.match(resume_arg):
        _SNAPSHOT_NAME = f"cc-{resume_arg}.json"
        snap = SESSIONS_DIR / _SNAPSHOT_NAME
        src = find_cc_session(resume_arg)
        # nano-Stand bevorzugen: er ist komprimiert und enthält die Arbeit seit dem Import. Nur wenn das
        # Claude-Code-Protokoll danach noch geändert wurde (andere Harness), gilt wieder das Protokoll.
        if snap.exists() and not (src is not None and src.stat().st_mtime > snap.stat().st_mtime + 1):
            try:
                return load_session(str(snap))
            except Exception:
                pass
    # Fortsetzen über den Dateinamen (clau übergibt nano-Sitzungen als "cc-<id>.json" oder "<name>.json"):
    # trotzdem unter diesem Namen weitersichern, sonst landet der Stand nur in autosave_latest.json,
    # und die nächste parallel laufende Sitzung überschreibt ihn.
    _bn = Path(resume_arg).name
    if _bn.endswith(".json") and _bn not in ("autosave_latest.json", "_latest.json") and "/" not in resume_arg:
        _SNAPSHOT_NAME = _bn
    cc = load_cc_session(resume_arg)
    if cc is not None:
        return cc
    # Try exact filename first
    try:
        return load_session(resume_arg)
    except FileNotFoundError:
        pass
    # Try title search
    results = search_sessions(resume_arg)
    if results:
        try:
            return load_session(results[0]["filename"])
        except (FileNotFoundError, KeyError):
            pass
    return None


def main(argv: list[str] | None = None) -> int:
    global _SNAPSHOT_NAME
    args = build_parser().parse_args(argv)
    # Neue Sitzung von clau mit fester ID: unter cc-<id>.json sichern, damit sie nicht von der nächsten
    # Sitzung in autosave_latest.json überschrieben wird (beim Fortsetzen setzt _load_resume_session den Namen).
    _sid_env = os.environ.get("NANO_SESSION_ID", "").strip()
    if _sid_env and not args.resume and re.fullmatch(r"[0-9a-fA-F-]{36}", _sid_env):
        _SNAPSHOT_NAME = f"cc-{_sid_env}.json"

    if args.version:
        from nano_claude_code import __version__
        print(f"nano-claude-code v{__version__}")
        return 0

    config = load_config()

    if args.model:
        config["model"] = args.model
    if args.verbose:
        config["verbose"] = True
    if args.thinking:
        config["thinking"] = True
    config["thinking_budget"] = args.thinking_budget
    if args.bare:
        config["bare"] = True
    if args.accept_all or args.dangerously_skip_permissions:
        config["permission_mode"] = "accept-all"
    if args.permission_mode:
        config["permission_mode"] = args.permission_mode
    if args.name:
        config["_session_title"] = args.name.strip()

    prompt = args.print_prompt
    if not prompt and args.prompt:
        prompt = " ".join(args.prompt)

    if prompt:
        initial_messages = None
        if args.resume and args.output_format in ("stream-json", "json"):
            resume_state = _load_resume_session(args.resume)
            if resume_state is None:
                _err("No session found to resume.")
                return 1
            initial_messages = list(resume_state.get("messages", []))
            initial_messages.append({"role": "user", "content": prompt})
        elif args.resume:
            _err("--resume with -p/--print only supports --output-format json or stream-json.")
            return 1

        uprompt = prompt if initial_messages is None else ""
        if args.output_format == "stream-json":
            return run_agent_loop(
                cwd=Path(os.getcwd()), user_prompt=uprompt, model=args.model,
                max_turns=args.max_turns, bare=args.bare, verbose=args.verbose,
                streaming=args.streaming, thinking=args.thinking,
                thinking_budget=args.thinking_budget,
                initial_messages=initial_messages,
                session_file=args.session_file,
            )
        elif args.output_format == "json":
            return run_agent_loop(
                cwd=Path(os.getcwd()), user_prompt=uprompt, model=args.model,
                max_turns=args.max_turns, bare=args.bare, verbose=args.verbose,
                streaming=args.streaming, thinking=args.thinking,
                thinking_budget=args.thinking_budget,
                initial_messages=initial_messages,
                session_file=args.session_file,
            )
        else:
            return _run_print_text(prompt, config, max_turns=args.max_turns)

    resume_state = None
    if args.resume:
        resume_state = _load_resume_session(args.resume)
        if resume_state is None:
            _err("No session found to resume.")
            return 1

    return run_repl(config, resume_state=resume_state)


if __name__ == "__main__":
    raise SystemExit(main())
