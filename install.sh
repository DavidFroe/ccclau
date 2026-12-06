#!/usr/bin/env bash
#
# Einzeiler-Installation von clau auf einem frischen System:
#
#   curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.sh | bash
#
# Kloniert das Repo (falls nicht vorhanden) und ruft `clau --install` auf,
# das Symlink + Abhängigkeiten (claude-code, opencode, tmux) einrichtet.
# Ist clau schon installiert, wird dessen Ordner (Ziel des clau-Symlinks)
# auf den GitHub-Stand gebracht -- auch bei lokalen Änderungen (gesichert in
# git stash bzw. Branch backup/self-update-*, .clau.conf bleibt erhalten).
set -euo pipefail

REPO_URL="${CLAU_REPO_URL:-https://github.com/DavidFroe/ccclau.git}"
if [[ -n "${CLAU_TARGET_DIR:-}" ]]; then
  TARGET_DIR="$CLAU_TARGET_DIR"
elif [[ -L "$HOME/.local/bin/clau" ]]; then
  TARGET_DIR="$(dirname "$(readlink -f "$HOME/.local/bin/clau")")"
else
  TARGET_DIR="$HOME/ccclau"
fi

# git und curl muessen vorhanden sein: sonst per Paketverwaltung nachinstallieren (mit sudo, wenn nicht root)
_paket_installieren() {
  local p="$1" SUDO=""
  [[ "$(id -u)" -eq 0 ]] || { command -v sudo >/dev/null 2>&1 && SUDO="sudo"; }
  if   command -v apt-get >/dev/null 2>&1; then $SUDO apt-get install -y "$p"
  elif command -v dnf     >/dev/null 2>&1; then $SUDO dnf install -y "$p"
  elif command -v pacman  >/dev/null 2>&1; then $SUDO pacman -S --noconfirm "$p"
  elif command -v zypper  >/dev/null 2>&1; then $SUDO zypper install -y "$p"
  elif command -v apk     >/dev/null 2>&1; then $SUDO apk add "$p"
  elif command -v brew    >/dev/null 2>&1; then brew install "$p"
  else return 1; fi
}
if ! command -v git >/dev/null 2>&1; then
  echo "==> git fehlt — installiere es ..."
  if ! _paket_installieren git </dev/tty 2>/dev/null && ! _paket_installieren git; then
    echo "Fehler: git konnte nicht installiert werden. Bitte von Hand:  sudo apt-get install git" >&2
    exit 1
  fi
  command -v git >/dev/null 2>&1 || { echo "Fehler: git ist nach der Installation nicht im PATH." >&2; exit 1; }
fi

echo "==> Installiere clau nach: $TARGET_DIR"

if [[ -d "$TARGET_DIR/.git" ]]; then
  echo "==> Repo vorhanden — bringe es auf den GitHub-Stand ..."
  G=(git -C "$TARGET_DIR")
  BRANCH="${CLAU_BRANCH:-main}"   # immer main, ein alter Arbeits-Branch bleibt nicht kleben
  CUR="$("${G[@]}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo HEAD)"
  "${G[@]}" fetch -q origin "$BRANCH"
  STAMP="$(date +%Y%m%d-%H%M%S)"
  CONF_BAK=""
  [[ -f "$TARGET_DIR/.clau.conf" ]] && { CONF_BAK="$(mktemp)"; cp -p "$TARGET_DIR/.clau.conf" "$CONF_BAK"; }
  if [[ "$("${G[@]}" rev-list --count "origin/$BRANCH..HEAD")" -gt 0 ]]; then
    "${G[@]}" branch -q "backup/self-update-$STAMP" HEAD
    echo "    lokale Commits gesichert in Branch backup/self-update-$STAMP"
  fi
  if [[ -n "$("${G[@]}" status --porcelain --untracked-files=no)" ]]; then
    "${G[@]}" stash push -q -m "clau install $STAMP" && echo "    lokale Änderungen gesichert (git stash list)"
  fi
  if [[ "$CUR" != "$BRANCH" ]]; then
    echo "    wechsle von Branch '$CUR' auf '$BRANCH' (alter Stand bleibt als Branch '$CUR')"
    "${G[@]}" checkout -q -B "$BRANCH" "origin/$BRANCH"
  else
    "${G[@]}" reset -q --hard "origin/$BRANCH"
  fi
  [[ -n "$CONF_BAK" ]] && { cp -p "$CONF_BAK" "$TARGET_DIR/.clau.conf"; rm -f "$CONF_BAK"; }
elif [[ -e "$TARGET_DIR" ]]; then
  echo "Fehler: $TARGET_DIR existiert, ist aber kein Git-Repo." >&2
  echo "        Setz CLAU_TARGET_DIR auf einen anderen Pfad oder räume den Ordner auf." >&2
  exit 1
else
  echo "==> Kloniere Repo ..."
  git clone "$REPO_URL" "$TARGET_DIR"
fi

echo
echo "==> Führe clau --install aus (Symlink + Abhängigkeiten) ..."
ORIG_PATH="$PATH"
if { : </dev/tty; } 2>/dev/null; then
  bash "$TARGET_DIR/clau.sh" --install </dev/tty   # Terminal für Rückfragen (sudo/apt), stdin ist sonst die Pipe
else
  bash "$TARGET_DIR/clau.sh" --install
fi
export PATH="$HOME/.local/bin:$PATH"
[[ "$(PATH="$ORIG_PATH" command -v clau 2>/dev/null)" ]] && PATH_OK=1 || PATH_OK=0

# Anbieter/API-Keys abfragen -- nur mit Terminal (bei "curl | bash" ist stdin die Pipe, daher /dev/tty)
PROV_CONF="${CLAU_PROVIDERS_FILE:-${XDG_CONFIG_HOME:-$HOME/.config}/clau/providers.json}"
if [[ "${CLAU_SKIP_SETUP:-0}" != "1" && ! -f "$PROV_CONF" ]] && { : </dev/tty; } 2>/dev/null; then
  python3 "$TARGET_DIR/providers.py" setup </dev/tty || echo "    Einrichtung übersprungen — später: clau --setup-providers"
fi

# QuiteQue-Adresse: liegt lokal in ~/.config/clau/clau.conf (nicht im Repo). Vorgabe per OWL_BASE_URL=... beim Aufruf,
# sonst Abfrage am Terminal; ohne beides fragt clau beim ersten Start bzw. mit: clau --setup-endpoints
GLOBAL_CONF="${CLAU_GLOBAL_CONF:-${XDG_CONFIG_HOME:-$HOME/.config}/clau/clau.conf}"
if [[ "${CLAU_SKIP_SETUP:-0}" != "1" ]] && ! grep -qs '^OWL_BASE_URL=' "$GLOBAL_CONF"; then
  if [[ "${OWL_BASE_URL:-}" =~ ^https?://[^[:space:]\"]+$ ]]; then
    mkdir -p "$(dirname "$GLOBAL_CONF")"
    printf 'OWL_BASE_URL="%s"\n' "${OWL_BASE_URL%/}" >> "$GLOBAL_CONF"
    chmod 600 "$GLOBAL_CONF"
    echo "==> QuiteQue-Adresse gespeichert in $GLOBAL_CONF"
  elif { : </dev/tty; } 2>/dev/null; then
    bash "$TARGET_DIR/clau.sh" --setup-endpoints </dev/tty || echo "    Einrichtung übersprungen — später: clau --setup-endpoints"
  fi
fi

echo
echo "==> Fertig. 'clau' ist einsatzbereit (ggf. Shell neu starten wegen PATH)."

echo
if [[ "$PATH_OK" == 1 ]]; then
  echo "==> Starten mit:  clau"
else
  echo "==> Starten mit:  $TARGET_DIR/clau.sh   (oder neues Terminal öffnen, dann:  clau)"
fi
if [[ "$PATH_OK" != 1 ]]; then
  echo "    In dieser Shell sofort:  export PATH=\"\$HOME/.local/bin:\$PATH\""
fi
