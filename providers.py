#!/usr/bin/env python3
"""
providers.py — Cloud-Anbieter mit eigenem API-Key (ohne QuiteQue).

Konfiguration: ~/.config/clau/providers.json (chmod 600, Pfad per CLAU_PROVIDERS_FILE).
Jedes eingetragene Modell bekommt eine ID wie "or-kimi-k3" (clau -m owl:or-kimi-k3).
backends.py hängt diese Modelle an die Direkt-Backends an; owl_proxy.py übersetzt
dann zwischen Claude Code und dem OpenAI-Format des Anbieters.

Aufrufe:
  providers.py setup              Assistent: Anbieter, Keys, Modelle, Startmodell
  providers.py add <anbieter>     Modelle eines Anbieters suchen und hinzufügen
  providers.py list               Menüzeilen: id <TAB> anbieter <TAB> ctx <TAB> name
  providers.py start              Startmodell (leer, wenn nie eingerichtet)
  providers.py anthropic          Anthropic: Abo oder API-Key wählen
  providers.py anthropic-abo      Claude-Abo ohne Rückfrage als Endpunkt freigeben (Erststart)
  providers.py anthropic-key      API-Key, nur wenn "Anthropic per API-Key" gewählt ist
"""
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request

PATH = os.environ.get("CLAU_PROVIDERS_FILE") or os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
    "clau", "providers.json")

# prefix: Anfang der Modell-ID; ctx: Kontextfenster, wenn der Anbieter keines nennt;
# defaults: vorausgewählte Modelle [(Modellname beim Anbieter, Kontext)].
ANBIETER = {
    "openrouter": {
        "name": "OpenRouter", "prefix": "or", "url": "https://openrouter.ai/api/v1",
        "env": "OPENROUTER_API_KEY", "ctx": 128000, "pruefen": "/key",
        "defaults": [("deepseek/deepseek-v4.1-flash", 1048576),
                     ("deepseek/deepseek-v4-pro-0813", 1048576),
                     ("moonshotai/kimi-k3", 1048576)]},
    "openai": {
        "name": "OpenAI (API-Key)", "prefix": "oa", "url": "https://api.openai.com/v1",
        "env": "OPENAI_API_KEY", "ctx": 400000,
        "defaults": [("gpt-6.1-sol", 1050000), ("gpt-6-luna", 1050000)]},
    "google": {
        "name": "Google Gemini (API-Key)", "prefix": "gg",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "env": "GEMINI_API_KEY", "ctx": 1048576,
        "defaults": [("gemini-3.8-flash", 1048576), ("gemini-3.1-pro-preview", 1048576)]},
    "qwenplan": {
        "name": "Qwen Token Plan (Alibaba-Abo)", "prefix": "qp",
        "url": "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
        "env": "QWENPLAN_API_KEY", "ctx": 1000000, "max_tokens": 32768,
        "defaults": [("qwen3.8-max", 1000000), ("qwen3.8-flash", 1000000)]},
    "alibaba": {
        "name": "Alibaba Model Studio (API-Key)", "prefix": "al",
        "url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "env": "DASHSCOPE_API_KEY", "ctx": 1000000, "max_tokens": 32768,
        "defaults": [("qwen3.8-max", 1000000), ("qwen3.8-flash", 1000000)]},
}


def load_config(path=None):
    try:
        with open(path or PATH, encoding="utf-8") as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(cfg, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    # Datei von Anfang an nur für den Besitzer lesbar anlegen (enthält Keys)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    if hasattr(os, "fchmod"):          # fehlt unter Windows (dort schützt das Benutzerprofil die Datei)
        os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def modell_id(prefix, model, vergeben=()):
    kurz = re.sub(r"[^a-z0-9._-]+", "-", model.split("/")[-1].lower()).strip("-")
    mid, n = f"{prefix}-{kurz}", 2
    while mid in vergeben:
        mid, n = f"{prefix}-{kurz}-{n}", n + 1
    return mid


# Modellliste des Anbieters: /models wird live abgefragt und gecacht (für die Auswahl "a" im Menü).
# Optional: "auto": "alle" oder Regex in providers.json hängt sie ungefragt ans Menü an.
# Standard: aus. Das Menü zeigt nur die ausgewählte Schnellstart-Liste (Menü: a = hinzufügen, d = entfernen).
AUTO_STANDARD = {}
AUTO_TTL = 6 * 3600
# Kein Chat-Modell (Embedding, Bild, Audio, Video …) → nicht ins Menü
KEIN_CHAT = re.compile(r"embed|rerank|tts|whisper|asr|speech|audio|image|flux|sdxl|"
                       r"wan\d|video|moderation|ocr|livetranslate|-vc\b|paraphrase", re.I)


def _cache_pfad(pid):
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "clau", f"modelle-{pid}.json")


def auto_modelle(pid, key, regel):
    """{Modellname: Kontext} vom Anbieter (6 h Cache, bei Netzfehler der alte Stand)."""
    import time
    pfad, alt = _cache_pfad(pid), {}
    try:
        with open(pfad, encoding="utf-8") as f:
            alt = json.load(f)
    except (OSError, ValueError):
        pass
    if alt.get("key") == key[-6:] and time.time() - alt.get("t", 0) < AUTO_TTL:
        modelle = alt.get("models") or {}
    else:
        try:
            data = _get_kurz(ANBIETER[pid]["url"] + "/models", key).get("data") or []
            modelle = {}
            for m in data:
                mid = str(m.get("id") or "")
                if mid.startswith("models/"):
                    mid = mid[len("models/"):]
                if mid:
                    modelle[mid] = int(m.get("context_length") or 0)
            try:
                os.makedirs(os.path.dirname(pfad), exist_ok=True)
                with open(pfad, "w", encoding="utf-8") as f:
                    json.dump({"t": time.time(), "key": key[-6:], "models": modelle}, f)
            except OSError:
                pass
        except Exception:
            modelle = alt.get("models") or {}
    rx = None if regel == "alle" else re.compile(regel, re.I)
    return {m: c for m, c in modelle.items()
            if not KEIN_CHAT.search(m) and (rx is None or rx.search(m))}


def _get_kurz(url, key):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key,
                                               "User-Agent": "clau-setup"})
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.load(r)


def entries(cfg=None):
    """Alle Modelle im Format von backends.py (nur Anbieter mit Key)."""
    cfg = load_config() if cfg is None else cfg
    out = {}
    for pid, p in (cfg.get("anbieter") or {}).items():
        a = ANBIETER.get(pid)
        if not a or not p.get("key"):
            continue
        modelle = [(m["model"], int(m.get("ctx") or a["ctx"])) for m in p.get("models") or []]
        regel = p.get("auto", AUTO_STANDARD.get(pid, False))
        if regel and not os.environ.get("CLAU_OFFLINE_MODELLE"):
            bekannt = {n for n, _ in modelle}
            for n, c in sorted(auto_modelle(pid, p["key"], regel if isinstance(regel, str) else "alle").items()):
                if n not in bekannt:
                    modelle.append((n, c or a["ctx"]))
        for name, ctx in modelle:
            mid = modell_id(a["prefix"], name, out)
            out[mid] = {"url": a["url"], "model": name, "ctx": ctx,
                        "name": name, "api_key": p["key"], "extern": pid,
                        "max_tokens": a.get("max_tokens", 0)}
    return out


# ── Assistent ────────────────────────────────────────────────────────────────

def _get(url, key):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key,
                                               "User-Agent": "clau-setup"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def modelle_holen(pid, key):
    """(Status, {Modellname: Kontext}). Status: ok | key (abgelehnt) | netz."""
    a = ANBIETER[pid]
    try:
        if a.get("pruefen"):          # OpenRouter: /models ist öffentlich, Key separat prüfen
            _get(a["url"] + a["pruefen"], key)
        data = _get(a["url"] + "/models", key).get("data") or []
    except urllib.error.HTTPError as e:
        return ("key" if e.code in (400, 401, 403) else "netz"), {}
    except Exception:
        return "netz", {}
    out = {}
    for m in data:
        mid = str(m.get("id") or "")
        if mid.startswith("models/"):  # Google
            mid = mid[len("models/"):]
        if mid:
            out[mid] = int(m.get("context_length") or 0)
    return "ok", out


def frage(text, standard=""):
    try:
        v = input(text).strip()
    except EOFError:
        print()
        raise KeyboardInterrupt
    return v or standard


def ja(text, standard=False):
    v = frage(f"{text} [{'J/n' if standard else 'j/N'}] ").lower()
    return standard if not v else v[0] in "jy"


def maske(key, offen=5):
    """Key für die Anzeige: Sternchen bis auf die letzten `offen` Zeichen."""
    key = key or ""
    return "*" * max(len(key) - offen, 0) + key[-offen:]


def key_eingabe(prompt, offen=5):
    """Key eintippen/einfügen: Sternchen, nur die letzten `offen` Zeichen sind lesbar. Ohne Terminal: getpass."""
    try:
        import termios
        import tty
        fd = sys.stdin.fileno()
        alt = termios.tcgetattr(fd)
    except Exception:
        return getpass.getpass(prompt)
    buf = []
    sys.stdout.write(prompt)
    sys.stdout.flush()
    try:
        tty.setcbreak(fd)
        while True:
            ch = sys.stdin.read(1)
            if ch in ("\r", "\n", ""):
                break
            if ch == "\x03":
                raise KeyboardInterrupt
            if ch in ("\x7f", "\b"):
                if buf:
                    buf.pop()
            elif ch >= " ":
                buf.append(ch)
            sys.stdout.write("\r\x1b[K" + prompt + maske("".join(buf), offen))
            sys.stdout.flush()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, alt)
        sys.stdout.write("\n")
    return "".join(buf)


def key_erfragen(env, alt):
    """Neuer Key (verdeckt), vorhandener oder aus der Umgebung. Leer = überspringen."""
    vorschlag = alt or os.environ.get(env, "")
    if vorschlag:
        woher = "gespeicherten" if alt else f"aus ${env}"
        hint = f"Enter = {woher} Key {maske(vorschlag)} behalten, - = entfernen"
    else:
        hint = "Enter = überspringen"
    v = key_eingabe(f"  API-Key ({hint}; zu sehen sind nur die letzten 5 Zeichen): ").strip()
    if v == "-":
        return ""
    return v or vorschlag


def modelle_suchen(pid, verfuegbar, gewaehlt):
    a = ANBIETER[pid]
    while True:
        s = frage("  Weiteres Modell suchen (Teil des Namens, Enter = fertig): ").lower()
        if not s:
            return gewaehlt
        treffer = sorted(m for m in verfuegbar if s in m.lower())
        if not treffer:
            if ja(f"  Nicht in der Liste. '{s}' trotzdem als genauen Modellnamen eintragen?"):
                gewaehlt.append({"model": s, "ctx": a["ctx"]})
            continue
        for i, m in enumerate(treffer[:30], 1):
            print(f"    {i:2}) {m}")
        if len(treffer) > 30:
            print(f"    … {len(treffer) - 30} weitere, Suche genauer eingeben")
        for n in re.split(r"[ ,]+", frage("  Nummern hinzufügen (z.B. 1 3): ")):
            if n.isdigit() and 1 <= int(n) <= min(len(treffer), 30):
                m = treffer[int(n) - 1]
                if all(g["model"] != m for g in gewaehlt):
                    gewaehlt.append({"model": m, "ctx": verfuegbar[m] or a["ctx"]})
                    print(f"    + {m}")


def anbieter_einrichten(pid, cfg):
    a = ANBIETER[pid]
    anbieter = cfg.setdefault("anbieter", {})
    alt = anbieter.get(pid) or {}
    print(f"\n── {a['name']}")
    while True:
        key = key_erfragen(a["env"], alt.get("key", ""))
        if not key:
            if anbieter.pop(pid, None):
                print("  Entfernt.")
            return
        status, verfuegbar = modelle_holen(pid, key)
        if status == "key":
            print("  ✗ Der Anbieter lehnt den Key ab.")
            if ja("  Neu eingeben?", True):
                alt = {}
                os.environ.pop(a["env"], None)
                continue
            return
        break
    if status == "netz":
        print("  ! Modellliste nicht abrufbar — Key wird ungeprüft gespeichert.")
    else:
        print(f"  ✓ Verbindung ok, {len(verfuegbar)} Modelle verfügbar.")
    gewaehlt = list(alt.get("models") or [])
    if not gewaehlt:
        for m, ctx in a["defaults"]:
            if verfuegbar and m not in verfuegbar:
                print(f"  ! Vorschlag {m} gibt es beim Anbieter nicht — ausgelassen.")
                continue
            gewaehlt.append({"model": m, "ctx": verfuegbar.get(m) or ctx})
    print("  Modelle: " + (", ".join(g["model"] for g in gewaehlt) or "(keine)"))
    gewaehlt = modelle_suchen(pid, verfuegbar, gewaehlt)
    anbieter[pid] = {"key": key, "models": gewaehlt}


def anthropic_einrichten(cfg):
    print("\n── Anthropic (Claude)")
    print("  1) Claude-Abo (Pro/Max): Anmeldung macht Claude Code selbst beim ersten Start  [Standard]")
    print("  2) API-Key (Abrechnung pro Token)")
    alt = cfg.get("anthropic") or {}
    standard = "2" if alt.get("modus") == "key" else "1"
    if frage(f"  Auswahl [1/2, Enter={standard}]: ", standard) == "2":
        key = key_erfragen("ANTHROPIC_API_KEY", alt.get("key", ""))
        if key:
            cfg["anthropic"] = {"modus": "key", "key": key}
            return
        print("  Kein Key — es bleibt beim Abo.")
    cfg["anthropic"] = {"modus": "abo"}
    if abo_angemeldet() is False:
        print("  ! Claude Code ist nicht (mehr) angemeldet. Vor Headless-/Skript-Aufrufen einmal")
        print("    'claude auth login' ausführen (interaktiv starten mit 'clau' geht auch).")


def abo_angemeldet():
    """True/False laut 'claude auth status'; None, wenn nicht feststellbar."""
    import shutil
    import subprocess
    import claude_schalter
    if not claude_schalter.an():
        return None
    exe = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")
    if not os.path.isfile(exe):
        return None
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=20)
        return bool(json.loads(r.stdout).get("loggedIn"))
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        return None


def startmodell_waehlen(cfg):
    wahl = [("sonnet", "Claude Sonnet (Anthropic)"), ("opus", "Claude Opus (Anthropic)")]
    wahl += [("owl:" + k, v["model"]) for k, v in entries(cfg).items()]
    alt = cfg.get("start") or "sonnet"
    print("\n── Startmodell (für neue Projektordner; im Menü mit 'w' jederzeit wechselbar)")
    for i, (mid, name) in enumerate(wahl, 1):
        print(f"  {i:2}) {name:40} {mid}{'   [Enter]' if mid == alt else ''}")
    v = frage("  Auswahl: ")
    if v.isdigit() and 1 <= int(v) <= len(wahl):
        alt = wahl[int(v) - 1][0]
    cfg["start"] = alt


def setup():
    cfg = load_config()
    print("\nclau — Anbieter einrichten")
    print(f"Keys landen nur in {PATH} (chmod 600), nie in .clau.conf oder im Repo.")
    anthropic_einrichten(cfg)
    ids = list(ANBIETER)
    print("\n── Weitere Anbieter")
    for i, pid in enumerate(ids, 1):
        da = " (eingerichtet)" if (cfg.get("anbieter") or {}).get(pid) else ""
        print(f"  {i}) {ANBIETER[pid]['name']}{da}")
    print("  Hinweis: ChatGPT- und Gemini-Abos lassen sich hier nicht nutzen, nur API-Keys.")
    v = frage("  Welche einrichten/ändern? (z.B. 1 4, Enter = keine): ")
    for n in re.split(r"[ ,]+", v):
        if n.isdigit() and 1 <= int(n) <= len(ids):
            anbieter_einrichten(ids[int(n) - 1], cfg)
            save_config(cfg)          # nach jedem Anbieter sichern (Abbruch verliert nichts)
    startmodell_waehlen(cfg)
    save_config(cfg)
    print(f"\n✓ Gespeichert. Startmodell: {cfg['start']}")
    print("  Modell wechseln: clau → w     Anbieter ändern: clau --setup-providers")


def schnellstart_hinzu():
    """Menü a: Modelle des Anbieters in die Schnellstart-Liste aufnehmen (Nummern mit Komma)."""
    cfg = load_config()
    aktiv = [pid for pid, p in (cfg.get("anbieter") or {}).items() if pid in ANBIETER and p.get("key")]
    if not aktiv:
        print("Noch kein Anbieter mit Key eingerichtet (Menü k).")
        return
    pid = aktiv[0]
    if len(aktiv) > 1:
        for i, x in enumerate(aktiv, 1):
            print(f"  {i}) {ANBIETER[x]['name']}")
        v = frage("Anbieter [Enter=1]: ", "1")
        pid = aktiv[int(v) - 1] if v.isdigit() and 1 <= int(v) <= len(aktiv) else aktiv[0]
    p = cfg["anbieter"][pid]
    alle = auto_modelle(pid, p["key"], "alle")
    if not alle:
        print("Modellliste des Anbieters nicht abrufbar.")
        return
    gewaehlt = {m["model"] for m in p.get("models") or []}
    namen = sorted(alle)
    print(f"\n{ANBIETER[pid]['name']} — {len(namen)} Modelle (✓ = schon in der Schnellstart-Liste):")
    for i, n in enumerate(namen, 1):
        print(f"  {i:3}) {'✓' if n in gewaehlt else ' '} {n}")
    v = frage("Nummern zum Hinzufügen, mit Komma (z.B. 3,7,12; Enter = nichts): ")
    neu = 0
    for t in re.split(r"[ ,]+", v):
        if t.isdigit() and 1 <= int(t) <= len(namen) and namen[int(t) - 1] not in gewaehlt:
            n = namen[int(t) - 1]
            p.setdefault("models", []).append({"model": n, "ctx": alle[n] or ANBIETER[pid]["ctx"]})
            gewaehlt.add(n)
            neu += 1
    save_config(cfg)
    print(f"{neu} Modell(e) hinzugefügt.")


def schnellstart_weg(ids):
    """Menü d: Modelle (Modell-IDs wie qp-glm-5.4) aus der Schnellstart-Liste entfernen."""
    cfg = load_config()
    ent = entries(cfg)
    n = 0
    for mid in ids:
        e = ent.get(mid)
        p = (cfg.get("anbieter") or {}).get(e["extern"]) if e else None
        if p:
            vor = len(p.get("models") or [])
            p["models"] = [m for m in p.get("models") or [] if m["model"] != e["model"]]
            n += vor - len(p["models"])
    save_config(cfg)
    print(f"{n} Modell(e) entfernt.")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "setup"
    try:
        if cmd == "setup":
            setup()
        elif cmd == "add" and len(argv) > 2 and argv[2] in ANBIETER:
            cfg = load_config()
            anbieter_einrichten(argv[2], cfg)
            save_config(cfg)
        elif cmd == "list":
            for k, v in entries().items():
                print("\t".join([k, ANBIETER[v["extern"]]["name"].split(" (")[0], str(v["ctx"]), v["model"]]))
        elif cmd == "hinzu":
            schnellstart_hinzu()
        elif cmd == "weg":
            schnellstart_weg(argv[2:])
        elif cmd == "refresh":
            for f in ("modelle-%s.json" % p for p in ANBIETER):
                try:
                    os.remove(os.path.join(os.path.dirname(_cache_pfad("x")), f))
                except OSError:
                    pass
            print(len(entries()), "Modelle")
        elif cmd == "start":
            print(load_config().get("start") or "")
        elif cmd == "anthropic":
            cfg = load_config()
            anthropic_einrichten(cfg)
            save_config(cfg)
        elif cmd == "anthropic-abo":
            cfg = load_config()
            if not (cfg.get("anthropic") or {}).get("modus"):
                cfg["anthropic"] = {"modus": "abo"}
                save_config(cfg)
        elif cmd == "anthropic-key":
            a = load_config().get("anthropic") or {}
            print(a.get("key", "") if a.get("modus") == "key" else "")
        else:
            print(__doc__)
            return 2
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
