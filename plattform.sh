# Plattform-Unterschiede (wird von clau.sh eingebunden). Unter Linux passiert hier nichts.
# Windows = Git Bash (MSYS) mit nativem Python und nativem Claude Code, ohne tmux/node/setsid.

CLAU_WINDOWS=0
case "${OSTYPE:-}" in msys*|cygwin*) CLAU_WINDOWS=1 ;; esac

_is_windows() { [[ "$CLAU_WINDOWS" == 1 ]]; }

# Prozess vom Terminal lösen (setsid fehlt in Git Bash)
_detach() { if command -v setsid >/dev/null 2>&1; then setsid nohup "$@"; else nohup "$@"; fi; }

# Taugt "$@" als Python >= 3.8? Die Windows-Store-Platzhalter (WindowsApps) tun nur so.
_clau_python_ok() {
  local p; p="$(command -v "$1" 2>/dev/null)" || return 1
  [[ "$p" != *WindowsApps* ]] || return 1
  "$@" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1
}

# Gibt den Aufruf zeilenweise aus (Programm, ggf. Argument): CLAU_PYTHON, python3, python, py -3,
# übliche Installationsorte, Registry.
_clau_find_python() {
  local c d
  if [[ -n "${CLAU_PYTHON:-}" ]]; then
    c="$CLAU_PYTHON"; [[ "$c" == *\\* ]] && c="$(cygpath -u "$c")"
    _clau_python_ok "$c" && { echo "$c"; return 0; }
    echo "clau: CLAU_PYTHON=$CLAU_PYTHON ist kein brauchbares Python — suche selbst." >&2
  fi
  for c in python3 python; do
    # alle Treffer im PATH, damit ein Store-Platzhalter weiter vorn nichts verdeckt
    while IFS= read -r d; do _clau_python_ok "$d" && { echo "$d"; return 0; }; done < <(type -aP "$c" 2>/dev/null)
  done
  _clau_python_ok py -3 && { printf 'py\n-3\n'; return 0; }
  local la=""; [[ -n "${LOCALAPPDATA:-}" ]] && la="$(cygpath -u "$LOCALAPPDATA" 2>/dev/null)"
  local found=""
  for d in ${la:+"$la"/Programs/Python/Python3*} /?/Python3* "/c/Program Files"/Python3*; do
    [[ -x "$d/python.exe" ]] && _clau_python_ok "$d/python.exe" && found="$d/python.exe"      # letzter = höchste Version
  done
  [[ -n "$found" ]] && { echo "$found"; return 0; }
  for d in HKCU HKLM; do
    while IFS= read -r c; do
      c="$(cygpath -u "$c" 2>/dev/null)" || continue
      _clau_python_ok "$c" && { echo "$c"; return 0; }
    done < <(MSYS_NO_PATHCONV=1 reg query "$d\\SOFTWARE\\Python\\PythonCore" /s /v ExecutablePath 2>/dev/null \
             | tr -d '\r' | sed -n 's/.*REG_SZ[[:space:]]*//p')
  done
  return 1
}

# Legt einen "python3"-Platzhalter an und stellt ihn vorn in den PATH: so funktionieren alle Aufrufe
# unverändert (auch aus Hilfsskripten). Pfad-Argumente übersetzt MSYS beim Aufruf selbst.
_clau_windows_setup() {
  local cache="${XDG_CACHE_HOME:-$HOME/.cache}/clau" shim line cmd=()
  shim="$cache/winbin"
  if [[ -r "$cache/python-cmd" ]]; then
    while IFS= read -r line; do cmd+=("$line"); done < "$cache/python-cmd"
    if [[ "${#cmd[@]}" -eq 0 || ( -n "${CLAU_PYTHON:-}" && "${cmd[0]}" != "$CLAU_PYTHON" ) ]] \
       || ! command -v "${cmd[0]}" >/dev/null 2>&1; then cmd=(); fi
  fi
  if [[ "${#cmd[@]}" -eq 0 || ! -x "$shim/python3" ]]; then
    # den eigenen Platzhalter bei der Suche nicht finden
    local PATH_clean=":$PATH:"; PATH_clean="${PATH_clean//:$shim:/:}"; PATH_clean="${PATH_clean#:}"; PATH="${PATH_clean%:}"
    cmd=()
    while IFS= read -r line; do cmd+=("$line"); done < <(_clau_find_python)
    if [[ "${#cmd[@]}" -eq 0 ]]; then
      echo "clau: Kein Python >= 3.8 gefunden. Python von python.org installieren oder den Pfad angeben:" >&2
      echo "      export CLAU_PYTHON='/e/Python311/python.exe'      (z.B. in ~/.bashrc)" >&2
      return 1
    fi
    # "python3"/"python" merken wir uns mit vollem Pfad
    [[ "${cmd[0]}" == */* ]] || cmd[0]="$(command -v "${cmd[0]}")"
    mkdir -p "$shim" || return 1
    printf '%s\n' "${cmd[@]}" > "$cache/python-cmd"
    local sitedir; sitedir="$(cygpath -w "$CLAU_DIR/win")"
    {
      echo '#!/bin/sh'
      printf 'export PYTHONUTF8=1\n'
      printf 'export PYTHONPATH=%q"${PYTHONPATH:+;$PYTHONPATH}"\n' "$sitedir"
      printf 'exec'; printf ' %q' "${cmd[@]}"; printf ' "$@"\n'
    } > "$shim/python3"
    chmod +x "$shim/python3"
  fi
  case ":$PATH:" in *":$shim:"*) ;; *) PATH="$shim:$PATH" ;; esac
  export PATH PYTHONUTF8=1
  # Pfad des echten Interpreters in Windows-Schreibweise: für MCP-Server, die Claude Code selbst startet
  CLAU_PYTHON_EXE="$(python3 -c 'import sys; print(sys.executable)')" || return 1
  export CLAU_PYTHON_EXE
  # MSYS verfälschte sonst den Befehl "/compact" (würde zum Dateipfad) und JSON-Argumente wie bei --mcp-config
  export MSYS2_ARG_CONV_EXCL="/compact;{"
}

# Windows: statt eines Symlinks (Git Bash kopiert dann nur) ein Startskript und clau.cmd für cmd/PowerShell
_install_windows_launcher() {   # $1 = clau.sh, $2 = Zielpfad ohne Endung
  local script="$1" target="$2" bash_exe
  mkdir -p "$(dirname "$target")"
  rm -f "$target" "$target.cmd"
  printf '#!/usr/bin/env bash\nexec bash %q "$@"\n' "$script" > "$target"
  chmod +x "$target"
  bash_exe="$(cygpath -w /)"; bash_exe="${bash_exe%\\}\\bin\\bash.exe"
  printf '@echo off\r\n"%s" "%s" %%*\r\n' "$bash_exe" "$(cygpath -m "$script")" > "$target.cmd"
}
