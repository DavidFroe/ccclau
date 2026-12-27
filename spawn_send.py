#!/usr/bin/env python3
"""spawn_send.py – Text sicher in eine clau-tmux-Sitzung schicken (Paste, Enter, prüfen, Enter wiederholen).

  spawn_send.py <tmux-Sitzung> <Text>      (Text "-" = von stdin)

Der Text kommt als Bracketed Paste (mehrzeilig bleibt ein Prompt). Ein Enter direkt danach geht bei Claude Code oft verloren,
besonders wenn die Sitzung gerade beschäftigt ist; der Text bliebe dann in der Eingabezeile stehen. Darum: nach dem Enter
die Eingabezeile ansehen und, solange der Text dort steht, Enter wiederholen (höchstens `versuche` Mal).
Ausgang 0 = abgeschickt, 1 = Text hängt noch in der Eingabezeile, 2 = Sitzung/tmux-Fehler."""
import os
import subprocess
import sys
import time


def _tmux(*a, eingabe=None):
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    return subprocess.run(["tmux", *a], input=eingabe, text=True, capture_output=True, env=env, timeout=15)


def eingabezeile(pane):
    """Inhalt der Eingabezeile (letzte Zeile mit ❯ oder >), sonst ''."""
    for zeile in reversed(pane.splitlines()):
        z = zeile.strip()
        if z.startswith("❯") or z.startswith("> "):
            return z[1:].strip()
    return ""


def haengt(pane, text):
    """True, wenn der gesendete Text noch in der Eingabezeile steht (auch als „[Pasted text …]“)."""
    inhalt = eingabezeile(pane)
    if not inhalt:
        return False
    if inhalt.startswith("[Pasted text") or inhalt.startswith("[Pasted"):
        return True
    erste = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return bool(erste) and inhalt.startswith(erste[:15])


def senden(tn, text, versuche=3, warte=1.5, pause=0.3, nur_wenn_leer=False):
    """-> (ok, Meldung, Ausgang). tn ist der Sitzungsname (clau-<id8>).
    nur_wenn_leer: nichts senden, solange in der Eingabezeile Text steht (sonst liefe es in das hinein, was jemand gerade tippt) → Ausgang 3."""
    ziel = "=" + tn + ":"                # mit Doppelpunkt: genau diese Sitzung, aktives Fenster/Feld
    if _tmux("has-session", "-t", "=" + tn).returncode != 0:
        return False, "Sitzung nicht erreichbar: " + tn, 2
    if nur_wenn_leer:
        vor = _tmux("capture-pane", "-p", "-t", ziel)
        if vor.returncode == 0 and eingabezeile(vor.stdout):
            return False, "Eingabezeile belegt: " + tn, 3
    puffer = "spsend-%d" % os.getpid()
    r = _tmux("load-buffer", "-b", puffer, "-", eingabe=text)
    if r.returncode != 0:
        return False, "tmux load-buffer: " + r.stderr.strip(), 2
    _tmux("paste-buffer", "-p", "-d", "-b", puffer, "-t", ziel)
    time.sleep(pause)
    for n in range(1, versuche + 1):
        _tmux("send-keys", "-t", ziel, "Enter")
        time.sleep(warte)
        p = _tmux("capture-pane", "-p", "-t", ziel)
        if p.returncode != 0:
            return False, "Sitzung weg: " + tn, 2
        if not haengt(p.stdout, text):
            return True, "angekommen (Enter %d)" % n, 0
    return False, "hängt noch in der Eingabezeile nach %d Enter" % versuche, 1


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    text = sys.stdin.read() if argv[1] == "-" else argv[1]
    ok, meld, rc = senden(argv[0], text.rstrip("\n"))
    print(("✓ " if ok else "✗ ") + meld, file=sys.stdout if ok else sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
