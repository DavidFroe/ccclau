#!/usr/bin/env python3
"""Live-Abfragen der QuiteQue-Middleware: Modelle und Anbieter-Zustand.

Immer zuerst live (/v1/models, kurzes Zeitlimit); nur wenn das nicht klappt, gilt der Zwischenspeicher
(~/.cache/clau/owl_models.json) – dann steht in der Ausgabe „Quelle: Cache (Alter …)“. Ein Live-Treffer
aktualisiert den Zwischenspeicher gleich mit.

Aufruf:
  modelle_live.py modelle [--json] [--filter lokal|gratis|online|text|vision|tools]... [--anbieter NAME]
                          [--auch-offline] [--id ID]
  modelle_live.py anbieter [--json]
Als Modul: holen(), normal(), filtern(), pruefen(modell_id), anbieter_status().

Felder, die der Server (noch) nicht meldet – Fähigkeiten, Slots/Sessions, Hit-Prüfung, Denk-Tokens –
werden mit „-“ bzw. null ausgegeben, nie geraten.
"""
import json
import os
import re
import sys
import time
import urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "owl_models.json")
FILTER = ("lokal", "gratis", "online", "text", "vision", "tools")
# Medien-/Suchanbieter sind keine Chat-Modelle (wie im Schnellstart)
KEIN_TEXT = {"searchllm", "ohrwurm"}
# Zustände, in denen ein Modell Anfragen annimmt (COLD lädt bei Bedarf)
ONLINE = ("OK", "TEST")


class KeineListe(Exception):
    pass


def _url():
    import clau_conf
    return clau_conf.qq_url()


def _kopf():
    import clau_header
    h = {"Accept": "application/json"}
    h.update(clau_header.aktivitaets_header())
    h.setdefault("X-Agent-Tool", clau_header.header_wert("ccclau-modelle"))
    return h


def _cache_lesen():
    try:
        with open(CACHE, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("data") or [], max(0, int(time.time() - os.path.getmtime(CACHE)))
    except (OSError, ValueError):
        return [], None


def holen(zeit=8, live=True):
    """(modelle, quelle, alter_s): quelle 'live' oder 'cache'; alter_s nur beim Cache."""
    url = _url()
    if live and url and "<" not in url and "quiteque.example" not in url:
        try:
            req = urllib.request.Request(url + "/v1/models", headers=_kopf())
            with urllib.request.urlopen(req, timeout=zeit) as r:
                roh = r.read()
            data = json.loads(roh.decode("utf-8")).get("data") or []
            if data:
                try:
                    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
                    tmp = CACHE + ".tmp.%d" % os.getpid()
                    with open(tmp, "wb") as f:
                        f.write(roh)
                    os.replace(tmp, CACHE)
                except OSError:
                    pass
                return data, "live", None
        except Exception:
            pass
    data, alter = _cache_lesen()
    if not data:
        raise KeineListe("QuiteQue antwortet nicht und es gibt keinen Zwischenspeicher")
    return data, "cache", alter


def _erste(m, *namen):
    for n in namen:
        if m.get(n) not in (None, "", []):
            return m[n]
    return None


def _faehigkeiten(m):
    """Nur, was der Server meldet. Liste kleingeschriebener Wörter oder None, wenn nichts gemeldet wird."""
    f = _erste(m, "capabilities", "faehigkeiten", "features")
    out = []
    if isinstance(f, dict):
        out = [k.lower() for k, v in f.items() if v]
    elif isinstance(f, (list, tuple)):
        out = [str(x).lower() for x in f]
    mod = _erste(m, "modalities", "input_modalities")
    if isinstance(mod, (list, tuple)):
        out += [str(x).lower() for x in mod if str(x).lower() not in out]
    for schl, wort in (("supports_vision", "vision"), ("vision", "vision"), ("supports_tools", "tools"),
                       ("tools", "tools"), ("supports_tool_calls", "tools")):
        if m.get(schl) is True and wort not in out:
            out.append(wort)
    if m.get("thinking"):
        out.append("denken")
    if "image" in out and "vision" not in out:
        out.append("vision")
    if "tool_use" in out and "tools" not in out:
        out.append("tools")
    if "function_calling" in out and "tools" not in out:
        out.append("tools")
    gemeldet = any(k in m for k in ("capabilities", "faehigkeiten", "features", "modalities", "input_modalities",
                                    "supports_vision", "supports_tools", "supports_tool_calls"))
    return (sorted(set(out)) if (out or gemeldet) else None)


def persona_tauglich(modell, liste=None):
    """Kennt das Modell {REASON:<modus>}-Personas? Quelle: Feld reasoning der QuiteQue-Liste.
    Rückgabe (art, text): 'ja' | 'nein' | 'unbekannt' (Liste nicht erreichbar / kein owl-Modell – nichts raten)."""
    mid = str(modell or "")
    if mid.startswith("owl:"):
        mid = mid[4:]
    if not mid or not mid.isdigit():
        return "unbekannt", "kein owl-Modell mit Nummer"
    try:
        if liste is None:
            liste = holen(zeit=8)[0]
    except Exception:
        return "unbekannt", "Modellliste nicht erreichbar"
    for x in liste:
        if str(x.get("numerical_id") if x.get("numerical_id") is not None else x.get("id")) == mid:
            r = x.get("reasoning")
            if not isinstance(r, dict) or not r:
                return "nein", "Modell %s meldet kein reasoning – es kennt keine Persona-Modi" % mid
            wege = r.get("how") or []
            if "prompt" in wege or r.get("prompt_modes"):
                return "ja", "Modell %s kennt Persona-Modi" % mid
            return "nein", "Modell %s kennt nur Stufen (param), keine Persona im Prompt" % mid
    return "unbekannt", "Modell %s nicht in der Liste" % mid


def normal(m):
    """Ein Modelleintrag des Servers in feste Felder."""
    p = m.get("pricing") or {}
    gratis = bool(p.get("is_free"))
    ein, aus = p.get("input_per_mtok"), p.get("output_per_mtok")
    st = str(m.get("status") or "?")
    slots = _erste(m, "slots", "max_sessions", "session_limit", "max_concurrent", "concurrency")
    sess = _erste(m, "sessions", "active_sessions", "slots_used")
    pool = m.get("free_pool_size")
    return {
        "id": str(m.get("numerical_id") if m.get("numerical_id") is not None else m.get("id")),
        "name": (m.get("name") or "").replace("\t", " "),
        "anbieter": m.get("owned_by") or "",
        "status": re.split(r"[ :]", st, 1)[0] or "?",
        "status_text": st,
        "kontext": int(m.get("context_window") or 0),
        "max_ausgabe": m.get("max_output"),
        "faehigkeiten": _faehigkeiten(m),
        "slots": slots,
        "sessions": sess,
        "pool": ({"gesamt": pool, "frei": m.get("free_pool_available")} if pool else None),
        "gratis": gratis,
        "preis_ein": None if gratis else ein,
        "preis_aus": None if gratis else aus,
        "engine": m.get("engine") or None,      # kommt von QuiteQue; fehlt das Feld, bleibt es leer
        "reasoning": m.get("reasoning"),         # Stufen/Persona-Modi, falls der Server sie meldet; fehlt das Feld: None (nichts geraten)
        "triage_kosten": m.get("triage_cost"),
        "triage_verfuegbar": m.get("triage_available"),
        "lokal": m.get("owned_by") == "propellera",
        "text": (m.get("context_window") or 0) > 0 and m.get("owned_by") not in KEIN_TEXT,
    }


def _online(n):
    return n["status"] in ONLINE or n["status"] == "COLD"


def filtern(liste, filter_=(), anbieter="", auch_offline=False, kennung=""):
    """liste = normalisierte Einträge. Mehrere Filter gelten zusammen (UND)."""
    out = []
    for n in liste:
        if kennung and n["id"] != str(kennung):
            continue
        if anbieter and n["anbieter"].lower() != anbieter.lower():
            continue
        if not auch_offline and not kennung and not _online(n):
            continue
        ok = True
        for f in filter_:
            if f == "lokal":
                ok = n["lokal"]
            elif f == "gratis":
                ok = n["gratis"]
            elif f == "online":
                ok = _online(n)
            elif f == "text":
                ok = n["text"]
            elif f in ("vision", "tools"):
                ok = bool(n["faehigkeiten"]) and f in n["faehigkeiten"]
            if not ok:
                break
        if ok:
            out.append(n)
    return out


def preis_text(n):
    if n["gratis"]:
        return "GRATIS"
    if n["preis_ein"] is None and n["preis_aus"] is None:
        return "-"
    return "$%.2f/$%.2f" % (n["preis_ein"] or 0, n["preis_aus"] or 0)


def _zahl_kurz(z):
    if not z:
        return "-"
    return ("%dM" % (z // 1_000_000) if z % 1_000_000 == 0 and z >= 1_000_000 else
            ("%dK" % (z // 1000) if z >= 1000 else str(z)))


def _slots_text(n):
    if n["pool"]:
        return "Pool %s/%s" % (n["pool"]["frei"], n["pool"]["gesamt"])
    if n["slots"] is None and n["sessions"] is None:
        return "-"
    return "%s/%s" % (n["sessions"] if n["sessions"] is not None else "?", n["slots"] if n["slots"] is not None else "?")


def tabelle(liste):
    kopf = ("ID", "NAME", "ANBIETER", "STATUS", "KONTEXT", "FÄHIGKEITEN", "SLOTS", "PREIS")
    zeilen = [kopf]
    for n in liste:
        f = n["faehigkeiten"]
        zeilen.append((n["id"], n["name"][:34], n["anbieter"], n["status"], _zahl_kurz(n["kontext"]),
                       "-" if f is None else (",".join(f) or "text"), _slots_text(n), preis_text(n)))
    w = [max(len(str(z[i])) for z in zeilen) for i in range(len(kopf))]
    return "\n".join("  ".join(str(c).ljust(w[i]) for i, c in enumerate(z)).rstrip() for z in zeilen)


def herkunft_text(quelle, alter):
    if quelle == "live":
        return "Quelle: live von QuiteQue"
    return "Quelle: Zwischenspeicher (Alter %d min) – QuiteQue antwortet nicht" % ((alter or 0) // 60)


def modelle(filter_=(), anbieter="", auch_offline=False, kennung="", live=True):
    """Dict mit quelle, alter_s, modelle (normalisiert, gefiltert), gesamt."""
    roh, quelle, alter = holen(live=live)
    alle = [normal(m) for m in roh]
    return {"quelle": quelle, "alter_s": alter, "gesamt": len(alle),
            "modelle": filtern(alle, filter_, anbieter, auch_offline, kennung)}


def pruefen(modell_id, live=True):
    """Prüft ein Modell gegen die LIVE-Liste (für den Preset-Assistenten).
    Rückgabe: dict(ok, gefunden, status, kontext, einzel_session, hinweise, quelle, modell)."""
    k = str(modell_id)
    if k.startswith("owl:"):
        k = k[4:]
    try:
        d = modelle(kennung=k, live=live)
    except KeineListe as e:
        return {"ok": False, "gefunden": False, "hinweise": [str(e)], "quelle": None, "modell": None}
    hinweise = []
    if d["quelle"] != "live":
        hinweise.append("nur Zwischenspeicher geprüft (Alter %d min)" % ((d["alter_s"] or 0) // 60))
    if not d["modelle"]:
        return {"ok": False, "gefunden": False, "hinweise": ["Modell %s gibt es nicht" % k] + hinweise,
                "quelle": d["quelle"], "modell": None}
    n = d["modelle"][0]
    ok = _online(n)
    if not ok:
        hinweise.append("Status %s, nicht einsatzbereit" % n["status_text"])
    if not n["text"]:
        ok = False
        hinweise.append("kein Chat-Modell (Medien/Suche)")
    einzel = n["slots"] == 1 or n["slots"] == "1"
    if einzel:
        hinweise.append("Einzel-Sitzung: nur eine Sitzung gleichzeitig")
    return {"ok": ok, "gefunden": True, "status": n["status_text"], "kontext": n["kontext"],
            "einzel_session": einzel, "hinweise": hinweise, "quelle": d["quelle"], "modell": n}


def preis(kennung):
    """(Eingabe, Ausgabe) in $ je Mio Tokens aus der Modellliste; (0, 0) bei gratis, None wenn unbekannt."""
    k = str(kennung)[4:] if str(kennung).startswith("owl:") else str(kennung)
    try:
        roh, _q, _a = holen(zeit=4)
    except KeineListe:
        return None
    for m in roh:
        if k in (str(m.get("numerical_id")), str(m.get("id"))):
            p = m.get("pricing") or {}
            return (0.0, 0.0) if p.get("is_free") else (p.get("input_per_mtok") or 0.0, p.get("output_per_mtok") or 0.0)
    return None


def budget_stand(budget_id, zeit=5):
    """GET /v1/budget/<id> von QuiteQue als dict, sonst None (Endpunkt fehlt/nicht erreichbar)."""
    import re as _re
    url = _url()
    if not _re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", str(budget_id)) or not url or "<" in url or "quiteque.example" in url:
        return None
    try:
        req = urllib.request.Request(url + "/v1/budget/" + str(budget_id), headers=_kopf())
        with urllib.request.urlopen(req, timeout=zeit) as r:
            d = json.loads(r.read().decode("utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def triage_zaehler(zeit=5):
    """QuiteQue /status: total_triage_hits und total_passthrough (None, wenn nicht abrufbar oder nicht gemeldet)."""
    leer = {"triage_treffer": None, "durchgereicht": None, "quelle": None}
    url = _url()
    if not url or "<" in url or "quiteque.example" in url:
        return leer
    try:
        req = urllib.request.Request(url + "/status", headers=_kopf())
        with urllib.request.urlopen(req, timeout=zeit) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:
        return leer
    if not isinstance(d, dict):
        return leer
    t, p = d.get("total_triage_hits"), d.get("total_passthrough")
    return {"triage_treffer": t, "durchgereicht": p, "quelle": "live"}


def anbieter_status(live=True):
    """Je Anbieter (owned_by) Zustand der Modelle; dazu die lokal eingerichteten Endpunkte."""
    roh, quelle, alter = holen(live=live)
    alle = [normal(m) for m in roh]
    je = {}
    for n in alle:
        a = je.setdefault(n["anbieter"] or "?", {"anbieter": n["anbieter"] or "?", "modelle": 0, "online": 0,
                                                "zustaende": {}, "beispiele_aus": []})
        a["modelle"] += 1
        a["zustaende"][n["status"]] = a["zustaende"].get(n["status"], 0) + 1
        if _online(n):
            a["online"] += 1
        elif len(a["beispiele_aus"]) < 3:
            a["beispiele_aus"].append("%s (%s)" % (n["id"], n["status"]))
    for a in je.values():
        a["zustand"] = ("OK" if a["online"] == a["modelle"] else "TEIL" if a["online"] else "AUS")
    endpunkte = []
    try:
        import endpunkte as ep
        for i, name, sym, detail in ep.zeilen(_url()):
            endpunkte.append({"id": i, "name": name, "zustand": sym, "detail": detail})
    except Exception:
        pass
    return {"quelle": quelle, "alter_s": alter, "anbieter": sorted(je.values(), key=lambda a: (-a["online"], a["anbieter"])),
            "endpunkte": endpunkte, "middleware": middleware_meldung(roh), "triage": triage_zaehler() if live else None}


def middleware_meldung(roh):
    """Meldet die Middleware, ob die Hit-Prüfung (Cache-Treffer) aktiv ist und ob Antworten
    Denk-Tokens mitliefern? Aus /v1/models nicht lesbar → null (unbekannt), nie geraten."""
    def _flag(*namen):
        for m in roh:
            for n in namen:
                if n in m:
                    return bool(m[n])
        return None
    return {"hit_pruefung": _flag("cache_hit_check", "hit_pruefung"),
            "denk_tokens": _flag("reports_thinking_tokens", "denk_tokens")}


def anbieter_tabelle(d):
    zeilen = [("ANBIETER", "ZUSTAND", "ONLINE", "ZUSTÄNDE", "AUSFÄLLE (Beispiele)")]
    for a in d["anbieter"]:
        zeilen.append((a["anbieter"], a["zustand"], "%d/%d" % (a["online"], a["modelle"]),
                       ", ".join("%s×%d" % (k, v) for k, v in sorted(a["zustaende"].items())),
                       "; ".join(a["beispiele_aus"]) or "-"))
    w = [max(len(str(z[i])) for z in zeilen) for i in range(5)]
    out = ["  ".join(str(c).ljust(w[i]) for i, c in enumerate(z)).rstrip() for z in zeilen]
    if d["endpunkte"]:
        out += ["", "Endpunkte auf diesem Rechner:"]
        out += ["  %-10s %-5s %s" % (e["name"], e["zustand"], e["detail"]) for e in d["endpunkte"]]
    mw = d["middleware"]
    out += ["", "Middleware: Hit-Prüfung %s, Denk-Tokens %s" % (
        {True: "aktiv", False: "aus", None: "unbekannt (meldet QuiteQue nicht)"}[mw["hit_pruefung"]],
        {True: "werden geliefert", False: "werden nicht geliefert", None: "unbekannt (meldet QuiteQue nicht)"}[mw["denk_tokens"]])]
    tz = d.get("triage") or {}
    if tz.get("quelle"):
        out.append("Triage (seit QuiteQue-Start): %s Treffer, %s durchgereicht" % (
            "?" if tz["triage_treffer"] is None else tz["triage_treffer"], "?" if tz["durchgereicht"] is None else tz["durchgereicht"]))
    else:
        out.append("Triage-Zähler: /status von QuiteQue nicht abrufbar")
    return "\n".join(out)


def main(argv):
    if len(argv) == 2 and argv[0] == "preis":          # clau.sh: "<ein> <aus>" je Mio Tokens
        p = preis(argv[1])
        print("%s %s" % p if p else "0 0")
        return 0
    if len(argv) == 2 and argv[0] == "budget":
        print(json.dumps(budget_stand(argv[1]), ensure_ascii=False))
        return 0
    if not argv or argv[0] not in ("modelle", "anbieter"):
        print(__doc__, file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    js, filt, anb, offl, kennung = False, [], "", False, ""
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--json":
            js = True
        elif a == "--auch-offline":
            offl = True
        elif a in ("--filter", "--anbieter", "--id") and i + 1 < len(rest):
            i += 1
            if a == "--filter":
                for f in rest[i].split(","):
                    if f not in FILTER:
                        print("--filter erwartet: %s" % "|".join(FILTER), file=sys.stderr)
                        return 2
                    filt.append(f)
            elif a == "--anbieter":
                anb = rest[i]
            else:
                kennung = rest[i]
        else:
            print("unbekannte Option: %s" % a, file=sys.stderr)
            return 2
        i += 1
    try:
        if cmd == "anbieter":
            d = anbieter_status()
            print(json.dumps(d, ensure_ascii=False, indent=1) if js else
                  anbieter_tabelle(d) + "\n\n" + herkunft_text(d["quelle"], d["alter_s"]))
            return 0
        d = modelle(filt, anb, offl, kennung)
    except KeineListe as e:
        print(str(e), file=sys.stderr)
        return 1
    if js:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    print(tabelle(d["modelle"]))
    extra = ""
    if any(f in ("vision", "tools") for f in filt) and d["modelle"] == [] and d["gesamt"]:
        extra = "\nHinweis: QuiteQue meldet Fähigkeiten (noch) nicht für alle Modelle – ohne Angabe passt kein Filter."
    print("\n%d von %d Modellen%s. %s%s" % (len(d["modelle"]), d["gesamt"],
          "" if offl else " (ohne ausgefallene; --auch-offline zeigt alle)", herkunft_text(d["quelle"], d["alter_s"]), extra))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
