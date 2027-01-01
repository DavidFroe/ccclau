#!/usr/bin/env python3
"""Modelle je Rolle: welches Modell (und welcher Harness) ccclau auf diesem Rechner nimmt für
  agent     – die Hauptsitzung (clau)
  subagent  – Arbeiter (clau --spawn) und Plugin-Sitzungen des Bots
  nanobot   – den Telegram-Bot (Frontend)

Gilt für den ganzen Rechner: ~/.config/clau/rollen.json (nicht im Git).
Ausdrücklich Gesetztes geht immer vor (clau -m, .clau.conf, Umgebungsvariablen, Vorlagen).
Ebenen: Sitzung (Menü der Sitzung, Punkt Rollen) > Ordner (.clau.conf: CLAU_ROLLE_<ROLLE>_<FELD>=…) > global (rollen.json).
Beispiel: CLAU_ROLLE_SUBAGENT_MODELL=owl:141 CLAU_ROLLE_SUBAGENT_EFFORT=low

Aufruf:
  rollen.py zeigen                         Übersicht
  rollen.py wert <rolle> <feld>            ein Wert (leer, wenn nicht gesetzt)
  rollen.py setze <rolle> feld=wert ...    setzen (wert leer = Standard)
  rollen.py presets                        Subagenten-Presets (Name, Harness, Modell)
  rollen.py preset <name> harness=pi modell=owl:279 [effort=low] [info=Text] [prompt=Text] [nur_lesen=ja|nein] [pruefung=Befehl] [sparsam=auto|ja|nein] [kompakt=ja|nein] [forge=ja|nein]
                                           Preset anlegen/ändern (effort wirkt nur bei harness=claude)
  rollen.py preset-assistent name=… modell=… [harness=claude] [effort=…] [tools=Read,Glob] [sandbox=ja]
                           [beschreibung=…] [--aktion=anlegen|aendern|loeschen|liste] [--erzwingen]
                           nicht-interaktiv, prüft das Modell gegen die LIVE-Liste (da? Status OK? Kontext, Einzel-Session),
                           schreibt das Preset und antwortet mit JSON
  rollen.py preset-weg <name>              Preset entfernen
  rollen.py preset-umbenennen <alt> <neu>  Preset umbenennen (Felder/Platz bleiben, Plugin-Zuordnung zieht mit)
  rollen.py preset-vorschlaege             bewährte Vorschläge anlegen (vorhandene bleiben)
  rollen.py plugin-presets-uebersicht      je Plugin mit Feld …_SUB_PRESETS: name<TAB>zugewiesene Presets
  rollen.py plugin-rollen-import <plugin>  Rollen des Plugins als Presets <plugin>-<rolle> übernehmen
                                           (nur fehlende; vorhandene bleiben, danach im Menü änderbar)
Felder: modell, harness, effort; beim Telegram-Bot modell, bilder (ja|nein: Modell versteht Bilder) und
statusmeldung (Minuten; 0 = aus) und besinnung (nach so vielen tausend Token in einer Antwort
bekommt er den Hinweis „geh einen Schritt zurück, gib es an die Fachsitzung ab“; 0 = aus) und werkzeugmeldungen (ja|nein: „Moment, ich …“-Zwischenmeldungen
zu Werkzeugaufrufen, Standard nein); bei den Subagenten außerdem parallel (Zahl gleichzeitiger Harness-Sitzungen,
der Bot zählt nicht mit) und debug (Meldestufe an den Nutzer: 0 alles, 1 jeder Denkschritt, 2 jeder erledigte
Punkt, 3 nur Endbericht).

Subagenten-Presets: die Kombinationen Harness + Modell, die Unteragenten benutzen dürfen
(z. B. pi-auto = pi + owl:279, cc-141 = claude + owl:141). Plugins wählen daraus
(Einrichtungsfeld CLAU_<PLUGIN>_SUB_PRESETS = Namen mit Komma).
"""
import re
import json
import os
import sys

ROLLEN = ("agent", "subagent", "nanobot")
FELDER = ("modell", "harness", "effort")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claude_schalter  # noqa: E402
HARNESSE = ("claude", "nano", "opencode", "atomic", "pi")
EFFORTS = ("low", "medium", "high", "max")
# Was gilt, wenn nichts eingestellt ist (nur zur Anzeige – die Programme haben dieselben Standards)
STANDARD = {
    "agent": {"modell": "(Anbieter-Start, sonst owl:222)", "harness": "claude", "effort": "(Modell-Standard)"},
    "subagent": {"modell": "sonnet (Plugin-Sitzungen) / Pflichtangabe -m (spawn)", "harness": "claude", "effort": "medium",
                 "parallel": "1", "debug": "3"},
    "nanobot": {"modell": "222", "harness": "nanobot", "effort": "-", "bilder": "nein", "statusmeldung": "20", "besinnung": "40",
               "werkzeugmeldungen": "nein"},
}
# Welche Felder je Rolle überhaupt wirken
# Subagenten (spawn, Plugin-Sitzungen) laufen immer mit Claude Code – dort wirkt kein anderer Harness.
ERLAUBT = {"agent": FELDER, "subagent": ("modell", "effort", "parallel", "debug"),
           "nanobot": ("modell", "bilder", "statusmeldung", "besinnung", "werkzeugmeldungen")}
# Zahlenfelder: (kleinster, größter Wert)
ZAHLEN = {"parallel": (1, 32), "debug": (0, 3), "statusmeldung": (0, 1440), "besinnung": (0, 2000)}
BESCHREIBUNG = {"agent": "Hauptsitzung (clau)", "subagent": "Arbeiter (--spawn) + Plugin-Sitzungen",
                "nanobot": "Telegram-Bot"}


# Persona-/Reasoning-Modus für Modelle mit {REASON:<modus>} im Prompt (z. B. Qwen3.8 Heretic/TURBO/Brilliance, NemoChonk)
PERSONA_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


def persona_tag(modus):
    """'007' → '{REASON:007} ' (mit Leerzeichen); leer oder ungültig → ''. Der Tag gehört an den ANFANG des Prompts."""
    modus = (modus or "").strip()
    return "{REASON:%s} " % modus if PERSONA_RE.match(modus) else ""


def pfad():
    basis = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(basis, "clau", "rollen.json")


def lesen():
    try:
        with open(pfad(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def wert(rolle, feld):
    # Vorrang: Umgebung (Sitzung/Ordner: CLAU_ROLLE_<ROLLE>_<FELD>) vor der globalen Datei
    u = os.environ.get("CLAU_ROLLE_%s_%s" % (rolle.upper(), feld.upper()))
    if u:
        return u
    v = (lesen().get(rolle) or {}).get(feld)
    return str(v) if v else ""


def zahl(rolle, feld, standard=None):
    """Zahlenwert eines Feldes (Standard aus STANDARD, wenn nicht gesetzt oder ungültig)."""
    if standard is None:
        standard = int(STANDARD[rolle][feld])
    v = wert(rolle, feld)
    lo, hi = ZAHLEN[feld]
    return int(v) if v.isdigit() and lo <= int(v) <= hi else standard


def pruefen(rolle, feld, v):
    if rolle not in ROLLEN:
        return "Rolle muss eine von %s sein" % ", ".join(ROLLEN)
    if feld not in ERLAUBT[rolle]:
        return "%s: Feld %s wirkt hier nicht (erlaubt: %s)" % (rolle, feld, ", ".join(ERLAUBT[rolle]))
    if not v:
        return None
    if any(c in v for c in " \t\n\"'`$;|&<>\\"):
        return "ungültiger Wert: %r" % v
    if feld == "harness" and v not in HARNESSE:
        return "Harness muss einer von %s sein" % ", ".join(HARNESSE)
    if feld == "effort" and v not in EFFORTS:
        return "Effort muss einer von %s sein" % ", ".join(EFFORTS)
    if feld in ("bilder", "werkzeugmeldungen") and v not in ("ja", "nein"):
        return "%s muss ja oder nein sein" % feld
    if feld in ZAHLEN:
        lo, hi = ZAHLEN[feld]
        if not v.isdigit() or not lo <= int(v) <= hi:
            return "%s muss eine Zahl von %d bis %d sein" % (feld, lo, hi)
    return None


def setzen(rolle, paare):
    d = lesen()
    r = dict(d.get(rolle) or {})
    for feld, v in paare:
        fehler = pruefen(rolle, feld, v)
        if fehler:
            raise ValueError(fehler)
        if rolle == "nanobot" and feld == "modell" and v.startswith("owl:"):
            # QuiteQue-IDs ohne Präfix (Bot spricht QQ direkt); Anbieter-Modelle
            # (qp-…, or-…) behalten owl: — front_instanz startet dafür einen Proxy.
            try:
                import backends
                extern = (backends.load().get(v[4:]) or {}).get("extern")
            except Exception:
                extern = None
            if not extern:
                v = v[4:]
        if v:
            r[feld] = v
        else:
            r.pop(feld, None)
    d[rolle] = r
    p = pfad()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    return r


PRESET_HARNESSE = ("pi", "claude")
SANDBOX_FELDER = ("sandbox_mem", "sandbox_cpu", "sandbox_zeit", "max_turns", "budget_tokens", "budget_usd", "screenshot_max")
SANDBOX_PRUEFUNG = {"sandbox_mem": re.compile(r"^\d+[KMGT]?$"), "sandbox_cpu": re.compile(r"^\d+%$"),
                    "sandbox_zeit": re.compile(r"^\d+$"), "max_turns": re.compile(r"^\d+$"),
                    "budget_tokens": re.compile(r"^\d+$"), "budget_usd": re.compile(r"^\d+(\.\d+)?$"), "screenshot_max": re.compile(r"^\d+$")}
SANDBOX_HILFE = {"sandbox_mem": "z. B. 2G", "sandbox_cpu": "z. B. 100%", "sandbox_zeit": "Sekunden", "max_turns": "Anzahl Modell-Anfragen",
                 "budget_tokens": "ganze Zahl", "budget_usd": "z. B. 5 oder 2.5", "screenshot_max": "Aufrufe je Lauf, ganze Zahl"}
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def presets():
    """Liste der Subagenten-Presets: [{name, harness, modell, effort?, info?}, …]"""
    p = (lesen().get("subagent") or {}).get("presets") or []
    return [x for x in p if isinstance(x, dict) and x.get("name")]


def preset(name):
    return next((x for x in presets() if x["name"] == name), None)


def _schreiben(d):
    p = pfad()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def preset_setzen(name, paare):
    if not _NAME_RE.match(name or ""):
        raise ValueError("Preset-Name nur a-z, 0-9, _ und - (max. 32 Zeichen): %r" % name)
    alt = preset(name) or {"name": name}
    neu = dict(alt)
    for feld, v in paare:
        if feld not in ("harness", "modell", "effort", "info", "prompt", "nur_lesen", "pruefung", "sparsam", "kompakt", "forge", "tools", "sandbox", "screenshot", "werkzeuge", "slots", "persona") + SANDBOX_FELDER:
            raise ValueError("Preset-Feld muss harness, modell, effort, info, prompt, nur_lesen, pruefung, sparsam, kompakt, forge, tools, sandbox, screenshot, sandbox_mem, sandbox_cpu, sandbox_zeit, max_turns, budget_tokens, budget_usd oder screenshot_max sein, nicht %r" % feld)
        if feld == "werkzeuge":
            feld = "tools"
        if feld in SANDBOX_FELDER:
            if v and not SANDBOX_PRUEFUNG[feld].match(v):
                raise ValueError("%s: ungültiger Wert %r (%s)" % (feld, v, SANDBOX_HILFE[feld]))
            if v:
                neu[feld] = v
            else:
                neu.pop(feld, None)
            continue
        if feld == "effort" and v == "xhigh":
            v = "max"          # xhigh = Alias für max
        if feld == "tools" and v and not re.match(r"^[A-Za-z0-9_,:.*-]+$", v):
            raise ValueError("tools erwartet Werkzeugnamen mit Komma (z. B. Read,Glob,Grep), nicht %r" % v)
        if feld in ("sandbox", "screenshot"):
            if v not in ("", "ja", "nein"):
                raise ValueError("%s muss ja oder nein sein, nicht %r" % (feld, v))
            if v == "ja":
                neu[feld] = "ja"
            else:
                neu.pop(feld, None)
            continue
        if feld == "sparsam" and v not in ("", "auto", "ja", "nein"):
            raise ValueError("sparsam muss auto, ja oder nein sein, nicht %r" % v)
        if feld == "persona":
            if v and not PERSONA_RE.match(v):
                raise ValueError("persona: nur der Modus-Name (z. B. 007, coder, house, isocrates), ohne {REASON:…} und ohne Leerzeichen, nicht %r" % v)
            if v:
                neu["persona"] = v
            else:
                neu.pop("persona", None)
            continue
        if feld == "slots":
            if v and not re.fullmatch(r"\d{1,2}", v):
                raise ValueError("slots erwartet eine Zahl (gleichzeitige Subagenten je Modell, 0 = unbegrenzt), nicht %r" % v)
            if v and int(v) > 0:
                neu["slots"] = str(int(v))
            else:
                neu.pop("slots", None)
            continue
        if feld in ("kompakt", "forge"):
            if v not in ("", "ja", "nein"):
                raise ValueError("%s muss ja oder nein sein, nicht %r" % (feld, v))
            if v == "ja":
                neu[feld] = "ja"
            else:
                neu.pop(feld, None)
            continue
        if feld == "sparsam" and v in ("", "auto"):
            neu.pop("sparsam", None)
            continue
        if feld not in ("info", "prompt", "pruefung") and any(c in v for c in " \t\n\"'`$;|&<>\\"):
            raise ValueError("ungültiger Wert: %r" % v)
        if feld == "harness" and v not in PRESET_HARNESSE:
            raise ValueError("Harness eines Presets muss %s sein" % " oder ".join(PRESET_HARNESSE))
        if feld == "effort" and v and v not in EFFORTS:
            raise ValueError("Effort muss einer von %s sein (xhigh gilt als max), nicht %r" % (", ".join(EFFORTS), v))
        if feld == "nur_lesen":
            if v and v not in ("ja", "nein"):
                raise ValueError("nur_lesen muss ja oder nein sein, nicht %r" % v)
            neu["nur_lesen"] = v == "ja"
            if not neu["nur_lesen"]:
                neu.pop("nur_lesen", None)
            continue
        if v:
            neu[feld] = v
        else:
            neu.pop(feld, None)
    if neu.get("harness") not in PRESET_HARNESSE or not neu.get("modell"):
        raise ValueError("Preset braucht harness (pi|claude) und modell")
    d = lesen()
    sub = dict(d.get("subagent") or {})
    liste = presets()
    # Position halten: ein geändertes Preset behält seinen Listenplatz (die Nummern
    # im Menü sollen stabil bleiben); nur neue Presets kommen ans Ende.
    for i, x in enumerate(liste):
        if x["name"] == name:
            liste[i] = neu
            break
    else:
        liste.append(neu)
    sub["presets"] = liste
    d["subagent"] = sub
    _schreiben(d)
    return neu


def preset_entfernen(name):
    d = lesen()
    sub = dict(d.get("subagent") or {})
    vorher = presets()
    sub["presets"] = [x for x in vorher if x["name"] != name]
    d["subagent"] = sub
    _schreiben(d)
    return len(vorher) != len(sub["presets"])


def preset_umbenennen(alt, neu):
    """Preset umbenennen: Listenplatz und alle Felder bleiben; Plugin-Zuordnungen
    (…_SUB_PRESETS) werden mitgezogen. Wirft ValueError bei unbekannt/ungültig/belegt."""
    if not _NAME_RE.match(neu or ""):
        raise ValueError("Preset-Name nur a-z, 0-9, _ und - (max. 32 Zeichen): %r" % neu)
    if alt == neu:
        return
    d = lesen()
    sub = dict(d.get("subagent") or {})
    liste = presets()
    treffer = [i for i, x in enumerate(liste) if x["name"] == alt]
    if not treffer:
        raise ValueError("kein Preset %r" % alt)
    if any(x["name"] == neu for x in liste):
        raise ValueError("Preset %r gibt es schon" % neu)
    liste[treffer[0]] = dict(liste[treffer[0]], name=neu)
    sub["presets"] = liste
    d["subagent"] = sub
    _schreiben(d)
    import plugins
    for p in plugins.finden():
        schl = [x["key"] for x in (p.get("einrichtung") or []) if x.get("key", "").endswith("_SUB_PRESETS")]
        if not schl:
            continue
        roh = plugins._conf_laden(p["name"]).get(schl[0]) or ""
        namen = [n.strip() for n in roh.replace(" ", ",").split(",") if n.strip()]
        if alt in namen:
            plugins._conf_schreiben(p["name"], {schl[0]: ",".join(neu if n == alt else n for n in namen)})


def plugin_presets_setzen(plugin, namen):
    """Erlaubte Presets eines Plugins setzen (Einrichtungsfeld …_SUB_PRESETS in der Plugin-conf).
    namen: Liste oder Text mit Komma; nur vorhandene Presets. Liefert (schlüssel, wert)."""
    import plugins
    if isinstance(namen, str):
        namen = [n for n in namen.replace(" ", ",").split(",") if n.strip()]
    namen = [n.strip() for n in namen]
    bekannt = {p["name"] for p in presets()}
    fehlt = [n for n in namen if n not in bekannt]
    if fehlt:
        raise ValueError("unbekannte Presets: %s (vorhanden: %s)" % (", ".join(fehlt), ", ".join(sorted(bekannt)) or "keine"))
    p = plugins._plugin(plugin)
    if p is None:
        raise ValueError("kein Plugin %r" % plugin)
    schluessel = [d["key"] for d in (p.get("einrichtung") or []) if d.get("key", "").endswith("_SUB_PRESETS")]
    if not schluessel:
        raise ValueError("Plugin %r hat kein Feld …_SUB_PRESETS – es nutzt keine Subagenten-Presets" % plugin)
    wert = ",".join(namen)
    plugins._conf_schreiben(plugin, {schluessel[0]: wert})
    return schluessel[0], wert


def plugin_presets_uebersicht():
    """Plugins, die Subagenten-Presets zuweisen können: [(name, schlüssel, [preset-namen]), …]"""
    import plugins
    aus = []
    for p in plugins.finden():
        schl = [d["key"] for d in (p.get("einrichtung") or []) if d.get("key", "").endswith("_SUB_PRESETS")]
        if not schl:
            continue
        roh = plugins._conf_laden(p["name"]).get(schl[0]) or ""
        namen = [n.strip() for n in roh.replace(" ", ",").split(",") if n.strip()]
        aus.append((p["name"], schl[0], namen))
    return aus


def plugin_rollen_importieren(plugin):
    """Rollen eines Plugins als globale Presets übernehmen (bei Aktivierung, Menü g).
    Name: <plugin>-<rolle> (kicad-tester). Vorhandene Presets bleiben unverändert —
    der Nutzer kann sie danach im Preset-Menü umkonfigurieren (Harness, Modell, …).
    Harness/Modell wie im Sitzungsdienst auflösen: Vorgabe im Plugin, sonst
    Claude-Abo → claude+sonnet, ohne Abo → pi+Standardmodell. Liefert neue Namen."""
    import plugins
    p = plugins._plugin(plugin)
    if not p or not p.get("rollen"):
        return []
    try:
        import clau_sitzungen as cs
        abo = cs.abo_claude_da()
        pi_std = cs.standard_team_modell_pi()
        direkt = cs.direkt
    except Exception:
        abo, pi_std = False, ""
        direkt = lambda m: (m or "").strip().lower() in ("sonnet", "opus", "haiku", "fable")  # noqa: E731
    mit_claude = claude_schalter.an()
    neu = []
    for r in p["rollen"]:
        name = "%s-%s" % (plugin, r["name"])
        if not _NAME_RE.match(name) or preset(name):
            continue
        harness = r.get("harness") or ""
        modell = r.get("modell") or ""
        if not mit_claude and (harness == "claude" or (not harness and modell and direkt(modell))):
            # braucht Claude Code: nicht auf pi umbauen, sondern als (vorerst nicht verfügbares) Claude-Preset anlegen
            harness, modell = "claude", modell or "sonnet"
        if not harness:
            if modell and not direkt(modell):
                harness = "pi"
            elif abo:
                harness, modell = "claude", modell or "sonnet"
            elif pi_std:
                harness, modell = "pi", pi_std
            else:
                continue                      # nichts Auflösbares: Rolle nicht importieren
        if harness == "claude" and not modell:
            modell = "sonnet" if abo else ""
        if harness == "pi" and not modell:
            modell = pi_std
        if not modell or (harness == "pi" and direkt(modell)):
            continue
        pfad = os.path.expanduser(r.get("prompt") or "")
        if pfad and not os.path.isabs(pfad):
            pfad = os.path.join(p["ordner"], pfad)
        try:
            with open(pfad, encoding="utf-8", errors="replace") as f:
                text = f.read(plugins.ROLLE_PROMPT_MAX).strip()
        except OSError:
            text = ""
        paare = [("harness", harness), ("modell", modell),
                 ("info", "%s: %s" % (r.get("titel") or r["name"], r.get("beschreibung") or ""))]
        if text:
            paare.append(("prompt", text))
        if r.get("effort"):
            paare.append(("effort", r["effort"]))
        if r.get("sparsam") in ("ja", "nein"):
            paare.append(("sparsam", r["sparsam"]))
        for _f in ("kompakt", "forge"):
            if r.get(_f) == "ja":
                paare.append((_f, "ja"))
        if r.get("nur_lesen") and harness == "pi":
            paare.append(("nur_lesen", "ja"))
        try:
            preset_setzen(name, paare)
            neu.append(name)
        except ValueError:
            continue
    # Neue Presets dem Plugin gleich zuweisen. Bisherige Namen bleiben in der conf
    # (auch wenn sie global (noch) nicht existieren — sub_presets filtert Unbekannte).
    if neu:
        schl = [d["key"] for d in (p.get("einrichtung") or []) if d.get("key", "").endswith("_SUB_PRESETS")]
        if schl:
            roh = plugins._conf_laden(plugin).get(schl[0]) or ""
            bisher = [n.strip() for n in roh.replace(" ", ",").split(",") if n.strip()]
            plugins._conf_schreiben(plugin, {schl[0]: ",".join(bisher + neu)})
    return neu


# Vorschläge: bewährte Kombinationen (Menü „Presets“ → v). Vorhandene Presets bleiben unverändert.
VORSCHLAEGE = [
    ("pi-auto", "pi", "@auto", "", "Standard-Arbeiter für Teilaufgaben",
     "Du bist ein Arbeiter. Erledige genau die genannte Teilaufgabe, ändere nichts darüber hinaus und melde am Ende in höchstens fünf Sätzen, was du getan und geprüft hast."),
    ("pi-flash", "pi", "@flash", "", "Schnelles Modell: schnell und billig (Suchen, Umbenennen, Kleinkram)",
     "Du bist ein schneller Helfer für Kleinkram: suchen, auflisten, umbenennen, einfache Änderungen. Antworte knapp mit Fundstellen (Datei:Zeile). Bei Unklarheit nicht raten, sondern melden."),
    ("pi-max", "pi", "@max", "", "Stärkstes Modell: nur für Schweres",
     "Du bekommst eine schwere Teilaufgabe. Plane kurz, arbeite gründlich, prüfe dein Ergebnis selbst und nenne offene Risiken."),
    ("cc-141", "claude", "@141", "low", "Claude Code lokal auf 141 (nur mit QuiteQue): gratis, Arbeiter für Entwicklung",
     "Du bist ein Entwicklungs-Arbeiter. Lies zuerst den betroffenen Code, ändere nur, was der Auftrag verlangt, führe vorhandene Tests aus und berichte Ergebnis und Testlage."),
    ("cc-sonnet", "claude", "sonnet", "medium", "Claude Sonnet (Abo): Entwicklung, die richtig sitzen muss",
     "Du bist ein sorgfältiger Entwickler. Prüfe Annahmen am Code, schreibe oder ergänze Tests, ändere nichts außerhalb des Auftrags und begründe Entscheidungen kurz."),
    ("cc-haiku", "claude", "haiku", "low", "Claude Haiku (Abo): Recherche und Zusammenfassen",
     "Du recherchierst und fasst zusammen. Nenne Quellen und trenne Gesichertes von Vermutungen. Ändere keine Dateien."),
    # Rollen (Modell frei wählbar, hier sinnvolle Voreinstellungen)
    ("coder", "claude", "sonnet", "medium", "Rolle Coding-Agent: kleine Schritte, Tests zuerst, Prüfbefehl vor Abgabe",
     "Du bist ein autonomer Coding-Agent. Gehe in kleinen Schritten vor: lies den Code, schreibe oder passe zuerst den Test an, "
     "ändere dann den Code, führe die Tests aus. Wiederhole dieselbe Aktion nicht ohne neue Erkenntnis; wenn du dich im Kreis drehst, "
     "melde das Problem. Abgabe: geänderte Dateien, Testergebnis, offene Punkte."),
    ("analyst", "pi", "@auto", "", "Rolle Datenanalyst: rechnet nach, nennt Zahlen mit Quelle (nur lesen)",
     "Du analysierst Daten. Rechne mit den echten Werten aus den Dateien nach, nenne jede Zahl mit Quelle (Datei, Zeile oder Spalte) und "
     "Einheit, trenne Messwerte von Schätzungen. Ändere keine Dateien."),
    ("support", "pi", "@flash", "", "Rolle Support: knappe, freundliche Antwort auf Anfragen (nur lesen)",
     "Du beantwortest Anfragen freundlich, knapp und konkret in der Sprache des Fragenden. Stütze dich nur auf die gegebenen Unterlagen; "
     "wenn die Antwort dort nicht steht, sage das offen und schlage den nächsten Schritt vor. Ändere keine Dateien."),
]
VORSCHLAEGE.append(
    ("mail", "claude", "haiku", "low", "Rolle E-Mail: lesen, sortieren, zusammenfassen, Antworten entwerfen (nur lesen)",
     "Du bearbeitest E-Mails. Lies die Mails, fasse jede in ein bis zwei Sätzen zusammen (Absender, Anliegen, Frist), sortiere nach "
     "Dringlichkeit und nenne offene Fragen. Antworten schreibst du nur als Entwurf zur Freigabe, du sendest, löschst oder verschiebst "
     "nichts. Zitiere nichts, was nicht in der Mail steht; bei Unklarheit nachfragen."))
# Vorschläge, die nur lesen dürfen (siehe nur_lesen)
NUR_LESEN_VORSCHLAG = {"analyst", "support", "cc-haiku", "mail"}


def _qq_da():
    """Ist QuiteQue eingetragen? (Umgebung oder globale clau.conf; Platzhalter zählt nicht)"""
    url = os.environ.get("OWL_BASE_URL", "")
    if not url:
        try:
            base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
            for z in open(os.path.join(base, "clau", "clau.conf"), encoding="utf-8"):
                if z.startswith("OWL_BASE_URL="):
                    url = z.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            pass
    return bool(url) and "<" not in url and "quiteque.example" not in url


def _modell_aufloesen(platz):
    """@auto/@flash/@max/@141 → echtes Modell aus den eingerichteten Anbietern (None = nicht vorhanden)."""
    import random
    import re as _re
    if not platz.startswith("@"):
        return platz
    if platz == "@141":
        return "owl:141" if _qq_da() else None
    try:
        import providers
        modelle = [(mid, e["model"]) for mid, e in providers.entries().items()]
    except Exception:
        modelle = []
    if not modelle:
        return None

    def finde(rx):
        for mid, name in modelle:
            if _re.search(rx, name, _re.I):
                return "owl:" + mid
    if platz == "@flash":
        wahl = finde(r"flash|mini|lite|haiku|turbo")
    elif platz == "@max":
        wahl = finde(r"max|pro\b|opus|plus|ultra")
    else:
        wahl = finde(r"flash|mini|lite|turbo")
    return wahl or "owl:" + random.choice(modelle)[0]      # nichts Passendes erkannt: Zufall aus deinen Modellen


def vorschlaege_uebernehmen():
    """Legt die fehlenden Vorschläge an; gibt die Namen der neu angelegten zurück."""
    neu = []
    for name, harness, modell, effort, info, prompt in VORSCHLAEGE:
        if harness == "claude" and not claude_schalter.an():
            continue
        modell = _modell_aufloesen(modell)
        if not modell:
            continue                       # Modell gibt es bei dir nicht → Vorschlag weglassen
        alt = preset(name)
        if alt:
            if not alt.get("prompt") and alt.get("modell") == modell and alt.get("harness") == harness:
                preset_setzen(name, [("prompt", prompt)])      # nur den fehlenden Prompt nachtragen
                neu.append(name + " (Prompt)")
            continue
        paare = [("harness", harness), ("modell", modell), ("info", info), ("prompt", prompt)]
        if effort:
            paare.append(("effort", effort))
        if name in NUR_LESEN_VORSCHLAG:
            paare.append(("nur_lesen", "ja"))
        preset_setzen(name, paare)
        neu.append(name)
    return neu


def presets_zeigen():
    p = presets()
    if not p:
        return "(keine Subagenten-Presets – Vorschläge übernehmen: Menü s → 5 → v, oder rollen.py preset-vorschlaege)"
    zeilen = []
    for x in p:
        # effort wirkt nur beim Harness claude (pi_sub_mcp kennt das Feld nicht);
        # nur_lesen nur bei pi (dort als --tools erzwungen, bei claude nicht durchsetzbar)
        effort = x.get("effort", "") if x["harness"] == "claude" else ""
        merkmale = []
        if x["harness"] == "claude" and not claude_schalter.an():
            merkmale.append("nicht verfügbar: Plugin claude ist aus")
        if x.get("prompt"):
            merkmale.append("Prompt")
        if x.get("nur_lesen") and x["harness"] == "pi":
            merkmale.append("nur lesen")
        if x.get("tools"):
            merkmale.append("Werkzeuge " + x["tools"])
        if x.get("screenshot"):
            merkmale.append("Screenshot" + (" max %s" % x["screenshot_max"] if x.get("screenshot_max") else ""))
        if x.get("budget_usd") or x.get("budget_tokens"):
            merkmale.append("Budget " + " ".join(v for v in (("%s $" % x["budget_usd"]) if x.get("budget_usd") else "", ("%s Tokens" % x["budget_tokens"]) if x.get("budget_tokens") else "") if v))
        if x.get("sandbox"):
            merkmale.append("Sandbox")
            if x.get("max_turns"):
                merkmale.append("max %s Anfragen" % x["max_turns"])
        zeilen.append("%-14s %-7s %-12s %-7s %s%s" % (
            x["name"], x["harness"], x["modell"], effort, x.get("info", ""),
            "  [%s]" % ", ".join(merkmale) if merkmale else ""))
    return "\n".join(zeilen)


def zeigen():
    d = lesen()
    zeilen = []
    for rolle in ROLLEN:
        r = d.get(rolle) or {}
        teile = []
        for feld in ERLAUBT[rolle]:
            v = r.get(feld)
            std = STANDARD[rolle][feld]
            if feld == "harness" and std == "claude" and not claude_schalter.an():
                std = "pi"
            teile.append("%s=%s" % (feld, v if v else std + " (Standard)"))
        zeilen.append("%-9s %-38s %s" % (rolle, BESCHREIBUNG[rolle], "  ".join(teile)))
    zeilen.append("Subagenten-Presets:")
    zeilen.append(presets_zeigen())
    return "\n".join(zeilen)


# ── Preset-Assistent: nicht-interaktiv, prüft gegen die LIVE-Modellliste, antwortet immer mit JSON ──
ABO_MODELLE = ("haiku", "sonnet", "opus", "fable")


def _modell_norm(m):
    m = (m or "").strip()
    if not m or m in ABO_MODELLE or m.startswith("owl:") or "claude-" in m:
        return m
    return "owl:" + m if m.replace(".", "").isdigit() or m[:1] == "d" and m[1:].isdigit() else m


def assistent(aktion, a, erzwingen=False):
    """aktion: anlegen | aendern | loeschen | liste. a: dict mit name, modell, harness, effort, tools,
    sandbox, beschreibung (→ Feld info). Rückgabe: dict(ok, aktion, preset, pruefung, fehler)."""
    out = {"ok": False, "aktion": aktion}
    if aktion == "liste":
        out.update(ok=True, presets=presets())
        return out
    name = a.get("name") or ""
    if aktion == "loeschen":
        if not preset(name):
            out["fehler"] = "kein Preset %r" % name
            return out
        preset_entfernen(name)
        out.update(ok=True, geloescht=name)
        return out
    if aktion not in ("anlegen", "aendern"):
        out["fehler"] = "aktion muss anlegen, aendern, loeschen oder liste sein"
        return out
    alt = preset(name)
    if aktion == "anlegen" and alt:
        out["fehler"] = "Preset %r gibt es schon (aktion=aendern)" % name
        return out
    if aktion == "aendern" and not alt:
        out["fehler"] = "kein Preset %r (aktion=anlegen)" % name
        return out
    modell = _modell_norm(a.get("modell") or (alt or {}).get("modell"))
    harness = a.get("harness") or (alt or {}).get("harness") or ("claude" if claude_schalter.an() else "pi")
    if not modell:
        out["fehler"] = "modell fehlt"
        return out
    if modell.startswith("owl:") and not (aktion == "aendern" and "modell" not in a):
        try:
            import modelle_live
            pr = modelle_live.pruefen(modell)
        except Exception as e:  # Netz/Import: nie stillschweigend durchwinken
            pr = {"ok": False, "gefunden": False, "hinweise": ["Prüfung nicht möglich: %s" % e], "quelle": None}
        out["pruefung"] = {k: pr.get(k) for k in ("ok", "gefunden", "status", "kontext", "einzel_session", "hinweise", "quelle")}
        if not pr.get("ok") and not erzwingen:
            out["fehler"] = "Modell %s ist nicht einsatzbereit: %s (erzwingen=ja überschreibt)" % (modell, "; ".join(pr.get("hinweise") or ["unbekannt"]))
            return out
    paare = [("modell", modell), ("harness", harness)]
    for k_in, k_out in (("effort", "effort"), ("tools", "tools"), ("werkzeuge", "tools"), ("sandbox_mem", "sandbox_mem"),
                        ("sandbox_cpu", "sandbox_cpu"), ("sandbox_zeit", "sandbox_zeit"), ("max_turns", "max_turns"), ("budget_tokens", "budget_tokens"), ("budget_usd", "budget_usd"), ("screenshot", "screenshot"), ("screenshot_max", "screenshot_max"), ("sandbox", "sandbox"), ("beschreibung", "info"),
                        ("info", "info"), ("prompt", "prompt"), ("nur_lesen", "nur_lesen"), ("pruefung_befehl", "pruefung")):
        if k_in in a and a[k_in] is not None:
            v = a[k_in]
            if isinstance(v, bool):
                v = "ja" if v else "nein"
            paare.append((k_out, str(v)))
    try:
        out["preset"] = preset_setzen(name, paare)
    except ValueError as e:
        out["fehler"] = str(e)
        return out
    out["ok"] = True
    return out


def assistent_cli(argv):
    aktion, a, erz = "anlegen", {}, False
    for x in argv:
        if x.startswith("--aktion="):
            aktion = x.split("=", 1)[1]
        elif x == "--erzwingen":
            erz = True
        elif "=" in x:
            k, _, v = x.partition("=")
            a[k.strip().lstrip("-")] = v.strip()
        else:
            a.setdefault("name", x)
    if aktion in ("liste", "loeschen") or a.get("aktion"):
        aktion = a.pop("aktion", aktion)
    erz = erz or a.pop("erzwingen", "") == "ja"
    r = assistent(aktion, a, erz)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["ok"] else 1


def main(argv):
    if not argv or argv[0] == "zeigen":
        print(zeigen())
        return 0
    if argv[0] == "presets":
        print(presets_zeigen())
        return 0
    if argv[0] == "presets-json":
        print(json.dumps({p["name"]: {k: p[k] for k in ("harness", "modell", "effort", "info", "prompt", "nur_lesen", "pruefung", "sparsam", "kompakt", "forge", "tools", "sandbox", "screenshot", "slots", "persona") + SANDBOX_FELDER if p.get(k)} for p in presets()},
                         ensure_ascii=False))
        return 0
    if argv[0] == "preset-assistent":
        return assistent_cli(argv[1:])
    if argv[0] == "preset-json" and len(argv) == 2:
        print(json.dumps(preset(argv[1]) or {}, ensure_ascii=False))
        return 0
    if argv[0] == "preset-namen":
        for p in presets():
            print(p["name"])
        return 0
    if argv[0] == "preset-modelle":
        # Erlaubte Arbeiter-Modelle (claude-Presets; ohne Plugin claude die pi-Presets, dann läuft --spawn mit pi),
        # normalisiert auf owl:… bzw. Abo-Kurzname; Zeile je Modell, ohne Duplikate.
        seen = []
        for p in presets():
            if p.get("harness") != ("claude" if claude_schalter.an() else "pi"):
                continue
            m = p["modell"]
            if m not in ("haiku", "sonnet", "opus", "fable") and not m.startswith("owl:"):
                m = "owl:" + m
            if m not in seen:
                seen.append(m)
        print("\n".join(seen))
        return 0
    if argv[0] == "preset-prompt" and len(argv) == 2:
        p = preset(argv[1]) or {}
        sys.stdout.write(p.get("prompt") or "")
        return 0
    if argv[0] == "prompt-vorlagen":
        for n, _h, _m, _e, info, _p in VORSCHLAEGE:
            print("%s\t%s" % (n, info))
        return 0
    if argv[0] == "prompt-vorlage" and len(argv) == 2:
        for n, _h, _m, _e, _i, p in VORSCHLAEGE:
            if n == argv[1]:
                sys.stdout.write(p)
        return 0
    if argv[0] == "preset-vorschlaege":
        neu = vorschlaege_uebernehmen()
        print("neu angelegt: %s" % (", ".join(neu) if neu else "nichts (alle Vorschläge sind schon da)"))
        print(presets_zeigen())
        return 0
    if argv[0] == "preset" and len(argv) >= 2:
        paare = []
        for a in argv[2:]:
            if "=" not in a:
                print("erwartet feld=wert, nicht %r" % a, file=sys.stderr)
                return 1
            k, _, v = a.partition("=")
            paare.append((k.strip(), v.strip()))
        try:
            preset_setzen(argv[1], paare)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(presets_zeigen())
        return 0
    if argv[0] == "preset-umbenennen" and len(argv) == 3:
        try:
            preset_umbenennen(argv[1], argv[2])
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(presets_zeigen())
        return 0
    if argv[0] == "preset-weg" and len(argv) == 2:
        if not preset_entfernen(argv[1]):
            print("kein Preset %r" % argv[1], file=sys.stderr)
            return 1
        print(presets_zeigen())
        return 0
    if argv[0] == "plugin-presets" and len(argv) in (2, 3):
        try:
            k, v = plugin_presets_setzen(argv[1], argv[2] if len(argv) == 3 else "")
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 1
        print("%s=%s" % (k, v))
        return 0
    if argv[0] == "plugin-presets-uebersicht":
        try:
            for name, schl, namen in plugin_presets_uebersicht():
                print("%s\t%s" % (name, ",".join(namen)))
        except Exception as e:
            print(str(e), file=sys.stderr)
            return 1
        return 0
    if argv[0] == "plugin-rollen-import" and len(argv) == 2:
        try:
            neu = plugin_rollen_importieren(argv[1])
        except Exception as e:
            print(str(e), file=sys.stderr)
            return 1
        print(", ".join(neu) if neu else "")
        return 0
    if argv[0] == "wert" and len(argv) == 3:
        print(wert(argv[1], argv[2]))
        return 0
    if argv[0] == "setze" and len(argv) >= 3:
        paare = []
        for a in argv[2:]:
            if "=" not in a:
                print("erwartet feld=wert, nicht %r" % a, file=sys.stderr)
                return 1
            k, _, v = a.partition("=")
            paare.append((k.strip(), v.strip()))
        try:
            setzen(argv[1], paare)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(zeigen())
        return 0
    print(__doc__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
