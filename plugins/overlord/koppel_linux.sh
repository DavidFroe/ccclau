#!/usr/bin/env bash
# Einrichtung des Kopplungs-Logins "ccclau" für das Leuchtfeuer (Linux). Läuft als root (sudo).
#   koppel_linux.sh installieren
#   koppel_linux.sh server-auf <benutzer> <passwortdatei> <sekunden> <python> <overlord.py> <beitritt.py> server
#   koppel_linux.sh client-sshd           OpenSSH-Server auf dem Client installieren und starten
#   koppel_linux.sh auf <benutzer> <passwortdatei> <sekunden> <python> <overlord.py> <kopplung.py>   (erste Fassung, abgeschaltet)
#   koppel_linux.sh ab
# Zeitfenster: ein Wächter baut alles nach Ablauf oder nach der ersten erfolgreichen Kopplung wieder ab.
# Test: KOPPEL_PREFIX=/wegwerf (alle Dateien dort statt in /etc, /run) und KOPPEL_TROCKEN=1 (keine Systembefehle).
set -euo pipefail

P="${KOPPEL_PREFIX:-}"
TROCKEN="${KOPPEL_TROCKEN:-0}"
USERNAME="ccclau"
FCLIB="/usr/local/lib/clau-koppeln"          # für ccclau lesbar (das Home des Benutzers ist es meist nicht)
DROPIN="$P/etc/ssh/sshd_config.d/clau-koppeln.conf"
SUDOERS="$P/etc/sudoers.d/clau-koppeln"
RUNDIR="${CLAU_KOPPEL_RUNDIR:-$P/run/clau-koppeln}"
SSHD_MAIN="$P/etc/ssh/sshd_config"

fehler() { echo "Fehler: $*" >&2; exit 1; }
sys() { if [[ "$TROCKEN" == "1" ]]; then echo "[trocken] $*"; else "$@"; fi; }

sshd_neu_laden() {
  [[ "$TROCKEN" == "1" ]] && return 0
  systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || service ssh reload 2>/dev/null \
    || service sshd reload 2>/dev/null || fehler "sshd konnte nicht neu geladen werden"
}

installieren() {
  if   command -v apt-get >/dev/null 2>&1; then DEBIAN_FRONTEND=noninteractive apt-get install -y openssh-server
  elif command -v dnf     >/dev/null 2>&1; then dnf install -y openssh-server
  elif command -v pacman  >/dev/null 2>&1; then pacman -S --noconfirm openssh
  elif command -v zypper  >/dev/null 2>&1; then zypper install -y openssh
  elif command -v apk     >/dev/null 2>&1; then apk add openssh
  else fehler "keine bekannte Paketverwaltung – bitte openssh-server von Hand installieren"; fi
  systemctl enable --now ssh 2>/dev/null || systemctl enable --now sshd 2>/dev/null || true
}

client_sshd() {
  [[ "$(id -u)" == "0" || "$TROCKEN" == "1" ]] || fehler "root nötig (sudo)"
  if ! command -v sshd >/dev/null 2>&1 && [[ ! -x /usr/sbin/sshd ]]; then
    [[ "$TROCKEN" == "1" ]] && { echo "[trocken] openssh-server installieren"; return 0; }
    installieren
  fi
  [[ "$TROCKEN" == "1" ]] && { echo "[trocken] sshd starten"; return 0; }
  systemctl enable --now ssh 2>/dev/null || systemctl enable --now sshd 2>/dev/null || service ssh start 2>/dev/null || true
}

abbauen() {
  rm -f "$DROPIN" "$SUDOERS"
  rm -rf "$RUNDIR" "$P$FCLIB"
  if [[ "$TROCKEN" != "1" ]]; then
    if id "$USERNAME" >/dev/null 2>&1; then
      passwd -l "$USERNAME" >/dev/null 2>&1 || true
      userdel "$USERNAME" >/dev/null 2>&1 || true
    fi
    sshd_neu_laden || true
  fi
}

auf() {
  local real="$1" pwdatei="$2" sek="$3" py="$4" ovpy="$5" kpy="$6" modus="${7:-}"
  local verb="annehmen" sudoverb="koppel-eintragen" maxsek=900
  if [[ "$modus" == "server" ]]; then verb="anmelden"; sudoverb="koppel-anfrage"; maxsek=1800; fi
  [[ "$(id -u)" == "0" || "$TROCKEN" == "1" ]] || fehler "root nötig (sudo)"
  [[ "$real" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || fehler "Benutzername ungültig"
  [[ "$sek" =~ ^[0-9]{2,4}$ && "$sek" -ge 30 && "$sek" -le "$maxsek" ]] || fehler "Dauer ungültig"
  [[ -f "$pwdatei" ]] || fehler "Passwortdatei fehlt"
  # Pfade dürfen keine Zeichen enthalten, die sshd/sudoers-Zeilen verändern könnten
  for x in "$py" "$ovpy" "$kpy"; do [[ "$x" =~ ^/[A-Za-z0-9_./+-]+$ ]] || fehler "Pfad mit unerlaubten Zeichen: $x"; done
  [[ "$TROCKEN" == "1" ]] || id "$real" >/dev/null 2>&1 || fehler "Benutzer $real gibt es nicht"
  [[ -f "$SSHD_MAIN" || "$TROCKEN" == "1" ]] || fehler "sshd_config fehlt (OpenSSH-Server installiert?)"
  if [[ "$TROCKEN" != "1" ]] && ! grep -Eqs '^\s*Include\s+.*sshd_config\.d' "$SSHD_MAIN"; then
    fehler "sshd_config bindet sshd_config.d nicht ein – Kopplung hier nicht automatisch möglich"
  fi
  if [[ "$TROCKEN" != "1" ]] && grep -Eqs '^\s*AllowUsers' "$SSHD_MAIN"; then
    echo "Hinweis: AllowUsers ist gesetzt – der Login '$USERNAME' wird evtl. abgewiesen." >&2
  fi
  abbauen
  mkdir -p "$(dirname "$DROPIN")" "$(dirname "$SUDOERS")" "$RUNDIR"
  local fc="$py $kpy $verb $real"
  if [[ "$modus" == "server" ]]; then
    # Das Anmelde-Programm liegt root-eigen an einem Ort, den ccclau lesen darf (nicht im Home des Benutzers)
    mkdir -p "$P$FCLIB"
    cp "$(dirname "$(readlink -f "$0")")/koppel_anmelden.py" "$P$FCLIB/koppel_anmelden.py"
    chmod 755 "$P$FCLIB" "$P$FCLIB/koppel_anmelden.py"
    fc="$(command -v python3 || echo /usr/bin/python3) $FCLIB/koppel_anmelden.py $real $py $ovpy"
  fi
  if [[ "$TROCKEN" != "1" ]]; then
    useradd -M -r -s /bin/sh -c "clau Kopplung (zeitweilig)" "$USERNAME" 2>/dev/null || usermod -s /bin/sh "$USERNAME"
    printf '%s:%s\n' "$USERNAME" "$(cat "$pwdatei")" | chpasswd
    usermod -U "$USERNAME" 2>/dev/null || true
    chown "$USERNAME" "$RUNDIR"
  fi
  chmod 700 "$RUNDIR"
  # Der Login darf als der echte Benutzer genau diesen einen Befehl ausführen (Schlüssel eintragen) – nichts sonst
  printf '%s ALL=(%s) NOPASSWD: %s %s %s\n' "$USERNAME" "$real" "$py" "$ovpy" "$sudoverb" > "$SUDOERS"
  chmod 440 "$SUDOERS"
  if [[ "$TROCKEN" != "1" ]]; then
    visudo -cf "$SUDOERS" >/dev/null || { rm -f "$SUDOERS"; fehler "sudoers-Regel ungültig"; }
  fi
  cat > "$DROPIN" <<EOF
# clau-Kopplung (zeitweilig, wird nach Ablauf entfernt)
Match User $USERNAME
    PasswordAuthentication yes
    KbdInteractiveAuthentication yes
    PubkeyAuthentication no
    AuthenticationMethods any
    PermitTTY no
    AllowTcpForwarding no
    AllowAgentForwarding no
    X11Forwarding no
    PermitTunnel no
    MaxAuthTries 3
    ForceCommand $fc
EOF
  chmod 644 "$DROPIN"
  if [[ "$TROCKEN" != "1" ]]; then
    sshd -t || { rm -f "$DROPIN" "$SUDOERS"; fehler "sshd-Konfiguration ungültig – zurückgebaut"; }
    systemctl enable --now ssh 2>/dev/null || systemctl enable --now sshd 2>/dev/null || true
    sshd_neu_laden
    # Wächter: baut nach Ablauf oder nach erfolgreicher Kopplung ab (läuft als root, losgelöst)
    nohup setsid bash "$0" warten "$sek" "$modus" >/dev/null 2>&1 &
  fi
  echo "Kopplungs-Login '$USERNAME' ist für $sek Sekunden offen."
}

warten() {
  local ende=$(( $(date +%s) + $1 )) modus="${2:-}"
  # Server-Modus: mehrere Clients möglich → nur die Zeit zählt; erste Fassung: endet nach der ersten Kopplung
  while [[ "$(date +%s)" -lt "$ende" && ( "$modus" == "server" || ! -e "$RUNDIR/fertig" ) ]]; do sleep 2; done
  sleep 1
  abbauen
}

case "${1:-}" in
  installieren) installieren ;;
  server-auf) shift; [[ $# -eq 7 && "$7" == "server" ]] || fehler "Aufruf: server-auf <benutzer> <pwdatei> <sekunden> <python> <overlord.py> <beitritt.py> server"; auf "$@" ;;
  client-sshd) client_sshd ;;
  auf) shift; [[ $# -eq 6 ]] || fehler "Aufruf: auf <benutzer> <pwdatei> <sekunden> <python> <overlord.py> <kopplung.py>"; auf "$@" ;;
  ab) abbauen ;;
  warten) warten "${2:-300}" "${3:-}" ;;
  *) fehler "Aufruf: installieren | auf … | ab" ;;
esac
