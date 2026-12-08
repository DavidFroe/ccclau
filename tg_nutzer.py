#!/usr/bin/env python3
"""Erlaubte Telegram-Nutzer verwalten – für „Telegram / Handy“ und für persönliche Bots (nanobot).

Quelle:
  handy        ~/.config/clau/telegram.conf  (CLAU_TG_ALLOWED_USER = IDs mit Komma,
                                              CLAU_TG_ALLOWED_NAMES = "id=Name;id=Name")
  bot:<name>   ~/.local/share/clau/front/<name>/config.json  (channels.telegram.allowFrom,
                                              Namen in <bot>/clau.json → nutzer_namen)

Befehle:
  liste <quelle>                     erlaubte IDs mit Namen (id<TAB>name)
  hinzufuegen <quelle> <id> [name]   ID erlauben (nur Zahlen)
  entfernen <quelle> <id>            ID wieder sperren
  absender <quelle>                  wer zuletzt an den Bot / in die Gruppe geschrieben hat (id<TAB>name)
  rollen bot:<name>                  Rolle je ID (id<TAB>admin|nutzer)
  rolle bot:<name> <id> admin|nutzer Rolle setzen (Admin = ccclau voll steuern; mindestens ein Admin bleibt)

Nur Standardbibliothek. Der Bot-Token wird nie ausgegeben.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from front_start import meta_lesen, meta_schreiben, admins_aus  # noqa: E402  (clau.json je Bot)

ID_RE = re.compile(r"^-?[0-9]{3,20}$")
BENUTZERNAME_RE = re.compile(r"^@?([A-Za-z][A-Za-z0-9_]{4,31})$")
NAME_RE = re.compile(r"[^\w .@-]", re.UNICODE)


def _cfg_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def _handy_pfad():
    return os.environ.get("CLAU_TG_CONF") or os.path.join(_cfg_home(), "clau", "telegram.conf")


def _bot_pfad(name):
    if not re.match(r"^[a-z0-9_-]{1,40}$", name or ""):
        raise SystemExit("Bot-Name ungültig: %r" % name)
    return os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "front", name, "config.json")


def _name_sauber(n):
    return NAME_RE.sub("", n or "").strip()[:40]


# ── telegram.conf (Shell-Format KEY="wert") ───────────────────────────────────

def _conf_lesen(pfad):
    werte = {}
    try:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                m = re.match(r'^\s*([A-Z_][A-Z0-9_]*)=("([^"]*)"|(\S*))', z)
                if m:
                    werte[m.group(1)] = m.group(3) if m.group(3) is not None else m.group(4)
    except OSError:
        pass
    return werte


def _conf_setzen(pfad, werte):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    zeilen = []
    try:
        with open(pfad, encoding="utf-8") as f:
            zeilen = f.read().splitlines()
    except OSError:
        pass
    for k, v in werte.items():
        neu = '%s="%s"' % (k, v.replace('"', ""))
        for i, z in enumerate(zeilen):
            if z.startswith(k + "="):
                zeilen[i] = neu
                break
        else:
            zeilen.append(neu)
    fd = os.open(pfad + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(zeilen) + "\n")
    os.replace(pfad + ".tmp", pfad)
    os.chmod(pfad, 0o600)


# ── Lesen/Schreiben je Quelle ────────────────────────────────────────────────

def _lesen(quelle):
    """(ids, namen{id: name}, token)"""
    if quelle == "handy":
        w = _conf_lesen(_handy_pfad())
        ids = [i.strip() for i in (w.get("CLAU_TG_ALLOWED_USER") or "").split(",") if i.strip()]
        namen = {}
        for teil in (w.get("CLAU_TG_ALLOWED_NAMES") or "").split(";"):
            if "=" in teil:
                k, v = teil.split("=", 1)
                namen[k.strip()] = v.strip()
        return ids, namen, w.get("CLAU_TG_BOT_TOKEN", "")
    if quelle.startswith("bot:"):
        pfad = _bot_pfad(quelle[4:])
        try:
            with open(pfad, encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            raise SystemExit("Bot nicht gefunden: %s" % quelle[4:])
        tg = cfg.get("channels", {}).get("telegram", {})
        meta = meta_lesen(os.path.dirname(pfad))
        with open(pfad, encoding="utf-8") as f:   # meta_lesen kann ein altes clau-Feld entfernt haben
            cfg = json.load(f)
        tg = cfg.get("channels", {}).get("telegram", {})
        return ([str(x) for x in tg.get("allowFrom") or []],
                dict(meta.get("nutzer_namen") or {}), tg.get("token", ""))
    raise SystemExit("Quelle muss 'handy' oder 'bot:<name>' sein")


def _schreiben(quelle, ids, namen):
    namen = {k: v for k, v in namen.items() if k in ids}
    if quelle == "handy":
        _conf_setzen(_handy_pfad(), {
            "CLAU_TG_ALLOWED_USER": ",".join(ids),
            "CLAU_TG_ALLOWED_NAMES": ";".join("%s=%s" % (k, v) for k, v in namen.items()),
        })
        return
    pfad = _bot_pfad(quelle[4:])
    with open(pfad, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.setdefault("channels", {}).setdefault("telegram", {})["allowFrom"] = ids
    cfg.pop("clau", None)
    meta = meta_lesen(os.path.dirname(pfad))
    meta["nutzer_namen"] = namen
    meta_schreiben(os.path.dirname(pfad), meta)
    fd = os.open(pfad + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(pfad + ".tmp", pfad)


# ── Befehle ──────────────────────────────────────────────────────────────────

def liste(quelle):
    ids, namen, _ = _lesen(quelle)
    for i in ids:
        print("%s\t%s" % (i, namen.get(i, "")))


def hinzufuegen(quelle, uid, name=""):
    uid = (uid or "").strip()
    m = BENUTZERNAME_RE.match(uid)
    if m and quelle.startswith("bot:"):
        # nanobot erlaubt auch Benutzernamen (id|username-Abgleich). Schwächer als die Zahl:
        # ein Benutzername kann geändert und später von jemand anderem belegt werden.
        uid = m.group(1)
        print("Hinweis: @%s ist ein Benutzername. Sicherer ist die feste User-ID (Zahl, von @userinfobot)." % uid)
    elif not ID_RE.match(uid):
        if m:
            raise SystemExit("Hier zählt nur die User-ID (Zahl) – über „Telegram / Handy“ lässt sich Code auf "
                             "diesem Rechner ausführen, und ein @Name kann den Besitzer wechseln. Die Zahl "
                             "bekommt die Person von @userinfobot (Start drücken).")
        raise SystemExit("Die User-ID ist eine Zahl (z. B. 123456789) – die Person bekommt sie von "
                         "@userinfobot (Start drücken).")
    ids, namen, _ = _lesen(quelle)
    if quelle.startswith("bot:") and "admins" not in meta_lesen(os.path.dirname(_bot_pfad(quelle[4:]))):
        # Rollen festschreiben: wer bisher als Erster drinstand (Besitzer), bleibt Admin; neue sind Nutzer.
        # Ist noch niemand eingetragen, wird der erste Nutzer Admin.
        _admins_schreiben(quelle, ids[:1] or [uid])
    if uid not in ids:
        ids.append(uid)
    if _name_sauber(name):
        namen[uid] = _name_sauber(name)
    _schreiben(quelle, ids, namen)
    print("✅ erlaubt: %s%s" % (uid, (" (%s)" % namen[uid]) if namen.get(uid) else ""))


def entfernen(quelle, uid):
    ids, namen, _ = _lesen(quelle)
    if uid not in ids:
        raise SystemExit("%s ist nicht erlaubt – nichts zu tun." % uid)
    if quelle.startswith("bot:"):
        adm = _admins(quelle, ids)
        if uid in adm and len([a for a in adm if a in ids]) <= 1:
            raise SystemExit("%s ist der letzte Admin – erst jemand anderen zum Admin machen." % uid)
    ids.remove(uid)
    _schreiben(quelle, ids, namen)
    if quelle.startswith("bot:"):
        _admins_schreiben(quelle, [a for a in _admins(quelle, ids + [uid]) if a != uid])
    print("✅ entfernt: %s" % uid)


# ── Rollen (nur persönlicher Bot) ─────────────────────────────────────────────

def _admins(quelle, ids):
    return admins_aus(meta_lesen(os.path.dirname(_bot_pfad(quelle[4:]))), ids)


def _admins_schreiben(quelle, admins):
    d = os.path.dirname(_bot_pfad(quelle[4:]))
    meta = meta_lesen(d)
    meta["admins"] = sorted(set(admins))
    meta_schreiben(d, meta)


def rollen(quelle):
    if not quelle.startswith("bot:"):
        raise SystemExit("Rollen gibt es nur beim Telegram-Bot (bot:<name>)")
    ids, _, _ = _lesen(quelle)
    adm = _admins(quelle, ids)
    for i in ids:
        print("%s\t%s" % (i, "admin" if i in adm else "nutzer"))


def rolle(quelle, uid, neu):
    if not quelle.startswith("bot:"):
        raise SystemExit("Rollen gibt es nur beim Telegram-Bot (bot:<name>)")
    if neu not in ("admin", "nutzer"):
        raise SystemExit("Rolle muss admin oder nutzer sein")
    ids, namen, _ = _lesen(quelle)
    if uid not in ids:
        raise SystemExit("%s ist nicht freigeschaltet – erst hinzufügen." % uid)
    adm = [a for a in _admins(quelle, ids) if a in ids]
    if neu == "admin":
        adm.append(uid)
    else:
        if uid in adm and len(adm) <= 1:
            raise SystemExit("%s ist der einzige Admin – es muss immer einen geben." % uid)
        adm = [a for a in adm if a != uid]
    _admins_schreiben(quelle, adm)
    print("✅ %s%s ist jetzt %s" % (uid, (" (%s)" % namen[uid]) if namen.get(uid) else "",
                                    "Admin" if neu == "admin" else "Nutzer"))


def absender(quelle):
    """Wer zuletzt geschrieben hat (getUpdates). Läuft der Bot gerade, liefert Telegram 409."""
    _, _, token = _lesen(quelle)
    if not token:
        raise SystemExit("Kein Token gespeichert.")
    url = "https://api.telegram.org/bot%s/getUpdates?timeout=0" % token
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 409:
            raise SystemExit("Der Bot läuft gerade und holt die Nachrichten selbst ab – "
                             "kurz stoppen, dann erneut versuchen (oder die ID eintippen).")
        raise SystemExit("Telegram antwortet mit Fehler %d." % e.code)
    except (urllib.error.URLError, OSError, ValueError):
        raise SystemExit("Telegram nicht erreichbar.")
    gesehen = {}
    for u in d.get("result", []):
        m = u.get("message") or u.get("edited_message") or u.get("channel_post") or {}
        fr = m.get("from") or {}
        if fr.get("id") and not fr.get("is_bot"):
            name = " ".join(x for x in (fr.get("first_name"), fr.get("last_name")) if x)
            if fr.get("username"):
                name = (name + " @" + fr["username"]).strip()
            gesehen[str(fr["id"])] = _name_sauber(name)
    for uid, name in gesehen.items():
        print("%s\t%s" % (uid, name))


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    bef, quelle = argv[0], argv[1]
    if bef == "liste":
        liste(quelle)
    elif bef == "hinzufuegen" and len(argv) >= 3:
        hinzufuegen(quelle, argv[2], " ".join(argv[3:]))
    elif bef == "entfernen" and len(argv) >= 3:
        entfernen(quelle, argv[2])
    elif bef == "absender":
        absender(quelle)
    elif bef == "rollen":
        rollen(quelle)
    elif bef == "rolle" and len(argv) >= 4:
        rolle(quelle, argv[2], argv[3])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
