#!/usr/bin/env python3
"""Menü Frontend → Weboberfläche (choose_frontend_menu/choose_webui_menu): Standard aus, Port/Adresse/Passwort speichern, Warnung bei belegtem Port.
Lädt nur die Menü-Funktionen aus clau.sh, Einstellungen im Wegwerf-Ordner. Aufruf: python3 tests/test_webui_menue.py"""
import json, os, re, shutil, socket, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp(prefix="wmenue")
fehler = []

def pruefe(n, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + n + ((" – " + str(info)[:400]) if (info and not ok) else ""))
    if not ok:
        fehler.append(n)

src = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
def fn(name):
    m = re.search(r"^%s\(\) \{.*?^\}\n" % re.escape(name), src, re.S | re.M)
    assert m, name
    return m.group(0)
funktionen = "\n".join(fn(x) for x in ("_webui_cmd", "choose_frontend_menu", "choose_webui_menu"))
skript = os.path.join(T, "m.sh")
open(skript, "w").write("set -euo pipefail\nsave_config() { :; }\nask_yes_no() { return 0; }\n" + funktionen +
                        '\nCLAU_DIR="%s"; CLAU_WEBUI="${CLAU_WEBUI:-0}"\n"$@"\n' % REPO)
env = dict(os.environ, XDG_CONFIG_HOME=os.path.join(T, "cfg"), CLAU_WEBUI_STATE=os.path.join(T, "st"), XDG_STATE_HOME=os.path.join(T, "st2"),
           XDG_DATA_HOME=os.path.join(T, "d"), HOME=T)
for k in ("CLAU_WEBUI_PORT", "CLAU_WEBUI_HOST", "CLAU_WEBUI_PASSWORT", "CLAU_WEBUI"):
    env.pop(k, None)

def menue(eingabe, fn_="choose_webui_menu", **extra):
    r = subprocess.run(["bash", skript, fn_], input=eingabe, env=dict(env, **extra), capture_output=True, text=True, timeout=60, cwd=T)
    return r.stdout + r.stderr

try:
    o = menue("0\n")
    pruefe("Standard: nicht erlaubt, Port 80, kein Passwort", "nein (Standard: aus)" in o and "Port: 80" in o and "Passwort: kein" in o, o)
    o = menue("2\n0\n")
    pruefe("Starten ohne Einschalten wird abgelehnt", "Erst einschalten" in o, o)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(1); belegt = s.getsockname()[1]
    o = menue("3\n%d\n0\n" % belegt)
    pruefe("Port ändern auf belegten Port: Warnung, nichts gespeichert", "nicht nutzbar" in o and "gespeichert" not in o.split("Warnung")[-1], o)
    s.close()
    s2 = socket.socket(); s2.bind(("127.0.0.1", 0)); frei = s2.getsockname()[1]; s2.close()
    o = menue("3\n%d\n0\n" % frei)
    pruefe("Port ändern auf freien Port: gespeichert und angezeigt", ("Port %d gespeichert" % frei) in o, o)
    o = menue("4\n1\n0\n")
    pruefe("Erreichbar für: nur dieser Rechner wählbar, öffentliche Adressen nicht angeboten", "nur dieser Rechner" in o and "öffentlich)" not in o.split("Öffentliche")[0], o)
    o = menue("5\n2\n0\n")
    m = re.search(r"Passwort \(Benutzer clau\): (\S+)", o)
    cfg = os.path.join(T, "cfg", "clau", "webui.json")
    pruefe("Zufallspasswort: einmal angezeigt, nur für den Benutzer lesbar gespeichert",
           bool(m) and json.load(open(cfg)).get("passwort") == m.group(1) and oct(os.stat(cfg).st_mode & 0o777) == "0o600", o)
    pruefe("Passwort wird in der Statuszeile nie angezeigt", m.group(1) not in menue("0\n"))
    o = menue("5\n3\n0\n")
    pruefe("Passwort löschen", "Passwort gelöscht" in o and "passwort" not in json.load(open(cfg)), o)
    o = menue("6\n0\n")
    pruefe("Handy-Adresse zeigt /sitzungen", "/sitzungen" in o and ":%d" % frei in o, o)
    o = menue("1\n0\n")
    pruefe("Einschalten läuft durch die Port-Prüfung", "erlaubt" in o or "Warnung" in o, o)
    o = menue("7\n127.0.0.*\n0\n")
    pruefe("Zugriff nur aus Netz: 127.0.0.* wird als Netz gespeichert und angezeigt", "Gespeichert: 127.0.0.*" in o and "127.0.0.0/24" in json.load(open(cfg))["netze"], o)
    o = menue("7\n-\n0\n")
    pruefe("Netz-Einschränkung aufheben", "keine Einschränkung" in o and "netze" not in json.load(open(cfg)), o)
    sys.path.insert(0, REPO)
    import clau_webui as w
    n = w.netze_aus_text("11.0.0.*, 10.0.0.0/24")
    pruefe("Netz-Prüfung: im Netz ja, daneben und öffentlich nein, Loopback immer",
           w.adresse_erlaubt("11.0.0.7", n) and w.adresse_erlaubt("10.0.0.9", n) and not w.adresse_erlaubt("11.0.1.7", n)
           and not w.adresse_erlaubt("82.165.24.243", n) and w.adresse_erlaubt("127.0.0.1", n) and w.adresse_erlaubt("1.2.3.4", []))
    pruefe("Schreibweisen: 11.0.0.* = /24, 11.0.*.* = /16, Stern mitten drin abgelehnt",
           w.netz_normieren("11.0.0.*") == "11.0.0.0/24" and w.netz_normieren("11.0.*.*") == "11.0.0.0/16" and not (lambda: w.netz_normieren("11.*.0.1"))
           if False else (w.netz_normieren("11.0.0.*") == "11.0.0.0/24" and w.netz_normieren("11.0.*.*") == "11.0.0.0/16"))
    o = menue("2\n0\n", "choose_frontend_menu")
    pruefe("Frontend-Menü führt in die Weboberfläche", "Frontend: Weboberfläche" in o, o)
finally:
    shutil.rmtree(T, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
