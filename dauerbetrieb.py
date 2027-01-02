#!/usr/bin/env python3
"""Dauerbetrieb: Bot und Dienste laufen auch ohne Anmeldung und sind nach einem Neustart wieder da.

Ohne „linger“ beendet systemd alle Benutzerdienste, sobald sich der letzte abmeldet: Bot, Sitzungsdienst und die
Dienste von Plugins sind dann aus der Ferne nicht mehr erreichbar. Deshalb ist Dauerbetrieb der Standard.
Abschalten: CLAU_DAUERBETRIEB=0 (und einmal: loginctl disable-linger).

    python3 dauerbetrieb.py            linger einschalten (tut nichts, wenn es schon an ist)
"""
import os
import shutil
import subprocess

EINHEIT = "clau-bot.service"


def aktiv():
    wahl = os.environ.get("CLAU_DAUERBETRIEB", "")
    if wahl == "0" or os.name == "nt" or not shutil.which("loginctl"):
        return False
    if wahl == "1":
        return True
    import pwd
    # Ein Wegwerf-HOME (Tests, Sandbox) soll am echten Rechner nichts umstellen.
    return os.path.expanduser("~") == pwd.getpwuid(os.getuid()).pw_dir


def _ruf(*befehl):
    try:
        return subprocess.run(list(befehl), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None


def linger():
    """True, wenn die Benutzerdienste ohne Anmeldung weiterlaufen."""
    if not aktiv():
        return False
    import pwd
    wer = pwd.getpwuid(os.getuid()).pw_name

    def an():
        r = _ruf("loginctl", "show-user", wer, "-p", "Linger", "--value")
        return bool(r) and r.stdout.strip() == "yes"

    if an():
        return True
    _ruf("loginctl", "enable-linger", wer)
    if an():
        print("Dauerbetrieb eingeschaltet: Bot und Dienste laufen auch ohne Anmeldung (loginctl enable-linger).")
        return True
    print("Hinweis: Bot und Dienste laufen nur, solange du angemeldet bist. Abhilfe: sudo loginctl enable-linger %s" % wer)
    return False


def bot_autostart(name, an, clau):
    """Der gestartete Bot kommt nach einem Neustart wieder; nach „stoppen“ bleibt er aus."""
    if not aktiv() or not shutil.which("systemctl"):
        return
    ordner = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                          "systemd", "user")
    datei = os.path.join(ordner, EINHEIT)
    if not an:
        if os.path.exists(datei):
            _ruf("systemctl", "--user", "disable", EINHEIT)
        return
    linger()
    inhalt = """[Unit]
Description=clau Bot (nanobot) beim Hochfahren starten
After=clau-sitzungen.service clay-bot.service

[Service]
Type=oneshot
RemainAfterExit=yes
Environment=PATH=%%h/.local/bin:%%h/.cargo/bin:/usr/local/bin:/usr/bin:/bin
Environment=CLAU_UPDATE_CHECK=0
ExecStart=/usr/bin/env bash "%s" --bot starten %s --falls-noetig
TimeoutStartSec=300
# Der Bot läuft in tmux weiter, auch wenn diese Einheit neu geladen wird.
KillMode=process

[Install]
WantedBy=default.target
""" % (clau.replace("%", "%%"), name)
    try:
        with open(datei, encoding="utf-8") as f:
            alt = f.read()
    except OSError:
        alt = ""
    if alt != inhalt:
        os.makedirs(ordner, exist_ok=True)
        with open(datei, "w", encoding="utf-8") as f:
            f.write(inhalt)
        _ruf("systemctl", "--user", "daemon-reload")
    _ruf("systemctl", "--user", "enable", EINHEIT)


if __name__ == "__main__":
    linger()
