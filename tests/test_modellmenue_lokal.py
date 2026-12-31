#!/usr/bin/env python3
"""Modell-Schnellwahl: Block „Lokal“ zeigt weitere lokale Modelle (PropellerA) live aus der Liste.
Lädt nur choose_model_interactive und Hilfsfunktionen aus clau.sh, Liste als Attrappe. Aufruf: python3 tests/test_modellmenue_lokal.py"""
import os, re, subprocess, sys, tempfile, shutil

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp(prefix="mlok")
fehler = []

def pruefe(n, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + n + ((" – " + str(info)[:600]) if (info and not ok) else ""))
    if not ok:
        fehler.append(n)

src = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
def fn(name):
    m = re.search(r"^%s\(\) \{.*?^\}\n" % re.escape(name), src, re.S | re.M)
    assert m, name
    return m.group(0)
tsv = "\n".join("\t".join(z) for z in [
    ("138", "OK", "propellera", "99000", "GRATIS", "Lokal: Qwen3.8 27B Heretic „Uhu“ — unzensiert"),
    ("141", "OK", "propellera", "99000", "GRATIS", "Lokal: Qwen3.8 27B Sabi Noema"),
    ("186", "OK", "propellera", "131000", "GRATIS", "TEST · Lokal: NemoChonk Nano 95B"),
    ("120", "DISABLED", "propellera", "94000", "GRATIS", "PropellerA: Qwen3.8 27B abliterate"),
    ("300", "OK", "openrouter", "128000", "$1/$2", "Irgendein Online-Modell")])
funktionen = "\n".join(fn(x) for x in ("_print_cols", "_prov_nr", "choose_model_interactive"))
skript = os.path.join(T, "m.sh")
open(skript, "w").write(
    "_modell_portfolio() { printf '%s\\n' \"$TSV\"; }\n_zugang_label() { echo x; }\n_rabatt_hinweis() { :; }\n_plugins_liste() { :; }\n"
    "_plugin_aktiv_effektiv() { return 1; }\nsave_config() { :; }\nask_yes_no() { return 0; }\nmodel_from_number() { CLAU_MODEL=\"owl:$1\"; }\n"
    + funktionen + '\nCLAU_DIR="%s"; OWL_BASE_URL=http://x.invalid\nchoose_model_interactive </dev/null\n' % REPO)
try:
    env = dict(os.environ, TSV=tsv, HOME=T, XDG_CONFIG_HOME=T + "/c", COLUMNS="120")
    r = subprocess.run(["bash", skript], env=env, capture_output=True, text=True, timeout=60, cwd=T, input="")
    o = r.stdout + r.stderr
    pruefe("Block „weitere lokale Modelle“ erscheint", "weitere lokale Modelle" in o, o)
    pruefe("138 und 186 stehen drin (Präfixe weg)", re.search(r"\b138 Qwen3\.8 27B Heretic", o) and re.search(r"\b186 NemoChonk Nano", o), o)
    pruefe("141 nicht doppelt (steht schon als c)", not re.search(r"\b141 Qwen3", o), o)
    pruefe("abgeschaltetes (DISABLED) und fremder Anbieter fehlen", "abliterate" not in o and "Online-Modell" not in o.split("weitere lokale Modelle")[-1].split("m) mehr")[0], o)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
