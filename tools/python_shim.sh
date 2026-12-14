#!/usr/bin/env bash
# Legt unter Windows (Git Bash) ein "python3" an, wenn es fehlt: Windows kennt oft nur "python" oder "py",
# und frisch per winget installiertes Python steht im PATH der schon offenen Shell noch nicht.
# Aufruf: bash tools/python_shim.sh [Zielordner]   (Standard ~/.local/bin). Tut nichts, wenn python3 schon läuft.
set -u
ZIEL="${1:-$HOME/.local/bin}"

_laeuft() { "$@" -c 'import sys; sys.exit(0 if sys.version_info[0] == 3 else 1)' >/dev/null 2>&1; }

if _laeuft python3; then exit 0; fi

kand=()
command -v python >/dev/null 2>&1 && kand+=("python")
command -v py >/dev/null 2>&1 && kand+=("py -3")
# Übliche Installationsorte (per Benutzer und systemweit); der Store-Platzhalter in WindowsApps zählt nicht
for d in "${LOCALAPPDATA:-}/Programs/Python" "${PROGRAMFILES:-}/Python" "/c/Python"; do
  [[ -d "$d" ]] || continue
  for e in "$d"/Python3*/python.exe; do
    [[ -x "$e" ]] && kand+=("$e")
  done
done

for k in "${kand[@]}"; do
  # shellcheck disable=SC2086
  if _laeuft $k; then
    mkdir -p "$ZIEL"
    exe="${k%% *}"; rest="${k#"$exe"}"
    printf '#!/usr/bin/env bash\nexec %q%s "$@"\n' "$exe" "$rest" > "$ZIEL/python3"
    chmod +x "$ZIEL/python3"
    echo "  python3 → $k (Verweis in $ZIEL/python3)"
    exit 0
  fi
done
echo "  Python 3 nicht gefunden – bitte installieren (https://www.python.org) und ein neues Fenster öffnen." >&2
exit 1
