#!/usr/bin/env python3
"""spawn_budget.py – Budget einer laufenden Spawn-Sitzung ansehen oder aufstocken (auch nach dem Stopp).

  spawn_budget.py <id8|Name> [--usd 5] [--tokens 200000] [--kein-weiter] [--json]

Ohne --usd/--tokens: zeigt den Stand (lokaler Zähler und, wenn QuiteQue ihn liefert, /v1/budget/<id>).
Mit: gibt der Sitzung eine NEUE Erlaubnis (neue Budget-ID bei QuiteQue, Zähler und Sperre zurückgesetzt – eine bestehende Grenze lässt sich
dort nur senken) und schickt ihr danach „weiter“, damit sie die Arbeit zu Ende führt (--kein-weiter lässt das weg).
Braucht die Sitzung ein Budget von Anfang an (clau --spawn --budget-usd / --budget-tokens)."""
import glob
import json
import os
import subprocess
import sys
import urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import spawn_auswertung as sa  # noqa: E402


def proxy_finden(tn):
    """Registry-Eintrag des Proxys dieser Sitzung (Budget-ID clau-<id8>); auch im Sandbox-HOME."""
    id8 = tn[5:]
    wurzeln = [os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "proxies")]
    try:
        info = json.load(open(os.path.join(sa.SANDBOXDIR, id8 + ".json"), encoding="utf-8"))
        if info.get("home"):
            wurzeln.insert(0, os.path.join(info["home"], ".cache", "clau", "proxies"))
    except (OSError, ValueError):
        pass
    for w in wurzeln:
        for f in glob.glob(os.path.join(w, "*.json")):
            try:
                d = json.load(open(f, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if d.get("budget_id") == "clau-" + id8:
                return d
    return None


def aufstocken(tn, usd=None, tokens=None):
    p = proxy_finden(tn)
    if not p:
        raise sa.NichtGefunden("kein Proxy mit Budget für %s (Sitzung ohne --budget-… gestartet oder schon beendet)" % tn)
    daten = {}
    if usd is not None:
        daten["usd"] = float(usd)
    if tokens is not None:
        daten["tokens"] = int(tokens)
    req = urllib.request.Request("http://127.0.0.1:%d/budget" % p["steuerung"], data=json.dumps(daten).encode(), method="POST",
                                 headers={"X-Clau-Token": p["token"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def weiter(tn, text="Dein Budget wurde aufgestockt. Mach bitte da weiter, wo du aufgehört hast, und führe die Aufgabe zu Ende."):
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    buf = "budget-" + tn
    subprocess.run(["tmux", "load-buffer", "-b", buf, "-"], input=text, text=True, env=env, capture_output=True, timeout=10)
    subprocess.run(["tmux", "paste-buffer", "-p", "-d", "-b", buf, "-t", "=" + tn], env=env, capture_output=True, timeout=10)
    subprocess.run(["tmux", "send-keys", "-t", "=" + tn, "Enter"], env=env, capture_output=True, timeout=10)


def stand(tn):
    """Lokaler Zähler (Datei des Proxys) und Stand von QuiteQue; None, wo nichts bekannt ist."""
    import modelle_live
    lokal = sa.budget_lesen(tn)
    server = modelle_live.budget_stand((lokal or {}).get("id") or "clau-" + tn[5:])
    return {"lokal": lokal, "quiteque": server}


def main(argv):
    usd = tokens = None
    mit_weiter, wer = True, ""
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--usd" and i + 1 < len(argv):
            i += 1
            usd = argv[i]
        elif a == "--tokens" and i + 1 < len(argv):
            i += 1
            tokens = argv[i]
        elif a == "--kein-weiter":
            mit_weiter = False
        elif a == "--json":
            pass                                  # Ausgabe ist immer JSON
        elif not a.startswith("-") and not wer:
            wer = a
        else:
            print("unbekannte Option: %s" % a, file=sys.stderr)
            return 2
        i += 1
    if not wer:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        tn = sa._tmux_name(wer)
        if usd is None and tokens is None:
            d = stand(tn)
        else:
            d = aufstocken(tn, usd, tokens)
            if mit_weiter and sa._tmux_laeuft(tn):
                weiter(tn)
                d["weiter_gesendet"] = True
    except (sa.NichtGefunden, ValueError, OSError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(d, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
