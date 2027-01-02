#!/usr/bin/env bash
set -euo pipefail

CONFIG_FILE=".clau.conf"
INSTALL_DIR="${HOME}/.local/bin"
INSTALL_NAME="clau"
SUDO_FILE="/etc/sudoers.d/clau-$(whoami)"

sudo_is_enabled() {
  [[ -f "$SUDO_FILE" ]]
}

toggle_sudo() {
  if _is_windows; then echo "sudo gibt es unter Windows nicht."; return 0; fi
  local user; user="$(whoami)"
  if sudo_is_enabled; then
    sudo rm -f "$SUDO_FILE"
    echo "sudo: AUS — ${SUDO_FILE} entfernt"
  else
    printf '%s ALL=(ALL) NOPASSWD: ALL\n' "$user" | sudo tee "$SUDO_FILE" > /dev/null
    sudo chmod 440 "$SUDO_FILE"
    if sudo visudo -cf "$SUDO_FILE" &>/dev/null; then
      echo "sudo: AN — ${user} hat jetzt NOPASSWD sudo"
    else
      sudo rm -f "$SUDO_FILE" 2>/dev/null || true
      echo "Fehler: sudoers ungültig, rückgängig gemacht" >&2
    fi
  fi
}

# owlAPI-Proxy: claude CLI spricht Anthropic-Format, Proxy übersetzt → QuiteQue
# QuiteQue-Adresse steht in ~/.config/clau/clau.conf (OWL_BASE_URL) — User "ccclau" für vLLM/Claude-Backends
CLAU_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
# claude finden, auch ohne Login-Shell: --spawn startet über SSH/tmux mit nacktem
# PATH, dort fehlen ~/.local/bin und installationspezifische Orte wie /opt/owlclaude/bin.
# CLAU_CLAUDE_BIN (Pfad zum claude) geht vor; sonst bekannte Orte an den PATH hängen.
if [[ -n "${CLAU_CLAUDE_BIN:-}" && -x "${CLAU_CLAUDE_BIN}" ]]; then
  PATH="$(dirname "$CLAU_CLAUDE_BIN"):$PATH"
elif ! command -v claude >/dev/null 2>&1; then
  for _d in "$HOME/.local/bin" /opt/owlclaude/bin "$HOME/.npm-global/bin"; do
    [[ -x "$_d/claude" ]] && { PATH="$_d:$PATH"; break; }
  done
  unset _d
fi
export PATH
# Windows (Git Bash): Python suchen und als "python3" bereitstellen, Pfad-Eigenheiten. Unter Linux wirkungslos.
# shellcheck source=plattform.sh
source "$CLAU_DIR/plattform.sh"
if _is_windows; then _clau_windows_setup || exit 1; fi
# Claude Code ist eine abschaltbare Zusatzfunktion (Plugin „claude“, claude_schalter.py).
_claude_an() {
  case "${CLAU_CLAUDE:-}" in 0) return 1 ;; 1) return 0 ;; esac
  [[ -n "${_CLAUDE_WERT:-}" ]] || _CLAUDE_WERT="$(python3 "$CLAU_DIR/claude_schalter.py" wert 2>/dev/null || echo 0)"
  [[ "$_CLAUDE_WERT" == 1* ]]
}
_claude_noetig() {   # $1 = was gerade Claude Code braucht
  _claude_an && return 0
  echo "${1:-Das} braucht Claude Code: das Plugin claude ist aus (einschalten: clau --plugin-add claude, dann clau --plugin-on claude)." >&2
  return 1
}
# Einmal je Aufruf entscheiden, bevor irgendetwas Spuren anlegt. Beim ersten Einschalten (Bestandsrechner) die
# Plugin-Dateien holen, wenn das ohne Rückfrage geht; der Schalter bleibt auch ohne sie an.
_claude_an || true
if [[ "${_CLAUDE_WERT:-}" == "1 neu" && -t 0 && "${CLAU_OFFLINE:-0}" != "1" ]]; then
  GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -o BatchMode=yes" timeout 60 python3 "$CLAU_DIR/plugins.py" add claude --yes </dev/null >/dev/null 2>&1 \
    || echo "Hinweis: Claude Code bleibt eingeschaltet. Für die Kontingent-Anzeige: clau --plugin-add claude" >&2
fi
CLAU_DETACH=(setsid nohup)
if _is_windows || ! command -v setsid >/dev/null 2>&1; then CLAU_DETACH=(nohup); fi
# Anzeigename und Version des eingebauten Harness (intern bleibt er "nano"). Hier ändern, wenn der Name wechselt;
# überschreibbar per Umgebung (CLAU_NANO_NAME / CLAU_NANO_VERSION).
CLAU_NANO_NAME="${CLAU_NANO_NAME:-Qode}"
CLAU_NANO_VERSION="${CLAU_NANO_VERSION:-0.0.1a}"
export CLAU_NANO_NAME CLAU_NANO_VERSION

# Release (von Hand hochzählen) + Revision (Anzahl Git-Commits und Kurz-Hash; ohne Git-Checkout "?")
CLAU_RELEASE="1.0"
_clau_revision() {
  local d; d="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
  local n h
  n="$(git -C "$d" rev-list --count HEAD 2>/dev/null)" || { echo "?"; return; }
  h="$(git -C "$d" rev-parse --short HEAD 2>/dev/null)"
  git -C "$d" diff --quiet HEAD -- 2>/dev/null || h+="+"
  echo "$n ($h)"
}
OWL_PROXY_SCRIPT="$CLAU_DIR/owl_proxy.py"
CC_COMPACT_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/cc_compact.py"
LLM_STATUS_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/llm_status_mcp.py"
CLAU_TEAM_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/team"
PI_TEAM_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/pi_team_mcp.py"
PI_SUB_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/pi_sub_mcp.py"
GITEA_MGR_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/gitea_mgr.py"
GITEA_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/plugins/gitea/gitea_mcp.py"
SPAWN_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/clau_spawn_mcp.py"
A2A_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/a2a_mcp.py"
STUFEN_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/stufen_mcp.py"
SPARSAM_MCP_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/sparsam_mcp.py"
SPARSAM_HOOK_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/sparsam_hook.py"
CLAU_API_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/clau_api.py"
CLAU_GUI_SCRIPT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/clau_gui.py"
# ── Plugins: plugins/<name>/plugin.json, MCP-Server statt fest in clau.sh verdrahtet ──
# Ein Plugin bringt sein MCP-Skript mit und meldet Schalter + Konfig-Schlüssel an.
# Gefundene Plugins erscheinen im Menü x und werden beim Start eingehängt.
PLUGINS_SCRIPT="$CLAU_DIR/plugins.py"
# Schalter, die schon einen festen Menüpunkt haben: diese Plugins zeigt das Menü nicht doppelt.
PLUGINS_MENU_FIXED=(CLAU_PAPERLESS CLAU_SOLIDCRAFT CLAU_PICOGK CLAU_PI_SUB CLAU_GITEA_PROJECT)

# Gefundene Plugins: je Zeile "name<TAB>titel<TAB>schalter<TAB>standard"
_plugins_liste() { python3 "$PLUGINS_SCRIPT" list 2>/dev/null; }

# MCP-Server-JSON für das aktive Plugin $1 (leer, wenn inaktiv oder Skript fehlt).
_plugin_server_json() {
  local name="$1" schalter standard w pairs=() k
  while IFS=$'\t' read -r _n titel schalter standard; do
    [[ "$_n" == "$name" ]] || continue
    # Rangfolge: Umgebung/.clau.conf > dauerhafter Zustand (clau --plugin-on) > Standard
    w="${!schalter:-}"
    [[ -n "$w" ]] || w="$(python3 "$PLUGINS_SCRIPT" aktiv "$name" 2>/dev/null)"
    [[ -n "$w" ]] || w="$standard"
    [[ "$w" == "1" ]] || return 0
    pairs+=("$schalter=$w")
    while IFS= read -r k; do
      [[ -n "$k" && -n "${!k-}" ]] && pairs+=("$k=${!k}")
    done < <(python3 "$PLUGINS_SCRIPT" konfig "$name")
    python3 "$PLUGINS_SCRIPT" server "$name" "${pairs[@]}"
    return 0
  done < <(_plugins_liste)
  return 0
}

# Alle aktiven Plugins: je Zeile "name<TAB>server-json".
_plugins_server_eintraege() {
  local name json
  while IFS=$'\t' read -r name _t _s _st; do
    json="$(_plugin_server_json "$name")"
    if [[ -n "$json" ]]; then printf '%s\t%s\n' "$name" "$json"; fi
  done < <(_plugins_liste)
  return 0
}

# ── Plugin-Einrichtung / Fach-Agent / dauerhafter Zustand ────────────────────
# Werte je Plugin in ~/.config/clau/plugins/<name>.conf (600); geheim-Werte in
# eigener Datei. Dauerhafter Aktivzustand = AKTIV in der conf (global, über
# Neustarts hinweg); Umgebung/.clau.conf übersteuert weiterhin (Rangfolge).

# Hat das Plugin ein einrichtung-Feld? (1=ja)
_plugin_hat_einrichtung() {
  python3 - "$1" <<'PY' 2>/dev/null
import sys, os
sys.path.insert(0, os.environ.get("CLAU_DIR","."))
import plugins
p = plugins._plugin(sys.argv[1])
sys.exit(0 if (p and p.get("einrichtung")) else 1)
PY
}

# Fehlt dem Plugin ein Einrichtungswert (kein conf-Wert und kein Standard)?
_plugin_einrichtung_unvollstaendig() {
  python3 - "$1" <<'PY' 2>/dev/null
import sys, os
sys.path.insert(0, os.environ.get("CLAU_DIR","."))
import plugins
p = plugins._plugin(sys.argv[1])
if not p or not p.get("einrichtung"):
    sys.exit(1)
for d in p["einrichtung"]:
    if plugins._aktiver_wert(sys.argv[1], d) == "":
        sys.exit(0)
sys.exit(1)
PY
}

# Dauerhafter Zustand anwenden: AKTIV in der conf + (falls 'dienst') systemd.
_plugin_zustand_setzen() {
  local name="$1" wert="$2" d
  python3 "$PLUGINS_SCRIPT" setze-aktiv "$name" "$wert"
  d="$(python3 "$PLUGINS_SCRIPT" dienst "$name")"
  if [[ -n "$d" ]]; then
    if [[ "$wert" == "1" ]]; then
      systemctl --user enable --now "$d" 2>/dev/null || echo "Hinweis: Dienst $d konnte nicht gestartet werden (systemd --user?)."
      python3 "$CLAU_DIR/dauerbetrieb.py" || true
    else
      systemctl --user disable --now "$d" 2>/dev/null || true
    fi
  fi
}

# Effektiven Aktivzustand eines Plugins: Umgebung > .clau.conf > AKTIV(conf) > Standard.
_plugin_aktiv_effektiv() {
  local name="$1" schalter standard
  while IFS=$'\t' read -r _n _t schalter standard; do
    [[ "$_n" == "$name" ]] || continue
    local w
    if [[ -n "${!schalter+x}" ]]; then w="${!schalter}"; else
      w="$(python3 "$PLUGINS_SCRIPT" aktiv "$name")"
      [[ -n "$w" ]] || w="$standard"
    fi
    [[ "$w" == "1" ]] && return 0 || return 1
  done < <(_plugins_liste)
  return 1
}

# Letztes aktives Plugin mit agent-Feld (für Menü 'a' ohne Angabe).
_plugin_agent_letztes() {
  local name
  while IFS=$'\t' read -r name _t _s _st; do
    [[ -n "$name" ]] || continue
    if _plugin_aktiv_effektiv "$name" && python3 - "$name" <<'PY' 2>/dev/null
import sys, os
sys.path.insert(0, os.environ.get("CLAU_DIR","."))
import plugins
p = plugins._plugin(sys.argv[1])
sys.exit(0 if (p and p.get("agent")) else 1)
PY
    then
      echo "$name"
    fi
  done < <(_plugins_liste)
}

# Fach-Agent starten (clau --plugin-agent / Menü 'a'). Argumente kommen zeilenweise aus plugins.py
# (kein eval); owl:<id>-Modelle laufen wie bei "clau -m owl:<id>" über den owl_proxy.
_plugin_agent_starten() {
  local name="$1" modell="${2:-}" harness="${3:-}"
  local extra=() zeilen=() args=() rest=() m="" i
  [[ -n "$modell" ]] && extra+=(-m "$modell")
  [[ -n "$harness" ]] && extra+=(--harness "$harness")
  if [[ "${CLAU_PLUGIN_AGENT_TROCKEN:-0}" == "1" ]]; then
    python3 "$PLUGINS_SCRIPT" agent "$name" "${extra[@]}" --trocken
    return $?
  fi
  mapfile -t zeilen < <(python3 "$PLUGINS_SCRIPT" agent "$name" "${extra[@]}" --argv)
  [[ "${#zeilen[@]}" -ge 2 && "${zeilen[1]}" == "claude" ]] || return 1
  args=("${zeilen[@]:2}")
  for ((i = 0; i < ${#args[@]}; i++)); do
    if [[ "${args[i]}" == "--model" ]]; then m="${args[i+1]:-}"; i=$((i + 1)); else rest+=("${args[i]}"); fi
  done
  cd "${zeilen[0]}" || { echo "Arbeitsordner nicht erreichbar: ${zeilen[0]}" >&2; return 1; }
  if [[ "$m" == owl:* ]]; then
    run_owl_via_claude "${m#owl:}" "${rest[@]}"
  else
    [[ -n "$m" ]] && rest=(--model "$m" "${rest[@]}")
    claude "${rest[@]}"
  fi
}

# Plugin im Menü umschalten: dauerhafter Zustand + bei Aktivierung mit
# einrichtung und fehlenden Werten automatisch einrichten.
_plugin_menu_umschalten() {
  local name="$1"
  if _plugin_aktiv_effektiv "$name"; then
    _plugin_zustand_setzen "$name" 0
    echo "Plugin $name deaktiviert."
  else
    _plugin_zustand_setzen "$name" 1
    echo "Plugin $name aktiviert."
    # Rollen des Plugins als Presets übernehmen (nur fehlende; vorhandene bleiben,
    # der Nutzer kann sie im Preset-Menü s → 5 umkonfigurieren)
    local _imp; _imp="$(python3 "$CLAU_DIR/rollen.py" plugin-rollen-import "$name" 2>/dev/null)"
    [[ -n "$_imp" ]] && echo "Subagenten-Presets übernommen: $_imp  (Menü s → 5 zum Ändern)"
    if _plugin_hat_einrichtung "$name" && _plugin_einrichtung_unvollstaendig "$name"; then
      echo "Einrichtung für $name:"
      python3 "$PLUGINS_SCRIPT" einrichten "$name"
    fi
  fi
}
# Globale Einstellungen dieser Maschine (Adressen, Benutzer, Vorlieben): ~/.config/clau/clau.conf, nicht im Git.
# Projektbezogenes (Modell, Session, Tools) bleibt in .clau.conf im Arbeitsordner. Rangfolge: Umgebung > .clau.conf > global.
# Alte x86-CPU (ohne SSE4.2, z.B. Core 2): Claude Code, opencode, atomic und pi sind Bun-Programme und
# brechen dort mit "Ungültiger Maschinenbefehl" ab. Nur Qode (Python, Harness "nano") läuft, mit owl-Modellen.
_cpu_alt() {
  [[ "$(uname -m)" == x86_64 || "$(uname -m)" == amd64 ]] || return 1
  [[ -r "${CLAU_CPUINFO:-/proc/cpuinfo}" ]] || return 1
  grep -q '^flags' "${CLAU_CPUINFO:-/proc/cpuinfo}" && ! grep -m1 '^flags' "${CLAU_CPUINFO:-/proc/cpuinfo}" | grep -qw sse4_2
}
_cpu_alt_hinweis() {
  echo "  $1: übersprungen – dieser Prozessor (kein SSE4.2) kann das Programm nicht ausführen." >&2
  echo "      Nutzbar ist Qode (Harness 'nano', nur owl-Modelle über QuiteQue): clau → h → 2" >&2
}

CLAU_GLOBAL_CONF="${CLAU_GLOBAL_CONF:-${XDG_CONFIG_HOME:-$HOME/.config}/clau/clau.conf}"
CLAU_QQ_PLATZHALTER="http://quiteque.example:7077"
CLAU_GLOBAL_KEYS=(OWL_BASE_URL CLAU_PAPERLESS_URL CLAU_QQ_USER CLAU_MODEL_FAVS CLAU_OWL_ROUTES CLAU_OWL_TOOLS
  CLAU_API CLAU_API_BIND CLAU_API_TOKEN CLAU_OFFLINE CLAU_LIST_MAX CLAU_TEAM_STATUS_URL CLAU_TEAM_SLOTS_121
  CLAU_TMUX CLAU_OWL_BYPASS CLAU_SUDO CLAU_SUDO_MIN CLAU_AUTO_COMPACT_ENABLED CLAU_AUTO_COMPACT_WINDOW CLAU_AUTO_COMPACT_PCT
  CLAU_COMPACT_LLM CLAU_COMPACT_MODEL CLAU_COMPACT_MODE CLAU_PAPERLESS CLAU_TRACE CLAU_ESC CLAU_ESC_TARGET
  CLAU_PICOGK_ROOT CLAU_LOCAL_CHAT_URL)
CLAU_MODEL_FAVS_STANDARD="270 274 277 278 279 281 141 137 129 142 350 351 382 399 513"
declare -gA _GSNAP=()   # Stand der globalen Werte beim Laden: nur Geändertes wird später zurückgeschrieben

# $1 = 1: was die Umgebung schon gesetzt hat, behält Vorrang (beim ersten Laden am Skriptanfang)
_global_conf_laden() {
  [[ -r "$CLAU_GLOBAL_CONF" ]] || return 0
  local _k _sv=()
  if [[ "${1:-0}" == "1" ]]; then
    for _k in "${CLAU_GLOBAL_KEYS[@]}"; do [[ -n "${!_k+x}" ]] && _sv+=("$_k=${!_k}"); done
  fi
  # shellcheck disable=SC1090
  source "$CLAU_GLOBAL_CONF" 2>/dev/null || true
  for _k in "${_sv[@]}"; do printf -v "${_k%%=*}" '%s' "${_k#*=}"; done
}
_global_conf_laden 1
OWL_BASE_URL="${OWL_BASE_URL:-$CLAU_QQ_PLATZHALTER}"
QQ_USER="${CLAU_QQ_USER:-ccclau}"   # per Session überschreibbar, z.B. CLAU_QQ_USER=master (höchste Priorität)

# Telegram-Integration (lokale Config außerhalb des Repos)
CLAU_TG_CONF="${XDG_CONFIG_HOME:-$HOME/.config}/clau/telegram.conf"
CLAU_TG_STATE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/clau/telegram"

is_owl_model() {
  [[ "${1:-}" == owl:* ]]
}

owl_model_id() {
  echo "${1#owl:}"
}

# Kontext-Window pro owl-Modell (für CLAUDE_CODE_MAX_CONTEXT_TOKENS).
# Auto-generiert aus QuiteQue /v1/models. Verhindert dass claude-CLI glaubt
# das Modell hätte 200k, obwohl das echte Backend-Modell nur 97k (PropellerA) hat.
declare -gA OWL_CONTEXT_WINDOWS=(
  ["20"]="200000"   # Claude Haiku 4.5
  ["50"]="32000"    # SkinnyJoe T79: Qwen3 4B Instruct (CPU)
  ["51"]="16000"    # SkinnyJoe T77: Dolphin3 3B (CPU)
  ["52"]="8000"     # SkinnyJoe T78: L3.1 Dark-Planet 8B (CPU, RP)
  ["53"]="4000"     # SkinnyJoe W4: Whisper-large-v3 (ASR)
  ["54"]="0"        # SkinnyJoe B3: SD-Turbo (Image-Gen, CPU)
  ["90"]="1048000"  # GPT-5.1
  ["120"]="97000"   # PropellerA: Qwen3.8-27B Heretic (Tools+Vision+Thinking, 97k)
  ["121"]="97000"   # Qwen3.8-Flash-Next: 76B MoE, Tools+Vision+Reasoning (GSQ, 2 Sessions à 97k, MTP)
  ["122"]="99328"   # Qwen3.8 27B TURBO: schneller Chat, Vision+Tools+Reasoning (1 Session)
  ["126"]="261000"  # Qwen3.8-Flash-Next: 76B MoE, Q3_K_XL, 261k, 1 Session, ohne MTP (~63 Tok/s)
  ["139"]="97000"   # Qwen3.8-Flash-Next: 76B MoE, Q3_K_XL 97k + MTP, 1 Session
  ["222"]="96000"   # Universal: irgendein geladenes Modell ab 96k, lädt nie um, Modell wechselt je nach Auslastung
  ["137"]="97000"   # Kolibri: Qwopus3.8 27B Coder-Flash, Tools+Reasoning, keine Vision (1 Session)
  ["141"]="99328"   # Sabi Noema: Qwen3.8 27B, unzensiert, Vision+Tools+Reasoning
  ["129"]="97000"   # Qwen4 35B-A3B lokal (3 Slots a 97k, Tools, Text+Bild(CPU), Standard-Modell)
  ["142"]="256000"  # Qwen4 35B-A3B 256K (1 Session, MTP, keine Bilder, Ladezeit bis 5 Min)
  ["317"]="1048000" # OpenRouter Owl Alpha (1M ctx, Agentic, FREE)
  ["350"]="1048000" # DeepSeek V4 Pro (1M ctx, Reasoning)
  ["351"]="1048000" # MiniMax M3 (1M ctx)
  ["360"]="262000"  # MoonshotAI Kimi K2.7 Code (262k)
  ["361"]="1000000" # Qwen3.7 Max (1M ctx)
  ["362"]="1000000" # Qwen3.7 Plus (1M ctx)
  ["367"]="202000"  # Z.ai GLM 4.7 Flash (203k)
  ["368"]="202000"  # Z.ai GLM 4.7 (203k)
  ["379"]="1048000" # DeepSeek V4 Flash (1M ctx, MoE)
  ["380"]="1048000" # Xiaomi MiMo V2.5 (1M ctx, Omnimodal)
  ["381"]="1000000" # Qwen3 Coder Plus (1M ctx, 480B A35B Coding-Agent)
  ["382"]="1048000" # Z.ai GLM 5.2 (1M ctx, Reasoning)
  ["383"]="128000"  # Amazon Nova Micro 1.0 (128k)
  ["384"]="1048000" # Qwen3 Coder 480B A35B (1M ctx)
  ["385"]="262000"  # Qwen3.6 27B (262k, Vision)
  ["386"]="1048000" # Meta Llama 4 Maverick (1M ctx, Vision)
)

# ── Live-Modellliste der owlAPI ──────────────────────────────────────────────
# /v1/models liefert ID, Name, Kontext, Anbieter, Status und Preis. Gecacht in
# $OWL_MODELS_CACHE; älter als OWL_MODELS_TTL Sekunden → neu holen (3 s Timeout).
# Ist die owlAPI nicht erreichbar, gilt der alte Cache, danach die Tabelle oben.
OWL_MODELS_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/clau/owl_models.json"
OWL_MODELS_TTL="${OWL_MODELS_TTL:-3600}"

# $1 = "force" → Cache ignorieren. Rückgabe 0, wenn ein (evtl. alter) Cache da ist.
_owl_models_refresh() {
  local age=999999
  if [[ -f "$OWL_MODELS_CACHE" ]]; then
    age=$(( $(date +%s) - $(stat -c %Y "$OWL_MODELS_CACHE" 2>/dev/null || echo 0) ))
  fi
  if [[ "${1:-}" == "force" || "$age" -gt "$OWL_MODELS_TTL" ]]; then
    mkdir -p "$(dirname "$OWL_MODELS_CACHE")" 2>/dev/null
    local tmp="${OWL_MODELS_CACHE}.tmp.$$"
    if curl -sf -m 8 "${OWL_BASE_URL}/v1/models" \
         -H "X-User: $(_header_wert "${CLAU_USER_TAG:-$(whoami)}")" \
         -H "X-Agent-Tool: $(_header_wert "${CLAU_AGENT_TOOL:-ccclau-$(whoami)}")" -o "$tmp" 2>/dev/null \
       && python3 -c 'import json,sys; assert json.load(open(sys.argv[1]))["data"]' "$tmp" 2>/dev/null; then
      mv -f "$tmp" "$OWL_MODELS_CACHE"
    else
      rm -f "$tmp"
    fi
  fi
  [[ -f "$OWL_MODELS_CACHE" ]]
}

# Chat-taugliche Modelle als TSV: id status anbieter ctx preis name
# Sortiert: lokal → gratis → nach Anbieter, darin nach Eingabepreis. Ohne Bild/Audio/Suche.
_owl_models_tsv() {
  local direct; direct="$(python3 "$CLAU_DIR/backends.py" tsv 2>/dev/null)"
  # QuiteQue nicht erreichbar: keine veralteten Cache-Zeilen anbieten, nur Direkt-Modelle.
  # Langsam ist nicht weg – /v1/models braucht unter Last auch mal mehrere Sekunden. Dann gilt der
  # Zwischenspeicher, solange er jünger als 6 h ist (sonst fehlten im Menü sogar die Favoriten).
  if ! curl -sf -m 4 -o /dev/null "${OWL_BASE_URL}/v1/models" -H "X-User: $(_header_wert "${CLAU_USER_TAG:-$(whoami)}")" \
       -H "X-Agent-Tool: $(_header_wert "${CLAU_AGENT_TOOL:-ccclau-$(whoami)}")" 2>/dev/null; then
    local alter=999999
    [[ -f "$OWL_MODELS_CACHE" ]] && alter=$(( $(date +%s) - $(stat -c %Y "$OWL_MODELS_CACHE" 2>/dev/null || echo 0) ))
    if [[ "$alter" -gt 21600 ]] || ! curl -s -m 2 -o /dev/null "${OWL_BASE_URL%/}/" 2>/dev/null; then
      [[ -n "$direct" ]] || return 1
      printf '%s\n' "$direct"; return 0
    fi
    set -- cache
  fi
  if [[ "${1:-}" == "cache" ]]; then
    [[ -f "$OWL_MODELS_CACHE" ]] || return 1
  elif ! _owl_models_refresh "${1:-}"; then
    # QuiteQue nicht erreichbar: direkt angebundene Modelle trotzdem anbieten
    [[ -n "$direct" ]] || return 1
    printf '%s\n' "$direct"; return 0
  fi
  [[ -n "$direct" ]] && printf '%s\n' "$direct"
  python3 - "$OWL_MODELS_CACHE" "$direct" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))["data"]
_direct_ids = {l.split("\t")[0] for l in sys.argv[2].splitlines() if l}
data = [m for m in data if str(m.get("numerical_id")) not in _direct_ids]
skip_owner = {"searchllm", "ohrwurm"}
rows = []
for m in data:
    ctx = m.get("context_window") or 0
    st = m.get("status") or ""
    if ctx <= 0 or st == "DISABLED" or m.get("owned_by") in skip_owner:
        continue
    p = m.get("pricing") or {}
    free = bool(p.get("is_free"))
    price = "GRATIS" if free else "$%.2f/$%.2f" % (p.get("input_per_mtok", 0), p.get("output_per_mtok", 0))
    order = {"alibaba": 2, "openrouter": 3, "deepseek": 4, "xai": 5, "claude": 6, "anthropic": 6}
    own = m.get("owned_by")
    grp = 0 if own == "propellera" else (1 if free else order.get(own, 7))
    rows.append((grp, p.get("input_per_mtok", 0) or 0, str(m["numerical_id"]), st,
                 m.get("owned_by", ""), str(ctx), price, (m.get("name") or "").replace("\t", " ")))
rows.sort(key=lambda r: (r[0], r[1]))
for r in rows:
    print("\t".join(r[2:]))
PY
}

owl_context_window() {
  local owl_id="${1:-}"
  local cw=""
  cw="$(python3 "$CLAU_DIR/backends.py" ctx "$owl_id" 2>/dev/null)"
  if [[ -n "$cw" && "$cw" -gt 0 ]] 2>/dev/null; then echo "$cw"; return; fi
  cw=""
  if _owl_models_refresh 2>/dev/null; then
    cw="$(python3 -c '
import json, sys
for m in json.load(open(sys.argv[1]))["data"]:
    if str(m.get("numerical_id")) == sys.argv[2]:
        print(m.get("context_window") or ""); break' "$OWL_MODELS_CACHE" "$owl_id" 2>/dev/null)"
  fi
  [[ -n "$cw" && "$cw" -gt 0 ]] 2>/dev/null || cw="${OWL_CONTEXT_WINDOWS[$owl_id]:-}"
  if [[ -n "$cw" && "$cw" -gt 0 ]]; then
    echo "$cw"
  fi
}

# ── Effective Context Window (alle Modell-Typen) ─────────────────────────────
# Gibt das Context-Window für ein beliebiges Modell zurück.
# owl:X → OWL_CONTEXT_WINDOWS lookup
# Claude-Modelle → bekannte Werte
# Gibt leer zurück, wenn nicht gefunden.
effective_context_window() {
  local model="${1:-}"
  [[ -n "$model" ]] || return 0

  local owl_id=""

  if [[ "$model" == owl:* ]]; then
    owl_id="${model#owl:}"
  elif [[ "$model" == "haiku" || "$model" == "claude-haiku"* ]]; then
    echo "200000"
    return
  elif [[ "$model" == "sonnet" || "$model" == "claude-sonnet"* ]]; then
    echo "1000000"   # Sonnet 5.6: 1M Kontext
    return
  elif [[ "$model" == "opus" || "$model" == "claude-opus"* ]]; then
    echo "1000000"   # Opus 5.6: 1M Kontext
    return
  elif [[ "$model" == "fable" || "$model" == "claude-fable"* ]]; then
    echo "1000000"   # Fable 5: 1M Kontext
    return
  fi

  if [[ -n "$owl_id" ]]; then
    owl_context_window "$owl_id"
  fi
}

# ── Timeout-Presets pro Modell ──────────────────────────────────────────────
# Default/Max Timeout in ms pro Modell-ID. Langsame Modelle brauchen mehr Zeit.
# Format: DEFAULT_MAX_TIMEOUT_MS (Default) : MAX_MAX_TIMEOUT_MS (Maximum)
# Kleine Modelle (CPU, <10B): 10 Min Default, 30 Min Max
# Mittlere Modelle (10-30B): 30 Min Default, 60 Min Max
# Große Modelle (30B+): 30 Min Default, 120 Min Max
# 1M-Context-Modelle: 60 Min Default, 180 Min Max
declare -gA TIMEOUT_PRESET_DEFAULT=(
  ["50"]="600000"    # SkinnyJoe T79: Qwen3 4B (CPU) → 10 Min
  ["51"]="600000"    # SkinnyJoe T77: Dolphin3 3B (CPU) → 10 Min
  ["52"]="600000"    # SkinnyJoe T78: L3.1 Dark-Planet 8B (CPU) → 10 Min
  ["120"]="1800000"  # PropellerA: Qwen3.8-27B → 30 Min
  ["122"]="1800000"  # Qwen3.8 27B Turbo → 30 Min
  ["137"]="1800000"  # Kolibri Coder-Flash → 30 Min
  ["141"]="1800000"  # Sabi Noema 27B → 30 Min
  ["121"]="1800000"  # Qwen3.8-Flash-Next (76B MoE, 97k) → 30 Min
  ["126"]="1800000"  # Flash-Next 261k (Einlesen bis ~6,5 Min) → 30 Min
  ["139"]="1800000"  # Flash-Next Q3_K_XL 97k MTP → 30 Min
  ["222"]="1800000"  # Universal (Tor wartet bis 15 Min auf freien Slot) → 30 Min
  ["129"]="1800000"  # Qwen4 35B-A3B lokal (97k) → 30 Min
  ["142"]="1800000"  # Qwen4 35B-A3B 256K → 30 Min
  ["317"]="3600000"  # OpenRouter Owl Alpha (1M ctx) → 60 Min
  ["350"]="3600000"  # DeepSeek V4 Pro (1M ctx) → 60 Min
  ["351"]="3600000"  # MiniMax M3 (1M ctx) → 60 Min
  ["360"]="1800000"  # MoonshotAI Kimi K2.7 Code (262k) → 30 Min
  ["361"]="3600000"  # Qwen3.7 Max (1M ctx) → 60 Min
  ["362"]="3600000"  # Qwen3.7 Plus (1M ctx) → 60 Min
  ["367"]="1800000"  # Z.ai GLM 4.7 Flash (203k) → 30 Min
  ["368"]="1800000"  # Z.ai GLM 4.7 (203k) → 30 Min
  ["379"]="3600000"  # DeepSeek V4 Flash (1M ctx) → 60 Min
  ["380"]="3600000"  # Xiaomi MiMo V2.5 (1M ctx) → 60 Min
  ["381"]="3600000"  # Qwen3 Coder Plus (1M ctx) → 60 Min
  ["382"]="3600000"  # Z.ai GLM 5.2 (1M ctx) → 60 Min
  ["383"]="1800000"  # Amazon Nova Micro 1.0 (128k) → 30 Min
  ["384"]="3600000"  # Qwen3 Coder 480B (1M ctx) → 60 Min
  ["385"]="1800000"  # Qwen3.6 27B (262k) → 30 Min
  ["386"]="3600000"  # Meta Llama 4 Maverick (1M ctx) → 60 Min
)
declare -gA TIMEOUT_PRESET_MAX=(
  ["50"]="1800000"   # SkinnyJoe → 30 Min
  ["51"]="1800000"
  ["52"]="1800000"
  ["122"]="3600000"  # Qwen3.8 27B Turbo → 60 Min
  ["137"]="3600000"  # Kolibri Coder-Flash → 60 Min
  ["141"]="3600000"  # Sabi Noema 27B → 60 Min
  ["121"]="3600000"  # Qwen3.8-Flash-Next → 60 Min
  ["126"]="3600000"
  ["139"]="3600000"
  ["222"]="3600000"
  ["129"]="3600000"  # Qwen4 35B-A3B → 60 Min
  ["142"]="3600000"  # Qwen4 35B-A3B 256K → 60 Min
  ["317"]="10800000" # OpenRouter Owl Alpha → 180 Min
  ["350"]="10800000" # DeepSeek V4 Pro → 180 Min
  ["351"]="10800000" # MiniMax M3 → 180 Min
  ["360"]="3600000"  # Kimi K2.7 → 60 Min
  ["361"]="10800000" # Qwen3.7 Max → 180 Min
  ["362"]="10800000" # Qwen3.7 Plus → 180 Min
  ["367"]="3600000"  # GLM 4.7 Flash → 60 Min
  ["368"]="3600000"  # GLM 4.7 → 60 Min
  ["379"]="10800000" # DeepSeek V4 Flash → 180 Min
  ["380"]="10800000" # Xiaomi MiMo → 180 Min
  ["381"]="10800000" # Qwen3 Coder Plus → 180 Min
  ["382"]="10800000" # GLM 5.2 → 180 Min
  ["383"]="3600000"  # Nova Micro → 60 Min
  ["384"]="10800000" # Qwen3 Coder 480B → 180 Min
  ["385"]="3600000"  # Qwen3.6 27B → 60 Min
  ["386"]="10800000" # Llama 4 Maverick → 180 Min
)

# Setzt Timeout-Werte basierend auf Modell-Preset oder verwendet Konfig/Default
apply_timeout_for_model() {
  local model="${1:-}"
  [[ -n "$model" ]] || return 0

  local owl_id=""
  if [[ "$model" == owl:* ]]; then
    owl_id="${model#owl:}"
  fi

  if [[ -n "$owl_id" ]]; then
    local preset_default="${TIMEOUT_PRESET_DEFAULT[$owl_id]:-}"
    local preset_max="${TIMEOUT_PRESET_MAX[$owl_id]:-}"
    if [[ -z "$preset_default" ]]; then
      # Nicht in der Tabelle (z.B. neues Modell aus der Live-Liste): nach Kontext.
      local cw; cw="$(owl_context_window "$owl_id")"
      if [[ -n "$cw" && "$cw" -ge 500000 ]]; then
        preset_default="3600000"; preset_max="10800000"   # 60 / 180 Min
      elif [[ -n "$cw" ]]; then
        preset_default="1800000"; preset_max="3600000"    # 30 / 60 Min
      fi
    fi
    if [[ -n "$preset_default" ]]; then
      CLAU_TIMEOUT_DEFAULT="$preset_default"
    fi
    if [[ -n "$preset_max" ]]; then
      CLAU_TIMEOUT_MAX="$preset_max"
    fi
  fi
}

# ── Pre-Flight: Session-Größe schätzen (vor claude-CLI Start) ────────────────
# claude-CLI speichert Sessions in ~/.claude/projects/<hash>/<session-id>.jsonl
# wobei hash = pwd mit "/" ersetzt durch "-". Wir lesen die letzte usage-Zeile
# und berechnen die geschätzte aktuelle Kontext-Größe. Wenn die Session zu groß
# für das gewählte Modell ist, lehnen wir ab oder warnen.

_claude_projects_dir() {
  echo "${HOME}/.claude/projects"
}

_project_hash_for() {
  local dir="${1:-$PWD}"
  # Claude Code legt Sessions unter dem echten Pfad ab (Symlinks aufgelöst)
  dir="$(cd "$dir" 2>/dev/null && pwd -P || echo "$dir")"
  # Claude Code ersetzt ALLE Zeichen außer A-Z a-z 0-9 durch "-" (unter Windows im Pfad C:\...)
  if _is_windows; then dir="$(cygpath -w "$dir")"; fi
  local name="${dir//[^a-zA-Z0-9]/-}" root alt old
  root="$(_claude_projects_dir)"
  if [[ "${#name}" -gt 200 ]]; then       # sehr lange Pfade: Claude kürzt und hängt eine Prüfsumme an
    for alt in "$root/${name:0:200}-"*; do [[ -d "$alt" ]] && { echo "${alt##*/}"; return 0; }; done
  fi
  # Ordner, die ältere clau-Versionen nur mit ersetztem "/" angelegt haben, weiter benutzen
  old="${dir//\//-}"
  if [[ "$old" != "$name" && ! -d "$root/$name" && -d "$root/$old" ]]; then name="$old"; fi
  echo "$name"
}

_latest_session_file() {
  local dir="${1:-$PWD}"
  local ph; ph="$(_project_hash_for "$dir")"
  local proj_dir; proj_dir="$(_claude_projects_dir)/${ph}"
  [[ -d "$proj_dir" ]] || return 1
  # neueste .jsonl nach mtime
  ls -1t "$proj_dir"/*.jsonl 2>/dev/null | head -1
}

# Session-Datei zu einer konkreten Session-ID im Projekt-Bucket von $PWD.
_session_file_for_id() {
  local sid="${1:-}"
  [[ -n "$sid" ]] || return 1
  local ph; ph="$(_project_hash_for "${2:-$PWD}")"
  local sf; sf="$(_claude_projects_dir)/${ph}/${sid}.jsonl"
  [[ -f "$sf" ]] || return 1
  echo "$sf"
}

# ── User-Session-Titel ───────────────────────────────────────────────────────
# Sidecar-JSON pro Projekt-Bucket ({"<sessionId>": "Titeltext"}) statt neuer
# Zeilentyp in der Claude-Code-JSONL selbst -- das Format liest `claude
# --resume` direkt, ein Sidecar ist risikofrei und leicht aufzuräumen.
_session_titles_file() {
  echo "${1}/.clau-session-titles.json"
}

_get_session_title() {
  local proj_dir="$1" sid="$2"
  local tf; tf="$(_session_titles_file "$proj_dir")"
  [[ -f "$tf" ]] || return 0
  python3 - "$tf" "$sid" "$CLAU_DIR" <<'PY' 2>/dev/null
import json, sys
path, sid, clau_dir = sys.argv[1:4]
sys.path.insert(0, clau_dir)
from clau_header import anzeigename
try:
    with open(path, encoding="utf-8", errors="replace") as f:
        t = str(json.load(f).get(sid, ""))
except Exception:
    t = ""
print(anzeigename(t))
PY
}
_set_session_title() {
  local proj_dir="$1" sid="$2" title="$3"
  local tf; tf="$(_session_titles_file "$proj_dir")"
  python3 - "$tf" "$sid" "$title" "$CLAU_DIR" <<'PY'
import json, os, sys, tempfile
path, sid, title, clau_dir = sys.argv[1:5]
sys.path.insert(0, clau_dir)
from clau_header import anzeigename, reparieren
try:
    with open(path, encoding="utf-8", errors="replace") as f:
        titles = {k: anzeigename(v) if reparieren(v) != v else v for k, v in json.load(f).items()}
except FileNotFoundError:
    titles = {}
except Exception:
    os.replace(path, path + ".defekt")
    titles = {}
title = anzeigename(title)
if title:
    titles[sid] = title
else:
    titles.pop(sid, None)
# erst vollständig schreiben, dann ersetzen: ein Fehler darf die Datei nicht halb zurücklassen
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
with os.fdopen(fd, "w", encoding="utf-8") as f:
    json.dump(titles, f, indent=2, ensure_ascii=False)
    f.write("\n")
os.replace(tmp, path)
PY
}

_delete_session_title() {
  local proj_dir="$1" sid="$2"
  local tf; tf="$(_session_titles_file "$proj_dir")"
  [[ -f "$tf" ]] || return 0
  _set_session_title "$proj_dir" "$sid" ""
}

_estimate_session_tokens() {
  # Liest die letzte usage-Zeile und gibt geschätzte Kontext-Tokens zurück
  # (= input_tokens + cache_read_input_tokens + cache_creation_input_tokens).
  # Meldet das Backend keine input_tokens (alte owl_proxy-Versionen schrieben
  # dort immer 0), wird stattdessen aus der Session-Datei geschätzt — sonst
  # sieht der Pre-Flight-Check eine 100k-Session als "leer" an.
  local sf="${1:-}"
  [[ -f "$sf" ]] || { echo "0"; return 1; }
  # Wir nehmen die letzte Zeile mit non-empty usage
  python3 - "$sf" <<'PYEOF' 2>/dev/null || echo "0"
import json, sys

# Fallback-Schätzung, wenn keine echten usage-Zahlen in der Session stehen.
# System-Prompt + Tool-Definitionen liegen nicht in der Session-Datei, gehen
# aber bei jedem Request mit ans Modell — grober Aufschlag dafür.
OVERHEAD_TOKENS = 20000
CHARS_PER_TOKEN = 3.5

sf = sys.argv[1]
last = 0
chars = 0       # nur als Ersatz, wenn die Datei keine Token-Zahlen enthaelt
def block_chars(b):
    # thinking-Blöcke stehen zwar in der Session, werden aber nie wieder ans
    # Modell geschickt — sie zählen nicht zum Kontext des nächsten Requests.
    if isinstance(b, dict) and b.get('type') in ('thinking', 'redacted_thinking'):
        return 0
    return len(json.dumps(b, ensure_ascii=False))


# Zeile für Zeile: Session-Dateien können hunderte MB groß sein.
with open(sf) as f:
    for line in f:
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get('subtype') == 'compact_boundary':
            # Alles davor ist zusammengefasst und wird nicht mehr mitgeschickt.
            last = (d.get('compactMetadata') or {}).get('postTokens') or 0
            chars = 0
        u = (d.get('message') or {}).get('usage') or {}
        if u:
            last = (u.get('input_tokens', 0) or 0) + (u.get('cache_read_input_tokens', 0) or 0) \
                + (u.get('cache_creation_input_tokens', 0) or 0)
        if not last and not d.get('isSidechain') and d.get('type') in ('user', 'assistant'):
            content = (d.get('message') or {}).get('content')
            if isinstance(content, str):
                chars += len(content)
            elif isinstance(content, list):
                chars += sum(block_chars(b) for b in content)

if last > 0:
    print(last)
elif chars > 0:
    print(int(chars / CHARS_PER_TOKEN) + OVERHEAD_TOKENS)
else:
    print("0")
PYEOF
}

# Komprimiert eine konkrete Session-Datei via cc_compact.py (--session sorgt
# dafür, dass wirklich DIESE Datei komprimiert wird, nicht "die neueste im
# Verzeichnis" — bei vielen parallelen Sessions im selben Projekt-Bucket
# sonst nicht verlässlich). Gibt die neue Session-ID auf stdout aus,
# leer bei Fehler.
_compact_session_file() {
  local sf="$1" target_model="$2"
  local tmpf; tmpf="$(mktemp)"
  _owl_activity_env "compact"
  OWL_HDR_AGENT_TOOL="$OWL_HDR_AGENT_TOOL" OWL_HDR_REQUEST_CONTEXT="$OWL_HDR_REQUEST_CONTEXT" \
  OWL_HDR_PROJECT="$OWL_HDR_PROJECT" OWL_HDR_USER="$OWL_HDR_USER" \
    OWL_MAX_WAIT="${CLAU_OWL_MAX_WAIT:-}" python3 "$CC_COMPACT_SCRIPT" --session "$sf" --model "$target_model" >"$tmpf" 2>&1
  local rc=$?
  cat "$tmpf" >&2
  if [[ "$rc" -ne 0 ]]; then
    rm -f "$tmpf"
    return 1
  fi
  local new_id
  new_id="$(sed -n 's/.*Neue Session-ID:[[:space:]]*\([0-9a-fA-F-]*\).*/\1/p' "$tmpf" | tail -1)"
  rm -f "$tmpf"
  [[ -n "$new_id" ]] || return 1
  echo "$new_id"
}

# Wird von _pre_flight_check gesetzt, wenn automatisch komprimiert wurde —
# der Aufrufer soll dann auf diese Session-ID umlenken statt auf der zu
# großen weiterzumachen.
PRE_FLIGHT_RESUME_ID=""

_pre_flight_check() {
  local owl_id="$1"
  local session_id="${2:-}"
  local cw; cw="$(owl_context_window "$owl_id")"
  [[ -n "$cw" && "$cw" -gt 0 ]] || return 0  # kein Check möglich (z.B. Claude direkt)

  # Wird eine bestimmte Session fortgesetzt, muss GENAU die geprüft werden —
  # die neueste Datei im Projekt-Bucket ist bei --resume oft eine andere
  # (und meldete dann fälschlich "leere Session").
  local sf=""
  if [[ -n "$session_id" ]]; then
    sf="$(_session_file_for_id "$session_id" 2>/dev/null)"
  fi
  [[ -n "$sf" ]] || sf="$(_latest_session_file 2>/dev/null)"
  [[ -n "$sf" && -f "$sf" ]] || { echo "✓ Pre-Flight: keine Session gefunden, starte neu"; return 0; }

  local tokens; tokens="$(_estimate_session_tokens "$sf")"
  tokens="${tokens:-0}"
  [[ "$tokens" -eq 0 ]] && { echo "✓ Pre-Flight: leere Session, starte"; return 0; }

  local pct=$(( tokens * 100 / cw ))
  local sf_name; sf_name="$(basename "$sf")"

  if [[ "$tokens" -gt "$cw" ]]; then
    # Kein automatisches eigenes Compact mehr: Claude Code kompaktiert selbst.
    # Lehnt das Backend den Prompt als zu lang ab, übersetzt owl_proxy das in
    # "prompt is too long: N > M" -- darauf reagiert Claude Code mit seiner
    # eigenen Rettung (Notfall-Compact, ältesten Verlauf abschneiden).
    cat >&2 <<EOF
⚠ Pre-Flight: Session hat ~$tokens Tokens ($pct% von $cw) — größer als das Fenster von owl:$owl_id.
  Claude Code startet trotzdem und kompaktiert selbst.
  Eigenes Compact über QuiteQue bei Bedarf: clau → Menüpunkt 5 (oder clau --compact).
EOF
    return 0
  fi

  if [[ "$pct" -gt 80 ]]; then
    cat >&2 <<EOF
⚠ Pre-Flight: Session hat $tokens Tokens ($pct% von $cw Kontext-Window)
  Modell owl:$owl_id hat nur $cw Kontext-Tokens.
  Empfehlung: /compact aufrufen oder größeres Modell wählen.
EOF
  else
    echo "✓ Pre-Flight: Session $tokens Tokens ($pct% von $cw) — passt zu owl:$owl_id"
  fi
  return 0
}

# Freien TCP-Port finden
_free_port() {
  python3 -c "import socket; s=socket.socket(); s.bind(('',0)); print(s.getsockname()[1]); s.close()"
}

# Proxy starten: port + pid in Temp-Datei, gibt Port zurück
_OWL_PID_FILE="/tmp/.clau_owl_proxy_$$.pid"
OWL_PROXY_LOG_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/clau"
OWL_PROXY_LOG_FILE="${OWL_PROXY_LOG_DIR}/owl_proxy.log"

# Modellname, den Claude Code im owl-Pfad bekommt (owl_proxy ignoriert ihn).
# Claude Code traut "claude-sonnet-4-6" nur 200k zu und deckelt die
# Compact-Grenze darauf; mit "[1m]" rechnet es mit 1M, dann greift unser
# CLAUDE_CODE_AUTO_COMPACT_WINDOW auch bei großen owl-Modellen.
# Im Team-Modus heißt das Modell "owl-<ID>" (owl_cli_model) -- für Claude Code
# unbekannt, das Fenster kommt dann über CLAUDE_CODE_MAX_CONTEXT_TOKENS
# (_owl_cc_context_env), "[1m]" bleibt weg, damit der Proxy-Router den Namen
# unverändert sieht.
_owl_cc_model() {
  local cw="${1:-0}" base; base="$(owl_cli_model)"
  if ! team_active && [[ -n "$cw" && "$cw" -gt 200000 ]]; then echo "${base}[1m]"; else echo "$base"; fi
}

_owl_cc_context_env() {
  local cw="${1:-0}"
  if team_active && [[ -n "$cw" && "$cw" -gt 0 ]]; then
    export CLAUDE_CODE_MAX_CONTEXT_TOKENS="$cw"
  fi
}

# Windows-Python bringt requests nicht mit; der owl_proxy braucht es. Am Terminal anbieten, sonst nur der Hinweis.
_requests_sicherstellen() {
  _is_windows || return 0
  python3 -c 'import requests' >/dev/null 2>&1 && return 0
  local _ja="n"
  echo "Für owl-Modelle fehlt das Python-Paket requests." >&2
  if [[ -t 0 ]]; then
    printf "Jetzt installieren (python3 -m pip install --user requests)? [J/n]: " >&2
    read -r _ja || _ja="n"; _ja="${_ja:-j}"
  fi
  if [[ "${_ja,,}" == j* || "${_ja,,}" == y* ]]; then
    python3 -m pip install --user requests >&2 || true
  fi
  if ! python3 -c 'import requests' >/dev/null 2>&1; then
    echo "Bitte von Hand installieren:  python3 -m pip install --user requests" >&2; return 1
  fi
  return 0
}

_start_owl_proxy() {
  local owl_id="$1"
  _requests_sicherstellen || return 1
  local port
  port="$(_free_port)"
  mkdir -p "$OWL_PROXY_LOG_DIR" 2>/dev/null || true
  # Jeder Proxy schreibt sein eigenes Log (Sitzung, Modell, PID); owl_proxy[-<rolle>].log zeigt auf das neueste
  local logdir="${OWL_PROXY_LOG_DIR}/proxy" lsid="${CLAU_USAGE_SID:-run-$$}" lmod="${owl_id//[^A-Za-z0-9._-]/_}"
  local logfile="$logdir/${lsid}-${lmod}-start$$.log"
  mkdir -p "$logdir" 2>/dev/null || true
  find "$logdir" -name '*.log' -mtime +14 -delete 2>/dev/null || true
  : > "$logfile" 2>/dev/null || logfile=/dev/null
  # Datei schon hier öffnen: so kann sie gleich auf die PID des Proxys umbenannt werden (kein Wettlauf)
  local logfd; exec {logfd}>>"$logfile"
  _owl_activity_env "chat"
  # Team-Modus: parallele Agent-Requests durchlassen (Verteilung macht der Propeller).
  local threaded=0
  if team_active; then
    threaded=1
  fi
  local bpi="" bpo=""
  if [[ -n "${_BUDGET_T:-}${_BUDGET_U:-}" && -n "${_BUDGET_ID:-}" ]]; then
    read -r bpi bpo < <(python3 "$CLAU_DIR/modelle_live.py" preis "$owl_id" 2>/dev/null || echo "0 0")
  fi
  local esc_t="${CLAU_ESC_TARGET:-}"; esc_t="${esc_t#owl:}"
  OWL_ESC="${CLAU_ESC:-0}" OWL_ESC_TARGET="$esc_t" OWL_ESC_TARGET_CTX="$([[ -n "$esc_t" ]] && owl_context_window "$esc_t")" \
  OWL_ESC_COMPACT_MAX="${CLAU_ESC_COMPACT:-3}" OWL_ESC_FEHLER_MAX="${CLAU_ESC_FEHLER:-5}" \
  OWL_ESC_ABBRUECHE_MAX="${CLAU_ESC_ABBRUECHE:-3}" OWL_ESC_SCHLEIFE_MAX="${CLAU_ESC_SCHLEIFE:-4}" \
  OWL_ESC_FENSTER="${CLAU_ESC_FENSTER:-60}" OWL_ESC_ZURUECK_NACH="${CLAU_ESC_ZURUECK:-0}" \
  OWL_ESC_FILE="$(_usage_dir)/${CLAU_USAGE_SID:-run-$$}.esc.jsonl" OWL_REG_CWD="$PWD" \
  OWL_TRACE="${CLAU_TRACE:-0}" OWL_TRACE_FILE="$(_usage_dir)/${CLAU_USAGE_SID:-run-$$}.trace.jsonl" \
  OWL_PROXY_THREADED="$threaded" OWL_ROUTES="${CLAU_OWL_ROUTES:-}" \
  OWL_CLAW_COMPACT="$([[ "${CLAU_COMPACT_MODE:-harness}" == "harness" && "${CLAU_KOMPAKT:-0}" != "1" ]] && echo 0 || echo 1)" \
  OWL_FORGE="$([[ "${CLAU_FORGE:-0}" == "1" ]] && echo 1 || echo 0)" \
  OWL_BUDGET_TOKENS="${_BUDGET_T:-}" OWL_BUDGET_USD="${_BUDGET_U:-}" OWL_BUDGET_ID="${_BUDGET_ID:-}" OWL_PRICE_IN="$bpi" OWL_PRICE_OUT="$bpo" \
  OWL_BUDGET_FILE="$(_usage_dir)/${CLAU_USAGE_SID:-run-$$}.budget.json" \
  OWL_SERVED_FILE="$(_usage_dir)/${CLAU_USAGE_SID:-run-$$}.served.jsonl" OWL_COST_FILE="$(_usage_dir)/${CLAU_USAGE_SID:-run-$$}.cost.jsonl" OWL_TIMINGS_FILE="$(_usage_dir)/${CLAU_USAGE_SID:-run-$$}.timings.jsonl" OWL_TRIAGE_AUS="${CLAU_TRIAGE_AUS:-0}" \
  OWL_USAGE_FILE="${CLAU_USAGE_FILE:-}" OWL_STATUS_FILE="$(_usage_dir)/${CLAU_USAGE_SID:-run-$$}.status.json" \
  OWL_PROXY_PORT="$port" OWL_MODEL="$owl_id" OWL_BASE_URL="${OWL_BASE_URL}/v1" OWL_PROXY_USER="$QQ_USER" \
    OWL_PROXY_TIMEOUT="${CLAU_OWL_TIMEOUT:-1800}" OWL_MAX_WAIT="${CLAU_OWL_MAX_WAIT:-}" OWL_CTX_LIMIT="$(owl_context_window "$owl_id")" \
    OWL_HDR_AGENT_TOOL="$OWL_HDR_AGENT_TOOL" OWL_HDR_REQUEST_CONTEXT="$OWL_HDR_REQUEST_CONTEXT" \
    OWL_HDR_PROJECT="$OWL_HDR_PROJECT" OWL_HDR_USER="$OWL_HDR_USER" \
    python3 "$OWL_PROXY_SCRIPT" "$port" >&"$logfd" 2>&1 {logfd}>&- &
  local ppid=$!
  exec {logfd}>&-
  echo "$ppid" > "$_OWL_PID_FILE"
  if [[ "$logfile" != /dev/null ]] && mv -f "$logfile" "$logdir/${lsid}-${lmod}-${ppid}.log" 2>/dev/null; then
    logfile="$logdir/${lsid}-${lmod}-${ppid}.log"
  fi
  local zeiger="$OWL_PROXY_LOG_FILE"
  [[ -n "${CLAU_API_ROLE:-}" ]] && zeiger="${OWL_PROXY_LOG_DIR}/owl_proxy-${CLAU_API_ROLE}.log"
  # alte, geteilte Logdatei nicht überschreiben, solange noch ein alter Proxy hineinschreiben könnte
  [[ -f "$zeiger" && ! -L "$zeiger" ]] && mv -f "$zeiger" "$zeiger.alt" 2>/dev/null
  _is_windows || ln -sfn "$logfile" "$zeiger" 2>/dev/null || true
  echo "$port"
}

_kill_owl_proxy() {
  if [[ -f "$_OWL_PID_FILE" ]]; then
    local pid; pid="$(cat "$_OWL_PID_FILE" 2>/dev/null || true)"
    rm -f "$_OWL_PID_FILE"
    [[ -n "$pid" ]] && kill "$pid" 2>/dev/null || true
  fi
  rm -f "${OWL_PROXY_LOG_DIR}/team_anweisung_$$.md" 2>/dev/null || true
  # Claude CLI aktiviert Mouse-Tracking — bei Exit sauber deaktivieren
  { printf '\e[?1000l\e[?1002l\e[?1003l\e[?1004l\e[?1006l\e[?1015l\e[?1016l' > /dev/tty; } 2>/dev/null || true
}

# ── Freie Eingaben (Namen) sicher machen ── die Regeln stehen nur in clau_header.py ──
# Schon unbedenklich (druckbares ASCII, höchstens 80 Zeichen)?
_ist_schlicht() { local LC_ALL=C; [[ "${#1}" -le 80 && "$1" != *[!\ -~]* && "$1" != " "* && "$1" != *" " ]]; }
# Anzeigename: gültiges UTF-8, eine Zeile, Umlaute bleiben
_name_sauber() {
  if _ist_schlicht "${1:-}"; then printf '%s\n' "${1:-}"; return 0; fi
  python3 "$CLAU_DIR/clau_header.py" name "$1" 2>/dev/null \
    || { printf '%s' "$1" | LC_ALL=C tr -cd ' -~' | cut -c1-80; }
}
# HTTP-Header-Werte: je Argument eine Zeile
_header_werte() {
  python3 "$CLAU_DIR/clau_header.py" header "$@" 2>/dev/null && return 0
  local v t
  for v in "$@"; do t="$(printf '%s' "$v" | LC_ALL=C tr -cd ' -~' | cut -c1-80)"; printf '%s\n' "${t:-unbenannt}"; done
}
_header_wert() { if [[ -n "${1:-}" ]] && _ist_schlicht "$1"; then printf '%s\n' "$1"; else _header_werte "${1:-}"; fi; }
# Namen einlesen. Ergebnis in NAME_EINGABE; zeigt, was gespeichert wird, falls es abweicht.
_name_lesen() {   # $1 = Aufforderung
  local roh
  [[ -t 0 ]] && { stty iutf8 2>/dev/null || true; }     # sonst löscht die Rücktaste nur ein Byte eines Umlauts
  printf '%s' "$1"
  IFS= read -r roh || return 1
  NAME_EINGABE="$(_name_sauber "$roh")"
  if [[ -n "$NAME_EINGABE" && "$NAME_EINGABE" != "$roh" ]]; then echo "  Gespeichert wird: \"$NAME_EINGABE\""; fi
}
# Wert für eine Zeile VAR="..." in der .clau.conf (die Datei wird mit source geladen)
_conf_q() {
  local s="${1:-}"
  s="${s//$'\r'/}"; s="${s//$'\n'/ }"
  s="${s//\\/\\\\}"; s="${s//\"/\\\"}"; s="${s//\$/\\\$}"; s="${s//\`/\\\`}"
  printf '%s' "$s"
}
# Kaputte Namen aus früheren Versionen beim Fortsetzen heilen (Verlauf und Session-ID bleiben unberührt)
_heal_title() {   # $1 = sid
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  local tf; tf="$(_session_titles_file "$bdir")"
  [[ -f "$tf" ]] || return 0
  # Ausgabe "1<TAB>Name" nur, wenn etwas zu reparieren ist (halbe Zeichen in der Datei, Steuerzeichen, Überlänge)
  local erg; erg="$(python3 - "$tf" "$1" "$CLAU_DIR" <<'PY' 2>/dev/null
import json, sys
path, sid, clau_dir = sys.argv[1:4]
sys.path.insert(0, clau_dir)
from clau_header import anzeigename
roh = open(path, "rb").read()
text = roh.decode("utf-8", "replace")
t = json.loads(text).get(sid)
if t is not None and (text.encode("utf-8") != roh or anzeigename(t) != t):
    sys.stdout.buffer.write(("1\t" + anzeigename(t)).encode("utf-8"))
PY
)" || return 0
  [[ "$erg" == 1$'\t'* ]] || return 0
  _set_session_title "$bdir" "$1" "${erg#*$'\t'}" && echo "Session-Name repariert: \"${erg#*$'\t'}\""
  return 0
}

# ── Token-Protokoll je Session (der owl_proxy schreibt, hier wird gelesen) ──
_usage_dir() { echo "${XDG_DATA_HOME:-$HOME/.local/share}/clau/usage"; }

# Session-ID aus den Startargumenten (--session-id / --resume), sonst Lauf-ID.
_usage_begin() {
  local sid="" prev="" a
  for a in "$@"; do
    [[ "$prev" == "--session-id" || "$prev" == "--resume" ]] && { sid="${a%.json}"; break; }
    prev="$a"
  done
  [[ "$sid" =~ ^[A-Za-z0-9_.-]+$ ]] || sid="run-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$(_usage_dir)" 2>/dev/null || true
  CLAU_USAGE_SID="$sid"
  CLAU_USAGE_FILE="$(_usage_dir)/${sid}.jsonl"
  _gitea_session_begin || true
}

# Zusammenfassung: je Modell gesamt + aktuell, dazu die letzte Aktion.
# $1 = Session-ID (leer = zuletzt benutzte)
_usage_report() {
  local sid="${1:-}" f
  if [[ -n "$sid" ]]; then f="$(_usage_dir)/${sid%.json}.jsonl"
  else f="$(ls -t "$(_usage_dir)"/*.jsonl 2>/dev/null | head -1)"; fi
  [[ -n "$f" && -s "$f" ]] || { echo "Keine Token-Daten${sid:+ für $sid}."; return 0; }
  local escf="${f%.jsonl}.esc.jsonl"
  [[ -s "$escf" ]] && python3 "$CLAU_DIR/eskalation.py" report "$escf" "$f"
  python3 - "$f" <<'PYEOF'
import json, os, sys
f = sys.argv[1]
ev = []
for line in open(f, encoding="utf-8"):
    try:
        ev.append(json.loads(line))
    except Exception:
        pass
if not ev:
    sys.exit(0)
def n(x):
    return f"{int(x):,}".replace(",", ".")
def cache_teil(e):
    """Aus dem Prompt-Cache bediente Eingabe; None = Backend meldet nichts."""
    c = e.get("cached")
    return int(c) if isinstance(c, (int, float)) else None
tot, last = {}, {}
for e in ev:
    m = e["model"]
    t = tot.setdefault(m, [0, 0, 0, 0, 0, 0])   # Anfragen, ein, aus, geschätzt, Cache, Eingabe mit Cache-Angabe
    t[0] += 1; t[1] += e["in"]; t[2] += e["out"]
    if not e.get("real", True):
        t[3] += 1
    if cache_teil(e) is not None:
        t[4] += cache_teil(e); t[5] += e["in"]
    last[m] = e
def cache_text(c, basis):
    if not basis:
        return "–"
    return f"{n(c)} ({round(100 * c / basis)}%)"
start = max((i for i, e in enumerate(ev) if e.get("action")), default=0)
act = {}
for e in ev[start:]:
    a = act.setdefault(e["model"], [0, 0, 0, 0, 0])
    a[0] += 1; a[1] += e["in"]; a[2] += e["out"]
    if cache_teil(e) is not None:
        a[3] += cache_teil(e); a[4] += e["in"]
print(f"Token-Verbrauch Session {os.path.basename(f)[:-6]}:")
print(f"  {'Modell':<10}{'Anfragen':>9}{'Eingabe':>12}{'davon Cache':>19}{'Ausgabe':>12}{'Summe':>12}   aktuell (letzte Anfrage)")
for m, (c, i, o, est, ca, cb) in tot.items():
    l = last[m]
    lc = cache_teil(l)
    print(f"  owl:{m:<6}{c:>9}{n(i):>12}{cache_text(ca, cb):>19}{n(o):>12}{n(i+o):>12}   Kontext {n(l['in'])}"
          f"{f' (Cache {n(lc)})' if lc is not None else ''} / Ausgabe {n(l['out'])}{'  (~geschätzt)' if est else ''}")
for m, (c, i, o, ca, cb) in act.items():
    print(f"  Letzte Aktion owl:{m}: {c} Anfragen, {n(i)} ein"
          f"{f' (davon Cache {cache_text(ca, cb)})' if cb else ''} / {n(o)} aus = {n(i+o)} Token")
if any(t[5] for t in tot.values()) and any(t[5] < t[1] for t in tot.values()):
    print("  Cache-Anteil nur über Anfragen, bei denen das Backend den Cache meldet.")
PYEOF
}

# ── Telegram-Integration ────────────────────────────────────────────────────
# Ein Bot, eine Supergruppe mit "Themen" (Topics). Pro Claude-Session ein Topic:
# clau legt es beim ersten Event an, meldet dort Status und schließt es am Ende.
# Config liegt LOKAL in ~/.config/clau/telegram.conf (nicht im Git-Repo).

_tg_load() {
  [[ -f "$CLAU_TG_CONF" ]] && source "$CLAU_TG_CONF"
  : "${CLAU_TG_ENABLED:=0}"
  : "${CLAU_TG_EVENTS:=notification,stop,sessionend}"
  # Concierge ("Bot-Hirn"): kleines Modell auf der vorhandenen QuiteQue-Infrastruktur
  : "${CLAU_TG_BRAIN:=1}"
  : "${CLAU_TG_BRAIN_MODEL:=222}"   # 222 = Universal: nimmt das gerade geladene lokale Modell
  : "${CLAU_TG_PROJECT_ROOT:=$HOME}"
}

# true, wenn Telegram voll konfiguriert ist (Token + Gruppe + aktiviert)
_tg_ready() {
  _tg_load
  [[ "${CLAU_TG_ENABLED}" == "1" && -n "${CLAU_TG_BOT_TOKEN:-}" && -n "${CLAU_TG_GROUP_ID:-}" ]]
}

# Ruft eine Bot-API-Methode; weitere Args sind curl-Felder (--data-urlencode ...)
_tg_api() {
  local method="$1"; shift
  curl -fsS --max-time 15 \
    "https://api.telegram.org/bot${CLAU_TG_BOT_TOKEN}/${method}" "$@" 2>/dev/null
}

# Setzt/ersetzt einen Schlüssel in der Telegram-Config (behält den Rest)
_tg_conf_set() {
  local k="$1" v="$2"
  mkdir -p "$(dirname "$CLAU_TG_CONF")"
  touch "$CLAU_TG_CONF"; chmod 600 "$CLAU_TG_CONF"
  python3 - "$CLAU_TG_CONF" "$k" "$v" <<'PY'
import sys
f, k, v = sys.argv[1], sys.argv[2], sys.argv[3]
lines = open(f).read().splitlines()
found = False
out = []
for l in lines:
    if l.startswith(k + "="):
        out.append(f'{k}="{v}"'); found = True
    else:
        out.append(l)
if not found:
    out.append(f'{k}="{v}"')
open(f, "w").write("\n".join(out) + "\n")
PY
}

# Sendet Text; $1 = Topic-Thread-ID (leer = direkt in die Gruppe)
_tg_send() {
  local thread="$1"; local text="$2"
  local args=(--data-urlencode "chat_id=${CLAU_TG_GROUP_ID}" --data-urlencode "text=${text}")
  [[ -n "$thread" ]] && args+=(--data-urlencode "message_thread_id=${thread}")
  _tg_api sendMessage "${args[@]}" >/dev/null 2>&1 || true
}

# Liefert (ggf. neu erstellte) Topic-Thread-ID für eine Session. Leer, wenn die
# Gruppe kein Forum ist (dann gehen Nachrichten ungethreadet in die Gruppe).
_tg_topic_for() {
  local sid="$1" name="$2"
  local reg="${CLAU_TG_STATE_DIR}/topic-${sid}"
  if [[ -f "$reg" ]]; then cat "$reg"; return 0; fi
  local resp tid
  resp="$(_tg_api createForumTopic \
    --data-urlencode "chat_id=${CLAU_TG_GROUP_ID}" \
    --data-urlencode "name=${name}")"
  tid="$(printf '%s' "$resp" | python3 -c 'import sys,json
try: print(json.load(sys.stdin)["result"]["message_thread_id"])
except Exception: pass' 2>/dev/null)"
  if [[ -n "$tid" ]]; then
    mkdir -p "$CLAU_TG_STATE_DIR"
    printf '%s' "$tid" > "$reg"
    echo "$tid"
  fi
}

_tg_close_topic() {
  local sid="$1" thread="$2"
  [[ -n "$thread" ]] || return 0
  _tg_api closeForumTopic \
    --data-urlencode "chat_id=${CLAU_TG_GROUP_ID}" \
    --data-urlencode "message_thread_id=${thread}" >/dev/null 2>&1 || true
  rm -f "${CLAU_TG_STATE_DIR}/topic-${sid}" 2>/dev/null || true
}

# Claude-Code-Hook-Handler: liest Event-JSON von stdin und meldet an Telegram.
# Blockiert NIE die Session (immer exit 0).
tg_hook() {
  # Vom Bot-Modus unterdrückt (sonst würden Headless-Turns Extra-Topics anlegen)
  [[ -n "${CLAU_TG_SUPPRESS:-}" ]] && exit 0
  _tg_ready || exit 0
  local payload; payload="$(cat)"
  [[ -n "$payload" ]] || exit 0
  local parsed
  parsed="$(printf '%s' "$payload" | python3 -c '
import sys, json
try: d = json.load(sys.stdin)
except Exception: sys.exit(0)
def g(k):
    v = d.get(k, "")
    return "" if v is None else str(v)
print("SID=" + g("session_id"))
print("CWD=" + g("cwd"))
print("EV=" + g("hook_event_name"))
msg = str(d.get("message") or "").replace("\n", " ").strip()[:300]
print("MSG=" + msg)
' 2>/dev/null)" || exit 0
  local SID="" CWD="" EV="" MSG="" line
  while IFS= read -r line; do
    case "$line" in
      SID=*) SID="${line#SID=}" ;;
      CWD=*) CWD="${line#CWD=}" ;;
      EV=*)  EV="${line#EV=}" ;;
      MSG=*) MSG="${line#MSG=}" ;;
    esac
  done <<< "$parsed"
  [[ -n "$SID" ]] || exit 0

  # PC-Session pro Ordner merken → Handy kann sie per /weiter übernehmen
  if [[ -n "$CWD" ]]; then
    mkdir -p "$CLAU_TG_STATE_DIR" 2>/dev/null || true
    printf '%s' "$SID" > "${CLAU_TG_STATE_DIR}/lastpc-$(printf '%s' "$CWD" | tr -c 'A-Za-z0-9' '_')" 2>/dev/null || true
  fi

  local key text
  case "$EV" in
    Notification) key="notification"; text="❓ ${MSG:-Claude braucht deine Eingabe}" ;;
    Stop)         key="stop";         text="🟢 Antwort abgeschlossen." ;;
    SessionEnd)   key="sessionend";   text="✅ Session beendet." ;;
    *) exit 0 ;;
  esac
  # Event-Filter aus CLAU_TG_EVENTS
  [[ ",${CLAU_TG_EVENTS}," == *",${key},"* ]] || exit 0

  local proj; proj="$(basename "${CWD:-$PWD}")"
  local topic_name="📁 ${proj} · ${SID:0:6}"
  # Netzwerk abgekoppelt im Hintergrund: Claude Code bricht Hooks (v. a.
  # SessionEnd) nach kurzer Frist ab ("Hook cancelled"); bei langsamer
  # Leitung schaffen die Telegram-Aufrufe das nicht.
  (
    trap '' HUP
    local thread; thread="$(_tg_topic_for "$SID" "$topic_name")"
    _tg_send "$thread" "$text"
    [[ "$key" == "sessionend" ]] && _tg_close_topic "$SID" "$thread"
  ) </dev/null >/dev/null 2>&1 &
  disown 2>/dev/null || true
  exit 0
}

# Schreibt die Telegram-Hooks in die GLOBALEN User-Settings (~/.claude/settings.json).
# Global statt pro Projekt: funktioniert dann auch in Ordnern ohne Schreibrecht
# (z.B. fremdes Home) und muss nicht in jedem Projekt neu angelegt werden.
apply_tg_hooks() {
  _tg_ready || return 0
  local sf="${HOME}/.claude/settings.json"
  mkdir -p "${HOME}/.claude" 2>/dev/null || return 0
  [[ -f "$sf" ]] || echo '{}' > "$sf" 2>/dev/null || return 0
  [[ -w "$sf" ]] || return 0
  local cmd; cmd="$(command -v clau 2>/dev/null || echo clau) --tg-hook"
  python3 - "$sf" "$cmd" <<'PY' 2>/dev/null || true
import sys, json
f, cmd = sys.argv[1], sys.argv[2]
try: s = json.load(open(f))
except Exception: s = {}
hooks = s.setdefault("hooks", {})
def ensure(evt):
    arr = hooks.setdefault(evt, [])
    for grp in arr:
        for h in grp.get("hooks", []):
            if str(h.get("command", "")).endswith("--tg-hook"):
                return
    arr.append({"hooks": [{"type": "command", "command": cmd}]})
for e in ("Notification", "Stop", "SessionEnd"):
    ensure(e)
json.dump(s, open(f, "w"), indent=2)
PY
}

# clau --tg-hooks-off : entfernt die globalen clau-Telegram-Hooks wieder
tg_hooks_off() {
  local sf="${HOME}/.claude/settings.json"
  [[ -f "$sf" ]] || { echo "Keine globalen Settings ($sf) — nichts zu tun."; return 0; }
  python3 - "$sf" <<'PY' || { echo "Konnte $sf nicht ändern." >&2; exit 1; }
import sys, json
f = sys.argv[1]
try: s = json.load(open(f))
except Exception: sys.exit(1)
hooks = s.get("hooks", {})
removed = 0
for evt in list(hooks):
    keep = []
    for grp in hooks[evt]:
        hs = [h for h in grp.get("hooks", [])
              if not str(h.get("command", "")).endswith("--tg-hook")]
        removed += len(grp.get("hooks", [])) - len(hs)
        if hs:
            grp["hooks"] = hs; keep.append(grp)
    if keep: hooks[evt] = keep
    else: del hooks[evt]
if not hooks: s.pop("hooks", None)
json.dump(s, open(f, "w"), indent=2)
print(f"{removed} clau-Hook(s) entfernt aus {f}")
PY
}

# clau --tg-test : Testnachricht in die Gruppe
tg_test() {
  _tg_load
  [[ -n "${CLAU_TG_BOT_TOKEN:-}" ]] || { echo "Kein Bot-Token in $CLAU_TG_CONF. Erst 'clau --tg-setup'." >&2; exit 1; }
  [[ -n "${CLAU_TG_GROUP_ID:-}" ]] || { echo "Keine Gruppen-ID. Erst 'clau --tg-setup'." >&2; exit 1; }
  local resp
  resp="$(_tg_api sendMessage \
    --data-urlencode "chat_id=${CLAU_TG_GROUP_ID}" \
    --data-urlencode "text=✅ clau-Test von $(hostname): Verbindung steht.")"
  if printf '%s' "$resp" | grep -q '"ok":true'; then
    echo "Testnachricht gesendet an Gruppe ${CLAU_TG_GROUP_ID}."
  else
    echo "Fehler beim Senden: $resp" >&2; exit 1
  fi
}

# clau --tg-setup : Gruppen-ID ermitteln (Bot muss in der Gruppe sein + Nachricht)
tg_setup() {
  _tg_load
  if [[ -z "${CLAU_TG_BOT_TOKEN:-}" ]]; then
    printf "Bot-Token (von @BotFather): "; read -r tok
    [[ -n "$tok" ]] || { echo "Kein Token — abgebrochen." >&2; exit 1; }
    CLAU_TG_BOT_TOKEN="$tok"
    _tg_conf_set CLAU_TG_BOT_TOKEN "$tok"
    _tg_conf_set CLAU_TG_ENABLED "1"
  fi
  echo
  echo "Setup Telegram-Gruppe:"
  echo "  1) Erstelle in Telegram eine Gruppe."
  echo "  2) Gruppen-Einstellungen → 'Themen' (Topics) AKTIVIEREN."
  echo "  3) Füge deinen Bot hinzu und mache ihn zum ADMIN"
  echo "     (Rechte: Nachrichten senden + Themen verwalten)."
  echo "  4) Schreibe irgendeine Nachricht in die Gruppe."
  printf "Danach [Enter] drücken zum Auslesen ... "; read -r _
  local resp ids
  resp="$(_tg_api getUpdates)"
  ids="$(printf '%s' "$resp" | python3 -c '
import sys, json
try: d = json.load(sys.stdin)
except Exception: sys.exit(0)
seen = {}
for u in d.get("result", []):
    for key in ("message","edited_message","channel_post","my_chat_member"):
        m = u.get(key) or {}
        c = m.get("chat") or {}
        if c.get("type") in ("group","supergroup"):
            seen[c["id"]] = (c.get("title","?"), c.get("type"), c.get("is_forum", False))
for cid,(t,ty,forum) in seen.items():
    print(f"{cid}\t{t}\t{ty}\tforum={forum}")
' 2>/dev/null)"
  if [[ -z "$ids" ]]; then
    echo "Keine Gruppe gefunden. Ist der Bot in der Gruppe und wurde eine Nachricht geschrieben?" >&2
    echo "(Roh-Antwort: $resp)" >&2
    exit 1
  fi
  echo "Gefundene Gruppen:"
  local -a arr=()
  while IFS= read -r l; do arr+=("$l"); done <<< "$ids"
  local i=1
  for l in "${arr[@]}"; do
    printf "  %d) %s\n" "$i" "$l"; ((i++))
  done
  local gid
  if [[ "${#arr[@]}" -eq 1 ]]; then
    gid="$(printf '%s' "${arr[0]}" | cut -f1)"
    echo "→ Verwende einzige Gruppe: $gid"
  else
    printf "Nummer der Gruppe: "; read -r idx
    [[ "$idx" =~ ^[0-9]+$ ]] && (( idx>=1 && idx<=${#arr[@]} )) || { echo "Ungültig." >&2; exit 1; }
    gid="$(printf '%s' "${arr[$((idx-1))]}" | cut -f1)"
  fi
  # Forum-Warnung
  local is_forum; is_forum="$(printf '%s' "$ids" | grep "^${gid}"$'\t' | grep -o 'forum=[A-Za-z]*' | cut -d= -f2)"
  if [[ "$is_forum" != "True" ]]; then
    echo "⚠️  Achtung: Diese Gruppe hat KEINE Themen aktiviert — es gibt dann kein"
    echo "   Topic pro Session, alle Meldungen landen im Haupt-Chat. Aktiviere 'Themen'"
    echo "   in den Gruppen-Einstellungen für die Topic-pro-Session-Ansicht."
  fi
  _tg_conf_set CLAU_TG_GROUP_ID "$gid"
  echo "Gruppen-ID $gid gespeichert in $CLAU_TG_CONF."
  echo "Test mit:  clau --tg-test"
}

# clau --tg-token : Bot-Token einfach reinpasten, wird geprüft & gespeichert
tg_token() {
  _tg_load
  printf "Bot-Token von @BotFather hier einfügen (wird nicht angezeigt): "
  read -rs tok; echo
  tok="$(printf '%s' "$tok" | tr -d '[:space:]')"
  [[ -n "$tok" ]] || { echo "Kein Token — abgebrochen." >&2; exit 1; }
  local me
  me="$(curl -fsS --max-time 10 "https://api.telegram.org/bot${tok}/getMe" 2>/dev/null)"
  if ! printf '%s' "$me" | grep -q '"ok":true'; then
    echo "❌ Token ungültig oder kein Netz. Antwort: ${me:-<leer>}" >&2; exit 1
  fi
  _tg_conf_set CLAU_TG_BOT_TOKEN "$tok"
  _tg_conf_set CLAU_TG_ENABLED "1"
  local uname
  uname="$(printf '%s' "$me" | python3 -c 'import sys,json
try: print(json.load(sys.stdin)["result"]["username"])
except Exception: pass' 2>/dev/null)"
  [[ -n "$uname" ]] && _tg_conf_set CLAU_TG_BOT_NAME "$uname"
  echo "✅ Token OK — gespeichert (Bot @${uname:-?}) in $CLAU_TG_CONF."
  echo "Weiter mit:  clau --tg-setup   (Gruppen-ID ermitteln)"
}

# clau --tg-whoami : eigene Telegram-User-ID ermitteln & optional als Allowlist speichern
tg_whoami() {
  _tg_load
  [[ -n "${CLAU_TG_BOT_TOKEN:-}" ]] || { echo "Erst 'clau --tg-token'." >&2; exit 1; }
  echo "Schreibe JETZT eine Nachricht in die Gruppe, dann [Enter] ..."
  read -r _
  local resp out
  resp="$(_tg_api getUpdates)"
  out="$(printf '%s' "$resp" | python3 -c '
import sys, json
try: d = json.load(sys.stdin)
except Exception: sys.exit(0)
seen = {}
for u in d.get("result", []):
    m = u.get("message") or {}
    fr = m.get("from") or {}
    if fr.get("id"):
        seen[fr["id"]] = fr.get("username") or fr.get("first_name","?")
for uid, name in seen.items():
    print(f"{uid}\t{name}")
' 2>/dev/null)"
  if [[ -z "$out" ]]; then
    echo "Keine Nachricht gefunden — nochmal in die Gruppe schreiben und erneut versuchen." >&2
    exit 1
  fi
  echo "Gefundene Absender:"
  printf '%s\n' "$out" | while IFS=$'\t' read -r uid name; do printf "  %s  (%s)\n" "$uid" "$name"; done
  echo
  printf "Welche ID als erlaubt speichern (CLAU_TG_ALLOWED_USER)? [ID, mehrere mit Komma, Enter=überspringen]: "
  read -r pick
  pick="$(printf '%s' "$pick" | tr -d '[:space:]')"
  if [[ -n "$pick" ]]; then
    local _id
    for _id in ${pick//,/ }; do   # ergänzt die Liste, statt sie zu überschreiben
      CLAU_TG_CONF="$CLAU_TG_CONF" python3 "$CLAU_DIR/tg_nutzer.py" hinzufuegen handy "$_id" \
        "$(printf '%s\n' "$out" | awk -F'\t' -v i="$_id" '$1==i{print $2}')" || true
    done
  else
    echo "Übersprungen. Später: CLAU_TG_ALLOWED_USER in $CLAU_TG_CONF eintragen."
  fi
}

# ── Telegram Phase 2: Bot-Poller (vom Handy entwickeln) ─────────────────────
# Läuft dauerhaft (tmux/systemd). Jede Nachricht in einem Topic wird zu einem
# Claude-Code-Headless-Turn im an das Topic gebundenen Verzeichnis; die Antwort
# geht zurück ins Topic. Session wird pro Topic fortgesetzt (Kontext bleibt).

_tg_bot_state() { echo "${CLAU_TG_STATE_DIR}/chat-${1:-0}"; }

# ── Concierge ("Bot-Hirn") ──────────────────────────────────────────────────
# Kleines Modell auf der vorhandenen QuiteQue-Infrastruktur (Default 222 = Universal).
# Es plaudert, navigiert und entscheidet, wann an den grossen Claude uebergeben wird.
# Kein Extra-Stack: gleiche Base-URL/Auth wie alle owl-Modelle.

# Listet Projektordner (mit .clau.conf oder .git) unter CLAU_TG_PROJECT_ROOT
_tg_projects() {
  local root="${CLAU_TG_PROJECT_ROOT:-$HOME}"
  find "$root" -maxdepth 2 \( -name .clau.conf -o -name .git \) -printf '%h\n' 2>/dev/null \
    | sort -u | head -25
}

# Fragt das Concierge-Modell; gibt JSON auf stdout aus (leer bei Fehler)
_tg_brain() {  # $1=userText $2=dir $3=sid
  local user="$1" dir="$2" sid="$3"
  local model="${CLAU_TG_BRAIN_MODEL:-222}"
  local projects; projects="$(_tg_projects | paste -sd'; ' -)"
  # QuiteQue verlangt X-Request-Context/X-Agent-Tool/X-Project inzwischen als
  # Pflicht-Header (GPU-Last-Zuordnung) -- ohne die schlägt jede Anfrage mit
  # 400 fehl. Dieser Call ging bisher direkt an QuiteQue, an
  # _owl_activity_env() vorbei.
  _owl_activity_env "tg-brain"
  python3 - "$OWL_BASE_URL" "$QQ_USER" "$model" "$user" "$dir" "$sid" "$projects" \
    "$OWL_HDR_AGENT_TOOL" "$OWL_HDR_REQUEST_CONTEXT" "$OWL_HDR_PROJECT" "$OWL_HDR_USER" <<'PY' 2>/dev/null
import json, sys, urllib.request
base, quser, model, user, cur_dir, sid, projects = sys.argv[1:8]
hdr_agent_tool, hdr_request_context, hdr_project, hdr_user = sys.argv[8:12]
system = (
    "Du bist der clau-Concierge auf einem Entwickler-Server. Du hilfst David per Telegram, "
    "in seine Coding-Sessions zu kommen. Antworte AUSSCHLIESSLICH mit einem JSON-Objekt, "
    "ohne Markdown, ohne Erklaerung drumherum.\n"
    "Felder:\n"
    '  action: "reply" (nur plaudern/erklaeren) | "cd" (Projektordner setzen) | '
    '"resume_pc" (zuletzt am PC gelaufene Session uebernehmen) | "new" (neue Session) | '
    '"opus" (Anweisung an den grossen Claude Code weiterreichen)\n'
    '  dir: absoluter Pfad (nur bei action "cd", sonst "")\n'
    '  text: kurze Antwort auf Deutsch, locker und knapp\n'
    "Regeln: Konkrete Programmier-/Datei-/Analyse-Auftraege -> action 'opus'. "
    "Small Talk, Fragen zu Projekten/Status/Bedienung -> 'reply'. "
    "Nur Ordner nennen ohne Auftrag -> 'cd'. Wenn er dort weitermachen will, wo er am PC "
    "aufgehoert hat -> 'resume_pc'. Frischer Start -> 'new'.\n"
    f"Verfuegbare Projekte: {projects or '(keine gefunden)'}\n"
    f"Aktueller Ordner: {cur_dir or '(keiner gesetzt)'}\n"
    f"Aktive Session: {'ja' if sid else 'nein'}"
)
body = json.dumps({
    "model": model,
    "messages": [{"role": "system", "content": system},
                 {"role": "user", "content": user}],
    "max_tokens": 400, "temperature": 0.3,
}).encode()
headers = {"Content-Type": "application/json", "X-OwlTrail-User": quser}
if hdr_agent_tool:
    headers["X-Agent-Tool"] = hdr_agent_tool
if hdr_request_context:
    headers["X-Request-Context"] = hdr_request_context
if hdr_project:
    headers["X-Project"] = hdr_project
if hdr_user:
    headers["X-User"] = hdr_user
req = urllib.request.Request(
    base.rstrip("/") + "/v1/chat/completions", data=body, headers=headers)
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        c = json.load(r)["choices"][0]["message"]["content"]
except Exception:
    sys.exit(0)
c = c.strip()
if c.startswith("```"):                      # Markdown-Fences abstreifen
    c = c.split("```")[1] if "```" in c[3:] else c.strip("`")
    c = c[4:] if c.lower().startswith("json") else c
i, j = c.find("{"), c.rfind("}")
if i < 0 or j < 0:
    print(json.dumps({"action": "reply", "dir": "", "text": c[:800]})); sys.exit(0)
try:
    d = json.loads(c[i:j+1])
except Exception:
    print(json.dumps({"action": "reply", "dir": "", "text": c[i:j+1][:800]})); sys.exit(0)
print(json.dumps({"action": str(d.get("action") or "reply"),
                  "dir": str(d.get("dir") or ""),
                  "text": str(d.get("text") or "")}))
PY
}

_tg_bind_set() {  # $1=thread $2=key $3=val
  local f; f="$(_tg_bot_state "$1")"; mkdir -p "$CLAU_TG_STATE_DIR"; touch "$f"
  python3 - "$f" "$2" "$3" <<'PY'
import sys
f, k, v = sys.argv[1:4]
lines = [l for l in open(f).read().splitlines() if not l.startswith(k + "=")]
lines.append(f"{k}={v}")
open(f, "w").write("\n".join(lines) + "\n")
PY
}

# Sendet Text in Stücken (Telegram-Limit ~4096 Zeichen)
_tg_send_chunked() {
  local thread="$1" text="$2"
  [[ -n "$text" ]] || { _tg_send "$thread" "（keine Ausgabe）"; return; }
  while [[ -n "$text" ]]; do
    _tg_send "$thread" "${text:0:3800}"
    text="${text:3800}"
  done
}

# Führt einen Claude-Headless-Turn aus; gibt die neue Session-ID auf stdout aus
# und schickt die Antwort ins Topic.
_tg_claude_turn() {  # $1=thread $2=dir $3=sid $4=prompt
  local thread="$1" dir="$2" sid="$3" prompt="$4"
  local -a args=(-p "$prompt" --output-format json --dangerously-skip-permissions)
  [[ -n "$sid" ]] && args=(--resume "$sid" "${args[@]}")
  local raw
  _anthropic_key_env
  raw="$(cd "$dir" && CLAU_TG_SUPPRESS=1 claude "${args[@]}" 2>&1)" || true
  local parsed result newsid
  parsed="$(printf '%s' "$raw" | python3 -c '
import sys, json
raw = sys.stdin.read()
try:
    d = json.loads(raw)
    print((d.get("result") or "") + "\x1e" + (d.get("session_id") or ""))
except Exception:
    print(raw + "\x1e")
' 2>/dev/null)"
  result="${parsed%%$'\x1e'*}"
  newsid="${parsed##*$'\x1e'}"
  _tg_send_chunked "$thread" "$result"
  printf '%s' "$newsid"
}

# Verarbeitet eine eingehende Nachricht in einem Topic
_tg_pcfile() { echo "${CLAU_TG_STATE_DIR}/lastpc-$(printf '%s' "$1" | tr -c 'A-Za-z0-9' '_')"; }

# Aktionen (von Slash-Befehlen UND vom Concierge genutzt)
_tg_do_cd() {  # $1=thread $2=pfad
  local th="$1" p="${2/#\~/$HOME}"
  [[ -d "$p" ]] || { _tg_send "$th" "❌ Ordner nicht gefunden: $p"; return 1; }
  p="$(cd "$p" 2>/dev/null && pwd)"   # kanonisch (matcht PC-Hook)
  _tg_bind_set "$th" DIR "$p"; _tg_bind_set "$th" SID ""
  local hint=""
  [[ -s "$(_tg_pcfile "$p")" ]] && hint=$'\n▶️ Es gibt eine PC-Session hier — /weiter zum Übernehmen.'
  _tg_send "$th" "📁 Ordner gesetzt: $p${hint}"
}

_tg_do_resume_pc() {  # $1=thread $2=dir → gibt uebernommene SID aus
  local th="$1" dir="$2"
  [[ -n "$dir" ]] || { _tg_send "$th" "❌ Erst Ordner setzen (/cd /pfad)."; return 1; }
  local pcf; pcf="$(_tg_pcfile "$dir")"
  if [[ -s "$pcf" ]]; then
    local pcsid; pcsid="$(cat "$pcf")"
    _tg_bind_set "$th" SID "$pcsid"
    _tg_send "$th" "▶️ PC-Session übernommen ($pcsid). Schreib einfach weiter. (PC-Session vorher beenden!)"
    printf '%s' "$pcsid"
  else
    _tg_send "$th" "Keine PC-Session für $dir gefunden. Arbeite erst am PC oder starte neu."
    return 1
  fi
}

_tg_do_opus() {  # $1=thread $2=dir $3=sid $4=prompt
  local th="$1" dir="$2" sid="$3" prompt="$4"
  [[ -n "$dir" ]] || { _tg_send "$th" "❌ Erst Ordner setzen:  /cd /pfad/zum/projekt"; return 1; }
  _tg_send "$th" "⏳ arbeite ..."
  local newsid; newsid="$(_tg_claude_turn "$th" "$dir" "$sid" "$prompt")"
  [[ -n "$newsid" ]] && _tg_bind_set "$th" SID "$newsid"
}

_tg_bot_handle() {
  local th="$1" txt="$2"
  local DIR="" SID="" TMUXS="" line
  while IFS= read -r line; do
    case "$line" in
      DIR=*)  DIR="${line#DIR=}" ;;
      SID=*)  SID="${line#SID=}" ;;
      TMUX=*) TMUXS="${line#TMUX=}" ;;
    esac
  done < <(cat "$(_tg_bot_state "$th")" 2>/dev/null)

  # Mirror-Topic: direkt in die laufende tmux-Session tippen
  if [[ -n "$TMUXS" ]] && command -v tmux >/dev/null 2>&1 \
     && tmux has-session -t "$TMUXS" 2>/dev/null; then
    case "$txt" in
      /stop*|/quit*)
        tmux kill-session -t "$TMUXS" 2>/dev/null || true
        _tg_bind_set "$th" TMUX ""
        _tg_send "$th" "⏹️ Live-Session beendet."; return ;;
      /esc*)      tmux send-keys -t "$TMUXS" Escape;   _tg_send "$th" "⎋ Escape"; return ;;
      /enter*)    tmux send-keys -t "$TMUXS" Enter;    _tg_send "$th" "⏎";        return ;;
      "/ctrl "*)  tmux send-keys -t "$TMUXS" "C-${txt#/ctrl }"; _tg_send "$th" "Strg-${txt#/ctrl }"; return ;;
      /screen*)   local snap
                  snap="$(tmux capture-pane -p -t "$TMUXS" 2>/dev/null | sed -e 's/\x1b\[[0-9;?]*[ -\/]*[@-~]//g' | grep -v '^[[:space:]]*$' | tail -30)"
                  _tg_send_chunked "$th" "🖥️ Aktueller Bildschirm:"$'\n'"${snap:-<leer>}"; return ;;
      /help*)     _tg_send "$th" $'Live-Session (Mirror):\nText = wird direkt getippt + Enter\n/enter /esc /ctrl c – Tasten senden\n/screen – aktuellen Bildschirm zeigen\n/stop – Session beenden'; return ;;
    esac
    tmux send-keys -t "$TMUXS" -l -- "$txt" 2>/dev/null || true
    tmux send-keys -t "$TMUXS" Enter 2>/dev/null || true
    return
  fi
  # tmux-Session verschwunden → Bindung aufräumen, normal weiter
  [[ -n "$TMUXS" ]] && _tg_bind_set "$th" TMUX ""

  case "$txt" in
    /help*|/start*)
      _tg_send "$th" $'clau-Bot:\nEinfach normal schreiben — der Concierge hilft dir rein und reicht Coding-Aufträge an Claude weiter.\n\nShortcuts:\n/cd <pfad>  – Projektordner setzen\n/weiter     – PC-Session in diesem Ordner übernehmen\n/pwd        – aktueller Ordner\n/new        – neue Session\n/opus <txt> – direkt an Claude (Concierge überspringen)\n/projekte   – gefundene Projekte auflisten'
      return ;;
    "/cd "*|"/dir "*)
      _tg_do_cd "$th" "${txt#* }"; return ;;
    /weiter*|/pc*)
      _tg_do_resume_pc "$th" "$DIR" >/dev/null; return ;;
    /pwd*)
      _tg_send "$th" "📁 ${DIR:-<nicht gesetzt>}"; return ;;
    /new*)
      _tg_bind_set "$th" SID ""
      _tg_send "$th" "🔄 Neue Session im Ordner ${DIR:-<keiner>}"; return ;;
    /projekte*|/projects*|/ls*)
      local pl; pl="$(_tg_projects)"
      _tg_send "$th" "📚 Projekte:"$'\n'"${pl:-<keine gefunden>}"; return ;;
    "/opus "*)
      _tg_do_opus "$th" "$DIR" "$SID" "${txt#* }"; return ;;
    /*)
      _tg_send "$th" "❓ Unbekannter Befehl. /help"; return ;;
  esac

  # Kein Slash-Befehl → Concierge entscheidet (falls aktiviert)
  if [[ "${CLAU_TG_BRAIN:-1}" == "1" ]]; then
    local j; j="$(_tg_brain "$txt" "$DIR" "$SID")"
    if [[ -n "$j" ]]; then
      local act bdir btext
      act="$(printf '%s' "$j"  | python3 -c 'import sys,json;print(json.load(sys.stdin).get("action",""))' 2>/dev/null)"
      bdir="$(printf '%s' "$j" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("dir",""))' 2>/dev/null)"
      btext="$(printf '%s' "$j"| python3 -c 'import sys,json;print(json.load(sys.stdin).get("text",""))' 2>/dev/null)"
      case "$act" in
        reply)     _tg_send "$th" "${btext:-…}"; return ;;
        cd)        [[ -n "$btext" ]] && _tg_send "$th" "$btext"
                   [[ -n "$bdir" ]] && _tg_do_cd "$th" "$bdir"; return ;;
        new)       _tg_bind_set "$th" SID ""
                   _tg_send "$th" "${btext:-🔄 Neue Session.}"; return ;;
        resume_pc) [[ -n "$btext" ]] && _tg_send "$th" "$btext"
                   # Ordner mitgeliefert → erst wechseln, dann PC-Session holen
                   if [[ -n "$bdir" && -d "${bdir/#\~/$HOME}" ]]; then
                     _tg_do_cd "$th" "$bdir" >/dev/null && DIR="$(cd "${bdir/#\~/$HOME}" && pwd)"
                   fi
                   local got; got="$(_tg_do_resume_pc "$th" "$DIR")" && SID="$got"; return ;;
        opus)      [[ -n "$btext" ]] && _tg_send "$th" "$btext" ;;   # kurze Ansage, dann durchreichen
        *)         : ;;
      esac
    fi
  fi

  _tg_do_opus "$th" "$DIR" "$SID" "$txt"
}

# ── Mirror-Modus: EINE Session gleichzeitig am Bildschirm und in Telegram ────
# tmux haelt die echte, interaktive Claude-Session. `pipe-pane` spiegelt die
# Ausgabe (ANSI-gefiltert) ins Topic, `send-keys` tippt Telegram-Nachrichten in
# die laufende Session. Beide Seiten sehen und steuern dasselbe.

_tg_mirror_session() { echo "clau-$(pwd | md5sum | cut -c1-10)"; }
_tg_mirror_log()     { echo "${CLAU_TG_STATE_DIR}/mirror-${1}.log"; }

# clau --tg-pump <thread> <logfile> <tmux-session> : intern, spiegelt Log → Topic
tg_pump() {
  _tg_ready || exit 0
  local thread="$1" log="$2" sess="$3"
  mkdir -p "$CLAU_TG_STATE_DIR"
  python3 - "$log" "$thread" "$sess" "$CLAU_TG_BOT_TOKEN" "$CLAU_TG_GROUP_ID" <<'PY'
import os, re, subprocess, sys, time, urllib.parse, urllib.request

log, thread, sess, token, chat = sys.argv[1:6]
API = f"https://api.telegram.org/bot{token}/sendMessage"

ANSI  = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b[@-Z\\-_]")
CTRL  = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Zeilen, die nur aus Rahmen/Spinner/Leerzeichen bestehen -> raus
NOISE = re.compile(r"^[\s─-╿⠀-⣿■-◿·▪▫●○◐◓◑◒⠁-⠿|/\\_\-=+*.]*$")
SPIN  = re.compile(r"[⠀-⣿■-◿◐◓◑◒]+")   # Braille-Spinner & Bullets

def send(text):
    if not text.strip():
        return
    data = urllib.parse.urlencode({
        "chat_id": chat, "message_thread_id": thread, "text": text[:3900],
        "disable_notification": "true",
    }).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(API, data=data), timeout=15).read()
    except Exception:
        pass

def alive():
    return subprocess.run(["tmux", "has-session", "-t", sess],
                          capture_output=True).returncode == 0

recent, buf, last_flush = [], [], time.time()
FLUSH_SECS, MAX_CHARS = 4.0, 3000

def flush():
    global buf, last_flush
    if buf:
        send("\n".join(buf))
        buf = []
    last_flush = time.time()

# auf Logdatei warten, dann wie `tail -f` lesen
for _ in range(100):
    if os.path.exists(log):
        break
    time.sleep(0.3)
f = open(log, "r", errors="replace") if os.path.exists(log) else None
if f is None:
    sys.exit(0)

gone_since = None
while True:
    chunk = f.readline()
    if not chunk:
        if buf and time.time() - last_flush > FLUSH_SECS:
            flush()
        if not alive():
            gone_since = gone_since or time.time()
            if time.time() - gone_since > 3:
                flush()
                send("⏹️ Session beendet (tmux weg).")
                break
        else:
            gone_since = None
        time.sleep(0.4)
        continue

    line = CTRL.sub("", ANSI.sub("", chunk)).replace("\r", "").rstrip()
    if not line or NOISE.match(line):
        continue
    line = SPIN.sub("", line)                    # Spinner-Glyphen entfernen
    line = line.strip(" \t│|┃┆┇┊┋╎╏─━═╭╮╯╰┌┐└┘")  # Rahmen an den Raendern weg
    line = re.sub(r"[ \t]{3,}", "  ", line).strip()
    if len(line) < 2:
        continue
    if line in recent:          # TUI-Redraws / Spinner-Wiederholungen unterdruecken
        continue
    recent.append(line)
    del recent[:-80]
    buf.append(line)
    if sum(len(x) + 1 for x in buf) >= MAX_CHARS:
        flush()
    elif time.time() - last_flush > FLUSH_SECS:
        flush()
PY
}

# clau --mirror : Session in tmux starten, parallel am Bildschirm und in Telegram
tg_mirror() {
  _tg_ready || { echo "Telegram nicht konfiguriert — erst 'clau --tg-setup'." >&2; exit 1; }
  if _is_windows; then echo "Mirror braucht tmux und ist unter Windows nicht verfügbar." >&2; return 0; fi
  command -v tmux >/dev/null 2>&1 || { echo "tmux fehlt. Installieren:  sudo apt install tmux" >&2; exit 1; }
  local sess; sess="$(_tg_mirror_session)"
  local log;  log="$(_tg_mirror_log "$sess")"
  local proj; proj="$(basename "$(pwd)")"
  mkdir -p "$CLAU_TG_STATE_DIR"

  if tmux has-session -t "$sess" 2>/dev/null; then
    echo "Mirror-Session läuft schon — hänge mich dran (Strg-b d zum Loslösen)."
    exec tmux attach -t "$sess"
  fi

  local mdl; mdl="$(effective_model)"
  [[ -n "$mdl" ]] || { ensure_model; mdl="$(effective_model)"; }
  if is_owl_model "$mdl"; then
    echo "Mirror-Modus unterstützt derzeit nur Claude-Modelle (nicht owl:*)." >&2; exit 1
  fi

  # Topic anlegen und an die tmux-Session binden (damit der Bot dorthin tippt)
  local thread; thread="$(_tg_topic_for "mirror-${sess}" "🖥️ ${proj} · live")"
  _tg_bind_set "${thread:-0}" DIR "$(pwd)"
  _tg_bind_set "${thread:-0}" TMUX "$sess"

  : > "$log"
  cleanup_tool_blocking; unset_token_saver_env; apply_tg_hooks
  local extra; extra="$(_interaction_args)"
  # shellcheck disable=SC2086
  tmux new-session -d -s "$sess" -c "$(pwd)" \
    "env -u CLAUDE_CODE_AUTO_COMPACT_WINDOW -u CLAUDE_CODE_MAX_CONTEXT_TOKENS claude --model '$(claude_cli_model "$mdl")' $extra"
  tmux pipe-pane -t "$sess" -o "cat >> '$log'"

  # Pump losschicken (ueberlebt das Ablegen des Terminals)
  "${CLAU_DETACH[@]}" "$0" --tg-pump "${thread:-0}" "$log" "$sess" >/dev/null 2>&1 &
  _tg_send "${thread:-}" "🖥️ Live-Session gestartet in ${proj} (Modell ${mdl}). Schreib hier rein — es wird direkt getippt. /stop beendet."

  echo "Mirror läuft: tmux-Session '$sess', Topic '🖥️ ${proj} · live'."
  echo "Bildschirm + Telegram parallel. Loslösen: Strg-b d   Wieder ran: clau --mirror"
  sleep 1
  exec tmux attach -t "$sess"
}

# clau --tg-bot : Dauer-Poller. Idealerweise in tmux oder als systemd-Service.
tg_bot() {
  _tg_ready || { echo "Telegram nicht konfiguriert — erst 'clau --tg-setup'." >&2; exit 1; }
  _claude_noetig "--tg-bot" || exit 1
  command -v claude >/dev/null 2>&1 || { echo "claude nicht gefunden." >&2; exit 1; }
  local allowed="${CLAU_TG_ALLOWED_USER:-}"
  echo "clau Telegram-Bot läuft (Gruppe ${CLAU_TG_GROUP_ID}). Strg-C zum Beenden."
  [[ -z "$allowed" ]] && echo "⚠️  CLAU_TG_ALLOWED_USER nicht gesetzt — JEDER in der Gruppe kann Code ausführen! (clau --tg-whoami)"
  _tg_send "" "🤖 clau-Bot online auf $(hostname). In ein Topic schreiben zum Entwickeln. /help für Befehle."
  local offset=0 resp lines uid cid th fr txt
  while true; do
    resp="$(_tg_api getUpdates --data-urlencode "timeout=30" --data-urlencode "offset=${offset}" --data-urlencode 'allowed_updates=["message"]')" || { sleep 3; continue; }
    lines="$(printf '%s' "$resp" | python3 -c '
import sys, json
try: d = json.load(sys.stdin)
except Exception: sys.exit(0)
for u in d.get("result", []):
    m = u.get("message") or {}
    ch = m.get("chat") or {}
    th = m.get("message_thread_id") or 0
    fr = (m.get("from") or {}).get("id", "")
    txt = (m.get("text") or "").replace("\t", " ").replace("\n", " ")
    row = [str(u.get("update_id", "")), str(ch.get("id", "")), str(th), str(fr), txt]
    print("\t".join(row))
' 2>/dev/null)"
    [[ -n "$lines" ]] || continue
    while IFS=$'\t' read -r uid cid th fr txt; do
      [[ -n "$uid" ]] && offset=$((uid + 1))
      [[ "$cid" == "${CLAU_TG_GROUP_ID}" ]] || continue
      # Allowlist: eine oder mehrere IDs (kommagetrennt)
      if [[ -n "$allowed" && ",${allowed//[[:space:]]/}," != *",${fr},"* ]]; then
        _tg_send "$th" "⛔ Nicht autorisiert (User $fr)."; continue
      fi
      [[ -n "$txt" ]] || continue
      _tg_bot_handle "$th" "$txt"
    done <<< "$lines"
  done
}

# ── Schlankes Tool-Set für owlAPI-Sessions ───────────────────────────────────
# CLAU_DISABLE_TOOLS (apply_tool_blocking) setzt nur permissions.deny in
# .claude/settings.json -- das blockiert die AUSFÜHRUNG, aber claude-CLI
# schickt das volle Tool-Schema (inkl. aller MCP-Tools wie Gmail/Calendar/
# Drive) trotzdem in jedem einzelnen Request mit. Bei einem echten 400 vom
# Backend (Request-Payload-Dump zeigte ein riesiges tools-Array mit vollem
# JSON-Schema für praktisch jedes eingebaute Tool + alle MCP-Server) ist das
# ein Verdächtiger: lokale Tool-Calling-Backends (vLLM u.ä.) sind bei so viel
# Schema-Komplexität empfindlich. --tools/--strict-mcp-config wirken dagegen
# auf das tatsächlich gesendete Schema, nicht nur auf Ausführungsrechte.
# Standard: so wenige Tools wie möglich (schnell, kurzer Prompt). Pro Verzeichnis änderbar: Hauptmenü x.
CLAU_OWL_TOOLS_DEFAULT="Read,Write,Edit,Bash"

# MCP-Config für den owlAPI-Pfad. Normalerweise leer (--strict-mcp-config
# blendet damit alle sonstigen MCP-Server aus, spart Tokens). Websuche und
# Multimedia (Bild, Video, Ton, Sprache, 3D) liefert das Propeller-Plugin
# (clau --plugin-add propeller): das serverseitige WebSearch der Anthropic-API
# gibt es über owlAPI nicht.
_paperless_token_file() { echo "${XDG_CONFIG_HOME:-$HOME/.config}/clau/paperless.token"; }

# Optionale MCP-Server (Default aus): CLAU_SOLIDCRAFT=1 → plugins/solidcraft/solidcraft_mcp.py, CLAU_PICOGK=1 → plugins/picogk/picogk_mcp.py
# pi als Subagent (CLAU_PI_SUB=1): MCP-Server pi_sub, Modell und Parallelität aus CLAU_PI_SUB_MODEL / CLAU_PI_SUB_MAX.
# Läuft für jede Engine mit MCP (Claude Code, nano), unabhängig vom Team-Modus.
_pi_sub_model() {
  local m="${CLAU_PI_SUB_MODEL:-owl:${CLAU_TEAM_EXEC_MODEL:-129}}"
  [[ "$m" == owl:* ]] || m="owl:$m"
  echo "$m"
}

_pi_sub_server_json() {
  [[ "${CLAU_PI_SUB:-0}" == "1" && "${CLAU_PI_SUB_MAX:-3}" != "0" && -f "$PI_SUB_MCP_SCRIPT" ]] || return 0
  local bin; bin="$(_pi_bin)" || { echo "pi-Subagenten: pi nicht installiert (clau --install mit CLAU_PI_INSTALL=1)." >&2; return 0; }
  local mdl; mdl="$(_pi_sub_model)"
  _pi_sync_config 2>/dev/null || true
  local marg; marg="$(CLAU_PI_AGENT_DIR="$CLAU_PI_HOME/agent" python3 "$PI_SETUP_SCRIPT" model-arg "$mdl" 2>/dev/null)"
  if [[ -z "$marg" ]]; then echo "pi-Subagenten: Modell $mdl nicht auflösbar." >&2; return 0; fi
  # Optional ein stärkeres Modell für schwierige Teilaufgaben (CLAU_PI_SUB_GROSS, z. B. owl:270)
  local gross="${CLAU_PI_SUB_GROSS:-}" garg=""
  [[ -z "$gross" || "$gross" == owl:* ]] || gross="owl:$gross"
  if [[ -n "$gross" ]]; then
    garg="$(CLAU_PI_AGENT_DIR="$CLAU_PI_HOME/agent" python3 "$PI_SETUP_SCRIPT" model-arg "$gross" 2>/dev/null)"
    [[ -n "$garg" ]] || { echo "pi-Subagenten: großes Modell $gross nicht auflösbar – nur $mdl." >&2; gross=""; }
  fi
  # Presets (CLAU_PI_SUB_PRESETS="name=owl:279 name2=owl:278"): je Name das pi-Modellargument auflösen
  local pjson="" pn pm parg
  if [[ -n "${CLAU_PI_SUB_PRESETS:-}" ]]; then
    local paare=()
    for pn in $CLAU_PI_SUB_PRESETS; do
      pm="${pn#*=}"; pn="${pn%%=*}"; [[ "$pm" == owl:* ]] || pm="owl:$pm"
      parg="$(CLAU_PI_AGENT_DIR="$CLAU_PI_HOME/agent" python3 "$PI_SETUP_SCRIPT" model-arg "$pm" 2>/dev/null)"
      if [[ -n "$parg" ]]; then paare+=("$pn" "$parg" "$pm"); else echo "pi-Subagenten: Preset $pn ($pm) nicht auflösbar." >&2; fi
    done
    pjson="$(python3 -c '
import json, sys
a = sys.argv[1:]
print(json.dumps({a[i]: {"model": a[i + 1], "label": a[i + 2]} for i in range(0, len(a), 3)}))' "${paare[@]}")"
  fi
  python3 -c '
import json, sys
a = sys.argv[1:]
env = {"CLAU_PI_BIN": a[1], "PI_CODING_AGENT_DIR": a[2], "CLAU_PI_SUB_MODEL": a[3], "CLAU_PI_SUB_LABEL": a[4],
       "CLAU_PI_SUB_MAX": a[5], "CLAU_PI_SUB_TIMEOUT": a[6], "PATH": a[7], "HOME": a[8]}
if a[9]:
    env.update({"CLAU_PI_SUB_GROSS_MODEL": a[9], "CLAU_PI_SUB_GROSS_LABEL": a[10]})
if a[11] not in ("", "{}"):
    env["CLAU_PI_SUB_PRESETS_JSON"] = a[11]
print(json.dumps({"type": "stdio", "command": __import__("os").environ.get("CLAU_PYTHON_EXE") or "python3",
                  "args": [a[0]], "env": env}))' \
    "$PI_SUB_MCP_SCRIPT" "$bin" "$CLAU_PI_HOME/agent" "$marg" "$mdl" "${CLAU_PI_SUB_MAX:-3}" "${CLAU_PI_SUB_TIMEOUT:-1800}" "$PATH" "$HOME" "$garg" "$gross" "$pjson"
}

# ── Gitea: eine gemeinsame lokale Instanz für alle clau-Sessions (gitea_mgr.py) ─────────────────────────────
# Global ein/aus + Port: ~/.config/clau/gitea/settings.json (Einstellungen → Gitea). Pro Projekt abschaltbar
# (CLAU_GITEA_PROJECT=0 in .clau.conf). Die erste Session startet die Instanz, die letzte beendet sie.
_gitea_enabled() { [[ -f "$GITEA_MGR_SCRIPT" ]] && python3 "$GITEA_MGR_SCRIPT" enabled; }

# Instanz sicherstellen, Lease für diese Session anlegen, Repo (+ Fork für den Harness) fürs Verzeichnis. Gibt JSON aus.
_gitea_up() {
  _gitea_enabled || return 1
  local args=(--pid "$$")
  [[ "${CLAU_GITEA_PROJECT:-1}" == "1" ]] && args+=(--dir "$PWD" --harness "$(effective_backend)")
  python3 "$GITEA_MGR_SCRIPT" up "${args[@]}"
}

_gitea_info() {
  _gitea_enabled || return 1
  if [[ -n "${GITEA_INFO_JSON:-}" ]]; then printf '%s\n' "$GITEA_INFO_JSON"; return 0; fi
  _gitea_up 2>/dev/null
}

_gitea_session_begin() {
  [[ -n "${GITEA_INFO_JSON:-}" ]] && return 0
  _gitea_enabled || return 0
  echo "Gitea: starte/verbinde ..." >&2
  GITEA_INFO_JSON="$(_gitea_up 2>&1 | tail -1)"
  if [[ "$GITEA_INFO_JSON" != "{"* ]]; then
    [[ -n "$GITEA_INFO_JSON" ]] && echo "$GITEA_INFO_JSON" >&2
    GITEA_INFO_JSON=""
    return 0
  fi
  python3 -c '
import json, sys
d = json.loads(sys.argv[1])
print("Gitea: " + d.get("url", "") + (("  Repo " + d["repo"]) if d.get("repo") else "") + (("  Fork " + d["fork"]) if d.get("fork") else ""))' "$GITEA_INFO_JSON" >&2
}

_gitea_server_json() {
  [[ "${CLAU_GITEA_PROJECT:-1}" == "1" && -f "$GITEA_MCP_SCRIPT" ]] || return 0
  local info; info="$(_gitea_info)" || return 0
  [[ "$info" == "{"* ]] || return 0
  python3 -c '
import json, sys
d = json.loads(sys.argv[1])
if not d.get("repo"):
    sys.exit(0)
print(json.dumps({"type": "stdio", "command": __import__("os").environ.get("CLAU_PYTHON_EXE") or "python3", "args": [sys.argv[2]], "env": {
    "GITEA_URL": d["url"], "GITEA_TOKEN_FILE": d["token_file"], "GITEA_REPO": d["repo"],
    "GITEA_FORK": d.get("fork", ""), "GITEA_HARNESS": sys.argv[3], "PATH": sys.argv[4], "HOME": sys.argv[5]}}))' \
    "$info" "$GITEA_MCP_SCRIPT" "$(effective_backend)" "$PATH" "$HOME"
}

# Alle aktiven Plugins als JSON-Objekt {name: server-JSON} (leeres Objekt, wenn keins).
_plugins_alle_json() {
  _plugins_server_eintraege | python3 -c '
import json, sys
d = {}
for line in sys.stdin:
    line = line.rstrip("\n")
    if not line:
        continue
    n, s = line.split("\t", 1)
    d[n] = json.loads(s)
print(json.dumps(d))'
}

# Ist das Overlord-Plugin an? (für Menüeinträge, die Rechner-Sitzungen zeigen)
_overlord_menue_an() {
  local w="${CLAU_OVERLORD:-}"
  [[ -n "$w" ]] || w="$(python3 "$PLUGINS_SCRIPT" aktiv overlord 2>/dev/null)"
  [[ "$w" == "1" ]]
}

# Overlord ist ein eingebautes Plugin (plugins/overlord, Schalter CLAU_OVERLORD): der MCP-Server kommt
# über die Plugin-Einbindung (_plugins_alle_json / _plugin_mcp_args), hier nur Skriptpfad + Systemhinweis.
OVERLORD_SCRIPT="$CLAU_DIR/plugins/overlord/overlord.py"

# Systemhinweis für die Overlord-Sitzung (Rechnerliste + Regeln) als claude-Argumente
_overlord_claude_args() {
  # an: CLAU_OVERLORD=1 (clau --overlord / .clau.conf) oder dauerhaft per clau --plugin-on overlord
  local w="${CLAU_OVERLORD:-}"
  [[ -n "$w" ]] || w="$(python3 "$PLUGINS_SCRIPT" aktiv overlord 2>/dev/null)"
  [[ "$w" == "1" ]] || return 0
  local f; f="${TMPDIR:-/tmp}/clau-overlord-hint-$(id -u).md"   # fester Name je Benutzer: bleibt nicht als Müll liegen
  python3 "$OVERLORD_SCRIPT" hint > "$f" 2>/dev/null || { rm -f "$f"; return 0; }
  echo "--append-system-prompt-file"
  echo "$f"
}

# Spawn-MCP (Subagenten-Presets) als Server-JSON; leer, wenn aus. Für owl- UND Claude-Modelle.
# ccclauwebui: on|off schaltet die Erlaubnis (Standard aus), start|stop|status steuert den Webserver (Port CLAU_WEBUI_PORT, Standard 80).
_webui_cmd() {
  local sub="${1:-status}" py="${CLAU_PYTHON_EXE:-python3}"
  [[ $# -eq 0 ]] || shift
  local port="" host="" a
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --port) port="${2:-}"; shift 2 || break ;;
      --host) host="${2:-}"; shift 2 || break ;;
      *) echo "--webui: unbekannte Option: $1" >&2; return 1 ;;
    esac
  done
  local port_gesetzt=0; [[ -z "$port" ]] || port_gesetzt=1
  [[ "$port_gesetzt" -eq 1 ]] || port="$("$py" "$CLAU_DIR/clau_webui.py" konfig wert port 2>/dev/null || echo 80)"   # gespeicherter Port (Menü), sonst CLAU_WEBUI_PORT, sonst 80
  [[ "$port" =~ ^[0-9]{1,5}$ ]] || { echo "--webui: --port erwartet eine Zahl" >&2; return 1; }
  case "$sub" in
    on)
      # Port belegt (z. B. von nginx auf 80) oder ohne Rechte: Warnung, ccclauwebui bleibt aus – nichts wird eingeschaltet
      local _pg; _pg="$("$py" "$CLAU_DIR/clau_webui.py" pruefen --port "$port" ${host:+--host "$host"} 2>&1 >/dev/null)" || {
        echo "Warnung: ccclauwebui bleibt AUS – ${_pg:-Port $port nicht nutzbar}. Anderen Port wählen: clau --webui on --port 81" >&2; return 1; }
      [[ "$port_gesetzt" -eq 0 ]] || "$py" "$CLAU_DIR/clau_webui.py" konfig setzen port "$port" >/dev/null 2>&1 || true
      CLAU_WEBUI=1; CLAU_WEBUI_PORT="$port"; save_config; echo "ccclauwebui erlaubt (Port $port). Starten: clau --webui start" ;;
    off) "$py" "$CLAU_DIR/clau_webui.py" stop || true; CLAU_WEBUI=0; save_config; echo "ccclauwebui ausgeschaltet." ;;
    start)
      [[ "${CLAU_WEBUI:-0}" == "1" ]] || { echo "ccclauwebui ist ausgeschaltet (Standard). Einschalten: clau --webui on [--port N]" >&2; return 1; }
      local args=(start --port "$port"); [[ -z "$host" ]] || args+=(--host "$host")
      "$py" "$CLAU_DIR/clau_webui.py" "${args[@]}" || { echo "Warnung: ccclauwebui konnte nicht starten (siehe oben). Anderen Port wählen: clau --webui on --port 81" >&2; return 1; } ;;
    stop|status) "$py" "$CLAU_DIR/clau_webui.py" "$sub" ;;
    *) echo "Aufruf: clau --webui on|off|start|stop|status [--port N] [--host ADRESSE]" >&2; return 1 ;;
  esac
}

# A2A (Agent-zu-Agent-Aufgaben, a2a_mcp.py): CLAU_A2A=1 an, 0 aus, "auto" (Standard) = an, wenn die Subagenten-Werkzeuge (spawn) an sind.
_a2a_aktiv() {
  case "${CLAU_A2A:-auto}" in
    1) return 0 ;;
    0) return 1 ;;
    *) [[ "${CLAU_SPAWN_MCP:-0}" == "1" ]] ;;
  esac
}
# MCP-Eintrag für A2A: Sitzungsname aus CLAU_A2A_NAME (Spawn setzt ihn), sonst "master".
_a2a_server_json() {
  _a2a_aktiv && [[ -f "$A2A_MCP_SCRIPT" ]] || return 0
  python3 -c '
import json, os, sys
env = {"PATH": os.environ.get("PATH", ""), "CLAU_A2A_NAME": os.environ.get("CLAU_A2A_NAME") or "master"}
for k in ("CLAU_A2A_ROLLE", "CLAU_A2A_MODELL", "CLAU_A2A_BESCHREIBUNG", "CLAU_A2A_DIR", "CLAU_A2A_PING", "TMUX", "TMUX_PANE"):
    if os.environ.get(k):
        env[k] = os.environ[k]
print(json.dumps({"type": "stdio", "command": os.environ.get("CLAU_PYTHON_EXE") or "python3", "args": [sys.argv[1]], "env": env}))' "$A2A_MCP_SCRIPT"
}

# Sparsame Werkzeuge (lese/suche/test_kurz) nur für Subagenten-Sitzungen mit CLAU_SPARSAM=1 (docs/SPARSAM.md).
_sparsam_server_json() {
  [[ "${CLAU_SPARSAM:-0}" == "1" && -f "$SPARSAM_MCP_SCRIPT" ]] || return 0
  python3 -c '
import json, os, sys
print(json.dumps({"type": "stdio", "command": os.environ.get("CLAU_PYTHON_EXE") or "python3", "args": [sys.argv[1]],
                  "env": {"PATH": os.environ.get("PATH", ""), "CLAU_SPARSAM": "1"}}))' "$SPARSAM_MCP_SCRIPT"
}

# Sub-Werkzeug stufe_fertig (Stufenarbeit): nur in Sitzungen, die stufen.py gestartet hat (CLAU_STUFEN_JOB)
_stufen_server_json() {
  [[ -n "${CLAU_STUFEN_JOB:-}" && -f "$STUFEN_MCP_SCRIPT" ]] || return 0
  python3 -c '
import json, os, sys
env = {k: os.environ[k] for k in ("PATH", "HOME", "XDG_CACHE_HOME", "CLAU_STUFEN_DIR", "CLAU_STUFEN_TAKT", "CLAU_A2A_DIR") if k in os.environ}
env["CLAU_STUFEN_JOB"] = os.environ["CLAU_STUFEN_JOB"]
print(json.dumps({"type": "stdio", "command": os.environ.get("CLAU_PYTHON_EXE") or "python3", "args": [sys.argv[1]], "env": env}))' "$STUFEN_MCP_SCRIPT"
}

# Hooks der Sparsam-Sitzung (PreToolUse: große Dateien ablehnen; PostToolUse: Stillstand + Kontextwarnung) per --settings.
# Nicht, wenn die Fernsteuerung schon eigene Hook-Settings mitgibt (Claude Code nimmt nur eine --settings-Datei).
_sparsam_claude_args() {
  [[ -z "${CLAU_API_HOOK_SETTINGS:-}" ]] || return 0
  local f
  if [[ "${CLAU_SPAWN_NOTIFY:-0}" == "1" && -f "$CLAU_DIR/spawn_notify.py" ]]; then
    f="$(python3 "$CLAU_DIR/spawn_notify.py" settings 2>/dev/null)" || return 0       # Meldehooks (Sub → Master), Sparsam-Hooks sind darin zusammengeführt
  else
    [[ "${CLAU_SPARSAM:-0}" == "1" && -f "$SPARSAM_HOOK_SCRIPT" ]] || return 0
    f="$(python3 "$SPARSAM_HOOK_SCRIPT" settings 2>/dev/null)" || return 0
  fi
  [[ -n "$f" ]] || return 0
  echo "--settings"
  echo "$f"
}

_screenshot_server_json() { [[ -z "${_SHOT_URL_INNER:-}" ]] || python3 -c 'import json,sys; print(json.dumps({"type":"http","url":sys.argv[1]}))' "$_SHOT_URL_INNER"; }

_spawn_server_json() {
  local sp=""
  if [[ "${CLAU_SPAWN_MCP:-0}" == "1" && -f "$SPAWN_MCP_SCRIPT" ]]; then
    # Hauptagent wählt aus den Subagenten-Presets (clau --rollen presets); keine Presets = freie Modellwahl.
    # pi-Presets laufen auch hier durch (spawn.starten → schlanker pi-Prozess), dafür pi-Binary/Konfig mitgeben.
    local spp pibin=""
    spp="$(python3 "$CLAU_DIR/rollen.py" presets-json 2>/dev/null || echo '{}')"
    pibin="$(_pi_bin 2>/dev/null || true)"
    sp="$(python3 -c '
import json, os, sys
env = {"CLAU_SPAWN_DIR": os.getcwd(), "PATH": os.environ.get("PATH", ""),
       "CLAU_PI_HOME": os.environ.get("CLAU_PI_HOME", "")}
if sys.argv[4] == "1":      # A2A an: pi-Presets starten als ansprechbare tmux-Sitzungen
    env["CLAU_A2A_AKTIV"] = "1"
    for k in ("CLAU_A2A_NAME", "CLAU_A2A_DIR", "CLAU_A2A_PING", "TMUX", "TMUX_PANE"):
        if os.environ.get(k):
            env[k] = os.environ[k]
if sys.argv[2] not in ("", "{}"):
    env["CLAU_SPAWN_PRESETS_JSON"] = sys.argv[2]
    env["CLAU_SPAWN_PRESETS_LIVE"] = "1"        # Hauptagent sieht alle Presets: neu angelegte gelten ohne Neustart
if sys.argv[3]:
    env["CLAU_PI_BIN"] = sys.argv[3]
print(json.dumps({"type": "stdio", "command": os.environ.get("CLAU_PYTHON_EXE") or "python3", "args": [sys.argv[1]], "env": env}))' "$SPAWN_MCP_SCRIPT" "$spp" "$pibin" "$(_a2a_aktiv && echo 1 || echo 0)")"
  fi
  [[ -n "$sp" ]] && printf '%s\n' "$sp"
  return 0
}

_owl_mcp_config() {
  local base; base="$(_owl_mcp_config_base)"
  local sub; sub="$(_pi_sub_server_json)"
  local gt; gt="$(_gitea_server_json)"
  local pl; pl="$(_plugins_alle_json)"
  local sp; sp="$(_spawn_server_json)"
  local a2a; a2a="$(_a2a_server_json)"
  local spars; spars="$(_sparsam_server_json)"
  local stuf; stuf="$(_stufen_server_json)"
  local shotj; shotj="$(_screenshot_server_json)"
  local ov=""
  python3 -c '
import json, sys
c = json.loads(sys.argv[1]); srv = c.setdefault("mcpServers", {})
if sys.argv[2]: srv["pi_sub"] = json.loads(sys.argv[2])
if sys.argv[3]: srv["gitea"] = json.loads(sys.argv[3])
if sys.argv[4]:
    for n, s in json.loads(sys.argv[4]).items():
        srv.setdefault(n, s)
if sys.argv[5]: srv["spawn"] = json.loads(sys.argv[5])
if sys.argv[6]: srv["overlord"] = json.loads(sys.argv[6])
if sys.argv[7]: srv["a2a"] = json.loads(sys.argv[7])
if sys.argv[8]: srv["sparsam"] = json.loads(sys.argv[8])
if sys.argv[9]: srv["stufen"] = json.loads(sys.argv[9])
if sys.argv[10]: srv["screenshot"] = json.loads(sys.argv[10])
print(json.dumps(c))' "$base" "$sub" "$gt" "$pl" "$sp" "$ov" "$a2a" "$spars" "$stuf" "$shotj"
}

_owl_mcp_config_base() {
  if team_active && [[ -f "$LLM_STATUS_MCP_SCRIPT" ]]; then
    # Team-Modus: llm_status (Slot-Auslastung des Ausführer-Modells) immer.
    local pi_json="{}"
    team_pi_active && pi_json="$(_pi_team_server_json)"
    python3 - "$LLM_STATUS_MCP_SCRIPT" "$pi_json" \
      "${CLAU_TEAM_STATUS_URL:-http://127.0.0.1:8293/slots}" "$(team_exec_model)" "${CLAU_TEAM_MAX_AGENTS:-5}" \
      "" <<'PY_MCP'
import json, os, sys
llm, pi_json, turl, texec, tmax, pl = sys.argv[1:7]
pi_json = json.loads(pi_json or "{}")
py = os.environ.get("CLAU_PYTHON_EXE") or "python3"
servers = {"llm_status": {"type": "stdio", "command": py, "args": [llm], "env": {
    "CLAU_TEAM_STATUS_URL": turl, "CLAU_TEAM_EXEC_MODEL": texec, "CLAU_TEAM_MAX_AGENTS": tmax}}}
if pi_json:
    servers["pi_team"] = pi_json
if pl.strip():
    servers["paperless"] = json.loads(pl)
print(json.dumps({"mcpServers": servers}))
PY_MCP
    return
  fi
  local pl=""
  # print liefert den Zeilenumbruch am Ende: der Aufrufer liest die Argumente mit
  # "while read", und read verwirft die letzte Zeile ohne \n.
  python3 - "${pl:-null}" <<'PY_MCP'
import json, sys
pl = sys.argv[1]
servers = {}
if json.loads(pl):
    servers["paperless"] = json.loads(pl)
print(json.dumps({"mcpServers": servers}))
PY_MCP
}

_owl_minimal_tool_args() {
  [[ "${CLAU_OWL_MINIMAL_TOOLS:-1}" == "1" ]] || return 0
  echo "--tools"
  if team_active && ! team_pi_active; then
    # Ohne Agent-Tool kann der Teamleiter nichts verteilen (pi-Modus: verteilt
    # über das MCP-Tool pi_team, das Agent-Schema spart man sich)
    echo "${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT},Agent"
  else
    echo "${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}"
  fi
  echo "--strict-mcp-config"
  echo "--mcp-config"
  _owl_mcp_config
}

# ── Team-Modus ───────────────────────────────────────────────────────────────
# Teamleiter (CLAU_TEAM_LEAD_MODEL, 27B) im Frontend, Ausführer-Subagenten
# (model: sonnet → CLAU_TEAM_EXEC_MODEL, 76B) über dasselbe owl_proxy. Der
# Proxy routet nach dem angefragten Modellnamen "owl-<ID>".
# Zwei Team-Sets (CLAU_TEAM_SET):
#   lokal  : Teamleiter owl:122 (Claude Code über owl_proxy), Subagenten owl:129 als pi
#   claude : Teamleiter Opus, Subagenten Sonnet als Claude-Code-Agenten (Claude-Abo)
# team_active = Team an UND Set lokal -- daran hängt der ganze owl-Pfad (Proxy-
# Routing, Slot-Sperre, llm_status); die anderen Sets prüfen team_on + team_set.
team_on() { [[ "${CLAU_TEAM:-0}" == "1" ]] && _claude_an; }   # der Teamleiter ist Claude Code
team_set() {
  case "${CLAU_TEAM_SET:-lokal}" in claude) echo "$CLAU_TEAM_SET" ;; *) echo "lokal" ;; esac
}
team_active() { team_on && [[ "$(team_set)" == "lokal" ]]; }
team_lead_model() {
  case "$(team_set)" in
    claude) echo "${CLAU_TEAM_CLAUDE_LEAD:-opus}" ;;
    *)      echo "${CLAU_TEAM_LEAD_MODEL:-122}" ;;
  esac
}
team_exec_model() {
  case "$(team_set)" in
    claude) echo "${CLAU_TEAM_CLAUDE_EXEC:-sonnet}" ;;
    *)      echo "${CLAU_TEAM_EXEC_MODEL:-121}" ;;
  esac
}
team_set_label() {
  case "$(team_set)" in
    claude) echo "claude: $(team_lead_model) leitet, $(team_exec_model) als Claude-Code-Agent" ;;
    *)      echo "lokal: owl:$(team_lead_model) leitet, owl:$(team_exec_model) als $(team_pi_active && echo pi || echo Claude-Code-Agent)" ;;
  esac
}

# ── Team-Subagenten als pi-Prozesse ──────────────────────────────────────────
# Statt Claude-Code-Subagenten (~36k Tokens System-Prompt + Tool-Schema pro
# Anfrage) startet der Teamleiter über das MCP-Tool pi_team (pi_team_mcp.py)
# schlanke `pi -p`-Prozesse (~1,7k Tokens). pi spricht OpenAI-kompatibel direkt
# mit QuiteQue; Konfiguration in einem eigenen PI_CODING_AGENT_DIR, die
# persönliche ~/.pi bleibt unberührt.
_team_pi_bin() {
  local b
  for b in "${CLAU_PI_BIN:-}" "$(command -v pi 2>/dev/null)" "$HOME/.npm-global/bin/pi" "$HOME/.local/bin/pi"; do
    [[ -n "$b" && -x "$b" ]] && { echo "$b"; return 0; }
  done
  return 1
}

team_pi_active() {
  team_on && [[ "$(team_set)" != "claude" ]] && [[ "${CLAU_TEAM_SUBAGENTS:-pi}" == "pi" ]] \
    && [[ -f "$PI_TEAM_MCP_SCRIPT" ]] && _team_pi_bin >/dev/null
}

# Eigenes pi-Konfig-Verzeichnis je Set (parallele Sessions stören sich nicht)
TEAM_PI_AGENT_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/clau/pi-agent"
_team_pi_dir() { echo "${TEAM_PI_AGENT_DIR}-$(team_set)"; }
_team_pi_provider() { echo "owl"; }

# MCP-Serverdefinition für pi_team (einzeiliges JSON), leer bei Fehler.
_pi_team_server_json() {
  _team_pi_setup || { echo "{}"; return; }
  local lead exe slots
  lead="$(team_lead_model)"; exe="$(team_exec_model)"
  slots="${exe}=$(_team_exec_slots)"
  [[ "$lead" != "$exe" ]] && slots+=",${lead}=1"
  python3 -c '
import json, sys
a = sys.argv[1:]
print(json.dumps({"type": "stdio", "command": __import__("os").environ.get("CLAU_PYTHON_EXE") or "python3", "args": [a[0]], "env": {
    "CLAU_PI_BIN": a[1], "PI_CODING_AGENT_DIR": a[2], "CLAU_TEAM_PI_PROVIDER": a[3],
    "CLAU_TEAM_DIR": a[4], "CLAU_TEAM_EXEC_MODEL": a[5], "CLAU_TEAM_LEAD_MODEL": a[6],
    "CLAU_TEAM_PI_SLOTS": a[7], "CLAU_TEAM_PI_TIMEOUT": a[8], "PATH": a[9], "HOME": a[10]}}))' \
    "$PI_TEAM_MCP_SCRIPT" "$(_team_pi_bin)" "$(_team_pi_dir)" "$(_team_pi_provider)" "$CLAU_TEAM_DIR" \
    "$exe" "$lead" "$slots" "${CLAU_TEAM_PI_TIMEOUT:-1800}" "$PATH" "$HOME"
}

# Schreibt models.json/settings.json für pi: Provider "owl" = QuiteQue mit den
# Pflicht-Headern, Modelle Teamleiter + Ausführer mit echtem Kontextfenster.
_team_pi_setup() {
  local d; d="$(_team_pi_dir)"
  mkdir -p "$d" 2>/dev/null || return 1
  _owl_activity_env "team"
  python3 - "$d" "${OWL_BASE_URL}/v1" "$QQ_USER" \
    "$OWL_HDR_AGENT_TOOL" "$OWL_HDR_PROJECT" "$OWL_HDR_USER" \
    "$(team_lead_model)" "$(owl_context_window "$(team_lead_model)")" \
    "$(team_exec_model)" "$(owl_context_window "$(team_exec_model)")" <<'PY_PI'
import json, os, sys
d, base, user, tool, proj, xuser, lead, lead_cw, exe, exe_cw = sys.argv[1:11]
def model(mid, cw):
    return {"id": mid, "contextWindow": int(cw or 0) or 94000, "maxTokens": 16384, "reasoning": True}
models = [model(lead, lead_cw)] + ([model(exe, exe_cw)] if exe != lead else [])
cfg = {"providers": {"owl": {
    "baseUrl": base, "api": "openai-completions", "apiKey": "owl",
    "headers": {"X-OwlTrail-User": user, "X-Agent-Tool": tool + "-pi",
                "X-Request-Context": "team", "X-Project": proj, "X-User": xuser},
    "models": models}}}
json.dump(cfg, open(os.path.join(d, "models.json"), "w"), indent=1)
json.dump({"defaultProvider": "owl", "defaultModel": exe, "quietStartup": True},
          open(os.path.join(d, "settings.json"), "w"), indent=1)
PY_PI
}

# Slot-Grenze fürs Ausführer-Modell: CLAU_TEAM_SLOTS_<ID>, Default 3 (121 im
# Zielbetrieb: 3 Slots à ~99k) bzw. 1 für das 262k-Einzelslot-Modell 126.
_team_exec_slots() {
  local id; id="$(team_exec_model)"
  local var="CLAU_TEAM_SLOTS_${id//[^A-Za-z0-9_]/_}"
  local def=3
  [[ "$id" == "126" || "$id" == "139" ]] && def=1
  [[ "$id" == "121" ]] && def=2
  echo "${!var:-$def}"
}

# Kontextfenster für Auto-Compact: im Team-Modus laufen Teamleiter und
# Ausführer im selben claude-Prozess mit EINEM Compact-Schwellwert -- der
# muss zum kleineren Fenster passen.
session_context_window() {
  local owl_id="$1" cw ecw
  cw="$(owl_context_window "$owl_id")"
  if team_active; then
    ecw="$(owl_context_window "$(team_exec_model)")"
    if [[ -n "$ecw" && ( -z "$cw" || "$ecw" -lt "$cw" ) ]]; then cw="$ecw"; fi
  fi
  echo "$cw"
}

# Modellname, den claude CLI anfragt. Normalbetrieb: fester Dummy-Name, der
# Proxy nimmt OWL_MODEL. Team-Modus: owl-<ID>, plus Alias-Zuordnung, damit
# Agenten mit model: sonnet auf dem Ausführer-Modell landen.
owl_cli_model() {
  if team_active; then
    echo "owl-$(team_lead_model)"
  else
    echo "claude-sonnet-4-6"
  fi
}

team_export_env() {
  local lead exe; lead="$(team_lead_model)"; exe="$(team_exec_model)"
  export ANTHROPIC_MODEL="owl-${lead}"
  export ANTHROPIC_DEFAULT_OPUS_MODEL="owl-${lead}"
  export ANTHROPIC_DEFAULT_HAIKU_MODEL="owl-${lead}"
  export ANTHROPIC_SMALL_FAST_MODEL="owl-${lead}"
  export ANTHROPIC_DEFAULT_SONNET_MODEL="owl-${exe}"
  # Würde sonst JEDEN Subagenten auf ein Modell zwingen
  unset CLAUDE_CODE_SUBAGENT_MODEL
}

# Agent-Definitionen (team/agents/*.md, Frontmatter wie .claude/agents/) als
# --agents-JSON: so landen sie in der Session, ohne dass clau etwas in den
# Projektordner schreibt. Ein gleichnamiger Agent in .claude/agents/ des
# Projekts wird dabei von der CLI-Definition überdeckt.
_team_agents_json() {
  # Set claude: der Ausführer bekommt das eingestellte Modell (Default sonnet)
  local exec_override=""
  team_on && [[ "$(team_set)" == "claude" ]] && exec_override="$(team_exec_model)"
  python3 - "$CLAU_TEAM_DIR/agents" "$exec_override" <<'PY_AGENTS'
import json, os, sys
d, exec_override = sys.argv[1], sys.argv[2]
agents = {}
for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
    if not fn.endswith(".md"):
        continue
    text = open(os.path.join(d, fn), encoding="utf-8").read()
    meta, body = {}, text
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        for line in fm.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    name = meta.get("name") or fn[:-3]
    a = {"description": meta.get("description", ""), "prompt": body.strip()}
    if meta.get("model"):
        a["model"] = meta["model"]
    if meta.get("tools"):
        a["tools"] = [t.strip() for t in meta["tools"].split(",") if t.strip()]
    if name == "ausfuehrer" and exec_override:
        a["model"] = exec_override
    agents[name] = a
print(json.dumps(agents, ensure_ascii=False))
PY_AGENTS
}

# Zusätzliche claude-Argumente im Team-Modus, eine pro Zeile (Aufrufer liest
# mit "while read", deshalb einzeiliges JSON und Dateipfad statt Prompt-Text).
_team_claude_args() {
  team_on || return 0
  local tpl="$CLAU_TEAM_DIR/TEAM_ANWEISUNG.md"
  if team_pi_active; then
    tpl="$CLAU_TEAM_DIR/TEAM_ANWEISUNG_PI.md"
  else
    local agents; agents="$(_team_agents_json 2>/dev/null)"
    if [[ -n "$agents" && "$agents" != "{}" ]]; then
      echo "--agents"
      echo "$agents"
    fi
  fi
  # Team-Anweisung mit eingesetztem Agenten-Limit als System-Prompt-Zusatz.
  # Datei pro Prozess, weil der Text Zeilenumbrüche hat.
  if [[ -f "$tpl" ]]; then
    local out="${OWL_PROXY_LOG_DIR}/team_anweisung_$$.md"
    mkdir -p "$OWL_PROXY_LOG_DIR" 2>/dev/null || true
    if sed "s/{{MAX_AGENTS}}/${CLAU_TEAM_MAX_AGENTS:-5}/g" "$tpl" > "$out" 2>/dev/null; then
      echo "--append-system-prompt-file"
      echo "$out"
    fi
  fi
}

# Team-Set claude: Agent-Definitionen + Team-Anweisung für den normalen
# Claude-Code-Pfad (Opus leitet, Sonnet-Agenten führen aus). Füllt TEAM_CC_ARGS.
TEAM_CC_ARGS=()
_team_cc_args_fill() {
  TEAM_CC_ARGS=()
  team_on && [[ "$(team_set)" == "claude" ]] || return 0
  local line
  while IFS= read -r line; do TEAM_CC_ARGS+=("$line"); done < <(_team_claude_args)
  unset CLAUDE_CODE_SUBAGENT_MODEL
  echo "Team claude: $(team_lead_model) leitet, $(team_exec_model)-Agenten führen aus" >&2
}

# Von der Fernsteuerung (clau_api.py) gestartete Rollen-Sessions: Status-Hooks
# nur für diese Session (--settings) und feste Session-ID, damit die API die
# Session wiederfindet. $1 = interactive|headless. Ohne CLAU_API_SESSION_ID leer.
_api_claude_args() {
  [[ -n "${CLAU_API_SESSION_ID:-}" ]] || return 0
  if [[ -n "${CLAU_API_HOOK_SETTINGS:-}" ]]; then
    echo "--settings"
    echo "$CLAU_API_HOOK_SETTINGS"
  fi
  if [[ "${CLAU_API_RESUME:-0}" == "1" ]]; then
    # interaktiv kommt --resume schon über clau --resume <id>
    if [[ "${1:-}" == "headless" ]]; then echo "--resume"; echo "$CLAU_API_SESSION_ID"; fi
  else
    echo "--session-id"
    echo "$CLAU_API_SESSION_ID"
  fi
}

# Erster Auftrag einer per API gestarteten Session (als Prompt-Argument,
# kann Zeilenumbrüche enthalten, deshalb nicht über _api_claude_args).
_api_prompt_args() {
  API_PROMPT_ARGS=()
  if [[ -n "${CLAU_API_PROMPT_FILE:-}" && -f "${CLAU_API_PROMPT_FILE}" ]]; then
    API_PROMPT_ARGS=("$(cat "$CLAU_API_PROMPT_FILE")")
  fi
}

# ── Fernsteuerung (clau --api, Default aus) ─────────────────────────────────
CLAU_API_STATE_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/clau/api"

_api_env_export() {
  export CLAU_API_BIND="${CLAU_API_BIND:-127.0.0.1:7010}" CLAU_API_TOKEN="${CLAU_API_TOKEN:-}"
  export CLAU_TEAM_STATUS_URL CLAU_TEAM_MAX_AGENTS
  export CLAU_TEAM_EXEC_MODEL="$(team_exec_model)"
  export CLAU_BIN; CLAU_BIN="$(readlink -f "$0")"
  export CLAU_API_ORDNER="${CLAU_API_ORDNER:-$PWD}"
}

# clau --api : HTTP-Dienst im Vordergrund (für systemd/devport)
run_api_server() {
  if _is_windows; then echo "Die Fernsteuerung (--api) braucht tmux und ist unter Windows nicht verfügbar." >&2; return 0; fi
  command -v tmux >/dev/null 2>&1 || { echo "tmux fehlt. Installieren:  sudo apt install tmux" >&2; exit 1; }
  [[ -f "$CLAU_API_SCRIPT" ]] || { echo "clau_api.py nicht gefunden: $CLAU_API_SCRIPT" >&2; exit 1; }
  _api_env_export
  exec python3 "$CLAU_API_SCRIPT" serve
}

# CLAU_API=1: Dienst beim clau-Start im Hintergrund hochziehen, falls er
# nicht schon läuft. Nicht aus einer API-Rollen-Session heraus.
api_daemon_ensure() {
  [[ "${CLAU_API:-0}" == "1" ]] || return 0
  [[ -z "${CLAU_API_SESSION_ID:-}" ]] || return 0
  [[ -f "$CLAU_API_SCRIPT" ]] && command -v tmux >/dev/null 2>&1 || return 0
  local pidf="$CLAU_API_STATE_DIR/server.pid" pid
  pid="$(cat "$pidf" 2>/dev/null || true)"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then return 0; fi
  mkdir -p "$CLAU_API_STATE_DIR" 2>/dev/null || return 0
  ( _api_env_export
    "${CLAU_DETACH[@]}" python3 "$CLAU_API_SCRIPT" serve >>"$CLAU_API_STATE_DIR/server.log" 2>&1 &
    echo "$!" > "$pidf" )
  echo "Fernsteuerung gestartet: http://${CLAU_API_BIND:-127.0.0.1:7010} (Log: $CLAU_API_STATE_DIR/server.log)"
}

api_daemon_stop() {
  local pidf="$CLAU_API_STATE_DIR/server.pid" pid
  pid="$(cat "$pidf" 2>/dev/null || true)"
  if [[ -n "$pid" ]] && kill "$pid" 2>/dev/null; then
    rm -f "$pidf"; echo "Fernsteuerung (PID $pid) beendet."
  else
    echo "Keine laufende Fernsteuerung (Hintergrund) gefunden."
  fi
}

# nano-claude-code in eigener venv installieren (vendored unter vendor/nano/).
# Füllt NANO_BIN mit dem Pfad zur nano-claude-code-Binärdatei. Bei CLAU_OFFLINE=1,
# Python < 3.10 oder fehlgeschlagener Installation bleibt NANO_BIN leer → Rückfall
# auf Claude Code (aufrufende Stelle prüft das).
NANO_BIN=""
_ensure_nano() {
  NANO_BIN=""
  if _is_windows; then echo "⚠️  ${CLAU_NANO_NAME} läuft noch nicht unter Windows — Rückfall auf Claude Code." >&2; return 1; fi
  local venv="${XDG_DATA_HOME:-$HOME/.local/share}/clau/nano-venv"
  local bin="$venv/bin/nano-claude-code"
  # Hash über pyproject + PATCHES.md + alle .py-Dateien: erkennt Patch-Änderungen,
  # damit bei neuen Patches neu installiert wird (Datei-Datum reicht nicht).
  local hash
  hash="$( { sha1sum "$CLAU_DIR/vendor/nano/pyproject.toml" "$CLAU_DIR/vendor/nano/PATCHES.md" 2>/dev/null; \
    find "$CLAU_DIR/vendor/nano/nano_claude_code" -name '*.py' -print0 2>/dev/null | sort -z | xargs -0 sha1sum; } | sha1sum | cut -c1-8 )"
  local marker="$venv/.installed-$hash"
  if [[ -x "$bin" && -f "$marker" ]]; then
    NANO_BIN="$bin"; return 0
  fi
  if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then
    echo "⚠️  ${CLAU_NANO_NAME} braucht Python >= 3.10, gefunden: $(python3 --version 2>&1) — Rückfall auf Claude Code." >&2
    return 1
  fi
  if [[ "${CLAU_OFFLINE:-0}" == "1" ]]; then
    echo "⚠️  CLAU_OFFLINE=1 — ${CLAU_NANO_NAME} wird nicht installiert, Rückfall auf Claude Code." >&2
    return 1
  fi
  echo "Installiere ${CLAU_NANO_NAME} (eigene venv) ..." >&2
  mkdir -p "$venv" 2>/dev/null || { echo "⚠️  venv-Ordner nicht anlegbar: $venv — Rückfall auf Claude Code." >&2; return 1; }
  if [[ ! -x "$venv/bin/python" ]]; then
    # --without-pip: ensurepip fehlt auf manchen Systemen (Debian ohne python3-venv).
    # pip kommt dann über das System-pip3 mit --python.
    python3 -m venv --without-pip "$venv" 2>/dev/null || \
      python3 -m venv "$venv" 2>/dev/null || { echo "⚠️  venv-Anlage fehlgeschlagen — Rückfall auf Claude Code." >&2; return 1; }
  fi
  local pip_cmd=()
  if command -v pip3 >/dev/null 2>&1; then
    pip_cmd=(pip3 --python "$venv/bin/python")
  elif "$venv/bin/python" -m pip --version >/dev/null 2>&1; then
    pip_cmd=("$venv/bin/python" -m pip)
  elif command -v uv >/dev/null 2>&1; then
    # uv ersetzt pip, wenn weder pip3 noch ensurepip da sind
    pip_cmd=(env UV_PYTHON="$venv/bin/python" uv pip)
  else
    # Kein pip (Debian ohne python3-pip/venv): über die Paketverwaltung nachinstallieren (signierte Pakete, sudo nach Rückfrage)
    local _su=""; [[ "$(id -u)" -eq 0 ]] || _su="sudo"
    if _have apt-get && { [[ -z "$_su" ]] || _have sudo; } && [[ -t 0 ]] \
       && _frage_jn "pip/venv fehlen. Jetzt per apt installieren (python3-pip python3-venv, $([[ -n "$_su" ]] && echo "sudo-Passwort nötig" || echo root))?" j; then
      $_su apt-get install -y python3-pip python3-venv >&2 || true
      rm -rf "$venv"; mkdir -p "$venv"
      python3 -m venv "$venv" 2>/dev/null || python3 -m venv --without-pip "$venv" 2>/dev/null || true
      if command -v pip3 >/dev/null 2>&1; then pip_cmd=(pip3 --python "$venv/bin/python")
      elif "$venv/bin/python" -m pip --version >/dev/null 2>&1; then pip_cmd=("$venv/bin/python" -m pip)
      fi
    fi
    if [[ -z "${pip_cmd[*]:-}" ]]; then
      echo "⚠️  kein pip für die venv. Abhilfe: sudo apt install python3-pip python3-venv, danach clau neu starten." >&2
      return 1
    fi
  fi
  local _plog; _plog="$(mktemp)"
  if ! "${pip_cmd[@]}" install -q "$CLAU_DIR/vendor/nano" 2>"$_plog"; then
    echo "⚠️  ${CLAU_NANO_NAME}-Installation fehlgeschlagen (pip): $(tail -n 3 "$_plog" | tr '\n' ' ')" >&2
    rm -f "$_plog"
    return 1
  fi
  rm -f "$_plog"
  # Die Paketversion bleibt bei Patches gleich (0.2.0): pip/uv würden "bereits installiert" überspringen.
  # Deshalb das nano-Paket selbst (ohne Abhängigkeiten) erzwungen neu einspielen.
  local _force=(--force-reinstall --no-deps)
  [[ "${pip_cmd[*]}" == *uv* ]] && _force=(--reinstall --no-deps)
  "${pip_cmd[@]}" install -q "${_force[@]}" "$CLAU_DIR/vendor/nano" 2>/dev/null \
    || { echo "⚠️  ${CLAU_NANO_NAME}-Neuinstallation fehlgeschlagen — Rückfall auf Claude Code." >&2; return 1; }
  [[ -x "$bin" ]] || { echo "⚠️  nano-Binary fehlt nach Installation — Rückfall auf Claude Code." >&2; return 1; }
  rm -f "$venv"/.installed-* 2>/dev/null
  touch "$marker"
  NANO_BIN="$bin"
  return 0
}

# Kopfzeilen-Info für nano: Name, Start und letzte Nutzer-Nachricht einer Session (3 Zeilen; leer = unbekannt)
_nano_session_info() {  # $1 = session-id
  local sid="$1" sf="" title=""
  [[ "$sid" =~ ^[0-9a-f-]{36}$ ]] && sf="$(_session_file_for_id "$sid" 2>/dev/null)"
  title="$(_get_session_title "$(_claude_projects_dir)/$(_project_hash_for)" "$sid" 2>/dev/null)"
  [[ -n "$title" ]] || title="${CLAU_SESSION_NAME:-}"
  python3 - "${sf:-}" "$title" <<'PY' 2>/dev/null || printf '%s\n\n\n' "$title"
import json, re, sys
path, title = sys.argv[1], sys.argv[2]
first = last = ""
ai = ""
def text_of(c):
    if isinstance(c, str):
        return c
    return " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
def intent(raw):
    """Kernaussage einer Fortsetzungs-Zusammenfassung (Abschnitt "Primary Request and Intent" bzw. "Summary")."""
    m = re.search(r"Primary Request and Intent:?\s*(.+?)(?:\n\s*\d+\.\s+[A-Z]|\Z)", raw, re.S)
    if not m:
        m = re.search(r"Summary:\s*(.+)", raw, re.S)
    body = m.group(1) if m else ""
    return re.sub(r"\s+", " ", re.sub(r"\*\*|^\s*[-*•]\s*", " ", body, flags=re.M)).strip()
if path:
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        t = o.get("type")
        if t in ("custom-title",) and o.get("customTitle"):
            title = title or o["customTitle"]
        elif t == "ai-title" and o.get("aiTitle"):
            ai = o["aiTitle"]
        elif t == "user" and not o.get("isMeta") and not o.get("isSidechain"):
            raw = text_of((o.get("message") or {}).get("content", ""))
            tx = re.sub(r"\s+", " ", raw).strip()
            if not tx or tx.startswith(("<", "Caveat:", "[Request interrupted")):
                continue
            if tx.startswith("This session is being continued"):
                if not first:
                    first = "↻ " + (intent(raw) or "Fortsetzung einer früheren Sitzung")
                continue
            first = first or tx
            last = tx
title = title or ai
cut = lambda x, n: x if len(x) <= n else x[: n - 1].rstrip() + "…"
print(cut(title, 80)); print(cut(first, 110)); print(cut(last, 110) if last != first else "")
PY
}

# claude über owlAPI-Proxy starten (interaktiv)
run_owl_via_claude() {
  _claude_noetig "Diese Sitzung" || return 1
  local owl_id="$1"
  shift
  if [[ ! -f "$OWL_PROXY_SCRIPT" ]]; then
    echo "Fehler: owl_proxy.py nicht gefunden: $OWL_PROXY_SCRIPT" >&2
    exit 1
  fi

  # Pre-Flight: Session-Größe vs. Modell-Context-Window
  local force_ctx=0
  for arg in "$@"; do
    [[ "$arg" == "--force-context" ]] && force_ctx=1
  done
  if [[ "$force_ctx" -eq 0 ]]; then
    PRE_FLIGHT_RESUME_ID=""
    local resume_id="" prev=""
    for arg in "$@"; do
      if [[ "$prev" == "--resume" ]]; then resume_id="$arg"; break; fi
      prev="$arg"
    done
    _pre_flight_check "$owl_id" "$resume_id" || exit 1
    if [[ -n "$PRE_FLIGHT_RESUME_ID" ]]; then
      # Pre-Flight hat die zu große Session automatisch komprimiert —
      # auf die neue Session umlenken statt auf der alten weiterzumachen.
      # Ein evtl. vorhandenes --resume [id] aus den Original-Args entfernen,
      # damit es nicht mit dem neuen --resume kollidiert.
      local filtered=() skip_next=0 a
      for a in "$@"; do
        if [[ "$skip_next" -eq 1 ]]; then skip_next=0; continue; fi
        if [[ "$a" == "--resume" ]]; then skip_next=1; continue; fi
        filtered+=("$a")
      done
      set -- "${filtered[@]}" --resume "$PRE_FLIGHT_RESUME_ID"
    fi
  fi

  # Auto-Compact-Threshold: konfigurierbar via CLAU_AUTO_COMPACT_WINDOW (fester Wert)
  # oder CLAU_AUTO_COMPACT_PCT (Prozent von Context-Window, Default 80).
  # claude-CLI respektiert CLAUDE_CODE_AUTO_COMPACT_WINDOW ohne DISABLE_COMPACT zu setzen!
  local cw; cw="$(session_context_window "$owl_id")"
  _apply_compact_window "$cw" "owl:$owl_id"
  _owl_cc_context_env "$cw"

  # Token-Fresser deaktivieren
  token_saver_env >/dev/null

  # Tool-Blocking: generiert/aktualisiert .claude/settings.json
  apply_tool_blocking

  echo "Starte Proxy für Modell $owl_id ..."
  if team_active; then
    echo "Team-Modus: Teamleiter owl-$(team_lead_model), Ausführer owl-$(team_exec_model) (max. $(_team_exec_slots) parallel, bis ${CLAU_TEAM_MAX_AGENTS:-5} Agenten, Subagenten: $(team_pi_active && echo "pi ($(_team_pi_bin))" || echo "Claude Code"))"
  fi
  local port
  _usage_begin "$@"
  port="$(_start_owl_proxy "$owl_id")"
  trap '_kill_owl_proxy; _sudo_session_ende' EXIT INT TERM
  sleep 0.6

  # Fenster: Claude Code traut "claude-sonnet-4-6" 200k zu, mit "[1m]" 1M
  # (_owl_cc_model); die eigentliche Compact-Grenze kommt aus
  # _apply_compact_window. CLAUDE_CODE_MAX_CONTEXT_TOKENS wirkt bei bekannten
  # Modellnamen nur zusammen mit DISABLE_COMPACT -- hier also nicht nutzbar.
  local ziel="QuiteQue"; _is_provider_model "$owl_id" && ziel="Cloud-Anbieter"
  echo "Claude Code → Proxy :${port} → ${ziel} (Modell $owl_id${cw:+, ctx=$cw})"
  if [[ -n "$cw" && "$cw" -lt 200000 ]]; then
    echo "Hinweis: Modell $owl_id hat nur $cw Token Kontext."
    echo "         Bei langen Sessions regelmäßig /compact aufrufen,"
    echo "         oder ein größeres Modell wählen (z.B. owl:351 oder owl:361)."
  fi

  # Timeout-Konfiguration: verhindert dass claude den Proxy nach 2 Min killt
  export BASH_DEFAULT_TIMEOUT_MS="${CLAU_TIMEOUT_DEFAULT:-1800000}"
  # Lange Antworten lokaler Modelle: Claude Codes Stream-Wächter ("The response stopped arriving") und
  # API-Timeout hochsetzen, mehr Wiederholungen bei Abbrüchen (Standardwerte sind für die Anthropic-API gedacht).
  if [[ "${CLAU_DURCHARBEITEN:-1}" == "1" ]]; then
    export CLAUDE_BYTE_STREAM_IDLE_TIMEOUT_MS="${CLAU_STREAM_IDLE_MS:-1800000}"
    export CLAUDE_STREAM_IDLE_TIMEOUT_MS="${CLAU_STREAM_IDLE_MS:-1800000}"
    export CLAUDE_STREAM_FIRST_BYTE_TIMEOUT_MS="${CLAU_STREAM_FIRST_BYTE_MS:-1800000}"
    export API_TIMEOUT_MS="${CLAU_API_TIMEOUT_MS:-3600000}"
    export CLAUDE_CODE_MAX_RETRIES="${CLAU_MAX_RETRIES:-10}"
  fi
  export BASH_MAX_TIMEOUT_MS="${CLAU_TIMEOUT_MAX:-7200000}"

  local extra; extra="$(_interaction_args)"
  local sandbox=""
  if _owl_bypass_on; then
    extra+=" --dangerously-skip-permissions --permission-mode bypassPermissions"
    sandbox=1
    echo "Hinweis: Autonomie 0 als root — keine Prüfung der Aktionen durch das Modell (abschaltbar: CLAU_OWL_BYPASS=0)."
  fi
  # --force-context ist internes Flag — nicht an claude weiterleiten
  local real_args=()
  for arg in "$@"; do
    [[ "$arg" != "--force-context" ]] && real_args+=("$arg")
  done
  local tool_args=()
  while IFS= read -r line; do tool_args+=("$line"); done < <(_owl_minimal_tool_args; _team_claude_args; _overlord_claude_args)
  while IFS= read -r line; do tool_args+=("$line"); done < <(_api_claude_args interactive; _sparsam_claude_args)
  _api_prompt_args
  _start_prompt_args
  team_active && team_export_env
  _sudo_session_start
  # shellcheck disable=SC2086
  # Hinter dem Proxy steht ein lokales Modell, nicht Anthropic: die Prüfung im Auto-Modus macht Claude Code selbst.
  # Das ausdrücklich sagen, sonst erscheint in jeder Session der Hinweis "not eligible for no-charge classifier".
  ANTHROPIC_BASE_URL="http://127.0.0.1:${port}" CLAUDE_CODE_AUTO_MODE_SERVER=0 IS_SANDBOX="$sandbox" \
  ANTHROPIC_API_KEY="sk-ant-api03-owl-dummy-key-not-real" \
  claude "${START_ARGS[@]}" --model "$(_owl_cc_model "$cw")" $extra "${tool_args[@]}" "${real_args[@]}" "${API_PROMPT_ARGS[@]}" || true
  _sudo_session_ende

  _kill_owl_proxy
  _usage_report "$CLAU_USAGE_SID"
  trap - EXIT INT TERM
}

# sudo-Passwort einmal pro Session (CLAU_SUDO=1): wird nur an sudo gegeben, nicht gespeichert, das Modell sieht es nie.
# Ein Hintergrundjob erneuert die sudo-Freigabe, bis die Session endet ODER die harte Obergrenze
# CLAU_SUDO_MIN Minuten um ist (dann beendet er sich selbst und macht sudo -k). Das Zeitlimit beendet
# auch einen verwaiserten Refresher (z.B. nach kill -9) von selbst.
SUDO_KEEP_PID=""
_sudo_refresher() {  # $1 = Obergrenze in Minuten; erneuert die Freigabe, bis die Zeit um ist, dann sudo -k
  local max_min="${1:-30}" total=$(( max_min * 60 )) el=0
  while (( el < total )); do
    sleep 50
    el=$(( el + 50 ))
    sudo -n -v 2>/dev/null || exit 0
  done
  sudo -k 2>/dev/null || true
}
_sudo_session_start() {
  [[ "${CLAU_SUDO:-0}" == "1" ]] || return 0
  _is_windows && return 0
  [[ "$(id -u)" -ne 0 ]] || return 0
  command -v sudo >/dev/null 2>&1 || { echo "sudo fehlt – Freigabe nicht moeglich." >&2; return 0; }
  [[ -t 0 && -t 1 ]] || return 0
  local max_min="${CLAU_SUDO_MIN:-30}"
  [[ "$max_min" =~ ^[0-9]+$ ]] && (( max_min > 0 )) || max_min=30
  if sudo -n true 2>/dev/null || { echo "sudo-Passwort fuer diese Session (nur fuer sudo, wird nicht gespeichert):"; sudo -v; }; then
    _sudo_refresher "$max_min" &
    SUDO_KEEP_PID=$!
    echo "sudo AKTIV für diese Session (max. $max_min Min, endet mit der Session)."
  else
    echo "sudo-Passwort falsch oder abgebrochen – Session laeuft ohne sudo." >&2
  fi
}
_sudo_session_ende() {
  [[ -n "$SUDO_KEEP_PID" ]] || return 0
  kill "$SUDO_KEEP_PID" 2>/dev/null || true
  wait "$SUDO_KEEP_PID" 2>/dev/null || true
  SUDO_KEEP_PID=""
  sudo -k 2>/dev/null || true
}

# nano-claude-code über owlAPI-Proxy starten (interaktiv)
# Gleiche Struktur wie run_owl_via_claude, aber nano statt claude:
#  - ANTHROPIC_API_KEY=sk-owl (nicht sk-ant-), damit nano den Proxy nutzt
#    (resolve_api_env Fall 3: generischer Proxy)
#  - Modellname ohne [1m]-Suffix (Claude-Code-Ding, nano kennt es nicht);
#    der Proxy routet sowieso auf OWL_MODEL
#  - nur --dangerously-skip-permissions aus _interaction_args (nano kennt
#    --effort / --append-system-prompt-file nicht)
run_nano_session() {
  local owl_id="$1"
  shift
  if [[ ! -f "$OWL_PROXY_SCRIPT" ]]; then
    echo "Fehler: owl_proxy.py nicht gefunden: $OWL_PROXY_SCRIPT" >&2
    exit 1
  fi

  # Pre-Flight: Session-Größe vs. Modell-Context-Window
  local force_ctx=0
  local pv=""
  for arg in "$@"; do
    [[ "$arg" == "--force-context" ]] && force_ctx=1
    [[ "$pv" == "--resume" && "$arg" == *.json ]] && force_ctx=1
    pv="$arg"
  done
  if [[ "$force_ctx" -eq 0 ]]; then
    PRE_FLIGHT_RESUME_ID=""
    local resume_id="" prev=""
    for arg in "$@"; do
      if [[ "$prev" == "--resume" ]]; then resume_id="$arg"; break; fi
      prev="$arg"
    done
    _pre_flight_check "$owl_id" "$resume_id" || exit 1
    if [[ -n "$PRE_FLIGHT_RESUME_ID" ]]; then
      # Pre-Flight hat die zu große Session automatisch komprimiert —
      # auf die neue Session umlenken statt auf der alten weiterzumachen.
      local filtered=() skip_next=0 a
      for a in "$@"; do
        if [[ "$skip_next" -eq 1 ]]; then skip_next=0; continue; fi
        if [[ "$a" == "--resume" ]]; then skip_next=1; continue; fi
        filtered+=("$a")
      done
      set -- "${filtered[@]}" --resume "$PRE_FLIGHT_RESUME_ID"
    fi
  fi

  # Kontext-Fenster: geht per NANO_CONTEXT_WINDOW an nano (vendor-Patch)
  local cw; cw="$(session_context_window "$owl_id")"

  echo "Starte owlAPI-Proxy für Modell $owl_id ..."
  local port
  _usage_begin "$@"
  port="$(_start_owl_proxy "$owl_id")"
  trap '_kill_owl_proxy; _sudo_session_ende' EXIT INT TERM
  sleep 0.6

  echo "${CLAU_NANO_NAME} → Proxy :${port} → QuiteQue (Modell $owl_id${cw:+, ctx=$cw})"
  if [[ -n "$cw" && "$cw" -lt 200000 ]]; then
    echo "Hinweis: Modell $owl_id hat nur $cw Token Kontext."
    echo "         Bei langen Sessions regelmäßig /compact aufrufen,"
    echo "         oder ein größeres Modell wählen (z.B. owl:351 oder owl:361)."
  fi

  # Timeout-Konfiguration: verhindert dass nano den Proxy nach 2 Min killt
  export BASH_DEFAULT_TIMEOUT_MS="${CLAU_TIMEOUT_DEFAULT:-1800000}"
  export BASH_MAX_TIMEOUT_MS="${CLAU_TIMEOUT_MAX:-7200000}"

  # nano kennt nur --dangerously-skip-permissions aus _interaction_args
  local nano_perm_args=() tok
  for tok in $(_interaction_args); do
    [[ "$tok" == "--dangerously-skip-permissions" ]] && nano_perm_args+=("$tok")
  done
  # nano hat keine Root-Sperre wie Claude Code: Autonomie 0 gilt auch für root
  [[ "${INTERACTION_LEVEL:-2}" -eq 0 && "${#nano_perm_args[@]}" -eq 0 ]] && nano_perm_args=(--dangerously-skip-permissions)

  # --force-context ist internes Flag — nicht an nano weiterleiten
  # --session-id kennt nano nicht (Claude-Code-Option) → samt Wert weglassen
  local real_args=() skip=0 _nsid_next=0
  for arg in "$@"; do
    if [[ "$_nsid_next" -eq 1 ]]; then export NANO_SESSION_ID="$arg"; _nsid_next=0; fi
    if [[ "$skip" -eq 1 ]]; then skip=0; continue; fi
    [[ "$arg" == "--session-id" ]] && { skip=1; _nsid_next=1; continue; }
    [[ "$arg" != "--force-context" ]] && real_args+=("$arg")
  done

  _api_prompt_args

  # Modellname ohne [1m]-Suffix; der Proxy routet auf OWL_MODEL.
  local nano_model; nano_model="$(owl_cli_model)"

  local hint=""
  local nano_tools=""
  if [[ "${CLAU_OWL_MINIMAL_TOOLS:-1}" == "1" ]]; then
    nano_tools="$(_nano_tool_names)"
  fi
  # MCP-Server (z.B. Websuche) als Konfig-Datei; nano startet sie selbst
  local mcp_file=""
  if [[ "${CLAU_OWL_MINIMAL_TOOLS:-1}" == "1" ]]; then
    local mcp_json; mcp_json="$(_owl_mcp_config)"
    if [[ "$mcp_json" == *'"command"'* ]]; then
      mcp_file="$(mktemp "${TMPDIR:-/tmp}/clau-mcp.XXXXXX")"
      printf '%s\n' "$mcp_json" > "$mcp_file"
    fi
  fi
  # Gitea-Anbindung für die nano-Kopfzeile: Weboberfläche des Projekt-Repos (und Fork des Harness)
  local gitea_url="" gitea_fork=""
  if [[ "${CLAU_GITEA_PROJECT:-1}" == "1" ]]; then
    local _gi; _gi="$(_gitea_info 2>/dev/null || true)"
    if [[ "$_gi" == "{"* ]]; then
      { read -r gitea_url; read -r gitea_fork; } < <(python3 -c '
import json, sys
d = json.loads(sys.argv[1])
u = d.get("url", "").rstrip("/")
print((u + "/" + d["repo"]) if d.get("repo") and u else "")
print((u + "/" + d["fork"]) if d.get("fork") and u else "")' "$_gi" 2>/dev/null)
    fi
  fi
  # Session-Info für die nano-Kopfzeile: Name, Start, zuletzt
  local _rid="" _pv="" _a
  for _a in "$@"; do [[ "$_pv" == "--resume" ]] && { _rid="$_a"; break; }; _pv="$_a"; done
  local _nsn="" _nss="" _nsl=""
  { IFS= read -r _nsn; IFS= read -r _nss; IFS= read -r _nsl; } < <(_nano_session_info "$_rid")
  _sudo_session_start
  NANO_SESSION_NAME="$_nsn" NANO_SESSION_START="$_nss" NANO_SESSION_LAST="$_nsl" \
  NANO_GITEA_URL="$gitea_url" NANO_GITEA_FORK_URL="$gitea_fork" \
  NANO_MCP_CONFIG="$mcp_file" \
  NANO_TOOLS="$nano_tools" \
  NANO_CONTEXT_WINDOW="${cw:-200000}" \
  NANO_COMPACT_LLM="${CLAU_COMPACT_LLM:-1}" \
  NANO_COMPACT_PCT="$(compact_pct_effektiv)" NANO_COMPACT_PCT_BASE="${CLAU_AUTO_COMPACT_PCT:-80}" \
  NANO_COMPACT_MODE="${CLAU_COMPACT_MODE:-harness}" \
  NANO_COMPACT_MODEL="${CLAU_COMPACT_MODEL:-}" \
  NANO_API_LABEL="QuiteQue ${OWL_BASE_URL#http://}" \
  NANO_MODEL_LABEL="owl:${owl_id}" \
  NANO_START_PROMPT="${_START_PROMPT:-}" \
  NANO_PICK_MODEL_CMD="bash $(printf %q "$(readlink -f "$0")") --pick-model" \
  NANO_EFFORT_LABEL="$([[ "${OWL_THINKING:-}" == off ]] && echo aus || echo "${OWL_REASONING_EFFORT:-auto}")" \
  NANO_APPEND_SYSTEM_PROMPT_FILE="$hint" \
  ANTHROPIC_BASE_URL="http://127.0.0.1:${port}" \
  ANTHROPIC_API_KEY="sk-owl" \
  "$NANO_BIN" --model "$nano_model" "${nano_perm_args[@]}" "${real_args[@]}" "${API_PROMPT_ARGS[@]}" || true
  _sudo_session_ende

  [[ -n "$mcp_file" ]] && rm -f "$mcp_file"
  _kill_owl_proxy
  _usage_report "$CLAU_USAGE_SID"
  trap - EXIT INT TERM
}

# Tool-Allowlist des Verzeichnisses in nano-Namen (Aufgaben-Tools = TodoWrite;
# AskUserQuestion/Plan-Modus kennt nano nicht).
_nano_tool_names() {
  local t out=() seen=" "
  for t in $(echo "${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}" | tr ',' ' '); do
    case "$t" in
      TaskCreate|TaskGet|TaskList|TaskUpdate) t="TodoWrite" ;;
      AskUserQuestion|EnterPlanMode|ExitPlanMode) continue ;;
    esac
    [[ "$seen" == *" $t "* ]] && continue
    seen+="$t "; out+=("$t")
  done
  (IFS=,; echo "${out[*]}")
}

# Auswahlliste zum Ankreuzen: Pfeiltasten (oder j/k) bewegen, Leertaste kreuzt an/ab, a = alle, n = keine,
# Enter = übernehmen (rc 0), q oder Esc = abbrechen (rc 1). Ein Aufrufer setzt vorher
#   CL_LABELS=(Texte…)  CL_STATE=(0/1 …)  [CL_HILFE="Zusatztasten"]  [CL_EXTRA=funktion, bekommt die Taste, rc 0 = behandelt]
# Ergebnis: CL_STATE.
_checkliste() {
  local titel="$1" n=${#CL_LABELS[@]} cur=0 i key rest erst=1 rc=0
  [[ "$n" -gt 0 ]] || return 1
  printf '\n%s\n  ↑/↓ bewegen · Leertaste ankreuzen · a alle · n keine%s · Enter übernehmen · q abbrechen\n' "$titel" "${CL_HILFE:+ · $CL_HILFE}"
  printf '\033[?25l'
  while true; do
    [[ "$erst" -eq 1 ]] || printf '\033[%dA' "$n"
    erst=0
    for ((i = 0; i < n; i++)); do
      printf '\r\033[K %s [%s] %s\n' "$([[ $i -eq $cur ]] && echo '>' || echo ' ')" "$([[ ${CL_STATE[$i]} -eq 1 ]] && echo x || echo ' ')" "${CL_LABELS[$i]}"
    done
    IFS= read -rsn1 key </dev/tty || { rc=1; break; }
    case "$key" in
      $'\x1b') rest=""; read -rsn2 -t 0.05 rest </dev/tty || true
                case "$rest" in '[A') ((cur > 0)) && ((cur--)) ;; '[B') ((cur < n - 1)) && ((cur++)) ;; '') rc=1; break ;; esac ;;
      k|K) ((cur > 0)) && ((cur--)) ;;
      j|J) ((cur < n - 1)) && ((cur++)) ;;
      ' ') CL_STATE[$cur]=$((1 - CL_STATE[cur])) ;;
      a|A) for ((i = 0; i < n; i++)); do CL_STATE[$i]=1; done ;;
      n|N) for ((i = 0; i < n; i++)); do CL_STATE[$i]=0; done ;;
      q|Q) rc=1; break ;;
      '') break ;;
      *) [[ -n "${CL_EXTRA:-}" ]] && "$CL_EXTRA" "$key" || true ;;
    esac
  done
  printf '\033[?25h'
  return "$rc"
}

# Tool-Freigaben für dieses Verzeichnis (owl-Modelle: Claude Code und nano)
choose_builtin_tools_menu() {
  local catalog=(
    "Read|Read|Dateien lesen"
    "Write|Write|Dateien anlegen / überschreiben"
    "Edit|Edit|Dateien gezielt ändern"
    "Bash|Bash|Shell-Befehle (auch grep, find, git)"
    "Glob|Glob|Dateien nach Muster suchen"
    "Grep|Grep|Dateiinhalte durchsuchen"
    "WebFetch|WebFetch|Webseiten abrufen"
    "Aufgabenliste|TaskCreate,TaskGet,TaskList,TaskUpdate|Aufgabenliste (4 Tools; nano: TodoWrite)"
    "Plan-Modus|EnterPlanMode,ExitPlanMode|Plan-Modus (nur Claude Code)"
    "Rückfragen|AskUserQuestion|Rückfragen mit Auswahl (nur Claude Code)"
    "Agent|Agent|Subagenten starten (eingebaut, nur Claude-Modelle; Presets: MCP-Server → 8)"
    "Notebook|NotebookEdit|Jupyter-Notebooks bearbeiten"
  )
  # Mit Terminal: Ankreuzliste (Pfeiltasten, Leertaste, Enter). Ohne Terminal: nummeriertes Menü unten.
  if [[ -t 0 && -t 1 && -r /dev/tty ]]; then
    local cur0=",${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}," e0 k0 t0 l0 rest0=() tk
    CL_LABELS=(); CL_STATE=()
    for e0 in "${catalog[@]}"; do
      IFS='|' read -r k0 t0 l0 <<< "$e0"
      CL_LABELS+=("$l0"); [[ "$cur0" == *",${t0%%,*},"* ]] && CL_STATE+=(1) || CL_STATE+=(0)
    done
    _tools_vorgabe() {          # m/s/v: Voreinstellungen
      local want i e k t l
      case "$1" in m) want="Read Write Edit Bash" ;; s) want="Read Write Edit Bash Glob Grep" ;; v) want="" ;; *) return 1 ;; esac
      i=0
      for e in "${catalog[@]}"; do
        IFS='|' read -r k t l <<< "$e"
        if [[ "$1" == v ]]; then CL_STATE[$i]=1; else CL_STATE[$i]=0; [[ " $want " == *" ${t%%,*} "* ]] && CL_STATE[$i]=1; fi
        i=$((i + 1))
      done
    }
    CL_EXTRA=_tools_vorgabe CL_HILFE="m minimal · s +Suche · v voll"
    if _checkliste "Eingebaute Tools für dieses Verzeichnis ($(basename "$PWD")) — je weniger, desto kürzer der Prompt"; then
      local out=() i0=0 t1
      for e0 in "${catalog[@]}"; do
        IFS='|' read -r k0 t0 l0 <<< "$e0"
        [[ "${CL_STATE[$i0]}" -eq 1 ]] && for t1 in ${t0//,/ }; do out+=("$t1"); done
        i0=$((i0 + 1))
      done
      # Einträge, die nicht zu dieser Liste gehören (z. B. Skill), bleiben erhalten
      local known=" "; for e0 in "${catalog[@]}"; do IFS='|' read -r k0 t0 l0 <<< "$e0"; known+="${t0//,/ } "; done
      for tk in ${cur0//,/ }; do [[ "$known" == *" $tk "* ]] || out+=("$tk"); done
      CLAU_OWL_TOOLS="$(IFS=,; echo "${out[*]}")"; save_config
      echo "✅ gespeichert: $CLAU_OWL_TOOLS"
    else
      echo "Nichts geändert."
    fi
    CL_EXTRA=""; CL_HILFE=""
    return 0
  fi
  while true; do
    local cur=",${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}," i=0 e key tools label on n_on=0
    echo
    echo "Eingebaute Tools für dieses Verzeichnis ($(basename "$PWD")) — gilt für owl-Modelle, ${CLAU_NANO_NAME} und Claude Code"
    echo "Je weniger Tools, desto kürzer der Prompt und desto schneller das Modell. Gespeichert in .clau.conf."
    for e in "${catalog[@]}"; do
      ((i++)) || true
      IFS='|' read -r key tools label <<< "$e"
      on=" "; [[ "$cur" == *",${tools%%,*},"* ]] && { on="x"; ((n_on++)) || true; }
      printf "  %2d) [%s] %s\n" "$i" "$on" "$label"
    done
    echo "   m) Minimal (Read, Write, Edit, Bash)   s) Standard + Suche (Glob, Grep)   v) Voll   0) Fertig"
    printf "Umschalten [1-%d, m, s, v, 0=Zurück]: " "$i"
    local c; read -r c
    local new=""
    case "$c" in
      m|M) new="Read,Write,Edit,Bash" ;;
      s|S) new="Read,Write,Edit,Bash,Glob,Grep" ;;
      v|V) new="Read,Write,Edit,Bash,Glob,Grep,WebFetch,TaskCreate,TaskGet,TaskList,TaskUpdate,EnterPlanMode,ExitPlanMode,AskUserQuestion,Agent,NotebookEdit" ;;
      ''|0|q|Q) return 0 ;;
      *)
        if [[ "$c" =~ ^[0-9]+$ && "$c" -ge 1 && "$c" -le "${#catalog[@]}" ]]; then
          IFS='|' read -r key tools label <<< "${catalog[$((c-1))]}"
          local out=() found=0 t
          for t in $(echo "${cur//,/ }"); do
            if [[ ",$tools," == *",$t,"* ]]; then found=1; continue; fi
            out+=("$t")
          done
          if [[ "$found" -eq 0 ]]; then
            for t in ${tools//,/ }; do out+=("$t"); done
          fi
          new="$(IFS=,; echo "${out[*]}")"
        else
          echo "Ungültige Auswahl."; continue
        fi
        ;;
    esac
    CLAU_OWL_TOOLS="$new"
    save_config
  done
}

# MCP-Server: externe Programme, die dem Modell zusätzliche Tools liefern
choose_mcp_menu() {
  while true; do
    local tok="fehlt"; [[ -s "$(_paperless_token_file)" ]] && tok="gesetzt"
    echo
    echo "MCP-Server für dieses Verzeichnis ($(basename "$PWD")) — Claude Code und ${CLAU_NANO_NAME}"
    echo "Jeder aktive Server fügt seine Tool-Schemas zu jeder Anfrage hinzu."
    echo "   1) Websuche + Bild/Video/Ton/Sprache/3D: Propeller-Plugin ($(_plugin_aktiv_effektiv propeller 2>/dev/null && echo an || echo "aus oder nicht installiert"); Menü g, clau --plugin-add propeller)"
    echo "   2) [$([[ "${CLAU_PAPERLESS:-0}" == "1" ]] && echo x || echo " ")] Paperless (Dokumente suchen/lesen: ${CLAU_PAPERLESS_URL:-http://paperless.example:8010}, Token $tok)"
    echo "   3) [$([[ "${CLAU_SOLIDCRAFT:-0}" == "1" ]] && echo x || echo " ")] SolidCraft-CAD (Brücke :8311, nur owl-Modelle)"
    echo "   4) [$([[ "${CLAU_PICOGK:-0}" == "1" ]] && echo x || echo " ")] PicoGK Voxel-CAD (Docker, nur owl-Modelle)"
    echo "   5) [$([[ "${CLAU_PI_SUB:-0}" == "1" ]] && echo x || echo " ")] pi-Subagenten (Teilaufgaben an schlanke pi-Prozesse: Modell $(_pi_sub_model), max. ${CLAU_PI_SUB_MAX:-3} gleichzeitig)"
    echo "   6) [$([[ "${CLAU_GITEA_PROJECT:-1}" == "1" ]] && echo x || echo " ")] Gitea-Tickets für dieses Projekt (Gitea selbst: Einstellungen → Gitea, jetzt $(_gitea_enabled && echo an || echo aus))"
    echo "   7) [$([[ "${CLAU_SPAWN_MCP:-0}" == "1" ]] && echo x || echo " ")] Subagenten (MCP spawn: Sitzungen starten/listen/stoppen, Vorlagen-Katalog; dazu A2A-Aufgaben zwischen den Agenten)"
    local pn=8 pnum
    while IFS=$'\t' read -r pname ptitel pschalter pstandard; do
      [[ -n "$pname" ]] || continue
      local pfixed=0
      for f in "${PLUGINS_MENU_FIXED[@]}"; do [[ "$pschalter" == "$f" ]] && pfixed=1; done
      [[ "$pfixed" -eq 1 ]] && continue
      pnum=$((pn - 7))
      local _px=" "; _plugin_aktiv_effektiv "$pname" && _px="x"
      echo "   $pn) [$_px] $ptitel (Plugin)"
      pn=$((pn + 1))
    done < <(_plugins_liste)
    echo "   t) Paperless-Token / URL setzen   m) Subagenten-Modell   n) Subagenten gleichzeitig"
    echo "   e) Plugin einrichten   a) Fach-Agent starten (letztes aktives Plugin mit agent)"
    local pende=$((pn - 1)) hinweis="1-7"
    if (( pende > 7 )); then hinweis+=", 8-$pende"; fi
    printf "Umschalten [%s, t, m, n, 0=Zurück]: " "$hinweis"
    local c; read -r c
    case "$c" in
      1) echo "Die Websuche gehört zum Propeller-Plugin: clau --plugin-add propeller, dann im Menü g einschalten." ;;
      2) if [[ "${CLAU_PAPERLESS:-0}" == "1" ]]; then CLAU_PAPERLESS=0; else
           CLAU_PAPERLESS=1
           [[ -s "$(_paperless_token_file)" ]] || echo "Hinweis: noch kein Token — mit t setzen, sonst melden die Tools einen Fehler."
         fi; save_config ;;
      3) if [[ "${CLAU_SOLIDCRAFT:-0}" == "1" ]]; then CLAU_SOLIDCRAFT=0; else CLAU_SOLIDCRAFT=1; fi; save_config ;;
      4) if [[ "${CLAU_PICOGK:-0}" == "1" ]]; then CLAU_PICOGK=0; else CLAU_PICOGK=1; fi; save_config ;;
      5) if [[ "${CLAU_PI_SUB:-0}" == "1" ]]; then CLAU_PI_SUB=0; else
           CLAU_PI_SUB=1
           _pi_bin >/dev/null || echo "Hinweis: pi ist nicht installiert — es wird beim nächsten Start nachgefragt/ignoriert (clau --install mit CLAU_PI_INSTALL=1 holt es)."
         fi; save_config ;;
      6) if [[ "${CLAU_GITEA_PROJECT:-1}" == "1" ]]; then CLAU_GITEA_PROJECT=0; else CLAU_GITEA_PROJECT=1; fi; save_config ;;
      7) if [[ "${CLAU_SPAWN_MCP:-0}" == "1" ]]; then CLAU_SPAWN_MCP=0; else CLAU_SPAWN_MCP=1; fi; save_config; _pi_bei_bedarf ;;
      [89]|1[0-9]) local _pi=0 _n _t _s _st _fx
                   while IFS=$'\t' read -r _n _t _s _st; do
                     [[ -n "$_n" ]] || continue
                     _fx=0; for f in "${PLUGINS_MENU_FIXED[@]}"; do [[ "$_s" == "$f" ]] && _fx=1; done
                     [[ "$_fx" -eq 1 ]] && continue
                     _pi=$((_pi + 1))
                     if [[ "$_pi" -eq $((c - 7)) ]]; then
                       _plugin_menu_umschalten "$_n"
                     fi
                   done < <(_plugins_liste) ;;
      e|E) local v; printf "Plugin-Name einrichten: "; read -r v
           [[ -n "$v" ]] && python3 "$PLUGINS_SCRIPT" einrichten "$v" ;;
      a|A) local v; printf "Plugin-Name für Fach-Agent [leer = letztes aktives mit agent]: "; read -r v
           [[ -n "$v" ]] && _plugin_agent_starten "$v" || _plugin_agent_starten "$(_plugin_agent_letztes)" ;;
      m|M) local v; printf "Modell der pi-Subagenten (z.B. 121, owl:137, owl:d137) [%s]: " "$(_pi_sub_model)"; read -r v
           if [[ -n "$v" ]]; then
             [[ "$v" == owl:* ]] || v="owl:$v"
             if _pi_bin >/dev/null && [[ -z "$(CLAU_PI_AGENT_DIR="$CLAU_PI_HOME/agent" python3 "$PI_SETUP_SCRIPT" model-arg "$v" 2>/dev/null)" ]]; then
               echo "Modell $v ist für pi nicht auflösbar (QuiteQue erreichbar? Direkt-Modelle: owl:d<ID>)."
             else
               CLAU_PI_SUB_MODEL="$v"; save_config
             fi
           fi ;;
      n|N) local v; printf "Gleichzeitige Subagenten pro Hauptagent (0-16, 0 = keine) [%s]: " "${CLAU_PI_SUB_MAX:-3}"; read -r v
           if [[ "$v" =~ ^[0-9]+$ && "$v" -le 16 ]]; then CLAU_PI_SUB_MAX="$v"; save_config; elif [[ -n "$v" ]]; then echo "Bitte 0 bis 16."; fi ;;
      t|T) local u t
           printf "Paperless-URL [%s]: " "${CLAU_PAPERLESS_URL:-http://paperless.example:8010}"; read -r u
           [[ -n "$u" ]] && CLAU_PAPERLESS_URL="$u"
           printf "API-Token (Paperless → Profil, leer = unverändert): "; read -rs t; echo
           if [[ -n "$t" ]]; then
             mkdir -p "$(dirname "$(_paperless_token_file)")"
             ( umask 077; printf '%s\n' "$t" > "$(_paperless_token_file)" )
             echo "Token gespeichert ($(_paperless_token_file))."
           fi
           save_config ;;
      *) return 0 ;;
    esac
  done
}

# --- i18n: Mehrsprachigkeit ---

I18N_LANG="en"
declare -A I18N_EN
declare -A I18N_DE

i18n_load_sh() {
  local lang="$1"
  local file="$CLAU_DIR/locales/${lang}.sh"
  if [[ -f "$file" ]]; then
    source "$file"
  fi
}

i18n_init() {
  # CLAU_LANG aus Konfiguration oder Umgebung
  local lang="${CLAU_LANG:-}"
  [[ -z "$lang" && -r "$HOME/.config/clau/lang" ]] && read -r lang < "$HOME/.config/clau/lang"
  if [[ -z "$lang" || "$lang" == "auto" ]]; then
    # Konsole erkennen
    for var in LC_ALL LC_MESSAGES LANG LANGUAGE; do
      local val="${!var:-}"
      if [[ -n "$val" && "$val" != "C" && "$val" != "POSIX" ]]; then
        lang="${val%%_*}"
        lang="${lang%%.*}"
        lang="${lang%%@*}"
        lang="${lang,,}"
        break
      fi
    done
  fi

  # Gültige Sprache?
  local valid="en de es fr pt it nl pl tr ru uk ja ko zh ar hi"
  if [[ -z "$lang" || ! " $valid " == *" $lang "* ]]; then
    lang="en"
  fi

  I18N_LANG="$lang"
  export CLAU_LANG="$lang"
  export NANO_LOCALE_DIR="$CLAU_DIR/locales"

  # Alle Kataloge laden (benötigt für t() Fallunterscheidung)
  for l in en de es fr pt it nl pl tr ru uk ja ko zh ar hi; do
    i18n_load_sh "$l"
  done
}

t() {
  local key="$1"
  shift
  local text=""

  # Gewählte Sprache
  case "$I18N_LANG" in
    de) text="${I18N_DE[$key]:-}" ;;
    en) text="${I18N_EN[$key]:-}" ;;
    es) text="${I18N_ES[$key]:-}" ;;
    fr) text="${I18N_FR[$key]:-}" ;;
    pt) text="${I18N_PT[$key]:-}" ;;
    it) text="${I18N_IT[$key]:-}" ;;
    nl) text="${I18N_NL[$key]:-}" ;;
    pl) text="${I18N_PL[$key]:-}" ;;
    tr) text="${I18N_TR[$key]:-}" ;;
    ru) text="${I18N_RU[$key]:-}" ;;
    uk) text="${I18N_UK[$key]:-}" ;;
    ja) text="${I18N_JA[$key]:-}" ;;
    ko) text="${I18N_KO[$key]:-}" ;;
    zh) text="${I18N_ZH[$key]:-}" ;;
    ar) text="${I18N_AR[$key]:-}" ;;
    hi) text="${I18N_HI[$key]:-}" ;;
  esac

  # Fallback auf Englisch
  if [[ -z "$text" ]]; then
    text="${I18N_EN[$key]:-}"
  fi

  # Fallback auf Schlüsselname
  if [[ -z "$text" ]]; then
    text="$key"
  fi

  text="${text//\{NANO\}/$CLAU_NANO_NAME}"
  # Platzhalter ersetzen
  if [[ $# -gt 0 ]]; then
    printf "$text" "$@"
  else
    echo "$text"
  fi
}

# Skills: Anleitungen, die das Modell bei Bedarf lädt (kein Tool, keine Ausführung)
choose_skills_menu() {
  while true; do
    local d f names=() on="aus"
    for d in "$HOME/.claude/skills" "./.claude/skills"; do
      [[ -d "$d" ]] || continue
      for f in "$d"/*/SKILL.md; do
        [[ -f "$f" ]] && names+=("$(basename "$(dirname "$f")")")
      done
    done
    [[ ",${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}," == *",Skill,"* ]] && on="an"
    echo
    echo "Skills für dieses Verzeichnis ($(basename "$PWD")) — das Modell lädt sie nur, wenn die Aufgabe passt"
    echo "   1) [$([[ "$on" == "an" ]] && echo x || echo " ")] Skills erlauben (Skill-Tool, kostet ein Tool-Schema)"
    if [[ "${#names[@]}" -gt 0 ]]; then
      echo "   Gefunden (${#names[@]}): ${names[*]}"
    else
      echo "   Keine Skills gefunden (~/.claude/skills/<name>/SKILL.md oder ./.claude/skills/)."
    fi
    printf "Umschalten [1, 0=Zurück]: "
    local c; read -r c
    case "$c" in
      1)
        local cur="${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}"
        if [[ "$on" == "an" ]]; then
          cur="$(echo ",$cur," | sed 's/,Skill,/,/g; s/^,//; s/,$//')"
        else
          cur="$cur,Skill"
        fi
        CLAU_OWL_TOOLS="$cur"; save_config ;;
      *) return 0 ;;
    esac
  done
}

# Obermenü: Tools, MCP-Server und Skills getrennt verwalten
choose_tools_menu() {
  while true; do
    local ntools; ntools="$(echo "${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}" | tr ',' '\n' | grep -vc '^Skill$')"
    echo
    if [[ -n "${SESSION_TOOLS_SCOPE:-}" ]]; then echo "Fähigkeiten NUR für diese Session (${SESSION_TOOLS_SCOPE:0:8}…) — das Verzeichnis bleibt unverändert:"
    else echo "Fähigkeiten für dieses Verzeichnis ($(basename "$PWD")):"; fi
    echo "  1) Tools        eingebaute Werkzeuge (Read, Bash, …)         $ntools aktiv"
    echo "  2) MCP-Server   externe Programme mit eigenen Tools         Websuche: Propeller-Plugin, pi-Subagenten $([[ "${CLAU_PI_SUB:-0}" == "1" ]] && echo an || echo aus), Subagenten-Presets (spawn) $([[ "${CLAU_SPAWN_MCP:-0}" == "1" ]] && echo an || echo aus)"
    echo "  3) Skills       Anleitungen, die das Modell bei Bedarf lädt  $([[ ",${CLAU_OWL_TOOLS:-$CLAU_OWL_TOOLS_DEFAULT}," == *",Skill,"* ]] && echo an || echo aus)"
    echo "  0) Zurück"
    printf "Auswahl [1-3, Enter=Zurück]: "
    local c; read -r c
    case "$c" in
      1) choose_builtin_tools_menu ;;
      2) choose_mcp_menu ;;
      3) choose_skills_menu ;;
      *) return 0 ;;
    esac
  done
}

# Startet ein owl-Modell mit der gewählten CLI-Engine (nano oder Claude Code).
# 0 = Modell eines eigenen Anbieters (providers.py), IDs wie or-…, oa-…
_is_provider_model() { [[ "${1:-}" =~ ^(or|oa|gg|qp|al)- ]]; }

_run_owl() {
  _pi_bei_bedarf
  if [[ "$(effective_backend)" == "nano" ]]; then
    _nano_or_claude "$@"
  else
    run_owl_via_claude "$@"
  fi
}

# Verteiler für owl-Modelle: nano, wenn installiert und kein Team-Modus,
# sonst Claude Code (run_owl_via_claude). Team braucht Claude Code als
# Teamleiter (nano hat keine Team-Agenten).
_nano_or_claude() {
  local owl_id="$1"
  shift
  if team_active; then
    run_owl_via_claude "$owl_id" "$@"
  elif _ensure_nano && [[ -n "$NANO_BIN" ]]; then
    run_nano_session "$owl_id" "$@"
  elif _cpu_alt; then
    echo "Kein Rückfall auf Claude Code möglich: dieser Prozessor (kein SSE4.2) kann es nicht starten. Qode muss sich installieren lassen (siehe Meldung oben)." >&2
    exit 1
  else
    run_owl_via_claude "$owl_id" "$@"
  fi
}

# Headless-Verteiler: nano für normale Kurzaufträge; Fernsteuerung (CLAU_API_*)
# und Team-Modus brauchen Claude-Code-Optionen und bleiben dort.
_run_owl_headless() {
  local owl_id="$1" prompt="$2"
  if [[ "$(effective_backend)" == "nano" ]] && ! team_active \
     && [[ -z "${CLAU_API_SESSION_ID:-}" && -z "${CLAU_API_ROLE:-}" ]] \
     && _ensure_nano && [[ -n "$NANO_BIN" ]]; then
    run_nano_session "$owl_id" --force-context -p "$prompt"
  else
    run_owl_headless_via_claude "$owl_id" "$prompt"
  fi
}

# claude headless über owlAPI-Proxy
run_owl_headless_via_claude() {
  _claude_noetig "Dieser Headless-Lauf" || return 1
  local owl_id="$1"
  local prompt="$2"
  if [[ ! -f "$OWL_PROXY_SCRIPT" ]]; then
    echo "Fehler: owl_proxy.py nicht gefunden: $OWL_PROXY_SCRIPT" >&2
    exit 1
  fi

  # Pre-Flight: Session-Größe vs. Modell-Context-Window
  _pre_flight_check "$owl_id" || exit 1

  # Auto-Compact-Threshold: konfigurierbar
  local cw; cw="$(session_context_window "$owl_id")"
  _apply_compact_window "$cw" "owl:$owl_id" >/dev/null
  _owl_cc_context_env "$cw"

  # Token-Fresser deaktivieren
  token_saver_env >/dev/null

  # Tool-Blocking
  apply_tool_blocking

  local port
  _usage_begin "$@"
  port="$(_start_owl_proxy "$owl_id")"
  trap '_kill_owl_proxy' EXIT INT TERM
  sleep 0.6

  # Timeout-Konfiguration
  export BASH_DEFAULT_TIMEOUT_MS="${CLAU_TIMEOUT_DEFAULT:-1800000}"
  # Lange Antworten lokaler Modelle: Claude Codes Stream-Wächter ("The response stopped arriving") und
  # API-Timeout hochsetzen, mehr Wiederholungen bei Abbrüchen (Standardwerte sind für die Anthropic-API gedacht).
  if [[ "${CLAU_DURCHARBEITEN:-1}" == "1" ]]; then
    export CLAUDE_BYTE_STREAM_IDLE_TIMEOUT_MS="${CLAU_STREAM_IDLE_MS:-1800000}"
    export CLAUDE_STREAM_IDLE_TIMEOUT_MS="${CLAU_STREAM_IDLE_MS:-1800000}"
    export CLAUDE_STREAM_FIRST_BYTE_TIMEOUT_MS="${CLAU_STREAM_FIRST_BYTE_MS:-1800000}"
    export API_TIMEOUT_MS="${CLAU_API_TIMEOUT_MS:-3600000}"
    export CLAUDE_CODE_MAX_RETRIES="${CLAU_MAX_RETRIES:-10}"
  fi
  export BASH_MAX_TIMEOUT_MS="${CLAU_TIMEOUT_MAX:-7200000}"

  echo "Claude Code headless → Proxy :${port} → $(_is_provider_model "$owl_id" && echo Cloud-Anbieter || echo QuiteQue) (Modell $owl_id${cw:+, ctx=$cw})"
  if [[ -n "$cw" && "$cw" -lt 200000 ]]; then
    echo "Hinweis: Modell $owl_id hat $cw Token Kontext."
  fi

  local tool_args=()
  while IFS= read -r line; do tool_args+=("$line"); done < <(_owl_minimal_tool_args; _team_claude_args; _overlord_claude_args)
  while IFS= read -r line; do tool_args+=("$line"); done < <(_api_claude_args headless; _sparsam_claude_args)
  [[ "${HEADLESS_WEITER:-0}" == "1" ]] && tool_args+=(--continue)
  # Zusatzargumente je Aufruf (clau_delegate.py): NUL-getrennte Datei
  if [[ -n "${CLAU_HEADLESS_ARGS_FILE:-}" && -r "$CLAU_HEADLESS_ARGS_FILE" ]]; then
    local _xa
    while IFS= read -r -d '' _xa; do tool_args+=("$_xa"); done < "$CLAU_HEADLESS_ARGS_FILE"
  fi
  local perm_args=()
  [[ -n "${CLAU_API_SESSION_ID:-}" && "${DANGEROUS_SKIP:-0}" -eq 1 ]] && perm_args=(--dangerously-skip-permissions)
  # --interaction 0 ("alle Rechte") gilt auch headless; ohne das fragt claude -p jede Schreib-/Shell-Aktion
  # ab, die niemand beantworten kann. Als root nur mit CLAU_OWL_BYPASS=1 (wie interaktiv).
  if [[ "${INTERACTION_LEVEL:-2}" -eq 0 ]] && { [[ "$(id -u)" -ne 0 ]] || _owl_bypass_on; }; then
    perm_args=(--dangerously-skip-permissions --permission-mode bypassPermissions)
  fi
  if team_active; then
    team_export_env
    # Ohne Permission-Flag schickt claude für jeden Tool-Schritt eine
    # Klassifikator-Anfrage (~40k Tokens) ans sonnet-Alias = Ausführer-Modell
    # und belegt damit dessen Slots.
    [[ "${DANGEROUS_SKIP:-0}" -eq 1 ]] && perm_args=(--dangerously-skip-permissions)
  fi
  # Als root lässt Claude Code die Rechte-Option nur mit IS_SANDBOX=1 zu
  local sandbox=""; [[ "${#perm_args[@]}" -gt 0 && "$(id -u)" -eq 0 ]] && sandbox=1
  ANTHROPIC_BASE_URL="http://127.0.0.1:${port}" CLAUDE_CODE_AUTO_MODE_SERVER=0 IS_SANDBOX="$sandbox" \
  ANTHROPIC_API_KEY="sk-owl" \
  claude -p "$prompt" --model "$(_owl_cc_model "$cw")" "${perm_args[@]}" "${tool_args[@]}" || true

  _kill_owl_proxy
  _usage_report "$CLAU_USAGE_SID"
  trap - EXIT INT TERM
}

# Headless-/Projekt-Optionen
HEADLESS=0
TARGET_DIR=""
PROMPT_TEXT=""
EFFORT_LEVEL=""
MAX_TURNS=""
MAX_BUDGET_USD=""
DANGEROUS_SKIP=0
HEADLESS_WEITER=0   # --weiter: letzte Sitzung in diesem Ordner fortsetzen (claude --continue)
CLI_MODEL_OVERRIDE=""
CLI_BACKEND_OVERRIDE=""
IMPORT_MD_FILE=""
INTERACTION_LEVEL=""  # wird aus Config geladen; CLI --interaction überschreibt

# Git-Aktionstypen
GIT_ACTION=""
GIT_REPO_NAME=""

# Ausweich-Ablage für Ordner ohne Schreibrecht: pro Verzeichnis eine Datei im Home.
_conf_fallback_file() {
  local d="${XDG_CONFIG_HOME:-$HOME/.config}/clau/dirs"
  echo "${d}/$(pwd | tr -c 'A-Za-z0-9' '_').conf"
}

# Diese Einstellungen dürfen aus der Umgebung kommen und schlagen dann die
# .clau.conf (devport/VM, Fernsteuerung: CLAU_TEAM=1 clau ..., offline ohne
# Update-Check).
CLAU_ENV_OVERRIDES=(OWL_BASE_URL CLAU_TEAM CLAU_TEAM_LEAD_MODEL CLAU_TEAM_EXEC_MODEL CLAU_TEAM_MAX_AGENTS
  CLAU_TEAM_SLOTS_121 CLAU_TEAM_STATUS_URL CLAU_TEAM_SUBAGENTS CLAU_TEAM_SET CLAU_API CLAU_API_BIND CLAU_API_TOKEN
  CLAU_UPDATE_CHECK CLAU_SOLIDCRAFT CLAU_PICOGK CLAU_TRACE CLAU_ATOMIC_INSTALL CLAU_ATOMIC_HOME CLAU_ATOMIC_VERSION CLAU_ESC CLAU_ESC_TARGET CLAU_ESC_COMPACT CLAU_ESC_FEHLER CLAU_ESC_ABBRUECHE CLAU_ESC_SCHLEIFE CLAU_ESC_FENSTER CLAU_ESC_ZURUECK CLAU_OFFLINE CLAU_OWL_ROUTES CLAU_QQ_USER CLAU_MODEL_FAVS CLAU_OWL_TOOLS CLAU_PAPERLESS CLAU_PAPERLESS_URL CLAU_PI_SUB CLAU_PI_SUB_MODEL CLAU_PI_SUB_MAX CLAU_GITEA_PROJECT CLAU_SPAWN_MCP CLAU_A2A CLAU_WEBUI CLAU_WEBUI_PORT CLAU_LIST_MAX CLAU_OWL_BYPASS CLAU_SUDO CLAU_SUDO_MIN)

# Fragt die QuiteQue-Adresse ab und speichert sie global (~/.config/clau/clau.conf). $1=1: auch wenn schon eine gesetzt ist.
# Ohne Terminal (headless, tmux-Worker) wird nie gefragt.
_endpoints_abfragen() {
  local force="${1:-0}"
  if [[ "$force" != "1" ]]; then
    # Nachfragen, wenn noch keine Adresse da ist – oder die gespeicherte gar keine sein kann (Tippfehler)
    [[ "$OWL_BASE_URL" == "$CLAU_QQ_PLATZHALTER" ]] || ! _qq_adresse_pruefen "$OWL_BASE_URL" >/dev/null || return 0
    [[ "$OWL_BASE_URL" == "$CLAU_QQ_PLATZHALTER" ]] || echo "⚠️  Gespeicherte QuiteQue-Adresse „$OWL_BASE_URL“ ist ungültig."
    [[ "${CLAU_OFFLINE:-0}" == "1" ]] && return 0
  fi
  if ! [[ -t 0 && -t 1 ]]; then
    [[ "$force" == "1" ]] || echo "ℹ️  clau: keine QuiteQue-Adresse hinterlegt – einmal 'clau --setup-endpoints' im Terminal ausführen." >&2
    return 0
  fi
  local u cur="" ja versuch
  [[ "$OWL_BASE_URL" == "$CLAU_QQ_PLATZHALTER" ]] || cur="$OWL_BASE_URL"
  echo
  echo "QuiteQue/owlAPI-Adresse (Basis-URL, z.B. http://rechner:7077) – gespeichert in $CLAU_GLOBAL_CONF"
  for versuch in 1 2 3; do
    printf "Adresse%s: " "${cur:+ [$cur]}"
    IFS= read -r u || return 0
    u="${u:-$cur}"
    if [[ -z "$u" ]]; then echo "  Übersprungen – später: clau --setup-endpoints"; return 0; fi
    if ! u="$(_qq_adresse_pruefen "$u")"; then
      echo "  Das ist keine gültige Adresse (z. B. 11.0.0.13, rechner:7077 oder http://rechner:7077) – bitte neu eingeben."
      continue
    fi
    echo "  Verwende $u"
    if curl -s -m 5 -o /dev/null "$u/v1/models" 2>/dev/null; then
      OWL_BASE_URL="$u"; _global_conf_schreiben
      echo "  ✓ gespeichert, QuiteQue antwortet."; return 0
    fi
    printf "  QuiteQue antwortet unter %s nicht. Trotzdem speichern? [j/N]: " "$u"
    IFS= read -r ja || return 0
    if [[ "$ja" == [jJyY]* ]]; then
      OWL_BASE_URL="$u"; _global_conf_schreiben
      echo "  Gespeichert (ändern: clau --setup-endpoints)."; return 0
    fi
    echo "  Nicht gespeichert – bitte neu eingeben (leer = überspringen)."
  done
  echo "  Nichts gespeichert – später: clau --setup-endpoints"
}

# Prüft und vervollständigt eine QuiteQue-Adresse: „rechner“, „rechner:7077“, „11.0.0.13“, „http(s)://…“.
# Ausgabe: http(s)://host[:port] ohne Schrägstrich am Ende; rc 1 bei Unsinn (z. B. „11.o.0“, Leerzeichen).
_qq_adresse_pruefen() {
  local u="${1%/}" rest host
  [[ "$u" == *://* ]] || { [[ "$u" =~ :[0-9]+$ ]] || u="$u:7077"; u="http://$u"; }
  [[ "$u" =~ ^https?://([A-Za-z0-9._-]+)(:[0-9]{1,5})?(/[^[:space:]]*)?$ ]] || return 1
  host="${BASH_REMATCH[1]}"
  # Nur Ziffern und Punkte, oder eine Ziffernfolge mit Punkt (wie 11.o.0): dann muss es eine echte IPv4 sein
  if [[ "$host" =~ ^[0-9.]+$ || "$host" =~ ^[0-9]+\. ]]; then
    [[ "$host" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
    for rest in "${BASH_REMATCH[@]:1}"; do [[ "$rest" -le 255 ]] || return 1; done
  fi
  [[ "$host" != .* && "$host" != *. && "$host" != *..* ]] || return 1
  echo "$u"
}

# Merkt sich den geladenen Stand der globalen Werte
_global_snapshot() {
  local _k
  for _k in "${CLAU_GLOBAL_KEYS[@]}"; do
    if [[ -n "${!_k+x}" ]]; then _GSNAP[$_k]="${!_k}"; else unset "_GSNAP[$_k]"; fi
  done
}

# Gibt die globalen Schlüssel einer Config-Datei als KEY\0WERT\0 aus (Datei wird in einer Unter-Shell geladen)
_conf_werte() {
  ( set +eu
    for k in "${CLAU_GLOBAL_KEYS[@]}"; do unset "$k"; done      # nur das, was wirklich in der Datei steht
    source "$1" 2>/dev/null
    for k in "${CLAU_GLOBAL_KEYS[@]}"; do [[ -n "${!k+x}" ]] && printf '%s\0%s\0' "$k" "${!k}"; done ) || true
}

# Globale Schlüssel, die in der Ordner-Config $1 bewusst anders stehen als in der globalen Datei (echte Ordner-Überschreibung).
# Alles, was dort nur eine Kopie des globalen Werts ist, fliegt beim Speichern raus.
_dir_ueberschreibungen() {
  local k v; local -A d=() g=()
  while IFS= read -r -d '' k && IFS= read -r -d '' v; do d[$k]="$v"; done < <(_conf_werte "$1")
  if [[ -r "$CLAU_GLOBAL_CONF" ]]; then
    while IFS= read -r -d '' k && IFS= read -r -d '' v; do g[$k]="$v"; done < <(_conf_werte "$CLAU_GLOBAL_CONF")
  fi
  for k in "${!d[@]}"; do
    [[ "$k" == "OWL_BASE_URL" && "${d[$k]}" == "$CLAU_QQ_PLATZHALTER" ]] && continue   # Platzhalter ist keine Überschreibung
    [[ -n "${g[$k]+x}" && "${g[$k]}" == "${d[$k]}" ]] || printf '%s\n' "$k"
  done
}

# Schreibt die globale Datei. Bestehende Datei: nur Werte ändern, die sich seit dem Laden geändert haben
# (so überschreibt eine zweite, parallele Sitzung nichts mit ihrem veralteten Stand). Neue Datei: alle gesetzten Werte.
_global_conf_schreiben() {
  local d; d="$(dirname "$CLAU_GLOBAL_CONF")"
  mkdir -p "$d" 2>/dev/null || return 0
  local k v; local -A cur=()
  local neu=1
  if [[ -r "$CLAU_GLOBAL_CONF" ]]; then
    neu=0
    while IFS= read -r -d '' k && IFS= read -r -d '' v; do cur[$k]="$v"; done < <(_conf_werte "$CLAU_GLOBAL_CONF")
  fi
  local tmp; tmp="$(mktemp "$d/.clau.conf.XXXXXX" 2>/dev/null)" || return 0
  {
    echo "# clau: globale Einstellungen dieser Maschine (liegt nicht im Git, enthält ggf. Tokens)."
    echo "# Projektbezogenes (Modell, Session, Tools) steht in .clau.conf im Arbeitsordner."
    for k in "${CLAU_GLOBAL_KEYS[@]}"; do
      if [[ "$neu" -eq 0 && -n "${cur[$k]+x}" ]]; then
        # geändert seit dem Laden? dann der aktuelle Wert, sonst der in der Datei
        if [[ -n "${!k+x}" && "${!k}" != "${_GSNAP[$k]-}" ]]; then v="${!k}"; else v="${cur[$k]}"; fi
        # Der Platzhalter ersetzt nie eine echte gespeicherte Adresse
        [[ "$k" == "OWL_BASE_URL" && "$v" == "$CLAU_QQ_PLATZHALTER" ]] && v="${cur[$k]}"
      elif [[ -n "${!k+x}" ]]; then
        [[ "$neu" -eq 0 && "${!k}" == "${_GSNAP[$k]-}" ]] && continue
        [[ "$k" == "OWL_BASE_URL" && "${!k}" == "$CLAU_QQ_PLATZHALTER" ]] && continue
        v="${!k}"
      else
        continue
      fi
      printf '%s="%s"\n' "$k" "$(_conf_q "$v")"
    done
  } > "$tmp" && chmod 600 "$tmp" && mv -f "$tmp" "$CLAU_GLOBAL_CONF" || rm -f "$tmp"
  _global_snapshot
}

# Modelle je Rolle (rollen.py): _rolle <agent|subagent|nanobot> <modell|harness|effort> → Wert oder leer
# Sitzung/Ordner (CLAU_ROLLE_<ROLLE>_<FELD>) gehen vor der globalen Datei
_rolle() {
  local _rv="CLAU_ROLLE_${1^^}_${2^^}"
  if [[ -n "${!_rv:-}" ]]; then printf '%s\n' "${!_rv}"; return 0; fi
  python3 "$CLAU_DIR/rollen.py" wert "$1" "$2" 2>/dev/null || true
}

# Fragt einen Rollenwert ab und speichert ihn (Subagent-Modell/-Denktiefe auf Wunsch nur für den Ordner)
_rolle_wert_fragen() {
  local r="$1" f="$2" v
  case "$f" in
    modell)  echo "Modell, z. B. sonnet, opus, haiku, owl:141, owl:45 (ID aus der Modellliste). Leer = Standard." ;;
    harness) echo "Harness: claude | nano | opencode | atomic | pi. Leer = Standard (claude)." ;;
    effort)  echo "Denktiefe: low | medium | high | max. Leer = Standard." ;;
    parallel) echo "Anzahl gleichzeitiger Harness-Sitzungen (1-32). Leer = 1. Wirkt nach Neustart des Sitzungsdienstes." ;;
    debug)   echo "Meldestufe: 0 = alles aus dem Harness, 1 = jeder Denkschritt, 2 = jeder erledigte Punkt, 3 = nur Endbericht. Leer = 3." ;;
    werkzeugmeldungen) echo "ja = der Bot schreibt bei jedem Werkzeug „Moment, ich …“; nein (Standard) = still arbeiten. Leer = nein." ;;
    besinnung) echo "Tausend Token (geschätzt), die der Bot in einer Antwort verbrauchen darf, bevor er einen Hinweis zum Innehalten bekommt (0 = aus). Leer = 40." ;;
    statusmeldung) echo "Minuten zwischen Statusmeldungen, solange eine Sitzung arbeitet (0 = aus). Leer = 20." ;;
  esac
  printf "Neuer Wert: "; read -r v
  local _ebene=g
  if [[ "$r" == subagent && ( "$f" == modell || "$f" == effort ) ]]; then
    printf "Gilt für: g = ganzer Rechner, o = nur diesen Ordner (.clau.conf) [g]: "; read -r _ebene
  fi
  if [[ "$_ebene" == o ]]; then
    local _rv="CLAU_ROLLE_${r^^}_${f^^}"; printf -v "$_rv" '%s' "$v"; save_config && echo "✅ für diesen Ordner gespeichert"
  else
    python3 "$CLAU_DIR/rollen.py" setze "$r" "$f=$v" >/dev/null && echo "✅ gespeichert" || true
  fi
}

# Menü „Plugins“ (Hauptmenü g): installierte Plugins sehen, an/aus schalten, einrichten,
# neue installieren, aktualisieren, entfernen. Aus = installiert, aber nicht eingehängt.
_plugins_menu() {
  local c
  while true; do
    echo
    echo "Plugins (an = wird beim Start eingehängt; aus = installiert, aber inaktiv):"
    local -a pnamen=()
    local k=0 pn titel zust ort mk hinweis
    while IFS=$'\t' read -r pn titel zust ort mk; do
      [[ -n "$pn" ]] || continue
      k=$((k + 1)); pnamen+=("$pn")
      hinweis=""
      [[ "$mk" == *unvollstaendig* ]] && hinweis+=" ⚠ Einrichtung unvollständig"
      [[ "$mk" == *fehlt:* ]] && hinweis+=" ⚠ fehlt: ${mk##*fehlt:}"
      printf '  %2d) [%s] %-14s %s%s\n' "$k" "$([[ "$zust" == an ]] && echo x || echo ' ')" "$pn" "$titel" "$hinweis"
      printf '        %s%s\n' "$ort" "$([[ "$mk" == *repo* ]] && echo " · Git-Repo (aktualisierbar)" || true)"
    done < <(python3 "$PLUGINS_SCRIPT" menue-liste 2>/dev/null)
    [[ "$k" -eq 0 ]] && echo "  (keine Plugins gefunden)"
    echo "  n) neues Plugin installieren   u) aktualisieren   r) entfernen   0) Zurück"
    printf "Auswahl [Nr = umschalten/einrichten, n u r 0]: "; read -r c
    case "$c" in
      [1-9]|[1-9][0-9])
        if [[ "$c" -ge 1 && "$c" -le ${#pnamen[@]} ]]; then
          _plugin_detail_menu "${pnamen[$((c - 1))]}"
        else
          echo "Kein Plugin mit der Nummer $c."
        fi ;;
      n|N)
        printf "Quelle (Git-URL oder lokaler Pfad): "; read -r c
        [[ -n "$c" ]] && python3 "$PLUGINS_SCRIPT" add "$c" ;;
      u|U)
        printf "Welches Plugin aktualisieren (Name, leer = alle Git-Repo-Plugins): "; read -r c
        python3 "$PLUGINS_SCRIPT" update ${c:+"$c"} ;;
      r|R)
        printf "Plugin entfernen (Name; nur Benutzer-Plugins): "; read -r c
        [[ -n "$c" ]] && python3 "$PLUGINS_SCRIPT" remove "$c" ;;
      *) return 0 ;;
    esac
  done
}

# Ein Plugin: Zustand umschalten, einrichten, Fach-Agent starten, Herkunft zeigen.
_plugin_detail_menu() {
  local name="$1" c zust mk titel ort
  while true; do
    local zeile; zeile="$(python3 "$PLUGINS_SCRIPT" menue-liste 2>/dev/null | awk -F'\t' -v n="$name" '$1==n')"
    [[ -n "$zeile" ]] || { echo "Plugin $name ist nicht mehr vorhanden."; return 0; }
    IFS=$'\t' read -r _ titel zust ort mk <<< "$zeile"
    echo
    echo "────────────────────────────────────────────────────────────────"
    echo "Plugin $name — $titel"
    echo "────────────────────────────────────────────────────────────────"
    printf '  %-11s %s\n' "Zustand" "$([[ "$zust" == an ]] && echo "an (wird eingehängt)" || echo "aus (installiert, inaktiv)")"
    printf '  %-11s %s\n' "Herkunft" "$ort"
    [[ "$mk" == *repo* ]] && printf '  %-11s %s\n' "Git" "$(python3 "$PLUGINS_SCRIPT" repo-list 2>/dev/null | grep -E "^$name " | sed 's/.*  //')"
    [[ "$mk" == *fehlt:* ]] && printf '  %-11s ⚠ %s\n' "Fehlt" "${mk##*fehlt:}"
    echo
    echo "  1) Umschalten (an ↔ aus)"
    [[ "$mk" == *einrichtung* ]] && echo "  2) Einrichten (Ordner, Token, Modelle …)$([[ "$mk" == *unvollstaendig* ]] && echo "   ⚠ unvollständig")"
    [[ "$mk" == *agent* ]] && echo "  3) Fach-Agent starten"
    [[ "$mk" == *dienst* ]] && echo "  4) Dienst-Status"
    local -a atit=() abef=(); local at ab ai
    if [[ "$mk" == *aktionen* ]]; then
      while IFS=$'\t' read -r at ab; do atit+=("$at"); abef+=("$ab"); done < <(python3 "$PLUGINS_SCRIPT" aktionen "$name" 2>/dev/null)
      for ai in "${!atit[@]}"; do printf '  %d) %s   (clau %s)\n' "$((ai + 5))" "${atit[$ai]}" "${abef[$ai]}"; done
    fi
    echo "  0) Zurück"
    printf "Auswahl: "; read -r c
    if [[ "$c" =~ ^[0-9]+$ && "$c" -ge 5 && "$((c - 5))" -lt "${#atit[@]}" ]]; then
      local -a aargs; read -ra aargs <<< "${abef[$((c - 5))]}"
      "$0" "${aargs[@]}" || true
      printf "Weiter mit Enter … "; read -r _
      continue
    fi
    case "$c" in
      1) _plugin_menu_umschalten "$name" ;;
      2) [[ "$mk" == *einrichtung* ]] && python3 "$PLUGINS_SCRIPT" einrichten "$name" ;;
      3) [[ "$mk" == *agent* ]] && _plugin_agent_starten "$name" ;;
      4) if [[ "$mk" == *dienst* ]]; then
           local d; d="$(python3 "$PLUGINS_SCRIPT" dienst "$name")"
           systemctl --user status "$d" --no-pager 2>&1 | head -12
         fi ;;
      *) return 0 ;;
    esac
  done
}

# Menü „Subagenten“ (Hauptmenü s): alles zu Subagenten an einer Stelle
# Presets in die globalen Felder P_NAMEN / P_ZEILEN laden (gleiche Reihenfolge)
_presets_laden() {
  P_NAMEN=(); P_ZEILEN=()
  local pn
  while IFS= read -r pn; do [[ -n "$pn" ]] && P_NAMEN+=("$pn"); done < <(python3 "$CLAU_DIR/rollen.py" preset-namen 2>/dev/null)
  while IFS= read -r pn; do [[ -n "$pn" ]] && P_ZEILEN+=("$pn"); done < <(python3 "$CLAU_DIR/rollen.py" presets 2>/dev/null)
}

# Nummer oder dNr eines Presets behandeln: 5 = bearbeiten, d5 = sofort löschen. rc 0 = behandelt.
_preset_nr_aktion() {
  local c="$1" nr
  case "$c" in
    [dD][0-9]*)
      nr="${c:1}"
      if [[ "$nr" =~ ^[0-9]+$ && "$nr" -ge 1 && "$nr" -le ${#P_NAMEN[@]} ]]; then
        python3 "$CLAU_DIR/rollen.py" preset-weg "${P_NAMEN[$((nr - 1))]}" >/dev/null && echo "✅ gelöscht: ${P_NAMEN[$((nr - 1))]}"
      else echo "Kein Preset mit der Nummer $nr."; fi
      return 0 ;;
    [0-9]|[0-9][0-9]|[0-9][0-9][0-9])
      [[ "$c" != 0 ]] || return 1
      if [[ "$c" -ge 1 && "$c" -le ${#P_NAMEN[@]} ]]; then _preset_detail_menu "${P_NAMEN[$((c - 1))]}"
      else echo "Kein Preset mit der Nummer $c."; fi
      return 0 ;;
  esac
  return 1
}

# Menü „Subagenten“: oben die Presets als Liste (Nr = bearbeiten, dNr = löschen, m = mehr/weniger),
# darunter die Einstellungen mit Buchstaben.
_subagenten_menu() {
  local c mehr=0 kurz=6 k n
  while true; do
    _presets_laden
    echo
    echo "Subagenten (gilt für diesen Rechner; im Sitzungsmenü Taste u nur für eine Sitzung):"
    python3 "$CLAU_DIR/rollen.py" zeigen | grep -E "^subagent" | sed 's/^/  /'
    echo
    echo "Presets (Harness, Modell, Denktiefe, Info):"
    n=${#P_NAMEN[@]}
    if [[ "$n" -eq 0 ]]; then
      echo "  (keine – mit v die Vorschläge übernehmen)"
    else
      for ((k = 1; k <= n; k++)); do
        [[ "$mehr" -eq 0 && "$k" -gt "$kurz" ]] && { echo "  … $((n - kurz)) weitere – m zeigt alle"; break; }
        printf '  %2d) %s\n' "$k" "${P_ZEILEN[$((k - 1))]:-${P_NAMEN[$((k - 1))]}}"
      done
    fi
    if [[ "$n" -gt 0 && "${CLAU_SPAWN_MCP:-0}" != "1" ]]; then
      echo "  ! Der Hauptagent sieht diese Presets nur mit dem MCP „Subagenten“: Hauptmenü x → 8 einschalten (gilt für dieses Verzeichnis)"
      echo "    und die Session danach neu starten (MCPs werden nur beim Start geladen)."
    fi
    echo "  Nr) bearbeiten   d<Nr>) löschen (sofort)   n) neu   v) Vorschläge   m) mehr/weniger   z) Plugin zuordnen"
    echo "  o) Modell   t) Denktiefe   g) gleichzeitige Sitzungen   s) Meldestufe   l) laufende anzeigen   x) einen beenden   0) Zurück"
    printf "Auswahl: "; read -r c
    _preset_nr_aktion "$c" && continue
    case "$c" in
      m|M) mehr=$((1 - mehr)) ;;
      n|N) _preset_neu "" ;;
      v|V) python3 "$CLAU_DIR/rollen.py" preset-vorschlaege | head -1 || true; _pi_bei_bedarf ;;
      z|Z) _preset_plugin_zuordnen ;;
      o|O) _rolle_wert_fragen subagent modell ;;
      t|T) _rolle_wert_fragen subagent effort ;;
      g|G) _rolle_wert_fragen subagent parallel ;;
      s|S) _rolle_wert_fragen subagent debug ;;
      l|L) "$0" --spawn-list || true ;;
      x|X) printf "ID oder Name: "; read -r c; [[ -z "$c" ]] || "$0" --spawn-stop "$c" || true ;;
      *) return 0 ;;
    esac
  done
}

# Menü „Modelle je Rolle“: welches Modell/Harness dieser Rechner für Agent, Subagent und Telegram-Bot nimmt
_rollen_menu() {
  local c r f v
  while true; do
    echo
    echo "Modelle je Rolle (gilt für diesen Rechner; -m, .clau.conf und Vorlagen gehen vor):"
    python3 "$CLAU_DIR/rollen.py" zeigen | sed 's/^/  /'
    echo "  1) Agent: Modell     2) Agent: Harness     3) Agent: Denktiefe"
    echo "  4) Subagent: Modell  5) Subagent: Denktiefe"
    echo "  6) Telegram-Bot: Modell (wirkt nach Neustart des Bots)"
    echo "  7) Subagenten-Presets (erlaubte Harness+Modell-Paare, Zuordnung je Plugin)"
    echo "  8) Subagenten: gleichzeitige Harness-Sitzungen (Standard 1; der Bot zählt nicht mit)"
    echo "  9) Subagenten: Meldestufe an den Nutzer (0 alles, 1 jeder Denkschritt, 2 jeder erledigte Punkt, 3 nur Endbericht)"
    echo " 10) Telegram-Bot: Statusmeldung „ich bin noch dran“ alle N Minuten (0 = aus)"
    echo " 11) Telegram-Bot: Besinnungs-Hinweis nach N tausend Token in einer Antwort (Standard 40, 0 = aus; nach Neustart des Bots)"
    echo " 12) Telegram-Bot: „Moment, ich …“-Zwischenmeldungen zu Werkzeugaufrufen (ja|nein, Standard nein; nach Neustart des Bots)"
    echo "  0) Zurück"
    printf "Auswahl [0-12]: "; read -r c
    case "$c" in
      7) _presets_menu; continue ;;
      1) r=agent f=modell ;;    2) r=agent f=harness ;;   3) r=agent f=effort ;;
      4) r=subagent f=modell ;; 5) r=subagent f=effort ;; 6) r=nanobot f=modell ;;
      8) r=subagent f=parallel ;; 9) r=subagent f=debug ;; 10) r=nanobot f=statusmeldung ;; 11) r=nanobot f=besinnung ;; 12) r=nanobot f=werkzeugmeldungen ;;
      *) return 0 ;;
    esac
    _rolle_wert_fragen "$r" "$f"
  done
}

# Menü „Subagenten-Presets“: Liste pflegen (rollen.py preset …) und je Plugin erlauben (…_SUB_PRESETS).
# Nummer wählen = dieses Preset Feld für Feld bearbeiten (_preset_detail_menu).
_presets_menu() {
  local c pl liste
  while true; do
    echo
    echo "Subagenten-Presets (Name, Harness, Modell, Denktiefe, Info):"
    local -a namen=() zeilen=()
    local k=0 pn
    while IFS= read -r pn; do
      [[ -n "$pn" ]] || continue
      namen+=("$pn")
    done < <(python3 "$CLAU_DIR/rollen.py" preset-namen 2>/dev/null)
    while IFS= read -r pn; do
      [[ -n "$pn" ]] || continue
      zeilen+=("$pn")
    done < <(python3 "$CLAU_DIR/rollen.py" presets 2>/dev/null)
    for pn in "${namen[@]}"; do
      k=$((k + 1))
      printf '  %2d) %s\n' "$k" "${zeilen[$((k - 1))]:-$pn}"
    done
    [[ "$k" -eq 0 ]] && echo "  (keine – mit v die Vorschläge übernehmen)"
    echo "  n) neu   l) löschen   z) einem Plugin zuordnen   v) Vorschläge übernehmen   0) Zurück"
    printf "Auswahl [Nr, n l z v 0]: "; read -r c
    P_NAMEN=("${namen[@]}")
    _preset_nr_aktion "$c" && continue
    case "$c" in
      n|N) _preset_neu "" ;;
      v|V) python3 "$CLAU_DIR/rollen.py" preset-vorschlaege | head -1 || true ;;
      l|L)
        printf "Preset löschen (Name): "; read -r pn; [[ -n "$pn" ]] || continue
        python3 "$CLAU_DIR/rollen.py" preset-weg "$pn" >/dev/null && echo "✅ gelöscht" || true ;;
      z|Z) _preset_plugin_zuordnen ;;
      *) return 0 ;;
    esac
  done
}

# Preset einem Plugin zuweisen: Plugins mit Feld …_SUB_PRESETS zur Auswahl, dann Presets ankreuzen.
_preset_plugin_zuordnen() {
  local -a pnamen=() paktuell=()
  local zeile pn zu
  while IFS=$'\t' read -r pn zu; do
    [[ -n "$pn" ]] || continue
    pnamen+=("$pn"); paktuell+=("$zu")
  done < <(python3 "$CLAU_DIR/rollen.py" plugin-presets-uebersicht 2>/dev/null)
  if [[ ${#pnamen[@]} -eq 0 ]]; then
    echo "Kein Plugin kann Subagenten-Presets zugewiesen bekommen (Feld …_SUB_PRESETS fehlt überall)."
    return 0
  fi
  echo
  echo "Diesem Plugin Presets zuweisen:"
  local k=0
  for pn in "${pnamen[@]}"; do
    k=$((k + 1))
    printf '  %2d) %-14s %s\n' "$k" "$pn" "${paktuell[$((k - 1))]:-(keine)}"
  done
  printf "Auswahl [1-%d, 0=Zurück]: " "${#pnamen[@]}"; read -r zeile
  [[ "$zeile" =~ ^[0-9]+$ ]] || return 0
  [[ "$zeile" -ge 1 && "$zeile" -le ${#pnamen[@]} ]] || { echo "Ungültige Auswahl."; return 0; }
  local ziel="${pnamen[$((zeile - 1))]}"
  echo
  echo "Erlaubte Presets für $ziel (Nummern mit Komma, z. B. 1 3; leer = keine):"
  local -a alle=() t
  while IFS= read -r t; do
    [[ -n "$t" ]] || continue
    alle+=("$t")
    printf '  %2d) %s\n' "${#alle[@]}" "$t"
  done < <(python3 "$CLAU_DIR/rollen.py" preset-namen 2>/dev/null)
  if [[ ${#alle[@]} -eq 0 ]]; then
    echo "  Es gibt noch keine Presets."
    return 0
  fi
  printf "Auswahl: "; read -r zu
  local -a erlaubt=()
  for t in $(echo "$zu" | tr ',' ' '); do
    if [[ "$t" =~ ^[0-9]+$ && "$t" -ge 1 && "$t" -le ${#alle[@]} ]]; then
      erlaubt+=("${alle[$((t - 1))]}")
    elif [[ -n "$t" ]]; then
      echo "  Unbekannt: $t (weder Nummer noch vorhandener Preset-Name) — übersprungen."
    fi
  done
  local liste; liste="$(IFS=,; echo "${erlaubt[*]}")"
  python3 "$CLAU_DIR/rollen.py" plugin-presets "$ziel" "$liste" && echo "✅ gespeichert (wirkt bei der nächsten Sitzung)" || true
}

# Neues Preset anlegen: Name, Harness und Modell sind Pflicht (rollen.py lehnt sonst ab),
# danach ins Detail-Menü für Denktiefe, Info, nur_lesen und Prompt.
_preset_neu() {
  local n="${1:-}" h m
  if [[ -z "$n" ]]; then
    printf "Name (a-z, 0-9, -, _): "; read -r n
    [[ -n "$n" ]] || return 0
  fi
  if ! [[ "$n" =~ ^[a-z0-9][a-z0-9_-]{0,31}$ ]]; then
    echo "Ungültiger Name: nur a-z, 0-9, _ und -, max. 32 Zeichen, Beginn mit Buchstabe oder Ziffer."
    return 0
  fi
  if python3 "$CLAU_DIR/rollen.py" preset-json "$n" 2>/dev/null | grep -q '"harness"'; then
    printf "Preset %s gibt es schon — bearbeiten? [J/n]: " "$n"; read -r h
    [[ "${h,,}" == n* ]] && return 0
    _preset_detail_menu "$n"
    return 0
  fi
  printf "Harness [pi|claude]: "; read -r h
  case "$h" in pi|claude) ;; *) echo "Harness muss pi oder claude sein."; return 0 ;; esac
  m="$(_modell_waehlen)" || return 0
  [[ -n "$m" ]] || { echo "Ohne Modell geht es nicht."; return 0; }
  if python3 "$CLAU_DIR/rollen.py" preset "$n" "harness=$h" "modell=$m" >/dev/null 2>&1; then
    echo "✅ angelegt — die übrigen Felder jetzt einzeln setzen"
    _preset_detail_menu "$n"
  else
    python3 "$CLAU_DIR/rollen.py" preset "$n" "harness=$h" "modell=$m" 2>&1 >/dev/null | sed 's/^/  ✗ /'
  fi
}

# Ein Preset bearbeiten: Feld für Feld, Enter behält den aktuellen Wert, "-" löscht ihn.
_preset_detail_menu() {
  local name="$1" c feld v
  while true; do
    local json; json="$(python3 "$CLAU_DIR/rollen.py" preset-json "$name" 2>/dev/null)"
    echo
    echo "────────────────────────────────────────────────────────────────"
    echo "Preset $name"
    echo "────────────────────────────────────────────────────────────────"
    python3 - "$json" <<'PY_DETAIL' | sed 's/^/  /'
import json, sys
try:
    p = json.loads(sys.argv[1] or "{}")
except ValueError:
    p = {}
harness = p.get("harness") or ""
print("  1) Harness    : %s" % (harness or "(noch nicht gesetzt)"))
print("  2) Modell     : %s" % (p.get("modell") or "(noch nicht gesetzt)"))
# effort wirkt nur bei claude, nur_lesen nur bei pi
eff = p.get("effort") or "(keine)"
if harness == "pi":
    eff += "   – wirkt nur bei Harness claude"
print("  3) Denktiefe  : %s" % eff)
print("  4) Info       : %s" % (p.get("info") or "(keine)"))
nl = "ja" if p.get("nur_lesen") else "nein"
if harness == "claude":
    nl += "   – wirkt nur bei Harness pi"
print("  5) Nur lesen  : %s" % nl)
pr = p.get("prompt") or ""
print("  6) Prompt     : %s" % ("%d Zeichen" % len(pr) if pr else "(keiner)"))
if pr:
    for zeile in pr.splitlines()[:6]:
        print("     │ %s" % zeile[:100])
    if len(pr.splitlines()) > 6:
        print("     │ … (%d Zeilen insgesamt)" % len(pr.splitlines()))
PY_DETAIL
    echo "  u) umbenennen   d) löschen   0) Zurück"
    printf "Feld ändern [1-6, u, d, 0]: "; read -r c
    case "$c" in
      1) feld=harness
         printf "Harness [pi|claude, - = löschen]: "; read -r v ;;
      2) feld=modell
         v="$(_modell_waehlen)" || continue
         [[ -n "$v" ]] || continue ;;
      3) feld=effort
         printf "Denktiefe [low|medium|high|max, - = keine]: "; read -r v ;;
      4) feld=info
         printf "Info (kurz, - = löschen): "; read -r v ;;
      5) feld=nur_lesen
         printf "Nur lesen [ja|nein]: "; read -r v ;;
      6) feld=prompt
         v="$(_preset_prompt_editieren "$name")"
         if [[ -z "$v" && -n "$(python3 "$CLAU_DIR/rollen.py" preset-prompt "$name" 2>/dev/null)" ]]; then
           printf "Prompt ist jetzt leer. Wirklich löschen? [j/N]: "; read -r c
           [[ "${c,,}" == j* ]] || continue
         fi ;;
      u|U)
         printf "Neuer Name (a-z, 0-9, -, _): "; read -r v
         [[ -n "$v" ]] || continue
         if python3 "$CLAU_DIR/rollen.py" preset-umbenennen "$name" "$v" >/dev/null 2>&1; then
           echo "✅ umbenannt: $name → $v (Plugin-Zuordnungen mitgezogen)"
           name="$v"
         else
           python3 "$CLAU_DIR/rollen.py" preset-umbenennen "$name" "$v" 2>&1 >/dev/null | sed 's/^/  ✗ /'
         fi
         continue ;;
      d|D)
         printf "Preset %s wirklich löschen? [j/N]: " "$name"; read -r v
         [[ "${v,,}" == j* ]] && python3 "$CLAU_DIR/rollen.py" preset-weg "$name" >/dev/null && echo "✅ gelöscht"
         return 0 ;;
      *) return 0 ;;
    esac
    if [[ "$v" == "-" ]]; then v=""; fi
    if python3 "$CLAU_DIR/rollen.py" preset "$name" "$feld=$v" >/dev/null 2>&1; then
      echo "✅ gespeichert"
    else
      python3 "$CLAU_DIR/rollen.py" preset "$name" "$feld=$v" 2>&1 >/dev/null | sed 's/^/  ✗ /'
    fi
  done
}

# Modell aus dem normalen Portfolio wählen (wie Hauptmenü w): Claude 1-4,
# QuiteQue per ID/9/c/0, eigene Anbieter per Kennung qp1/or1…, oder owl:… direkt.
# Liefert die Modell-Spec auf stdout (leer = Abbruch/Enter). Anzeige auf stderr,
# damit der Aufrufer nur den Wert bekommt.
_modell_waehlen() {
  local rows=() line id st own ctx price name
  while IFS= read -r line; do [[ -n "$line" ]] && rows+=("$line"); done < <(_modell_portfolio 2>/dev/null)
  local prov=() pid pname pctx pmodel
  while IFS= read -r line; do [[ -n "$line" ]] && prov+=("$line"); done < <(python3 "$CLAU_DIR/providers.py" list 2>/dev/null)
  local -A kennung_id=() anbieter_nr=()
  local kn aid
  for line in "${prov[@]}"; do
    IFS=$'\t' read -r pid pname pctx pmodel <<< "$line"
    aid="${pid%%-*}"
    anbieter_nr[$aid]=$(( ${anbieter_nr[$aid]:-0} + 1 ))
    kennung_id["${aid}${anbieter_nr[$aid]}"]="$pid"
  done
  {
    echo
    echo "Modell wählen (wie im Hauptmenü w):"
    echo "  1) haiku   2) sonnet   3) opus   4) fable   (Claude-Abo)"
    echo "  9) Universal owl:222   c) Sabi owl:141   0) Free-Plan owl:free"
    if [[ "${#prov[@]}" -gt 0 ]]; then
      echo "  --- Eigene Anbieter (API-Key/Abo) ---"
      local prev="" nr=0
      for line in "${prov[@]}"; do
        IFS=$'\t' read -r pid pname pctx pmodel <<< "$line"
        aid="${pid%%-*}"
        if [[ "$pname" != "$prev" ]]; then echo "  · $pname"; prev="$pname"; nr=0; fi
        nr=$((nr + 1))
        printf '  %-5s %-34.34s %5s\n' "${aid}${nr})" "$pmodel" "$((pctx / 1000))k"
      done
    fi
    if [[ "${#rows[@]}" -gt 0 ]]; then
      echo "  --- QuiteQue (owlAPI) · Auswahl per ID ---"
      local cells=() ctxs short
      for line in "${rows[@]}"; do
        IFS=$'\t' read -r id st own ctx price name <<< "$line"
        [[ "$own" == "API" ]] && continue
        if [[ "$ctx" -ge 1000000 ]]; then ctxs="$((ctx / 1000000))M"; else ctxs="$((ctx / 1000))k"; fi
        short="${name%% (*}"
        cells+=("$(printf '%4s %-23.23s %4s' "$id" "$short" "$ctxs")")
      done
      [[ "${#cells[@]}" -gt 0 ]] && _print_cols 36 "${cells[@]}"
    fi
    echo "  Auch direkt: owl:279, owl:qp-qwen4-max, sonnet …   Enter = Abbruch"
    printf "Modell: "
  } >&2
  local wahl; read -r wahl || return 1
  [[ -n "$wahl" ]] || return 1
  case "$wahl" in
    1) echo haiku ;;
    2) echo sonnet ;;
    3) echo opus ;;
    4) echo fable ;;
    9) echo owl:222 ;;
    c|C) echo owl:141 ;;
    0) echo owl:free ;;
    [a-z][a-z][0-9]|[a-z][a-z][0-9][0-9])
      if [[ -n "${kennung_id[$wahl]:-}" ]]; then echo "owl:${kennung_id[$wahl]}"
      else echo "Ungültige Kennung: $wahl" >&2; return 1; fi ;;
    owl:*) echo "$wahl" ;;
    haiku|sonnet|opus|fable) echo "$wahl" ;;
    *)
      local hit=""
      for line in "${rows[@]}"; do
        [[ "${line%%$'\t'*}" == "$wahl" ]] && { hit="$wahl"; break; }
      done
      if [[ -n "$hit" ]]; then echo "owl:$hit"
      elif [[ "$wahl" =~ ^[0-9]+$ ]]; then echo "owl:$wahl"
      else echo "Unbekanntes Modell: $wahl" >&2; return 1; fi ;;
  esac
}

# Prompt eines Presets im Editor bearbeiten (mehrzeilig). Liefert den Text auf stdout;
# Abbruch (leerer Editor-Inhalt bei vorhandenem Prompt) → Rückgabewert 1.
_preset_prompt_editieren() {
  local name="$1" tmp ed
  tmp="$(mktemp "${TMPDIR:-/tmp}/clau-preset-prompt.XXXXXX.md")" || return 1
  python3 "$CLAU_DIR/rollen.py" preset-prompt "$name" > "$tmp" 2>/dev/null || : > "$tmp"
  # Vorlagen (die Vorschläge aus dem Preset-Menü) zur Auswahl; danach im Editor anpassbar
  local vl=() vz vn vi vw
  while IFS= read -r vz; do [[ -n "$vz" ]] && vl+=("$vz"); done < <(python3 "$CLAU_DIR/rollen.py" prompt-vorlagen 2>/dev/null)
  if [[ "${#vl[@]}" -gt 0 ]]; then
    echo "  Prompt-Vorlagen:" >&2
    vi=0; for vz in "${vl[@]}"; do vi=$((vi + 1)); printf '   %2d) %-10s %s\n' "$vi" "${vz%%$'\t'*}" "${vz#*$'\t'}" >&2; done
    printf "  Vorlage übernehmen [1-%d, Enter = vorhandenen Prompt bearbeiten]: " "${#vl[@]}" >&2; read -r vw
    if [[ "$vw" =~ ^[0-9]+$ && "$vw" -ge 1 && "$vw" -le "${#vl[@]}" ]]; then
      vn="${vl[$((vw - 1))]%%$'\t'*}"
      python3 "$CLAU_DIR/rollen.py" prompt-vorlage "$vn" > "$tmp"
    fi
  fi
  ed="${EDITOR:-${VISUAL:-}}"
  if [[ -z "$ed" ]]; then
    for ed in nano vim vi; do command -v "$ed" >/dev/null 2>&1 && break; ed=""; done
  fi
  # Ohne Terminal (Pipe, Bot) würde der Editor die Menü-Eingaben verschlucken:
  # dann nur die Einzeilen-Eingabe anbieten.
  if [[ -z "$ed" || ! -r /dev/tty || ! -w /dev/tty ]]; then
    if [[ -s "$tmp" ]]; then printf '%s' "$(cat "$tmp")"; rm -f "$tmp"; return 0; fi
    rm -f "$tmp"
    printf "Kein Editor verfügbar. Prompt in einer Zeile (- = löschen): "; read -r ed
    printf '%s' "$ed"
    return 0
  fi
  echo "  Editor: $ed — Datei speichern und schließen, um zu übernehmen." >&2
  "$ed" "$tmp" >/dev/tty 2>&1 || true
  local inhalt; inhalt="$(cat "$tmp")"
  rm -f "$tmp"
  printf '%s' "$inhalt"
}

load_config() {
  local _ov _envsave=()
  for _ov in "${CLAU_ENV_OVERRIDES[@]}"; do
    [[ -n "${!_ov+x}" ]] && _envsave+=("$_ov=${!_ov}")
  done
  local _gneu=0; [[ -f "$CLAU_GLOBAL_CONF" ]] || _gneu=1
  _global_conf_laden
  if [[ -f "$CONFIG_FILE" ]]; then
    # ./-Präfix: sonst durchsucht `source` erst $PATH (sourcepath) und lädt evtl.
    # eine fremde .clau.conf aus einem PATH-Verzeichnis statt der im aktuellen Ordner.
    # shellcheck disable=SC1090
    source "./$CONFIG_FILE"
  else
    # Keine lokale Config → ggf. Ausweich-Config aus dem Home laden
    local fb; fb="$(_conf_fallback_file)"
    # shellcheck disable=SC1090
    [[ -f "$fb" ]] && source "$fb"
  fi
  # Erster Start mit der globalen Datei: globale Werte aus der Ordner-Config übernehmen (Umbau aus alten Versionen)
  [[ "$_gneu" -eq 1 ]] && _global_conf_schreiben
  # Platzhalter-Adresse aus einer alten Ordner-Config überschreibt nie die echte globale Adresse
  # (sonst fragt clau bei jedem Start erneut nach der QuiteQue-Adresse).
  if [[ "$OWL_BASE_URL" == "$CLAU_QQ_PLATZHALTER" && -r "$CLAU_GLOBAL_CONF" ]]; then
    local _g; _g="$(set +eu; OWL_BASE_URL=; source "$CLAU_GLOBAL_CONF" 2>/dev/null; printf '%s' "${OWL_BASE_URL:-}")"
    [[ -n "$_g" ]] && OWL_BASE_URL="$_g"
  fi
  for _ov in "${_envsave[@]}"; do
    printf -v "${_ov%%=*}" '%s' "${_ov#*=}"
  done
  # Offline (devport-VM ohne Internet): nichts darf ins Netz wollen oder hängen
  : "${CLAU_OFFLINE:=0}"
  if [[ "$CLAU_OFFLINE" == "1" ]]; then
    CLAU_UPDATE_CHECK=0
    export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 DISABLE_AUTOUPDATER=1
  fi
  # Modelle je Rolle (clau --rollen, ~/.config/clau/rollen.json): Standard für die Hauptsitzung,
  # wenn weder Umgebung noch .clau.conf etwas setzen
  [[ -n "${CLAU_MODEL:-}" ]] || CLAU_MODEL="$(_rolle agent modell)"
  [[ -n "${CLAU_BACKEND:-}" ]] || CLAU_BACKEND="$(_rolle agent harness)"
  [[ -n "${CLAU_EFFORT:-}" ]] || CLAU_EFFORT="$(_rolle agent effort)"
  # Startmodell aus der Anbieter-Einrichtung (providers.py), sonst wie bisher owl:222
  [[ -n "${CLAU_MODEL:-}" ]] || CLAU_MODEL="$(python3 "$CLAU_DIR/providers.py" start 2>/dev/null || true)"
  : "${CLAU_MODEL:=owl:222}"
  : "${CLAU_QQ_USER:=ccclau}"
  : "${CLAU_MODEL_FAVS:=$CLAU_MODEL_FAVS_STANDARD}"
  # Frühere Werkseinstellungen wurden in .clau.conf mitgespeichert und blieben dort nach Updates stehen.
  # Unveränderte alte Standardlisten → neue Standardliste; selbst angepasste Listen bleiben.
  case " ${CLAU_MODEL_FAVS} " in
    " 120 350 351 41 42 46 382 399 45 513 "|" 270 274 278 120 350 351 382 399 513 "|\
    " 270 274 278 279 120 350 351 382 399 513 "|" 270 274 277 278 279 281 120 350 351 382 399 513 "|" 270 274 277 278 279 281 129 142 120 350 351 382 399 513 "|\
    " 270 274 277 278 279 281 141 129 142 120 350 351 382 399 513 ") CLAU_MODEL_FAVS="$CLAU_MODEL_FAVS_STANDARD" ;;
  esac
  QQ_USER="$(_header_wert "$CLAU_QQ_USER")"
  : "${CLAU_SESSION_ID:=}"
  : "${CLAU_INTERACTION_LEVEL:=0}"
  : "${CLAU_DURCHARBEITEN:=1}"
  : "${CLAU_EFFORT:=}"
  : "${CLAU_SESSION_NAME:=}"
  [[ -z "$CLAU_SESSION_NAME" ]] || CLAU_SESSION_NAME="$(_name_sauber "$CLAU_SESSION_NAME")"
  : "${CLAU_AUTO_COMPACT_ENABLED:=1}"
  : "${CLAU_AUTO_COMPACT_WINDOW:=}"
  : "${CLAU_AUTO_COMPACT_PCT:=80}"
  : "${CLAU_COMPACT_LLM:=1}"
  : "${CLAU_COMPACT_MODEL:=}"
  : "${CLAU_COMPACT_MODE:=harness}"
  : "${CLAU_DISABLE_TOOLS:=}"
  : "${CLAU_DISABLE_ARTIFACT:=0}"
  : "${CLAU_DISABLE_AGENT_VIEW:=0}"
  : "${CLAU_PI_SUB:=0}"
  : "${CLAU_GITEA_PROJECT:=1}"
  : "${CLAU_SPAWN_MCP:=0}"
  : "${CLAU_A2A:=auto}"
  : "${CLAU_WEBUI:=0}"
  : "${CLAU_WEBUI_PORT:=80}"
  : "${CLAU_PI_SUB_MODEL:=}"
  : "${CLAU_PI_SUB_MAX:=3}"
  # Sessions je Seite in den Session-Listen
  : "${CLAU_LIST_MAX:=50}"
  : "${CLAU_OWL_BYPASS:=1}"
  : "${CLAU_SUDO:=0}"
  : "${CLAU_SUDO_MIN:=30}"
  # Team-Modus (Teamleiter + Ausführer-Subagenten) und Fernsteuerung, Default aus
  : "${CLAU_TEAM:=0}"
  : "${CLAU_TEAM_LEAD_MODEL:=122}"
  : "${CLAU_TEAM_EXEC_MODEL:=121}"
  : "${CLAU_TEAM_MAX_AGENTS:=5}"
  : "${CLAU_TEAM_SLOTS_121:=2}"
  : "${CLAU_TEAM_STATUS_URL:=http://127.0.0.1:8293/slots}"
  # Subagenten: "pi" (schlanke pi-Prozesse, Default wenn pi installiert) oder "claude"
  : "${CLAU_TEAM_SUBAGENTS:=pi}"
  : "${CLAU_TEAM_SET:=lokal}"
  # 1 = neue Sessions immer in tmux starten (überleben Terminal-Abstürze)
  : "${CLAU_TMUX:=0}"
  if _is_windows; then CLAU_TMUX=0; fi
  : "${CLAU_TEAM_CLAUDE_LEAD:=opus}"
  : "${CLAU_TEAM_CLAUDE_EXEC:=sonnet}"
  : "${CLAU_API:=0}"
  : "${CLAU_API_BIND:=127.0.0.1:7010}"
  : "${CLAU_API_TOKEN:=}"
  # CLI-Engine: "claude" (Claude Code, Standard), "nano", "opencode", "atomic" oder "pi".
  : "${CLAU_BACKEND:=$(_cpu_alt && echo nano || echo claude)}"
  # Timeout: in ms, für Claude Code Bash-Tool + Modell-Inferenz
  : "${CLAU_TIMEOUT_DEFAULT:=1800000}"
  : "${CLAU_TIMEOUT_MAX:=7200000}"
  # Aktivitäts-Tags fürs PropellerA-Panel (power-activity.jsonl) -- freiwillig,
  # siehe _owl_activity_env().
  : "${CLAU_AGENT_TOOL:=ccclau-$(whoami)}"
  : "${CLAU_USER_TAG:=$(whoami)}"
  INTERACTION_LEVEL="$CLAU_INTERACTION_LEVEL"
  _global_snapshot
}

# Setzt die 4 freiwilligen Aktivitäts-Header (X-Agent-Tool, X-Request-Context,
# X-Project, X-User) als OWL_HDR_*-Env-Vars für den aufrufenden Scope. Werden
# von owl_proxy.py, cc_compact.py und websearch_mcp.py bei jeder Inferenz-
# Anfrage mitgeschickt, damit PropellerAs Panel sieht wer/was/wofür anfragt.
# $1 = Request-Context (chat|compact|websearch)
_owl_activity_env() {
  # Inline-Fallbacks statt reiner Abhängigkeit von load_config(): QuiteQue
  # verlangt diese Header inzwischen als PFLICHT (GPU-Last-Zuordnung) --
  # ein leerer Wert (z.B. weil load_config() für dieses Verzeichnis nie lief,
  # wie im Telegram-Bot-Poller der über viele Projektordner zyklisch läuft)
  # würde denselben 400-Fehler reproduzieren, den wir gerade beheben.
  { IFS= read -r OWL_HDR_AGENT_TOOL; IFS= read -r OWL_HDR_REQUEST_CONTEXT
    IFS= read -r OWL_HDR_PROJECT; IFS= read -r OWL_HDR_USER; } < <(_header_werte \
      "${CLAU_AGENT_TOOL:-ccclau-$(whoami)}" "${1:-chat}" \
      "${CLAU_SESSION_NAME:-$(basename "$PWD")}" "${CLAU_USER_TAG:-$(whoami)}")
}

# Prüft, ob im aktuellen Verzeichnis .claude/settings.json schreibbar (anlegbar) ist.
# Gibt 1 zurück und warnt einmalig, wenn nicht (z.B. clau in fremdem Home gestartet).
_CLAUDE_DIR_RO_WARNED=0
_claude_dir_writable() {
  if [[ -e ".claude/settings.json" ]]; then
    [[ -w ".claude/settings.json" ]] && return 0
  elif [[ -d ".claude" ]]; then
    [[ -w ".claude" ]] && return 0
  else
    [[ -w "." ]] && return 0
  fi
  if [[ "$_CLAUDE_DIR_RO_WARNED" -eq 0 ]]; then
    _CLAUDE_DIR_RO_WARNED=1
    echo "⚠️  clau: '.claude/settings.json' in $(pwd) nicht schreibbar – Tool-Blocking wird übersprungen." >&2
  fi
  return 1
}

_CONFIG_RO_WARNED=0
_warn_config_readonly() {
  [[ "$_CONFIG_RO_WARNED" -eq 1 ]] && return 0
  _CONFIG_RO_WARNED=1
  echo "⚠️  clau: '$CONFIG_FILE' in $(pwd) nicht beschreibbar und kein Ausweich-Pfad im Home nutzbar –" >&2
  echo "   Einstellungen werden diesmal nicht gespeichert. (Session selbst läuft normal.)" >&2
}

# Einmaliger, unaufgeregter Hinweis: Config liegt im Home statt im Projektordner
_CONFIG_FB_NOTED=0
_note_config_fallback() {
  [[ "$_CONFIG_FB_NOTED" -eq 1 ]] && return 0
  _CONFIG_FB_NOTED=1
  echo "ℹ️  Ordner nicht beschreibbar – Einstellungen werden stattdessen hier gemerkt:" >&2
  echo "   $1" >&2
}

save_config() {
  # Im Session-Tools-Menü gilt die Änderung nur für diese Session, nicht für das Verzeichnis
  if [[ -n "${SESSION_TOOLS_SCOPE:-}" ]]; then _session_tools_save "$SESSION_TOOLS_SCOPE"; return 0; fi
  # Ziel: normalerweise ./.clau.conf. Ist der Ordner nicht beschreibbar
  # (z.B. clau in fremdem Home), weichen wir auf eine Datei im eigenen Home aus,
  # damit die Einstellungen trotzdem erhalten bleiben.
  local target="$CONFIG_FILE" writable=1
  if [[ -e "$CONFIG_FILE" ]]; then
    [[ -w "$CONFIG_FILE" ]] || writable=0
  else
    [[ -w "." ]] || writable=0
  fi
  if [[ "$writable" -eq 0 ]]; then
    target="$(_conf_fallback_file)"
    mkdir -p "$(dirname "$target")" 2>/dev/null || { _warn_config_readonly; return 0; }
    _note_config_fallback "$target"
  fi
  local _ueb=() _k
  [[ -f "$target" ]] && while IFS= read -r _k; do [[ -n "$_k" ]] && _ueb+=("$_k"); done < <(_dir_ueberschreibungen "$target")
  cat > "$target" <<CONF_EOF
CLAU_MODEL="$(_conf_q "${CLAU_MODEL}")"
CLAU_SESSION_ID="$(_conf_q "${CLAU_SESSION_ID}")"
CLAU_INTERACTION_LEVEL="${CLAU_INTERACTION_LEVEL}"
CLAU_DURCHARBEITEN="${CLAU_DURCHARBEITEN:-1}"
CLAU_EFFORT="${CLAU_EFFORT:-}"
CLAU_SESSION_NAME="$(_conf_q "${CLAU_SESSION_NAME:-}")"
CLAU_DISABLE_TOOLS="${CLAU_DISABLE_TOOLS:-}"
CLAU_DISABLE_ARTIFACT="${CLAU_DISABLE_ARTIFACT:-0}"
CLAU_DISABLE_AGENT_VIEW="${CLAU_DISABLE_AGENT_VIEW:-0}"
CLAU_GITEA_PROJECT="${CLAU_GITEA_PROJECT:-1}"
CLAU_PI_SUB="${CLAU_PI_SUB:-0}"
CLAU_SPAWN_MCP="${CLAU_SPAWN_MCP:-0}"
CLAU_A2A="${CLAU_A2A:-auto}"
CLAU_WEBUI="${CLAU_WEBUI:-0}"
CLAU_WEBUI_PORT="${CLAU_WEBUI_PORT:-80}"
CLAU_PI_SUB_MODEL="${CLAU_PI_SUB_MODEL:-}"
CLAU_PI_SUB_MAX="${CLAU_PI_SUB_MAX:-3}"
CLAU_SOLIDCRAFT="${CLAU_SOLIDCRAFT:-0}"
CLAU_PICOGK="${CLAU_PICOGK:-0}"
CLAU_TEAM="${CLAU_TEAM:-0}"
CLAU_TEAM_LEAD_MODEL="${CLAU_TEAM_LEAD_MODEL:-122}"
CLAU_TEAM_EXEC_MODEL="${CLAU_TEAM_EXEC_MODEL:-121}"
CLAU_TEAM_MAX_AGENTS="${CLAU_TEAM_MAX_AGENTS:-5}"
CLAU_TEAM_SUBAGENTS="${CLAU_TEAM_SUBAGENTS:-pi}"
CLAU_TEAM_SET="${CLAU_TEAM_SET:-lokal}"
CLAU_TEAM_CLAUDE_LEAD="${CLAU_TEAM_CLAUDE_LEAD:-opus}"
CLAU_TEAM_CLAUDE_EXEC="${CLAU_TEAM_CLAUDE_EXEC:-sonnet}"
CLAU_BACKEND="${CLAU_BACKEND:-claude}"
CLAU_TIMEOUT_DEFAULT="${CLAU_TIMEOUT_DEFAULT:-1800000}"
CLAU_TIMEOUT_MAX="${CLAU_TIMEOUT_MAX:-7200000}"
CONF_EOF
  for _k in CLAU_ROLLE_SUBAGENT_MODELL CLAU_ROLLE_SUBAGENT_EFFORT; do
    [[ " ${_ueb[*]} " == *" $_k "* ]] && continue   # steht schon über die Ordner-Überschreibungen unten
    [[ -n "${!_k:-}" ]] && printf '%s="%s"\n' "$_k" "$(_conf_q "${!_k}")" >> "$target"
  done
  for _k in "${_ueb[@]}"; do
    [[ -n "${!_k+x}" ]] && printf '%s="%s"\n' "$_k" "$(_conf_q "${!_k}")" >> "$target"
  done
  _global_conf_schreiben
}

# ── Auto-Compact-Logik (konfigurierbar) ──────────────────────────────────────
# Gibt das Auto-Compact-Token-Limit zurück.
# Priorität: 1) CLAU_AUTO_COMPACT_WINDOW (fester Wert)  2) CLAU_AUTO_COMPACT_PCT % von CW  3) 80% Fallback
# Wer komprimiert? harness = das integrierte Auto-Compact des Harness (Standard);
# claw = QuiteQue-claw-compactor kürzt jede Anfrage, das Harness komprimiert nur noch als Notbremse bei 95 %;
# beide = beides. Rückgabe: Prozent des Context-Windows, ab dem das Harness selbst komprimiert (0 = nie).
compact_pct_effektiv() {
  if [[ "${CLAU_AUTO_COMPACT_ENABLED:-1}" == "0" ]]; then echo 0; return; fi
  if [[ "${CLAU_COMPACT_MODE:-harness}" == "claw" ]]; then echo 95; return; fi
  echo "${CLAU_AUTO_COMPACT_PCT:-80}"
}

compute_auto_compact_window() {
  local cw="$1"  # context window des Modells
  if [[ -z "$cw" || "$cw" -le 0 ]]; then
    echo ""
    return
  fi

  if [[ -n "${CLAU_AUTO_COMPACT_WINDOW:-}" && "${CLAU_AUTO_COMPACT_WINDOW:-}" -gt 0 ]]; then
    echo "$CLAU_AUTO_COMPACT_WINDOW"
  else
    local pct; pct="$(compact_pct_effektiv)"
    [[ "$pct" -le 0 ]] && pct="${CLAU_AUTO_COMPACT_PCT:-80}"
    echo $(( cw * pct / 100 ))
  fi
}

# Claude Code rechnet die Compact-Schwelle so (2.1.x, aus dem Code gelesen):
#   Fenster  = min(Fenster, das es dem Modell zutraut; CLAUDE_CODE_AUTO_COMPACT_WINDOW)
#   Schwelle = Fenster - min(max_output, 20000) - 13000
# und hebt CLAUDE_CODE_AUTO_COMPACT_WINDOW auf mindestens 100000 an.
# Früher setzten wir die Variable direkt auf 80 % -- dann zog Claude Code die
# 33k noch einmal ab und kompaktierte viel zu früh. Jetzt: gewünschte Schwelle
# + 33000, höchstens das echte Fenster.
CC_COMPACT_RESERVE=33000

# Exportiert CLAUDE_CODE_AUTO_COMPACT_WINDOW für ein Modell mit echtem Fenster $1
# und meldet die tatsächliche Schwelle. $2 = Bezeichnung fürs Log.
_apply_compact_window() {
  local cw="$1" label="$2"
  if [[ -z "$cw" || "$cw" -le 0 ]]; then
    unset CLAUDE_CODE_AUTO_COMPACT_WINDOW
    return 0
  fi
  local want; want="$(compute_auto_compact_window "$cw")"
  local w=$(( want + CC_COMPACT_RESERVE ))
  [[ "$w" -gt "$cw" ]] && w="$cw"
  [[ "$w" -lt 100000 ]] && w=100000     # Claude Codes Untergrenze
  [[ "$w" -gt 1000000 ]] && w=1000000   # und Obergrenze
  export CLAUDE_CODE_AUTO_COMPACT_WINDOW="$w"
  echo "Auto-Compact: ab ~$(( w - CC_COMPACT_RESERVE )) Tokens (Fenster $cw, $label)"
}

# Räumt Compact-/Context-Variablen eines früheren (lokalen) Modells ab, damit ein
# Cloud-Modell (Sonnet/Opus) nicht mit dem alten ~100k-Fenster startet und
# dauernd kompaktiert.
_reset_cc_context_env() {
  unset CLAUDE_CODE_MAX_CONTEXT_TOKENS CLAUDE_CODE_AUTO_COMPACT_WINDOW
}

# Kurzstatus für die Menüleiste
auto_compact_status() {
  if [[ "${CLAU_AUTO_COMPACT_ENABLED:-1}" == "0" ]]; then
    echo "AUS"
  elif [[ -n "${CLAU_AUTO_COMPACT_WINDOW:-}" && "${CLAU_AUTO_COMPACT_WINDOW:-}" -gt 0 ]]; then
    echo "AN (fest: ${CLAU_AUTO_COMPACT_WINDOW} Tokens)"
  else
    echo "AN (${CLAU_AUTO_COMPACT_PCT:-80}% Context-Window)"
  fi
}

# ── Tool-Blocking (settings.json) ─────────────────────────────────────────────
# Generiert/aktualisiert .claude/settings.json mit deny-Liste für CLAU_DISABLE_TOOLS
apply_tool_blocking() {
  local disable_tools="${CLAU_DISABLE_TOOLS:-}"
  if team_on && [[ ",${disable_tools// /}," == *",Agent,"* ]]; then
    echo "Team-Modus: 'Agent' bleibt trotz CLAU_DISABLE_TOOLS erlaubt."
    disable_tools="$(echo ",${disable_tools// /}," | sed 's/,Agent,/,/g; s/^,//; s/,$//')"
  fi
  [[ -n "$disable_tools" ]] || return 0
  _claude_dir_writable || return 0

  local settings_dir=".claude"
  local settings_file="$settings_dir/settings.json"
  mkdir -p "$settings_dir" 2>/dev/null || return 0

  # Tools aus CLAU_DISABLE_TOOLS als JSON-Array
  local tools_json="["
  local first=1
  IFS=',' read -ra TOOL_LIST <<< "$disable_tools"
  for tool in "${TOOL_LIST[@]}"; do
    tool="$(echo "$tool" | xargs)"  # trim whitespace
    [[ -n "$tool" ]] || continue
    if [[ "$first" -eq 1 ]]; then
      tools_json+="\"$tool\""
      first=0
    else
      tools_json+=", \"$tool\""
    fi
  done
  tools_json+="]"

  # Bestehende settings.json lesen und deny-Liste mergen
  local existing="{}"
  if [[ -f "$settings_file" ]]; then
    existing="$(cat "$settings_file")"
  fi

  # Mit python3 JSON mergen (sicherer als jq das nicht installiert sein muss)
  python3 -c "
import json, sys
existing = json.loads('$existing')
deny = json.loads('$tools_json')
perms = existing.setdefault('permissions', {})
existing_deny = perms.get('deny', [])
for t in deny:
    if t not in existing_deny:
        existing_deny.append(t)
perms['deny'] = existing_deny
print(json.dumps(existing, indent=2))
" > "$settings_file" 2>/dev/null || {
    # Fallback: einfache JSON-Generierung ohne python3
    cat > "$settings_file" <<SETTINGS_EOF
{
  "permissions": {
    "deny": $tools_json
  }
}
SETTINGS_EOF
  }

  echo "Tools blockiert: $disable_tools"
}

# ── Token-Fresser Env-Vars ────────────────────────────────────────────────────
# Gibt die Env-Vars für Token-Optimierung zurück (wird vor claude-Call gesetzt)
token_saver_env() {
  local env_args=""
  if [[ "${CLAU_DISABLE_ARTIFACT:-0}" == "1" ]]; then
    export CLAUDE_CODE_DISABLE_ARTIFACT=1
    env_args+="CLAUDE_CODE_DISABLE_ARTIFACT=1 "
  fi
  if [[ "${CLAU_DISABLE_AGENT_VIEW:-0}" == "1" ]]; then
    export CLAUDE_CODE_DISABLE_AGENT_VIEW=1
    env_args+="CLAUDE_CODE_DISABLE_AGENT_VIEW=1 "
  fi
  echo "$env_args"
}

# Räumt tool-blocking deny-Liste wieder auf (für direkte Claude-Modelle)
cleanup_tool_blocking() {
  local disable_tools="${CLAU_DISABLE_TOOLS:-}"
  [[ -n "$disable_tools" ]] || return 0
  local settings_file=".claude/settings.json"
  [[ -f "$settings_file" ]] || return 0
  [[ -w "$settings_file" ]] || return 0

  IFS=',' read -ra TOOL_LIST <<< "$disable_tools"
  local tools_to_remove=""
  for tool in "${TOOL_LIST[@]}"; do
    tool="$(echo "$tool" | xargs)"
    [[ -n "$tool" ]] || continue
    tools_to_remove+="\"$tool\","
  done

  python3 -c "
import json
with open('$settings_file') as f:
    settings = json.load(f)
remove = [t for t in '$tools_to_remove'.split(',') if t.strip().strip('\"')]
deny = settings.get('permissions', {}).get('deny', [])
deny = [t for t in deny if t not in remove]
if deny:
    settings['permissions']['deny'] = deny
else:
    del settings['permissions']['deny']
    if not settings['permissions']:
        del settings['permissions']
with open('$settings_file', 'w') as f:
    json.dump(settings, f, indent=2)
" 2>/dev/null || true
}

# Räumt token-saver Env-Vars wieder auf (für direkte Claude-Modelle)
unset_token_saver_env() {
  unset CLAUDE_CODE_DISABLE_ARTIFACT
  unset CLAUDE_CODE_DISABLE_AGENT_VIEW
  # Compact-/Fenster-Grenzen stammen von einer vorherigen owl-/Qwen-Session
  # (z.B. 100k für ein lokales Modell) und dürfen echten Claude-Modellen nicht
  # anhaften -- sonst kompaktiert Sonnet ständig schon bei ~67k.
  unset CLAUDE_CODE_AUTO_COMPACT_WINDOW
  unset CLAUDE_CODE_MAX_CONTEXT_TOKENS
}

print_help() {
  cat <<'HELP_EOF'
clau.sh - Interaktiver & Headless-Wrapper für Claude Code mit per-Ordner-Config

Verwendung (interaktiv):
  clau                            Interaktiver Start: Session/Modell auswählen
  clau 7                          Session 7 sofort fortsetzen (Menü statt dessen: CLAU_SESSION_MENUE=1 clau 7)
  clau 122                        Schnellstart: Session-Nr (fest, wie in den Listen), dann je ein Zeichen Modell
                                  (wie im Modellmenü: 1=haiku 2=sonnet 3=opus 4=fable, 9=owl:222 c=owl:141 0=free),
                                  Harness (1=claude 2=Qode 3=opencode 4=atomic 5=pi). 231 = Session 2, opus,
                                  Claude Code. Qode/atomic/pi nur mit owl-Modellen (z.B. 182)
  clau --list                     Öffnet den Claude-Resume-Picker
  clau --resume [ID]              Setzt eine Session fort (ohne ID = Resume-Picker)
  clau --new                      Startet eine neue Session
  clau --compact                  Custom-Compact: aktuelle Session extern komprimieren (QuiteQue)
  clau --usage [SESSION-ID]       Token-Verbrauch je Modell: gesamt, aktuell, letzte Aktion (owl-Modelle)
  clau --import-md datei.md       Startet eine neue Session mit dem Inhalt von datei.md als erster
                                  Nachricht (Session-Auswahl → Punkt 5 exportiert umgekehrt als .md)
  clau "AUFTRAG"                  Kurzauftrag im aktuellen Ordner (agentisch, Antwort im Terminal),
                                  z.B. clau "zeige mir die größten Dateien im Home" · clau -m opus "…"
  clau --all-sessions             Alle Claude-Code-Sessions (alle Projekte) auflisten & fortsetzen
  clau --running-sessions         Nur die JETZT laufenden Sessions (andere Terminals/Hintergrund)
  clau --model N                  Setzt das Standardmodell (1=haiku, 2=sonnet, 3=opus5.6, 4=fable)
  clau --take ID                  Merkt sich eine feste Session-ID für dieses Verzeichnis
  clau --forget                   Entfernt die gemerkte Session-ID
  clau --setup-providers          Anbieter/API-Keys einrichten (OpenRouter, OpenAI, Gemini, Qwen, Alibaba, Anthropic)
  clau --current                  Zeigt aktuelle Session/Model-Config
  clau --gui                      Grafische Oberfläche (tkinter): Config, Modell, Sessions, tmux
  clau --api                      Fernsteuerung (HTTP, CLAU_API_BIND) im Vordergrund starten
  clau --api-stop                 Im Hintergrund laufende Fernsteuerung beenden
  clau --clear-model              Entfernt das gespeicherte Modell
  clau --install                  Installiert "clau" + claude-code + opencode nach ~/.local/bin
  clau --uninstall                Entfernt "clau" aus ~/.local/bin
  clau --self-update              Aktualisiert clau auf die neueste Version aus dem Git-Repo
  clau --setup-endpoints          QuiteQue-Adresse einrichten (gespeichert in ~/.config/clau/clau.conf)
  clau --doctor                   Claude Code prüfen (claude doctor)
  clau --claude-update            Claude Code aktualisieren (claude update)
  clau --sudo                     sudo-Sitzung umschalten (Passwort einmal pro Session, CLAU_SUDO/CLAU_SUDO_MIN)
  clau --lang <code>              Sprache der Menüs/Hilfe (de, en, fr, es … siehe locales/; auto = Konsole)

Nicht-interaktiv (auch von der GUI genutzt):
  clau --sessions-json [here|all] Eine JSON-Zeile pro Session (Name, Modell, Tokens, Ordner)
  clau --set-model <spec>         Modell dauerhaft setzen: haiku|sonnet|opus|fable|owl:<ID>
  clau --rename <SID> <Name>      Session umbenennen
  clau --export-md <SID>          Session als Markdown exportieren
  clau --delete-session <SID>     Session löschen (unwiderruflich)
  clau --tmux-pin <SID> <on|off>  Session in tmux fixieren / lösen
  clau --spawn --name N -m owl:141 --effort low -f DIR (-p TEXT|--prompt-file F|--agent A)
                                  Subagenten-Sitzung in tmux starten (angemeldet, mit Auftrag)
  clau --fortschritt set <0-100> [Text] | lesen <id8>   Fortschritt einer Spawn-Sitzung melden / anzeigen
  clau p | clau --panel           Panel: laufende Sitzungen mit Fortschritt (auch Menüpunkt p)
  clau --systemstatus             Systemspezifikation messen & speichern (system.json)
  clau --gateway [start|stop|status]  lokales OpenAI-Gateway (routet nach Modell-ID)
  clau --anbieter <befehl>            Anbieter verwalten: anmelden|abmelden|testen|entfernen|liste|katalog [text]
                                      anmelden <id> --abo: per Abo (OAuth/Gerätecode, claude-CLI) statt API-Schlüssel
  clau --spawn … [--tools Read,Glob,Grep]   nur diese Built-in-Werkzeuge erlauben (z. B. nur lesen)
  clau --spawn-list [--json] | --spawn-stop <id8|Name>   laufende clau-tmux-Sitzungen (mit „steht seit N min“) / eine beenden
  clau --spawn-send <id8|Name> <Text|->   Text in eine Sitzung schicken und prüfen, dass das Enter ankam (sonst wiederholen)
  clau --spawn-post [<Master>] [--behalten]   Meldungen der Subagenten abholen (Master im Terminal ohne tmux, oder wenn der Versand scheiterte)
  clau --spawn … --sandbox [--sandbox-mem 2G] [--sandbox-cpu 100%] [--sandbox-zeit Sek] [--max-turns N] [--sandbox-erlaubt host,…]
                                  Subagent in der Sandbox (systemd-run, eigener Benutzer, nur Arbeitsordner beschreibbar, Netz nur QuiteQue + Allowlist);
                                  geht mit jedem laufenden owl-Modell (-m owl:<ID>), ohne Preset (docs/SANDBOX.md)
  clau --spawn … --persona MODUS  Persona-/Reasoning-Modus (z. B. 007, coder, house): setzt {REASON:MODUS} vor den Auftrag (Preset-Feld persona)
  clau --spawn … --slot-warten [MIN]   ist das Modell voll (Preset-Feld slots / spawn_slots.py setzen), einreihen statt abbrechen (Standard 30 min)
  clau --spawn … --preset NAME    Modell/Effort/Werkzeuge/Sandbox aus dem Preset (clau --rollen preset-assistent …)
  clau --spawn … --screenshot [--screenshot-max N]       Werkzeug screenshot (HTML aus dem Arbeitsordner rendern, Bild zurück); Standard unbegrenzt (0)
  clau --spawn … --budget-usd 5 --budget-tokens 200000   Verbrauchsgrenze (QuiteQue sperrt mit 403 budget_exceeded; nur owl-Modelle)
  clau --spawn-budget <id8|Name> [--usd 5] [--tokens N]  Budget ansehen bzw. nach dem Stopp neu geben (frische Budget-ID) und „weiter“ schicken
  clau --spawn-result <id8|Name> [--json] [--wait [Sek]]   Auswertung: Status, Tokens, Werkzeuge, Fehler, Dauer, Kosten, Dateien
  clau --spawn-result <id8|Name> --bilder DIR               alle Bilder (Screenshots) aus dem Protokoll als Dateien ablegen
  clau --modelle [--json] [--filter lokal|gratis|online|text|vision|tools] [--anbieter N] [--auch-offline] [--id ID]
                                  alle Modelle live von QuiteQue (Cache nur als Rückfall)
  clau --anbieter-status [--json] Zustand je Anbieter und Endpunkt, live (mit Triage-Zählern aus QuiteQue /status)
  CLAU_TRIAGE_AUS=1               Benchmarks: Triage ausschalten, damit das angeforderte Modell wirklich antwortet (Schalter siehe owl_proxy.py)
  clau --spawn … --sparsam [Fenster]   Subagent mit sparsamen Werkzeugen und Hooks für kleinen Kontext (docs/SPARSAM.md)
  clau --spawn … --kompakt | --forge   QuiteQue-claw-compactor (:cc) bzw. Forge (Tool-Call-Absicherung) für diesen owl-Subagenten
  clau --a2a-list                 angemeldete A2A-Agenten dieses Rechners (Master, Subagenten)
  clau --a2a-server [--port N]    A2A-HTTP-Zugang für fremde Clients (nur 127.0.0.1, Bearer-Token in ~/.config/clau/a2a.token)
  clau --webui on|off|start|stop|status [--port N]   ccclauwebui: Rahmen aus Chat (Open WebUI), Git (Gitea) und Wiki, Standardport 80
                                  (Standard: aus; Windows und Linux; nur 127.0.0.1, andere Adressen nur mit Passwort)
  clau --tools-api [--port N]     Werkzeug-Server (OpenAPI) für Open WebUI: Agenten starten/ansehen/ansprechen/beenden
                                  (nur 127.0.0.1, Bearer-Token in ~/.config/clau/tools-api.token)
  clau --pi-install               nur pi holen (für pi-Subagenten / --backend pi), GitHub-Release, SHA256 geprüft
  clau --rollen [setze ROLLE feld=wert …]   Modelle je Rolle: agent (modell/harness/effort), subagent (modell/effort),
                                  nanobot (modell) – Standard für diesen Rechner, ausdrücklich Gesetztes geht vor
  clau --rollen presets | preset NAME harness=pi|claude modell=… [effort=…] | preset-weg NAME
               | plugin-presets PLUGIN a,b     Subagenten-Presets pflegen und je Plugin erlauben (auch Menü r → 7)

Telegram / Handy:
  clau --tg-token                 Bot-Token reinpasten (wird geprüft & gespeichert)
  clau --tg-setup                 Ermittelt & speichert die Gruppen-ID (Bot muss in der Gruppe sein)
  clau --tg-test                  Sendet eine Testnachricht in die Gruppe
  clau --tg-whoami                Zeigt deine Telegram-User-ID (für CLAU_TG_ALLOWED_USER)
  clau --tg-hooks-off             Entfernt die globalen Telegram-Hooks wieder
  clau --mirror                   LIVE-Modus: Session in tmux, parallel am Bildschirm
                                  UND im Telegram-Topic – in beide Richtungen bedienbar
                                  (Loslösen: Strg-b d, wieder ran: clau --mirror)
  clau --tg-bot                   Bot-Poller: vom Handy entwickeln (Dauerprozess, tmux/systemd)
                                  In einem Topic: /cd <pfad> setzen, dann Text = Anweisung an Claude.
  Phase 1 (Benachrichtigung): pro Session ein Topic, meldet Rückfrage/Fertig/Ende.
  Config (lokal, geheim): ~/.config/clau/telegram.conf
    CLAU_TG_ENABLED=1  CLAU_TG_BOT_TOKEN=...  CLAU_TG_GROUP_ID=...
    CLAU_TG_EVENTS="notification,stop,sessionend"  (welche Events melden)
    CLAU_TG_ALLOWED_USER="<id>"  (nur diese Telegram-ID darf per Bot Code ausführen)
    CLAU_TG_BRAIN=1  CLAU_TG_BRAIN_MODEL="222"  (Concierge: kleines Modell,
      das plaudert/navigiert und Coding-Aufträge an Claude weiterreicht; 0 = aus)
    CLAU_TG_PROJECT_ROOT="$HOME"  (wo nach Projekten gesucht wird)

Headless / Projekt-Modus:
  clau --headless -p "Prompt"
  clau --headless -p "Prompt" --effort high --max-turns 8 --max-budget-usd 1.5
  clau --new -f /pfad             Neues Projektverzeichnis anlegen und dort interaktiv starten
  clau --new --headless -f /pfad -p "Prompt" -m haiku --effort high --max-turns 8

Headless-Optionen:
  --headless                      Claude im print/headless mode (nicht interaktiv)
  -p, --prompt TEXT               Prompt-Text für headless mode (erforderlich bei --headless)
  -f, --folder PATH               Zielverzeichnis für --new
  -m, --mdl MODEL                 Modell: haiku | sonnet | opus | fable | owl:<ID>
      --backend claude|opencode|atomic|pi
                                  CLI-Harness für diesen Aufruf (Standard: claude,
                                  per-Verzeichnis in .clau.conf gespeichert via Menü
                                  "CLI-Harness wechseln").
      --effort LEVEL              low | medium | high | max
      --weiter                    Letzte Sitzung in diesem Ordner fortsetzen statt neu anfangen.
                                  Faustregel: gleiches Projekt + Folgeaufgabe → --weiter,
                                  neues Thema → ohne (neue Sitzung, kleiner Kontext).
      --max-turns N               Max. agentische Schritte
      --max-budget-usd USD        Kostenlimit
      --dangerously-skip-permissions
                                  Alle Permission-Prompts überspringen
      --interaction N             0 = vollautomatisch (keine Nachfragen, alle Rechte)
                                  1 = halbautomatisch (fragt nur bei Shellbefehlen)
                                  2 = Standard (fragt bei Planung & Architektur)
                                  Wird per-Verzeichnis in .clau.conf gespeichert.

Plugins (eigene Repos, siehe plugins/README.md):
  clau --plugin-add <url|Pfad|kicad|rechner|excel> [name] [--befehl "…"] [--yes]
                                  Plugin-Repo klonen, Vertrag prüfen, installieren
                                  (Bestätigung j/N; ohne Terminal nur mit --yes).
                                  Fremde MCP-Server ohne plugin.json (z. B. excel): Startbefehl wird
                                  erkannt oder per --befehl "uvx --from {ordner} prog stdio" gesetzt.
                                  Alias: clau --mcp-add
  clau --plugin-list              Alle Plugins: Ort (eingebaut/benutzer), Schalter, an/aus, Herkunft+Commit
  clau --plugin-update [name]     Benutzer-Repo-Plugins per git pull --ff-only aktualisieren
  clau --plugin-setup <name>      Plugin einrichten (Ordner/Token/Modell; interaktiv oder --setze K=V)
  clau --plugin-on <name>         Plugin dauerhaft einschalten (global, übersteht Neustarts)
  clau --plugin-off <name>        Plugin dauerhaft ausschalten
  clau --claude-status            JSON: Ist das Plugin claude an, wo liegt die Kontingent-Datei?
  clau --plugin-agent <name> [-m MODELL] [--harness claude]
                                  Fach-Agent: Sitzung im Plugin-Arbeitsordner, nur dieses Plugin als
                                  MCP-Server, agent.md als System-Prompt-Zusatz, Modell/Effort aus der Einrichtung
  clau --plugin-remove <name> [--yes]
                                  Benutzer-Plugin entfernen (stoppt vorher den Dienst)

Git-Helfer (aktuelles Repo):
  clau --git-up                   Lokale Änderungen committen & pushen
  clau --git-down                 Änderungen von origin holen (git pull --rebase)

Git-Helfer (Repo aus GitHub via SSH):
  clau --git-down NAME            Klont git@github.com:DavidFroe/NAME.git ins aktuelle Verzeichnis

Telegram-Bot (nanobot):
  clau --bot                      Geführt einrichten: nanobot installieren, Persona, Token, Telegram-ID, starten
  clau --bot liste|starten N|stoppen N|token N [--id ID]|token-loeschen N
                                  Bots verwalten (nur Antworten an erlaubte Telegram-IDs)
  clau --sitzungen                Plugin-Sitzungen des Sitzungsdienstes (die der Bot im Hintergrund führt)
  clau --sitzungen-dienst install|status|stop
                                  Sitzungsdienst als systemd-Benutzerdienst (nur 127.0.0.1, mit Schlüssel)

Delegation / Overlord (Aufträge an andere Rechner):
  clau --delegate <start|status|result|wait|more|stop|list> ...
                                  Aufgabe delegieren & verfolgen (clau_delegate.py)
  clau --overlord <add|list|remove|test|authline|run|status-all|panel> ...
  clau --overlord sitzungen                        Sitzungen aller angemeldeten Rechner (wie m dort), direkt anhängen
  clau --overlord server an [10m]|aus              Server: Tür für neue Rechner öffnen (festes Passwort, Bestätigung je Rechner)
  clau --overlord beitreten [ADRESSE] [--name N]   Client: an einem Overlord-Server anmelden (auch: Einstellungen → o)
                                  Overlord-Zielrechner verwalten; ohne Subbefehl = Overlord-Sitzung
  clau --overlord-agent <befehl> '<json>'
                                  Gegenstelle auf dem Zielrechner (plugins/overlord/overlord.py agent)

Model-Mappings:
  Claude Code (agentisch):  1=haiku(4.5)  2=sonnet(5.6)  3=opus(5.6)  4=fable(5)
  owlAPI (für --model N):   c=owl:141 (Sabi 27B, lokal)  9=owl:222 (Universal ab 96k, Standard)  0=owl:free
  owlAPI direkt:            -m owl:350  oder  -m 350   (interaktiv: Live-Liste der owlAPI)

Token-Optimierung (in .clau.conf konfigurierbar):
  CLAU_AUTO_COMPACT_WINDOW="90000"   Festes Auto-Compact-Limit (leer = Prozent-basiert)
  CLAU_AUTO_COMPACT_PCT="80"         Prozent des Context-Windows (Default 80)
  CLAU_DISABLE_TOOLS="WebFetch,Agent"  Tools aus System-Prompt entfernen (kommagetrennt)
  CLAU_DISABLE_ARTIFACT="1"          Artifacts deaktivieren (spart ~2-3K Tokens)
  CLAU_DISABLE_AGENT_VIEW="1"        Hintergrund-Agenten deaktivieren (spart ~1-2K Tokens)
  CLAU_TRACE="0"                     1 = Denkprotokoll/Fortschritt der Session mitschneiden (Proxy; Datei <sid>.trace.jsonl); Abruf live:
                                     clau --verfolgen [--port P] status|lesen [seit]|live|an|aus, per MCP aktivitaet_lesen/fortschritt
  CLAU_PI_INSTALL="0"                1 = bei clau --install auch pi (earendil-works/pi, MIT) von GitHub holen; Harness: --backend pi
                                     CLAU_PI_HOME=<Pfad> (Installation + eigene Konfig), CLAU_PI_VERSION=<Tag>
  CLAU_ATOMIC_INSTALL="0"            1 = bei clau --install auch atomic (bastani-inc/atomic, MIT) von GitHub holen; Harness: --backend atomic
                                     CLAU_ATOMIC_HOME=<Pfad> (Installation + eigene Konfig, ~1,5 GB frei nötig), CLAU_ATOMIC_VERSION=<Tag>
  CLAU_ESC="0"                       1 = Laufzeit-Eskalation: bei zu vielen Kompaktierungen/Fehlern/Abbrüchen/Schleifen auf CLAU_ESC_TARGET
                                     (z.B. d-qwen3.8-flash-next-q3xl-1x261k) umschalten; Schwellen CLAU_ESC_COMPACT=3 _FEHLER=5
                                     _ABBRUECHE=3 _SCHLEIFE=4 _FENSTER=60 (Anfragen) _ZURUECK=0 (0 = bleibt); von außen steuerbar:
                                     clau --eskalation status|an|aus|jetzt|zurueck|set k=v   (Statistik am Sessionende)
  CLAU_PICOGK="0"                    1 = PicoGK-Voxel-CAD (Docker, C#) als MCP einschalten, siehe plugins/picogk/picogk_mcp.py
  CLAU_SOLIDCRAFT="0"                1 = SolidCraft-CAD-MCP (Brücke :8311, nur owl-Modelle) einschalten, siehe plugins/solidcraft/solidcraft_mcp.py
  (Websuche + Multimedia: Propeller-Plugin, clau --plugin-add propeller)
  CLAU_GITEA=1 / CLAU_GITEA_PORT=3300  Gitea (lokaler Git-Server + Tickets) ein/aus bzw. Port, sonst aus der Einstellung; CLAU_GITEA_PROJECT=0 schaltet es für ein Projekt ab
  CLAU_PI_SUB="0"                    pi als Subagent (MCP-Tool pi_sub); CLAU_PI_SUB_MODEL="owl:129" Modell, CLAU_PI_SUB_MAX="3" gleichzeitig pro Hauptagent (0 = keine Subagenten)
  CLAU_SPAWN_MCP="0"                 1 = MCP spawn (Subagenten-Sitzungen starten/listen/stoppen, Vorlagen-Katalog), siehe clau_spawn_mcp.py
  CLAU_WEBUI="0"                     1 = ccclauwebui erlaubt (clau --webui start), CLAU_WEBUI_PORT="80" Port (z. B. 81 wenn 80 belegt ist);
                                     CLAU_WEBUI_CHAT_URL (Open WebUI), CLAU_WEBUI_GIT_URL, CLAU_WEBUI_PASSWORT (nötig außerhalb von 127.0.0.1)
  CLAU_A2A="auto"                    Aufgaben zwischen Master und Subagenten (A2A, a2a_mcp.py): auto = an, wenn spawn an ist; 1 an, 0 aus.
                                     CLAU_A2A_PING=0 schaltet den Hinweis in die tmux-Sitzung des Empfängers ab
  CLAU_LIST_MAX="50"                 Sessions je Seite in den Session-Listen (Menü m)
  CLAU_OWL_BYPASS="1"                Als root und Autonomie 0: owl-Sessions ohne Prüfung im Auto-Modus (0 = Prüfung bleibt)
  CLAU_SUDO="0"                      1 = sudo-Passwort einmal pro Session abfragen (gilt bis Session-Ende, nicht gespeichert; Qode/nano und Claude Code)
  CLAU_SUDO_MIN="30"                 Harte Obergrenze für die sudo-Freigabe in Minuten (Refresher beendet sich selbst + sudo -k)
  CLAU_BACKEND="claude"               Harness (CLI): claude (Standard) | nano | opencode | atomic | pi
  CLAU_TIMEOUT_DEFAULT="1800000"     Default Bash-Timeout in ms (30 Min = 1800000)
  CLAU_TIMEOUT_MAX="7200000"         Max Bash-Timeout in ms (120 Min = 7200000)
  CLAU_OWL_TIMEOUT="1800"            owlAPI-Request-Timeout in Sekunden (Default 1800 = 30 Min)
  CLAU_OWL_MAX_WAIT=""               X-Owl-Max-Wait an QuiteQue: leer = Timeout-60 (1740), Zahl = fest, 0 = nicht senden
  owlAPI-Proxy-Logs: ~/.cache/clau/proxy/<Session>-<Modell>-<PID>.log (owl_proxy.log = das neueste)
  CLAU_OWL_MINIMAL_TOOLS="1"         Schlankes Tool-Set + keine MCP-Server für owlAPI (Default an)
  CLAU_OWL_TOOLS="Read,Write,Edit,Bash"  Tool-Allowlist für owl-Modelle (Standard; Hauptmenü x schaltet pro Verzeichnis um)
  CLAU_UPDATE_CHECK="1"              Beim Start gegen GitHub auf Updates prüfen (0 = aus)
  CLAU_OFFLINE="0"                   1 = ohne Internet: kein Update-Check, keine Netz-Installation
  CLAU_TEAM="0"                      1 = Team-Modus (Teamleiter owl-122, Ausführer-Agenten owl-121)
  CLAU_TEAM_LEAD_MODEL="122"         Teamleiter-Modell (QuiteQue-ID)
  CLAU_TEAM_EXEC_MODEL="129"         Ausführer-Modell (Agenten mit model: sonnet)
  CLAU_TEAM_MAX_AGENTS="5"           Max. parallele Ausführer bei freien Slots
  CLAU_TEAM_SLOTS_121="2"            Max. gleichzeitige Anfragen an 121 (Rest wartet im Proxy)
  CLAU_TEAM_STATUS_URL="http://127.0.0.1:8293/slots"  Slot-Status für das Tool llm_status
  CLAU_API="0"                       1 = Fernsteuerung beim clau-Start im Hintergrund starten
  CLAU_API_BIND="127.0.0.1:7010"     Adresse der Fernsteuerung
  CLAU_API_TOKEN=""                  Bearer-Token (Pflicht bei nicht-lokalem Bind)
  CLAU_OWL_ROUTES=""                 Modelle direkt statt über QuiteQue, z.B.
                                     "120=http://h:8292/v1,121=http://h:8293/v1#qwen3.8-flash-next"
  CLAU_UPDATE_CHECK_INTERVAL="86400" Prüf-Intervall in Sekunden (Default 1×/Tag)
HELP_EOF
}

# Über welchen Zugang ein owlAPI-Modell läuft (Spalte in „Häufig genutzt“): Abo vs. API-Key vs. lokal
_zugang_label() {
  case "$1" in
    qwenplan) echo "Qwen-Plan (Abo)" ;;
    alibaba) echo "Alibaba API-Key" ;;
    deepseek) echo "DeepSeek API-Key" ;;
    openrouter) echo "OpenRouter" ;;
    propellera|lokal|local) echo "lokal" ;;
    google*|gemini) echo "Google" ;;
    claude|anthropic) echo "Claude" ;;
    *) [[ "${2:-}" == "GRATIS" || "${2:-}" == "gratis" ]] && echo "gratis" || echo "${1:-?}" ;;
  esac
}

# Nachtrabatt im Qwen-Abo (15–01 Uhr deutsche Zeit): weniger Credits. owls usage.cost rechnet trotzdem
# immer mit dem Tagespreis – die Anzeige hier ist nur ein Hinweis. Liste: CLAU_QWEN_RABATT ("id:prozent …").
_rabatt_prozent() {
  local e
  for e in ${CLAU_QWEN_RABATT:-279:40 280:40 281:40 278:50 283:50 284:50 285:50}; do
    [[ "${e%%:*}" == "$1" ]] && { echo "${e#*:}"; return 0; }
  done
  return 1
}

# 0 = Rabattzeit läuft gerade (15:00–00:59 Europe/Berlin)
_rabatt_jetzt() {
  local h; h="$(TZ=Europe/Berlin date +%H 2>/dev/null)"; h=$((10#${h:-12}))
  [[ "$h" -ge 15 || "$h" -lt 1 ]]
}

_rabatt_hinweis() {
  local p; p="$(_rabatt_prozent "$1")" || return 0
  if _rabatt_jetzt; then echo "  −${p}% JETZT (Nacht 15–01)"; else echo "  −${p}% ab 15 Uhr"; fi
}

# Nummer eines Anbieter-Modells in der Schnellstart-Liste: 5, 6, 7, 8, 10, 11, … (9 bleibt Universal)
_prov_nr() { local n=$(( 5 + $1 )); [[ "$n" -ge 9 ]] && n=$((n + 1)); echo "$n"; }
# Nummer → owl-Modell-ID des Anbieters (leer, wenn es die Nummer nicht gibt)
_prov_id_von_nr() {
  local i=0 line
  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    [[ "$(_prov_nr "$i")" == "$1" ]] && { printf '%s\n' "${line%%$'\t'*}"; return 0; }
    i=$((i + 1))
  done < <(python3 "$CLAU_DIR/providers.py" list 2>/dev/null)
  return 1
}

model_from_number() {
  case "${1:-}" in
    1) CLAU_MODEL="haiku" ;;
    2) CLAU_MODEL="sonnet" ;;
    3) CLAU_MODEL="opus" ;;
    4) CLAU_MODEL="fable" ;;     # Claude Fable 5
    9) CLAU_MODEL="owl:222" ;;   # Universal: beliebiges geladenes Modell ab 96k
    c|C) CLAU_MODEL="owl:141" ;; # Sabi Noema 27B (lokal, Vision, Tools)
    0) CLAU_MODEL="owl:free" ;;  # free Router gratis
    *)
      local _pid
      if [[ "${1:-}" =~ ^[0-9]+$ ]] && _pid="$(_prov_id_von_nr "$1")" && [[ -n "$_pid" ]]; then
        CLAU_MODEL="owl:$_pid"      # 5, 6, 7 … = Anbieter-Modelle der Schnellstart-Liste
      else
        echo "Unbekanntes Modell-Kürzel: $1 (erlaubt: 1-4=Claude CLI, 5…=Anbieter-Modelle aus clau → w, 9=owl:222, c=owl:141, 0=owl:free, sonst -m owl:<ID>)" >&2
        exit 1
      fi
      ;;
  esac
}

normalize_model_name() {
  case "${1:-}" in
    haiku|sonnet|opus|fable)
      CLI_MODEL_OVERRIDE="$1"
      ;;
    owl:*)
      CLI_MODEL_OVERRIDE="$1"
      ;;
    *)
      # Bare Zahl oder ID → als owl-Modell interpretieren
      if [[ "$1" =~ ^[0-9]+$ ]] || [[ "$1" =~ ^[a-z] ]]; then
        CLI_MODEL_OVERRIDE="owl:$1"
      else
        echo "Ungültiges Modell: $1 (erlaubt: haiku|sonnet|opus|fable oder owl:<ID>)" >&2
        exit 1
      fi
      ;;
  esac
}

# Claude-Kurznamen fuer Harnesses ohne Anthropic-Anmeldung (Qode, atomic, pi): die Abo-Modelle in QuiteQue.
# Nie die "-api"-Varianten (Abrechnung pro Token). Ueberschreibbar: CLAU_ALIAS_SONNET=claude-sonnet-5-5 usw.
_claude_alias_owl() {
  case "$1" in
    sonnet) echo "owl:${CLAU_ALIAS_SONNET:-claude-sonnet-5-5}" ;;
    opus)   echo "owl:${CLAU_ALIAS_OPUS:-claude-opus-5-5}" ;;
    haiku)  echo "owl:${CLAU_ALIAS_HAIKU:-claude-haiku-4-5}" ;;
    fable)  echo "owl:${CLAU_ALIAS_FABLE:-claude-fable-5-1}" ;;
    *) echo "$1" ;;
  esac
}
effective_model() {
  local _m; _m="$(_effective_model_roh)"
  case "$(effective_backend)" in
    nano|atomic|pi) _claude_alias_owl "$_m" ;;
    *) echo "$_m" ;;
  esac
}
_effective_model_roh() {
  if [[ -n "${CLI_MODEL_OVERRIDE:-}" ]]; then
    echo "$CLI_MODEL_OVERRIDE"
  elif team_active; then
    # Team-Set lokal läuft über den lokalen Teamleiter
    echo "owl:$(team_lead_model)"
  elif team_on && [[ "$(team_set)" == "claude" ]]; then
    team_lead_model
  elif [[ -n "${CLAU_MODEL:-}" ]]; then
    echo "$CLAU_MODEL"
  else
    echo ""
  fi
}

# CLI-Engine (nicht zu verwechseln mit dem Modell-Routing owl-vs-Claude):
# "claude" (Claude Code, Standard) oder "opencode".
# "Externe" Engines (eigene CLI, sprechen OpenAI-Format direkt, kein Claude Code): opencode und atomic
_ext_engine() { [[ "$(effective_backend)" == "opencode" || "$(effective_backend)" == "atomic" || "$(effective_backend)" == "pi" ]]; }

effective_backend() {
  local b
  if [[ -n "${CLI_BACKEND_OVERRIDE:-}" ]]; then
    b="$CLI_BACKEND_OVERRIDE"
  elif team_on; then
    b="claude"   # Team braucht Claude Code als Teamleiter
  else
    case "${CLAU_BACKEND:-claude}" in qwenplan) b=claude ;; *) b="${CLAU_BACKEND:-claude}" ;; esac   # qwenplan gibt es nicht mehr
  fi
  if [[ "$b" == claude ]] && ! _claude_an; then
    if _cpu_alt; then b=nano; else b=pi; fi
  fi
  echo "$b"
}

# Übersetzt den internen Claude-Modell-Kurznamen in die volle Modell-ID, die die
# claude-CLI erwartet. Explizit gepinnt auf die aktuelle Generation (Stand 2026-09):
#   haiku=Haiku 4.5, sonnet=Sonnet 5.6, opus=Opus 5.6, fable=Fable 5.
# Bei neuer Generation hier einmalig aktualisieren.
claude_cli_model() {
  # CLAU_CC_1M=1 (Standard): Sonnet/Opus mit 1M-Kontext ("[1m]"); 0 = 200k-Fenster.
  local sfx=""; [[ "${CLAU_CC_1M:-1}" == "1" ]] && sfx="[1m]"
  case "${1:-}" in
    haiku)  echo "claude-haiku-5-5" ;;
    sonnet) echo "claude-sonnet-5-6${sfx}" ;;
    opus)   echo "claude-opus-5-6${sfx}" ;;
    fable)  echo "claude-fable-5-1" ;;
    *) echo "$1" ;;
  esac
}

show_current() {
  local mdl="${CLAU_MODEL:-<nicht gesetzt>}"
  local route="Claude Code (agentisch)"
  if is_owl_model "${CLAU_MODEL:-}"; then
    route="owlAPI Chat (${OWL_BASE_URL}, Modell $(owl_model_id "${CLAU_MODEL}"))"
  fi
  if team_on; then
    route="Team-Modus ($(team_set_label))"
  fi
  echo "Aktuelles Verzeichnis : $(pwd)"
  echo "Konfiguriertes Modell : $mdl"
  echo "Modell-Route          : $route"
  echo "Harness                 : $(effective_backend)"
  echo "Session-Name          : ${CLAU_SESSION_NAME:-<keiner>}"
  echo "Feste Session-ID      : ${CLAU_SESSION_ID:-<keine>}"
  echo "Autonomie-Level       : $(interaction_label)"
  echo "Effort                : ${CLAU_EFFORT:-medium (Standard)}"
  echo "sudo NOPASSWD         : $(sudo_is_enabled && echo "AN  ($SUDO_FILE)" || echo "AUS")"
  local cw="$(effective_context_window "${CLAU_MODEL:-}")"
  [[ -n "$cw" ]] && echo "Context-Window          : $cw Tokens"
  local trigger="$(compute_auto_compact_window "${cw:-0}")"
  [[ -n "$trigger" && "$trigger" -gt 0 ]] && echo "Compact-Trigger           : $trigger Tokens"
  echo "Auto-Compact          : $(auto_compact_status)"
  echo "Blockierte Tools      : ${CLAU_DISABLE_TOOLS:-<keine>}"
  echo "Artifacts deaktiviert : ${CLAU_DISABLE_ARTIFACT:-0}"
  echo "Agent-View deaktiviert: ${CLAU_DISABLE_AGENT_VIEW:-0}"
  if team_on; then
    echo "Team-Modus            : AN ($(team_set_label), max. $(_team_exec_slots) parallel / ${CLAU_TEAM_MAX_AGENTS:-5} Agenten)"
    team_active && echo "Team-Status-URL       : ${CLAU_TEAM_STATUS_URL}"
  else
    echo "Team-Modus            : aus"
  fi
  if [[ "${CLAU_API:-0}" == "1" ]]; then
    echo "Fernsteuerung (API)   : AN (${CLAU_API_BIND}, Token $([[ -n "${CLAU_API_TOKEN:-}" ]] && echo gesetzt || echo "nicht gesetzt"))"
  else
    echo "Fernsteuerung (API)   : aus"
  fi
  local owl_id_for_preset=""
  if [[ "${CLAU_MODEL:-}" == owl:* ]]; then owl_id_for_preset="${CLAU_MODEL#owl:}"; fi
  local preset_d="" preset_m=""
  if [[ -n "$owl_id_for_preset" ]]; then
    preset_d="${TIMEOUT_PRESET_DEFAULT[$owl_id_for_preset]:-}"
    preset_m="${TIMEOUT_PRESET_MAX[$owl_id_for_preset]:-}"
  fi
  local preset_indicator=""
  if [[ -n "$preset_d" && "$CLAU_TIMEOUT_DEFAULT" == "$preset_d" && "$CLAU_TIMEOUT_MAX" == "$preset_m" ]]; then
    preset_indicator=" (Preset)"
  elif [[ -n "$preset_d" ]]; then
    preset_indicator=" (angepasst, Preset: $(( preset_d / 60000 )) / $(( preset_m / 60000 )) Min)"
  fi
  echo "Timeout Default        : $(( CLAU_TIMEOUT_DEFAULT / 60000 )) Min (${CLAU_TIMEOUT_DEFAULT} ms)${preset_indicator}"
  echo "Timeout Max            : $(( CLAU_TIMEOUT_MAX / 60000 )) Min (${CLAU_TIMEOUT_MAX} ms)"
}

# Gibt Zellen spaltenweise aus (füllt Spalte für Spalte, Breite nach Terminal).
# $1 = Zellenbreite, Rest = Zellen
_print_cols() {
  local w="$1"; shift
  local n=$# tw="${COLUMNS:-}"
  [[ -n "$tw" ]] || tw="$(tput cols 2>/dev/null || echo 120)"
  local cols=$(( (tw - 2) / w )); [[ "$cols" -ge 1 ]] || cols=1
  local rows=$(( (n + cols - 1) / cols ))
  local cells=("$@") r c i line
  for ((r = 0; r < rows; r++)); do
    line=""
    for ((c = 0; c < cols; c++)); do
      i=$(( c * rows + r ))
      [[ "$i" -lt "$n" ]] || continue
      line+="$(printf "%-${w}s" "${cells[$i]}")"
    done
    echo "  ${line%"${line##*[![:space:]]}"}"
  done
}

# Schnellauswahl ändern: „+ID …“ dazu, „-ID …“ weg, „^ID“ nach oben, „=ID …“ ganze Liste, „standard“.
# Liefert die neue Liste (stdout) oder rc 1 bei ungültiger Eingabe. Reine Funktion – testbar.
_favs_aendern() {
  local liste="$1" eingabe="$2" op ids id neu
  read -r -a ids <<< "${eingabe:1}"
  op="${eingabe:0:1}"
  [[ "$eingabe" == standard ]] && { echo "$CLAU_MODEL_FAVS_STANDARD"; return 0; }
  for id in "${ids[@]}"; do [[ "$id" =~ ^[A-Za-z0-9._:-]{1,40}$ ]] || return 1; done
  [[ "${#ids[@]}" -gt 0 ]] || return 1
  case "$op" in
    +) neu="$liste"; for id in "${ids[@]}"; do [[ " $neu " == *" $id "* ]] || neu="$neu $id"; done ;;
    -) neu=""; for id in $liste; do [[ " ${ids[*]} " == *" $id "* ]] || neu="$neu $id"; done ;;
    ^) neu="${ids[*]}"; for id in $liste; do [[ " ${ids[*]} " == *" $id "* ]] || neu="$neu $id"; done ;;
    =) neu="${ids[*]}" ;;
    *) return 1 ;;
  esac
  neu="${neu# }"; echo "${neu# }"
}

_favs_menu() {
  local e neu line id st own ctx price name
  while true; do
    echo
    echo "Schnellauswahl (gilt für alle Projekte auf diesem Rechner):"
    for id in ${CLAU_MODEL_FAVS:-}; do
      name="(nicht in der owlAPI-Liste)"
      for line in "$@"; do
        IFS=$'\t' read -r fid st own ctx price name2 <<< "$line"
        [[ "$fid" == "$id" ]] && { name="$name2 · $(_zugang_label "$own" "$price")"; break; }
      done
      printf '  %5s  %s\n' "$id" "${name:0:70}"
    done
    echo "  +ID …   hinzufügen      -ID …   entfernen      ^ID   nach oben"
    echo "  =ID …   ganze Liste     standard   Werkseinstellung      Enter   fertig"
    printf "Änderung: "; read -r e || return 0
    [[ -z "$e" ]] && return 0
    if neu="$(_favs_aendern "${CLAU_MODEL_FAVS:-}" "$e")"; then
      CLAU_MODEL_FAVS="$neu"; save_config
    else
      echo "  Nicht verstanden – z. B. +281 277  oder  -350 399"
    fi
  done
}

# Feste Presets (auch ohne owlAPI-Verbindung): Taste → owl-ID
declare -gA OWL_PRESETS=( ["c"]="141" ["9"]="222" ["0"]="free" )

# Modell-Portfolio als TSV: id<TAB>status<TAB>anbieter<TAB>ctx<TAB>preis<TAB>name.
# QuiteQue-Modelle (owlAPI, gecacht) + eigene Anbieter (providers.py, nur mit Key).
# Auch das Preset-Menü der Subagenten nutzt diese Liste (_modell_waehlen).
_modell_portfolio() {
  local rows=() line id st own ctx price name
  while IFS= read -r line; do
    IFS=$'\t' read -r id st own ctx price name <<< "$line"
    [[ "$id" == "121" || "$id" == "122" || "$id" == "126" || "$id" == "139" || "$id" == "222" || "$id" == "free" ]] && continue
    [[ "$ctx" -ge 64000 ]] || continue
    rows+=("$line")
  done < <(_owl_models_tsv 2>/dev/null)
  # Anbieter-Modelle stehen im eigenen Block, nicht zusätzlich in der owlAPI-Liste
  local prov=() pl keep=()
  while IFS= read -r line; do [[ -n "$line" ]] && prov+=("$line"); done < <(python3 "$CLAU_DIR/providers.py" list 2>/dev/null)
  if [[ "${#prov[@]}" -gt 0 ]]; then
    for line in "${rows[@]}"; do
      for pl in "${prov[@]}"; do [[ "${pl%%$'\t'*}" == "${line%%$'\t'*}" ]] && continue 2; done
      keep+=("$line")
    done
    rows=("${keep[@]}")
    for pl in "${prov[@]}"; do
      IFS=$'\t' read -r id pname ctx name <<< "$pl"
      rows+=("$id	OK	$pname	$ctx	API	$name")
    done
  fi
  [[ "${#rows[@]}" -gt 0 ]] || return 1
  printf '%s\n' "${rows[@]}"
}

choose_model_interactive() {
  local rows=() line id st own ctx price name
  while IFS= read -r line; do [[ -n "$line" ]] && rows+=("$line"); done < <(_modell_portfolio 2>/dev/null)
  # Eigene Anbieter: Kennung qp1, or1, … je Modell; Zuordnung Kennung → owl-ID
  local prov=() pid pname pctx pmodel
  while IFS= read -r line; do [[ -n "$line" ]] && prov+=("$line"); done < <(python3 "$CLAU_DIR/providers.py" list 2>/dev/null)
  local -A kennung_id=()
  local -A anbieter_nr=()
  local -A nr_id=()
  local rows_owl_ok=0 kn aid
  for line in "${prov[@]}"; do
    IFS=$'\t' read -r pid pname pctx pmodel <<< "$line"
    # Präfix aus der Modell-ID (qp-…, or-…); Nummer je Anbieter in Listenreihenfolge
    aid="${pid%%-*}"
    anbieter_nr[$aid]=$(( ${anbieter_nr[$aid]:-0} + 1 ))
    kn="${aid}${anbieter_nr[$aid]}"
    kennung_id[$kn]="$pid"
    nr_id[$(_prov_nr $((${#nr_id[@]})))]="$pid"
  done
  # owlAPI-Block nur zeigen, wenn es Nicht-Anbieter-Modelle gibt (QuiteQue/direkt)
  local owl_da=0
  case "${OWL_BASE_URL:-}" in ""|*quiteque.example*|*"<"*) rows_owl_ok=0 ;; *) rows_owl_ok=1 ;; esac
  for line in "${rows[@]}"; do
    [[ "$rows_owl_ok" -eq 1 ]] || break
    IFS=$'\t' read -r id st own ctx price name <<< "$line"
    [[ "$own" == "API" ]] || { owl_da=1; break; }
  done

  local show_more=0
  while true; do
    echo
    echo "Modell wählen:"
    echo "  --- Claude Code mit Claude-Abo ---"
    _print_cols 38 "1) haiku   Haiku 5.5" "2) sonnet  Sonnet 5.6 1M" "3) opus    Opus 5.6 1M" "4) fable   Fable 5.1"
    if [[ "${#prov[@]}" -gt 0 ]]; then
      echo "  --- Eigene Anbieter (API-Key/Abo) · Schnellstart-Liste · a) Modelle hinzufügen   d5) Nr. entfernen (d5,6) ---"
      local prev_anbieter="" aid2="" nr2=0 pidx=0
      for line in "${prov[@]}"; do
        IFS=$'\t' read -r pid pname pctx pmodel <<< "$line"
        aid2="${pid%%-*}"
        if [[ "$pname" != "$prev_anbieter" ]]; then
          echo "  · $pname"
          prev_anbieter="$pname"; nr2=0
        fi
        nr2=$((nr2 + 1))
        printf '  %-5s %-34.34s %5s\n' "$(_prov_nr "$pidx"))" "$pmodel" "$((pctx / 1000))k"
        pidx=$((pidx + 1))
      done
    fi
    echo "  a) Modell zur Schnellstart-Liste hinzufügen   d<Nr>) entfernen   k) Anbieter/API-Keys einrichten   r) Modelle je Rolle"
    if [[ "$owl_da" -eq 1 ]]; then
    echo "  --- Lokal (PropellerA, gratis) + Free-Plan, via owlAPI ---"
    printf '  %-2s %-12s %-9s %-5s %-8s %s\n' "" "Name" "ID" "Ctx" "Sessions" "Info"
    printf '  %-2s %-12s %-9s %-5s %-8s %s\n' \
      "9)" "Universal"  "owl:222"  "96k+" "-"       "beliebiges geladenes Modell ab 96k, lädt nie um, Modell wechselt je nach Auslastung  [Enter]" \
      "c)" "Sabi 27B"   "owl:141"  "97k"  "1"       "Sabi Noema (Qwen3.8 27B) · unzensiert · Vision, Tools, Denken" \
      "0)" "Free-Plan"  "owl:free" "-"    "-"       "QuiteQue-Router, gratis"
    local cells=() i=1 m grp prev="" ctxs short fid
    # Weitere lokale Modelle (PropellerA) live aus der QuiteQue-Liste: nur online, ohne die oben schon genannten; Auswahl per ID
    local lok=() lid lst lown lctx lprice lname
    for line in "${rows[@]}"; do
      IFS=$'\t' read -r lid lst lown lctx lprice lname <<< "$line"
      [[ "$lown" == "propellera" && "$lst" == OK* && "$lid" != "141" ]] || continue
      lname="${lname#TEST · }"; lname="${lname#Lokal: }"; lname="${lname#PropellerA: }"; lname="${lname%% — *}"
      lok+=("$(printf '%4s %-24.24s %4s' "$lid" "$lname" "$((lctx / 1000))k")")
    done
    if [[ "${#lok[@]}" -gt 0 ]]; then
      echo "  · weitere lokale Modelle (live, Auswahl per ID)"
      _print_cols 40 "${lok[@]}"
    fi
    if [[ "$show_more" -eq 0 ]]; then
      if [[ "${#rows[@]}" -gt 0 ]]; then
        echo "  --- Häufig genutzt (owlAPI) · Auswahl per ID · Preis \$/MTok ein/aus ---"
        for fid in ${CLAU_MODEL_FAVS:-}; do
          for line in "${rows[@]}"; do
            IFS=$'\t' read -r id st own ctx price name <<< "$line"
            [[ "$id" == "$fid" ]] || continue
            if [[ "$ctx" -ge 1000000 ]]; then ctxs="$((ctx / 1000000))M"; else ctxs="$((ctx / 1000))k"; fi
            short="${name%% (*}"; short="${short#Anthropic }"; short="${short#Google }"; short="${short#OpenAI }"
            price="${price//\$/}"; [[ "$price" == "GRATIS" ]] && price="gratis"
            printf '  %4s  %-28.28s %-18s %5s  %s%s\n' "$id" "$short" "$(_zugang_label "$own" "$price")" "$ctxs" "$price" "$(_rabatt_hinweis "$id")"
            break
          done
        done
      else
        echo "  (owlAPI nicht erreichbar — Liste fehlt, Presets und 'o' gehen trotzdem)"
      fi
      echo "  m) mehr …  (alle weiteren owlAPI-Modelle)    s) Schnellauswahl bearbeiten"
    else
      if [[ "${#rows[@]}" -gt 0 ]]; then
        echo "  --- owlAPI live (${OWL_BASE_URL}) · Auswahl per ID · Preis \$/MTok ein/aus ---"
        cells=()
        for line in "${rows[@]}"; do
          IFS=$'\t' read -r id st own ctx price name <<< "$line"
          [[ "$own" == "API" ]] && continue   # Anbieter-Modelle stehen im eigenen Block oben
          case "$own" in
            openrouter) grp="OpenRouter" ;; alibaba) grp="Alibaba (API-Key)" ;; qwenplan) grp="Qwen-Plan (Abo)" ;; xai) grp="xAI" ;;
            deepseek) grp="DeepSeek" ;; claude|anthropic) grp="Claude" ;;
            *) [[ "$price" == "GRATIS" ]] && grp="gratis" || grp="$own" ;;
          esac
          if [[ "$grp" != "$prev" ]]; then
            [[ "${#cells[@]}" -gt 0 ]] && _print_cols 47 "${cells[@]}"
            echo "  · $grp"
            cells=(); prev="$grp"
          fi
          if [[ "$ctx" -ge 1000000 ]]; then ctxs="$((ctx / 1000000))M"; else ctxs="$((ctx / 1000))k"; fi
          short="${name%% (*}"; short="${short#Anthropic }"; short="${short#Google }"; short="${short#OpenAI }"
          price="${price//\$/}"; [[ "$price" == "GRATIS" ]] && price="gratis"
          short="${short#Meta }"; short="${short#MoonshotAI }"
          cells+=("$(printf '%4s %-23.23s %4s %s' "$id" "$short" "$ctxs" "$price")")
        done
        [[ "${#cells[@]}" -gt 0 ]] && _print_cols 47 "${cells[@]}"
      else
        echo "  (owlAPI nicht erreichbar — Liste fehlt, Presets und 'o' gehen trotzdem)"
      fi
      echo "  m) weniger  (zurück zu den häufig genutzten)"
    fi
    if [[ "$owl_da" -eq 1 ]]; then
      # Propeller-Plugin (Websuche + Bild/Video/Ton/Sprache/3D über QuiteQue): Zustand sichtbar machen
      if _plugins_liste | cut -f1 | grep -qx propeller; then
        if _plugin_aktiv_effektiv propeller; then
          echo "  Propeller-Plugin: AN (Websuche + Bild/Video/Ton/Sprache/3D als Werkzeuge) · ausschalten: g"
        else
          echo "  Propeller-Plugin: aus (Websuche + Bild/Video/Ton/Sprache/3D) · einschalten: g"
        fi
      else
        echo "  Propeller-Plugin (Websuche + Multimedia) nicht installiert: clau --plugin-add propeller"
      fi
    fi
    echo "  o) owlAPI-ID direkt eingeben"
    fi
    local dflt=9; [[ "$owl_da" -eq 1 ]] || dflt=2
    if [[ "$owl_da" -eq 1 ]]; then
      printf "Auswahl [1-4, 9, c, 0, qp1/or1…, owl-ID, k, m, o, r, s, Enter=%s]: " "$dflt"
    else
      printf "Auswahl [1-4, Anbieter-Nr., a, d<Nr>, k, Enter=%s]: " "$dflt"
    fi
    local choice; read -r choice
    choice="${choice:-$dflt}"

    case "$choice" in
      1) CLAU_MODEL="haiku"; break ;;
      2) CLAU_MODEL="sonnet"; break ;;
      3) CLAU_MODEL="opus"; break ;;
      4) CLAU_MODEL="fable"; break ;;
      9|c|C|0) CLAU_MODEL="owl:${OWL_PRESETS[${choice,,}]}"; break ;;
      m|M) show_more=$((1 - show_more)); continue ;;
      k|K)
        python3 "$CLAU_DIR/providers.py" setup || true
        choose_model_interactive; return ;;
      r|R) _rollen_menu; continue ;;
      a|A) python3 "$CLAU_DIR/providers.py" hinzu || true; choose_model_interactive; return ;;
      [dD][0-9]*)
        local _ids=() _n _pid2
        for _n in $(tr ',;' '  ' <<< "${choice:1}"); do
          _pid2="${nr_id[$_n]:-}"; [[ -n "$_pid2" ]] && _ids+=("$_pid2") || echo "Keine Anbieter-Nr. $_n."
        done
        [[ "${#_ids[@]}" -gt 0 ]] && python3 "$CLAU_DIR/providers.py" weg "${_ids[@]}"
        choose_model_interactive; return ;;
      [0-9]|[0-9][0-9])
        if [[ -n "${nr_id[$choice]:-}" ]]; then CLAU_MODEL="owl:${nr_id[$choice]}"; break; fi
        echo "Ungültige Nummer: $choice" ;;
      s|S) _favs_menu "${rows[@]}"; continue ;;
      [a-z][a-z][0-9]|[a-z][a-z][0-9][0-9])
        if [[ -n "${kennung_id[$choice]:-}" ]]; then
          CLAU_MODEL="owl:${kennung_id[$choice]}"; break
        fi
        echo "Ungültige Kennung: $choice" ;;
      p[1-9]|p[1-9][0-9])
        # Alte Schreibweise p1, p2, … geht weiter (Position in der Anbieter-Liste)
        local pn="${choice#p}"
        if [[ "$pn" -le "${#prov[@]}" ]]; then
          line="${prov[$((pn - 1))]}"; CLAU_MODEL="owl:${line%%$'\t'*}"; break
        fi
        echo "Ungültige Auswahl." ;;
      o|O)
        printf "owlAPI-Modell-ID: "
        local tmp_id; read -r tmp_id
        if [[ -n "$tmp_id" ]]; then
          CLAU_MODEL="owl:${tmp_id}"
          break
        fi
        echo "Abgebrochen."
        ;;
      *)
        local hit=""
        for line in "${rows[@]}"; do
          [[ "${line%%$'\t'*}" == "$choice" ]] && { hit="$choice"; break; }
        done
        if [[ -n "$hit" ]]; then CLAU_MODEL="owl:${hit}"; break; fi
        echo "Ungültige Auswahl."
        ;;
    esac
  done

  # Timeout-Preset für das gewählte Modell anwenden
  apply_timeout_for_model "$CLAU_MODEL"
  save_config
  echo "Modell: $CLAU_MODEL"
}

# QuiteQue-Benutzer wählen: gilt für nano, Claude Code und Zähler
choose_user_interactive() {
  echo
  echo "QuiteQue-Benutzer wählen (aktuell: $QQ_USER):"
  echo "  1) ccclau   normale Priorität"
  echo "  2) master   höchste Priorität"
  printf "Auswahl [1-2, Enter=Zurück]: "
  local c; read -r c
  case "$c" in
    1) CLAU_QQ_USER="ccclau" ;;
    2) CLAU_QQ_USER="master" ;;
    *) return 0 ;;
  esac
  QQ_USER="$CLAU_QQ_USER"
  save_config
  echo "Benutzer: $QQ_USER"
}

choose_backend_interactive() {
  echo
  echo "Harness wählen:"
  local _std=1; _claude_an || _std=5
  ! _claude_an || echo "  1) claude              Claude Code   Standard  (nötig für Claude-Abo-Modelle und Team-Modus)  [Enter]"
  echo "  2) ${CLAU_NANO_NAME}                (Python), nur für owl-Modelle"
  echo "  3) opencode            opencode.ai   alternatives Harness"
  echo "  4) atomic              bastani-inc/atomic (MIT) – Workflows/Prüfstufen, nur owl-Modelle, wird von GitHub geholt"
  echo "  5) pi                  earendil-works/pi (MIT) – minimaler Coding-Agent, nur owl-Modelle, wird von GitHub geholt"
  printf "Auswahl [%s-5, Enter=%s]: " "$([[ $_std == 1 ]] && echo 1 || echo 2)" "$_std"
  read -r choice
  case "${choice:-$_std}" in
    1) _claude_noetig "Dieses Harness" || return; CLAU_BACKEND="claude" ;;
    2) CLAU_BACKEND="nano" ;;
    3)
      CLAU_BACKEND="opencode"
      if ! _have opencode; then
        echo "opencode ist noch nicht installiert."
        if ask_yes_no "Jetzt installieren?"; then
          _ensure_opencode || echo "Installation fehlgeschlagen — 'opencode' bleibt vorerst nicht nutzbar." >&2
        fi
      fi
      ;;
    4)
      CLAU_BACKEND="atomic"
      if ! _atomic_bin >/dev/null; then
        echo "atomic ist noch nicht installiert (Quelle: https://github.com/bastani-inc/atomic)."
        if ask_yes_no "Jetzt von GitHub holen?"; then
          _ensure_atomic || echo "Installation fehlgeschlagen — 'atomic' bleibt vorerst nicht nutzbar." >&2
        fi
      fi
      ;;
    5)
      CLAU_BACKEND="pi"
      if ! _pi_bin >/dev/null; then
        echo "pi ist noch nicht installiert (Quelle: https://github.com/earendil-works/pi)."
        if ask_yes_no "Jetzt von GitHub holen?"; then
          _ensure_pi || echo "Installation fehlgeschlagen — 'pi' bleibt vorerst nicht nutzbar." >&2
        fi
      fi
      ;;
    *) echo "Ungültige Auswahl."; return ;;
  esac
  save_config
  echo "Harness: $CLAU_BACKEND"
}

ensure_model() {
  if [[ -z "$(effective_model)" ]]; then
    choose_model_interactive
  fi
}

interaction_label() {
  case "${INTERACTION_LEVEL:-2}" in
    0) echo "0 – vollautomatisch (keine Nachfragen, alle Rechte)" ;;
    1) echo "1 – halbautomatisch (fragt nur bei Shellbefehlen)" ;;
    2) echo "2 – Standard (fragt bei Planung & Architektur)" ;;
    *) echo "${INTERACTION_LEVEL}" ;;
  esac
}

choose_interaction_interactive() {
  while true; do
    echo
    echo "Autonomie-Level wählen:"
    echo "  0) Vollautomatisch – keine Nachfragen, alle Rechte, läuft stundenlang durch  [Enter]"
    echo "  1) Halbautomatisch – fragt nur bei wesentlichen Dingen (Shellbefehle etc.)"
    echo "  2) Standard        – fragt bei Planung & architektonischen Änderungen"
    printf "Auswahl [0-2, Enter=0]: "
    read -r choice
    case "${choice:-0}" in
      0) CLAU_INTERACTION_LEVEL=0; INTERACTION_LEVEL=0; break ;;
      1) CLAU_INTERACTION_LEVEL=1; INTERACTION_LEVEL=1; break ;;
      2) CLAU_INTERACTION_LEVEL=2; INTERACTION_LEVEL=2; break ;;
      *) echo "Ungültige Auswahl. Bitte 0, 1 oder 2 eingeben." ;;
    esac
  done
  save_config
  echo "Autonomie-Level gesetzt auf: $(interaction_label)"
}

choose_effort_interactive() {
  echo
  echo "Effort-Level (--effort, gilt für Claude):"
  echo "  1) low    — schnell, weniger gründlich"
  echo "  2) medium — Standard"
  echo "  3) high   — gründlicher, mehr Schritte"
  echo "  4) max    — maximal"
  printf "Auswahl [1-4, Enter=2]: "
  read -r choice
  case "${choice:-2}" in
    1) CLAU_EFFORT="low" ;;
    2) CLAU_EFFORT="medium" ;;
    3) CLAU_EFFORT="high" ;;
    4) CLAU_EFFORT="max" ;;
    *) echo "Ungültige Auswahl."; return ;;
  esac
  EFFORT_LEVEL="$CLAU_EFFORT"
  save_config
  echo "Effort: $CLAU_EFFORT"
}

choose_auto_compact_settings() {
  while true; do
    local cw="$(effective_context_window "${CLAU_MODEL:-}")"
    local trigger="$(compute_auto_compact_window "${cw:-0}")"
    local enabled_label="AN"
    [[ "${CLAU_AUTO_COMPACT_ENABLED:-1}" == "0" ]] && enabled_label="AUS"

    echo
    echo "Auto-Compact-Einstellungen:"
    echo "  Modell-Context-Window : ${cw:-<unbekannt>}"
    [[ -n "$trigger" && "$trigger" -gt 0 ]] && echo "  Compact-Trigger         : $trigger Tokens"
    echo
    echo "  1) Auto-Compact        : $enabled_label"
    echo "  2) Festes Token-Limit  : ${CLAU_AUTO_COMPACT_WINDOW:-<prozent-basiert>}"
    echo "  3) Prozent             : ${CLAU_AUTO_COMPACT_PCT:-80}%"
    echo "  4) ${CLAU_NANO_NAME}: Verlauf per Modell zusammenfassen : $([[ "${CLAU_COMPACT_LLM:-1}" == "1" ]] && echo AN || echo "AUS (nur Auszüge, sofort)")"
    echo "  5) ${CLAU_NANO_NAME}: Modell fürs Komprimieren          : ${CLAU_COMPACT_MODEL:-<das normale Modell>}   (QuiteQue-ID, z. B. ein schnelleres)"
    echo "  6) Wer komprimiert?   : $(case "${CLAU_COMPACT_MODE:-harness}" in harness) echo "das Harness selbst (integriertes Auto-Compact)";; claw) echo "QuiteQue claw-compactor (Harness nur als Notbremse bei 95 %)";; *) echo "beide (claw-compactor + integriertes Auto-Compact)";; esac)"
    echo "  0) Zurück"
    printf "Auswahl [0-6]: "
    read -r choice
    case "${choice:-0}" in
      1)
        # Toggle auto-compact on/off
        if [[ "${CLAU_AUTO_COMPACT_ENABLED:-1}" == "1" ]]; then
          CLAU_AUTO_COMPACT_ENABLED="0"
        else
          CLAU_AUTO_COMPACT_ENABLED="1"
        fi
        save_config
        echo "Auto-Compact: $([[ "$CLAU_AUTO_COMPACT_ENABLED" == "1" ]] && echo "AN" || echo "AUS")"
        ;;
      2)
        printf "Festes Token-Limit (leer = prozent-basiert): "
        read -r val
        if [[ -z "$val" ]]; then
          CLAU_AUTO_COMPACT_WINDOW=""
        elif [[ "$val" =~ ^[0-9]+$ ]]; then
          CLAU_AUTO_COMPACT_WINDOW="$val"
        else
          echo "Ungültige Zahl."
          continue
        fi
        save_config
        echo "Token-Limit: ${CLAU_AUTO_COMPACT_WINDOW:-<prozent-basiert>}"
        ;;
      3)
        printf "Prozent des Context-Window [10-99, Default 80]: "
        read -r val
        if [[ -z "$val" || "$val" == "80" ]]; then
          CLAU_AUTO_COMPACT_PCT="80"
        elif [[ "$val" =~ ^[0-9]+$ && "$val" -ge 10 && "$val" -le 99 ]]; then
          CLAU_AUTO_COMPACT_PCT="$val"
        else
          echo "Ungültig. Muss zwischen 10 und 99 sein."
          continue
        fi
        save_config
        echo "Prozent: ${CLAU_AUTO_COMPACT_PCT}%"
        ;;
      4)
        if [[ "${CLAU_COMPACT_LLM:-1}" == "1" ]]; then CLAU_COMPACT_LLM="0"; else CLAU_COMPACT_LLM="1"; fi
        save_config
        echo "Zusammenfassung per Modell: $([[ "$CLAU_COMPACT_LLM" == "1" ]] && echo AN || echo AUS)"
        ;;
      5)
        printf "QuiteQue-Modell-ID fürs Komprimieren (leer = normales Modell; Liste: GET /v1/models): "
        read -r val
        if [[ -z "$val" || "$val" =~ ^[A-Za-z0-9._:-]+$ ]]; then
          CLAU_COMPACT_MODEL="$val"
          save_config
          echo "Komprimier-Modell: ${CLAU_COMPACT_MODEL:-<das normale Modell>}"
        else
          echo "Ungültige Eingabe."
        fi
        ;;
      6)
        echo "  1) Harness   das integrierte Auto-Compact des Harness (Standard)"
        echo "  2) claw      QuiteQue-claw-compactor kürzt jede Anfrage; Harness nur als Notbremse bei 95 %"
        echo "  3) beide     claw-compactor und integriertes Auto-Compact"
        printf "Auswahl [1-3, Enter=unverändert]: "
        read -r val
        case "$val" in 1) CLAU_COMPACT_MODE=harness ;; 2) CLAU_COMPACT_MODE=claw ;; 3) CLAU_COMPACT_MODE=beide ;; *) continue ;; esac
        save_config
        echo "Komprimierung: ${CLAU_COMPACT_MODE} (gilt für neu gestartete Sessions)"
        ;;
      0|"") break ;;
      *) echo "Ungültige Auswahl." ;;
    esac
  done
}

choose_timeout_settings() {
  while true; do
    local mdl="${CLAU_MODEL:-}"
    local owl_id=""
    if [[ "$mdl" == owl:* ]]; then
      owl_id="${mdl#owl:}"
    fi

    local preset_default="" preset_max=""
    if [[ -n "$owl_id" ]]; then
      preset_default="${TIMEOUT_PRESET_DEFAULT[$owl_id]:-}"
      preset_max="${TIMEOUT_PRESET_MAX[$owl_id]:-}"
    fi
    local preset_label="<kein Preset>"
    if [[ -n "$preset_default" ]]; then
      preset_label="$(( preset_default / 60000 )) Min / $(( preset_max / 60000 )) Min"
    fi

    echo
    echo "Timeout-Einstellungen:"
    echo "  Aktuelles Modell : $mdl"
    echo "  Timeout-Preset   : $preset_label"
    echo "  Default-Timeout  : $(( CLAU_TIMEOUT_DEFAULT / 60000 )) Min (${CLAU_TIMEOUT_DEFAULT} ms)"
    echo "  Max-Timeout      : $(( CLAU_TIMEOUT_MAX / 60000 )) Min (${CLAU_TIMEOUT_MAX} ms)"
    echo
    echo "  1) Default-Timeout  — $(( CLAU_TIMEOUT_DEFAULT / 60000 )) Min"
    echo "  2) Max-Timeout      — $(( CLAU_TIMEOUT_MAX / 60000 )) Min"
    echo "  3) Reset auf Preset — ${preset_label}"
    echo "  0) Zurück"
    printf "Auswahl [0-3]: "
    read -r choice
    case "${choice:-0}" in
      1)
        printf "Default-Timeout in Minuten [1-300]: "
        read -r val
        if [[ "$val" =~ ^[0-9]+$ && "$val" -ge 1 && "$val" -le 300 ]]; then
          CLAU_TIMEOUT_DEFAULT=$(( val * 60000 ))
          save_config
          echo "Default-Timeout: $(( CLAU_TIMEOUT_DEFAULT / 60000 )) Min"
        else
          echo "Ungültig. Muss zwischen 1 und 300 sein."
        fi
        ;;
      2)
        printf "Max-Timeout in Minuten [1-600]: "
        read -r val
        if [[ "$val" =~ ^[0-9]+$ && "$val" -ge 1 && "$val" -le 600 ]]; then
          CLAU_TIMEOUT_MAX=$(( val * 60000 ))
          save_config
          echo "Max-Timeout: $(( CLAU_TIMEOUT_MAX / 60000 )) Min"
        else
          echo "Ungültig. Muss zwischen 1 und 600 sein."
        fi
        ;;
      3)
        if [[ -n "$preset_default" ]]; then
          CLAU_TIMEOUT_DEFAULT="$preset_default"
          CLAU_TIMEOUT_MAX="$preset_max"
          save_config
          echo "Reset auf Preset: $(( CLAU_TIMEOUT_DEFAULT / 60000 )) Min / $(( CLAU_TIMEOUT_MAX / 60000 )) Min"
        else
          echo "Kein Preset für dieses Modell. Verwende Standard (30 Min / 120 Min)."
          CLAU_TIMEOUT_DEFAULT="1800000"
          CLAU_TIMEOUT_MAX="7200000"
          save_config
        fi
        ;;
      0|"") break ;;
      *) echo "Ungültige Auswahl." ;;
    esac
  done
}

choose_team_settings() {
  while true; do
    echo
    echo "Team-Modus: ein Teamleiter (Claude Code) verteilt Teilaufträge an Subagenten."
    echo "  1) Team-Modus             : $(team_on && echo AN || echo aus)"
    echo "  2) Set                    : $(team_set_label)"
    echo "       lokal  = owl:122 leitet, owl:129 führt aus (pi)"
    echo "       claude = Opus leitet, Sonnet führt aus (Claude-Code-Agenten, Claude-Abo)"
    echo "  3) Modelle dieses Sets    : Leitung $(team_lead_model), Ausführung $(team_exec_model)"
    echo "  4) Max. Agenten           : ${CLAU_TEAM_MAX_AGENTS:-5}   (gleichzeitig: $(_team_exec_slots))"
    if [[ "$(team_set)" == "lokal" ]]; then
      echo "  5) Slot-Status-URL        : ${CLAU_TEAM_STATUS_URL}"
      echo "  6) Subagenten             : ${CLAU_TEAM_SUBAGENTS:-pi}$([[ "${CLAU_TEAM_SUBAGENTS:-pi}" == "pi" ]] && ! _team_pi_bin >/dev/null && echo "  (pi nicht gefunden → Claude-Code-Agenten)")"
    fi
    echo "  0) Zurück"
    printf "Auswahl: "
    local c v; read -r c
    case "$c" in
      1) if team_on; then CLAU_TEAM=0; else CLAU_TEAM=1; fi ;;
      2) printf "Set [lokal/claude] (aktuell %s): " "$(team_set)"; read -r v
         case "$v" in lokal|claude) CLAU_TEAM_SET="$v" ;; "") ;; *) echo "Unbekanntes Set." ;; esac ;;
      3) printf "Teamleiter-Modell [%s]: " "$(team_lead_model)"; read -r v
         if [[ -n "$v" ]]; then
           case "$(team_set)" in claude) CLAU_TEAM_CLAUDE_LEAD="$v" ;; *) CLAU_TEAM_LEAD_MODEL="${v#owl:}" ;; esac
         fi
         printf "Ausführer-Modell [%s]: " "$(team_exec_model)"; read -r v
         if [[ -n "$v" ]]; then
           case "$(team_set)" in claude) CLAU_TEAM_CLAUDE_EXEC="$v" ;; *) CLAU_TEAM_EXEC_MODEL="${v#owl:}" ;; esac
         fi
         if [[ "$(team_set)" == "lokal" && "$(team_exec_model)" == "121" ]]; then
           printf "Slots für 121 [%s]: " "${CLAU_TEAM_SLOTS_121:-2}"; read -r v
           [[ "$v" =~ ^[0-9]+$ ]] && CLAU_TEAM_SLOTS_121="$v"
         fi ;;
      4) printf "Max. Agenten [%s]: " "${CLAU_TEAM_MAX_AGENTS:-5}"; read -r v; [[ "$v" =~ ^[0-9]+$ ]] && CLAU_TEAM_MAX_AGENTS="$v" ;;
      5) [[ "$(team_set)" == "lokal" ]] && { printf "Slot-Status-URL [%s]: " "$CLAU_TEAM_STATUS_URL"; read -r v; [[ -n "$v" ]] && CLAU_TEAM_STATUS_URL="$v"; } ;;
      6) if [[ "$(team_set)" == "lokal" ]]; then
           if [[ "${CLAU_TEAM_SUBAGENTS:-pi}" == "pi" ]]; then CLAU_TEAM_SUBAGENTS=claude; else CLAU_TEAM_SUBAGENTS=pi; fi
         fi ;;
      0|"") return 0 ;;
      *) echo "Ungültige Auswahl." ; continue ;;
    esac
    save_config
  done
}

choose_bot_settings() {
  while true; do
    echo
    echo "Bot-Einstellungen:"
    echo "  1) Autonomie-Level  — ${INTERACTION_LEVEL:-2}: $(interaction_label)"
    echo "  2) sudo NOPASSWD    — $(sudo_is_enabled && echo "AN  [$SUDO_FILE]" || echo "AUS")"
    echo "  3) Effort           — ${CLAU_EFFORT:-medium}  (nur Claude)"
    echo "  4) Auto-Compact     — $(auto_compact_status)"
    echo "  5) Timeout          — $(( CLAU_TIMEOUT_DEFAULT / 60000 )) Min / $(( CLAU_TIMEOUT_MAX / 60000 )) Min"
    echo "  6) Durcharbeiten    — $([[ "${CLAU_DURCHARBEITEN:-1}" == "1" ]] && echo "AN  (Stream-Wächter 30 Min, API-Timeout 60 Min, 10 Wiederholungen; nur Claude Code)" || echo "AUS (Claude-Code-Standardwerte)")"
    echo "  7) owl-Sessions als root ohne Prüfung — $([[ "${CLAU_OWL_BYPASS:-1}" == "1" ]] && echo "AN  (bei Autonomie 0: das Modell darf alles, keine Prüfung im Auto-Modus)" || echo "AUS (Auto-Modus prüft jede Aktion, über das lokale Modell: langsam, blockiert bei Fehlern)")"
    echo "  8) sudo-Passwort pro Session — $([[ "${CLAU_SUDO:-0}" == "1" ]] && echo "AN  (Passwort wird beim Start einer Qode-/Claude-Session einmal abgefragt, gilt bis zum Ende der Session)" || echo "AUS")"
    echo "  9) sudo-Obergrenze    — ${CLAU_SUDO_MIN:-30} Min (Refresher beendet sich selbst + sudo -k)"
    echo "  0) Zurück"
    printf "Auswahl [0-9]: "
    read -r choice
    case "${choice:-0}" in
      1) choose_interaction_interactive ;;
      2) toggle_sudo ;;
      3) choose_effort_interactive ;;
      4) choose_auto_compact_settings ;;
      5) choose_timeout_settings ;;
      6) if [[ "${CLAU_DURCHARBEITEN:-1}" == "1" ]]; then CLAU_DURCHARBEITEN=0; else CLAU_DURCHARBEITEN=1; fi; save_config ;;
      7) if [[ "${CLAU_OWL_BYPASS:-1}" == "1" ]]; then CLAU_OWL_BYPASS=0; else CLAU_OWL_BYPASS=1; fi; save_config ;;
      8) if [[ "${CLAU_SUDO:-0}" == "1" ]]; then CLAU_SUDO=0; else CLAU_SUDO=1; fi; save_config ;;
      9) read -r -p "Obergrenze in Minuten [${CLAU_SUDO_MIN:-30}]: " _min; [[ "${_min:-}" =~ ^[0-9]+$ ]] && (( _min > 0 )) && CLAU_SUDO_MIN="$_min" && save_config; [[ "${_min:-}" =~ ^[0-9]+$ ]] && (( _min > 0 )) || echo "Ungültig (positive ganze Zahl)." ;;
      0|"") break ;;
      *) echo "Ungültige Auswahl." ;;
    esac
  done
}

# Ja/Nein mit Vorgabe (Enter = Vorgabe j|n); fragt immer, auch bei Autonomie 0 (es geht um Einstellungen, nicht um Freigaben).
_frage_jn() {
  local prompt="$1" def="${2:-n}" a hint="[j/N]"
  [[ "$def" == "j" ]] && hint="[J/n]"
  read -r -p "$prompt $hint: " a || return 1
  case "${a,,}" in j|ja|y|yes) return 0 ;; n|nein|no) return 1 ;; *) [[ "$def" == "j" ]] ;; esac
}

# Kurzer Assistent bei "Neue Session": tmux und Gitea, nur Fragen, die noch offen sind.
_new_session_wizard() {
  [[ -t 0 ]] || return 0
  if [[ "${CLAU_TMUX:-0}" != "1" && "${CLAU_TMUX_ONCE:-0}" != "1" && -z "${TMUX:-}" ]] && command -v tmux >/dev/null 2>&1; then
    _frage_jn "In tmux starten (Session überlebt Terminal-Abstürze)?" n && CLAU_TMUX_ONCE=1
  fi
  [[ -f "$GITEA_MGR_SCRIPT" ]] || return 0
  if _gitea_enabled; then
    local def=n; [[ "${CLAU_GITEA_PROJECT:-1}" == "1" ]] && def=j
    if _frage_jn "Gitea (Repo + Tickets) in diesem Projekt nutzen?" "$def"; then CLAU_GITEA_PROJECT=1; else CLAU_GITEA_PROJECT=0; fi
  elif _frage_jn "Gitea (lokaler Git-Server mit Repo + Tickets, ~120 MB Download) einrichten und nutzen?" n; then
    local ver; ver="$(python3 "$GITEA_MGR_SCRIPT" status | python3 -c 'import json,sys; print(json.load(sys.stdin).get("installiert") or "-")')"
    if [[ "$ver" == "-" ]]; then
      python3 "$GITEA_MGR_SCRIPT" install || { echo "Installation fehlgeschlagen — Gitea bleibt aus."; return 0; }
    fi
    python3 "$GITEA_MGR_SCRIPT" set enabled 1 && CLAU_GITEA_PROJECT=1 && echo "Gitea ist an (für alle Projekte; pro Projekt abschaltbar)."
  fi
}

# Neue Session mit Pflicht-Namen. clau gibt die Session-ID vor (--session-id),
# damit Name (--name, /rename-Titel) und Modell zur Session gemerkt werden.
NEW_SESSION_ARGS=()
run_new_session_named() {
  local sname=""
  while [[ -z "$sname" ]]; do
    _name_lesen "Name der neuen Session: " || return 1
    sname="$NAME_EINGABE"
    [[ -z "$sname" ]] && echo "  Bitte einen Namen eingeben (zum Wiederfinden in der Session-Liste)."
  done
  _new_session_wizard
  local sid; sid="$(cat /proc/sys/kernel/random/uuid 2>/dev/null || python3 -c 'import uuid;print(uuid.uuid4())')"
  CLAU_SESSION_NAME="$sname"
  save_config
  if ! _ext_engine; then
    NEW_SESSION_ARGS=(--session-id "$sid" --name "$sname")
    _set_session_title "$(_claude_projects_dir)/$(_project_hash_for)" "$sid" "$sname" 2>/dev/null || {
      mkdir -p "$(_claude_projects_dir)/$(_project_hash_for)"
      _set_session_title "$(_claude_projects_dir)/$(_project_hash_for)" "$sid" "$sname"; }
    _session_meta_set "$sid" "$(_current_model_spec)"
    if [[ "${CLAU_TMUX:-0}" == "1" || "${CLAU_TMUX_ONCE:-0}" == "1" ]]; then
      _session_tmux_set "$sid" 1
      _tmux_wrap new "$sid" "$sname" || true
    fi
  fi
  run_new_session
}

_have() { command -v "$1" >/dev/null 2>&1; }

# Wie _have, sucht aber auch in den Ordnern der nativen Installer (~/.local/bin, ~/.opencode/bin):
# in nicht-interaktiven Shells (ssh, curl | bash) fehlen sie oft im PATH → sonst Neuinstallation.
_have_installiert() {
  _have "$1" && { command -v "$1"; return 0; }
  local d
  for d in "$HOME/.local/bin" "$HOME/.opencode/bin"; do
    [[ -x "$d/$1" ]] && { echo "$d/$1"; return 0; }
  done
  return 1
}

# Installiert claude-code falls nicht vorhanden (native Installer, npm-Fallback)
_ensure_claude_code() {
  local _vorh
  if _vorh="$(_have_installiert claude)"; then
    echo "  claude-code: bereits vorhanden ($_vorh)"
    return 0
  fi
  if _cpu_alt; then _cpu_alt_hinweis claude-code; return 1; fi
  if [[ "${CLAU_OFFLINE:-0}" == "1" ]]; then
    echo "  WARN: claude-code fehlt, CLAU_OFFLINE=1 → keine Installation aus dem Netz." >&2
    return 1
  fi
  if _is_windows; then
    echo "  claude-code fehlt. In PowerShell installieren:  irm https://claude.ai/install.ps1 | iex" >&2; return 1
  fi
  echo "  claude-code: nicht gefunden — installiere ..."
  if _have curl; then
    if curl -fsSL https://claude.ai/install.sh | bash; then return 0; fi
  fi
  if _have npm; then
    if npm install -g @anthropic-ai/claude-code; then return 0; fi
  fi
  echo "  WARN: claude-code konnte nicht installiert werden (curl/npm fehlen oder Fehler)." >&2
  return 1
}

# Installiert opencode falls nicht vorhanden (native Installer, npm-Fallback)
_ensure_tmux() {
  _have tmux && return 0
  if _is_windows; then echo "tmux gibt es unter Windows nicht — diese Funktion fehlt dort." >&2; return 1; fi
  echo "tmux fehlt (für --mirror/Bot im Hintergrund) — installiere ..."
  if _have apt-get; then sudo apt-get install -y tmux >/dev/null 2>&1 || return 1
  elif _have dnf; then sudo dnf install -y tmux >/dev/null 2>&1 || return 1
  elif _have pacman; then sudo pacman -S --noconfirm tmux >/dev/null 2>&1 || return 1
  else echo "  → bitte tmux manuell installieren" >&2; return 1; fi
  _have tmux && echo "tmux installiert."
}

# python3 + requests (für owl_proxy.py / local_chat.py)
_ensure_python_requests() {
  if _have python3 && python3 -c 'import requests' 2>/dev/null; then
    echo "  python3-requests: bereits vorhanden"
    return 0
  fi
  if _is_windows; then
    echo "  python3-requests: fehlt (nötig für owl-Modelle). Installieren:  python3 -m pip install --user requests" >&2; return 1
  fi
  echo "  python3-requests: fehlt — installiere ..."
  if _have apt-get; then sudo apt-get install -y python3 python3-requests >/dev/null 2>&1 || return 1
  elif _have dnf; then sudo dnf install -y python3 python3-requests >/dev/null 2>&1 || return 1
  elif _have pacman; then sudo pacman -S --noconfirm python python-requests >/dev/null 2>&1 || return 1
  else echo "  → bitte python3 + requests manuell installieren" >&2; return 1; fi
  python3 -c 'import requests' 2>/dev/null && echo "  python3-requests installiert."
}

_ensure_opencode() {
  local _vorh
  if _vorh="$(_have_installiert opencode)"; then
    echo "  opencode: bereits vorhanden ($_vorh)"
    return 0
  fi
  if _cpu_alt; then _cpu_alt_hinweis opencode; return 1; fi
  if [[ "${CLAU_OFFLINE:-0}" == "1" ]]; then
    echo "  opencode: fehlt, CLAU_OFFLINE=1 → übersprungen (nur für --backend opencode nötig)."
    return 1
  fi
  if _is_windows; then echo "  opencode: unter Windows nicht automatisch installiert (https://opencode.ai)." >&2; return 1; fi
  echo "  opencode: nicht gefunden — installiere ..."
  if _have curl; then
    if curl -fsSL https://opencode.ai/install | bash; then return 0; fi
  fi
  if _have npm; then
    if npm install -g opencode-ai; then return 0; fi
  fi
  echo "  WARN: opencode konnte nicht installiert werden (curl/npm fehlen oder Fehler)." >&2
  return 1
}

# ── opencode-Backend ─────────────────────────────────────────────────────────
# opencode spricht OpenAI-kompatibles Chat-Format nativ (eigenes
# @ai-sdk/openai-compatible Provider-Config) -- für owl/QuiteQue-Modelle
# braucht es KEINEN owl_proxy.py-Umweg, im Gegensatz zu Claude Code (das nur
# die Anthropic Messages API spricht).

# Modell-String, den opencode selbst versteht: "owl/<id>" für lokale/owl-
# Modelle (via selbst geschriebenem Custom-Provider), "anthropic/<id>" für
# echte Claude-Modelle (opencodes eingebauter Anthropic-Provider, Auth läuft
# über Davids eigenes `opencode auth login`, nicht über uns).
_opencode_model_arg() {
  local mdl="$1"
  if [[ "$(effective_backend)" == "atomic" ]]; then _atomic_model_arg "$mdl"; return; fi
  if [[ "$(effective_backend)" == "pi" ]]; then _pi_model_arg "$mdl"; return; fi
  if is_owl_model "$mdl"; then
    echo "owl/$(owl_model_id "$mdl")"
  else
    echo "anthropic/$(CLAU_CC_1M=0 claude_cli_model "$mdl")"
  fi
}

# Schreibt/aktualisiert opencode.json im aktuellen Projektverzeichnis: setzt
# das Default-Modell, und bei owl-Modellen zusätzlich den Custom-Provider-
# Block der direkt auf QuiteQue/PropellerA zeigt. Bestehende opencode.json
# wird gemergt, nicht überschrieben (andere Keys bleiben erhalten).
_opencode_sync_config() {
  local mdl="$1"
  if [[ "$(effective_backend)" == "atomic" ]]; then _atomic_sync_config "$mdl"; return; fi
  if [[ "$(effective_backend)" == "pi" ]]; then _pi_sync_config "$mdl"; return; fi
  local model_arg; model_arg="$(_opencode_model_arg "$mdl")"
  if is_owl_model "$mdl"; then
    # QuiteQue verlangt X-Request-Context/X-Agent-Tool/X-Project inzwischen
    # als Pflicht-Header (GPU-Last-Zuordnung) -- opencode spricht QuiteQue
    # HIER direkt an (kein owl_proxy.py dazwischen), die Header müssen also
    # in genau diesem Provider-Block stehen, nicht nur beim Claude-Code-Pfad.
    _owl_activity_env "agent"
    python3 - "$model_arg" "${OWL_BASE_URL}/v1" "$(owl_model_id "$mdl")" "$QQ_USER" \
      "$OWL_HDR_AGENT_TOOL" "$OWL_HDR_REQUEST_CONTEXT" "$OWL_HDR_PROJECT" "$OWL_HDR_USER" <<'PY'
import json
import sys

path = "opencode.json"
try:
    with open(path) as f:
        cfg = json.load(f)
except Exception:
    cfg = {}
model_arg, base_url, owl_id, qq_user, agent_tool, request_context, project, hdr_user = sys.argv[1:9]
cfg.setdefault("$schema", "https://opencode.ai/config.json")
cfg["model"] = model_arg
cfg.setdefault("provider", {})["owl"] = {
    "npm": "@ai-sdk/openai-compatible",
    "name": "QuiteQue/PropellerA (owl)",
    "options": {
        "baseURL": base_url,
        "headers": {
            "X-OwlTrail-User": qq_user,
            "X-Agent-Tool": agent_tool,
            "X-Request-Context": request_context,
            "X-Project": project,
            "X-User": hdr_user,
        },
    },
    "models": {owl_id: {"name": f"owl:{owl_id}"}},
}
with open(path, "w") as f:
    json.dump(cfg, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
  else
    python3 - "$model_arg" <<'PY'
import json
import sys

path = "opencode.json"
try:
    with open(path) as f:
        cfg = json.load(f)
except Exception:
    cfg = {}
cfg.setdefault("$schema", "https://opencode.ai/config.json")
cfg["model"] = sys.argv[1]
with open(path, "w") as f:
    json.dump(cfg, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
  fi
}

# Stellt sicher dass opencode installiert ist (fragt ggf. nach Installation).
_ensure_opencode_runtime() {
  if [[ "$(effective_backend)" == "atomic" ]]; then _ensure_atomic_runtime; return; fi
  if [[ "$(effective_backend)" == "pi" ]]; then _ensure_pi_runtime; return; fi
  _have opencode && return 0
  echo "opencode ist nicht installiert." >&2
  if ask_yes_no "Jetzt installieren?"; then
    _ensure_opencode && return 0
  fi
  echo "Kann ohne opencode nicht fortfahren." >&2
  return 1
}

# Interaktive opencode-Session (Analogie zu run_new_session/run_saved_session
# für Claude Code). Resume läuft über opencodes eigenen /sessions-Picker in
# der TUI -- ein von außen scriptbares "--resume <id>" ist für den
# interaktiven Fall nicht belegt.
run_opencode_session() {
  local mdl; mdl="$(effective_model)"
  if [[ -z "$mdl" ]]; then
    ensure_model
    mdl="$(effective_model)"
  fi
  _ensure_opencode_runtime || exit 1
  _opencode_sync_config "$mdl"
  local model_arg; model_arg="$(_opencode_model_arg "$mdl")"
  # Übernommener Verlauf einer Claude-Code-Session (siehe run_resume_id)
  local _port_prompt=()
  if [[ -n "${CLAU_PORT_PROMPT_FILE:-}" && -f "$CLAU_PORT_PROMPT_FILE" ]]; then
    _port_prompt=("$(cat "$CLAU_PORT_PROMPT_FILE")")
  fi
  if [[ "$(effective_backend)" == "atomic" ]]; then
    echo "Starte atomic (Modell: $mdl) ..."
    cleanup_tool_blocking; unset_token_saver_env
    _atomic_env
    exec "$(_atomic_bin)" --model "$model_arg" "${_port_prompt[@]}"
  fi
  if [[ "$(effective_backend)" == "pi" ]]; then
    echo "Starte pi (Modell: $mdl) ..."
    cleanup_tool_blocking; unset_token_saver_env
    _pi_env
    exec "$(_pi_bin)" --model "$model_arg" "${_port_prompt[@]}"
  fi
  echo "Starte opencode (Modell: $mdl, Autonomie: $(interaction_label)) ..."
  cleanup_tool_blocking
  unset_token_saver_env
  # KEIN --auto hier: die installierte opencode-Version kennt dieses Flag bei
  # der nackten TUI-Invocation nicht (bestätigt am 15.09.2026 -- fiel auf
  # Usage/Help zurück statt zu starten). Level-0-Vollautomatik müsste über
  # den "permission"-Block in opencode.json laufen, nicht über einen
  # CLI-Flag -- noch nicht verifiziert, daher vorerst weggelassen.
  if [[ "${#_port_prompt[@]}" -gt 0 ]]; then exec opencode --model "$model_arg" --prompt "${_port_prompt[0]}"; fi
  exec opencode --model "$model_arg"
}

# Headless-Kommando für opencode (Analogie zu build_headless_cmd). Füllt
# OPENCODE_CMD als Array.
build_opencode_headless_cmd() {
  local mdl; mdl="$(effective_model)"
  _opencode_sync_config "$mdl"
  local model_arg; model_arg="$(_opencode_model_arg "$mdl")"
  OPENCODE_CMD=(opencode run --model "$model_arg")
  if [[ -z "${PROMPT_TEXT:-}" ]]; then
    echo "--headless erfordert einen Prompt mit -p/--prompt." >&2
    exit 1
  fi
  if [[ "$(effective_backend)" == "atomic" ]]; then
    _atomic_env
    OPENCODE_CMD=("$(_atomic_bin)" --model "$model_arg" --print "$PROMPT_TEXT")
    return
  fi
  if [[ "$(effective_backend)" == "pi" ]]; then
    _pi_env
    OPENCODE_CMD=("$(_pi_bin)" --model "$model_arg" --print "$PROMPT_TEXT")
    return
  fi
  OPENCODE_CMD+=("$PROMPT_TEXT")
}

# ── Backend "atomic": https://github.com/bastani-inc/atomic (MIT), optionale Engine ───────
# Eigene Agent-Laufzeit (TypeScript). Kein Fork, nichts vendored: die Quelle (Release-Archiv) wird bei Bedarf von
# GitHub geholt (clau --install mit CLAU_ATOMIC_INSTALL=1, oder beim ersten Start der Engine). atomic spricht
# OpenAI-Format direkt und liest unsere Modelle aus einer eigenen models.json (atomic_setup.py): Direkt-Modelle
# (owl:d…) und QuiteQue (owl:ID). Eigener Konfig-/Sitzungsordner, die eigene ~/.atomic bleibt unberührt.
CLAU_ATOMIC_HOME="${CLAU_ATOMIC_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/clau/atomic}"
ATOMIC_SETUP_SCRIPT="$CLAU_DIR/atomic_setup.py"

_atomic_bin() {
  local p
  for p in "$CLAU_ATOMIC_HOME/bin/atomic" "$(command -v atomic 2>/dev/null)"; do
    [[ -n "$p" && -x "$p" ]] && { echo "$p"; return 0; }
  done
  return 1
}

_ensure_atomic() {
  if _atomic_bin >/dev/null; then
    echo "  atomic: bereits vorhanden ($(_atomic_bin))"
    return 0
  fi
  if _cpu_alt; then _cpu_alt_hinweis atomic; return 1; fi
  if [[ "${CLAU_OFFLINE:-0}" == "1" ]]; then
    echo "  atomic: fehlt, CLAU_OFFLINE=1 → übersprungen (nur für --backend atomic nötig)."
    return 1
  fi
  _have curl || { echo "  WARN: atomic braucht curl zum Herunterladen." >&2; return 1; }
  # Das Release-Archiv ist ~105 MB (entpackt mehr): nicht auf eine fast volle Platte
  mkdir -p "$CLAU_ATOMIC_HOME" 2>/dev/null
  local free_mb; free_mb="$(df -Pm "$CLAU_ATOMIC_HOME" 2>/dev/null | awk 'NR==2{print $4}')"
  if [[ -n "$free_mb" && "$free_mb" -lt 1500 ]]; then
    echo "  WARN: nur ${free_mb} MB frei unter $CLAU_ATOMIC_HOME (nötig ~1500 MB)." >&2
    echo "        Anderen Ort wählen: CLAU_ATOMIC_HOME=/pfad/mit/platz" >&2
    return 1
  fi
  echo "  atomic: nicht gefunden — hole Release von GitHub (bastani-inc/atomic, MIT; Installer prüft SHA256SUMS) ..."
  local inst; inst="$(mktemp)"
  if ! curl -fsSL https://raw.githubusercontent.com/bastani-inc/atomic/main/install.sh -o "$inst"; then
    rm -f "$inst"; echo "  WARN: Installer nicht ladbar (Netz?)." >&2; return 1
  fi
  local rc=0
  env ATOMIC_INSTALL_DIR="$CLAU_ATOMIC_HOME/install" ATOMIC_BIN_DIR="$CLAU_ATOMIC_HOME/bin" NO_COLOR=1 \
      ${CLAU_ATOMIC_VERSION:+ATOMIC_VERSION="$CLAU_ATOMIC_VERSION"} sh "$inst" || rc=$?
  rm -f "$inst"
  [[ $rc -eq 0 ]] && _atomic_bin >/dev/null
}

_ensure_atomic_runtime() {
  _atomic_bin >/dev/null && return 0
  echo "atomic ist nicht installiert (Quelle: https://github.com/bastani-inc/atomic, MIT)." >&2
  if ask_yes_no "Jetzt von GitHub holen und installieren?"; then
    _ensure_atomic && return 0
  fi
  echo "Kann ohne atomic nicht fortfahren." >&2
  return 1
}

# atomic kennt nur OpenAI-kompatible Endpunkte: owl:d… (direkt) und owl:ID (QuiteQue), keine Claude-Abo-Modelle.
_atomic_model_arg() {
  local mdl="$1"
  if ! is_owl_model "$mdl"; then
    echo "atomic unterstützt nur owl-Modelle (owl:d… direkt oder owl:ID über QuiteQue), nicht '$mdl'." >&2
    exit 1
  fi
  CLAU_ATOMIC_AGENT_DIR="$CLAU_ATOMIC_HOME/agent" python3 "$ATOMIC_SETUP_SCRIPT" model-arg "$mdl"
}

_atomic_sync_config() {
  _owl_activity_env "agent"
  OWL_HDR_AGENT_TOOL="ccclau-atomic" OWL_HDR_REQUEST_CONTEXT="$OWL_HDR_REQUEST_CONTEXT" \
    OWL_HDR_PROJECT="$OWL_HDR_PROJECT" OWL_HDR_USER="$OWL_HDR_USER" \
    CLAU_ATOMIC_AGENT_DIR="$CLAU_ATOMIC_HOME/agent" CLAU_QQ_USER="$QQ_USER" python3 "$ATOMIC_SETUP_SCRIPT" sync >/dev/null
}

_atomic_env() {
  export ATOMIC_CODING_AGENT_DIR="$CLAU_ATOMIC_HOME/agent" ATOMIC_TELEMETRY=0 ATOMIC_SKIP_VERSION_CHECK=1
  [[ "${CLAU_OFFLINE:-0}" == "1" ]] && export ATOMIC_OFFLINE=1
  return 0
}

# ── Backend "pi": https://github.com/earendil-works/pi (MIT), optionale Engine ───────────
# Minimalistischer Terminal-Coding-Agent. Nichts vendored: das Linux-Release (pi-linux-x64/arm64.tar.gz, ~60 MB,
# eigenständiges Binary, SHA256-geprüft) kommt bei Bedarf von GitHub (clau --install mit CLAU_PI_INSTALL=1 oder beim
# ersten Start der Engine). pi spricht OpenAI-Format direkt und liest eine eigene models.json (pi_setup.py):
# Direkt-Modelle (owl:d…) und QuiteQue (owl:ID). Eigener Konfig-Ordner, deine ~/.pi bleibt unberührt.
CLAU_PI_HOME="${CLAU_PI_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/clau/pi}"
PI_SETUP_SCRIPT="$CLAU_DIR/pi_setup.py"

_pi_bin() {
  local p
  for p in "$CLAU_PI_HOME/install/pi/pi" "$(command -v pi 2>/dev/null)"; do
    [[ -n "$p" && -x "$p" ]] && { echo "$p"; return 0; }
  done
  return 1
}

_ensure_pi() {
  if _pi_bin >/dev/null; then
    echo "  pi: bereits vorhanden ($(_pi_bin))"
    return 0
  fi
  if _cpu_alt; then _cpu_alt_hinweis pi; return 1; fi
  if [[ "${CLAU_OFFLINE:-0}" == "1" ]]; then
    echo "  pi: fehlt, CLAU_OFFLINE=1 → übersprungen (nur für --backend pi nötig)."
    return 1
  fi
  _have curl || { echo "  WARN: pi braucht curl zum Herunterladen." >&2; return 1; }
  local arch; case "$(uname -m)" in
    x86_64|amd64) arch=x64 ;; aarch64|arm64) arch=arm64 ;;
    *) echo "  WARN: pi-Release gibt es nur für x86_64/arm64 (hier: $(uname -m))." >&2; return 1 ;;
  esac
  mkdir -p "$CLAU_PI_HOME/install" 2>/dev/null || { echo "  WARN: $CLAU_PI_HOME nicht anlegbar." >&2; return 1; }
  local free_mb; free_mb="$(df -Pm "$CLAU_PI_HOME" 2>/dev/null | awk 'NR==2{print $4}')"
  if [[ -n "$free_mb" && "$free_mb" -lt 600 ]]; then
    echo "  WARN: nur ${free_mb} MB frei unter $CLAU_PI_HOME (nötig ~600 MB). Anderer Ort: CLAU_PI_HOME=/pfad" >&2
    return 1
  fi
  local base="https://github.com/earendil-works/pi/releases/latest/download"
  [[ -n "${CLAU_PI_VERSION:-}" ]] && base="https://github.com/earendil-works/pi/releases/download/${CLAU_PI_VERSION}"
  echo "  pi: nicht gefunden — hole Release von GitHub (earendil-works/pi, MIT; SHA256 wird geprüft) ..."
  local tmp; tmp="$(mktemp -d)"
  local f="pi-linux-${arch}.tar.gz"
  if ! curl -fsSL "$base/$f" -o "$tmp/$f" || ! curl -fsSL "$base/SHA256SUMS" -o "$tmp/SUMS"; then
    rm -rf "$tmp"; echo "  WARN: Download fehlgeschlagen (Netz?)." >&2; return 1
  fi
  local want have
  want="$(awk -v f="$f" '$2==f{print $1}' "$tmp/SUMS")"
  have="$(sha256sum "$tmp/$f" | awk '{print $1}')"
  if [[ -z "$want" || "$want" != "$have" ]]; then
    rm -rf "$tmp"; echo "  WARN: SHA256 stimmt nicht — Installation abgebrochen." >&2; return 1
  fi
  rm -rf "$CLAU_PI_HOME/install/pi"
  tar xzf "$tmp/$f" -C "$CLAU_PI_HOME/install" || { rm -rf "$tmp"; echo "  WARN: Entpacken fehlgeschlagen." >&2; return 1; }
  rm -rf "$tmp"
  _pi_bin >/dev/null
}

# pi bei Bedarf holen: wenn der Spawn-MCP an ist und ein Preset den Harness pi nutzt, pi aber fehlt.
# Mit Terminal: nachfragen, dann installieren (GitHub-Release, SHA256 geprüft). Ohne Terminal: nur ein Hinweis.
_pi_bei_bedarf() {
  [[ "${CLAU_SPAWN_MCP:-0}" == "1" ]] || return 0
  _pi_bin >/dev/null 2>&1 && return 0
  [[ "${CLAU_OFFLINE:-0}" == "1" ]] && return 0
  python3 "$CLAU_DIR/rollen.py" presets-json 2>/dev/null | grep -q '"harness": "pi"' || return 0
  if [[ -t 0 && -t 1 ]]; then
    echo "Ein Subagenten-Preset nutzt pi, pi ist aber nicht installiert (Quelle: https://github.com/earendil-works/pi, MIT)." >&2
    if ask_yes_no "pi jetzt von GitHub holen und installieren?"; then _ensure_pi || echo "Installation fehlgeschlagen — später: clau --pi-install" >&2; fi
  else
    echo "Hinweis: pi fehlt für die pi-Presets der Subagenten — installieren mit: clau --pi-install" >&2
  fi
  return 0
}

_ensure_pi_runtime() {
  _pi_bin >/dev/null && return 0
  echo "pi ist nicht installiert (Quelle: https://github.com/earendil-works/pi, MIT)." >&2
  if ask_yes_no "Jetzt von GitHub holen und installieren?"; then
    _ensure_pi && return 0
  fi
  echo "Kann ohne pi nicht fortfahren." >&2
  return 1
}

# pi kennt hier nur OpenAI-kompatible Endpunkte: owl:d… (direkt) und owl:ID (QuiteQue), keine Claude-Abo-Modelle.
_pi_model_arg() {
  local mdl="$1"
  if ! is_owl_model "$mdl"; then
    echo "pi unterstützt nur owl-Modelle (owl:d… direkt oder owl:ID über QuiteQue), nicht '$mdl'." >&2
    exit 1
  fi
  CLAU_PI_AGENT_DIR="$CLAU_PI_HOME/agent" python3 "$PI_SETUP_SCRIPT" model-arg "$mdl"
}

_pi_sync_config() {
  _owl_activity_env "agent"
  # _owl_activity_env setzt die Header-Variablen nur, exportiert sie nicht -- QuiteQue lehnt ohne sie mit 400 ab
  OWL_HDR_AGENT_TOOL="ccclau-pi" OWL_HDR_REQUEST_CONTEXT="$OWL_HDR_REQUEST_CONTEXT" \
    OWL_HDR_PROJECT="$OWL_HDR_PROJECT" OWL_HDR_USER="$OWL_HDR_USER" \
    CLAU_PI_AGENT_DIR="$CLAU_PI_HOME/agent" CLAU_QQ_USER="$QQ_USER" python3 "$PI_SETUP_SCRIPT" sync >/dev/null
}

_pi_env() {
  export PI_CODING_AGENT_DIR="$CLAU_PI_HOME/agent" PI_TELEMETRY=0 PI_SKIP_VERSION_CHECK=1
  [[ "${CLAU_OFFLINE:-0}" == "1" ]] && export PI_OFFLINE=1
  return 0
}

install_self() {
  local script_path target_path
  script_path="$(readlink -f "$0")"
  target_path="${INSTALL_DIR}/${INSTALL_NAME}"

  mkdir -p "$INSTALL_DIR"
  chmod +x "$script_path"
  if _is_windows; then
    _install_windows_launcher "$script_path" "$target_path"
    echo "Installiert: $target_path (Git Bash) und $target_path.cmd (cmd/PowerShell) -> $script_path"
    echo "Für cmd/PowerShell muss $(cygpath -w "$INSTALL_DIR") im Windows-PATH stehen."
  else
    ln -sfn "$script_path" "$target_path"
    echo "Installiert: $target_path -> $script_path"
  fi

  # Abhängigkeiten automatisch mitinstallieren (idempotent, überspringt Vorhandenes)
  echo
  echo "Prüfe/Installiere Abhängigkeiten ..."
  if _claude_an; then _ensure_claude_code || true; else _ensure_pi || true; fi
  _ensure_opencode || true
  [[ "${CLAU_ATOMIC_INSTALL:-0}" == "1" ]] && { _ensure_atomic || true; }
  if _claude_an && [[ "${CLAU_PI_INSTALL:-0}" == "1" ]]; then _ensure_pi || true; fi
  _ensure_tmux || true
  _ensure_python_requests || true
  # Bot und Dienste sollen auch ohne Anmeldung laufen (abschalten: CLAU_DAUERBETRIEB=0).
  _is_windows || python3 "$CLAU_DIR/dauerbetrieb.py" || true
  # Qode (Python) mitinstallieren, wo es der Standard-Harness ist (alte CPU) oder per CLAU_NANO_INSTALL=1;
  # sonst erst beim ersten Start. Fehlendes pip/venv wird dabei per apt nachinstalliert (mit Rückfrage).
  if _cpu_alt || [[ "${CLAU_NANO_INSTALL:-0}" == "1" ]]; then
    echo "  ${CLAU_NANO_NAME}: richte ein ..."
    if _ensure_nano; then echo "  ${CLAU_NANO_NAME}: bereit ($NANO_BIN)"; else echo "  WARN: ${CLAU_NANO_NAME} nicht eingerichtet (siehe Meldung oben); beim ersten Start erneuter Versuch." >&2; fi
  fi

  case ":$PATH:" in
    *":${INSTALL_DIR}:"*)
      echo "${INSTALL_DIR} ist bereits im PATH."
      ;;
    *)
      if _is_windows; then
        echo "WICHTIG: ${INSTALL_DIR} ist noch nicht im PATH."
      else
        # Sofort nutzbar machen: Link in einen Ordner, der schon im PATH steht (die aufrufende Shell
        # kann ein Installer nicht aendern). Erst beschreibbare PATH-Ordner, sonst /usr/local/bin per sudo.
        local d linked=""
        for d in ${PATH//:/ }; do
          [[ "$d" == "$INSTALL_DIR" || ! -d "$d" || ! -w "$d" || "$d" == /usr/games* ]] && continue
          [[ "$d" == "$HOME"/* || "$d" == /usr/local/bin ]] || continue
          ln -sfn "$script_path" "$d/${INSTALL_NAME}" 2>/dev/null && { linked="$d"; break; }
        done
        if [[ -z "$linked" && -d /usr/local/bin && ":$PATH:" == *":/usr/local/bin:"* ]]; then
          if [[ -w /usr/local/bin ]]; then
            ln -sfn "$script_path" "/usr/local/bin/${INSTALL_NAME}" && linked="/usr/local/bin"
          elif command -v sudo >/dev/null 2>&1 && { : </dev/tty; } 2>/dev/null; then
            echo "Damit 'clau' sofort in jedem Terminal geht, kann ein Link in /usr/local/bin angelegt werden (sudo)."
            read -r -p "Link anlegen? [J/n]: " _a </dev/tty || _a=n
            case "${_a,,}" in n|nein) ;; *) sudo ln -sfn "$script_path" "/usr/local/bin/${INSTALL_NAME}" && linked="/usr/local/bin" ;; esac
          fi
        fi
        [[ -n "$linked" ]] && echo "Link angelegt: $linked/${INSTALL_NAME} – 'clau' geht sofort."
        local rc added=""
        for rc in "$HOME/.bashrc" "$HOME/.profile"; do
          [[ -f "$rc" || "$rc" == "$HOME/.bashrc" ]] || continue
          grep -qs 'clau: PATH' "$rc" && continue
          printf '\n# clau: PATH\nexport PATH="%s:$PATH"\n' "$INSTALL_DIR" >> "$rc" && added="$added $rc"
        done
        echo
        echo "$INSTALL_DIR in den PATH eingetragen:${added:- (stand schon drin)}"
        echo "Jetzt einmal ausführen (oder neues Terminal öffnen):  export PATH=\"$INSTALL_DIR:\$PATH\""
      fi
      ;;
  esac

  echo
  echo "Fertig. 'clau' ist einsatzbereit."
  ! _claude_an || _have claude || echo "  Hinweis: 'claude' evtl. erst nach Shell-Neustart im PATH."
  _have opencode || echo "  Hinweis: 'opencode' evtl. erst nach Shell-Neustart im PATH."
  _atomic_bin >/dev/null || echo "  Optional: 'atomic' (https://github.com/bastani-inc/atomic, MIT) als Harness: CLAU_ATOMIC_INSTALL=1 clau --install, oder 'clau --backend atomic' (holt es dann von GitHub)."
}

uninstall_self() {
  local target_path
  target_path="${INSTALL_DIR}/${INSTALL_NAME}"

  if [[ -L "$target_path" || -e "$target_path" ]]; then
    rm -f "$target_path"
    echo "Entfernt: $target_path"
  else
    echo "Nichts zu entfernen: $target_path existiert nicht."
  fi
}

# ── Claude Code selbst: Diagnose und Update ─────────────────────────────────
# "Auto-update failed · Run claude doctor" kommt von Claude Code, nicht von
# clau -- meist ist beim Auto-Update das Netz weggebrochen. Beides hier
# erreichbar, damit man nicht erst eine Shell braucht.
# Startet die claude-Datei überhaupt? ("Permission denied" nach abgebrochenem npm-Update, noexec-Mount, kaputter Link)
# Prüft, nennt die Ursache und bietet die Reparatur an. Rückgabe 0 = claude startet.
_claude_exec_check() {
  local p tgt err
  p="$(command -v claude 2>/dev/null)"
  [[ -z "$p" && -e "${NPM_CONFIG_PREFIX:-$HOME/.npm-global}/bin/claude" ]] && p="${NPM_CONFIG_PREFIX:-$HOME/.npm-global}/bin/claude"
  [[ -n "$p" ]] || { echo "claude nicht gefunden (PATH und ~/.npm-global/bin geprüft)." >&2; return 1; }
  tgt="$(readlink -f "$p" 2>/dev/null)"
  err="$("$p" --version 2>&1)" && return 0
  echo "⚠️  claude lässt sich nicht starten: $p" >&2
  [[ -n "$err" ]] && echo "   Fehler: ${err%%$'\n'*}" >&2
  if [[ "$err" == *"native binary not installed"* ]]; then
    # npm hat das Paket ohne Postinstall installiert (ignore-scripts / --omit=optional): Postinstall nachholen
    local pk="" ic=""
    for pk in "$(dirname "$tgt" 2>/dev/null)/.." "$(dirname "$(dirname "$tgt" 2>/dev/null)")" "$(npm root -g 2>/dev/null)/@anthropic-ai/claude-code"; do
      [[ -f "$pk/install.cjs" ]] && { ic="$pk/install.cjs"; break; }
    done
    echo "   Die native Programmdatei fehlt: das Postinstall-Skript des npm-Pakets ist nicht gelaufen." >&2
    echo "   (npm ignore-scripts=$(npm config get ignore-scripts 2>/dev/null), omit=$(npm config get omit 2>/dev/null))" >&2
    if [[ -n "$ic" ]] && command -v node >/dev/null 2>&1; then
      local a=""; read -r -p "   Postinstall jetzt nachholen (node $ic)? [J/n] " a
      if [[ ! "$a" =~ ^[nN] ]]; then
        node "$ic" && hash -r 2>/dev/null
        "$p" --version >/dev/null 2>&1 && { echo "   ✅ repariert: claude $("$p" --version 2>/dev/null)"; return 0; }
      fi
    fi
  fi
  if [[ -z "$tgt" || ! -e "$tgt" ]]; then
    echo "   Der Link zeigt ins Leere (Ziel fehlt)." >&2
  else
    echo "   Ziel: $tgt   Rechte: $(stat -c '%A %U' "$tgt" 2>/dev/null)" >&2
    [[ -x "$tgt" ]] || echo "   Das Ziel ist nicht ausführbar (x-Recht fehlt)." >&2
    local sb="" ip=""; IFS= read -r sb < "$tgt" 2>/dev/null || true
    if [[ "$sb" == "#!"* ]]; then
      set -- ${sb#\#!}; ip="$1"; [[ "$ip" == */env ]] && ip="$(command -v "${2:-node}" 2>/dev/null)"
      if [[ -z "$ip" ]]; then echo "   Der Interpreter aus dem Shebang (${sb#\#!}) wurde nicht gefunden (z. B. node fehlt im PATH)." >&2
      elif [[ ! -x "$ip" ]]; then echo "   Der Interpreter $ip ist nicht ausführbar." >&2; fi
    fi
    local mp; mp="$(findmnt -n -o TARGET,OPTIONS -T "$tgt" 2>/dev/null)"
    [[ "$mp" == *noexec* ]] && echo "   Das Dateisystem ist mit noexec eingehängt: $mp" >&2
  fi
  if [[ -n "$tgt" && -e "$tgt" && ! -x "$tgt" ]]; then
    local a=""; read -r -p "   Ausführrecht setzen (chmod +x)? [J/n] " a
    if [[ ! "$a" =~ ^[nN] ]]; then
      chmod +x "$tgt" 2>&1
      "$p" --version >/dev/null 2>&1 && { echo "   ✅ repariert: claude $("$p" --version 2>/dev/null)"; return 0; }
      echo "   chmod hat nicht gereicht (Datei evtl. unvollständig: $(stat -c %s "$tgt" 2>/dev/null) Bytes) — Neuinstallation nötig." >&2
    fi
  fi
  if [[ "${CLAU_OFFLINE:-0}" != "1" ]] && command -v npm >/dev/null 2>&1; then
    local a=""; read -r -p "   Claude Code neu installieren (npm install -g @anthropic-ai/claude-code)? [J/n] " a
    if [[ ! "$a" =~ ^[nN] ]]; then
      # Überreste eines abgebrochenen Updates (.claude-code-XXXX) lassen npm mit ENOTEMPTY scheitern: erst wegräumen
      local nr; nr="$(npm root -g 2>/dev/null)"
      [[ -n "$nr" && -d "$nr/@anthropic-ai" ]] && rm -rf "$nr"/@anthropic-ai/.claude-code-* 2>/dev/null
      if ! npm install -g --foreground-scripts --ignore-scripts=false --include=optional @anthropic-ai/claude-code; then
        echo "   npm-Installation scheiterte — entferne das kaputte Paket und versuche es noch einmal ..." >&2
        [[ -n "$nr" && -d "$nr/@anthropic-ai/claude-code" ]] && rm -rf "$nr/@anthropic-ai/claude-code" "$nr"/@anthropic-ai/.claude-code-*
        npm install -g --foreground-scripts --ignore-scripts=false --include=optional @anthropic-ai/claude-code
      fi
      hash -r 2>/dev/null
      p="$(command -v claude 2>/dev/null)"
      [[ -n "$p" ]] && "$p" --version >/dev/null 2>&1 && { echo "   ✅ repariert: claude $("$p" --version 2>/dev/null)"; return 0; }
    fi
  fi
  echo "   Nicht behoben. Von Hand prüfen:  ls -lL $p ; readlink -f $p" >&2
  return 1
}

# claude starten (ersetzt "exec claude"): scheitert schon der Start (126 = nicht ausführbar, 127 = nicht gefunden),
# wird die Ursache gezeigt und die Reparatur angeboten, danach startet claude erneut. Sonst Rückgabewert von claude.
_anthropic_key_env() {
  local k; k="$(python3 "$CLAU_DIR/providers.py" anthropic-key 2>/dev/null || true)"
  [[ -n "$k" ]] && export ANTHROPIC_API_KEY="$k"
  return 0
}

# Aktive Plugins als zusätzliche MCP-Server für Claude-Modelle (Anthropic-Pfad). Der owl-Pfad
# hängt sie in _owl_mcp_config ein. Gibt "--mcp-config<NL>JSON" aus oder nichts.
_plugin_mcp_args() {
  local pl sp a2a spars stuf; stuf="$(_stufen_server_json 2>/dev/null)"; pl="$(_plugins_alle_json 2>/dev/null)"; sp="$(_spawn_server_json 2>/dev/null)"; a2a="$(_a2a_server_json 2>/dev/null)"
  spars="$(_sparsam_server_json 2>/dev/null)"; local shotj; shotj="$(_screenshot_server_json 2>/dev/null)"
  [[ ( -n "$pl" && "$pl" != "{}" ) || -n "$sp" || -n "$a2a" || -n "$spars" || -n "$stuf" || -n "$shotj" ]] || return 0
  echo "--mcp-config"
  python3 -c '
import json, sys
srv = json.loads(sys.argv[1] or "{}")
if sys.argv[2]: srv["spawn"] = json.loads(sys.argv[2])     # Subagenten-Presets auch für Claude-Abo-Sessions
if sys.argv[3]: srv["a2a"] = json.loads(sys.argv[3])       # Aufgaben zwischen Master und Subagenten (A2A)
if sys.argv[4]: srv["sparsam"] = json.loads(sys.argv[4])   # sparsame Werkzeuge für kleine Kontexte (CLAU_SPARSAM=1)
if sys.argv[5]: srv["stufen"] = json.loads(sys.argv[5])    # stufe_fertig (nur Stufenarbeit)
if sys.argv[6]: srv["screenshot"] = json.loads(sys.argv[6])   # Screenshot-Werkzeug des Spawns (--screenshot)
print(json.dumps({"mcpServers": srv}))' "${pl:-{\}}" "$sp" "$a2a" "$spars" "$stuf" "$shotj"
}

# Argumentliste $@ um die Plugin-MCPs ergänzen. Ans ENDE gehängt: die variadische Option
# --mcp-config würde sonst einen folgenden Prompt als weitere Config verschlucken.
# Ergebnis in CLAUDE_ARGS_MIT_PLUGINS.
_mit_plugin_mcp() {
  local pa=() a
  while IFS= read -r a; do pa+=("$a"); done < <(_plugin_mcp_args; _overlord_claude_args)
  [[ -z "${CLAU_SPAWN_TOOLS:-}" ]] || pa+=(--tools "$CLAU_SPAWN_TOOLS")      # Spawn mit fester Werkzeugliste (nur_lesen)
  CLAUDE_ARGS_MIT_PLUGINS=("$@" "${pa[@]}")
  return 0
}

_exec_claude() {
  local rc=0 t0=$SECONDS
  _claude_noetig "Diese Sitzung" || exit 1
  _pi_bei_bedarf
  _mit_plugin_mcp "$@"
  set -- "${CLAUDE_ARGS_MIT_PLUGINS[@]}"
  # Statuszeile des Plugins (Kontingent-Anzeige): in ein vorhandenes --settings einmischen, sonst neu
  local -a _a=("$@"); local _i _sj=""
  for ((_i = 0; _i < ${#_a[@]}; _i++)); do
    [[ "${_a[_i]}" == "--settings" ]] && break
  done
  _sj="$(python3 "$CLAU_DIR/claude_schalter.py" einstellungen "${_a[_i+1]:-}" 2>/dev/null || true)"
  if [[ -n "$_sj" ]]; then
    if (( _i < ${#_a[@]} )); then _a[_i+1]="$_sj"; set -- "${_a[@]}"; else set -- --settings "$_sj" "$@"; fi
  fi
  _anthropic_key_env
  trap '_sudo_session_ende' EXIT INT TERM
  _sudo_session_start
  claude "$@" || rc=$?       # set -e: Rückgabewert bewusst abfangen
  # 126/127: nicht startbar. Exit 1 innerhalb von 3 s: möglicherweise unvollständige Installation (Postinstall fehlt)
  if [[ $rc -eq 126 || $rc -eq 127 ]] || { [[ $rc -eq 1 ]] && (( SECONDS - t0 < 3 )) && ! claude --version >/dev/null 2>&1; }; then
    echo >&2
    if _claude_exec_check; then
      rc=0; claude "$@" || rc=$?
    fi
  fi
  _sudo_session_ende
  exit "$rc"
}

claude_doctor() {
  _claude_exec_check || return 1
  _claude_noetig "--doctor" || return 1
  _have claude || { echo "claude nicht gefunden." >&2; return 1; }
  echo "Claude Code $(claude --version 2>/dev/null) — $(command -v claude)"
  echo "Starte 'claude doctor' (Beenden mit Enter/Esc) ..."
  echo
  claude doctor || true
}

claude_update() {
  _claude_noetig "Das Claude-Update" || return 1
  _have claude || { echo "claude nicht gefunden." >&2; return 1; }
  if [[ "${CLAU_OFFLINE:-0}" == "1" ]]; then
    echo "CLAU_OFFLINE=1 → kein Update aus dem Netz." >&2; return 1
  fi
  local before; before="$(claude --version 2>/dev/null)"
  echo "Claude Code: $before — suche Update ..."
  if claude update; then
    echo "Jetzt: $(claude --version 2>/dev/null)"
  else
    echo "Update fehlgeschlagen. Diagnose:  clau --doctor" >&2
    return 1
  fi
}

self_update() {
  local script_path repo_dir
  script_path="$(readlink -f "$0")"
  repo_dir="$(dirname "$script_path")"
  local g=(git -C "$repo_dir")

  if ! "${g[@]}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "Das clau-Verzeichnis ($repo_dir) ist kein Git-Repository." >&2
    exit 1
  fi

  # Immer main (CLAU_BRANCH überschreibt) -- ein alter Arbeits-Branch wie
  # team-modus soll beim Update nicht kleben bleiben.
  local branch="${CLAU_BRANCH:-main}"
  local cur; cur="$("${g[@]}" rev-parse --abbrev-ref HEAD 2>/dev/null)"
  echo "Hole $branch von $("${g[@]}" remote get-url origin 2>/dev/null || echo origin) ..."
  if ! "${g[@]}" fetch -q origin "$branch"; then
    echo "Fehler: git fetch fehlgeschlagen (Netz/Zugang?)." >&2
    exit 1
  fi

  local old new stamp; old="$("${g[@]}" rev-parse --short HEAD)"; new="$("${g[@]}" rev-parse --short "origin/$branch")"
  stamp="$(date +%Y%m%d-%H%M%S)"
  if [[ "$cur" == "$branch" && "$("${g[@]}" rev-parse HEAD)" == "$("${g[@]}" rev-parse "origin/$branch")" ]] \
     && [[ -z "$("${g[@]}" status --porcelain --untracked-files=no)" ]]; then
    echo "clau ist schon aktuell ($new)."
    return 0
  fi

  local conf_bak=""
  if [[ -f "$repo_dir/.clau.conf" ]]; then
    conf_bak="$(mktemp)"; cp -p "$repo_dir/.clau.conf" "$conf_bak"
  fi
  local ahead; ahead="$("${g[@]}" rev-list --count "origin/$branch..HEAD" 2>/dev/null || echo 0)"
  if [[ "$ahead" -gt 0 ]]; then
    "${g[@]}" branch -q "backup/self-update-$stamp" HEAD
    echo "  $ahead lokale(r) Commit(s) gesichert in Branch backup/self-update-$stamp"
  fi
  if [[ -n "$("${g[@]}" status --porcelain --untracked-files=no)" ]]; then
    "${g[@]}" stash push -q -m "clau self-update $stamp" && \
      echo "  Lokale Änderungen gesichert: git -C $repo_dir stash list"
  fi

  if [[ "$cur" != "$branch" ]]; then
    echo "  Wechsle von Branch '$cur' auf '$branch' (alter Stand bleibt als Branch '$cur' erhalten)"
    "${g[@]}" checkout -q -B "$branch" "origin/$branch"
  else
    "${g[@]}" reset -q --hard "origin/$branch"
  fi
  if [[ -n "$conf_bak" ]]; then
    cp -p "$conf_bak" "$repo_dir/.clau.conf"; rm -f "$conf_bak"
  fi
  chmod +x "$script_path"
  echo "clau aktualisiert: $old → $new"
  "${g[@]}" log --oneline "$old..$new" 2>/dev/null | head -15 | sed 's/^/  /'

  # Symlink neu setzen falls vorhanden
  local target_path="${INSTALL_DIR}/${INSTALL_NAME}"
  if _is_windows; then
    if [[ -e "$target_path" ]]; then _install_windows_launcher "$script_path" "$target_path"; echo "Startskripte erneuert: $target_path(.cmd)"; fi
  elif [[ -L "$target_path" ]]; then
    ln -sfn "$script_path" "$target_path"
    echo "Symlink aktualisiert: $target_path -> $script_path"
  fi
}

# ── Update-Check gegen GitHub (throttled, non-blocking) ──────────────────────
# Prüft max. 1×/Tag ob origin/<branch> neuer ist und weist den Nutzer darauf hin.
# Offline/kein-Netz/keine-Berechtigung → stumm ignorieren. Deaktivierbar via
# CLAU_UPDATE_CHECK=0; Intervall via CLAU_UPDATE_CHECK_INTERVAL (Sekunden).
_update_stamp_file() {
  local cache="${XDG_CACHE_HOME:-$HOME/.cache}/clau"
  mkdir -p "$cache" 2>/dev/null || true
  echo "$cache/last_update_check"
}

check_for_updates() {
  [[ "${CLAU_UPDATE_CHECK:-1}" == "1" ]] || return 0
  command -v git >/dev/null 2>&1 || return 0

  local repo_dir
  repo_dir="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
  git -C "$repo_dir" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0

  # Throttle: nur alle CLAU_UPDATE_CHECK_INTERVAL Sekunden (Default 1 Tag)
  local interval="${CLAU_UPDATE_CHECK_INTERVAL:-86400}"
  local stamp now last
  stamp="$(_update_stamp_file)"
  now="$(date +%s)"
  if [[ -f "$stamp" ]]; then
    last="$(cat "$stamp" 2>/dev/null || echo 0)"
    [[ "$last" =~ ^[0-9]+$ ]] || last=0
    (( now - last < interval )) && return 0
  fi
  echo "$now" > "$stamp" 2>/dev/null || true

  local branch
  branch="$(git -C "$repo_dir" rev-parse --abbrev-ref HEAD 2>/dev/null)"
  [[ -n "$branch" && "$branch" != "HEAD" ]] || branch="main"

  # Leiser fetch mit hartem Timeout, keine SSH-/Passwort-Prompts (nicht blockieren)
  GIT_TERMINAL_PROMPT=0 timeout 5 git -C "$repo_dir" fetch --quiet origin "$branch" 2>/dev/null || return 0

  local behind
  behind="$(git -C "$repo_dir" rev-list --count "HEAD..origin/$branch" 2>/dev/null || echo 0)"
  [[ "$behind" =~ ^[0-9]+$ ]] || return 0
  (( behind > 0 )) || return 0

  echo
  echo "🔄 clau: Update verfügbar ($behind neue(r) Commit(s) auf origin/$branch)."
  printf "   Jetzt aktualisieren? [j/N]: "
  local ans; read -r ans
  case "${ans:-N}" in
    j|J|y|Y)
      self_update
      echo
      echo "Bitte 'clau' erneut starten, um die neue Version zu nutzen."
      exit 0
      ;;
    *)
      echo "   Später mit:  clau --self-update"
      echo
      ;;
  esac
}

_interaction_args() {
  local parts=()
  if [[ "${INTERACTION_LEVEL:-2}" -eq 0 ]] && [[ "$(id -u)" -ne 0 ]]; then
    # bypassPermissions zusätzlich: überstimmt defaultMode "auto" (Klassifikator, "1 action not run") aus ~/.claude/settings.json
    parts+=(--dangerously-skip-permissions --permission-mode bypassPermissions)
  fi
  # Reihenfolge: --effort der Kommandozeile/Einstellung, dann die Session, dann das Verzeichnis
  local effort="${EFFORT_LEVEL:-}"
  [[ -n "$effort" ]] || effort="${SESSION_EFFORT:-}"
  if [[ -z "$effort" && "${CLAU_EFFORT:-}" != "medium" ]]; then effort="${CLAU_EFFORT:-}"; fi
  if [[ -n "$effort" ]]; then
    parts+=(--effort "$effort")
  fi
  echo "${parts[*]}"
}

# Erste sinnvolle User-Message (gekürzt) als Wiedererkennungs-Hinweis in der
# Session-Liste -- sonst sind alle Einträge nur eine UUID.
# Ein Scan pro Session-Datei statt mehrerer: Erstellungs-Timestamp (erste
# Zeile), Komprimiert-Herkunft (compactMetadata, siehe cc_compact.py
# write_new_session) und Vorschau (erste echte User-Nachricht, bei
# komprimierten Sessions ohne die Boilerplate-Einleitung). Gibt eine
# TAB-getrennte Zeile aus: created_ts \t is_compact \t orig_id \t orig_count \t preview
_session_meta() {
  local sf="$1"
  python3 - "$sf" <<'PYEOF' 2>/dev/null
import json, sys

sf = sys.argv[1]
try:
    with open(sf) as f:
        lines = f.readlines()
except Exception:
    lines = []

parsed = []
for line in lines:
    try:
        parsed.append(json.loads(line))
    except Exception:
        parsed.append(None)

created = ""
for d in parsed:
    if d and d.get("timestamp"):
        created = d["timestamp"]
        break

is_compact = "0"
orig_id = ""
orig_count = ""
for d in parsed:
    if d and d.get("type") == "system" and d.get("subtype") == "compact":
        meta = d.get("compactMetadata") or {}
        is_compact = "1"
        orig_id = meta.get("originalSessionId", "")
        orig_count = str(meta.get("originalMessageCount", ""))
        break

preview = ""
boilerplate_marker = "\n\n---\n\n"
for d in parsed:
    if not d or d.get("isMeta") or d.get("isSidechain"):
        continue
    msg = d.get("message") or {}
    if msg.get("role") != "user":
        continue
    c = msg.get("content")
    text = ""
    if isinstance(c, str):
        text = c
    elif isinstance(c, list):
        for block in c:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text", "")
                break
    if is_compact == "1" and boilerplate_marker in text:
        text = text.split(boilerplate_marker, 1)[1]
    text = text.strip().replace("\n", " ").replace("\t", " ")
    if text:
        preview = text[:80]
        break

# \x1f (Unit Separator) statt Tab: bash-`read` behandelt Tab als "IFS
# whitespace" und schluckt aufeinanderfolgende Tabs/leere Felder dabei
# stillschweigend -- mit \x1f (kein Whitespace) bleiben leere Felder erhalten.
print("\x1f".join([created, is_compact, orig_id, orig_count, preview]))
PYEOF
}

# ── Session ↔ Markdown ───────────────────────────────────────────────────────
# Export: liest eine Session-JSONL und schreibt eine lesbare .md-Transkription
# (User/Assistant-Turns, Tool-Calls kompakt). Gibt den Pfad der .md-Datei aus.
_session_export_md() {
  local sf="$1"
  local sid; sid="$(basename "$sf" .jsonl)"
  local proj_dir; proj_dir="$(dirname "$sf")"
  local title; title="$(_get_session_title "$proj_dir" "$sid")"
  local slug="$sid"
  if [[ -n "$title" ]]; then
    slug="$(echo "$title" | tr -cs 'A-Za-z0-9äöüÄÖÜß' '-' | sed 's/^-*//;s/-*$//')"
    [[ -n "$slug" ]] || slug="$sid"
  fi
  local out="${2:-./${slug}.md}"
  python3 - "$sf" "$sid" "${title:-<ohne Titel>}" "$out" <<'PY'
import json
import sys

sf, sid, title, out = sys.argv[1:5]


def text_from_content(content):
    if isinstance(content, str):
        return content
    out_parts = []
    if isinstance(content, list):
        for b in content:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "text":
                out_parts.append(b.get("text", ""))
            elif t == "tool_use":
                out_parts.append(f"[Tool: {b.get('name','?')}({json.dumps(b.get('input', {}))[:300]})]")
            elif t == "tool_result":
                out_parts.append(f"[Tool-Result: {str(b.get('content',''))[:500]}]")
            elif t == "thinking":
                out_parts.append(f"[Thinking: {str(b.get('thinking',''))[:300]}]")
    return "\n".join(out_parts)


lines = []
try:
    with open(sf) as f:
        for line in f:
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("isMeta") or d.get("isSidechain"):
                continue
            msg = d.get("message")
            if not isinstance(msg, dict):
                continue
            role = msg.get("role")
            if role not in ("user", "assistant"):
                continue
            text = text_from_content(msg.get("content")).strip()
            if text:
                lines.append((role, text))
except Exception as e:
    print(f"FEHLER beim Lesen: {e}", file=sys.stderr)
    sys.exit(1)

with open(out, "w") as f:
    f.write(f"# Session: {title}\n\n")
    f.write(f"Session-ID: {sid}\n\n---\n\n")
    for role, text in lines:
        heading = "User" if role == "user" else "Assistant"
        f.write(f"## {heading}\n\n{text}\n\n")

print(out)
PY
}

# Verlauf einer Claude-Code-Session als Startprompt für Engines, die das Session-Format nicht lesen
# (opencode, atomic, pi). Tool-Ausgaben sind schon gekürzt; zu lange Verläufe werden vorn abgeschnitten
# (CLAU_PORT_MAX_CHARS, Standard 60000 ≈ 15-20k Token). Gibt den Pfad einer Temp-Datei aus.
_session_port_prompt_file() {
  local sid="$1" sf tmp
  sf="$(_session_file_for_id "$sid" 2>/dev/null)" || return 1
  [[ -f "$sf" ]] || return 1
  tmp="$(mktemp "${TMPDIR:-/tmp}/clau-port.XXXXXX")"
  _session_export_md "$sf" "$tmp" >/dev/null || { rm -f "$tmp"; return 1; }
  python3 - "$tmp" "${CLAU_PORT_MAX_CHARS:-60000}" <<'PY'
import sys
p, mx = sys.argv[1], int(sys.argv[2])
t = open(p, encoding="utf-8").read()
if len(t) > mx:
    t = "[… älterer Verlauf weggelassen …]\n\n" + t[-mx:]
head = ("Das hier ist der bisherige Verlauf einer früheren Session in diesem Projekt (aus einem anderen Harness "
        "übernommen, Tool-Ausgaben gekürzt). Lies ihn, fasse in ein bis zwei Sätzen zusammen, wo wir stehen, "
        "und warte dann auf meine nächste Anweisung.\n\n---\n\n")
open(p, "w", encoding="utf-8").write(head + t)
PY
  echo "$tmp"
}

# Import: nimmt eine beliebige .md-Datei, erzeugt eine neue Session mit ihrem
# Inhalt als erste User-Nachricht (wie eine frisch getippte erste Message --
# kein synthetisches Assistant-Echo wie bei cc_compact.py, Claude antwortet
# beim Fortsetzen ganz normal live darauf). Gibt die neue Session-ID aus.
_session_import_md() {
  local md_file="$1"
  [[ -f "$md_file" ]] || { echo "Datei nicht gefunden: $md_file" >&2; return 1; }
  local proj_dir; proj_dir="$(_claude_projects_dir)/$(_project_hash_for)"
  mkdir -p "$proj_dir"
  python3 - "$md_file" "$proj_dir" "$PWD" <<'PY'
import json
import sys
import uuid
import datetime

md_file, proj_dir, cwd = sys.argv[1:4]

with open(md_file) as f:
    content = f.read()

new_id = str(uuid.uuid4())
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

user_msg = {
    "type": "user",
    "isMeta": False,
    "isVisibleInTranscriptOnly": False,
    "message": {
        "role": "user",
        "content": [{"type": "text", "text": content}],
    },
    "uuid": str(uuid.uuid4()),
    "parentUuid": None,
    "timestamp": now,
    "sessionId": new_id,
    "userType": "external",
    "entrypoint": "sdk-cli",
    "cwd": cwd,
    "version": "2.0",
}

with open(f"{proj_dir}/{new_id}.jsonl", "w") as f:
    f.write(json.dumps(user_msg) + "\n")

print(new_id)
PY
}

# Importiert eine .md-Datei als Session-Start, backend-abhängig:
# - claude: synthetische Session-JSONL (_session_import_md) + normales
#   --resume -- eine echte, fortsetzbare Claude-Code-Session.
# - opencode: Claude-Code-Session-Format ist dort nicht ladbar. Statt eine
#   JSONL zu erzeugen die dann von run_opencode_session() ignoriert würde
#   (genau das ist David passiert -- Import "erfolgreich", aber opencode
#   startete komplett leer), geht der Inhalt direkt als --prompt in den
#   TUI-Start.
run_import_md() {
  local md_file="$1"
  [[ -f "$md_file" ]] || { echo "Datei nicht gefunden: $md_file" >&2; return 1; }
  local mdl; mdl="$(effective_model)"
  if [[ -z "$mdl" ]]; then
    ensure_model
    mdl="$(effective_model)"
  fi
  if _ext_engine; then
    _ensure_opencode_runtime || exit 1
    _opencode_sync_config "$mdl"
    local model_arg; model_arg="$(_opencode_model_arg "$mdl")"
    local content; content="$(cat "$md_file")"
    echo "Starte $(effective_backend) mit $md_file als Startprompt ..."
    cleanup_tool_blocking
    unset_token_saver_env
    if [[ "$(effective_backend)" == "atomic" ]]; then _atomic_env; exec "$(_atomic_bin)" --model "$model_arg" "$content"; fi
    if [[ "$(effective_backend)" == "pi" ]]; then _pi_env; exec "$(_pi_bin)" --model "$model_arg" "$content"; fi
    exec opencode --model "$model_arg" --prompt "$content"
  fi
  local new_id; new_id="$(_session_import_md "$md_file")"
  if [[ -n "$new_id" ]]; then
    echo "✓ Session aus $md_file erzeugt: $new_id"
    run_resume_id "$new_id"
  else
    echo "✗ Import fehlgeschlagen." >&2
    return 1
  fi
}

# Listet die letzten Sessions im aktuellen Projekt mit Größe/Token-Schätzung
# und Inhalts-Vorschau, lässt eine auswählen, und fragt dann: fortsetzen
# oder komprimieren (auf genau dieser gewählten Datei, nicht "die neueste").
# Läuft die Session $1 als Hintergrund-Session von Claude Code? Gibt "<Kurz-ID> <Status>" aus, sonst Rückgabe 1.
_bg_session_info() {
  _claude_an && command -v claude >/dev/null 2>&1 || return 1
  local json; json="$(timeout 15 claude agents --json </dev/null 2>/dev/null)" || return 1
  python3 -c '
import json, sys
try:
    for a in json.loads(sys.argv[1]):
        if a.get("sessionId") == sys.argv[2] and a.get("kind") == "background" and a.get("pid"):
            print(a.get("id") or sys.argv[2][:8], a.get("status") or a.get("state") or "?")
            sys.exit(0)
except Exception:
    pass
sys.exit(1)' "$json" "$1"
}

# Vor dem Fortsetzen: Claude Code öffnet eine Hintergrund-Session kein zweites Mal.
# Rückgabe 0 = weiter fortsetzen (ggf. RESUME_FORK=1), 1 = abbrechen. "Einsteigen" kehrt nicht zurück.
_handle_background_session() {
  local sid="$1" info id st a
  info="$(_bg_session_info "$sid")" || return 0
  read -r id st <<< "$info"
  # Normales Fortsetzen steigt ohne Rückfrage ein. Gefragt wird nur, wenn das nicht passt:
  # anderes Modell mit w gewählt (gilt erst nach Neustart) oder /compact verlangt.
  if [[ -t 0 && -z "${SA_PICKED_M:-}${SA_PICKED_E:-}${RESUME_COMPACT:-}" ]]; then
    echo "Session läuft im Hintergrund (${id}, ${st}) — steige ein ..."
    local arc=0; claude attach "$id" || arc=$?; exit "$arc"
  fi
  echo
  echo "Diese Session läuft im Hintergrund (${id}, Status: ${st})."
  if [[ ! -t 0 ]]; then
    echo "  Einsteigen: claude attach $id    Beenden: claude stop $id" >&2
    return 1
  fi
  echo "  1) Einsteigen (claude attach) — Modell bleibt wie gestartet      [Enter]"
  echo "  2) Beenden und mit $(_model_label "$(effective_model)") fortsetzen"
  [[ "$st" == "busy" ]] && echo "     Achtung: sie arbeitet gerade, Beenden bricht das ab."
  echo "  3) Kopie abzweigen — das Original läuft weiter"
  echo "  0) Zurück"
  printf "Auswahl [0-3, Enter=1]: "
  _flush_input
  read -r a || return 1
  case "${a:-1}" in
    1) local rc=0; claude attach "$id" || rc=$?; exit "$rc" ;;
    2) if ! claude stop "$id"; then echo "✗ Beenden fehlgeschlagen." >&2; return 1; fi
       local i; for i in 1 2 3 4 5 6 7 8 9 10; do _bg_session_info "$sid" >/dev/null || return 0; sleep 1; done
       echo "✗ Die Session läuft noch — bitte gleich erneut versuchen." >&2; return 1 ;;
    3) RESUME_FORK=1; return 0 ;;
    *) return 1 ;;
  esac
}

# Liegengebliebene Eingaben verwerfen (doppeltes Enter, Terminal-Antworten wie "62;22c"), damit sie
# nicht ungesehen das nächste Menü beantworten.
_flush_input() {
  [[ -t 0 ]] || return 0
  local _junk
  while read -r -s -t 0.05 -n 1000 _junk; do :; done
  return 0
}

# Kontextfenster des für diesen Start gewählten Modells; leer = unbekannt
_menu_context_window() {
  local m; m="$(effective_model)"
  if is_owl_model "$m"; then owl_context_window "$(owl_model_id "$m")"
  elif [[ "$m" == "sonnet" || "$m" == "opus" ]]; then
    [[ "${CLAU_CC_1M:-1}" == "1" ]] && echo 1000000 || echo 200000
  fi
}

# Größen-Zeile fürs Session-Menü ($1 = Tokens). Setzt SA_BIG=1, wenn Komprimieren sinnvoll ist.
_session_size_line() {
  local tok="${1:-0}" cw pct="" txt
  [[ "$tok" =~ ^[0-9]+$ ]] || tok=0
  SA_BIG=0
  if [[ "$tok" -ge 1000 ]]; then txt="~$(( tok / 1000 ))k Tokens"; else txt="~$tok Tokens"; fi
  cw="$(_menu_context_window)"
  if [[ "$cw" =~ ^[0-9]+$ && "$cw" -gt 0 ]]; then
    pct=$(( tok * 100 / cw ))
    local voll=$(( (pct + 2) / 5 )) bar="" i
    [[ "$voll" -gt 20 ]] && voll=20
    for ((i=0; i<20; i++)); do if (( i < voll )); then bar+="█"; else bar+="░"; fi; done
    txt="$bar ${pct} %  ·  $txt von $(( cw / 1000 ))k ($(_model_label "$(effective_model)"))"
  fi
  [[ "$tok" -ge "${CLAU_BIG_SESSION:-150000}" || ( -n "$pct" && "$pct" -ge 60 ) ]] && SA_BIG=1
  printf '  %-11s %s\n' "Kontext" "$txt"
  [[ "$SA_BIG" -eq 1 ]] && printf '  %-11s %s\n' "" "⚠ Große Session: jede Anfrage schickt das alles mit — 2) Komprimieren empfohlen."
  return 0
}

# Kontext leeren: neue, leere Session mit gleichem Namen/Modell/Harness (optional mit Startauftrag, z.B. eine
# Markdown-Datei). Die alte bleibt als "<Name> (alt …)" erhalten. $1 sid, $2 Name, $3 Modell, $4 Harness
_session_reset() {
  local sid="$1" name="$2" model="$3" harness="$4"
  local proj_dir; proj_dir="$(_claude_projects_dir)/$(_project_hash_for)"
  [[ -n "${SA_PICKED_H:-}" ]] || CLI_BACKEND_OVERRIDE="${harness:-claude}"
  local eng; eng="$(effective_backend)"
  if [[ "$eng" != "claude" && "$eng" != "nano" ]]; then
    echo "Kontext leeren geht nur mit Claude Code und ${CLAU_NANO_NAME} (Taste h)."; return 0
  fi
  name="$(_name_sauber "${name#"[${CLAU_NANO_NAME}] "}")"
  local old_start old_model
  { IFS= read -r old_start; IFS= read -r old_model; } < <(python3 - "$proj_dir/.clau-session-meta.json" "$sid" <<'PY' 2>/dev/null
import json, os, re, sys
path, sid = sys.argv[1:3]
try:
    meta = json.load(open(path))
except Exception:
    meta = {}
e = dict(meta.get(re.sub(r"^cc-|\.json$", "", sid)) or {}, **(meta.get(sid) or {}))
model = e.get("model", "")
if not model and sid.endswith(".json"):
    try:
        m = json.load(open(os.path.expanduser("~/.nano_claude/sessions/" + sid))).get("model", "")
        model = "owl:" + m[4:] if m.startswith("owl-") else ""
    except Exception:
        pass
print(str(e.get("start", "")).replace("\n", " "))
print(model)
PY
) || true
  [[ -n "$model" && "$model" != "owl:?" ]] || model="$old_model"
  [[ -n "${SA_PICKED_M:-}" ]] || _apply_model_spec "$model" || true
  local mdl; mdl="$(effective_model)"
  if [[ "$eng" == "nano" ]] && ! is_owl_model "$mdl"; then
    echo "${CLAU_NANO_NAME} braucht ein owl-Modell (Taste w)."; return 0
  fi

  echo
  echo "Kontext leeren: \"$name\" startet bei null ($(_model_label "$mdl"), $(_harness_label "$eng"))."
  echo "Der bisherige Verlauf bleibt als eigene Session \"… (alt)\" erhalten. Dateien im Projekt bleiben unberührt."
  echo "Startauftrag = erste Nachricht der neuen Session: Pfad einer Datei (z.B. AUFTRAG.md) oder freier Text."
  printf "Startauftrag [Enter = %s, - = keiner, 0 = abbrechen]: " "${old_start:-keiner}"
  local start; read -r start || return 0
  [[ "$start" == "0" ]] && return 0
  [[ -n "$start" ]] || start="$old_start"
  [[ "$start" == "-" ]] && start=""
  local prompt="$start" f="${start/#\~/$HOME}"
  if [[ -n "$start" && -f "$f" ]]; then
    prompt="Lies die Datei $f vollständig und arbeite danach."
    start="$(readlink -f "$f")"
  fi

  local tn bg="" y in_tmux=0
  tn="$(_tmux_name "$sid")"
  if _tmux_running "$sid"; then
    in_tmux=1
    if [[ -n "${TMUX:-}" && "$(tmux display-message -p '#S' 2>/dev/null)" == "$tn" ]]; then
      echo "Du bist gerade in dieser tmux-Sitzung — erst loslösen (Strg-b d), dann zurücksetzen."; return 0
    fi
    local z; z="$(_tmux_states "$tn")"
    echo "⚠ Läuft in tmux ($tn), Zustand: $(_state_label "${z##*|}"). Sie wird beendet."
  elif [[ "$sid" != *.json ]]; then
    bg="$(_bg_session_info "$sid" || true)"
    [[ -n "$bg" ]] && echo "⚠ Läuft im Hintergrund (${bg}). Sie wird beendet."
  fi
  printf "Kontext jetzt leeren? [j/N]: "
  read -r y || return 0
  [[ "$y" =~ ^[jJyY] ]] || { echo "Abgebrochen."; return 0; }
  if [[ "$in_tmux" -eq 1 ]]; then
    tmux kill-session -t "=$tn" || { echo "✗ tmux-Sitzung ließ sich nicht beenden." >&2; return 1; }
  elif [[ -n "$bg" ]]; then
    claude stop "${bg%% *}" || { echo "✗ Beenden fehlgeschlagen." >&2; return 1; }
  fi

  local new; new="$(cat /proc/sys/kernel/random/uuid 2>/dev/null || python3 -c 'import uuid;print(uuid.uuid4())')"
  mkdir -p "$proj_dir"
  local alt; alt="$name (alt $(date '+%d.%m. %H:%M'))"
  _set_session_title "$proj_dir" "$sid" "$alt"
  _set_session_title "$proj_dir" "$new" "$name"
  # tmux-Fixierung, Session-Tools und Startauftrag übernehmen; ${CLAU_NANO_NAME}-eigene Sessions tragen den Namen selbst
  python3 - "$proj_dir/.clau-session-meta.json" "$sid" "$new" "$mdl" "$eng" "$start" "$in_tmux" "$alt" <<'PY' || true
import json, os, re, sys, time
path, sid, new, model, eng, start, in_tmux, alt = sys.argv[1:9]
try:
    d = json.load(open(path))
except Exception:
    d = {}
old = dict(d.get(re.sub(r"^cc-|\.json$", "", sid)) or {}, **(d.get(sid) or {}))
e = {k: old[k] for k in ("tmux", "tools") if k in old}
e.update(model=model, engine=eng, t=int(time.time()))
if start:
    e["start"] = start
if in_tmux == "1":
    e["tmux"] = True
d[new] = e
json.dump(d, open(path, "w"), indent=1)
if sid.endswith(".json"):
    p = os.path.expanduser("~/.nano_claude/sessions/" + sid)
    try:
        s = json.load(open(p))
        s["title"] = alt
        json.dump(s, open(p, "w"), indent=2)
    except Exception:
        pass
PY
  [[ "${CLAU_SESSION_ID:-}" == "$sid" ]] && CLAU_SESSION_ID="$new"
  CLAU_SESSION_NAME="$name"
  save_config
  echo "✓ Geleert. Alt: \"$alt\""
  _session_tools_apply "$new"
  NEW_SESSION_ARGS=(--session-id "$new" --name "$name")
  _START_PROMPT="$prompt"
  if _session_tmux_get "$new" || [[ "${CLAU_TMUX:-0}" == "1" ]]; then
    _tmux_wrap new "$new" "$name" || true
  fi
  run_new_session
}

# Startauftrag als erste Nachricht für Claude Code (steht vor allen Optionen, damit keine ihn verschluckt)
_start_prompt_args() {
  START_ARGS=()
  [[ -z "${_START_PROMPT:-}" ]] || START_ARGS=("$_START_PROMPT")
}

# Aktionen für eine Session ($1 = Scan-Zeile). Läuft im Ordner der Session
# (Claude löst --resume gegen den Bucket des Arbeitsordners auf).
# Harness und Modell, mit denen die Session zuletzt lief, sind vorausgewählt (h/w ändern das).
# $1 sid, $2 Harness, $3 Modell. Ein nur mit owl lauffähiges Harness bekommt kein Abo-Modell.
_session_preselect() {
  local eng="${2:-claude}"
  [[ "$eng" == qwenplan ]] && eng=claude
  [[ -n "${SA_PICKED_H:-}" ]] || CLI_BACKEND_OVERRIDE="$eng"
  [[ -n "${SA_PICKED_M:-}" ]] && return 0
  CLI_MODEL_OVERRIDE=""
  [[ "$(effective_backend)" == claude ]] || is_owl_model "${3:-}" || return 0
  _apply_model_spec "${3:-}" || true
}

# Was hier gewählt wird, gilt nur für diese Session: Vorauswahl und h/w danach wieder verwerfen.
session_action_menu() {
  local CLI_MODEL_OVERRIDE="${CLI_MODEL_OVERRIDE:-}" CLI_BACKEND_OVERRIDE="${CLI_BACKEND_OVERRIDE:-}"
  local SA_PICKED_H="" SA_PICKED_M="" SA_PICKED_E=""
  _session_menu "$@"
}

_session_menu() {
  local mstr cwd sid tokens name model preview epoch
  local harness
  IFS=$'\x1f' read -r mstr cwd sid tokens name model preview epoch harness <<< "$1"
  if [[ -d "$cwd" && "$cwd" != "$PWD" ]]; then
    cd "$cwd" || return 1
    CONFIG_FILE=".clau.conf"; CLI_MODEL_OVERRIDE=""; CLI_BACKEND_OVERRIDE=""
    load_config
  fi
  [[ -n "${2:-}" ]] && { CLI_BACKEND_OVERRIDE="$2"; SA_PICKED_H=1; }   # z.B. nano: mit anderem Harness öffnen
  _session_preselect "$sid" "$harness" "$model"
  if [[ -n "${SA_DIREKT:-}" ]]; then            # clau <Nr>: gleich fortsetzen, ohne Aktionsmenü
    SA_DIREKT=""
    local in_tmux=0; _tmux_running "$sid" && in_tmux=1
    if [[ "$in_tmux" -eq 1 && -z "${TMUX:-}" ]]; then _tmux_wrap resume "$sid" "$name" || true; fi
    run_resume_id "$sid"
    return
  fi
  local proj_dir; proj_dir="$(_claude_projects_dir)/$(_project_hash_for)"
  echo
  local linie="────────────────────────────────────────────────────────────────────────"
  echo "$linie"
  echo "Session ${SID_NR[$sid]:+#${SID_NR[$sid]}: }$name"
  echo "$linie"
  printf '  %-11s %s\n' "Ordner" "${cwd/#$HOME/\~}   (ID ${sid:0:8}…)"
  printf '  %-11s %s\n' "Zuletzt" "$(_rel_time "$epoch") · $(_harness_label "$harness") · $(_model_label "$model")"
  [[ -n "$preview" && "$preview" != "$name" ]] && printf '  %-11s %s\n' "Start" "\"${preview:0:60}\""
  echo
  _session_size_line "${tokens:-0}"
  [[ -s "$(_usage_dir)/${sid%.json}.jsonl" ]] && { python3 "$CLAU_DIR/session_info.py" "$(_usage_dir)/${sid%.json}.jsonl" || true; }
  local in_tmux=0 bg=""
  _tmux_running "$sid" && in_tmux=1
  [[ "$sid" != *.json && "$in_tmux" -eq 0 ]] && bg="$(_bg_session_info "$sid" || true)"
  local astat; astat="$(python3 "$CLAU_DIR/session_info.py" --status "$(_usage_dir)" "$sid" 2>/dev/null | cut -f3)" || astat=""
  [[ -n "$astat" ]] && printf '  %-11s %s\n' "Anfrage" "$astat"
  [[ -n "$bg" ]] && printf '  %-11s %s\n' "Zustand" "⚑ läuft im Hintergrund (${bg%% *}) — Fortsetzen steigt ein"
  [[ "$in_tmux" -eq 1 ]] && printf '  %-11s %s\n' "Zustand" "⧉ läuft in tmux — Fortsetzen hängt sich an"
  echo
  echo " Weiterarbeiten"
  echo "  1) Fortsetzen                      [Enter]"
  echo "  2) Komprimieren und fortsetzen"
  echo "  k) Kontext leeren — neu bei null, gleicher Name (optional mit Startauftrag)"
  echo
  echo " Einstellungen dieser Session"
  echo "  h) Harness        : $(effective_backend)      (nur für diesen Start)"
  echo "  w) Modell         : $(_model_label "$(_current_model_spec)")      (nur für diesen Start)"
  echo "  e) Denktiefe      : $(_effort_label "$sid")"
  _bypass_menu_sichtbar && echo "  p) Aktionen prüfen: $(_bypass_label "$sid")"
  echo "  6) In tmux fixiert: $(if _is_windows; then echo "unter Windows nicht verfügbar"; elif _session_tmux_get "$sid"; then echo an; else echo aus; fi)"
  echo "  7) Tools/MCP      : $(_session_tools_has "$sid" && echo "angepasst" || echo "wie Verzeichnis")"
  _session_tools_has "$sid" && echo "  8) Tools zurücksetzen (Verzeichnis-Einstellung gilt wieder)"
  echo "  u) Subagenten     : $(_session_sub_label "$sid")"
  echo
  echo " Verwalten"
  echo "  3) Umbenennen    4) Als Markdown exportieren    5) Löschen (unwiderruflich!)"
  echo "  0) Zurück"
  echo
  printf "Auswahl [0-8, k, h, w, e, p, u, Enter=1]: "
  _flush_input
  local action; read -r action || return 0
  # 6 (tmux fixieren) ist eine Meta-Einstellung in .clau-session-meta.json und berührt die
  # Session-Datei nicht → geht auch für ${CLAU_NANO_NAME}-Sessions (run_resume_id hängt sie an).
  if [[ "$sid" == *.json && ! "${action:-1}" =~ ^([16hHwWkKeE])$ ]]; then
    echo "Für ${CLAU_NANO_NAME}-Sessions geht nur Fortsetzen, Kontext leeren und tmux fixieren (Dateien liegen in ~/.nano_claude/sessions)."
    return 0
  fi
  case "${action:-1}" in
    k|K) _session_reset "$sid" "$name" "$model" "$harness" ;;
    e|E) _session_effort_menu "$sid"; _session_menu "$1" ;;
    p|P)
      if _bypass_menu_sichtbar; then
        if [[ "$(_session_bypass_wert "$sid")" == 1 ]]; then _session_bypass_set "$sid" 0; else _session_bypass_set "$sid" 1; fi
        SA_PICKED_E=1       # wirkt erst beim nächsten Start: bei Hintergrund-Sessions wird nachgefragt
        echo "Aktionen prüfen: $(_bypass_label "$sid")"
      else
        echo "Gilt nur für Claude Code mit einem owl-Modell (Taste h und w ändern das für diesen Start)."
      fi
      _session_menu "$1" ;;
    h|H)
      local _ob="$CLAU_BACKEND"; choose_backend_interactive
      CLI_BACKEND_OVERRIDE="$CLAU_BACKEND"; CLAU_BACKEND="$_ob"; save_config
      SA_PICKED_H=1
      _session_menu "$1"
      ;;
    w|W)
      local _om="$CLAU_MODEL"; choose_model_interactive
      CLI_MODEL_OVERRIDE="$CLAU_MODEL"; CLAU_MODEL="$_om"; save_config
      SA_PICKED_M=1
      _session_menu "$1"
      ;;
    1)
      # Läuft schon in tmux: nur anhängen, Harness-/Modellfragen wären wirkungslos
      if [[ "$in_tmux" -eq 1 && -z "${TMUX:-}" ]]; then _tmux_wrap resume "$sid" "$name" || true; fi
      run_resume_id "$sid"
      ;;
    2)
      if [[ "$in_tmux" -eq 1 ]]; then
        echo "Die Session läuft in tmux — dort /compact eingeben (1 hängt sich an)."
        _session_menu "$1"; return
      fi
      local sum_id="129"
      if is_owl_model "$(effective_model)" && ! _is_provider_model "$(owl_model_id "$(effective_model)")"; then
        sum_id="$(owl_model_id "$(effective_model)")"
      fi
      local qq=0 how def=b
      curl -sf -m 2 -o /dev/null "${OWL_BASE_URL}/v1/models" 2>/dev/null && { qq=1; def=a; }
      echo
      echo "  Komprimieren (~$(( ${tokens:-0} / 1000 ))k Tokens):"
      [[ "$qq" -eq 1 ]] && echo "    a) über QuiteQue (owl:$sum_id) — neue Session, Original bleibt$([[ "$def" == a ]] && echo "   [Enter]")"
      echo "    b) mit /compact von Claude Code ($(_model_label "$(effective_model)"), verbraucht dessen Tokens)$([[ "$def" == b ]] && echo "   [Enter]")"
      echo "    0) Zurück"
      printf "  Auswahl: "
      read -r how || return 0
      case "${how:-$def}" in
        b|B)
          if _ext_engine || [[ "$(effective_backend)" == "nano" ]]; then
            echo "/compact geht nur mit dem Harness claude (Taste h)."; _session_menu "$1"; return
          fi
          RESUME_COMPACT=1; run_resume_id "$sid" ;;
        a|A)
          [[ "$qq" -eq 1 ]] || { echo "QuiteQue ist nicht erreichbar."; _session_menu "$1"; return; }
          echo "Komprimiere ${sid:0:8}… (Zusammenfassung mit owl:$sum_id) ..."
          local sf; sf="$(_session_file_for_id "$sid" 2>/dev/null)"
          local new_id; new_id="$(_compact_session_file "$sf" "$sum_id")"
          if [[ -n "$new_id" ]]; then
            echo "✓ Komprimiert → neue Session: $new_id"
            _set_session_title "$proj_dir" "$new_id" "$name (komprimiert)"
            run_resume_id "$new_id"
          else
            echo "✗ Komprimieren fehlgeschlagen." >&2
            return 1
          fi ;;
        *) _session_menu "$1" ;;
      esac
      ;;
    3)
      local new_title=""
      _name_lesen "Neuer Name: " && new_title="$NAME_EINGABE"
      [[ -n "$new_title" ]] && _set_session_title "$proj_dir" "$sid" "$new_title" && echo "✓ Umbenannt."
      ;;
    4)
      local out; out="$(_session_export_md "$(_session_file_for_id "$sid")")"
      [[ -n "$out" ]] && echo "✓ Exportiert: $out" || echo "✗ Export fehlgeschlagen." >&2
      ;;
    5)
      echo "Session \"$name\" WIRD ENDGÜLTIG UND UNWIEDERBRINGLICH GELÖSCHT."
      printf "Tippe 'löschen' zum Bestätigen: "
      local confirm; read -r confirm
      if [[ "$confirm" == "löschen" ]]; then
        rm -f "$(_session_file_for_id "$sid")"
        _delete_session_title "$proj_dir" "$sid"
        if [[ "${CLAU_SESSION_ID:-}" == "$sid" ]]; then CLAU_SESSION_ID=""; save_config; fi
        echo "✓ Gelöscht."
      else
        echo "Abgebrochen (nichts gelöscht)."
      fi
      ;;
    6)
      if _is_windows; then echo "tmux gibt es unter Windows nicht."
      elif _session_tmux_get "$sid"; then
        _session_tmux_set "$sid" 0; echo "✓ Nicht mehr in tmux fixiert."
      else
        _session_tmux_set "$sid" 1; echo "✓ Fixiert: startet ab jetzt immer in tmux ($(_tmux_name "$sid"))."
      fi
      _session_menu "$1"
      ;;
    7)
      # Verzeichnis-Werte merken, Überschreibungen der Session laden, Menü bearbeiten, danach Verzeichnis-Werte zurück
      local -A _snap=(); local _v
      for _v in "${SESSION_TOOL_VARS[@]}"; do _snap[$_v]="${!_v-}"; done
      _session_tools_apply "$sid"
      SESSION_TOOLS_SCOPE="$sid"
      choose_tools_menu
      SESSION_TOOLS_SCOPE=""
      for _v in "${SESSION_TOOL_VARS[@]}"; do printf -v "$_v" '%s' "${_snap[$_v]}"; done
      echo "✓ Gilt ab dem nächsten Fortsetzen dieser Session."
      _session_menu "$1"
      ;;
    u|U)
      local -A _snap=(); local _v _m _e
      for _v in "${SESSION_TOOL_VARS[@]}"; do _snap[$_v]="${!_v-}"; done
      _session_tools_apply "$sid"
      echo "Subagenten nur für diese Session (leer = wie Ordner/Rechner; - = Überschreibung löschen)."
      printf "Modell [%s]: " "${CLAU_ROLLE_SUBAGENT_MODELL:-$(_rolle subagent modell)}"; read -r _m
      printf "Denktiefe low|medium|high|max [%s]: " "${CLAU_ROLLE_SUBAGENT_EFFORT:-$(_rolle subagent effort)}"; read -r _e
      [[ -z "$_m" ]] || { [[ "$_m" == "-" ]] && CLAU_ROLLE_SUBAGENT_MODELL="" || CLAU_ROLLE_SUBAGENT_MODELL="$_m"; }
      [[ -z "$_e" ]] || { [[ "$_e" == "-" ]] && CLAU_ROLLE_SUBAGENT_EFFORT="" || CLAU_ROLLE_SUBAGENT_EFFORT="$_e"; }
      _session_tools_save "$sid"
      for _v in "${SESSION_TOOL_VARS[@]}"; do printf -v "$_v" '%s' "${_snap[$_v]}"; done
      echo "✓ Gilt ab dem nächsten Fortsetzen dieser Session."
      _session_menu "$1"
      ;;
    8)
      _session_tools_clear "$sid"; echo "✓ Zurückgesetzt: es gilt wieder die Verzeichnis-Einstellung."
      _session_menu "$1"
      ;;
    *) return 0 ;;
  esac
}

# Session-Liste: $1 = here | all | running. Auswahl öffnet session_action_menu.
# owl-Sessions (lokales Modell) als root: Der Prüfer des Auto-Modus läuft dort über das lokale Modell, ist langsam und
# blockiert bei Fehlern jede Aktion. Bei Autonomie 0 ("alle Rechte") und CLAU_OWL_BYPASS=1 gilt deshalb: keine Prüfung.
# Claude Code erlaubt das als root nur mit IS_SANDBOX=1; das ist ein Etikett, KEINE Abschottung.
_owl_bypass_on() { [[ "$(id -u)" -eq 0 && "${INTERACTION_LEVEL:-2}" -eq 0 && "${CLAU_OWL_BYPASS:-1}" == "1" ]]; }

# Eintraege je Seite aus CLAU_LIST_MAX; Unsinn in der Config faellt auf 50 zurueck
_list_max() { [[ "${CLAU_LIST_MAX:-}" =~ ^[1-9][0-9]{0,3}$ ]] && echo "$CLAU_LIST_MAX" || echo 50; }

choose_session_list() {
  local scope="${1:-here}" lines=() l max; max="$(_list_max)"
  case "$scope" in
    here)    while IFS= read -r l; do lines+=("$l"); done < <(_here_sessions_scan) ;;
    all)     while IFS= read -r l; do lines+=("$l"); done < <(_all_sessions_scan) ;;
    running) while IFS= read -r l; do lines+=("$l"); done < <(_running_sessions) ;;
  esac
  if [[ "${#lines[@]}" -eq 0 ]]; then
    case "$scope" in
      here) echo "Keine Sessions in diesem Verzeichnis." ;;
      running) if _is_windows; then echo "Die Liste laufender Sessions gibt es unter Windows nicht."
               else echo "Keine laufenden Claude-Code-Sessions gefunden."; fi ;;
      *) echo "Keine Claude-Code-Sessions gefunden." ;;
    esac
    return 0
  fi
  local shown="${#lines[@]}"; [[ "$shown" -gt "$max" ]] && shown="$max"
  # ausgewählt werden die neuesten, angezeigt nach fester Nummer
  _session_numbers "${lines[@]}"
  local page=()
  mapfile -t page < <(_sort_by_nr "${lines[@]:0:shown}")
  echo
  case "$scope" in
    here)    echo "Sessions in diesem Verzeichnis:" ;;
    all)     echo "Alle Sessions auf diesem System:" ;;
    running) echo "Laufende Sessions (andere Terminals / Hintergrund):" ;;
  esac
  _session_table "$([[ "$scope" == "here" ]] && echo 0 || echo 1)" 1 "${page[@]}"
  [[ "${#lines[@]}" -gt "$shown" ]] && echo "       … und $(( ${#lines[@]} - shown )) ältere."
  printf "Auswahl [Nr, Enter=Zurück]: "
  local sel l sid; read -r sel
  [[ -n "$sel" ]] || return 0
  for l in "${page[@]}"; do
    IFS=$'\x1f' read -r _ _ sid _ <<< "$l"
    [[ "${SID_NR[$sid]:-}" == "$sel" ]] && { session_action_menu "$l"; return; }
  done
  echo "Keine Session mit dieser Nummer in der Liste."
}

choose_session_interactive() { choose_session_list here; }

# Session von pi / atomic / opencode mit dem passenden Harness fortsetzen.
# $1 = Scan-Zeile. Braucht ein owl-Modell (Modell vorher mit w im Hauptmenü wählen).
_open_foreign_session() {
  local mstr cwd sid tokens name model preview epoch harness
  IFS=$'\x1f' read -r mstr cwd sid tokens name model preview epoch harness <<< "$1"
  [[ -d "$cwd" ]] && cd "$cwd"
  CLI_MODEL_OVERRIDE=""; CLI_BACKEND_OVERRIDE=""; CONFIG_FILE=".clau.conf"; load_config
  local mdl; mdl="$(effective_model)"
  [[ -n "$mdl" ]] || { ensure_model; mdl="$(effective_model)"; }
  if ! is_owl_model "$mdl"; then
    echo "$harness braucht ein owl-Modell — aktuell: ${mdl:-keins}. Im Hauptmenü mit w wählen." ; return 0
  fi
  case "$sid" in
    pi:*|atomic:*)
      local f="${sid#*:}"
      CLI_BACKEND_OVERRIDE="${sid%%:*}"
      _ensure_opencode_runtime || return 0
      local model_arg
      if [[ "${sid%%:*}" == pi ]]; then
        _pi_sync_config; model_arg="$(_pi_model_arg "$mdl")"; _pi_env
        echo "Setze pi-Session fort ..."; exec "$(_pi_bin)" --model "$model_arg" --session "$f"
      else
        _atomic_sync_config; model_arg="$(_atomic_model_arg "$mdl" 2>/dev/null || true)"; _atomic_env
        echo "Setze atomic-Session fort ..."; exec "$(_atomic_bin)" ${model_arg:+--model "$model_arg"} --session "$f"
      fi ;;
    oc:*)
      CLI_BACKEND_OVERRIDE=opencode
      _ensure_opencode_runtime || return 0
      _opencode_sync_config "$mdl"
      echo "Setze opencode-Session fort ..."
      exec opencode --model "$(_opencode_model_arg "$mdl")" --session "${sid#oc:}" ;;
  esac
}

# tmux-Sitzung ohne zugehörige clau-Session: reinlinken oder beenden

# Session-Browser (Taste m im Hauptmenü): erst dieses Verzeichnis, dann alle übrigen Sessions des Systems --
# seitenweise. tmux ist nur ein Merkmal einer Session (⧉ = läuft gerade in tmux; Punkt 6 im Aktionsmenü schaltet es um).
# Filter: t = nur tmux, m = Modell, h = Harness, a = zurücksetzen.
# $1 = optional Startfilter "tmux".
choose_sessions_browser() {
  local f_tmux=0 f_model="" f_harn="" page=0 psize msg=""
  psize="$(_list_max)"
  local pending=""      # Session, für die d<Nr>! angeboten wird
  [[ "${1:-}" == "tmux" ]] && f_tmux=1
  local SEP=$'\x1f' l
  while true; do
    [[ -z "${SESSION_RAN:-}" ]] || return 0
    # --- Daten frisch einlesen (tmux-Zustand ändert sich) ---
    local here=() all=()
    while IFS= read -r l; do [[ -n "$l" ]] && here+=("$l"); done < <(_here_sessions_scan)
    while IFS= read -r l; do [[ -n "$l" ]] && all+=("$l"); done < <(_all_sessions_scan)
    local tmnames=" "      # laufende tmux-Sitzungen (nur fürs Filtern mit t)
    if _have tmux; then
      while IFS= read -r l; do [[ -n "$l" ]] && tmnames+="$l "; done < <(tmux ls -F '#{session_name}' 2>/dev/null || true)
    fi

    # --- Gesamtliste mit Gruppen aufbauen ---
    local items=() grp=() seen=" " sid cwd mstr
    for l in "${here[@]}"; do
      IFS=$SEP read -r _ _ sid _ <<< "$l"; seen+="$sid "
      items+=("$l"); grp+=("Dieses Verzeichnis")
    done
    for l in "${all[@]}"; do
      IFS=$SEP read -r _ _ sid _ <<< "$l"
      [[ "$seen" == *" $sid "* ]] && continue
      seen+="$sid "; items+=("$l"); grp+=("Alle Verzeichnisse")
    done

    # --- Feste Nummern: jede Session behält ihre, sortiert wird je Gruppe danach ---
    local i g sorted=() sgrp=() part=() l2
    _session_numbers "${items[@]}"
    for g in "Dieses Verzeichnis" "Alle Verzeichnisse"; do
      part=()
      for i in "${!items[@]}"; do [[ "${grp[$i]}" == "$g" ]] && part+=("${items[$i]}"); done
      while IFS= read -r l2; do [[ -n "$l2" ]] && { sorted+=("$l2"); sgrp+=("$g"); }; done < <(_sort_by_nr "${part[@]}")
    done
    items=("${sorted[@]}"); grp=("${sgrp[@]}")

    # --- Filter anwenden ---
    local fi_items=() fi_grp=() h m hl
    local -A at=()          # Session-Nummer -> Platz in der angezeigten Liste
    for i in "${!items[@]}"; do
      IFS=$SEP read -r _ cwd sid _ _ m _ _ h <<< "${items[$i]}"
      if [[ "$f_tmux" == 1 ]]; then
        local _f8="${sid#cc-}"; [[ "$tmnames" == *" clau-${_f8:0:8} "* ]] || continue
      fi
      if [[ -n "$f_model" ]]; then
        [[ "${m,,}" == *"${f_model,,}"* ]] || continue
      fi
      if [[ -n "$f_harn" ]]; then
        hl="$(_harness_label "$h")"
        [[ "${hl,,}" == *"${f_harn,,}"* || "${h,,}" == *"${f_harn,,}"* ]] || continue
      fi
      [[ -n "${SID_NR[$sid]:-}" ]] && at["${SID_NR[$sid]}"]="${#fi_items[@]}"
      fi_items+=("${items[$i]}"); fi_grp+=("${grp[$i]}")
    done

    local total="${#fi_items[@]}" pages
    pages=$(( (total + psize - 1) / psize )); [[ "$pages" -lt 1 ]] && pages=1
    [[ "$page" -ge "$pages" ]] && page=$((pages-1)); [[ "$page" -lt 0 ]] && page=0
    local start=$((page*psize)) end=$((page*psize+psize))
    [[ "$end" -gt "$total" ]] && end=$total

    echo
    echo "Sessions — Seite $((page+1))/$pages · $total Einträge   Filter: tmux=$([[ $f_tmux == 1 ]] && echo an || echo aus), Modell=${f_model:-alle}, Harness=${f_harn:-alle}"
    if [[ -n "$pending" ]]; then       # Nummer erst hier bestimmen: so steht sie in der Liste darunter
      [[ -n "${SID_NR[$pending]:-}" ]] && msg+=" Beenden und löschen: d${SID_NR[$pending]}!   Nur beenden (Session bleibt): x${SID_NR[$pending]}"
      pending=""
    fi
    [[ -n "$msg" ]] && { echo "$msg"; msg=""; }
    if [[ "$total" -eq 0 ]]; then
      echo "  (nichts gefunden — mit a Filter zurücksetzen)"
    else
      # Ganze Seite in einem Aufruf (ein tmux-Abruf), Gruppenüberschriften bei Wechsel; Nummern global
      local _tb=() lastg="" k
      mapfile -t _tb < <(_session_table 1 "$((start+1))" "${fi_items[@]:start:end-start}")
      echo "${_tb[0]}"
      for ((k=start; k<end; k++)); do
        if [[ "${fi_grp[$k]}" != "$lastg" ]]; then lastg="${fi_grp[$k]}"; echo "  ── $lastg ──"; fi
        echo "${_tb[k-start+1]}"
      done
    fi
    echo
    local k_t=", t=nur tmux" k_k=", x<Nr>=tmux beenden"
    if _is_windows; then k_t=""; k_k=""; fi
    local k_r=""
    _overlord_menue_an && k_r=", r=Rechner (Overlord)"
    printf "Auswahl [Nr, n=weiter, p=zurück${k_t}, m=Modell, h=Harness, a=Filter weg, q<Nr>=mit ${CLAU_NANO_NAME} öffnen${k_k}, d<Nr>=löschen${k_r}, 0=Hauptmenü]: "
    local c; read -r c
    case "$c" in
      ""|0|z|Z) return 0 ;;
      n|N) [[ $((page+1)) -lt $pages ]] && page=$((page+1)) || msg="(letzte Seite)" ;;
      p|P) [[ "$page" -gt 0 ]] && page=$((page-1)) || msg="(erste Seite)" ;;
      t|T) f_tmux=$((1-f_tmux)); page=0 ;;
      m|M) printf "Modell-Filter (Teil des Namens, z.B. sonnet, owl:137; leer = alle): "; read -r f_model; page=0 ;;
      h|H) printf "Harness-Filter (claude, %s, opencode, atomic, pi; leer = alle): " "${CLAU_NANO_NAME}"; read -r f_harn; page=0 ;;
      a|A) f_tmux=0; f_model=""; f_harn=""; page=0 ;;
      r|R) if _overlord_menue_an; then "$0" --overlord sitzungen || true; else msg="Overlord-Plugin ist aus (Menü g)."; fi ;;
      [xX][0-9]*)
        local xn="${c:1}"
        if [[ "$xn" =~ ^[1-9][0-9]*$ && -n "${at[$xn]:-}" ]]; then msg="$(_session_beenden "${fi_items[${at[$xn]}]}")"
        else msg="Ungültige Nummer."; fi ;;
      [dD][0-9]*)
        local dn="${c:1}" dforce=""
        [[ "$dn" == *'!' ]] && { dforce="!"; dn="${dn%!}"; }
        if [[ "$dn" =~ ^[1-9][0-9]*$ && -n "${at[$dn]:-}" ]]; then
          local dline="${fi_items[${at[$dn]}]}" dsid drc=0
          IFS=$SEP read -r _ _ dsid _ <<< "$dline"
          msg="$(_session_delete "$dline" "$dforce")" || drc=$?
          [[ "$drc" -eq 3 ]] && pending="$dsid"
          # sonst schriebe das nächste save_config die gelöschte ID zurück
          [[ "$drc" -eq 0 && "${CLAU_SESSION_ID:-}" == "$dsid" ]] && CLAU_SESSION_ID=""
        else msg="Ungültige Nummer."; fi ;;
      [qQ][0-9]*)
        local qn="${c:1}"
        if [[ "$qn" =~ ^[1-9][0-9]*$ && -n "${at[$qn]:-}" ]]; then
          local qsid; IFS=$SEP read -r _ _ qsid _ <<< "${fi_items[${at[$qn]}]}"
          if [[ "$qsid" == pi:* || "$qsid" == atomic:* || "$qsid" == oc:* ]]; then msg="Gehört schon zu einem anderen Harness — normal mit der Nummer öffnen."
          else
            echo "Hinweis: ${CLAU_NANO_NAME} braucht ein owl-Modell (im Menü mit w wählen); der Verlauf wird übernommen."
            session_action_menu "${fi_items[${at[$qn]}]}" nano
          fi
        else msg="Ungültige Nummer."; fi ;;
      *)
        if [[ "$c" =~ ^[1-9][0-9]*$ && -n "${at[$c]:-}" ]]; then
          local pick="${fi_items[${at[$c]}]}" psid
          IFS=$SEP read -r _ _ psid _ <<< "$pick"
          if [[ "$psid" == pi:* || "$psid" == atomic:* || "$psid" == oc:* ]]; then
            ( _open_foreign_session "$pick" ) || true
            return 0
          else
            session_action_menu "$pick"
          fi
        else
          msg="Ungültige Auswahl."
        fi ;;
    esac
  done
}

# d<Nr> in der Session-Liste: spurlos löschen, ohne Rückfrage. Läuft die Session noch,
# passiert nur mit d<Nr>! etwas. $1 = Scan-Zeile, $2 = "!" erzwingt. Ausgabe: eine Meldung.
# x<Nr> in der Session-Liste: die tmux-Sitzung beenden (das Programm darin endet), die Session selbst bleibt gespeichert.
# $1 = Scan-Zeile. Ausgabe: eine Meldung. Kein Löschen — dafür gibt es d<Nr>.
_session_beenden() {
  local sid name tn=""
  IFS=$'\x1f' read -r _ _ sid _ name _ <<< "$1"
  if _is_windows; then echo "tmux gibt es unter Windows nicht."; return 0; fi
  if [[ "$sid" != pi:* && "$sid" != atomic:* && "$sid" != oc:* ]]; then tn="$(_tmux_name "$sid")"; fi
  if [[ -z "$tn" ]] || ! tmux has-session -t "=$tn" 2>/dev/null; then
    echo "\"$name\": läuft nicht in tmux — nichts beendet."; return 0
  fi
  if tmux kill-session -t "=$tn" 2>/dev/null; then
    echo "\"$name\": tmux-Sitzung $tn beendet, die Session bleibt gespeichert."
  else
    echo "\"$name\": tmux-Sitzung $tn ließ sich nicht beenden."
  fi
}
_session_delete() {
  local sid cwd name tn="" rc=0 out
  IFS=$'\x1f' read -r _ cwd sid _ name _ <<< "$1"
  if [[ "$sid" != pi:* && "$sid" != atomic:* && "$sid" != oc:* ]]; then tn="$(_tmux_name "$sid")"; fi
  out="$(python3 "$CLAU_DIR/session_delete.py" ${2:+--force} "$(_claude_projects_dir)" "$sid" "$cwd" "$tn" 2>&1)" || rc=$?
  echo "\"$name\": ${out##*$'\n'}"
  return "$rc"
}

# Untermenü "Weitere Sessions"
choose_sessions_menu() {
  echo
  echo "Sessions:"
  echo "  1) Alle in diesem Verzeichnis     [Enter]"
  echo "  2) Alle auf diesem System"
  echo "  3) Laufende (andere Terminals / Hintergrund)"
  echo "  0) Zurück"
  printf "Auswahl [0-3, Enter=1]: "
  local c; read -r c
  case "${c:-1}" in
    1) choose_session_list here ;;
    2) choose_session_list all ;;
    3) choose_session_list running ;;
    *) return 0 ;;
  esac
}

# Session-Scan über ~/.claude/projects (alle Buckets) oder nur einen Bucket ($1).
# Eine Zeile pro Session, Felder mit \x1f getrennt, neueste zuerst:
#   mstr cwd sid tokens name model preview epoch harness
# name:  clau-Titel > /rename-Titel (custom-title) > KI-Titel (ai-title) > erste Nachricht
# model: von clau gemerkt (.clau-session-meta.json, z.B. "owl:120")
#        sonst aus der letzten Antwort abgeleitet ("owl:?" = owl, ID unbekannt)
_sessions_scan() {
  local proj_root; proj_root="$(_claude_projects_dir)"
  [[ -d "$proj_root" ]] || return 0
  python3 - "$proj_root" "${1:-}" <<'PYEOF' 2>/dev/null
import json, os, re, sys, tempfile, time

proj_root, only = sys.argv[1], sys.argv[2]
SEP = "\x1f"
OVERHEAD_TOKENS = 20000
CHARS_PER_TOKEN = 3.5

def block_chars(b):
    if isinstance(b, dict) and b.get('type') in ('thinking', 'redacted_thinking'):
        return 0
    return len(json.dumps(b, ensure_ascii=False))

def first_text(msg):
    c = msg.get('content')
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        for b in c:
            if isinstance(b, dict) and b.get('type') == 'text':
                return b.get('text', '')
    return ""

def clean(s):
    s = str(s or "").encode("utf-8", "replace").decode("utf-8")      # halbe Zeichen -> "?"
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", s).strip()

sys.stdout.reconfigure(errors="replace")

def spec_from_model(m):
    if not m or m == "<synthetic>":
        return ""
    m = m.split("[")[0]
    if m.startswith("owl-"):
        return "owl:" + m[4:]
    if m == "claude-sonnet-4-6":          # Platzhalter des owl-Pfads
        return "owl:?"
    for short in ("opus", "sonnet", "haiku", "fable"):
        if m.startswith("claude-" + short):
            return short
    return m

def load_json(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except Exception:
        return {}

# Session-Logs werden hunderte MB gross: Zeile fuer Zeile lesen, nichts aufheben und das Ergebnis
# je Datei merken. Gewachsene Dateien werden nur ab der letzten Stelle weitergelesen.
CACHE_VERSION = 1
cache_file = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "sessionscan.json")
_c = load_json(cache_file)
cache = _c.get("files", {}) if isinstance(_c, dict) and _c.get("v") == CACHE_VERSION else {}
dirty = False
tty_note = None

def feed(st, line):
    try:
        d = json.loads(line)
        if not st["cwd"] and isinstance(d.get('cwd'), str) and d['cwd']:
            st["cwd"] = d['cwd']
        t = d.get('type')
        msg = d.get('message') or {}
        side = d.get('isSidechain')
        if t == 'custom-title' and d.get('customTitle'):
            st["custom"] = d['customTitle']
        elif t == 'ai-title' and d.get('aiTitle'):
            st["ai"] = d['aiTitle']
        elif t == 'assistant' and not side:
            mm = spec_from_model(msg.get('model'))
            if mm:
                st["model"] = mm
        if d.get('subtype') == 'compact_boundary':
            st["last"] = (d.get('compactMetadata') or {}).get('postTokens') or 0
            st["chars"] = 0
        u = msg.get('usage') or {}
        if u:
            st["last"] = (u.get('input_tokens', 0) or 0) + (u.get('cache_read_input_tokens', 0) or 0) \
                + (u.get('cache_creation_input_tokens', 0) or 0)
        # Schaetzung nur noetig, solange das Backend keine Token-Zahlen liefert
        if not st["last"] and not side and t in ('user', 'assistant'):
            content = msg.get('content')
            if isinstance(content, str):
                st["chars"] += len(content)
            elif isinstance(content, list):
                st["chars"] += sum(block_chars(b) for b in content)
        if not st["preview"] and not d.get('isMeta') and not side and msg.get('role') == 'user':
            tx = clean(first_text(msg))
            if tx and not tx.startswith("<"):
                st["preview"] = tx[:80]
    except Exception:
        return

def scan_file(path):
    global dirty, tty_note
    info = os.stat(path)
    e = cache.get(path)
    if e and (e["size"], e["mt"], e["ino"]) == (info.st_size, info.st_mtime_ns, info.st_ino):
        return e.get("out") or e["st"]
    st = {"cwd": "", "custom": "", "ai": "", "model": "", "preview": "", "last": 0, "chars": 0}
    off, out = 0, None
    with open(path, "rb") as f:
        if e and e["ino"] == info.st_ino and e["off"] <= info.st_size:
            tail = bytes.fromhex(e["tail"])
            f.seek(e["off"] - len(tail))
            if f.read(len(tail)) == tail:           # nur angehaengt, nicht umgeschrieben
                st, off = dict(e["st"]), e["off"]
        if tty_note is None and info.st_size - off > 30_000_000:
            try:
                tty_note = open("/dev/tty", "w")
                tty_note.write("  lese grosse Session-Verläufe (nur beim ersten Mal langsam) …\n")
                tty_note.flush()
            except Exception:
                tty_note = False
        f.seek(off)
        for line in f:
            if line.endswith(b"\n"):
                feed(st, line)
                off += len(line)
            else:                                   # halb geschriebene letzte Zeile: nicht merken
                out = dict(st)
                feed(out, line)
        f.seek(max(0, off - 64))
        tail = f.read(off - max(0, off - 64))
    cache[path] = {"size": info.st_size, "mt": info.st_mtime_ns, "ino": info.st_ino,
                   "off": off, "tail": tail.hex(), "st": st, "out": out}
    dirty = True
    return out or st

def save_cache():
    if not dirty:
        return
    try:
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(cache_file), suffix=".tmp")   # 0600
        with os.fdopen(fd, "w") as f:
            json.dump({"v": CACHE_VERSION, "files": {k: v for k, v in cache.items() if os.path.exists(k)}}, f)
        os.replace(tmp, cache_file)
    except Exception:
        pass

buckets = [only] if only else [os.path.join(proj_root, b) for b in os.listdir(proj_root)]
sessions = []
for bdir in buckets:
    if not os.path.isdir(bdir):
        continue
    titles = load_json(os.path.join(bdir, ".clau-session-titles.json"))
    meta = load_json(os.path.join(bdir, ".clau-session-meta.json"))
    for fn in os.listdir(bdir):
        if not fn.endswith(".jsonl"):
            continue
        path = os.path.join(bdir, fn)
        sid = fn[:-6]
        try:
            mtime = os.path.getmtime(path)
        except Exception:
            continue
        try:
            st = scan_file(path)
        except Exception:
            continue
        cwd, custom, ai, model, preview = st["cwd"], st["custom"], st["ai"], st["model"], st["preview"]
        if not cwd:
            cwd = "/" + os.path.basename(bdir).lstrip("-").replace("-", "/")
        tokens = st["last"] if st["last"] > 0 else \
            (int(st["chars"] / CHARS_PER_TOKEN) + OVERHEAD_TOKENS if st["chars"] > 0 else 0)
        m = meta.get(sid) or {}
        name = clean(titles.get(sid) or custom or ai or preview[:40] or "(leer)")
        sessions.append((mtime, cwd, sid, tokens, name,
                         clean(m.get("model") or model), preview, clean(m.get("engine") or "claude")))

save_cache()

# nano-Sessions (~/.nano_claude/sessions/*.json) nur in der Gesamtliste; sid = Dateiname
claude_sids = {x[2] for x in sessions}
ndir = os.path.expanduser("~/.nano_claude/sessions")
here_cwd = ""
if only:   # "nur dieses Verzeichnis": Bucket-Name -> echtes cwd der Nano-Sessions vergleichen
    here_cwd = os.path.basename(only.rstrip("/"))
if os.path.isdir(ndir):
    for fn in os.listdir(ndir):
        if not fn.endswith(".json") or fn.startswith("_") or fn == "autosave_latest.json":
            continue
        if fn.startswith("cc-") and fn[3:-5] in claude_sids:
            continue            # dieselbe Session steht schon als Claude-Eintrag (Harness aus .clau-session-meta)
        npath = os.path.join(ndir, fn)
        data = load_json(npath)
        msgs = data.get("messages") or []
        if not msgs:
            continue
        if only and (not data.get("cwd") or here_cwd not in (re.sub(r"[^a-zA-Z0-9]", "-", data["cwd"]), data["cwd"].replace("/", "-"))):
            continue
        preview = ""
        for m in msgs:
            if m.get("role") == "user":
                t = clean(first_text(m))
                if t and not t.startswith("<"):
                    preview = t[:80]
                    break
        tokens = int(len(json.dumps(msgs, ensure_ascii=False)) / CHARS_PER_TOKEN) + OVERHEAD_TOKENS
        name = "[" + os.environ.get("CLAU_NANO_NAME", "nano") + "] " + clean(data.get("title") or preview[:40] or fn)
        try:
            nm = os.path.getmtime(npath)
        except Exception:
            continue
        sessions.append((nm, clean(data.get("cwd") or "(nano)"), fn, tokens, name, "", preview, "nano"))

# pi / atomic (gleiches Dateiformat: <agentdir>/sessions/<cwd>/<zeit>_<id>.jsonl) und opencode (SQLite)
def _foreign_ok(cwd):
    return (not only) or (cwd and os.path.basename(only.rstrip("/\\")) in (re.sub(r"[^a-zA-Z0-9]", "-", cwd), cwd.replace("/", "-")))

home = os.path.expanduser("~")
data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")
for label, base in (("pi", os.environ.get("CLAU_PI_HOME") or os.path.join(data_home, "clau/pi")),
                    ("atomic", os.environ.get("CLAU_ATOMIC_HOME") or os.path.join(data_home, "clau/atomic"))):
    sdir = os.path.join(base, "agent", "sessions")
    if not os.path.isdir(sdir):
        continue
    for sub in os.listdir(sdir):
        d1 = os.path.join(sdir, sub)
        if not os.path.isdir(d1):
            continue
        for fn in os.listdir(d1):
            if not fn.endswith(".jsonl"):
                continue
            path = os.path.join(d1, fn)
            cwd, name, model, preview, chars = "", "", "", "", 0
            try:
                with open(path) as f:
                    for line in f:
                        try:
                            d = json.loads(line)
                        except Exception:
                            continue
                        t = d.get("type")
                        if t == "session":
                            cwd = d.get("cwd") or cwd
                        elif t == "model_change" and d.get("modelId"):
                            model = "owl:" + str(d["modelId"])
                        elif t == "session_info" and d.get("name"):
                            name = d["name"]
                        elif t == "message":
                            msg = d.get("message") or {}
                            if msg.get("role") == "system":
                                continue
                            chars += len(json.dumps(msg.get("content"), ensure_ascii=False))
                            if not preview and msg.get("role") == "user":
                                c = msg.get("content")
                                tx = c if isinstance(c, str) else first_text({"content": c})
                                tx = clean(tx)
                                if tx and not tx.startswith("<"):
                                    preview = tx[:80]
                mt = os.path.getmtime(path)
            except Exception:
                continue
            if not _foreign_ok(cwd):
                continue
            sessions.append((mt, cwd or "(" + label + ")", label + ":" + path,
                             int(chars / CHARS_PER_TOKEN) + OVERHEAD_TOKENS if chars else 0,
                             clean(name or preview[:40] or "(leer)"), model, preview, label))

ocdb = os.path.join(data_home, "opencode", "opencode.db")
if os.path.isfile(ocdb):
    try:
        import sqlite3
        con = sqlite3.connect("file:" + ocdb + "?mode=ro", uri=True, timeout=2)
        for sid_, dir_, title_, upd, tin, tout in con.execute(
                "select id, directory, title, time_updated, tokens_input, tokens_output from session where parent_id is null"):
            if not _foreign_ok(dir_):
                continue
            mt = (upd or 0) / 1000.0 if (upd or 0) > 1e11 else float(upd or 0)
            sessions.append((mt, dir_ or "(opencode)", "oc:" + sid_, int((tin or 0) + (tout or 0)),
                             clean(title_ or "(leer)"), "", "", "opencode"))
        con.close()
    except Exception:
        pass

sessions.sort(key=lambda s: s[0], reverse=True)
scan_json = os.environ.get("CLAU_SCAN_JSON") == "1"
for mtime, cwd, sid, tokens, name, model, preview, harness in sessions:
    mstr = time.strftime("%d.%m.%Y %H:%M", time.localtime(mtime))
    if scan_json:
        print(json.dumps({"mtime": mstr, "epoch": int(mtime), "cwd": cwd, "sid": sid,
                          "tokens": tokens, "name": name, "model": model, "preview": preview, "harness": harness},
                         ensure_ascii=False))
    else:
        print(SEP.join([mstr, cwd, sid, str(tokens), name, model, preview, str(int(mtime)), harness]))
PYEOF
}

_all_sessions_scan() { _sessions_scan ""; }
_here_sessions_scan() { _sessions_scan "$(_claude_projects_dir)/$(_project_hash_for)"; }

# ── Sessions in tmux ─────────────────────────────────────────────────────────
# Eine Session läuft in tmux, wenn sie fixiert ist (.clau-session-meta.json →
# "tmux": true) oder CLAU_TMUX=1 beim Anlegen galt. tmux-Sitzung "clau-<id8>":
# überlebt Terminal-Abstürze; stürzt Claude Code selbst ab, bleibt das Fenster
# offen und bietet Fortsetzen an. Läuft sie schon, wird nur angehängt.
_tmux_name() {
  local s="${1#cc-}"
  s="${s//[^A-Za-z0-9_-]/_}"
  # Sitzungen aus früheren Versionen hießen clau-cc-xxxxx
  if [[ "$s" != "$1" ]] && tmux has-session -t "=clau-${1:0:8}" 2>/dev/null; then echo "clau-${1:0:8}"; else echo "clau-${s:0:8}"; fi
}
_tmux_running() { _have tmux && tmux has-session -t "=$(_tmux_name "$1")" 2>/dev/null; }

_session_tmux_get() {
  if _is_windows; then return 1; fi
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  [[ -f "$bdir/.clau-session-meta.json" ]] || return 1
  # neue ${CLAU_NANO_NAME}-Sessions: gemerkt unter der ID, gelistet als cc-<id>.json
  python3 -c 'import json,re,sys
d = json.load(open(sys.argv[1])); k = sys.argv[2]
e = d[k] if k in d else d.get(re.sub(r"^cc-|\.json$", "", k))
sys.exit(0 if (e or {}).get("tmux") else 1)' \
    "$bdir/.clau-session-meta.json" "$1" 2>/dev/null
}

# ── Tools/MCP nur für EINE Session ───────────────────────────────────────────
# Überschreibt die Verzeichnis-Einstellung (.clau.conf) für diese Session; gespeichert in .clau-session-meta.json.
SESSION_TOOL_VARS=(CLAU_OWL_TOOLS CLAU_PAPERLESS CLAU_SOLIDCRAFT CLAU_PICOGK
  CLAU_PI_SUB CLAU_PI_SUB_MODEL CLAU_PI_SUB_MAX CLAU_GITEA_PROJECT
  CLAU_ROLLE_SUBAGENT_MODELL CLAU_ROLLE_SUBAGENT_EFFORT)
SESSION_TOOLS_SCOPE=""

_session_sub_label() {  # $1 = sid: Anzeige der Sitzungs-Überschreibung für Subagenten
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  python3 -c '
import json, sys
try: t = (json.load(open(sys.argv[1])).get(sys.argv[2]) or {}).get("tools") or {}
except Exception: t = {}
m, e = t.get("CLAU_ROLLE_SUBAGENT_MODELL"), t.get("CLAU_ROLLE_SUBAGENT_EFFORT")
print(" ".join(x for x in (m, e) if x) or "wie Ordner/Rechner")' "$bdir/.clau-session-meta.json" "$1" 2>/dev/null || echo "wie Ordner/Rechner"
}

_session_tools_has() {  # $1 = sid
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  [[ -f "$bdir/.clau-session-meta.json" ]] || return 1
  python3 -c 'import json,sys; sys.exit(0 if (json.load(open(sys.argv[1])).get(sys.argv[2]) or {}).get("tools") else 1)' \
    "$bdir/.clau-session-meta.json" "$1" 2>/dev/null
}

# Überschreibungen der Session in die aktuellen Variablen übernehmen (kein Eintrag = Verzeichnis-Einstellung bleibt)
_session_tools_apply() {  # $1 = sid
  _session_tools_has "$1" || return 0
  local bdir line; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  while IFS= read -r line; do
    [[ "$line" == CLAU_*=* ]] || continue
    local k="${line%%=*}" v="${line#*=}" ok=0 x
    for x in "${SESSION_TOOL_VARS[@]}"; do [[ "$x" == "$k" ]] && ok=1; done
    [[ "$k" == CLAU_ROLLE_* && -z "$v" ]] && continue   # leer = Ordner-/globale Einstellung bleibt
    [[ "$ok" -eq 1 ]] && printf -v "$k" '%s' "$v"
  done < <(python3 -c '
import json, sys
t = (json.load(open(sys.argv[1])).get(sys.argv[2]) or {}).get("tools") or {}
for k, v in t.items():
    print(k + "=" + " ".join(str(v).splitlines()))' "$bdir/.clau-session-meta.json" "$1" 2>/dev/null)
}

_session_tools_save() {  # $1 = sid; speichert die aktuellen Werte als Überschreibung
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  mkdir -p "$bdir" 2>/dev/null || return 0
  local pairs=() v
  for v in "${SESSION_TOOL_VARS[@]}"; do pairs+=("$v=${!v-}"); done
  python3 - "$bdir/.clau-session-meta.json" "$1" "${pairs[@]}" <<'PY' 2>/dev/null || true
import json, sys
path, sid, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
try:
    d = json.load(open(path))
except Exception:
    d = {}
d.setdefault(sid, {})["tools"] = dict(p.split("=", 1) for p in pairs)
json.dump(d, open(path, "w"), indent=1)
PY
}

_session_tools_clear() {  # $1 = sid
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  [[ -f "$bdir/.clau-session-meta.json" ]] || return 0
  python3 - "$bdir/.clau-session-meta.json" "$1" <<'PY' 2>/dev/null || true
import json, sys
path, sid = sys.argv[1], sys.argv[2]
d = json.load(open(path))
d.get(sid, {}).pop("tools", None)
json.dump(d, open(path, "w"), indent=1)
PY
}

_session_tmux_set() {  # $1 = sid, $2 = 1|0
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  mkdir -p "$bdir" 2>/dev/null || return 0
  python3 - "$bdir/.clau-session-meta.json" "$1" "$2" <<'PY' 2>/dev/null || true
import json, sys
path, sid, on = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
try:
    d = json.load(open(path))
except Exception:
    d = {}
e = d.setdefault(sid, {})
if on:
    e["tmux"] = True
else:
    e.pop("tmux", None)
json.dump(d, open(path, "w"), indent=1)
PY
}

# Startet bzw. hängt die Session in tmux an (kehrt nur zurück, wenn tmux nicht
# geht -- dann läuft die Session normal weiter). $1 = new|resume, $2 = sid, $3 = Name
# Anzeigename zu einer tmux-Sitzung. Gelesen, nie ausgeführt.
_tmux_display_name() {
  local f="${XDG_CACHE_HOME:-$HOME/.cache}/clau/tmux/$1.name" n=""
  [[ -r "$f" ]] && IFS= read -r n < "$f"
  # Ohne eigenen Namen: den Titel nehmen, den du in Claude Code vergeben hast (/rename)
  [[ -n "$n" ]] || n="$(python3 "$CLAU_DIR/clau_fortschritt.py" titel "$1" 2>/dev/null || true)"
  [[ -z "$n" ]] || _name_sauber "$n"
}
_tmux_wrap() {
  local action="$1" sid="$2" name="${3:-}"
  [[ -z "${TMUX:-}" || "${CLAU_SPAWN_DETACH:-0}" == "1" ]] || return 1   # schon in tmux → normal starten (außer --spawn)
  _ensure_tmux || { echo "tmux nicht verfügbar — starte ohne tmux." >&2; return 1; }
  local tn; tn="$(_tmux_name "$sid")"
  if tmux has-session -t "=$tn" 2>/dev/null; then
    echo "Session läuft schon in tmux ($tn) — hänge mich an. Loslösen: Strg-b d"
    sleep 1
    exec tmux attach -t "=$tn"
  fi
  local dir="${XDG_CACHE_HOME:-$HOME/.cache}/clau/tmux"
  mkdir -p "$dir"
  local script="$dir/$tn.sh" self; self="$(readlink -f "$0")"
  {
    echo "#!/usr/bin/env bash"
    printf 'cd %q || exit 1
' "$PWD"
    local v
    for v in CLI_MODEL_OVERRIDE CLI_BACKEND_OVERRIDE; do
      [[ -n "${!v:-}" ]] && printf 'export CLAU_TMUX_%s=%q
' "$v" "${!v}"
    done
    [[ -z "${_START_PROMPT:-}" ]] || printf 'export CLAU_TMUX_START_PROMPT=%q\n' "$_START_PROMPT"
    [[ -z "${EFFORT_LEVEL:-}" ]] || printf 'export CLAU_TMUX_EFFORT=%q\n' "$EFFORT_LEVEL"
    [[ -z "${_SPAWN_TOOLS:-}" ]] || printf 'export CLAU_TMUX_TOOLS=%q\n' "$_SPAWN_TOOLS"
    [[ -z "${_SHOT_URL:-}" ]] || printf 'export CLAU_TMUX_SHOT_URL=%q\n' "$_SHOT_URL"
    if [[ -n "${_BUDGET_TOKENS:-}${_BUDGET_USD:-}" ]]; then      # Verbrauchsgrenze: QuiteQue setzt sie durch (X-Budget-*-Header über den Proxy)
      printf 'export CLAU_TMUX_BUDGET_TOKENS=%q CLAU_TMUX_BUDGET_USD=%q CLAU_TMUX_BUDGET_ID=%q\n' "${_BUDGET_TOKENS:-}" "${_BUDGET_USD:-}" "clau-${sid:0:8}"
    fi
    if [[ "${_SANDBOX:-0}" == "1" ]]; then     # --sandbox: der ganze Lauf geht durch sandbox.py (systemd-run, eigener Benutzer)
      local _sbo=(run --ordner "$PWD" --id8 "${sid:0:8}")
      [[ -z "${_SB_MEM:-}" ]] || _sbo+=(--speicher "$_SB_MEM"); [[ -z "${_SB_CPU:-}" ]] || _sbo+=(--cpu "$_SB_CPU")
      [[ -z "${_SB_ZEIT:-}" ]] || _sbo+=(--zeit "$_SB_ZEIT"); [[ -z "${_SB_TURNS:-}" ]] || _sbo+=(--max-turns "$_SB_TURNS")
      [[ -z "${_SB_ERLAUBT:-}" ]] || _sbo+=(--erlaubt "$_SB_ERLAUBT"); [[ -z "${_SB_USER:-}" ]] || _sbo+=(--benutzer "$_SB_USER")
      # Die Konfiguration unter ~/.config/clau ist in der Sandbox unsichtbar: Adresse der Middleware und Benutzerkennung gehen ausdrücklich mit
      printf 'export OWL_BASE_URL=%q CLAU_USER_TAG=%q\n' "$OWL_BASE_URL" "${CLAU_USER_TAG:-$(whoami)}"
      printf 'runner=(python3 %q' "$CLAU_DIR/sandbox.py"; printf ' %q' "${_sbo[@]}"; printf ' --)\n'
    else
      echo 'runner=()'
    fi
    # Denktiefe des Masters (OWL_REASONING_EFFORT/OWL_THINKING) nicht an den Sub vererben: sonst schaltet z. B. low das Denken
    # aller Subagenten ab. Der Sub bekommt seine Stufe über --effort (Anfrage output_config.effort → Proxy).
    [[ "${CLAU_SPAWN_DETACH:-0}" != "1" ]] || echo 'unset OWL_REASONING_EFFORT OWL_THINKING'
    [[ "${CLAU_SPAWN_DETACH:-0}" != "1" ]] || printf 'export CLAU_SPAWN_SID=%q\n' "$sid"
    [[ "${CLAU_SPAWN_DETACH:-0}" != "1" || "${_SANDBOX:-0}" == "1" ]] || echo 'export CLAU_SPAWN_NOTIFY=1'   # Meldehooks; in der Sandbox ist tmux nicht erreichbar
    [[ -z "${_A2A_NAME:-}" ]] || printf 'export CLAU_A2A_NAME=%q CLAU_A2A_MODELL=%q\n' "$_A2A_NAME" "${_A2A_MODELL:-}"
    [[ -z "${_STUFEN_JOB:-}" ]] || printf 'export CLAU_STUFEN_JOB=%q\n' "$_STUFEN_JOB"
    [[ "${_KOMPAKT:-0}" != "1" ]] || printf 'export CLAU_KOMPAKT=1\n'
    [[ "${_FORGE:-0}" != "1" ]] || printf 'export CLAU_FORGE=1\n'
    [[ "${_SPARSAM:-0}" != "1" ]] || printf 'export CLAU_SPARSAM=1 CLAU_SPARSAM_FENSTER=%q\n' "${_SPARSAM_FENSTER:-97000}"
    printf 'action=%q; sid=%q; name=%q; self=%q
' "$action" "$sid" "$name" "$self"
    cat <<'TMUXLOOP'
while true; do
  "${runner[@]}" bash "$self" --tmux-inner "$action" "$sid" "$name"
  rc=$?
  action=resume
  # Sauber beendet (exit/quit, Exit 0): Fenster direkt schließen. Nur bei Absturz fragen, ob fortgesetzt werden soll.
  [[ "$rc" -eq 0 ]] && break
  echo
  printf '── Claude Code beendet (Exit %s). Enter = Session "%s" wieder fortsetzen, q = Fenster schließen\n' "$rc" "${name:-$sid}"
  # Abgekoppelter Sub (--spawn): niemand drückt Enter → nach CLAU_SPAWN_ENDE_WARTEN Sekunden (Standard 120) Fenster schließen,
  # sonst bliebe die tote Sitzung als "fehler" für immer im Panel. Der Wächter hat den Abbruch dem Master schon gemeldet.
  if [[ -n "${CLAU_SPAWN_SID:-}" && "${CLAU_SPAWN_ENDE_WARTEN:-120}" =~ ^[0-9]+$ ]]; then
    read -r -t "${CLAU_SPAWN_ENDE_WARTEN:-120}" a || break
  else
    read -r a || break
  fi
  [[ "$a" == q || "$a" == Q ]] && break
done
TMUXLOOP
  } > "$script"
  chmod +x "$script"
  printf '%s\n' "$(_name_sauber "$name")" > "$dir/$tn.name"
  echo "Starte in tmux ($tn). Loslösen: Strg-b d — wieder ran: clau → Session wählen (oder tmux attach -t $tn)"
  if [[ "${CLAU_SPAWN_DETACH:-0}" == "1" ]]; then   # --spawn: abgekoppelt starten, nicht anhängen
    env -u TMUX tmux new-session -d -s "$tn" -x 200 -y 50 -c "$PWD" "bash $(printf %q "$script")"
    return $?
  fi
  sleep 1
  exec tmux new-session -s "$tn" -c "$PWD" "bash $(printf %q "$script")"
}

# ── clau --spawn: Subagenten-Sitzung in tmux starten, fertig bei clau angemeldet ──
# clau --spawn --name N [-m MODELL] [--effort low|medium|high|max] [-f ORDNER] (-p TEXT | --prompt-file DATEI | --agent NAME)
#   --agent NAME → Auftrag "Lies subagenten/subagent_NAME.md und führe tracker/auftraege/NAME-<neuester>.md aus"
# tmux-Name clau-<id8>, in tmux fixiert, Modell gemerkt → erscheint in der Sitzungsliste mit ⧉ und Modell.
# Läuft der Aufrufer in einem normalen Terminal (kein tmux), ist der Master der nächste claude-Prozess im Prozessbaum.
# Er trägt sich als "clau-pid<PID>" ein; das Panel zeigt ihn als eigene Zeile und rückt seine Subs darunter ein.
_terminal_master_name() {
  [[ -r /proc/$$/status ]] || return 0
  local p="$$" i pp
  for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
    pp="$(sed -n 's/^PPid:[[:space:]]*//p' "/proc/$p/status" 2>/dev/null)"
    [[ "$pp" =~ ^[0-9]+$ && "$pp" -gt 1 ]] || return 0
    if [[ "$(cat "/proc/$pp/comm" 2>/dev/null)" == "claude" ]]; then echo "clau-pid$pp"; return 0; fi
    p="$pp"
  done
}

_spawn_cmd() {
  local name="" model="" effort="" dir="$PWD" prompt="" pfile="" agent="" dir_explicit=0 tools="" sparsam=0 sparsam_fenster="" kompakt=0 forge=0 eltern="" stufen_plan="" stufen_job="" stufen_stufe="" stufen_master=""
  local budget_t="" budget_u="" shot=0 shot_max="" slot_warten="" persona=""
  local sandbox=0 preset="" sb_mem="" sb_cpu="" sb_zeit="" sb_turns="" sb_erlaubt="" sb_user=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --budget-tokens) budget_t="${2:-}"; shift 2 ;;
      --budget-usd) budget_u="${2:-}"; shift 2 ;;
      --persona) persona="${2:-}"; shift 2 ;;
      --slot-warten) slot_warten=30; if [[ "${2:-}" =~ ^[0-9]+$ ]]; then slot_warten="$2"; shift; fi; shift ;;
      --screenshot) shot=1; shift ;;
      --screenshot-max) shot=1; shot_max="${2:-}"; shift 2 ;;
      --sandbox) sandbox=1; shift ;;
      --sandbox-mem) sb_mem="${2:-}"; shift 2 ;;
      --sandbox-cpu) sb_cpu="${2:-}"; shift 2 ;;
      --sandbox-zeit) sb_zeit="${2:-}"; shift 2 ;;
      --max-turns) sb_turns="${2:-}"; shift 2 ;;
      --sandbox-erlaubt) sb_erlaubt="${2:-}"; shift 2 ;;
      --sandbox-user) sb_user="${2:-}"; shift 2 ;;
      --preset) preset="${2:-}"; shift 2 ;;
      --eltern) eltern="${2:-}"; shift 2 ;;
      --stufen) stufen_plan="${2:-}"; shift 2 ;;
      --stufen-job) stufen_job="${2:-}"; shift 2 ;;
      --stufen-stufe) stufen_stufe="${2:-}"; shift 2 ;;
      --stufen-master) stufen_master="${2:-}"; shift 2 ;;
      --kompakt) kompakt=1; shift ;;
      --forge) forge=1; shift ;;
      --sparsam) sparsam=1; if [[ "${2:-}" =~ ^[0-9]+$ ]]; then sparsam_fenster="$2"; shift; fi; shift ;;
      --name) name="${2:-}"; shift 2 ;;
      --tools) tools="${2:-}"; shift 2 ;;
      -m|--mdl|--model) model="${2:-}"; shift 2 ;;
      --effort) effort="${2:-}"; shift 2 ;;
      -f|--folder) dir="${2:-}"; dir_explicit=1; shift 2 ;;
      -p|--prompt) prompt="${2:-}"; shift 2 ;;
      --prompt-file) pfile="${2:-}"; shift 2 ;;
      --agent) agent="${2:-}"; shift 2 ;;
      *) echo "--spawn: unbekannte Option: $1" >&2; return 1 ;;
    esac
  done
  local rollen_prompt="" _pj="" _ph="" harness=claude
  if [[ -n "$preset" ]]; then              # Preset: Modell/Effort/Werkzeuge/Sandbox als Vorgabe (ausdrücklich Gesetztes geht vor)
    _pj="$(python3 "$CLAU_DIR/rollen.py" preset-json "$preset" 2>/dev/null)"
    [[ -n "$_pj" && "$_pj" != "{}" ]] || { echo "--spawn: kein Preset '$preset' (clau --rollen presets)" >&2; return 1; }
    local _pm _pe _pt _ps _pmem _pcpu _pzeit _pturns _pbt _pbu _psh _pshm
    { IFS= read -r _pm; IFS= read -r _pe; IFS= read -r _pt; IFS= read -r _ps; IFS= read -r _pmem; IFS= read -r _pcpu; IFS= read -r _pzeit; IFS= read -r _pturns; IFS= read -r _pbt; IFS= read -r _pbu; IFS= read -r _psh; IFS= read -r _pshm; } < <(python3 -c '
import json, sys
d = json.loads(sys.argv[1])
for k in ("modell", "effort", "tools", "sandbox", "sandbox_mem", "sandbox_cpu", "sandbox_zeit", "max_turns", "budget_tokens", "budget_usd", "screenshot", "screenshot_max"):
    print(d.get(k, ""))' "$_pj")
    [[ -n "$model" || -z "$_pm" ]] || model="$_pm"
    [[ -n "$effort" || -z "$_pe" ]] || effort="$_pe"
    [[ -n "$tools" || -z "$_pt" ]] || tools="$_pt"
    [[ "$_ps" != "ja" ]] || sandbox=1
    [[ -n "$sb_mem" || -z "$_pmem" ]] || sb_mem="$_pmem"; [[ -n "$sb_cpu" || -z "$_pcpu" ]] || sb_cpu="$_pcpu"
    [[ -n "$sb_zeit" || -z "$_pzeit" ]] || sb_zeit="$_pzeit"; [[ -n "$sb_turns" || -z "$_pturns" ]] || sb_turns="$_pturns"
    [[ -n "$budget_t" || -z "$_pbt" ]] || budget_t="$_pbt"; [[ -n "$budget_u" || -z "$_pbu" ]] || budget_u="$_pbu"
    [[ "$_psh" != "ja" ]] || shot=1; [[ -n "$shot_max" || -z "$_pshm" ]] || shot_max="$_pshm"
    # Rollen-Prompt des Presets (mehrzeilig, darum eigener Aufruf statt read-Zeile): gehört immer dazu, wie im MCP-Weg
    rollen_prompt="$(python3 -c '
import json, sys
print(json.loads(sys.argv[1]).get("prompt") or "")' "$_pj")"
    [[ -n "$persona" ]] || persona="$(python3 -c '
import json, sys
print(json.loads(sys.argv[1]).get("persona") or "")' "$_pj" 2>/dev/null || true)"
    _ph="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("harness") or "")' "$_pj" 2>/dev/null || true)"
  fi
  if ! _claude_an; then                    # ohne Plugin laufen Unteragenten mit pi; Claude-Presets bleiben zu
    [[ "$_ph" != claude ]] || { _claude_noetig "--spawn: Preset '$preset'" || echo "Oder auf pi umstellen: clau --rollen preset $preset harness=pi modell=owl:…" >&2; return 1; }
    [[ -z "$stufen_plan" ]] || { _claude_noetig "--spawn --stufen" || return 1; }
    [[ "$sandbox" != "1" && "$shot" != "1" && -z "$budget_t$budget_u" ]] \
      || { echo "--spawn: --sandbox, --screenshot und --budget-… gibt es nur mit dem Plugin claude (pi kann das nicht) – nicht gestartet." >&2; return 1; }
    harness=pi
  fi
  if [[ -n "$stufen_plan" ]]; then        # Stufenarbeit: stufen.py übernimmt (eine frische Sitzung je Stufe, Standard sonst AUS)
    [[ -r "$stufen_plan" ]] || { echo "--spawn: Plan nicht lesbar: $stufen_plan" >&2; return 1; }
    local -a _sx=(start "$stufen_plan" --name "${name:-stufen}" -f "$dir")
    [[ -z "$model" ]] || _sx+=(-m "$model"); [[ -z "$effort" ]] || _sx+=(--effort "$effort")
    local -a _ex=(); [[ "$sparsam" != "1" ]] || _ex+=(--sparsam ${sparsam_fenster:+"$sparsam_fenster"})
    [[ "$kompakt" != "1" ]] || _ex+=(--kompakt); [[ "$forge" != "1" ]] || _ex+=(--forge)
    [[ -z "$tools" ]] || _ex+=(--tools "$tools")
    [[ "${#_ex[@]}" -eq 0 ]] || _sx+=(--extra "${_ex[@]}")
    CLAU_STUFEN_CLAU="bash $(printf %q "$(readlink -f "${BASH_SOURCE[0]}")")" python3 "$CLAU_DIR/stufen.py" "${_sx[@]}"
    return $?
  fi
  [[ "$tools" =~ ^[A-Za-z0-9_,:.*-]*$ ]] || { echo "--spawn: --tools erwartet Werkzeugnamen mit Komma (z. B. Read,Glob,Grep)" >&2; return 1; }
  [[ -d "$dir" ]] || { echo "--spawn: Ordner fehlt: $dir" >&2; return 1; }
  dir="$(cd "$dir" && pwd)"
  [[ -z "$shot_max" || "$shot_max" =~ ^[0-9]+$ ]] || { echo "--spawn: --screenshot-max erwartet eine ganze Zahl" >&2; return 1; }
  [[ -z "$budget_t" || "$budget_t" =~ ^[0-9]+$ ]] || { echo "--spawn: --budget-tokens erwartet eine ganze Zahl" >&2; return 1; }
  [[ -z "$budget_u" || "$budget_u" =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "--spawn: --budget-usd erwartet eine Zahl (z. B. 5 oder 2.5)" >&2; return 1; }
  [[ "$effort" != "xhigh" ]] || effort="max"      # xhigh gilt als Alias für max
  case "$effort" in ""|low|medium|high|max) ;; *) echo "--spawn: --effort '$effort' ist nicht erlaubt – erlaubt sind low, medium, high, max (xhigh = max)" >&2; return 1 ;; esac
  if [[ -n "$pfile" ]]; then
    [[ -r "$pfile" ]] || { echo "--spawn: Datei nicht lesbar: $pfile" >&2; return 1; }
    prompt="$(cat "$pfile")"
  fi
  if [[ -n "$agent" ]]; then
    [[ "$agent" =~ ^[a-z0-9_]+$ ]] || { echo "--spawn: ungültiger Agentenname: $agent" >&2; return 1; }
    local afile="subagenten/subagent_$agent.md"
    [[ -f "$dir/$afile" ]] || afile="subagenten/kurz/$agent.md"   # Kurzfassungen für kleine Modelle
    [[ -f "$dir/$afile" ]] || { echo "--spawn: $dir/subagenten/subagent_$agent.md fehlt" >&2; return 1; }
    local auf; auf="$(ls -1 "$dir"/tracker/auftraege/"$agent"-*.md 2>/dev/null | sort | tail -n 1 || true)"
    prompt="Lies $afile und führe ${auf:+tracker/auftraege/$(basename "$auf") }aus. Nicht committen. Antworte auf Deutsch."
    [[ -n "$auf" ]] || prompt="Lies $afile und führe die Aufgabe aus. Nicht committen. Antworte auf Deutsch."
    [[ -n "$name" ]] || name="$agent"
    # Frontmatter-Standardwerte: nur anwenden, wenn die Option nicht explizit gesetzt wurde
    local fm_line fm_modell="" fm_effort="" fm_ordner="" fm_mcp="" fm_rechte=""
    fm_line="$(python3 -c '
import re, sys
txt = open(sys.argv[1], encoding="utf-8", errors="replace").read()
m = re.match(r"^---\n(.*?)\n---\n", txt, re.S)
d = {}
if m:
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            d[k.strip()] = v.strip()
print("|".join([d.get("modell",""), d.get("effort",""), d.get("ordner",""), d.get("mcp",""), d.get("rechte","")]))
' "$dir/$afile" 2>/dev/null)"
    IFS='|' read -r fm_modell fm_effort fm_ordner fm_mcp fm_rechte <<< "$fm_line"
    [[ -z "$model" && -n "$fm_modell" ]] && model="$fm_modell"
    [[ -z "$effort" && -n "$fm_effort" ]] && effort="$fm_effort"
    [[ "$dir_explicit" -eq 0 && -n "$fm_ordner" ]] && dir="$(cd "$fm_ordner" 2>/dev/null && pwd || echo "$dir")"
    [[ -n "$fm_rechte" ]] && prompt+=" (Rechte: $fm_rechte — nur $fm_rechte, nichts anderes.)"
    # mcp: pro Sitzung — Werkzeuge nur für diese eine Session aktivieren
    if [[ -n "$fm_mcp" ]]; then
      local _mcp_vars=()
      IFS=',' read -ra _mcp_list <<< "$fm_mcp"
      for _m in "${_mcp_list[@]}"; do
        case "$(echo "$_m" | tr -d ' ')" in
          paperless)   CLAU_PAPERLESS=1 ;;
          solidcraft)  CLAU_SOLIDCRAFT=1 ;;
          picogk)      CLAU_PICOGK=1 ;;
          pi_sub)      CLAU_PI_SUB=1 ;;
          gitea)       CLAU_GITEA_PROJECT=1 ;;
          spawn)       CLAU_SPAWN_MCP=1 ;;
        esac
      done
    fi
  fi
  [[ -n "$name" ]] || name="spawn"
  [[ -n "$prompt" ]] || { echo "--spawn: Auftrag fehlt (-p, --prompt-file oder --agent)" >&2; return 1; }
  [[ -z "$rollen_prompt" ]] || prompt="## Deine Rolle"$'\n'"$rollen_prompt"$'\n\n'"## Auftrag"$'\n'"$prompt"
  if [[ -n "$persona" ]]; then            # Persona-Modus: {REASON:<modus>} ganz an den Anfang (neuer Chat je Modus = jeder Spawn)
    local _pt; _pt="$(PYTHONPATH="$CLAU_DIR" python3 -c 'import rollen,sys; print(rollen.persona_tag(sys.argv[1]), end="")' "$persona" 2>/dev/null || true)"
    [[ -n "$_pt" ]] || { echo "--spawn: --persona '$persona' ungültig (nur Name wie 007, coder, house; ohne {REASON:…})" >&2; return 1; }
    # Kennt das Modell überhaupt Personas? (Feld reasoning in der QuiteQue-Liste) – sonst ist {REASON:…} nur Text und wirkt nicht
    local _pa; _pa="$(PYTHONPATH="$CLAU_DIR" python3 -c 'import modelle_live,sys; a,t=modelle_live.persona_tauglich(sys.argv[1]); print(a+"|"+t)' "${mdl:-$model}" 2>/dev/null || true)"
    case "$_pa" in
      nein\|*) echo "⚠ --spawn: --persona $persona wirkt hier NICHT: ${_pa#*|}. Es bleibt bei Text im Prompt (Persona-Modi gibt es z. B. bei 138, 186, 136, 137)." >&2 ;;
    esac
    prompt="${_pt}${prompt}"
  fi
  [[ "$sparsam" != "1" || "$harness" == pi ]] || prompt+=$'\n\n'"$(python3 "$CLAU_DIR/sparsam_mcp.py" text 2>/dev/null)"
  # Fortschritt: Aufgabenliste (TodoWrite) + Selbstmeldung; wird von --spawn-list angezeigt
  local self; self="$(readlink -f "${BASH_SOURCE[0]}")"
  # Der Fortschrittsauftrag verlangt TodoWrite und Bash. Ist die Werkzeugliste eingeschränkt (--tools) oder läuft der Lauf in der Sandbox
  # (dort landet die Meldung im eigenen HOME, das Panel sähe sie nie), bekommt das Modell ihn nicht – sonst sucht es vergeblich nach
  # fehlenden Werkzeugen und hängt in einer Schleife.
  if [[ "$harness" == pi ]]; then
    :   # TodoWrite & Co. gibt es bei pi nicht
  elif [[ "$sandbox" != "1" && ( -z "$tools" || ( ",$tools," == *,Bash,* && ",$tools," == *,TodoWrite,* ) ) ]]; then
    prompt+=$'\n\nFortschritt: Lege zuerst mit TodoWrite eine Aufgabenliste an und hake Punkte ab, sobald sie fertig sind. Melde nach jedem größeren Schritt per Bash: bash '"$(printf %q "$self")"' --fortschritt set <Prozent 0-100> "<kurzer Text>" (Prozent = deine ehrliche Schätzung der Gesamtaufgabe).'
  elif [[ -n "$tools" ]]; then
    prompt+=$'\n\nDeine Werkzeuge sind eingeschränkt auf: '"$tools"$'. Benutze nur diese und melde das Ergebnis als Antwort; versuche nicht, andere Werkzeuge zu finden oder dein eigenes Sitzungsprotokoll zu lesen.'
  fi
  # Modelle je Rolle: Standard für Arbeiter, wenn weder -m/--effort noch die Vorlage etwas sagen
  [[ -n "$model" ]] || model="$(_rolle subagent modell)"
  [[ -n "$effort" ]] || effort="$(_rolle subagent effort)"
  # Preset-Vorgabe (dieser Rechner): sind Subagenten-Presets angelegt, darf ein Arbeiter
  # nur ein Modell daraus nutzen — egal ob -m, Vorlage oder Rollen-Standard es sagt.
  local _erlaubt; _erlaubt="$(python3 "$CLAU_DIR/rollen.py" preset-modelle 2>/dev/null)"
  if [[ "$sandbox" == "1" ]]; then
    # Mit Sandbox ist jedes laufende owl-Modell erlaubt (die Sandbox ist die Absicherung) – geprüft wird live: gibt es es, Status OK?
    _erlaubt=""
    local _mn="$model"; [[ "$_mn" != owl:* && "$_mn" =~ ^[0-9]+$ ]] && _mn="owl:$_mn"
    if [[ "$_mn" == owl:* ]]; then
      local _pr; _pr="$(python3 -c '
import json, sys
sys.path.insert(0, sys.argv[1])
import modelle_live
r = modelle_live.pruefen(sys.argv[2])
print("ok" if r.get("ok") else "; ".join(r.get("hinweise") or ["unbekannt"]))' "$CLAU_DIR" "$_mn" 2>/dev/null)"
      [[ "$_pr" == "ok" ]] || { echo "--spawn: Modell $_mn ist nicht einsatzbereit: ${_pr:-Prüfung fehlgeschlagen} (clau --modelle --auch-offline)" >&2; return 1; }
    fi
    python3 "$CLAU_DIR/sandbox.py" pruefen >/dev/null 2>&1 || { python3 "$CLAU_DIR/sandbox.py" pruefen >&2; echo "--spawn: --sandbox nicht möglich – es wird nicht ohne Sandbox gestartet." >&2; return 1; }
  fi
  if [[ -n "$_erlaubt" ]]; then
    local _norm="$model"
    [[ "$_norm" == owl:* ]] || _norm="owl:$_norm"
    if ! grep -qxF -- "$_norm" <<< "$_erlaubt" && ! grep -qxF -- "$model" <<< "$_erlaubt"; then
      echo "--spawn: Modell '$model' ist nicht in den Subagenten-Presets dieses Rechners." >&2
      echo "Erlaubt (Menü s → 5 zum Ändern):" >&2
      sed 's/^/  /' <<< "$_erlaubt" >&2
      return 1
    fi
  fi
  if [[ "$harness" == pi ]]; then
    case "$model" in
      haiku|sonnet|opus|fable|claude-*) _claude_noetig "--spawn: Modell '$model' (Claude-Abo)" || return 1 ;;
    esac
    local nur_lesen=0
    if [[ -n "$tools" ]]; then
      [[ ",$tools," != *,Bash,* && ",$tools," != *,Write,* && ",$tools," != *,Edit,* ]] \
        || { echo "--spawn: eine Werkzeugauswahl mit Bash/Schreiben gibt es nur mit dem Plugin claude; bei pi nur nur-lesend (Read,Glob,Grep) oder alles." >&2; return 1; }
      nur_lesen=1
    fi
    [[ -n "$model" ]] || model="${CLAU_MODEL:-owl:222}"
    [[ "$model" == owl:* || "$model" == @* ]] || model="owl:$model"
    local _leer='{}'
    printf '%s' "$prompt" | python3 "$CLAU_DIR/clau_spawn_mcp.py" --pi-starten "$dir" "$name" "$model" "$nur_lesen" "${_pj:-$_leer}"
    return $?
  fi
  [[ -z "$model" ]] || normalize_model_name "$model"
  local mdl="${CLI_MODEL_OVERRIDE:-}"
  # Ordner-Vertrauensfrage von Claude Code vorab bestätigen (sonst wartet die Sitzung auf einen Tastendruck)
  python3 - "$dir" <<'PY' 2>/dev/null || true
import json, os, sys
p = os.path.expanduser("~/.claude.json")
if os.path.exists(p):
    d = json.load(open(p))
    d.setdefault("projects", {}).setdefault(sys.argv[1], {})["hasTrustDialogAccepted"] = True
    json.dump(d, open(p, "w"), indent=2)
PY
  cd "$dir" || return 1
  local sid; sid="$(cat /proc/sys/kernel/random/uuid 2>/dev/null || python3 -c 'import uuid;print(uuid.uuid4())')"
  [[ -z "$effort" ]] || EFFORT_LEVEL="$effort"
  # Screenshot-Werkzeug (--screenshot): läuft hier auf dem Rechner, nicht in der Sandbox; der Subagent erreicht es per MCP über 127.0.0.1
  _SHOT_URL=""
  if [[ "$shot" == "1" ]]; then
    local _vm="$model"; [[ "$_vm" =~ ^[0-9]+$ ]] && _vm="owl:$_vm"
    local _vz; _vz="$(python3 "$CLAU_DIR/screenshot_dienst.py" vision "$_vm" 2>/dev/null || echo unbekannt)"
    if [[ "$_vz" == "nein" ]]; then
      echo "Hinweis: Modell $_vm meldet keine Bild-Fähigkeit (vision) – das Screenshot-Werkzeug wird nicht angeboten." >&2
    else
      local _sp; _sp="$(python3 "$CLAU_DIR/screenshot_dienst.py" pruefen 2>&1)" || { echo "--spawn: --screenshot nicht möglich: $_sp" >&2; return 1; }
      _SHOT_URL="$(python3 "$CLAU_DIR/screenshot_dienst.py" start "clau-${sid:0:8}" "$dir" --max "${shot_max:-0}")" || { echo "--spawn: Screenshot-Dienst startete nicht" >&2; return 1; }
      if [[ "${shot_max:-0}" == "0" ]]; then
        prompt+=$'\n\nDu hast das Werkzeug screenshot (mcp__screenshot__screenshot): es rendert eine HTML-Datei aus deinem Arbeitsordner (Parameter pfad relativ zum Arbeitsordner, optional warte_ms, breite, hoehe) und zeigt dir das Bild. Sieh dir dein Ergebnis damit an und bessere nach. Du kannst es so oft nutzen, wie du willst.'
      else
        prompt+=$'\n\nDu hast das Werkzeug screenshot (mcp__screenshot__screenshot): es rendert eine HTML-Datei aus deinem Arbeitsordner (Parameter pfad relativ zum Arbeitsordner, optional warte_ms, breite, hoehe) und zeigt dir das Bild. Sieh dir dein Ergebnis damit an und bessere nach. Aufrufe sind auf '"${shot_max}"$' begrenzt.'
      fi
    fi
  fi
  _START_PROMPT="$prompt"
  _SPAWN_TOOLS="$tools"
  _BUDGET_TOKENS="$budget_t"; _BUDGET_USD="$budget_u"
  _SANDBOX="$sandbox"; _SB_MEM="$sb_mem"; _SB_CPU="$sb_cpu"; _SB_ZEIT="$sb_zeit"; _SB_TURNS="$sb_turns"; _SB_ERLAUBT="$sb_erlaubt"; _SB_USER="$sb_user"
  _A2A_NAME="${name//[^A-Za-z0-9_-]/_}"; _A2A_NAME="${_A2A_NAME:0:40}"; _A2A_MODELL="${mdl:-$model}"
  _STUFEN_JOB="$stufen_job"
  _SPARSAM="$sparsam"; _SPARSAM_FENSTER="${sparsam_fenster:-97000}"
  # QuiteQue-Schalter (:cc / :forge) gelten nur für owl-Modelle, bei allen anderen Modellen wirkungslos
  _KOMPAKT=0; _FORGE=0
  if [[ "${mdl:-$model}" == owl:* ]]; then _KOMPAKT="$kompakt"; _FORGE="$forge"; fi
  # Ein-Slot-Regel (Preset-Feld slots oder Modellvorgabe): voll → abbrechen bzw. mit --slot-warten einreihen
  python3 "$CLAU_DIR/spawn_slots.py" nehmen "${mdl:-$model}" "$(_tmux_name "$sid")" ${preset:+--preset "$preset"} ${slot_warten:+--warten "$slot_warten"} >&2 \
    || { echo "--spawn: nicht gestartet (kein freier Platz für dieses Modell)" >&2; return 1; }
  CLAU_SPAWN_DETACH=1 _tmux_wrap new "$sid" "$name" >/dev/null || { echo "--spawn: tmux-Start fehlgeschlagen" >&2; return 1; }
  _session_tmux_set "$sid" 1
  # Wer hat diesen Subagenten gestartet? → tmux-Sitzung des Aufrufers (für die Baumanzeige im Panel)
  local _tn _el="$eltern" _edir="${XDG_CACHE_HOME:-$HOME/.cache}/clau/tmux"
  _tn="$(_tmux_name "$sid")"
  if [[ -z "$_el" && -n "${TMUX_PANE:-}" ]]; then _el="$(tmux display-message -p -t "$TMUX_PANE" '#S' 2>/dev/null || true)"; fi
  if [[ -z "$_el" ]]; then _el="${CLAU_ELTERN:-}"; fi
  if [[ -z "$_el" ]]; then _el="$(_terminal_master_name)"; fi        # Master im normalen Terminal (ohne tmux)
  if [[ "$_el" =~ ^clau-[A-Za-z0-9_-]+$ && "$_el" != "$_tn" ]]; then printf '%s\n' "$_el" > "$_edir/$_tn.eltern"; fi
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  python3 - "$bdir/.clau-session-meta.json" "$sid" "$mdl" <<'PY' 2>/dev/null || true
import fcntl, json, sys, time
path, sid, model = sys.argv[1:4]
with open(path + ".lock", "w") as lk:
    fcntl.flock(lk, fcntl.LOCK_EX)
    try:
        d = json.load(open(path))
    except Exception:
        d = {}
    e = d.setdefault(sid, {})
    e.update(engine="claude", tmux=True, t=int(time.time()))
    if model:
        e["model"] = model
    json.dump(d, open(path, "w"), indent=1)
PY
  # mcp: aus der Vorlage → Werkzeuge nur für diese eine Sitzung (Verzeichnis bleibt unverändert)
  [[ -n "${fm_mcp:-}" ]] && _session_tools_save "$sid"
  # Schleifenwächter: hält die Sitzung an, wenn derselbe Aufruf CLAU_SCHLEIFE_STOPP-mal (Standard 15) in Folge kommt
  if [[ "${CLAU_SCHLEIFE_STOPP:-15}" != "0" ]]; then
    ( setsid nohup python3 "$CLAU_DIR/spawn_waechter.py" "$_tn" >/dev/null 2>&1 & ) 2>/dev/null || true
  fi
  echo "✓ Gestartet: $name"
  echo "  Session: $sid"
  echo "  tmux:    clau-${sid:0:8}   →  tmux attach -t clau-${sid:0:8}"
}

# Sekunden → "45s", "12m", "3h05m", "2d04h" (Panel-Spalte Zeit)
_panel_dauer() {
  local s="${1:-0}"
  if (( s < 60 )); then printf '%ds' "$s"
  elif (( s < 3600 )); then printf '%dm' $(( s / 60 ))
  elif (( s < 86400 )); then printf '%dh%02dm' $(( s / 3600 )) $(( s % 3600 / 60 ))
  else printf '%dd%02dh' $(( s / 86400 )) $(( s % 86400 / 3600 )); fi
}

# Panel: laufende clau-Sitzungen (alle Ordner) mit Status, Modell, Ordner und Fortschritt, alle 3 s neu.
# 1-9 = Sitzung öffnen (in tmux: umschalten, sonst anhängen; Loslösen Strg-b d), r = neu laden, q = zurück.
# Panel-Taste x<Nr>: beendet genau diese tmux-Sitzung (wie --spawn-stop) – nie die, in der das Panel selbst läuft.
_panel_kick() {
  local tn="${1:-}" eigene=""
  [[ "$tn" =~ ^clau-[A-Za-z0-9_-]+$ ]] || { echo "keine clau-Sitzung: $tn"; return 1; }
  [[ -z "${TMUX:-}" ]] || eigene="$(tmux display-message -p '#S' 2>/dev/null)"
  if [[ -n "$eigene" && "$tn" == "$eigene" ]]; then
    echo "$tn ist die Sitzung, in der dieses Panel läuft – nicht beendet."
    return 1
  fi
  if tmux kill-session -t "=$tn" 2>/dev/null; then echo "✓ beendet: $tn"; else echo "konnte $tn nicht beenden"; return 1; fi
}

# Panel-Taste x<Nr>: beendet einen Master mit allen seinen Subagenten (erst die Subs, dann den Master). Ist die Sitzung des Panels
# selbst dabei, wird nichts beendet.
_panel_kick_gruppe() {
  local eigene="" t
  [[ -z "${TMUX:-}" ]] || eigene="$(tmux display-message -p '#S' 2>/dev/null)"
  for t in "$@"; do
    [[ "$t" =~ ^clau-[A-Za-z0-9_-]+$ ]] || { echo "keine clau-Sitzung: $t"; return 1; }
    if [[ -n "$eigene" && "$t" == "$eigene" ]]; then echo "$t ist die Sitzung, in der dieses Panel läuft – nichts beendet."; return 1; fi
  done
  local ok=0 n=$#
  for (( i=$#; i>=1; i-- )); do   # rückwärts: Subs zuerst (Master steht an erster Stelle)
    tmux kill-session -t "=${!i}" 2>/dev/null && ok=$((ok+1))
  done
  if [[ "$ok" -eq "$n" ]]; then echo "✓ beendet: $1${2:+ (+ $((n-1)) Sub)}"; else echo "beendet: $ok von $n Sitzungen"; return 1; fi
}

choose_panel() {
  # ohne tmux zeigt das Panel nur die Läufe ohne tmux (Headless, Plugin-Agenten, Terminal)
  local mit_tmux=1; _have tmux || mit_tmux=0
  # Spaltenbreiten zählen Zeichen, nicht Bytes (sonst werden ┖ ▶ ↻ in Namen/Phase falsch abgeschnitten)
  [[ "$(locale charmap 2>/dev/null)" == UTF-8 ]] || export LC_CTYPE=C.UTF-8
  local -a sess=(); local tn st d k i row mdl fort nm ph frame nl=$'\n' el=$'\033[K'
  # Eigener Bildschirmpuffer, Cursor aus; das Bild wird erst komplett aufgebaut und dann in einem Rutsch
  # über das alte gezeichnet (Zeilenende löschen statt Bildschirm leeren) → kein Flackern.
  local on=$'\033[?1049h\033[?25l' off=$'\033[?25h\033[?1049l'
  printf '%s' "$on"
  trap 'printf "%s" "$off"; trap - INT; return 0' INT
  local t0 wait panel_msg="" panel_msg_bis=0
  while true; do
    t0="${EPOCHREALTIME//[.,]/}"   # deutsches Gebietsschema: Komma statt Punkt
    sess=()
    [[ "$mit_tmux" -eq 1 ]] && mapfile -t sess < <(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep '^clau-' | sort || true)
    # Baumreihenfolge: Subagenten stehen unter der Master-Sitzung, die sie gestartet hat
    local -A tiefe=() prow=() letzt=() kinder=() balken=()
    if [[ "${#sess[@]}" -gt 0 ]]; then
      local _bn _bt _bl _bk; sess=()
      while IFS=$'\t' read -r _bn _bt _bl _bk; do [[ -n "$_bn" ]] && { sess+=("$_bn"); tiefe[$_bn]="$_bt"; letzt[$_bn]="$_bl"; kinder[$_bn]="$_bk"; }; done \
        < <(python3 "$CLAU_DIR/clau_fortschritt.py" baum $(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep '^clau-' | sort) 2>/dev/null || true)
      [[ "${#sess[@]}" -gt 0 ]] || mapfile -t sess < <(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep '^clau-' | sort || true)
    fi
    local -A state=() dirs=()
    while IFS='|' read -r tn st; do [[ -n "$tn" ]] && state[$tn]="$st"; done < <(_tmux_states "${sess[@]}")
    while IFS='|' read -r tn d; do [[ -n "$tn" ]] && dirs[$tn]="$d"; done < <(tmux list-panes -a -F '#{session_name}|#{pane_current_path}' 2>/dev/null | grep '^clau-' || true)
    # Laufzeit je Sitzung: seit Start; bei beendeten bis zur letzten Aktivität (tmux session_created/session_activity)
    local -A dauer=(); local _c _a _now="${EPOCHSECONDS:-$(date +%s)}"
    while IFS='|' read -r tn _c _a; do [[ -n "$tn" ]] && dauer[$tn]="$_c|$_a"; done \
      < <(tmux list-sessions -F '#{session_name}|#{session_created}|#{session_activity}' 2>/dev/null | grep '^clau-' || true)
    # Speicher je Sitzung (Claude-Prozess + Kinder) und Systemzeile (CPU, RAM, Swap)
    local -A ram=(); local pz_s pz_o pz_m pz_z pz_n sys=""
    while IFS=$'\t' read -r pz_s pz_o pz_m pz_z pz_n; do [[ -n "$pz_s" ]] && ram["clau-$pz_s"]="$pz_m"; done \
      < <([[ "${#sess[@]}" -gt 0 ]] && python3 "$CLAU_DIR/clau_proz.py" sitzungen "${sess[@]/#clau-/}" 2>/dev/null || true)
    sys="$(python3 "$CLAU_DIR/clau_proz.py" zeile 2>/dev/null || true)"
    frame="$(t clau.panel.header "$(date +%H:%M:%S)")${el}${nl}"
    [[ -n "$sys" ]] && frame+="  ${sys}${el}${nl}"
    # Tabelle: Rohdaten sammeln, clau_panel.py zeichnet sie (Masternummer links, Subs ohne Nummer mit durchgehender Baumlinie, Farben)
    i=0; local _sum=0 _sek _tab="" _tl=$'\t' mast=()
    local -A grp=() vpid=() oinfo=()
    local _cur="" _ohne _op
    local o_name o_mdl o_ram o_sek o_st o_dir
    _ohne="$(python3 "$CLAU_DIR/clau_proz.py" ohne-tmux 2>/dev/null || true)"      # Läufe ohne tmux, einmal je Bild
    while IFS=$'\t' read -r _op _zl; do [[ -n "$_op" ]] && oinfo[$_op]="$_op"$'\t'"$_zl"; done <<< "$_ohne"
    for tn in "${sess[@]}"; do
      i=$((i+1))
      if [[ "$tn" =~ ^clau-pid([0-9]+)$ ]]; then
        # Master im normalen Terminal: eigene Zeile ohne Nummer, seine Subs hängen darunter (nicht per Taste ansprechbar)
        local _vp="${BASH_REMATCH[1]}" _vi=""; vpid[$_vp]=1; _vi="${oinfo[$_vp]:-}"
        if [[ -n "$_vi" ]]; then
          IFS=$'\t' read -r _ _ o_name o_mdl o_ram o_sek o_st o_dir <<< "$_vi"
          [[ "$o_sek" =~ ^[0-9]+$ ]] && _sum=$(( _sum + o_sek ))
          _tab+="O${_tl}-${_tl}0${_tl}0${_tl}${o_st}${_tl}${o_name} (pid ${_vp})${_tl}${o_ram}${_tl}${o_sek}${_tl}${o_mdl}${_tl}${o_dir}"$'\n'
        else
          _tab+="O${_tl}-${_tl}0${_tl}0${_tl}läuft${_tl}Master (pid ${_vp})${_tl}-${_tl}-${_tl}${_tl}"$'\n'
        fi
        _cur=""; continue
      fi
      if [[ "${tiefe[$tn]:-0}" -eq 0 ]]; then mast+=("$tn"); _cur="$tn"; else [[ -z "$_cur" ]] || grp[$_cur]+=" $tn"; fi
      nm="$(_tmux_display_name "$tn" || true)"; nm="${nm:-$tn}"
      _sek="-"; _c="${dauer[$tn]%%|*}"; _a="${dauer[$tn]#*|}"
      if [[ "$_c" =~ ^[0-9]+$ ]]; then
        if [[ "${state[$tn]:-}" == "fertig" && "$_a" =~ ^[0-9]+$ ]]; then _sek=$(( _a - _c )); else _sek=$(( _now - _c )); fi
        (( _sek < 0 )) && _sek=0
        _sum=$(( _sum + _sek ))
      fi
      _tab+="T${_tl}${tn}${_tl}${tiefe[$tn]:-0}${_tl}${letzt[$tn]:-0}${_tl}${state[$tn]:-?}${_tl}${nm}${_tl}${ram[$tn]:--}${_tl}${_sek}${_tl}${_tl}${dirs[$tn]:-}"$'\n'
    done
    # Claude-Prozesse ohne clau-tmux-Sitzung: Headless-Läufe, Plugin-Agenten, normale Terminals (nur Anzeige)
    local o_pid o_art o_name o_mdl o_ram o_sek o_st o_dir o_n=0
    while IFS=$'\t' read -r o_pid o_art o_name o_mdl o_ram o_sek o_st o_dir; do
      [[ -n "$o_pid" ]] || continue
      [[ -z "${vpid[$o_pid]:-}" ]] || continue                       # schon als Master im Baum gezeigt
      [[ "$o_n" -gt 0 ]] || _tab+="H${_tl}$(t clau.panel.ohne_tmux)"$'\n'
      o_n=$((o_n+1))
      [[ "$o_sek" =~ ^[0-9]+$ ]] && _sum=$(( _sum + o_sek ))
      _tab+="O${_tl}-${_tl}0${_tl}0${_tl}${o_st}${_tl}${o_name} (${o_art}, pid ${o_pid})${_tl}${o_ram}${_tl}${o_sek}${_tl}${o_mdl}${_tl}${o_dir}"$'\n'
    done <<< "$_ohne"
    # pi-Subagenten-Aufträge (pi_sub_mcp / spawn.starten mit pi-Preset): laufen als Prozesse, nicht als tmux-Sitzung
    local pj_id pj_st pj_auf pj_mdl pj_ram pj_sek pj_dir pj_n=0
    while IFS=$'\t' read -r pj_id pj_st pj_auf pj_mdl pj_ram pj_sek pj_dir; do
      [[ -n "$pj_id" ]] || continue
      [[ "$pj_n" -gt 0 ]] || _tab+="H${_tl}pi-Subagenten:"$'\n'
      pj_n=$((pj_n+1))
      [[ "$pj_sek" =~ ^[0-9]+$ ]] && _sum=$(( _sum + pj_sek ))
      _tab+="P${_tl}-${_tl}0${_tl}0${_tl}${pj_st}${_tl}pi: ${pj_auf} (${pj_id})${_tl}${pj_ram}${_tl}${pj_sek}${_tl}${pj_mdl}${_tl}${pj_dir}"$'\n'
    done < <(python3 "$CLAU_DIR/clau_proz.py" pi-jobs 2>/dev/null || true)
    local _zl
    while IFS= read -r _zl; do frame+="${_zl}${el}${nl}"; done < <(printf '%s' "$_tab" | python3 "$CLAU_DIR/clau_panel.py" 2>/dev/null || printf '  (Tabelle nicht verfügbar)\n')
    [[ "$i" -gt 0 || "$o_n" -gt 0 || "$pj_n" -gt 0 ]] || frame+="  $(t clau.panel.none)${el}${nl}"
    [[ "$i" -gt 0 || "$o_n" -gt 0 || "$pj_n" -gt 0 ]] && frame+="  Gesamtlaufzeit aller Sitzungen: $(_panel_dauer "$_sum")${el}${nl}"
    # Andere Rechner (Overlord): Abfrage per SSH im Hintergrund alle 10 s, das Panel zeigt den letzten Stand
    local ov_conf="${OVERLORD_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/clau/overlord.json}"
    if [[ "${CLAU_PANEL_REMOTE:-1}" == "1" && -s "$ov_conf" && -f "$OVERLORD_SCRIPT" ]]; then
      local ov_c="${XDG_CACHE_HOME:-$HOME/.cache}/clau/panel-overlord.txt" ov_alt=999 ov_l=999 ov_z _jetzt
      _jetzt="$(date +%s)"
      [[ -f "$ov_c" ]] && ov_alt=$(( _jetzt - $(stat -c %Y "$ov_c" 2>/dev/null || stat -f %m "$ov_c" 2>/dev/null || echo 0) ))
      [[ -f "$ov_c.lauf" ]] && ov_l=$(( _jetzt - $(stat -c %Y "$ov_c.lauf" 2>/dev/null || stat -f %m "$ov_c.lauf" 2>/dev/null || echo 0) ))
      if (( ov_alt >= 10 && ov_l >= 60 )); then   # keine laufende Abfrage (oder eine hängende älter als 60 s)
        mkdir -p "${ov_c%/*}"; : > "$ov_c.lauf"
        ( python3 "$OVERLORD_SCRIPT" panel --timeout 6 > "$ov_c.neu" 2>/dev/null && mv -f "$ov_c.neu" "$ov_c"
          rm -f "$ov_c.lauf" "$ov_c.neu" ) </dev/null >/dev/null 2>&1 &
        disown 2>/dev/null || true
      fi
      frame+="${el}${nl}  $(t clau.panel.overlord "$( (( ov_alt < 999 )) && echo "$ov_alt" || echo "-")")${el}${nl}"
      if [[ -f "$ov_c" ]]; then
        while IFS= read -r ov_z; do frame+="  ${ov_z:0:160}${el}${nl}"; done < "$ov_c"
      else
        frame+="  …${el}${nl}"
      fi
    fi
    frame+="${el}${nl}$(t clau.panel.keys)${el}${nl}$(t clau.panel.kick)${el}${nl}"
    [[ -z "$panel_msg" || "${EPOCHSECONDS:-$(date +%s)}" -ge "$panel_msg_bis" ]] || frame+="  ${panel_msg}${el}${nl}"
    printf '\033[H%s\033[J' "$frame"            # Cursor oben links, Bild zeichnen, Rest darunter löschen
    # Takt: 1 s ab Beginn des Bildes (Rechenzeit abziehen), mindestens 0,1 s auf eine Taste warten
    wait=$(( 1000000 - (${EPOCHREALTIME//[.,]/} - t0) )); (( wait < 100000 )) && wait=100000
    printf -v wait '%d.%06d' $(( wait / 1000000 )) $(( wait % 1000000 ))
    k=""; read -r -s -n1 -t "$wait" k || true
    case "$k" in
      [1-9]) if [[ -n "${mast[$((k-1))]:-}" ]]; then
               printf '%s' "$off"
               if [[ -n "${TMUX:-}" ]]; then tmux switch-client -t "=${mast[$((k-1))]}"; trap - INT; return 0
               else tmux attach -t "=${mast[$((k-1))]}"; printf '%s' "$on"; fi
             fi ;;
      x|X) local _n=""
           read -r -s -n1 -t 5 _n || true
           if [[ "$_n" =~ ^[1-9]$ && -n "${mast[$((_n-1))]:-}" ]]; then
             # direkt beenden ohne Rückfrage (David: einfacher); die Meldung zeigt, was weg ist
             local _kn="${mast[$((_n-1))]}" _ks=() _kt
             for _kt in ${grp[$_kn]:-}; do _ks+=("$_kt"); done
             panel_msg="$(_panel_kick_gruppe "$_kn" "${_ks[@]}")"
           else
             panel_msg="x<Nr>: keinen Master mit dieser Nummer (1-9)"
           fi
           panel_msg_bis=$(( ${EPOCHSECONDS:-$(date +%s)} + 6 )) ;;
      q|Q|0) printf '%s' "$off"; trap - INT; return 0 ;;
    esac
  done
}

_spawn_list() {
  local json=0; [[ "${1:-}" == "--json" ]] && json=1
  local -a sess=()
  mapfile -t sess < <(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep '^clau-' || true)
  local line tn st
  declare -A state=() tiefe=() letzt=() kinder=()
  if [[ "${#sess[@]}" -gt 1 ]]; then       # Baumreihenfolge: Subagenten unter ihrer Master-Sitzung
    local _bn _bt _bl _bk _neu=()
    while IFS=$'\t' read -r _bn _bt _bl _bk; do [[ -n "$_bn" ]] && { _neu+=("$_bn"); tiefe[$_bn]="$_bt"; letzt[$_bn]="$_bl"; kinder[$_bn]="$_bk"; }; done \
      < <(python3 "$CLAU_DIR/clau_fortschritt.py" baum "${sess[@]}" 2>/dev/null || true)
    [[ "${#_neu[@]}" -eq 0 ]] || { sess=(); for tn in "${_neu[@]}"; do [[ "$tn" == clau-pid* ]] || sess+=("$tn"); done; }   # Terminal-Master sind keine tmux-Sitzungen
  fi
  while IFS='|' read -r tn st; do [[ -n "$tn" ]] && state[$tn]="$st"; done < <(_tmux_states "${sess[@]}")
  if [[ "$json" -eq 1 ]]; then      # clau --spawn-list --json: tmux, zustand, name, fortschritt, still_min (für Planer-Skripte)
    for tn in "${sess[@]}"; do printf '%s\t%s\t%s\n' "$tn" "${state[$tn]:-?}" "$(_tmux_display_name "$tn")"; done \
      | python3 "$CLAU_DIR/clau_fortschritt.py" spawnjson 2>/dev/null || echo '[]'
    return 0
  fi
  for tn in "${sess[@]}"; do
    local _sh _nm; _nm="$(_tmux_display_name "$tn")"
    if [[ "${tiefe[$tn]:-0}" -gt 0 ]]; then
      _nm="$(printf '%*s%s Sub: %s' $(( (${tiefe[$tn]} - 1) * 2 )) '' "$([[ "${letzt[$tn]:-0}" == 1 ]] && echo '└' || echo '├')" "$_nm")"
    elif [[ "${kinder[$tn]:-0}" -gt 0 ]]; then
      _nm="${_nm:0:15} (${kinder[$tn]} Sub)"
    fi
    local _sz=(); mapfile -t _sz < <(python3 "$CLAU_DIR/stufen.py" zeilen "$tn" 2>/dev/null || true); _sh="${_sz[0]:-}"
    local _f; _f="$(python3 "$CLAU_DIR/clau_fortschritt.py" lesen "$tn" 2>/dev/null || echo -)"
    [[ -z "$_sh" ]] || _f="$_sh"
    local _sl; _sl="$(python3 "$CLAU_DIR/clau_fortschritt.py" schleife "$tn" 2>/dev/null || true)"; [[ -z "$_sl" ]] || _f="$_sl · $_f"
    printf '%-14s %-10s %-26s %s\n' "$tn" "${state[$tn]:-?}" "$_nm" "$_f"
    local _zi; for (( _zi=1; _zi<${#_sz[@]}; _zi++ )); do printf '%-14s %-10s %s\n' "" "" "   ${_sz[$_zi]}"; done
  done
  # Plugin-Sitzungen des Sitzungsdienstes mit Kennzeichen [<plugin>]
  python3 "$CLAU_DIR/clau_sitzungen.py" liste 2>/dev/null \
    | python3 -c '
import sys, json
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
sitz = d.get("sitzungen") if isinstance(d, dict) else d
if not isinstance(sitz, list):
    sys.exit(0)
for s in sitz:
    if not isinstance(s, dict):
        continue
    if s.get("zustand") == "beendet":
        continue
    pl = s.get("plugin", "?")
    ti = (s.get("titel") or s.get("id") or "")[:22]
    print("%-14s %-10s %-22s %s" % ("[%s]" % pl[:13], s.get("zustand", "?"), ti, (s.get("repo_url") or "")))
' 2>/dev/null || true
  [[ "${#sess[@]}" -gt 0 ]] || echo "Keine clau-tmux-Sitzungen."
  if [[ "$json" -ne 1 ]]; then       # Aufträge der Stufenarbeit, die abgebrochen/angehalten wurden (Sitzung gibt es dann nicht mehr)
    local _ab; _ab="$(python3 "$CLAU_DIR/stufen.py" beendet 2>/dev/null || true)"
    if [[ -n "$_ab" ]]; then
      echo "Beendete Aufträge (letzte 24 h):"
      while IFS=$'\t' read -r _an _az _aj _aa _at; do printf '  %-14s %-12s %-10s %s  %s\n' "$_an" "$_az" "$_aj" "$_aa" "$_at"; done <<< "$_ab"
    fi
  fi
  local _pm _pn; _pm="$(_eigener_masterkennung)"        # Meldungen der Subagenten im Postfach dieses Masters?
  if [[ -n "$_pm" ]]; then
    _pn="$(python3 "$CLAU_DIR/spawn_notify.py" zaehlen "$_pm" 2>/dev/null || echo 0)"
    [[ -z "$_pn" || "$_pn" == 0 ]] || echo "→ $_pn Meldung(en) von Subagenten im Postfach: clau --spawn-post"
  fi
}

_spawn_stop() {  # $1 = clau-<id8> | <id8> | Anzeigename — beendet nur diese eine tmux-Sitzung
  local want="${1:-}" tn hit=""
  [[ -n "$want" ]] || { echo "--spawn-stop erwartet: <id8|Name>" >&2; return 1; }
  while IFS= read -r tn; do
    if [[ "$tn" == "$want" || "$tn" == "clau-$want" || "$(_tmux_display_name "$tn")" == "$want" ]]; then
      [[ -z "$hit" ]] || { echo "--spawn-stop: '$want' ist nicht eindeutig ($hit, $tn)" >&2; return 1; }
      hit="$tn"
    fi
  done < <(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep '^clau-' || true)
  [[ -n "$hit" ]] || { echo "--spawn-stop: keine Sitzung '$want'" >&2; return 1; }
  tmux kill-session -t "=$hit" && echo "✓ Beendet: $hit"
}

_eigener_masterkennung() {   # tmux-Sitzung dieses Aufrufers, sonst clau-pid<N> des Terminal-Masters
  local n=""
  if [[ -n "${TMUX_PANE:-}" ]]; then n="$(tmux display-message -p -t "$TMUX_PANE" '#S' 2>/dev/null || true)"; fi
  [[ -n "$n" ]] || n="$(_terminal_master_name)"
  printf '%s' "$n"
}

_spawn_post() {  # [<Master>] [--behalten] — Meldungen der Subagenten aus dem Postfach lesen (und leeren); ohne Namen: dieser Master
  local a=() m=""
  for x in "$@"; do [[ "$x" == --behalten ]] && a+=("$x") || m="$x"; done
  [[ -n "$m" ]] || m="$(_eigener_masterkennung)"
  python3 "$CLAU_DIR/spawn_notify.py" post ${m:+"$m"} "${a[@]}"
}

_spawn_send() {  # $1 = clau-<id8> | <id8> | Anzeigename, $2 = Text ("-" = stdin) — schickt Text und prüft, dass das Enter ankam
  local want="${1:-}" tn hit=""
  [[ -n "$want" && $# -ge 2 ]] || { echo "--spawn-send erwartet: <id8|Name> <Text>" >&2; return 1; }
  while IFS= read -r tn; do
    if [[ "$tn" == "$want" || "$tn" == "clau-$want" || "$(_tmux_display_name "$tn")" == "$want" ]]; then
      [[ -z "$hit" ]] || { echo "--spawn-send: '$want' ist nicht eindeutig ($hit, $tn)" >&2; return 1; }
      hit="$tn"
    fi
  done < <(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep '^clau-' || true)
  [[ -n "$hit" ]] || { echo "--spawn-send: keine Sitzung '$want'" >&2; return 1; }
  python3 "$CLAU_DIR/spawn_send.py" "$hit" "$2"
}

# Sitzungsdienst als systemd-Userdienst verwalten: install | status | stop
_sitzungen_dienst() {
  local aktion="${1:-}" unit="clau-sitzungen"
  local unitdir="$HOME/.config/systemd/user"
  local unitfile="$unitdir/$unit.service"
  case "$aktion" in
    install)
      mkdir -p "$unitdir"
      cat > "$unitfile" <<EOF
[Unit]
Description=clau Sitzungsdienst (Plugin-Sitzungen für den nanobot)
After=network.target

[Service]
WorkingDirectory=$CLAU_DIR
Environment=PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/usr/bin/env python3 $CLAU_DIR/clau_sitzungen.py dienst
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
      systemctl --user daemon-reload
      systemctl --user enable --now "$unit"
      echo "✓ $unit installiert und gestartet."
      python3 "$CLAU_DIR/dauerbetrieb.py" || true
      ;;
    status)
      systemctl --user status "$unit" --no-pager 2>/dev/null || echo "Dienst $unit läuft nicht."
      ;;
    stop)
      systemctl --user disable --now "$unit" 2>/dev/null
      echo "✓ $unit gestoppt und deaktiviert."
      ;;
    *)
      echo "Nutzung: clau --sitzungen-dienst install|status|stop" >&2
      return 1
      ;;
  esac
}

# Zustand laufender tmux-Sitzungen, am Bildschirm abgelesen. Je Argument eine Zeile "name|zustand":
# arbeitet · frage (wartet auf Freigabe/Antwort) · pausiert (unterbrochen, Limit) · fehler · fertig · laeuft (unbekanntes Programm)
_tmux_states() {
  [[ "$#" -gt 0 ]] || return 0
  python3 - "$@" <<'PY' 2>/dev/null || true
import re, subprocess, sys

SEP = re.compile(r"^\s*[─━]{10,}")
# Arbeitszeile von Claude Code / Qode: "✶ Swirling… (4s · …)"; fertig ("✻ Gewerkelt · 14m") hat kein "…"
SPIN = re.compile(r"^\s*[·✢✳✶✻✽*]\s+(\S+…\s*$|[^…]{1,60}…\s*\(.*\b\d+s\b)")
QODE_BUSY = re.compile(r"[◐◑◉◒▪] (prefill|reasoning|streaming|komprimiere|running)")
PAUSE = re.compile(r"^\W*(interrupted by user|Interrupted\b.*What should Claude|Request interrupted|Reached max continuations)"
                   r"|^\W*(You've hit your .*limit|.*\b(usage|session|weekly) limit reached)", re.I)
ERROR = re.compile(r"^\W*(API Error\b|Modell \S+ hat das Token-Limit|Error: .*API)")

def state(name):
    r = subprocess.run(["tmux", "capture-pane", "-p", "-t", "=" + name + ":"], capture_output=True, text=True)
    if r.returncode:
        return "laeuft"
    txt = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", r.stdout)
    lines = [l.rstrip() for l in txt.split("\n") if l.strip()]
    if any("beendet (Exit " in l for l in lines[-4:]):      # Fenster des clau-Startskripts nach Absturz
        return "fehler"
    seps = [i for i, l in enumerate(lines) if SEP.match(l)]
    boxed = len(seps) >= 2                                   # Eingabefeld zwischen zwei Linien
    body = lines[:seps[-2]] if boxed else lines
    foot = "\n".join(lines[seps[-1] + 1:] if boxed else lines[-4:])
    tail = lines[-15:]
    # Rückfrage-Dialog: ersetzt das Eingabefeld
    if "awaiting approval" in foot or (body and "[y/N/a(ccept-all)]" in lines[-1]) \
            or any(re.match(r"^[\s│]*❯\s*1\.\s", l) for l in tail) \
            or any(re.match(r"^\s*Enter to select\b", l) for l in tail):
        return "frage"
    idle = "● idle" in foot
    if not idle and (QODE_BUSY.search(foot) or "to interrupt" in foot
                     or any(SPIN.match(l) or "Esc unterbricht)" in l for l in body[-14:])):
        return "arbeitet"
    # nur das Ende der letzten Antwort ansehen: ab der letzten Eingabe, höchstens 8 Zeilen
    end = body[-8:]
    for i in range(len(end) - 1, -1, -1):
        if re.match(r"^\s*[❯>]\s+\S", end[i]):
            end = end[i + 1:]
            break
    for l in reversed(end):
        if PAUSE.search(l):
            return "pausiert"
        if ERROR.search(l):
            return "fehler"
    return "fertig" if boxed or idle else "laeuft"

for n in sys.argv[1:]:
    print(n + "|" + state(n))
PY
}

_state_label() {
  case "${1:-}" in
    arbeitet) echo "▶ arbeitet" ;;
    frage)    echo "? Frage" ;;
    pausiert) echo "‖ pausiert" ;;
    fehler)   echo "✖ Fehler" ;;
    fertig)   echo "✔ fertig" ;;
    laeuft)   echo "· läuft" ;;
    *)        echo "" ;;
  esac
}

# Modell und letzte Ausgabezeile einer tmux-Session: "modell|zeile"
_tmux_info() {
  local sn="$1" pdir="$2"
  python3 - "$sn" "$pdir" <<'PY' 2>/dev/null || echo "?|"
import glob, json, os, re, subprocess, sys
sn, pdir = sys.argv[1:3]
sid8 = sn[5:] if sn.startswith("clau-") else ""
model = ""
if sid8:
    for f in glob.glob(os.path.join(pdir, "*", ".clau-session-meta.json")):
        try:
            for sid, e in json.load(open(f)).items():
                if sid.startswith(sid8):
                    model = e.get("model", "")
        except Exception:
            pass
txt = subprocess.run(["tmux", "capture-pane", "-p", "-t", "=" + sn + ":"],
                     capture_output=True, text=True).stdout
txt = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", txt)
lines = [l.rstrip() for l in txt.split("\n") if l.strip()]
skip = re.compile(r"^[\s─━│╭╮╰╯┌┐└┘├┤╌-]*$|^\s*[│>❯]?\s*>?\s*$|shortcuts|⏵⏵|bypass permissions|accept edits|auto-compact|esc to interrupt|^\s*[│|]\s*[>❯]")
cand = [l.strip(" │") for l in lines if not skip.search(l)]
last = cand[-1] if cand else ""
if len(last) > 90:
    last = last[:89] + "…"
print(f"{model}|{last.replace('|', '/')}")
PY
}


# Merkt sich zu einer Session im aktuellen Ordner das Modell, mit dem clau sie
# startet (bei owl sieht man es der Session-Datei sonst nicht an).
_session_meta_set() {
  local sid="$1" spec="$2" eng="${3:-$(effective_backend)}"
  [[ -n "$sid" && -n "$spec" ]] || return 0
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  mkdir -p "$bdir" 2>/dev/null || return 0
  python3 - "$bdir/.clau-session-meta.json" "$sid" "$spec" "$eng" <<'PY' 2>/dev/null || true
import json, sys, time
path, sid, spec, eng = sys.argv[1:5]
try:
    d = json.load(open(path))
except Exception:
    d = {}
d[sid] = dict(d.get(sid) or {}, model=spec, engine=eng, t=int(time.time()))
json.dump(d, open(path, "w"), indent=1)
PY
}

# Engine, mit der clau eine Session zuletzt gestartet hat (claude | nano | opencode | atomic | pi; ohne Eintrag: claude)
# ── Denktiefe (Effort) je Session ───────────────────────────────────────────
# Claude-Abo-Modelle: Claude Code --effort. owl-Modelle: über den owl-Proxy (reasoning_effort, bei lokalen
# Qwen auch "aus"). opencode/atomic/pi: nicht einstellbar. Leer = Vorgabe von Verzeichnis bzw. Modell.
OWL_NOTHINK_MODELS="120 121 122 126 129 137 139 141"  # wie QWEN_LOKAL in owl_proxy.py
_effort_choices() {
  _ext_engine && return 0
  local m; m="$(effective_model)"
  if is_owl_model "$m"; then
    [[ " $OWL_NOTHINK_MODELS " == *" $(owl_model_id "$m") "* ]] && printf 'off '
    echo "low medium xhigh"
  else echo "low medium high xhigh max"; fi
}
_session_effort_get() {
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  python3 -c 'import json,sys
try: print((json.load(open(sys.argv[1])).get(sys.argv[2]) or {}).get("effort") or "")
except Exception: print("")' "$bdir/.clau-session-meta.json" "$1" 2>/dev/null || true
}
_session_effort_set() {   # $1 sid, $2 Wert (leer = Vorgabe)
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  mkdir -p "$bdir" 2>/dev/null || return 0
  python3 - "$bdir/.clau-session-meta.json" "$1" "$2" <<'PY' || true
import json, sys
path, sid, val = sys.argv[1:4]
try:
    d = json.load(open(path))
except Exception:
    d = {}
e = dict(d.get(sid) or {})
e.pop("effort", None)
if val:
    e["effort"] = val
d[sid] = e
json.dump(d, open(path, "w"), indent=1)
PY
}
# Gespeicherter Wert, sofern er zum aktuellen Modell und Harness passt
_session_effort_active() {
  local e; e="$(_session_effort_get "$1")"
  [[ -n "$e" && " $(_effort_choices) " == *" $e "* ]] && echo "$e"
  return 0
}
_effort_text() { [[ "$1" == off ]] && echo "aus" || echo "$1"; }
_effort_label() {   # $1 sid
  if _ext_engine; then echo "— (bei $(effective_backend) nicht einstellbar)"; return; fi
  local e; e="$(_session_effort_active "$1")"
  if [[ -n "$e" ]]; then echo "$(_effort_text "$e") (diese Session)"; return; fi
  if is_owl_model "$(effective_model)"; then
    [[ -n "${OWL_REASONING_EFFORT:-}" ]] && echo "$OWL_REASONING_EFFORT (Umgebung)" || echo "auto (Vorgabe des Modells)"
  elif [[ -n "${CLAU_EFFORT:-}" && "$CLAU_EFFORT" != medium ]]; then echo "$CLAU_EFFORT (Verzeichnis)"
  else echo "auto (Vorgabe des Modells)"; fi
}
_session_effort_menu() {   # $1 sid
  local choices c i=0 v
  choices="$(_effort_choices)"
  echo
  if [[ -z "$choices" ]]; then echo "Bei $(effective_backend) lässt sich die Denktiefe nicht einstellen."; return 0; fi
  echo "Denktiefe für diese Session mit $(_model_label "$(effective_model)") (jetzt: $(_effort_label "$1")):"
  echo "  0) auto — Vorgabe von Verzeichnis bzw. Modell"
  local list=()
  for v in $choices; do list+=("$v"); i=$((i+1)); echo "  $i) $(_effort_text "$v")"; done
  if is_owl_model "$(effective_model)"; then
    echo "  Hinweis: ob low/medium/xhigh wirken, hängt vom Modell ab (137 beachtet low offenbar nicht)."
  fi
  printf "Auswahl [0-%d, Enter=nichts ändern]: " "$i"
  read -r c || return 0
  if [[ "$c" == 0 ]]; then _session_effort_set "$1" ""; SA_PICKED_E=1
  elif [[ "$c" =~ ^[1-9]$ && "$c" -le "$i" ]]; then _session_effort_set "$1" "${list[$((c-1))]}"; SA_PICKED_E=1; fi
}

# ── Rechte-Prüfung je Session (nur Claude Code mit owl-Modell, siehe _owl_bypass_on) ──
# Leer = es gilt die Einstellung des Verzeichnisses (CLAU_OWL_BYPASS).
_session_bypass_get() {
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  python3 -c 'import json,sys
try: print((json.load(open(sys.argv[1])).get(sys.argv[2]) or {}).get("bypass") or "")
except Exception: print("")' "$bdir/.clau-session-meta.json" "$1" 2>/dev/null || true
}
_session_bypass_set() {   # $1 sid, $2 = 0|1 (leer = Vorgabe des Verzeichnisses)
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  mkdir -p "$bdir" 2>/dev/null || return 0
  python3 - "$bdir/.clau-session-meta.json" "$1" "$2" <<'PY' || true
import json, sys
path, sid, val = sys.argv[1:4]
try:
    d = json.load(open(path))
except Exception:
    d = {}
e = dict(d.get(sid) or {})
e.pop("bypass", None)
if val:
    e["bypass"] = val
d[sid] = e
json.dump(d, open(path, "w"), indent=1)
PY
}
# "1" = Prüfung aus (Modell darf alles), "0" = Auto-Modus prüft
_session_bypass_wert() { local v; v="$(_session_bypass_get "$1")"; echo "${v:-${CLAU_OWL_BYPASS:-1}}"; }
_bypass_label() {   # $1 sid
  local w; w="$(_session_bypass_wert "$1")"
  local woher="Verzeichnis"; [[ -n "$(_session_bypass_get "$1")" ]] && woher="diese Session"
  if [[ "$w" == 1 ]]; then echo "aus — das Modell darf alles, keine Prüfung ($woher)"
  else echo "an — der Auto-Modus prüft jede Aktion, über das lokale Modell: langsam ($woher)"; fi
}
# Nur für Claude Code mit owl-Modell sinnvoll
_bypass_menu_sichtbar() { [[ "$(effective_backend)" == claude ]] && is_owl_model "$(effective_model)"; }

_session_engine_get() {
  local bdir; bdir="$(_claude_projects_dir)/$(_project_hash_for)"
  python3 -c 'import json,sys
try: print((json.load(open(sys.argv[1])).get(sys.argv[2]) or {}).get("engine") or "claude")
except Exception: print("claude")' "$bdir/.clau-session-meta.json" "$1" 2>/dev/null || echo claude
}

# Aktuelle Modellwahl als Kennung: opus | owl:120
_current_model_spec() {
  effective_model
}

_model_label() {
  case "${1:-}" in
    "") echo "—" ;;
    owl:\?) echo "owl:?" ;;
    *) echo "$1" ;;
  esac
}

# Stellt eine Modell-Kennung für diesen Aufruf ein (ohne .clau.conf zu ändern).
_apply_model_spec() {
  case "${1:-}" in
    ""|owl:\?|qwen:*) return 1 ;;
    *) CLI_MODEL_OVERRIDE="$1"
       ;;
  esac
  return 0
}

_rel_time() {
  local e="${1:-0}" now d; now="$(date +%s)"; d=$(( now - e ))
  if   [[ "$d" -lt 3600 ]];  then echo "vor $(( d / 60 )) Min"
  elif [[ "$d" -lt 86400 ]]; then echo "vor $(( d / 3600 )) Std"
  elif [[ "$d" -lt 172800 ]]; then echo "gestern"
  else date -d "@$e" '+%d.%m.%y'
  fi
}

# Auf Breite $2 kürzen/auffüllen -- in Zeichen, nicht Bytes (printf %-Ns
# verrutscht bei Umlauten).
_pad() {
  local t="${1:0:$2}"
  printf '%s%*s' "$t" $(( $2 - ${#t} )) ""
}

# Tabelle der Sessions. $1 = 1 → Ordner-Spalte, $2 = Startnummer, Rest = Scan-Zeilen
_harness_label() {
  case "${1:-claude}" in
    claude|"") echo "Claude" ;;
    nano) echo "${CLAU_NANO_NAME}" ;;
    *) echo "$1" ;;
  esac
}

# Spalten: Nr, Name(26), Harness(8), Modell(11), Zuletzt(9), Tokens(5) [, Ordner]
# Läuft irgendeine clau-Session in tmux: Name(24) und zusätzlich Status(10) hinter dem Namen
# Feste Session-Nummern (session_ids.py). Füllt SID_NR für die übergebenen Scan-Zeilen.
declare -gA SID_NR=()
_session_numbers() {
  [[ "$#" -gt 0 ]] || return 0
  local l sid epoch nr
  while IFS=$'\t' read -r nr sid; do
    [[ -n "$sid" ]] && SID_NR["$sid"]="$nr"
  done < <(for l in "$@"; do
             IFS=$'\x1f' read -r _ _ sid _ _ _ _ epoch _ <<< "$l"; printf '%s\t%s\n' "$epoch" "$sid"
           done | python3 "$CLAU_DIR/session_ids.py" "$(_claude_projects_dir)")
}
# Scan-Zeilen nach Session-Nummer sortiert ausgeben
_sort_by_nr() {
  [[ "$#" -gt 0 ]] || return 0
  local l sid
  for l in "$@"; do
    IFS=$'\x1f' read -r _ _ sid _ <<< "$l"; printf '%s\t%s\n' "${SID_NR[$sid]:-999999}" "$l"
  done | sort -n -s -k1,1 | cut -f2-
}
# Scan-Zeile zur Session-Nummer (alle Verzeichnisse)
_line_for_nr() {
  local want="$1" l sid all=()
  while IFS= read -r l; do [[ -n "$l" ]] && all+=("$l"); done < <(_all_sessions_scan)
  _session_numbers "${all[@]}"
  for l in "${all[@]}"; do
    IFS=$'\x1f' read -r _ _ sid _ <<< "$l"
    [[ "${SID_NR[$sid]:-}" == "$want" ]] && { printf '%s\n' "$l"; return 0; }
  done
  return 1
}

# Breite des Terminals (Spalten); ohne Terminal 80
_term_cols() {
  local c="${COLUMNS:-}"
  [[ "$c" =~ ^[0-9]+$ ]] || c="$(stty size 2>/dev/null </dev/tty | cut -d' ' -f2)"
  [[ "$c" =~ ^[0-9]+$ ]] || c="$(tput cols 2>/dev/null)"
  [[ "$c" =~ ^[0-9]+$ && "$c" -ge 40 ]] || c=80
  echo "$c"
}
# Auf n Zeichen kürzen (mit … am Ende) und auffüllen
_pad_ell() {
  local t="$1" n="$2"
  (( ${#t} > n )) && t="${t:0:n-1}…"
  printf '%s%*s' "$t" $(( n - ${#t} )) ""
}
_session_table() {
  local show_cwd="$1" i="$2"; shift 2
  local mstr cwd sid tokens name model preview epoch harness tok
  local tm="" nw=26 st=0 l
  _have tmux && tm=" $( { tmux ls -F '#S' 2>/dev/null || true; } | tr '\n' ' ')"
  # Statusspalte: global entschieden, damit Kopf und seitenweise gedruckte Zeilen zusammenpassen
  [[ "$tm" == *" clau-"* ]] && { st=1; nw=24; }
  # Zustände aller gelisteten tmux-Sessions in einem Aufruf holen
  local want=() sn
  local -A zst=()
  for l in "$@"; do
    IFS=$'\x1f' read -r _ _ sn _ <<< "$l"
    sn="$(_tmux_name "$sn")"
    [[ "$tm" == *" $sn "* ]] && want+=("$sn")
  done
  if [[ "${#want[@]}" -gt 0 ]]; then
    st=1; nw=24
    while IFS='|' read -r sn l; do [[ -n "$sn" ]] && zst["$sn"]="$l"; done < <(_tmux_states "${want[@]}")
  fi
  # laufende owl-Anfragen (Proxy-Fehler / wartet in QuiteQue / wartet auf Modell / rechnet)
  local -A anf=()
  local ids=() k_ v_
  for l in "$@"; do IFS=$'\x1f' read -r _ _ sn _ <<< "$l"; ids+=("$sn"); done
  if [[ "${#ids[@]}" -gt 0 ]]; then
    while IFS=$'\t' read -r k_ v_ _; do [[ -n "$k_" ]] && anf["$k_"]="$v_"; done \
      < <(python3 "$CLAU_DIR/session_info.py" --status "$(_usage_dir)" "${ids[@]}" 2>/dev/null)
    [[ "${#anf[@]}" -gt 0 ]] && { st=1; nw=24; }
  fi
  # Läuft ein Claude-Code-Prozess für die Sitzung (auch in einem anderen Terminal, nicht nur tmux)? Dazu sein Speicher.
  local -A prz=(); local pr=0 pz_sid pz_ort pz_mem pz_zu pz_n
  if [[ "${#ids[@]}" -gt 0 ]]; then
    while IFS=$'\t' read -r pz_sid pz_ort pz_mem pz_zu pz_n; do
      [[ -n "$pz_sid" ]] || continue
      prz["$pz_sid"]="$([[ "$pz_ort" == tmux ]] && echo tmux || echo Term) $pz_mem"
      # Sitzung nicht in clau-tmux: Zustand aus der Sitzungsdatei (busy/idle) statt vom Bildschirm
      sn="$(_tmux_name "$pz_sid")"
      [[ -n "${zst[$sn]:-}" ]] || zst["$sn"]="$([[ "$pz_zu" == arbeitet ]] && echo arbeitet || echo fertig)"
    done < <(python3 "$CLAU_DIR/clau_proz.py" sitzungen "${ids[@]}" 2>/dev/null || true)
    [[ "${#prz[@]}" -gt 0 ]] && { pr=1; st=1; nw=24; }
  fi
  # Fortschritt (Aufgabenliste oder Selbstmeldung) nur für Sitzungen, die in tmux laufen; Spalte nur, wenn es welchen gibt
  local -A fort=(); local fs=0 fids=() fsid
  for l in "$@"; do
    IFS=$'\x1f' read -r _ _ fsid _ <<< "$l"
    sn="$(_tmux_name "$fsid")"
    [[ "$tm" == *" $sn "* ]] && fids+=("$fsid")
  done
  if [[ "${#fids[@]}" -gt 0 ]]; then
    while IFS=$'\t' read -r k_ v_; do [[ -n "$k_" ]] && fort["$k_"]="$v_"; done \
      < <(python3 "$CLAU_DIR/clau_fortschritt.py" kurz "${fids[@]}" 2>/dev/null || true)
    [[ "${#fort[@]}" -gt 0 ]] && fs=1
  fi
  # Namensspalte passt sich dem Terminal an: bei breitem Fenster stehen die Namen ganz da, bei schmalem bleibt es wie bisher.
  # Der Ordner bekommt den Rest (mindestens 10 Zeichen), ist er länger, steht sein Ende mit … davor.
  local cols avail nmax=0 fmax=0 fdisp fw=0 nwant
  cols="$(_term_cols)"
  for l in "$@"; do
    IFS=$'\x1f' read -r _ cwd _ _ name _ <<< "$l"
    (( ${#name} + 2 > nmax )) && nmax=$(( ${#name} + 2 ))             # + "⧉ "
    fdisp="${cwd/#$HOME/\~}"; (( ${#fdisp} > fmax )) && fmax=${#fdisp}
  done
  avail=$(( cols - 1 - 7 - 9 - 12 - 10 - 6 - (st == 1 ? 11 : 0) - (pr == 1 ? 11 : 0) - (fs == 1 ? 12 : 0) ))
  if [[ "$show_cwd" == "1" ]]; then
    nwant=$(( avail - 2 - (fmax < 10 ? fmax : 10) ))
  else
    nwant=$avail
  fi
  (( nwant > nmax )) && nwant=$nmax
  (( nwant > nw )) && nw=$nwant
  [[ "$show_cwd" == "1" ]] && fw=$(( avail - nw - 2 ))
  printf "  %3s  %s" "" "$(_pad_ell "Name" "$nw")"
  [[ "$st" == 1 ]] && printf " %-10s" "Status"
  [[ "$pr" == 1 ]] && printf " %-10s" "Läuft"
  printf " %-8s %-11s %-9s %5s" "Harness" "Modell" "Zuletzt" "Tok"
  [[ "$fs" == 1 ]] && printf " %-11s" "Fortschritt"
  [[ "$show_cwd" == "1" ]] && printf "  %s" "Ordner"
  echo
  for l in "$@"; do
    IFS=$'\x1f' read -r mstr cwd sid tokens name model preview epoch harness <<< "$l"
    if [[ "${tokens:-0}" -ge 1000 ]]; then tok="$(( tokens / 1000 ))k"; else tok="${tokens:-0}"; fi
    sn="$(_tmux_name "$sid")"
    [[ "$tm" == *" $sn "* ]] && name="⧉ $name"
    printf "  %3s  %s" "${SID_NR[$sid]:-$i})" "$(_pad_ell "$name" "$nw")"
    if [[ "$st" == 1 ]]; then
      if [[ -n "${anf[$sid]:-}" ]]; then printf " %s" "$(_pad "${anf[$sid]}" 10)"
      else printf " %s" "$(_pad "$(_state_label "${zst[$sn]:-}")" 10)"; fi
    fi
    [[ "$pr" == 1 ]] && printf " %s" "$(_pad "${prz[$sid]:--}" 10)"
    printf " %s %s %s %5s" "$(_pad "$(_harness_label "$harness")" 8)" \
      "$(_pad "$(_model_label "$model")" 11)" "$(_pad "$(_rel_time "$epoch")" 9)" "$tok"
    [[ "$fs" == 1 ]] && printf " %s" "$(_pad "${fort[$sid]:--}" 11)"
    if [[ "$show_cwd" == "1" ]]; then
      fdisp="${cwd/#$HOME/\~}"
      (( fw >= 10 && ${#fdisp} > fw )) && fdisp="…${fdisp: -$((fw-1))}"
      printf "  %s" "$fdisp"
    fi
    echo
    ((i++))
  done
}

# Ermittelt die Sessions, die JETZT aktiv laufen (in anderen Terminals oder
# im Hintergrund). Grundlage sind die laufenden claude-Prozesse: deren cwd
# (via /proc/<pid>/cwd) und --resume-Flag. Sessions mit --resume werden über
# die ID gematcht; frisch gestartete (ohne --resume) über das cwd-Feld der
# Session-Datei -- pro cwd nur die neueste (Scan ist mtime-absteigend).
# Gibt dieselbe \x1f-getrennte Zeile wie _all_sessions_scan aus.
_running_sessions() {
  local pids=()
  mapfile -t pids < <(pgrep -x claude 2>/dev/null)
  [[ "${#pids[@]}" -eq 0 ]] && return 0

  local active_sids=() active_cwds=()
  local pid cwd sid
  for pid in "${pids[@]}"; do
    cwd="$(readlink "/proc/$pid/cwd" 2>/dev/null)" || continue
    [[ -n "$cwd" ]] || continue
    # --resume <sid> (oder --resume=<sid>) aus der Kommandozeile.
    # || true: grep liefert Exit 1, wenn kein --resume da ist -- mit
    # set -e + pipefail würde die Zuweisung sonst die Funktion abbrechen.
    local cmdline
    cmdline="$(tr '\0' '\n' < "/proc/$pid/cmdline" 2>/dev/null || true)"
    sid="$(printf '%s\n' "$cmdline" | grep -oP '(?<=^--resume=)\S+' || true)"
    if [[ -z "$sid" ]]; then
      sid="$(printf '%s\n' "$cmdline" | grep -A1 '^--resume$' | tail -1 || true)"
    fi
    if [[ -n "$sid" ]]; then
      active_sids+=("$sid")
    else
      active_cwds+=("$cwd")
    fi
  done
  [[ "${#active_sids[@]}" -eq 0 && "${#active_cwds[@]}" -eq 0 ]] && return 0

  local line mstr cwd_field sid_field hit a e already
  local emitted_cwds=()
  while IFS= read -r line; do
    IFS=$'\x1f' read -r mstr cwd_field sid_field _ <<< "$line"
    hit=0
    for a in "${active_sids[@]}"; do
      if [[ "$sid_field" == "$a" ]]; then
        hit=1
        break
      fi
    done
    if [[ "$hit" -eq 0 && "${#active_cwds[@]}" -gt 0 ]]; then
      for a in "${active_cwds[@]}"; do
        if [[ "$cwd_field" == "$a" ]]; then
          already=0
          for e in "${emitted_cwds[@]}"; do
            if [[ "$e" == "$a" ]]; then
              already=1
              break
            fi
          done
          if [[ "$already" -eq 0 ]]; then
            hit=1
            emitted_cwds+=("$a")
          fi
          break
        fi
      done
    fi
    [[ "$hit" -eq 1 ]] && printf '%s\n' "$line"
  done < <(_all_sessions_scan)
}

# CLI: clau --all-sessions / --running-sessions
choose_all_sessions() { choose_session_list "${1:-all}"; }

run_resume_picker() {
  local mdl
  mdl="$(effective_model)"
  if [[ -z "$mdl" ]]; then
    ensure_model
    mdl="$(effective_model)"
  fi
  if _ext_engine; then
    # opencode hat seinen eigenen /sessions-Picker in der TUI -- kein von
    # außen scriptbares Äquivalent zu Claudes --resume ohne ID.
    run_opencode_session
    return
  fi
  if is_owl_model "$mdl"; then
    _run_owl "$(owl_model_id "$mdl")" --resume
    return
  fi
  echo "Öffne Session-Auswahl (Modell: $mdl, Autonomie: $(interaction_label)) ..."
  cleanup_tool_blocking
  unset_token_saver_env
  apply_tg_hooks
  local extra; extra="$(_interaction_args)"
  _team_cc_args_fill
  # shellcheck disable=SC2086
  _reset_cc_context_env
  _exec_claude --resume --model "$(claude_cli_model "$mdl")" $extra "${TEAM_CC_ARGS[@]}"
}

run_saved_session() {
  local mdl
  mdl="$(effective_model)"
  if [[ -z "$mdl" ]]; then
    ensure_model
    mdl="$(effective_model)"
  fi
  if _ext_engine; then
    # CLAU_SESSION_ID ist ein Claude-Code-Session-Format, überträgt sich
    # nicht auf opencode -- dessen eigene TUI übernimmt die Fortsetzung.
    run_opencode_session
    return
  fi
  if is_owl_model "$mdl"; then
    _run_owl "$(owl_model_id "$mdl")"
    return
  fi
  echo "Starte feste Session $CLAU_SESSION_ID (Modell: $mdl, Autonomie: $(interaction_label)) ..."
  cleanup_tool_blocking
  unset_token_saver_env
  apply_tg_hooks
  local extra; extra="$(_interaction_args)"
  _team_cc_args_fill
  # shellcheck disable=SC2086
  _reset_cc_context_env
  _exec_claude --resume "$CLAU_SESSION_ID" --model "$(claude_cli_model "$mdl")" $extra "${TEAM_CC_ARGS[@]}"
}

run_new_session() {
  local mdl
  mdl="$(effective_model)"
  if [[ -z "$mdl" ]]; then
    ensure_model
    mdl="$(effective_model)"
  fi
  if _ext_engine; then
    run_opencode_session
    return
  fi
  if is_owl_model "$mdl"; then
    _run_owl "$(owl_model_id "$mdl")" --force-context "${NEW_SESSION_ARGS[@]}"
    return
  fi
  echo "Starte neue Session (Modell: $mdl, Autonomie: $(interaction_label)) ..."
  cleanup_tool_blocking
  unset_token_saver_env
  apply_tg_hooks
  local extra; extra="$(_interaction_args)"
  local api_args=()
  while IFS= read -r line; do api_args+=("$line"); done < <(_api_claude_args interactive; _sparsam_claude_args)
  _api_prompt_args
  _team_cc_args_fill
  # shellcheck disable=SC2086
  _reset_cc_context_env
  _start_prompt_args
  _exec_claude "${START_ARGS[@]}" --model "$(claude_cli_model "$mdl")" $extra "${api_args[@]}" "${API_PROMPT_ARGS[@]}" "${NEW_SESSION_ARGS[@]}" "${TEAM_CC_ARGS[@]}"
}

# Setzt eine konkrete Session-ID fort (z.B. nach custom-compact)
run_resume_id() {
  local rid="$1"
  SESSION_RAN=1
  _heal_title "$rid"
  _session_tools_apply "$rid"      # Tools/MCP nur für diese Session (falls eingestellt)
  local mdl; mdl="$(effective_model)"
  if [[ -z "$mdl" ]]; then
    ensure_model
    mdl="$(effective_model)"
  fi
  local fork_args=() prompt_args=()
  if [[ "$(effective_backend)" == "claude" && "$rid" != *.json ]] && ! _tmux_running "$rid"; then
    _handle_background_session "$rid" || { RESUME_FORK=""; RESUME_COMPACT=""; return 0; }
  fi
  # Denktiefe dieser Session: owl-Modelle über den Proxy, Claude-Abo-Modelle über --effort
  # Rechte-Prüfung dieser Session (Taste p im Aktionsmenü) geht vor der Einstellung des Verzeichnisses
  local _sb; _sb="$(_session_bypass_get "$rid")"
  if [[ -n "$_sb" ]]; then local CLAU_OWL_BYPASS="$_sb"; fi
  local SESSION_EFFORT=""
  SESSION_EFFORT="$(_session_effort_active "$rid")"
  if [[ -n "$SESSION_EFFORT" ]] && is_owl_model "$mdl"; then
    if [[ "$SESSION_EFFORT" == off ]]; then local -x OWL_THINKING=off OWL_REASONING_EFFORT=""
    else local -x OWL_REASONING_EFFORT="$SESSION_EFFORT" OWL_THINKING=""; fi
    SESSION_EFFORT=""
  fi
  [[ -n "${RESUME_FORK:-}" ]] && fork_args=(--fork-session)
  [[ -n "${RESUME_COMPACT:-}" ]] && prompt_args=("/compact")
  # Beim bloßen Anhängen an eine laufende tmux-Sitzung das gemerkte Modell nicht überschreiben
  if ! _ext_engine && ! _tmux_running "$rid" && [[ -z "${RESUME_FORK:-}" ]]; then
    _session_meta_set "$rid" "$(_current_model_spec)"
  fi
  # Abzweigen und /compact laufen direkt (die Wahl ginge im tmux-Startskript verloren)
  if [[ -z "${TMUX:-}" && -z "${RESUME_FORK:-}${RESUME_COMPACT:-}" ]] && { _tmux_running "$rid" || _session_tmux_get "$rid"; }; then
    _tmux_wrap resume "$rid" "$(_get_session_title "$(_claude_projects_dir)/$(_project_hash_for)" "$rid")" || true
  fi
  if _ext_engine; then
    # $rid ist eine Claude-Code-Session-ID (aus cc_compact.py) -- opencode
    # hat kein passendes Gegenstück dazu (Phase 2: Kompressions-Brücke).
    # Verlauf nur nach ausdrücklicher Zustimmung einspeisen: der Startprompt löst sofort eine Modellantwort
    # (= Token) aus. Ohne Terminal oder bei Enter startet das Harness leer.
    local _pf=""
    if [[ -t 0 ]]; then
      _pf="$(_session_port_prompt_file "$rid")" || _pf=""
      if [[ -n "$_pf" ]]; then
        echo "Session ${rid:0:8}… in $(effective_backend) fortsetzen:"
        echo "    a) mit leerem Kontext starten (keine Token)   [Enter]"
        echo "    b) Verlauf einspeisen (~$(( $(wc -c < "$_pf") / 4 )) Token Startprompt, danach antwortet das Modell sofort)"
        printf "  Auswahl [a/b]: "
        local _pc; read -r _pc
        [[ "$_pc" =~ ^[bB] ]] || { rm -f "$_pf"; _pf=""; }
      else
        echo "Hinweis: Verlauf der Session $rid ließ sich nicht übertragen — $(effective_backend) startet leer." >&2
      fi
    fi
    CLAU_PORT_PROMPT_FILE="$_pf" run_opencode_session
    return
  fi
  if is_owl_model "$mdl"; then
    RESUME_FORK=""; RESUME_COMPACT=""
    _run_owl "$(owl_model_id "$mdl")" --resume "$rid" "${fork_args[@]}" "${prompt_args[@]}"
    return
  fi
  echo "Setze Session $rid fort (Modell: $mdl, Autonomie: $(interaction_label)) ..."
  cleanup_tool_blocking
  unset_token_saver_env
  apply_tg_hooks
  local extra; extra="$(_interaction_args)"
  local api_args=()
  while IFS= read -r line; do api_args+=("$line"); done < <(_api_claude_args interactive; _sparsam_claude_args)
  _api_prompt_args
  _team_cc_args_fill
  # shellcheck disable=SC2086
  _reset_cc_context_env
  # prompt_args direkt hinter die Session-ID: dahinter folgen Optionen mit beliebig vielen Werten
  _exec_claude --resume "$rid" "${prompt_args[@]}" "${fork_args[@]}" --model "$(claude_cli_model "$mdl")" $extra "${api_args[@]}" "${API_PROMPT_ARGS[@]}" "${TEAM_CC_ARGS[@]}"
}

# Custom-Compact: komprimiert die aktuelle Session extern via QuiteQue (cc_compact.py)
# und bietet an, die neue (kleinere) Session direkt fortzusetzen. Gedacht für
# Sessions, die nicht mehr in den Kontext eines lokalen Modells passen.
run_compact() {
  if [[ ! -f "$CC_COMPACT_SCRIPT" ]]; then
    echo "Fehler: cc_compact.py nicht gefunden: $CC_COMPACT_SCRIPT" >&2
    exit 1
  fi
  local mdl; mdl="$(effective_model)"
  local sum_id="129"  # Default-Summary-Modell (Qwen4 35B-A3B lokal)
  if is_owl_model "$mdl"; then
    sum_id="$(owl_model_id "$mdl")"
  fi
  echo "Starte custom-compact (Summary-Modell: $sum_id) im Projekt $(pwd) ..."
  local tmpf; tmpf="$(mktemp)"
  _owl_activity_env "compact"
  OWL_HDR_AGENT_TOOL="$OWL_HDR_AGENT_TOOL" OWL_HDR_REQUEST_CONTEXT="$OWL_HDR_REQUEST_CONTEXT" \
  OWL_HDR_PROJECT="$OWL_HDR_PROJECT" OWL_HDR_USER="$OWL_HDR_USER" \
    python3 "$CC_COMPACT_SCRIPT" --model "$sum_id" 2>&1 | tee "$tmpf"
  local rc=${PIPESTATUS[0]}
  if [[ "$rc" -ne 0 ]]; then
    rm -f "$tmpf"
    echo "custom-compact fehlgeschlagen (Exit $rc)." >&2
    exit 1
  fi
  local new_id
  new_id="$(sed -n 's/.*Neue Session-ID:[[:space:]]*\([0-9a-fA-F-]*\).*/\1/p' "$tmpf" | tail -1)"
  rm -f "$tmpf"
  if [[ -z "$new_id" ]]; then
    echo "Konnte neue Session-ID nicht aus der Ausgabe ermitteln." >&2
    exit 1
  fi
  echo
  echo "Komprimierte Session: $new_id"
  printf "Jetzt fortsetzen? [J/n]: "
  read -r ans
  case "${ans:-J}" in
    n|N) echo "Später fortsetzen mit: clau --resume $new_id" ;;
    *) run_resume_id "$new_id" ;;
  esac
}

build_headless_cmd() {
  _claude_noetig "Dieser Headless-Lauf" || exit 1
  _anthropic_key_env
  local mdl
  mdl="$(effective_model)"
  _reset_cc_context_env

  CLAUDE_CMD=(claude)

  if [[ -n "$mdl" ]]; then
    CLAUDE_CMD+=(--model "$(claude_cli_model "$mdl")")
  fi

  if [[ -n "${EFFORT_LEVEL:-}" ]]; then
    CLAUDE_CMD+=(--effort "$EFFORT_LEVEL")
  fi

  case "$INTERACTION_LEVEL" in
    0)
      if [[ "$(id -u)" -ne 0 ]]; then
        CLAUDE_CMD+=(--dangerously-skip-permissions --permission-mode bypassPermissions)
      fi
      ;;
    1|2) ;;
    *)
      echo "--interaction erwartet 0, 1 oder 2" >&2
      exit 1
      ;;
  esac

  if [[ "$DANGEROUS_SKIP" -eq 1 ]] && [[ "$(id -u)" -ne 0 ]]; then
    CLAUDE_CMD+=(--dangerously-skip-permissions)
  fi

  [[ "${HEADLESS_WEITER:-0}" == "1" ]] && CLAUDE_CMD+=(--continue)

  CLAUDE_CMD+=(-p)

  if [[ -z "${PROMPT_TEXT:-}" ]]; then
    echo "--headless erfordert einen Prompt mit -p/--prompt." >&2
    exit 1
  fi

  if [[ -n "${MAX_TURNS:-}" ]]; then
    CLAUDE_CMD+=(--max-turns "$MAX_TURNS")
  fi

  if [[ -n "${MAX_BUDGET_USD:-}" ]]; then
    CLAUDE_CMD+=(--max-budget-usd "$MAX_BUDGET_USD")
  fi

  # Zusatzargumente je Aufruf (clau_delegate.py): NUL-getrennte Datei, vor dem Prompt
  if [[ -n "${CLAU_HEADLESS_ARGS_FILE:-}" && -r "$CLAU_HEADLESS_ARGS_FILE" ]]; then
    local _xa
    while IFS= read -r -d '' _xa; do CLAUDE_CMD+=("$_xa"); done < "$CLAU_HEADLESS_ARGS_FILE"
  fi

  # Aktive Plugins (MCP) auch für Claude-Modelle; Prompt danach mit "--" abtrennen,
  # sonst nimmt die variadische Option --mcp-config ihn als weitere Config.
  local _pa=()
  while IFS= read -r _xa; do _pa+=("$_xa"); done < <(_plugin_mcp_args)
  if [[ ${#_pa[@]} -gt 0 ]]; then
    CLAUDE_CMD+=("${_pa[@]}" --)
  fi

  CLAUDE_CMD+=("$PROMPT_TEXT")
}

run_headless_here() {
  local mdl; mdl="$(effective_model)"
  if _ext_engine; then
    _ensure_opencode_runtime || exit 1
    build_opencode_headless_cmd
    echo "Starte $(effective_backend) headless im Verzeichnis: $(pwd)"
    exec "${OPENCODE_CMD[@]}"
  fi
  if is_owl_model "$mdl"; then
    if [[ -z "${PROMPT_TEXT:-}" ]]; then
      echo "--headless erfordert einen Prompt mit -p/--prompt." >&2
      exit 1
    fi
    _run_owl_headless "$(owl_model_id "$mdl")" "$PROMPT_TEXT"
    return
  fi
  build_headless_cmd
  apply_tg_hooks
  [[ "${QUICK_TASK:-0}" == "1" ]] || echo "Starte headless im Verzeichnis: $(pwd)"
  exec "${CLAUDE_CMD[@]}"
}

run_headless_in_dir() {
  local dir="$1"
  mkdir -p "$dir"
  local mdl; mdl="$(effective_model)"
  if _ext_engine; then
    _ensure_opencode_runtime || exit 1
    echo "Projektverzeichnis bereit für $(effective_backend) headless: $dir"
    (
      cd "$dir"
      build_opencode_headless_cmd
      echo "Starte $(effective_backend) headless in: $dir"
      exec "${OPENCODE_CMD[@]}"
    )
    return
  fi
  if is_owl_model "$mdl"; then
    if [[ -z "${PROMPT_TEXT:-}" ]]; then
      echo "--headless erfordert einen Prompt mit -p/--prompt." >&2
      exit 1
    fi
    (cd "$dir"; _run_owl_headless "$(owl_model_id "$mdl")" "$PROMPT_TEXT")
    return
  fi
  echo "Projektverzeichnis bereit für headless: $dir"
  (
    cd "$dir"
    build_headless_cmd
    apply_tg_hooks
    echo "Starte headless in: $dir"
    exec "${CLAUDE_CMD[@]}"
  )
}

run_new_project_interactive() {
  local dir="$1"
  mkdir -p "$dir"
  echo "Projektverzeichnis bereit: $dir"
  (
    cd "$dir"
    if [[ -f "$CONFIG_FILE" ]]; then
      # ./-Präfix: sonst sucht `source` erst in $PATH (siehe load_config)
      source "./$CONFIG_FILE"
      : "${CLAU_MODEL:=}"
    fi
    if [[ -z "${CLAU_MODEL:-}" ]]; then
      while true; do
        echo
        echo "Bitte Modell wählen:"
        echo "  1) haiku   Haiku 4.5   schnell, günstig"
        echo "  2) sonnet  Sonnet 5.6   Standard"
        echo "  3) opus    Opus 5.6    stärker, teurer"
        echo "  4) fable   Fable 5     stärkstes Modell"
        printf "Auswahl [1-4, Enter=2]: "
        read -r choice
        case "${choice:-2}" in
          1) CLAU_MODEL="haiku"; break ;;
          2) CLAU_MODEL="sonnet"; break ;;
          3) CLAU_MODEL="opus"; break ;;
          4) CLAU_MODEL="fable"; break ;;
          *) echo "Ungültige Auswahl." ;;
        esac
      done
      cat > "$CONFIG_FILE" <<EOF
CLAU_MODEL="${CLAU_MODEL}"
CLAU_SESSION_ID=""
CLAU_INTERACTION_LEVEL="${CLAU_INTERACTION_LEVEL:-0}"
EOF
    fi
    echo "Starte neue Session im Projekt mit Modell ${CLAU_MODEL} ..."
    if ! is_owl_model "${CLAU_MODEL}"; then
      cleanup_tool_blocking
      unset_token_saver_env
      apply_tg_hooks
    fi
    _reset_cc_context_env
    _exec_claude --model "$(claude_cli_model "${CLAU_MODEL}")"
  )
}

choose_tg_brain() {
  _tg_load
  echo
  echo "Concierge-Modell (das 'Hirn' des Bots, läuft über QuiteQue):"
  echo "  aktuell: ${CLAU_TG_BRAIN_MODEL}  (${CLAU_TG_BRAIN:-1} = 1:an / 0:aus)"
  echo "  1) 222               lokal, Universal: nimmt das gerade geladene Modell   [Standard]"
  echo "  2) owl:free          Router, gratis"
  echo "  3) claude-opus-5-6   stark, aber teuer fürs Plaudern"
  echo "  4) eigene Modell-ID eingeben"
  echo "  5) Concierge AUS (jede Nachricht geht direkt an Claude)"
  echo "  6) Zurück"
  printf "Auswahl [1-6, Enter=6]: "
  read -r b
  case "${b:-6}" in
    1) _tg_conf_set CLAU_TG_BRAIN_MODEL "222"; _tg_conf_set CLAU_TG_BRAIN "1"; echo "✅ 222 (Universal)" ;;
    2) _tg_conf_set CLAU_TG_BRAIN_MODEL "free";           _tg_conf_set CLAU_TG_BRAIN "1"; echo "✅ free (Router)" ;;
    3) _tg_conf_set CLAU_TG_BRAIN_MODEL "claude-opus-5-6"; _tg_conf_set CLAU_TG_BRAIN "1"; echo "✅ claude-opus-5-6" ;;
    4) printf "Modell-ID (wie auf QuiteQue): "; read -r mid
       [[ -n "$mid" ]] && { _tg_conf_set CLAU_TG_BRAIN_MODEL "$mid"; _tg_conf_set CLAU_TG_BRAIN "1"; echo "✅ $mid"; } ;;
    5) _tg_conf_set CLAU_TG_BRAIN "0"; echo "Concierge AUS." ;;
    6) return ;;
    *) echo "Ungültige Auswahl." ;;
  esac
}

choose_telegram_interactive() {
  while true; do
    _tg_load
    local st="AUS / unvollständig"
    _tg_ready && st="AN (Gruppe ${CLAU_TG_GROUP_ID})"
    echo
    echo "Telegram / Handy   [Status: $st]"
    if [[ -n "${CLAU_TG_BOT_TOKEN:-}" ]]; then
      echo "   Token: ✓ gespeichert${CLAU_TG_BOT_NAME:+ (Bot @$CLAU_TG_BOT_NAME)} · Gruppe: ${CLAU_TG_GROUP_ID:-fehlt}"
      echo "   Erlaubt: $(CLAU_TG_CONF="$CLAU_TG_CONF" python3 "$CLAU_DIR/tg_nutzer.py" liste handy 2>/dev/null | awk -F'\t' '{printf "%s%s%s", (NR>1?", ":""), $1, ($2!=""?" ("$2")":"")}' | grep . || echo "niemand festgelegt")"
    else
      echo "   Token: fehlt"
    fi
    echo "  1) Bot-Token eingeben / ändern (einfach reinpasten)"
    echo "  2) Gruppe verbinden (Gruppen-ID ermitteln)"
    echo "  3) Erlaubte Nutzer (User-IDs) anzeigen / hinzufügen / entfernen"
    echo "  4) Testnachricht senden"
    echo "  5) Bot starten – vom Handy entwickeln (Vordergrund, Strg-C beendet)"
    echo "  6) LIVE-Session starten (Bildschirm + Telegram parallel, tmux)"
    echo "  7) Concierge-Modell  [${CLAU_TG_BRAIN_MODEL:-222}, $([[ "${CLAU_TG_BRAIN:-1}" == "1" ]] && echo AN || echo AUS)]"
    echo "  8) Zurück"
    echo "  9) Token löschen"
    printf "Auswahl [1-9, Enter=8]: "
    read -r c
    # Unterfunktionen in Subshell: ihr evtl. 'exit' beendet nur die Subshell, nicht clau
    case "${c:-8}" in
      1) ( tg_token )  || true ;;
      2) ( tg_setup )  || true ;;
      3) _tg_nutzer_menu handy ;;
      4) ( tg_test )   || true ;;
      5) ( tg_bot )    || true ;;
      6) tg_mirror ;;
      7) ( choose_tg_brain ) || true ;;
      9) if [[ -n "${CLAU_TG_BOT_TOKEN:-}" ]] && ask_yes_no "Token wirklich löschen?"; then
           _tg_conf_set CLAU_TG_BOT_TOKEN ""; _tg_conf_set CLAU_TG_BOT_NAME ""; _tg_conf_set CLAU_TG_ENABLED "0"
           unset CLAU_TG_BOT_TOKEN CLAU_TG_BOT_NAME; echo "Token gelöscht, Telegram aus."
         fi ;;
      8) return ;;
      *) echo "Ungültige Auswahl." ;;
    esac
  done
}

# Sessions dieses Ordners in der Reihenfolge des Hauptmenüs: erst die in tmux laufenden, dann die neuesten.
_ordered_here_sessions() {
  local l sid others=()
  while IFS= read -r l; do
    IFS=$'\x1f' read -r _ _ sid _ <<< "$l"
    if _tmux_running "$sid"; then printf '%s\n' "$l"; else others+=("$l"); fi
  done < <(_here_sessions_scan)
  [[ "${#others[@]}" -eq 0 ]] || printf '%s\n' "${others[@]}"
}

# clau <Session><Modell><Harness>, z.B. clau 122 = 1. Session, sonnet, Qode. Gilt nur für diesen Start.
# Auch getrennt: clau 121 5 2 = Session 121, Modell 5, Harness 2 (nötig bei Modellnummern ab 10).
run_quick_start() {
  local spec="$1" snr="${1%??}" mkey="${1: -2:1}" hkey="${1: -1}" line sid name cwd
  [[ -n "${2:-}" ]] && { snr="$1"; mkey="$2"; hkey="${3:-1}"; spec="$1 $2 $hkey"; }
  if ! line="$(_line_for_nr "$snr")"; then
    echo "Schnellstart $spec: Es gibt keine Session mit der Nummer $snr." >&2; return 1
  fi
  IFS=$'\x1f' read -r _ cwd sid _ name _ <<< "$line"
  if [[ "$sid" == pi:* || "$sid" == atomic:* || "$sid" == oc:* ]]; then
    echo "Schnellstart $spec: \"$name\" gehört zu einem anderen Harness — über clau → m öffnen." >&2; return 1
  fi
  if [[ -d "$cwd" && "$cwd" != "$PWD" ]]; then
    cd "$cwd" || return 1
    CONFIG_FILE=".clau.conf"; load_config
  fi

  if _tmux_running "$sid"; then
    if [[ -n "${TMUX:-}" ]]; then
      echo "Session \"$name\" läuft in einer anderen tmux-Sitzung ($(_tmux_name "$sid")) — dort weiterarbeiten (Strg-b s)." >&2; return 1
    fi
    echo "Session \"$name\" läuft schon in tmux: Modell und Harness aus $spec wirken nicht, ich hänge mich an."
    _tmux_wrap resume "$sid" "$name"; return
  fi

  local saved="$CLAU_MODEL" model backend
  model_from_number "$mkey"; model="$CLAU_MODEL"; CLAU_MODEL="$saved"
  case "$hkey" in
    1) backend=claude ;; 2) backend=nano ;; 3) backend=opencode ;; 4) backend=atomic ;; 5) backend=pi ;;
  esac
  local hname; hname="$(_harness_label "$backend")"
  # Claude-Kurznamen laufen in Qode/atomic/pi über die Abo-Modelle in QuiteQue (nie die -api-Varianten)
  [[ "$backend" =~ ^(nano|atomic|pi)$ ]] && model="$(_claude_alias_owl "$model")"
  if [[ "$backend" =~ ^(nano|atomic|pi)$ ]] && ! is_owl_model "$model"; then
    echo "Schnellstart $spec: $hname läuft nicht mit dem Claude-Abo-Modell $model." >&2
    echo "  $model mit Claude Code: clau $snr${mkey}1   ·   $hname mit einem owl-Modell, z.B.: clau ${snr}c$hkey (Sabi 27B)" >&2
    return 1
  fi
  if [[ "$sid" == *.json && "$backend" != "nano" ]]; then
    echo "Schnellstart $spec: \"$name\" ist eine ${CLAU_NANO_NAME}-Session und geht nur mit Harness 2." >&2; return 1
  fi
  CLI_MODEL_OVERRIDE="$model"; CLI_BACKEND_OVERRIDE="$backend"
  if [[ "$backend" != claude ]] && team_active; then
    echo "Schnellstart $spec: Der Team-Modus braucht Claude Code (Harness 1)." >&2; return 1
  fi
  apply_timeout_for_model "$model"
  echo "Schnellstart: Session $snr \"$name\" · $model · $hname"
  run_resume_id "$sid"
}

# Menüpunkt, der eine Session starten kann, in einer Unter-Shell ausführen: Claude Code, tmux attach & Co.
# enden mit exit/exec — so endet damit nur die Unter-Shell und danach steht wieder das Hauptmenü.
_menu_run() {
  local rc=0
  set +e
  ( set -e; SESSION_RAN=""; "$@" )
  rc=$?
  set -e
  [[ "$rc" -eq 0 ]] || echo "(beendet mit Exit $rc)"
  load_config      # was in der Unter-Shell gespeichert wurde, auch hier übernehmen
}

# ── Daemon-Status und Neustart ──────────────────────────────────────────────
# Claudes Hintergrunddienst (verwaltet Hintergrund-Sessions) und clau-Fernsteuerung.
_claude_daemon_pid() { pgrep -of '^[^ ]*claude(\.exe)? daemon run' 2>/dev/null || true; }
_daemon_status_line() {
  local pid api="aus" apid
  if _is_windows; then echo "  Claude-Daemon: Anzeige unter Windows nicht verfügbar"; return 0; fi
  pid="$(_claude_daemon_pid)"
  apid="$(cat "$CLAU_API_STATE_DIR/server.pid" 2>/dev/null || true)"
  [[ -n "$apid" ]] && kill -0 "$apid" 2>/dev/null && api="läuft (PID $apid)"
  if [[ -n "$pid" ]]; then
    printf '  Claude-Daemon: läuft (PID %s, seit %s)' "$pid" "$(ps -o etime= -p "$pid" 2>/dev/null | tr -d ' ')"
  else
    printf '  Claude-Daemon: aus (startet bei Bedarf)'
  fi
  printf ' · Fernsteuerung: %s\n' "$api"
}
_daemon_restart() {
  echo "Starte Daemon neu (Hintergrund-Sessions laufen weiter) ..."
  if _claude_an && command -v claude >/dev/null 2>&1; then
    timeout 60 claude daemon stop --any --keep-workers </dev/null 2>&1 | sed 's/^/  /' || true
    timeout 30 claude agents --json </dev/null >/dev/null 2>&1 || true     # stößt den Neustart an
  fi
  if [[ "${CLAU_API:-0}" == "1" ]]; then api_daemon_stop; api_daemon_ensure; fi
  _daemon_status_line
}
# Menüpunkt "reboot": das ganze Wort ist die Bestätigung, keine Rückfrage. Laufende Sessions enden.
_reboot_machine() {
  if _is_windows; then echo "Neustart aus clau gibt es unter Windows nicht."; return 1; fi
  echo "Starte den Rechner neu ..."
  systemctl reboot -i 2>/dev/null || reboot || { echo "Neustart fehlgeschlagen (root nötig?)." >&2; return 1; }
  exit 0
}

interactive_start() {
  ensure_model

  local mdl; mdl="$(effective_model)"
  local tag
  if is_owl_model "$mdl"; then
    tag="owl:$(owl_model_id "$mdl")"
  else
    tag="Claude:$mdl"
  fi
  team_on && tag+=", Team $(team_set)"

  # Sessions, die gerade in tmux laufen, kommen zuerst (alle), danach die neuesten bis insgesamt mindestens 3.
  local recent=() l nhere=0 intmux=() _sid8
  while IFS= read -r l; do
    ((nhere++)) || true
    IFS=$'\x1f' read -r _ _ _sid8 _ <<< "$l"
    if _tmux_running "$_sid8"; then intmux+=("$l"); recent+=("$l")
    elif [[ "${#recent[@]}" -lt 3 ]]; then recent+=("$l"); fi
  done < <(_ordered_here_sessions)
  [[ "${#recent[@]}" -gt 9 ]] && recent=("${recent[@]:0:9}")
  # Nummern über alle Verzeichnisse vergeben, Anzeige danach sortiert
  local everything=()
  while IFS= read -r l; do [[ -n "$l" ]] && everything+=("$l"); done < <(_all_sessions_scan)
  _session_numbers "${everything[@]}"
  if [[ "${#recent[@]}" -gt 0 ]]; then mapfile -t recent < <(_sort_by_nr "${recent[@]}"); fi

  echo
  echo "clau Release $CLAU_RELEASE · Revision $(_clau_revision)"
  echo "$(t clau.menu.main.header "$(basename "$(pwd)")" "$tag" "$(effective_backend)" "$QQ_USER")"
  _daemon_status_line
  if [[ "${#recent[@]}" -gt 0 ]]; then
    echo "$(t clau.menu.main.last_sessions)"
    _session_table 0 1 "${recent[@]}"
    [[ "${#intmux[@]}" -gt 0 ]] && echo "$(t clau.menu.main.tmux_hint)"
  fi
  echo "$(t clau.menu.main.more_sessions "$nhere")"
  echo
  echo "$(t clau.menu.main.new_session)"
  echo "$(t clau.menu.main.switch_model)"
  echo "$(t clau.menu.main.switch_user "$QQ_USER")"
  echo "$(t clau.menu.main.tools_menu)"
  echo "$(t clau.menu.main.switch_backend "$(effective_backend)")"
  echo "$(t clau.menu.main.import_md)"
  echo "$(t clau.menu.main.panel)"
  echo "$(t clau.menu.main.subagents)"
  echo "$(t clau.menu.main.plugins)"
  echo "$(t clau.menu.main.remote_menu)"
  echo "$(t clau.menu.main.endpoint)"
  echo "$(t clau.menu.main.settings)"
  echo "$(t clau.menu.main.daemon)"
  echo "$(t clau.menu.main.reboot)"
  echo "$(t clau.menu.main.quit)"
  printf "$(t clau.menu.main.prompt "$([[ ${#recent[@]} -gt 0 ]] && echo "Nr, ")m n a w u x h i p s g f k e d q reboot, Enter=n")"
  local c; read -r c
  case "${c:-n}" in
    [1-9]|[1-9][0-9]|[1-9][0-9][0-9]|[1-9][0-9][0-9][0-9])
      local pick_line
      if pick_line="$(_line_for_nr "$c")"; then _menu_run session_action_menu "$pick_line"
      else echo "Keine Session mit der Nummer $c."; fi
      interactive_start ;;
    n|N) _menu_run run_new_session_named; interactive_start ;;
    m|M) _menu_run choose_sessions_browser; interactive_start ;;
    s|S) _subagenten_menu; interactive_start ;;
    g|G) _plugins_menu; interactive_start ;;
    w|W) choose_model_interactive; interactive_start ;;
    u|U) choose_user_interactive; interactive_start ;;
    x|X) choose_tools_menu; interactive_start ;;
    h|H) choose_backend_interactive; interactive_start ;;
    p|P) choose_panel; interactive_start ;;
    p|P) choose_panel; interactive_start ;;
    i|I) _menu_run choose_import_md_interactive; interactive_start ;;
    t|T) _menu_run choose_sessions_browser tmux; interactive_start ;;
    f|F) choose_frontend_menu; interactive_start ;;   # Frontend: Telegram-Bot (nanobot) und Weboberfläche
    k|K) choose_endpoint_menu; interactive_start ;;
    e|E) choose_settings_menu; interactive_start ;;
    d|D) _daemon_restart; interactive_start ;;
    reboot) _reboot_machine || interactive_start ;;
    q|Q) exit 0 ;;
    *) echo "$(t clau.menu.main.invalid)"; interactive_start ;;
  esac
}

# Erlaubte Telegram-Nutzer: $1 = handy | bot:<name>  (tg_nutzer.py)
_tg_nutzer_menu() {
  local q="$1" tn="$CLAU_DIR/tg_nutzer.py" c v n zeilen
  while true; do
    echo
    echo "Erlaubte Telegram-Nutzer ($([[ "$q" == handy ]] && echo "Telegram / Handy" || echo "Bot ${q#bot:}")) — nur diese bekommen Antworten:"
    zeilen="$(CLAU_TG_CONF="$CLAU_TG_CONF" python3 "$tn" liste "$q" 2>&1)"
    local -a e_ids=(); local k=0 rl=""
    [[ "$q" == bot:* ]] && rl="$(python3 "$tn" rollen "$q" 2>/dev/null)"
    if [[ -n "$zeilen" ]]; then
      while IFS=$'\t' read -r v n; do
        [[ -n "$v" ]] || continue
        local r=""
        if [[ -n "$rl" ]]; then
          r="$(awk -F'\t' -v id="$v" '$1==id{print $2}' <<< "$rl")"
          [[ "$r" == admin ]] && r="👑 Admin" || r="Nutzer"
        fi
        k=$((k+1)); e_ids+=("$v"); printf '    %2d. %-24s %-14s %s\n' "$k" "${n:-(ohne Namen)}" "$v" "$r"
      done <<< "$zeilen"
    else
      echo "     (noch niemand)"
    fi
    echo "  So findet jemand seine User-ID: in Telegram @userinfobot öffnen und /start senden – die Antwort"
    echo "  zeigt „Id: 123456789“. Diese Zahl schickt er dir. Oder er schreibt dem Bot (bzw. in die Gruppe)"
    echo "  und du wählst ihn unten mit 2 aus."
    if [[ "$q" == handy ]]; then echo "  1) User-ID hinzufügen (Zahl eintippen)"
    else echo "  1) User-ID hinzufügen (Zahl eintippen; notfalls auch @Benutzername)"; fi
    echo "  2) Hinzufügen aus den letzten Nachrichten an den Bot / in der Gruppe"
    echo "  3) Nutzer entfernen (per Nummer)"
    if [[ "$q" == bot:* ]]; then
      echo "  4) Rolle umschalten (per Nummer): Admin = ccclau voll steuern (Sitzungen, Plugins, System) ↔ Nutzer = Plugins + Chat"
    fi
    echo "  0) Zurück"
    printf "Auswahl [0-%d]: " "$([[ "$q" == bot:* ]] && echo 4 || echo 3)"
    read -r c
    case "$c" in
      1) printf "User-ID (Zahl): "; read -r v; [[ -n "$v" ]] || continue
         printf "Name (zur Erinnerung, optional): "; read -r n
         CLAU_TG_CONF="$CLAU_TG_CONF" python3 "$tn" hinzufuegen "$q" "$v" "$n" || true ;;
      2) echo "Hat die Person dem Bot gerade geschrieben? Dann [Enter] …"; read -r _
         zeilen="$(CLAU_TG_CONF="$CLAU_TG_CONF" python3 "$tn" absender "$q")" || continue
         [[ -n "$zeilen" ]] || { echo "Keine neuen Nachrichten gefunden – die Person soll dem Bot schreiben, dann erneut."; continue; }
         local -a ids=() nms=(); local i=0
         while IFS=$'\t' read -r v n; do ids+=("$v"); nms+=("$n"); i=$((i+1)); printf '  %d) %-14s %s\n' "$i" "$v" "$n"; done <<< "$zeilen"
         printf "Wen erlauben? [Nummer, mehrere mit Leerzeichen, Enter=keinen]: "; read -r v
         for i in $v; do
           [[ "$i" =~ ^[0-9]+$ && "$i" -ge 1 && "$i" -le "${#ids[@]}" ]] || continue
           CLAU_TG_CONF="$CLAU_TG_CONF" python3 "$tn" hinzufuegen "$q" "${ids[$((i-1))]}" "${nms[$((i-1))]}" || true
         done ;;
      3) [[ "${#e_ids[@]}" -gt 0 ]] || { echo "Niemand eingetragen."; continue; }
         printf "Wen entfernen? [Nummer 1-%d, Enter=keinen]: " "${#e_ids[@]}"; read -r v
         [[ "$v" =~ ^[0-9]+$ && "$v" -ge 1 && "$v" -le "${#e_ids[@]}" ]] || continue
         CLAU_TG_CONF="$CLAU_TG_CONF" python3 "$tn" entfernen "$q" "${e_ids[$((v-1))]}" || true ;;
      4) [[ "$q" == bot:* && "${#e_ids[@]}" -gt 0 ]] || continue
         printf "Wessen Rolle umschalten? [Nummer 1-%d, Enter=keinen]: " "${#e_ids[@]}"; read -r v
         [[ "$v" =~ ^[0-9]+$ && "$v" -ge 1 && "$v" -le "${#e_ids[@]}" ]] || continue
         if [[ "$(awk -F'\t' -v id="${e_ids[$((v-1))]}" '$1==id{print $2}' <<< "$rl")" == admin ]]; then
           python3 "$tn" rolle "$q" "${e_ids[$((v-1))]}" nutzer || true
         else
           python3 "$tn" rolle "$q" "${e_ids[$((v-1))]}" admin || true
         fi ;;
      *) return 0 ;;
    esac
  done
}

# Freischalten scharf = der Kopplungsprozess läuft noch (das tmux-Fenster allein sagt nichts)
_koppeln_scharf() {
  pgrep -f "^python3 [^ ]*front_instanz\.py koppeln" >/dev/null 2>&1
}

# Frontend-Menü (Taste f): die Bedienoberflächen von außen – Telegram-Bot (nanobot) und Weboberfläche (ccclauwebui, auch Handyseite)
choose_frontend_menu() {
  local py="${CLAU_PYTHON_EXE:-python3}" c bs ws
  while true; do
    bs="$("$py" "$CLAU_DIR/front_instanz.py" status 2>/dev/null | head -1)" || true
    ws="$("$py" "$CLAU_DIR/clau_webui.py" status 2>/dev/null | head -1)" || true
    echo
    echo "Frontend"
    echo "  1) Telegram-Bot (nanobot)       ${bs:-nicht eingerichtet}"
    echo "  2) Weboberfläche (ccclauwebui)  ${ws:-läuft nicht} · $([[ "${CLAU_WEBUI:-0}" == "1" ]] && echo erlaubt || echo "aus (Standard)")"
    echo "  0) Zurück"
    printf "Auswahl [0-2]: "
    read -r c || return 0
    case "$c" in
      1) choose_bot_menu ;;
      2) choose_webui_menu ;;
      *) return 0 ;;
    esac
  done
}

# Weboberfläche (ccclauwebui) einstellen und starten – Einstellungen liegen in ~/.config/clau/webui.json (Passwort nur für diesen Benutzer lesbar)
choose_webui_menu() {
  local py="${CLAU_PYTHON_EXE:-python3}" w="$CLAU_DIR/clau_webui.py" c k host port pw st
  while true; do
    k="$("$py" "$w" konfig zeigen 2>/dev/null || echo '{}')" || true
    host="$("$py" -c 'import json,sys; print(json.loads(sys.argv[1]).get("host",""))' "$k" 2>/dev/null)" || true
    port="$("$py" -c 'import json,sys; print(json.loads(sys.argv[1]).get("port",""))' "$k" 2>/dev/null)" || true
    pw="$("$py" -c 'import json,sys; print("gesetzt" if json.loads(sys.argv[1]).get("passwort") else "kein")' "$k" 2>/dev/null)" || true
    st="$("$py" "$w" status 2>/dev/null | head -1)" || true
    local nz; nz="$("$py" "$w" konfig netze 2>/dev/null | paste -sd, -)" || true
    echo
    echo "Frontend: Weboberfläche (ccclauwebui) – Sitzungen (auch als Handyseite), Wiki, Chat, Git"
    echo "  Erlaubt: $([[ "${CLAU_WEBUI:-0}" == "1" ]] && echo ja || echo "nein (Standard: aus)") · ${st:-läuft nicht}"
    echo "  Adresse: $host · Port: $port · Passwort: $pw"
    echo "  1) $([[ "${CLAU_WEBUI:-0}" == "1" ]] && echo "Ausschalten (stoppt sie auch)" || echo "Einschalten (erlauben; prüft, ob der Port frei ist)")"
    echo "  2) Starten / Stoppen"
    echo "  3) Port ändern                  (Standard 80; belegt → Warnung)"
    echo "  4) Erreichbar für …             (nur dieser Rechner, oder eine Adresse im VPN/WLAN – braucht ein Passwort)"
    echo "  5) Passwort                     (setzen / zufällig erzeugen / löschen)"
    echo "  6) Adresse für das Handy anzeigen"
    echo "  7) Zugriff nur aus diesem Netz …  (z. B. 11.0.0.* für das WireGuard-Netz; jetzt: ${nz:-keine Einschränkung})"
    echo "  0) Zurück"
    printf "Auswahl [0-7]: "
    read -r c || return 0
    case "$c" in
      1) if [[ "${CLAU_WEBUI:-0}" == "1" ]]; then _webui_cmd off || true; else _webui_cmd on || true; fi ;;
      2) if [[ -n "$st" && "$st" == läuft:* ]]; then _webui_cmd stop || true
         else
           [[ "${CLAU_WEBUI:-0}" == "1" ]] || { echo "Erst einschalten (1)."; continue; }
           _webui_cmd start || true
         fi ;;
      3) local np; printf "Neuer Port [%s]: " "$port"; read -r np
         [[ -n "$np" ]] || continue
         if [[ ! "$np" =~ ^[0-9]{1,5}$ ]]; then echo "Eine Zahl von 1 bis 65535."; continue; fi
         if ! "$py" "$w" pruefen --port "$np" --host "$host"; then echo "Warnung: Port $np ist nicht nutzbar – nichts geändert." >&2; continue; fi
         "$py" "$w" konfig setzen port "$np" || continue
         echo "Port $np gespeichert.$([[ -n "$st" && "$st" == läuft:* ]] && echo " Wirkt nach Stoppen und Starten (2).")" ;;
      4) local -a opts=("127.0.0.1") l a art ifc i=1 sel
         echo "  1) nur dieser Rechner (127.0.0.1)"
         while IFS=$'\t' read -r a art ifc; do
           [[ -n "$a" && "$art" != lokal && "$art" != "öffentlich" ]] || continue
           i=$((i+1)); opts+=("$a"); echo "  $i) $a  ($art, $ifc)"
         done < <("$py" "$w" konfig adressen 2>/dev/null)
         echo "  (Öffentliche Adressen werden hier nicht angeboten.)"
         printf "Auswahl: "; read -r sel
         [[ "$sel" =~ ^[0-9]+$ && "$sel" -ge 1 && "$sel" -le "${#opts[@]}" ]] || continue
         "$py" "$w" konfig setzen host "${opts[$((sel-1))]}" || continue
         echo "Gespeichert: ${opts[$((sel-1))]}.$([[ "${opts[$((sel-1))]}" != 127.0.0.1 && "$pw" != gesetzt ]] && echo " ⚠ Ohne Passwort startet sie dort nur, wenn bei 7) ein Netz eingetragen ist.")$([[ -n "$st" && "$st" == läuft:* ]] && echo " Wirkt nach Stoppen und Starten (2).")" ;;
      5) local pc newpw newpw2
         echo "  1) eigenes Passwort setzen   2) zufälliges erzeugen (wird einmal angezeigt)   3) löschen"
         printf "Auswahl: "; read -r pc
         case "$pc" in
           1) printf "Passwort (mind. 8 Zeichen, wird nicht angezeigt): "; read -rs newpw; echo
              printf "Wiederholen: "; read -rs newpw2; echo
              [[ "$newpw" == "$newpw2" ]] || { echo "Nicht gleich – nichts geändert."; continue; }
              printf '%s\n' "$newpw" | "$py" "$w" konfig passwort && echo "Passwort gespeichert." ;;
           2) local gen; gen="$("$py" "$w" konfig passwort-zufall)" || gen=""; [[ -z "$gen" ]] || { echo "Neues Passwort (Benutzer clau): $gen"; echo "Jetzt notieren – es wird nicht noch einmal gezeigt."; } ;;
           3) "$py" "$w" konfig passwort-loeschen && echo "Passwort gelöscht." ;;
         esac
         [[ -z "$st" || "$st" != läuft:* ]] || echo "Wirkt nach Stoppen und Starten (2)." ;;
      6) local h="$host"; [[ "$h" != 0.0.0.0 ]] || h="<Adresse dieses Rechners>"
         echo "  Handy/Browser:  http://$h:$port/sitzungen"
         [[ "$host" != 127.0.0.1 ]] || echo "  (Die Adresse steht auf „nur dieser Rechner“ – für das Handy bei 4) eine VPN-/WLAN-Adresse wählen und bei 5) ein Passwort setzen.)"
         echo "  Benutzer: clau · Verbindung ist unverschlüsselt (HTTP): nur im eigenen WLAN oder über VPN." ;;
      7) local nv nn; nv="$("$py" "$w" konfig netz-vorschlaege 2>/dev/null)" || true
         echo "  Aus welchem Netz darf die Seite erreichbar sein? Mehrere mit Komma. Schreibweisen: 11.0.0.*  oder  11.0.0.0/24"
         if [[ -n "$nv" ]]; then
           echo "  Deine Netze:"; while IFS=$'\t' read -r _n _i _a; do [[ -z "$_n" ]] || echo "    $_n  ($_a, $_i)"; done <<< "$nv"
         fi
         printf "  Netz(e) [Enter = unverändert, - = Einschränkung aufheben]: "; read -r nn
         [[ -n "$nn" ]] || continue
         [[ "$nn" != "-" ]] || nn=""
         "$py" "$w" konfig setzen netze "$nn" || continue
         echo "Gespeichert: ${nn:-keine Einschränkung}.$([[ -n "$nn" && "$pw" != gesetzt ]] && echo " Ohne Passwort: jeder in diesem Netz kommt hinein (Passwort bei 5, wenn du das willst).")"
         [[ -z "$st" || "$st" != läuft:* ]] || echo "Wirkt nach Stoppen und Starten (2)." ;;
      *) return 0 ;;
    esac
  done
}

# Telegram-Bot: ein nanobot pro clau (front_instanz.py) — dasselbe wie clau --bot
choose_bot_menu() {
  local fi="$CLAU_DIR/front_instanz.py" c n
  while true; do
    echo
    echo "Frontend (Bot nanobot, einer pro clau — Telegram ist freiwillig, dort nur für erlaubte Nutzer)"
    python3 "$fi" status 2>/dev/null
    echo "  1) Einrichten / Token ändern   (Telegram: Token von @BotFather; Enter = ohne Telegram)"
    echo "  2) Starten / Stoppen"
    echo "  3) Erlaubte Nutzer (User-IDs)   anzeigen / hinzufügen / entfernen"
    if _koppeln_scharf; then
      echo "  4) 🔓 Freischalten ist SCHARF — abschalten"
    else
      echo "  4) Freischalten scharf schalten (wie WPS): die erste App oder der erste neue Telegram-Nutzer ist drin"
    fi
    echo "  5) Gruppen: nur bei @Erwähnung ↔ auf alle Nachrichten antworten"
    echo "  6) Token löschen"
    echo "  7) Modell des Bots             (aktuell: $(python3 "$CLAU_DIR/rollen.py" wert nanobot modell 2>/dev/null || true)${CLAU_FRONT_MODELL:+, Umgebung: $CLAU_FRONT_MODELL})"
    echo "  8) App-Zugang sperren          (neuer Token, alle Apps neu koppeln)"
    echo "  9) Zugänge: Telegram / App / Netzwerk einzeln an oder aus"
    echo "  0) Zurück"
    printf "Auswahl [0-9]: "
    read -r c
    n="$(python3 "$fi" namen 2>/dev/null | head -1)"
    case "$c" in
      1) python3 "$fi" einrichten || true ;;
      2) python3 "$fi" umschalten || true ;;
      3) if [[ -n "$n" ]]; then _tg_nutzer_menu "bot:$n"; else echo "Erst 1) einrichten."; fi ;;
      7) local _m
         _m="$(_modell_waehlen)" || continue
         if [[ -n "$_m" ]]; then
           if python3 "$CLAU_DIR/rollen.py" setze nanobot "modell=$_m" >/dev/null; then
             echo "✅ gespeichert: $_m (wirkt nach Neustart des Bots: 2)"
             case "$_m" in
               haiku|sonnet|opus|fable) echo "   Claude-Abo: braucht eine Anmeldung (claude auth login)." ;;
               owl:qp-*|owl:or-*|owl:oa-*|owl:gg-*|owl:al-*) echo "   Anbieter-Modell: läuft über einen lokalen owl-Proxy wie die Sitzungen." ;;
             esac
           fi
         fi ;;
      4) [[ -n "$n" ]] || { echo "Erst 1) einrichten."; continue; }
         if _koppeln_scharf; then
           if ask_yes_no "Freischalten ist scharf. Jetzt abschalten?"; then
             tmux kill-session -t "=clau-koppeln" 2>/dev/null || true   # set -e: kein Fenster/Prozess ist kein Fehler
             pkill -f "^python3 [^ ]*front_instanz\.py koppeln" 2>/dev/null || true; echo "🔒 Abgeschaltet."
           fi
           continue
         fi
         tmux kill-session -t "=clau-koppeln" 2>/dev/null || true   # altes, fertiges Fenster aufräumen (set -e: ohne || true brach das Menü still ab)
         local _app _log="$HOME/.local/share/clau/front/koppeln.log"
         _app="$(python3 "$fi" app-adresse)" || continue
         v=24
         if [[ -n "$_app" ]]; then
           python3 "$fi" app-zugang "$_app" || continue
           echo "⚠️  Wer in diesem Netz zuerst koppelt, kann über den Bot Befehle auf diesem Rechner ausführen."
         fi
         if _have tmux; then
           tmux new-session -d -s clau-koppeln "python3 '$fi' koppeln --minuten $((v*60))${_app:+ --adresse $_app} >'$_log' 2>&1"
           sleep 2
           if ! tmux has-session -t "=clau-koppeln" 2>/dev/null; then cat "$_log" 2>/dev/null || true; continue; fi
           echo "🔓 Scharf für $v Std. im Hintergrund."
           if [[ "$_app" == 0.0.0.0 ]]; then echo "   App: eine der Adressen oben eintragen → „Koppeln“."
           elif [[ -n "$_app" ]]; then echo "   App: Adresse $_app eintragen → „Koppeln“."; fi
           echo "   Telegram (falls eingerichtet): den Bot-Link (t.me/…) weiterschicken; Eingetragene zählen nicht."
           echo "   Wer zuerst kommt, ist drin. Ergebnis: oben bei „Apps gekoppelt“ / „Erlaubt“. Nochmal 4) = abschalten."
         else
           echo "tmux fehlt — läuft im Vordergrund (Strg+C bricht ab)."
           python3 "$fi" koppeln --minuten $((v*60)) ${_app:+--adresse "$_app"} || true
         fi ;;
      5) [[ -n "$n" ]] && { python3 "$fi" gruppen || true; } ;;
      9) python3 "$fi" zugaenge || true ;;
      8) if [[ -n "$n" ]] && ask_yes_no "Neuen Token setzen? Alle Apps müssen dann neu koppeln."; then
           tmux kill-session -t "=clau-koppeln" 2>/dev/null || true
           python3 "$fi" app-sperren || true
         fi ;;
      6) if [[ -n "$n" ]] && ask_yes_no "Token wirklich löschen? Der Bot ist dann aus."; then
           python3 "$fi" stoppen >/dev/null 2>&1 || true; python3 "$fi" token-loeschen || true
         fi ;;
      *) return 0 ;;
    esac
  done
}

# Fernsteuerung: Telegram/Handy und HTTP-API an einem Ort
choose_remote_menu() {
  while true; do
    echo
    echo "$(t clau.menu.remote.header)"
    echo "$(t clau.menu.remote.telegram)"
    echo "$(t clau.menu.remote.api "$([[ "${CLAU_API:-0}" == "1" ]] && echo AN || echo aus)" "${CLAU_API_BIND}")"
    echo "$(t clau.menu.remote.token "$([[ -n "${CLAU_API_TOKEN:-}" ]] && echo gesetzt || echo "<leer>")")"
    echo "$(t clau.menu.remote.bot)"
    echo "$(t clau.menu.remote.back)"
    printf "$(t clau.menu.remote.prompt)"
    local c v; read -r c
    case "$c" in
      1) choose_telegram_interactive ;;
      2) if [[ "${CLAU_API:-0}" == "1" ]]; then CLAU_API=0; else CLAU_API=1; fi
         printf "Bind-Adresse [%s]: " "$CLAU_API_BIND"; read -r v; [[ -n "$v" ]] && CLAU_API_BIND="$v"
         save_config ;;
      3) printf "API-Token (leer = keiner): "; read -r v; CLAU_API_TOKEN="$v"; save_config ;;
      4) choose_bot_menu ;;
      *) return 0 ;;
    esac
  done
}

# Einstellungen: alles, was nicht täglich gebraucht wird
choose_gitea_menu() {
  [[ -f "$GITEA_MGR_SCRIPT" ]] || { echo "gitea_mgr.py fehlt."; return 0; }
  while true; do
    local st; st="$(python3 "$GITEA_MGR_SCRIPT" status)"
    local en port ver run url ses nrep
    read -r en port ver run url ses nrep < <(python3 -c '
import json, sys
d = json.loads(sys.argv[1])
print(int(d["enabled"]), d["port"], d["installiert"] or "-", int(d["laeuft"]), d["url"] or "-", d["sessions"], d["repos"])' "$st")
    echo
    echo "Gitea — eine lokale Instanz für ALLE clau-Sessions (127.0.0.1, SQLite), mit Repos und Ticketsystem"
    echo "  Die erste Session startet sie, die letzte beendet sie. Jedes Projektverzeichnis bekommt ein Repository,"
    echo "  jeder Harness einen Fork (Organisation h-<harness>); Tickets bearbeitet das Modell über das Tool 'gitea'."
    echo "  1) Gitea                  : $([[ "$en" == 1 ]] && echo AN || echo aus)   (Standard aus)"
    echo "  2) Port                   : $port"
    echo "  3) Installiert            : $ver   $([[ "$run" == 1 ]] && echo "läuft: $url ($ses Session(s), $nrep Repos)" || echo "läuft gerade nicht")"
    echo "  4) Dieses Projekt ($(basename "$PWD")) nutzt Gitea : $([[ "${CLAU_GITEA_PROJECT:-1}" == "1" ]] && echo ja || echo nein)   (Tool + Repo nur wenn ja)"
    echo "  5) Repo/Fork für dieses Verzeichnis jetzt anlegen"
    echo "  6) Admin-Zugang anzeigen (Weboberfläche)"
    echo "  7) Gitea installieren / aktualisieren"
    echo "  0) Zurück"
    printf "Auswahl [0-7]: "
    local c v; read -r c
    case "$c" in
      1) if [[ "$en" == 1 ]]; then
           python3 "$GITEA_MGR_SCRIPT" set enabled 0
           echo "Gitea ist aus. Eine laufende Instanz endet mit der letzten clau-Session."
         else
           if [[ "$ver" == "-" ]]; then
             if ask_yes_no "Gitea ist nicht installiert (go-gitea/gitea, MIT, ~120 MB, SHA256-geprüft). Jetzt von dl.gitea.com holen?"; then
               python3 "$GITEA_MGR_SCRIPT" install || { echo "Installation fehlgeschlagen — Gitea bleibt aus."; continue; }
             else
               echo "Ohne Installation bleibt Gitea aus."; continue
             fi
           fi
           python3 "$GITEA_MGR_SCRIPT" set enabled 1
           echo "Gitea ist an: Tool und Repo sind in allen Projekten aktiv (pro Projekt mit 4 abschaltbar). Start mit der nächsten Session."
         fi ;;
      2) printf "Port [%s]: " "$port"; read -r v
         if [[ -n "$v" ]]; then
           python3 "$GITEA_MGR_SCRIPT" set port "$v" && { [[ "$run" == 1 ]] && echo "Neuer Port gilt, sobald keine clau-Session mehr läuft und Gitea neu startet."; }
         fi ;;
      4) if [[ "${CLAU_GITEA_PROJECT:-1}" == "1" ]]; then CLAU_GITEA_PROJECT=0; else CLAU_GITEA_PROJECT=1; fi; save_config ;;
      5) if [[ "$en" != 1 ]]; then echo "Gitea ist aus."; else
           GITEA_INFO_JSON=""; local pj="$CLAU_GITEA_PROJECT"; CLAU_GITEA_PROJECT=1
           _gitea_session_begin; CLAU_GITEA_PROJECT="$pj"
         fi ;;
      6) python3 "$GITEA_MGR_SCRIPT" admin ;;
      7) python3 "$GITEA_MGR_SCRIPT" install "$(python3 "$GITEA_MGR_SCRIPT" latest 2>/dev/null)" ;;
      *) return 0 ;;
    esac
  done
}

choose_language_menu() {
  local codes=(auto en de es fr pt it nl pl tr ru uk ja ko zh ar hi) i=0 c
  echo
  for c in "${codes[@]}"; do printf "  %2d) %s\n" "$i" "$c"; ((i++)); done
  printf "Language [0-%d]: " "$((${#codes[@]}-1))"
  local n; read -r n
  [[ "$n" =~ ^[0-9]+$ && "$n" -lt "${#codes[@]}" ]] || return 0
  mkdir -p "$HOME/.config/clau" && echo "${codes[$n]}" > "$HOME/.config/clau/lang"
  CLAU_LANG=""; [[ "${codes[$n]}" != "auto" ]] && CLAU_LANG="${codes[$n]}"
  i18n_init
}

# Eine Endpunkt-Wahl (Liste, Nummer, einrichten). rc 0 = danach gibt es mehr eingerichtete Endpunkte als vorher, rc 1 = nichts neu.
# $1=1: Enter bricht ab (rc 2).
_endpunkt_einmal_einrichten() {
  local qq_arg="$OWL_BASE_URL" vorher nachher
  [[ "$qq_arg" == "$CLAU_QQ_PLATZHALTER" ]] && qq_arg=""
  vorher="$(python3 "$CLAU_DIR/endpunkte.py" anzahl "$qq_arg" 2>/dev/null || echo 0)"
  local -a ids=(); local id name sym detail i=0 mark
  while IFS=$'\t' read -r id name sym detail; do
    ids+=("$id"); i=$((i+1))
    case "$sym" in ok) mark="●" ;; down) mark="✗" ;; *) mark="○" ;; esac
    printf "  %2d) %s %-30s %s\n" "$i" "$mark" "$name" "$detail"
  done < <(python3 "$CLAU_DIR/endpunkte.py" liste "$qq_arg" 2>/dev/null)
  local c; printf "Nummer [1-%s], Enter=abbrechen: " "$i"; read -r c || return 2
  [[ "$c" =~ ^[0-9]+$ && "$c" -ge 1 && "$c" -le "${#ids[@]}" ]] || return 2
  case "${ids[$((c-1))]}" in
    qq) _endpoints_abfragen 1 ;;
    anthropic) python3 "$CLAU_DIR/providers.py" anthropic ;;
    *) python3 "$CLAU_DIR/providers.py" add "${ids[$((c-1))]}" ;;
  esac
  qq_arg="$OWL_BASE_URL"; [[ "$qq_arg" == "$CLAU_QQ_PLATZHALTER" ]] && qq_arg=""
  nachher="$(python3 "$CLAU_DIR/endpunkte.py" anzahl "$qq_arg" 2>/dev/null || echo 0)"
  [[ "$nachher" -gt "$vorher" ]]
}

# Erststart: ohne mindestens einen Endpunkt läuft ccclau nicht. Claude Code wird erkannt und darf (nach Frage) als
# Endpunkt dienen. Danach: „Noch einen einrichten?“ bis „nein“. Kein Endpunkt → ccclau beendet sich.
# Ohne Terminal, mit CLAU_SKIP_SETUP=1 oder wenn python3 fehlt, passiert nichts (nie aussperren).
_erststart_endpunkte() {
  [[ "${CLAU_SKIP_SETUP:-0}" == "1" ]] && return 0
  [[ -t 0 && -t 1 ]] || return 0
  local qq_arg="$OWL_BASE_URL" a n=0
  [[ "$qq_arg" == "$CLAU_QQ_PLATZHALTER" ]] && qq_arg=""
  [[ "$(python3 "$CLAU_DIR/endpunkte.py" status "$qq_arg" 2>/dev/null)" == "leer" ]] || return 0
  echo
  if _claude_an && { command -v claude >/dev/null 2>&1 || [[ -x "$HOME/.local/bin/claude" ]]; }; then
    printf "Claude Code wurde auf dem System erkannt. Darf es als Endpunkt (Anthropic) verwendet werden? [J/n]: "
    read -r a || return 0
    if [[ "${a:-j}" != [nN]* ]]; then
      python3 "$CLAU_DIR/providers.py" anthropic-abo && n=1
      [[ "$n" == "1" ]] && echo "  ✓ Anthropic (Claude Code) ist als Endpunkt eingerichtet."
    fi
  fi
  if [[ "$n" == "0" ]]; then
    echo "Es muss mindestens ein KI-/LLM-Endpunkt eingerichtet werden, um ccclau zu nutzen."
    echo "Bitte wähle:"
    local rc
    while [[ "$n" == "0" ]]; do
      rc=0; _endpunkt_einmal_einrichten || rc=$?
      if [[ "$rc" == "0" ]]; then n=1
      elif [[ "$rc" == "2" ]]; then
        echo "Kein Endpunkt eingerichtet – ccclau wird beendet. Neu starten mit: clau"
        exit 1
      else echo "Es wurde nichts eingerichtet. Bitte noch einmal wählen:"; fi
    done
  fi
  while true; do
    printf "Noch einen Endpunkt einrichten? [j/N]: "
    read -r a || break
    [[ "$a" == [jJyY]* ]] || break
    _endpunkt_einmal_einrichten || true
  done
  echo
}

choose_endpoint_menu() {
  while true; do
    local -a ids=() ; local id name sym detail i=0 mark
    echo
    echo "$(t clau.menu.endpoint.header)"
    while IFS=$'\t' read -r id name sym detail; do
      ids+=("$id"); i=$((i+1))
      case "$sym" in ok) mark="●" ;; down) mark="✗" ;; *) mark="○" ;; esac
      printf "  %2d) %s %-30s %s\n" "$i" "$mark" "$name" "$detail"
    done < <(python3 "$CLAU_DIR/endpunkte.py" liste "$OWL_BASE_URL" 2>/dev/null)
    echo "$(t clau.menu.endpoint.legend)"
    printf "$(t clau.menu.endpoint.prompt "$i")"
    local c; read -r c
    [[ "$c" =~ ^[0-9]+$ && "$c" -ge 1 && "$c" -le "${#ids[@]}" ]] || return 0
    case "${ids[$((c-1))]}" in
      qq) _endpoints_abfragen 1 ;;
      anthropic) python3 "$CLAU_DIR/providers.py" anthropic ;;
      *) python3 "$CLAU_DIR/providers.py" add "${ids[$((c-1))]}" ;;
    esac
  done
}

choose_settings_menu() {
  while true; do
    echo
    echo "$(t clau.menu.settings.header)"
    echo "$(t clau.menu.settings.backend "$(effective_backend)")"
    echo "$(t clau.menu.settings.bot)"
    echo "$(t clau.menu.settings.team "$(team_on && echo "AN — $(team_set_label)" || echo aus)")"
    echo "$(t clau.menu.settings.update)"
    echo "$(t clau.menu.settings.tmux "$([[ "${CLAU_TMUX:-0}" == "1" ]] && echo an || echo aus)")"
    ! _claude_an || echo "$(t clau.menu.settings.doctor "$(claude --version 2>/dev/null | cut -d' ' -f1)")"
    echo "$(t clau.menu.settings.update_claude)"
    echo "$(t clau.menu.settings.user "${QQ_USER}")"
    echo "$(t clau.menu.settings.gitea "$(_gitea_enabled && echo an || echo aus)")"
    echo "$(t clau.menu.settings.lang "$I18N_LANG")"
    echo "  o) An einem Overlord anmelden   (dieser Rechner wird von einem Server aus steuerbar)"
    echo "$(t clau.menu.settings.back)"
    printf "$(t clau.menu.settings.prompt)"
    local c; read -r c
    case "$c" in
      9) if [[ "$QQ_USER" == "master" ]]; then CLAU_QQ_USER=ccclau; else CLAU_QQ_USER=master; fi
         QQ_USER="$CLAU_QQ_USER"; save_config ;;
      g|G) choose_gitea_menu ;;
      o|O) "$0" --overlord beitreten || true; printf "Weiter mit Enter … "; read -r _ ;;
      l|L) choose_language_menu ;;
      1) choose_backend_interactive ;;
      3) choose_bot_settings ;;
      4) choose_team_settings ;;
      5) self_update; echo; echo "Bitte 'clau' erneut starten, um die neue Version zu nutzen."; exit 0 ;;
      6) if [[ "${CLAU_TMUX:-0}" == "1" ]]; then CLAU_TMUX=0; else CLAU_TMUX=1; _ensure_tmux || CLAU_TMUX=0; fi
         save_config ;;
      7) claude_doctor ;;
      8) claude_update || true ;;
      *) return 0 ;;
    esac
  done
}

choose_import_md_interactive() {
  local md_files=()
  while IFS= read -r f; do md_files+=("$f"); done < <(ls -1 ./*.md 2>/dev/null)
  local md_path=""
  if [[ "${#md_files[@]}" -gt 0 ]]; then
    echo
    echo ".md-Dateien in diesem Verzeichnis:"
    local mi=1 mf
    for mf in "${md_files[@]}"; do
      printf "  %2d) %s\n" "$mi" "$mf"
      ((mi++))
    done
    printf "Auswahl [1-%d] oder eigener Pfad, Enter=Abbrechen: " "${#md_files[@]}"
    local md_choice; read -r md_choice
    if [[ "$md_choice" =~ ^[0-9]+$ && "$md_choice" -ge 1 && "$md_choice" -le "${#md_files[@]}" ]]; then
      md_path="${md_files[$((md_choice-1))]}"
    else
      md_path="$md_choice"
    fi
  else
    printf "Pfad zur .md-Datei: "
    read -r md_path
  fi
  if [[ -z "$md_path" || ! -f "$md_path" ]]; then
    echo "Datei nicht gefunden: $md_path" >&2
    return 1
  fi
  run_import_md "$md_path"
}


# --- Git-Helfer ---

ensure_git_repo() {
  if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "Dieses Verzeichnis ist kein Git-Repository." >&2
    exit 1
  fi
}

git_has_changes() {
  [[ -n "$(git status --porcelain 2>/dev/null)" ]]
}

ask_yes_no() {
  local prompt="$1"
  # Bei Autonomie-Level 0: immer automatisch ja
  if [[ "${INTERACTION_LEVEL:-2}" -eq 0 ]]; then
    echo "${prompt} [auto-ja bei Level 0]"
    return 0
  fi
  local answer
  while true; do
    printf "%s [j/n]: " "$prompt"
    read -r answer
    case "${answer,,}" in
      j|ja|y|yes) return 0 ;;
      n|nein|no) return 1 ;;
      *) echo "Bitte j oder n eingeben." ;;
    esac
  done
}

run_git_up() {
  ensure_git_repo

  echo "Git-Status:"
  git status --short || true
  echo

  if git_has_changes; then
    if ask_yes_no "Uncommitted Änderungen vorhanden. Commit & Push?"; then
      local msg
      if [[ "${INTERACTION_LEVEL:-2}" -eq 0 ]]; then
        msg="Update via clau --git-up"
      else
        printf "Commit-Message: "
        read -r msg
        if [[ -z "$msg" ]]; then
          msg="Update via clau --git-up"
        fi
      fi
      git add -A
      git commit -m "$msg"
    else
      echo "Abgebrochen."
      exit 1
    fi
  else
    echo "Keine lokalen Änderungen zu committen."
  fi

  local branch
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "main")"

  echo
  echo "Hole aktuellen Stand von origin/$branch (git pull --rebase)..."
  git pull --rebase || echo "Hinweis: git pull --rebase fehlgeschlagen, bitte manuell prüfen."

  echo
  echo "Push zu origin/$branch..."
  if git push; then
    echo "Push erfolgreich."
  else
    echo "Normaler Push fehlgeschlagen."
    if ask_yes_no "Soll 'git push --force-with-lease' versucht werden?"; then
      git push --force-with-lease
      echo "Force-Push (mit lease) ausgeführt."
    else
      echo "Kein Force-Push durchgeführt."
      exit 1
    fi
  fi
}

run_git_down_local() {
  ensure_git_repo

  if git_has_changes; then
    echo "WARNUNG: Es gibt lokale uncommitted Änderungen:"
    git status --short || true
    if ! ask_yes_no "Trotzdem von origin holen (git pull --rebase)?"; then
      echo "Abgebrochen."
      exit 1
    fi
  fi

  local branch
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "main")"

  echo "Hole aktuellen Stand von origin/$branch (git pull --rebase)..."
  git pull --rebase
}

run_git_down_repo() {
  local repo_name="$1"

  if [[ -z "$repo_name" ]]; then
    echo "--git-down NAME erwartet einen Repository-Namen (z.B. owlAPI)" >&2
    exit 1
  fi

  local github_user="DavidFroe"
  local repo_url="git@github.com:${github_user}/${repo_name}.git"

  echo "Ziel-Repository (SSH): $repo_url"
  echo

  if [[ -d ".git" ]]; then
    echo "Hinweis: Dieses Verzeichnis ist bereits ein Git-Repository:"
    git status --short 2>/dev/null || true
    if ! ask_yes_no "Bestehendes Repository durch $repo_url ersetzen?"; then
      echo "Abgebrochen."
      exit 1
    fi
  fi

  echo "Aktueller Inhalt von $(pwd):"
  ls -A

  if ! ask_yes_no "Alle bestehenden Dateien entfernen und $repo_url hierher klonen?"; then
    echo "Abgebrochen."
    exit 1
  fi

  local ts backup_name
  ts="$(date +%Y%m%d_%H%M%S)"
  backup_name="../backup_$(basename "$(pwd)")_${ts}.tar.gz"

  echo "Erstelle Backup in: $backup_name"
  tar -czf "$backup_name" . || echo "Hinweis: Backup möglicherweise unvollständig."

  echo "Lösche aktuellen Inhalt..."
  find . -mindepth 1 -maxdepth 1 -exec rm -rf {} \; 2>/dev/null

  echo "Initialisiere Git-Repository..."
  git init -b main

  git remote add origin "$repo_url"

  echo "Hole Daten von origin..."
  git fetch origin

  echo "Checkout von origin/main..."
  git checkout -t origin/main 2>/dev/null || git checkout main || git checkout -b main origin/main

  echo "Fertig: $repo_url ist jetzt in $(pwd) ausgecheckt."
  echo "Backup des alten Inhalts liegt in: $backup_name"
}

parse_args() {
  [[ $# -eq 1 && ( "$1" == "p" || "$1" == "panel" ) ]] && set -- --panel      # clau p = direkt ins Panel
  if [[ $# -eq 3 && "$1" =~ ^[0-9]+$ && "$2" =~ ^[0-9a-zA-Z]+$ && "$3" =~ ^[1-5]$ ]]; then
    ACTION="quick"; QUICK_SPEC="$1 $2 $3"; return 0           # clau 7 2 1 = Session 7, Modell 2, Harness 1
  fi
  if [[ $# -eq 2 && "$1" =~ ^[0-9]+$ && "$2" =~ ^[0-9a-zA-Z]$ ]]; then
    ACTION="quick"; QUICK_SPEC="$1 $2 1"; return 0            # clau 7 2 = Session 7, Modell 2, Claude Code
  fi
  if [[ $# -eq 1 && "$1" =~ ^[0-9]+$ && ! "$1" =~ ^[1-9][0-9ab][1-5]$ && ! "$1" =~ ^[1-9][0-9][0-9ab][1-5]$ && ! "$1" =~ ^[1-9][0-9][0-9][0-9ab][1-5]$ ]]; then
    ACTION="session-menu"; SESSION_MENU_NR="$1"; return 0     # clau 7 = Session 7 sofort fortsetzen (CLAU_SESSION_MENUE=1: Aktionsmenü)
  fi
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --help|-h)
        print_help
        exit 0
        ;;
      --usage)
        # clau --usage [SESSION-ID]: Token je Modell (gesamt/aktuell/letzte Aktion)
        _usage_report "${2:-}"
        exit 0
        ;;
      --install)
        install_self
        exit 0
        ;;
      --uninstall)
        uninstall_self
        exit 0
        ;;
      --self-update)
        self_update
        exit 0
        ;;
      --setup-endpoints)
        _endpoints_abfragen 1
        exit 0
        ;;
      --setup-providers)
        local _prc=0; python3 "$CLAU_DIR/providers.py" setup || _prc=$?
        exit "$_prc"
        ;;
      --doctor)
        claude_doctor
        exit 0
        ;;
      --claude-update)
        claude_update
        exit $?
        ;;
      --model)
        if [[ -z "${2:-}" ]]; then
          echo "--model erwartet eine Zahl (1=haiku, 2=sonnet, 3=opus, 4=fable)" >&2
          exit 1
        fi
        model_from_number "$2"
        save_config
        echo "Standardmodell gesetzt auf: $CLAU_MODEL"
        exit 0
        ;;
      -m|--mdl)
        if [[ -z "${2:-}" ]]; then
          echo "-m/--mdl erwartet ein Modell: haiku|sonnet|opus|fable|owl:<ID>" >&2
          exit 1
        fi
        normalize_model_name "$2"
        shift 2
        ;;
      --backend)
        if [[ -z "${2:-}" || ( "$2" != "claude" && "$2" != "opencode" && "$2" != "atomic" && "$2" != "pi" ) ]]; then
          echo "--backend erwartet: claude|opencode|atomic|pi" >&2
          exit 1
        fi
        [[ "$2" != claude ]] || _claude_noetig "--backend claude" || exit 1
        CLI_BACKEND_OVERRIDE="$2"
        shift 2
        ;;
      --take)
        if [[ -z "${2:-}" ]]; then
          echo "--take erwartet eine Session-ID" >&2
          exit 1
        fi
        CLAU_SESSION_ID="$2"
        save_config
        echo "Feste Session-ID gesetzt auf: $CLAU_SESSION_ID"
        exit 0
        ;;
      --forget)
        CLAU_SESSION_ID=""
        save_config
        echo "Feste Session-ID entfernt."
        exit 0
        ;;
      --pick-model)
        # Für Qode (/model): Modellmenü von clau zeigen und die Wahl in eine Datei schreiben:
        #   --pick-model <Datei> [<owl:ID>]   (mit ID kein Menü, nur Kontextgröße ermitteln)
        ACTION="pick-model"; PICK_MODEL_FILE="${2:-}"; PICK_MODEL_SPEC="${3:-}"
        [[ -n "$PICK_MODEL_FILE" ]] || { echo "--pick-model erwartet eine Ausgabedatei" >&2; exit 1; }
        shift $(( $# >= 3 ? 3 : $# ))
        ;;
      --gui)
        ACTION="gui"
        shift
        ;;
      --sessions-json)
        # JSON-Zeile pro Session (für die GUI): --sessions-json [here|all]
        ACTION="sessions-json"
        SESSIONS_JSON_SCOPE="${2:-here}"
        [[ "$SESSIONS_JSON_SCOPE" == "here" || "$SESSIONS_JSON_SCOPE" == "all" ]] || SESSIONS_JSON_SCOPE="here"
        shift
        [[ $# -gt 0 && "${1:0:1}" != "-" ]] && shift
        ;;
      --set-model)
        # Dauerhaftes Modell setzen (GUI): haiku|sonnet|opus|fable|owl:<ID>
        if [[ -z "${2:-}" ]]; then
          echo "--set-model erwartet: haiku|sonnet|opus|fable|owl:<ID>" >&2
          exit 1
        fi
        case "$2" in
          haiku|sonnet|opus|fable) _claude_noetig "--set-model $2 (Claude-Abo)" || exit 1; CLAU_MODEL="$2"; CLAU_BACKEND="claude" ;;
          owl:*) CLAU_MODEL="$2"; CLAU_BACKEND="claude" ;;
          *) echo "--set-model: ungültiges Modell: $2" >&2; exit 1 ;;
        esac
        save_config
        echo "Standardmodell gesetzt auf: $CLAU_MODEL"
        exit 0
        ;;
      --rename)
        if [[ -z "${2:-}" || -z "${3:-}" ]]; then
          echo "--rename erwartet: <Session-ID> <Name>" >&2; exit 1
        fi
        _set_session_title "$(_claude_projects_dir)/$(_project_hash_for)" "$2" "$3"
        echo "✓ Session umbenannt."
        exit 0
        ;;
      --export-md)
        if [[ -z "${2:-}" ]]; then
          echo "--export-md erwartet: <Session-ID>" >&2; exit 1
        fi
        local _esf; _esf="$(_session_file_for_id "$2")" || { echo "Session nicht gefunden: $2" >&2; exit 1; }
        local _eout; _eout="$(_session_export_md "$_esf")"
        [[ -n "$_eout" ]] && echo "✓ Exportiert: $_eout" || { echo "✗ Export fehlgeschlagen." >&2; exit 1; }
        exit 0
        ;;
      --delete-session)
        if [[ -z "${2:-}" ]]; then
          echo "--delete-session erwartet: <Session-ID>" >&2; exit 1
        fi
        local _dsf; _dsf="$(_session_file_for_id "$2")" || { echo "Session nicht gefunden: $2" >&2; exit 1; }
        rm -f "$_dsf"
        _delete_session_title "$(_claude_projects_dir)/$(_project_hash_for)" "$2"
        if [[ "${CLAU_SESSION_ID:-}" == "$2" ]]; then CLAU_SESSION_ID=""; save_config; fi
        echo "✓ Session gelöscht."
        exit 0
        ;;
      --spawn)
        shift
        _spawn_cmd "$@"
        exit $?
        ;;
      --rollen)
        shift
        exec python3 "$CLAU_DIR/rollen.py" "$@"
        ;;
      --pi-install)
        # nur pi holen (GitHub-Release, SHA256 geprüft) – für pi-Subagenten, ohne clau neu zu installieren
        _ensure_pi; exit $?
        ;;
      --pi-sub-json)
        # Für den Sitzungsdienst: MCP-Eintrag pi-Subagenten (Modell, optional großes Modell) als JSON;
        # Presets über die Umgebung CLAU_PI_SUB_PRESETS="name=owl:279 …"
        shift
        CLAU_PI_SUB=1 CLAU_PI_SUB_MODEL="${1:-}" CLAU_PI_SUB_GROSS="${2:-}" _pi_sub_server_json
        exit $?
        ;;
      --fortschritt)
        shift
        exec python3 "$CLAU_DIR/clau_fortschritt.py" "$@"
        ;;
      --panel)
        choose_panel
        exit 0
        ;;
      --systemstatus)
        exec python3 "$CLAU_DIR/systemstatus.py" pruefen
        ;;
      --gateway)
        shift
        exec python3 "$CLAU_DIR/clau_gateway.py" "$@"
        ;;
      --anbieter)
        shift
        cd "$CLAU_DIR" && exec python3 -m anbieter "$@"
        ;;
      --spawn-list)
        _spawn_list "${2:-}"
        exit 0
        ;;
      --spawn-stop)
        _spawn_stop "${2:-}"
        exit $?
        ;;
      --spawn-post)                   # Meldungen der Subagenten abholen: clau --spawn-post [<Master>] [--behalten]
        shift
        _spawn_post "$@"
        exit $?
        ;;
      --spawn-send)                   # Text sicher in eine Sitzung schicken: clau --spawn-send <id8|Name> <Text|->
        _spawn_send "${2:-}" "${3-}"
        exit $?
        ;;
      --spawn-result)                 # Auswertung einer Spawn-Sitzung: clau --spawn-result <id8|Name> [--json] [--wait [Sek]]
        shift
        exec python3 "$CLAU_DIR/spawn_auswertung.py" "$@"
        ;;
      --spawn-budget)                 # Budget ansehen/aufstocken: clau --spawn-budget <id8|Name> [--usd 5] [--tokens N]
        shift
        exec python3 "$CLAU_DIR/spawn_budget.py" "$@"
        ;;
      --modelle)                      # Live-Modellliste der Middleware (Cache nur als Rückfall)
        shift
        exec python3 "$CLAU_DIR/modelle_live.py" modelle "$@"
        ;;
      --anbieter-status)              # Zustand je Anbieter/Endpunkt, live
        shift
        exec python3 "$CLAU_DIR/modelle_live.py" anbieter "$@"
        ;;
      --a2a-list)
        python3 -c '
import sys
sys.path.insert(0, sys.argv[1])
import a2a_store as st
for a in st.agenten():
    print("%-24s %-12s %-22s seit %s" % (a["name"], a.get("rolle") or "-", a.get("modell") or "-", a["seit"]))' "$CLAU_DIR"
        exit $?
        ;;
      --a2a-server)
        shift
        exec python3 "$CLAU_DIR/a2a_server.py" "$@"
        ;;
      --tools-api)
        shift
        exec python3 "$CLAU_DIR/clau_tools_api.py" "$@"
        ;;
      --webui)
        shift
        _webui_cmd "$@"
        exit $?
        ;;
      --sitzungen)
        # clau --sitzungen [liste] → Plugin-Sitzungen des Sitzungsdienstes
        shift
        exec python3 "$CLAU_DIR/clau_sitzungen.py" liste "$@"
        ;;
      --sitzungen-dienst)
        # clau --sitzungen-dienst install|status|stop → systemd-Userdienst
        shift
        _sitzungen_dienst "$@"
        exit $?
        ;;
      --plugin-add|--mcp-add)
        # clau --plugin-add|--mcp-add <git-url oder Pfad> [name] [--befehl "…"] [--yes] → plugins.py add
        shift
        exec python3 "$PLUGINS_SCRIPT" add "$@"
        ;;
      --claude-status)
        exec python3 "$CLAU_DIR/claude_schalter.py" status
        ;;
      --plugin-list)
        exec python3 "$PLUGINS_SCRIPT" repo-list
        ;;
      --plugin-update)
        # clau --plugin-update [name] → plugins.py update
        shift
        exec python3 "$PLUGINS_SCRIPT" update "$@"
        ;;
      --plugin-remove)
        # clau --plugin-remove <name> [--yes] → plugins.py remove (stoppt vorher den Dienst)
        local _rn _rd
        _rn="${2:-}"
        if [[ -n "$_rn" ]]; then
          _rd="$(python3 "$PLUGINS_SCRIPT" dienst "$_rn")"
          [[ -n "$_rd" ]] && systemctl --user disable --now "$_rd" 2>/dev/null || true
          python3 "$PLUGINS_SCRIPT" setze-aktiv "$_rn" 0 2>/dev/null || true
        fi
        shift
        exec python3 "$PLUGINS_SCRIPT" remove "$@"
        ;;
      --plugin-setup)
        # clau --plugin-setup <name> → plugins.py einrichten (interaktiv)
        shift
        exec python3 "$PLUGINS_SCRIPT" einrichten "$@"
        ;;
      --plugin-on|--plugin-off)
        # clau --plugin-on|--plugin-off <name> → dauerhaft (global, reboot-fest) ein-/ausschalten
        local _pw="1" _pn="${2:-}"
        [[ "$1" == "--plugin-off" ]] && _pw="0"
        if [[ "$_pn" == claude && "$_pw" == "0" ]]; then     # geht auch ohne installierte Plugin-Dateien
          python3 "$PLUGINS_SCRIPT" setze-aktiv claude 0
          echo "Plugin claude ausgeschaltet (dauerhaft)."; exit 0
        fi
        if [[ -z "$_pn" ]] || ! python3 "$PLUGINS_SCRIPT" list | cut -f1 | grep -qxF -- "$_pn"; then
          echo "Unbekanntes Plugin: '${_pn}'. Vorhanden: $(python3 "$PLUGINS_SCRIPT" list | cut -f1 | tr '\n' ' ')" >&2
          exit 1
        fi
        _plugin_zustand_setzen "$_pn" "$_pw"
        if [[ "$_pw" == "1" ]]; then
          echo "Plugin $_pn eingeschaltet (dauerhaft)."
          if [[ "$_pn" == claude ]]; then unset _CLAUDE_WERT; _ensure_claude_code || true; fi
          if _plugin_hat_einrichtung "$_pn" && _plugin_einrichtung_unvollstaendig "$_pn"; then
            if [[ -t 0 ]]; then python3 "$PLUGINS_SCRIPT" einrichten "$_pn"
            else echo "Hinweis: Einrichtung fehlt noch → clau --plugin-setup $_pn"; fi
          fi
        else
          echo "Plugin $_pn ausgeschaltet (dauerhaft)."
        fi
        exit 0
        ;;
      --plugin-agent)
        # clau --plugin-agent <name> [-m MODELL] [--harness claude]
        shift
        local _an="" _am="" _ah=""
        while [[ $# -gt 0 ]]; do
          case "$1" in
            -m) _am="${2:-}"; shift 2 ;;
            --harness) _ah="${2:-}"; shift 2 ;;
            *) [[ -z "$_an" ]] && _an="$1"; shift ;;
          esac
        done
        [[ -n "$_an" ]] || { echo "--plugin-agent erwartet: <name> [-m MODELL] [--harness claude]" >&2; exit 1; }
        _plugin_agent_starten "$_an" "$_am" "$_ah"
        exit $?
        ;;
      --tmux-pin)
        if [[ -z "${2:-}" || -z "${3:-}" ]]; then
          echo "--tmux-pin erwartet: <Session-ID> <on|off>" >&2; exit 1
        fi
        case "${3:-}" in
          on|1|true) _session_tmux_set "$2" 1; echo "✓ In tmux fixiert." ;;
          off|0|false) _session_tmux_set "$2" 0; echo "✓ Nicht mehr in tmux fixiert." ;;
          *) echo "--tmux-pin: <on|off> erwartet" >&2; exit 1 ;;
        esac
        exit 0
        ;;
      --clear-model)
        CLAU_MODEL=""
        save_config
        echo "Gespeichertes Modell entfernt."
        exit 0
        ;;
      --current)
        show_current
        exit 0
        ;;
      --sudo)
        toggle_sudo
        exit 0
        ;;
      --list)
        ACTION="list"
        shift
        ;;
      --resume)
        if [[ -z "${2:-}" || "${2:0:1}" == "-" ]]; then
          ACTION="list"   # ohne ID → Resume-Picker
          shift
        else
          ACTION="resume"
          RESUME_SESSION_ID="$2"
          shift 2
        fi
        ;;
      --compact)
        ACTION="compact"
        shift
        ;;
      --import-md)
        if [[ -z "${2:-}" ]]; then
          echo "--import-md erwartet einen Dateipfad" >&2
          exit 1
        fi
        ACTION="import-md"
        IMPORT_MD_FILE="$2"
        shift 2
        ;;
      --all-sessions)
        ACTION="all-sessions"
        shift
        ;;
      --running-sessions)
        ACTION="running-sessions"
        shift
        ;;
      --tmux-inner)
        # intern: Start innerhalb der tmux-Sitzung (siehe _tmux_wrap).
        # Einmal-Wahl aus dem Startskript übernehmen und aus der Umgebung nehmen (nicht an Unteraufrufe vererben)
        CLI_MODEL_OVERRIDE="${CLAU_TMUX_CLI_MODEL_OVERRIDE:-}"
        CLI_BACKEND_OVERRIDE="${CLAU_TMUX_CLI_BACKEND_OVERRIDE:-}"
        [[ -z "${CLAU_TMUX_START_PROMPT_FILE:-}" || ! -r "${CLAU_TMUX_START_PROMPT_FILE:-}" ]] || CLAU_TMUX_START_PROMPT="$(cat "$CLAU_TMUX_START_PROMPT_FILE")"   # Sandbox: Auftrag liegt als Datei bereit
        _START_PROMPT="${CLAU_TMUX_START_PROMPT:-}"
        _BUDGET_T="${CLAU_TMUX_BUDGET_TOKENS:-}"; _BUDGET_U="${CLAU_TMUX_BUDGET_USD:-}"; _BUDGET_ID="${CLAU_TMUX_BUDGET_ID:-}"   # nur für den Proxy dieser Sitzung, nicht an Unter-Agenten vererben
        unset CLAU_TMUX_BUDGET_TOKENS CLAU_TMUX_BUDGET_USD CLAU_TMUX_BUDGET_ID
        _SHOT_URL_INNER="${CLAU_TMUX_SHOT_URL:-}"; unset CLAU_TMUX_SHOT_URL      # MCP-Adresse des Screenshot-Dienstes (nur diese Sitzung)
        EFFORT_LEVEL="${CLAU_TMUX_EFFORT:-${EFFORT_LEVEL:-}}"
        # Werkzeugliste des Spawns (nur diese Built-in-Werkzeuge): Claude-Modelle --tools, owl-Modelle CLAU_OWL_TOOLS
        CLAU_SPAWN_TOOLS="${CLAU_TMUX_TOOLS:-}"
        [[ -z "$CLAU_SPAWN_TOOLS" ]] || CLAU_OWL_TOOLS="$CLAU_SPAWN_TOOLS"
        unset CLAU_TMUX_CLI_MODEL_OVERRIDE CLAU_TMUX_CLI_BACKEND_OVERRIDE CLAU_TMUX_START_PROMPT CLAU_TMUX_START_PROMPT_FILE CLAU_TMUX_EFFORT CLAU_TMUX_TOOLS
        ACTION="tmux-inner"; TMUX_INNER_ACTION="${2:-resume}"; TMUX_INNER_SID="${3:-}"; TMUX_INNER_NAME="${4:-}"
        shift $(( $# < 4 ? $# : 4 ))
        ;;
      --tg-token)
        ACTION="tg-token"
        shift
        ;;
      --tg-setup)
        ACTION="tg-setup"
        shift
        ;;
      --tg-test)
        ACTION="tg-test"
        shift
        ;;
      --tg-whoami)
        ACTION="tg-whoami"
        shift
        ;;
      --tg-bot)
        ACTION="tg-bot"
        shift
        ;;
      --mirror)
        ACTION="mirror"
        shift
        ;;
      --lang)
        CLAU_LANG="${2:-}"; i18n_init
        shift 2 || shift $#
        ;;
      --api)
        ACTION="api"
        shift
        ;;
      --api-stop)
        ACTION="api-stop"
        shift
        ;;
      --tg-pump)
        ACTION="tg-pump"
        TG_PUMP_ARGS=("${2:-}" "${3:-}" "${4:-}")
        shift 4 || shift $#
        ;;
      --tg-hooks-off)
        ACTION="tg-hooks-off"
        shift
        ;;
      --tg-hook)
        ACTION="tg-hook"
        shift
        ;;
      --new)
        ACTION="new"
        shift
        ;;
      --verfolgen)
        # clau --verfolgen [--port P] status|lesen [seit]|live|an|aus → Denkprotokoll/Fortschritt des laufenden owl_proxy
        shift
        exec python3 "$CLAU_DIR/aktivitaet.py" ctl "$@"
        ;;
      --eskalation)
        # clau --eskalation [--port P] status|an|aus|jetzt|zurueck|ziel <id>|set k=v → laufender owl_proxy
        shift
        exec python3 "$CLAU_DIR/eskalation.py" ctl "$@"
        ;;
      --delegate)
        # clau --delegate <start|status|result|wait|more|stop|list> ... → clau_delegate.py
        shift
        exec python3 "$CLAU_DIR/clau_delegate.py" "$@"
        ;;
      --bot)
        # Telegram-Bot (nanobot-Frontend): ohne Befehl geführte Einrichtung, sonst front_instanz.py <befehl>
        shift
        [[ $# -gt 0 ]] || set -- einrichten
        exec python3 "$CLAU_DIR/front_instanz.py" "$@"
        ;;
      --overlord-agent)
        # Gegenstelle auf dem Zielrechner: clau --overlord-agent <befehl> '<json>' → überlord.py agent
        shift
        exec python3 "$OVERLORD_SCRIPT" agent "$@"
        ;;
      --overlord)
        # Subbefehle: add|list|remove|test|authline|run|status-all|panel → overlord.py; sonst Overlord-Sitzung
        shift
        case "${1:-}" in
          add|list|remove|test|authline|run|status-all|panel|sitzungen|server|beitreten|leuchtfeuer|suchen|koppeln)
            exec python3 "$OVERLORD_SCRIPT" "$@"
            ;;
          *)
            ACTION="overlord"
            ;;
        esac
        ;;
      --headless)
        HEADLESS=1
        shift
        ;;
      -p|--prompt)
        PROMPT_TEXT="${2:-}"
        if [[ -z "$PROMPT_TEXT" ]]; then
          echo "--prompt erwartet einen Text" >&2
          exit 1
        fi
        shift 2
        ;;
      -f|--folder)
        TARGET_DIR="${2:-}"
        if [[ -z "$TARGET_DIR" ]]; then
          echo "--folder erwartet einen Pfad" >&2
          exit 1
        fi
        shift 2
        ;;
      --effort)
        EFFORT_LEVEL="${2:-}"
        case "$EFFORT_LEVEL" in
          low|medium|high|max) ;;
          *) echo "--effort erwartet low|medium|high|max" >&2; exit 1 ;;
        esac
        shift 2
        ;;
      --weiter)
        # Folgeaufgabe im selben Projekt: letzte Sitzung im Ordner fortsetzen (Kontext + Cache bleiben)
        HEADLESS_WEITER=1
        shift
        ;;
      --max-turns)
        MAX_TURNS="${2:-}"
        [[ "$MAX_TURNS" =~ ^[0-9]+$ ]] || { echo "--max-turns erwartet eine Zahl" >&2; exit 1; }
        shift 2
        ;;
      --max-budget-usd)
        MAX_BUDGET_USD="${2:-}"
        if [[ -z "$MAX_BUDGET_USD" ]]; then
          echo "--max-budget-usd erwartet einen Wert" >&2
          exit 1
        fi
        shift 2
        ;;
      --dangerously-skip-permissions)
        DANGEROUS_SKIP=1
        shift
        ;;
      --interaction)
        INTERACTION_LEVEL="${2:-}"
        case "$INTERACTION_LEVEL" in
          0|1|2) CLAU_INTERACTION_LEVEL="$INTERACTION_LEVEL" ;;
          *) echo "--interaction erwartet 0, 1 oder 2" >&2; exit 1 ;;
        esac
        shift 2
        ;;
      --git-up)
        ACTION="git-up"
        shift
        ;;
      --git-down)
        if [[ -n "${2:-}" && "${2:0:1}" != "-" ]]; then
          GIT_ACTION="remote-down"
          GIT_REPO_NAME="$2"
          shift 2
        else
          ACTION="git-down-local"
          shift
        fi
        ;;
      -*)
        echo "Unbekannte Option: $1" >&2
        echo
        print_help
        exit 1
        ;;
      [1-9][0-9ab][1-5]|[1-9][0-9][0-9ab][1-5]|[1-9][0-9][0-9][0-9ab][1-5])
        if [[ $# -eq 1 ]]; then ACTION="quick"; QUICK_SPEC="$1"; shift
        else PROMPT_TEXT="$*"; HEADLESS=1; QUICK_TASK=1; break; fi
        ;;
      *)
        # Kurzauftrag: clau "zeige mir alle Dateien im Home" -- alles ab hier
        # ist der Prompt, läuft wie --headless im aktuellen Ordner.
        PROMPT_TEXT="$*"
        HEADLESS=1
        QUICK_TASK=1
        break
        ;;
    esac
  done
}

ACTION="interactive"
RESUME_SESSION_ID=""
QUICK_TASK=0
TG_PUMP_ARGS=("" "" "")

load_config
i18n_init
parse_args "$@"

if [[ "${ACTION}" == "tg-pump" ]]; then
  tg_pump "${TG_PUMP_ARGS[0]}" "${TG_PUMP_ARGS[1]}" "${TG_PUMP_ARGS[2]}"
  exit 0
fi

# Telegram-Hook: sofort abarbeiten (kein Update-Check, kein Menü) — muss schnell sein
if [[ "${ACTION}" == "tg-hook" ]]; then
  tg_hook
  exit 0
fi

# Update-Check nur für interaktive Läufe (nicht headless/CI/tg)
case "${ACTION}" in
  tg-token|tg-setup|tg-test|tg-whoami|tg-bot|tg-hooks-off|mirror|tg-pump|api|api-stop|gui|sessions-json) : ;;
  *) [[ "${HEADLESS:-0}" -eq 1 ]] || check_for_updates ;;
esac

# Erststart: mindestens ein Endpunkt nötig (Claude Code erkennen, sonst Auswahl); QuiteQue wird nur auf Wunsch abgefragt
[[ "${ACTION}" == "interactive" && "${HEADLESS:-0}" -ne 1 ]] && _erststart_endpunkte

# Fernsteuerung im Hintergrund (nur mit CLAU_API=1, nicht für Hilfsaufrufe)
case "${ACTION}" in
  tg-*|mirror|api|api-stop|gui|sessions-json) : ;;
  *) [[ "${HEADLESS:-0}" -eq 1 ]] || api_daemon_ensure ;;
esac

case "${ACTION}" in
  list)
    ensure_model
    run_resume_picker
    ;;
  resume)
    ensure_model
    run_resume_id "$RESUME_SESSION_ID"
    ;;
  compact)
    run_compact
    ;;
  quick)
    run_quick_start $QUICK_SPEC || exit 1
    ;;
  session-menu)
    ensure_model
    if _smline="$(_line_for_nr "$SESSION_MENU_NR")"; then
      [[ "${CLAU_SESSION_MENUE:-0}" == "1" ]] || SA_DIREKT=1       # CLAU_SESSION_MENUE=1 clau 7 = altes Aktionsmenü
      session_action_menu "$_smline"
    else
      echo "Es gibt keine Session mit der Nummer $SESSION_MENU_NR (Liste: clau → m)." >&2; exit 1
    fi
    ;;
  import-md)
    run_import_md "$IMPORT_MD_FILE" || exit 1
    ;;
  all-sessions)
    choose_all_sessions
    ;;
  running-sessions)
    choose_all_sessions running
    ;;
  tmux-inner)
    if [[ "$TMUX_INNER_ACTION" == "new" ]]; then
      NEW_SESSION_ARGS=(--session-id "$TMUX_INNER_SID" --name "$(_name_sauber "$TMUX_INNER_NAME")")
      _session_tools_apply "$TMUX_INNER_SID"   # Tools/MCP nur für diese Session (z.B. mcp: aus der Vorlage)
      run_new_session
    else
      _START_PROMPT=""      # Fortsetzen nach Absturz: Auftrag nicht erneut senden
      run_resume_id "$TMUX_INNER_SID"
    fi
    ;;
  tg-token)
    tg_token
    ;;
  tg-setup)
    tg_setup
    ;;
  tg-test)
    tg_test
    ;;
  tg-hooks-off)
    tg_hooks_off
    ;;
  mirror)
    tg_mirror
    ;;
  api)
    run_api_server
    ;;
  api-stop)
    api_daemon_stop
    ;;
  overlord)
    # Overlord-Sitzung: neue Sitzung mit Overlord-MCP + Systemhinweis
    CLAU_OVERLORD=1
    echo "Overlord-Sitzung: du steuerst die konfigurierten Rechner per MCP."
    run_new_session
    ;;
  pick-model)
    # Nichts dauerhaft ändern: Wahl gilt nur für die laufende Qode-Sitzung
    save_config() { :; }
    if [[ -n "$PICK_MODEL_SPEC" ]]; then normalize_model_name "$PICK_MODEL_SPEC"; CLAU_MODEL="$CLI_MODEL_OVERRIDE"; else choose_model_interactive; fi
    _pm_id="${CLAU_MODEL#owl:}"
    printf '%s\t%s\n' "$CLAU_MODEL" "$(is_owl_model "$CLAU_MODEL" && session_context_window "$_pm_id")" > "$PICK_MODEL_FILE"
    ;;
  gui)
    if [[ ! -f "$CLAU_GUI_SCRIPT" ]]; then
      echo "Fehler: GUI-Skript nicht gefunden: $CLAU_GUI_SCRIPT" >&2
      exit 1
    fi
    exec python3 "$CLAU_GUI_SCRIPT"
    ;;
  sessions-json)
    export CLAU_SCAN_JSON=1
    case "${SESSIONS_JSON_SCOPE:-here}" in
      all) _all_sessions_scan ;;
      *)   _here_sessions_scan ;;
    esac
    ;;
  tg-whoami)
    tg_whoami
    ;;
  tg-bot)
    tg_bot
    ;;
  new)
    if [[ "$HEADLESS" -eq 1 ]]; then
      if [[ -n "${TARGET_DIR:-}" ]]; then
        run_headless_in_dir "$TARGET_DIR"
      else
        run_headless_here
      fi
    else
      if [[ -n "${TARGET_DIR:-}" ]]; then
        run_new_project_interactive "$TARGET_DIR"
      else
        run_new_session
      fi
    fi
    ;;
  git-up)
    run_git_up
    ;;
  git-down-local)
    run_git_down_local
    ;;
  interactive)
    if [[ "$GIT_ACTION" == "remote-down" ]]; then
      run_git_down_repo "$GIT_REPO_NAME"
    elif [[ "$HEADLESS" -eq 1 ]]; then
      if [[ -n "${TARGET_DIR:-}" ]]; then
        run_headless_in_dir "$TARGET_DIR"
      else
        run_headless_here
      fi
    else
      interactive_start
    fi
    ;;
  *)
    echo "Unbekannte Aktion: $ACTION" >&2
    exit 1
    ;;
esac
