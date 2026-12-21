#!/usr/bin/env python3
"""Auswertung einer clau-Subagenten-Sitzung (clau --spawn) aus ihrem Claude-Code-Protokoll.

  spawn_auswertung.py <id8|Name> [--json] [--wait [SEKUNDEN]] [--modell M] [--pfad DATEI.jsonl] [--bilder ORDNER]

--bilder ORDNER legt alle Bilder aus dem Protokoll (Screenshots, gelesene Bilder) dort als Dateien ab (001.png, 002.png, …).

Liefert: Status (läuft/fertig/abgebrochen), Tokens (input, Cache gelesen/geschrieben, Reasoning, Ausgabe),
Toolaufrufe je Werkzeug, Fehler, Dauer, Harness + Version, verfügbare Werkzeuge, Skills, geschätzte Kosten
(owl-Modelle: QuiteQue-Preis aus der Modellliste; Claude-Modelle: cost-state des Protokolls) und Ergebnisdateien.

Hinweis: Zeilen vom Typ assistant stehen im Protokoll mehrfach (Streaming) – es zählt je message.id nur die
letzte (mit der endgültigen Verbrauchsangabe). --wait wartet, bis die Sitzung nicht mehr läuft
(Ausgang 0 fertig, 1 abgebrochen, 3 Zeitlimit) – der Master muss nicht pollen.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau")
TMUXDIR = os.path.join(CACHE, "tmux")
SANDBOXDIR = os.path.join(CACHE, "sandbox")
SCHREIB_WERKZEUGE = ("Write", "Edit", "MultiEdit", "NotebookEdit")


class NichtGefunden(Exception):
    pass


BILD_ENDUNG = re.compile(r"\.(png|jpe?g|gif|webp|bmp|tiff?|heic)$", re.I)


def _bilder_zaehlen(inhalt):
    """Bildblöcke (type image) in Nachrichten und in Werkzeugergebnissen, auch verschachtelt."""
    n = 0
    for b in inhalt or []:
        if isinstance(b, dict):
            if b.get("type") == "image":
                n += 1
            elif isinstance(b.get("content"), list):
                n += _bilder_zaehlen(b["content"])
    return n


def bilder_ablegen(pfad, ziel):
    """Alle Bildblöcke des Protokolls als Dateien in ziel; Rückgabe: Liste der Dateinamen (Reihenfolge wie im Protokoll)."""
    import base64
    os.makedirs(ziel, exist_ok=True)
    gesehen, namen = set(), []

    def suche(inhalt):
        for b in inhalt or []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "image":
                q = b.get("source") if isinstance(b.get("source"), dict) else b
                daten, typ = q.get("data"), q.get("media_type") or q.get("mimeType") or "image/png"
                if isinstance(daten, str) and daten:
                    yield daten, typ
            elif isinstance(b.get("content"), list):
                yield from suche(b["content"])
    for z in open(pfad, encoding="utf-8", errors="replace"):
        try:
            o = json.loads(z)
        except ValueError:
            continue
        m = o.get("message")
        if o.get("type") != "user" or not isinstance(m, dict) or not isinstance(m.get("content"), list):
            continue
        for daten, typ in suche(m["content"]):
            h = hash(daten)
            if h in gesehen:
                continue
            gesehen.add(h)
            ende = {"image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}.get(typ, "png")
            name = "%03d.%s" % (len(namen) + 1, ende)
            try:
                with open(os.path.join(ziel, name), "wb") as f:
                    f.write(base64.b64decode(daten))
            except ValueError:
                continue
            namen.append(name)
    return namen


def _tmux_laeuft(tn):
    try:
        return subprocess.run(["tmux", "has-session", "-t", "=" + tn], capture_output=True, timeout=5,
                              env={k: v for k, v in os.environ.items() if k != "TMUX"}).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _tmux_name(wer):
    """clau-<id8> für id8, clau-<id8> oder Anzeigename (Datei <tmux>.name)."""
    w = wer.strip()
    if re.fullmatch(r"clau-[0-9a-f]{8}", w):
        return w
    if re.fullmatch(r"[0-9a-f]{8}", w):
        return "clau-" + w
    treffer = []
    for f in glob.glob(os.path.join(TMUXDIR, "clau-*.name")):
        try:
            if open(f, encoding="utf-8").read().strip() == w:
                treffer.append((os.path.getmtime(f), os.path.basename(f)[:-5]))
        except OSError:
            continue
    if not treffer:
        raise NichtGefunden("keine Sitzung %r (id8 oder Name)" % wer)
    return sorted(treffer)[-1][1]            # bei gleichem Namen: die neueste


def _skript_wert(tn, name):
    try:
        for z in open(os.path.join(TMUXDIR, tn + ".sh"), encoding="utf-8", errors="replace"):
            m = re.match(r"export %s=(.*)$" % re.escape(name), z.strip())
            if m:
                import shlex
                teile = shlex.split(m.group(1))
                return teile[0] if teile else ""
    except OSError:
        pass
    return ""


def protokoll_finden(tn):
    """Pfad der .jsonl dieser Sitzung (auch in einem Sandbox-HOME) oder None."""
    id8 = tn[5:]
    wurzeln = [os.path.expanduser("~/.claude/projects")]
    try:
        info = json.load(open(os.path.join(SANDBOXDIR, id8 + ".json"), encoding="utf-8"))
        if info.get("home"):
            wurzeln.insert(0, os.path.join(info["home"], ".claude", "projects"))
    except (OSError, ValueError):
        pass
    for w in wurzeln:
        treffer = glob.glob(os.path.join(w, "*", id8 + "*.jsonl"))
        if treffer:
            return max(treffer, key=os.path.getmtime)
    return None


def served_lesen(tn):
    """Zeilen aus <usage>/<sid>.served.jsonl (vom Proxy je Antwort geschrieben); auch im Sandbox-HOME."""
    id8 = tn[5:]
    wurzeln = [os.path.expanduser("~/.local/share/clau/usage")]
    try:
        info = json.load(open(os.path.join(SANDBOXDIR, id8 + ".json"), encoding="utf-8"))
        if info.get("home"):
            wurzeln.insert(0, os.path.join(info["home"], ".local", "share", "clau", "usage"))
    except (OSError, ValueError):
        pass
    zeilen = []
    for w in wurzeln:
        for f in glob.glob(os.path.join(w, id8 + "*.served.jsonl")):
            for z in open(f, encoding="utf-8", errors="replace"):
                try:
                    zeilen.append(json.loads(z))
                except ValueError:
                    continue
    return zeilen


def budget_lesen(tn):
    """Budget-Stand der Sitzung (Datei des Proxys <sid>.budget.json), auch im Sandbox-HOME; None ohne Budget."""
    id8 = tn[5:]
    wurzeln = [os.path.expanduser("~/.local/share/clau/usage")]
    try:
        info = json.load(open(os.path.join(SANDBOXDIR, id8 + ".json"), encoding="utf-8"))
        if info.get("home"):
            wurzeln.insert(0, os.path.join(info["home"], ".local", "share", "clau", "usage"))
    except (OSError, ValueError):
        pass
    for w in wurzeln:
        for f in glob.glob(os.path.join(w, id8 + "*.budget.json")):
            try:
                return json.load(open(f, encoding="utf-8"))
            except (OSError, ValueError):
                continue
    return None


def strom_lesen(tn):
    """QuiteQue-Stromkosten der Sitzung (Neben-Datei <sid>.cost.jsonl des Proxys), auch im Sandbox-HOME.

    QuiteQue liefert pro Antwort cost.power_usd; Claude Code schreibt sie nicht ins Protokoll. Der Proxy notiert sie
    in eine Neben-Datei. Rückgabe: {strom_usd, strom_preis_usd_per_kwh, strom_geschaetzt, anfragen} oder None, wenn
    QuiteQue keine Stromkosten gemeldet hat."""
    id8 = tn[5:]
    wurzeln = [os.path.expanduser("~/.local/share/clau/usage")]
    try:
        info = json.load(open(os.path.join(SANDBOXDIR, id8 + ".json"), encoding="utf-8"))
        if info.get("home"):
            wurzeln.insert(0, os.path.join(info["home"], ".local", "share", "clau", "usage"))
    except (OSError, ValueError):
        pass
    for w in wurzeln:
        for f in glob.glob(os.path.join(w, id8 + "*.cost.jsonl")):
            summe, preis, geschaetzt, n = 0.0, None, False, 0
            try:
                for z in open(f, encoding="utf-8"):
                    try:
                        o = json.loads(z)
                    except ValueError:
                        continue
                    if o.get("power_usd") is None:
                        continue
                    summe += float(o["power_usd"])
                    n += 1
                    if o.get("power_price_usd_per_kwh") is not None:
                        preis = o["power_price_usd_per_kwh"]
                    geschaetzt = geschaetzt or bool(o.get("is_estimate"))
            except OSError:
                continue
            if n:
                return {"strom_usd": round(summe, 6), "strom_preis_usd_per_kwh": preis,
                        "strom_geschaetzt": geschaetzt, "anfragen": n}
    return None


def timings_lesen(tn):
    """QuiteQue-Zeitanteile der Sitzung (Neben-Datei <sid>.timings.jsonl des Proxys), auch im Sandbox-HOME.

    QuiteQue liefert usage.timings im letzten Stream-Chunk (bei include_usage). Der Proxy notiert sie pro Anfrage.
    Rückgabe: {anfragen_mit, anfragen_ohne, queue_ms_gesamt, prefill_ms_gesamt, decode_ms_gesamt, anteil_warten_prozent,
    anteil_prefill_prozent, anteil_streaming_prozent, decode_tokens_per_s_durchschnitt, decode_tokens_per_s_maximum,
    prompt_tokens_per_s_durchschnitt, prompt_tokens_per_s_maximum, hinweis} oder None, wenn keine Timings-Datei.
    Die Anteile werden über die Summe aller Anfragen gebildet, nicht als Durchschnitt der Einzelwerte."""
    id8 = tn[5:]
    wurzeln = [os.path.expanduser("~/.local/share/clau/usage")]
    try:
        info = json.load(open(os.path.join(SANDBOXDIR, id8 + ".json"), encoding="utf-8"))
        if info.get("home"):
            wurzeln.insert(0, os.path.join(info["home"], ".local", "share", "clau", "usage"))
    except (OSError, ValueError):
        pass
    for w in wurzeln:
        for f in glob.glob(os.path.join(w, id8 + "*.timings.jsonl")):
            q_summe, p_summe, d_summe = 0.0, 0.0, 0.0
            decode_werte, prompt_werte = [], []
            mit, ohne = 0, 0
            try:
                for z in open(f, encoding="utf-8"):
                    try:
                        o = json.loads(z)
                    except ValueError:
                        continue
                    q, p, d = o.get("queue_ms"), o.get("prefill_ms"), o.get("decode_ms")
                    if q is None and p is None and d is None:
                        ohne += 1
                        continue
                    mit += 1
                    if q is not None:
                        q_summe += float(q)
                    if p is not None:
                        p_summe += float(p)
                    if d is not None:
                        d_summe += float(d)
                    if o.get("decode_tokens_per_s") is not None:
                        decode_werte.append(float(o["decode_tokens_per_s"]))
                    if o.get("prompt_tokens_per_s") is not None:
                        prompt_werte.append(float(o["prompt_tokens_per_s"]))
            except OSError:
                continue
            gesamt = q_summe + p_summe + d_summe
            r = {"anfragen_mit": mit, "anfragen_ohne": ohne,
                 "queue_ms_gesamt": round(q_summe, 1), "prefill_ms_gesamt": round(p_summe, 1),
                 "decode_ms_gesamt": round(d_summe, 1)}
            if gesamt > 0:
                r["anteil_warten_prozent"] = round(100 * q_summe / gesamt, 1)
                r["anteil_prefill_prozent"] = round(100 * p_summe / gesamt, 1)
                r["anteil_streaming_prozent"] = round(100 * d_summe / gesamt, 1)
            if decode_werte:
                r["decode_tokens_per_s_durchschnitt"] = round(sum(decode_werte) / len(decode_werte), 1)
                r["decode_tokens_per_s_maximum"] = round(max(decode_werte), 1)
            if prompt_werte:
                r["prompt_tokens_per_s_durchschnitt"] = round(sum(prompt_werte) / len(prompt_werte), 1)
                r["prompt_tokens_per_s_maximum"] = round(max(prompt_werte), 1)
            r["hinweis"] = "prefill_ms enthält Wartezeit und Umladen bei owl und ist deshalb eine Obergrenze für die reine Prompt-Verarbeitung"
            return r
    return None


def bedient_auswerten(zeilen, modell):
    """Angefordertes und tatsächlich antwortendes Modell, Triage, Engine. Fehlende Header → null, nie geraten."""
    bedient, engines, triage = {}, {}, []
    for z in zeilen:
        if z.get("bedient"):
            bedient[z["bedient"]] = bedient.get(z["bedient"], 0) + 1
        if z.get("engine"):
            engines[z["engine"]] = engines.get(z["engine"], 0) + 1
        if z.get("triage") is not None:
            triage.append(str(z["triage"]).strip().lower())
    aus = {"modell_angefordert": modell or None, "modell_bedient": bedient or None, "engine": None, "triage": None}
    if engines:
        aus["engine"] = sorted(engines, key=lambda k: -engines[k])[0]
    if triage:
        aus["triage"] = "ja" if any(t in ("1", "true", "yes", "ja", "hit", "on") for t in triage) else "nein"
    if bedient and modell:
        kenn = modell[4:] if modell.startswith("owl:") else modell
        aus["abweichung"] = any(b not in (modell, kenn) and not b.endswith(kenn) for b in bedient)
    if not zeilen:
        aus["hinweis_bedient"] = "keine Antwortköpfe aufgezeichnet (Proxy lief ohne Protokoll)"
    elif not bedient and not triage:
        aus["hinweis_bedient"] = "QuiteQue meldet X-Served-Model/X-Triage noch nicht – Felder bleiben leer"
    return aus


def _zeit(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def preis_fuer(modell, live=True):
    """(ein $/Mio, aus $/Mio, gratis) aus der QuiteQue-Modellliste oder None (kein owl-Modell/unbekannt)."""
    if not (modell or "").startswith("owl:"):
        return None
    try:
        import modelle_live
        roh, _q, _a = modelle_live.holen(zeit=4, live=live)
    except Exception:
        return None
    for m in roh:
        if str(m.get("numerical_id")) == modell[4:] or str(m.get("id")) == modell[4:]:
            pr = m.get("pricing") or {}
            return (pr.get("input_per_mtok") or 0.0, pr.get("output_per_mtok") or 0.0, bool(pr.get("is_free")))
    return None


def auswerten(pfad, modell="", laeuft=False, live_preis=True):
    usage, uses, errs, ts = {}, {}, set(), []
    version, cost_state, skills = "", None, []
    verfuegbar, dateien, letzter_stop = [], [], None
    bildbloecke, bild_reads, denk_geschaetzt, screenshots = 0, 0, None, 0
    for z in open(pfad, encoding="utf-8", errors="replace"):
        try:
            o = json.loads(z)
        except ValueError:
            continue
        if o.get("timestamp"):
            ts.append(o["timestamp"])
        version = o.get("version") or version
        t, m = o.get("type"), o.get("message")
        if t == "assistant" and isinstance(m, dict):
            if m.get("usage"):
                usage[m.get("id") or o.get("uuid")] = m["usage"]       # je message.id die letzte Zeile
                g = (m["usage"].get("output_tokens_details") or {}).get("thinking_tokens_estimated")
                if g is not None:
                    denk_geschaetzt = (denk_geschaetzt or False) or bool(g)
            if m.get("stop_reason"):
                letzter_stop = m["stop_reason"]
            for b in m.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    uses[b.get("id") or "%d" % len(uses)] = b.get("name", "?")
                    if b.get("name") == "mcp__screenshot__screenshot":
                        screenshots += 1
                    ein = b.get("input") or {}
                    if b.get("name") == "Read" and isinstance(ein, dict) and BILD_ENDUNG.search(str(ein.get("file_path") or "")):
                        bild_reads += 1
                    if b.get("name") in SCHREIB_WERKZEUGE and isinstance(ein, dict):
                        d = ein.get("file_path") or ein.get("notebook_path")
                        if d and d not in dateien:
                            dateien.append(d)
        elif t == "user" and isinstance(m, dict) and isinstance(m.get("content"), list):
            bildbloecke += _bilder_zaehlen(m["content"])
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                    errs.add(b.get("tool_use_id"))
        elif t == "cost-state":
            cost_state = o.get("totalCostUSD")
        elif t == "tools-used":
            verfuegbar += [x for x in o.get("tools") or [] if x not in verfuegbar]
        elif t == "attachment":
            at = o.get("attachment") or {}
            ty = at.get("type")
            if ty == "skill_listing":
                skills = re.findall(r"^- ([\w:.-]+):", at.get("content", ""), re.M)
            elif ty == "deferred_tools_delta":
                verfuegbar += [x for x in at.get("addedNames") or [] if x not in verfuegbar]
            elif ty == "deferred_tools_record":
                verfuegbar += [e.get("name") for e in at.get("entries") or []
                               if isinstance(e, dict) and e.get("name") and e.get("name") not in verfuegbar]

    def s(k):
        return sum(u.get(k) or 0 for u in usage.values())
    je_tool = {}
    for n in uses.values():
        je_tool[n] = je_tool.get(n, 0) + 1
    for n in je_tool:
        if n not in verfuegbar:
            verfuegbar.append(n)
    zeiten = [z for z in (_zeit(x) for x in ts) if z]
    dauer = int((zeiten[-1] - zeiten[0]).total_seconds()) if len(zeiten) > 1 else 0
    denk = sum((u.get("output_tokens_details") or {}).get("thinking_tokens") or 0 for u in usage.values())
    r = {
        "status": "läuft" if laeuft else ("fertig" if letzter_stop in ("end_turn", "stop_sequence") else "abgebrochen"),
        "letzter_stop": letzter_stop,
        "tokens": {"input": s("input_tokens"), "cache_gelesen": s("cache_read_input_tokens"),
                   "cache_geschrieben": s("cache_creation_input_tokens"), "reasoning": denk,
                   "output": s("output_tokens")},
        "anfragen": len(usage),
        "toolaufrufe": len(uses), "toolaufrufe_je_tool": dict(sorted(je_tool.items(), key=lambda x: -x[1])),
        "fehler": len(errs), "dauer_s": dauer,
        "harness": "claude-code", "harness_version": version or None,
        "tools_verfuegbar": sorted(verfuegbar), "skills": skills,
        "ergebnisdateien": dateien,
        "bilder": {"bildbloecke": bildbloecke, "bild_reads": bild_reads, "screenshots": screenshots},
        "modell": modell or None,
    }
    if denk_geschaetzt is not None:
        r["reasoning_geschaetzt"] = denk_geschaetzt
    if r["tokens"]["reasoning"] == 0 and modell.startswith("owl:"):
        r["hinweis_reasoning"] = "0 = von der Middleware nicht gemeldet (output_tokens_details.thinking_tokens), nicht unbedingt „kein Denken“"
    preis = preis_fuer(modell, live_preis)
    if preis:
        pin, pout, gratis = preis
        eingang = r["tokens"]["input"] + r["tokens"]["cache_gelesen"] + r["tokens"]["cache_geschrieben"]
        r["kosten_usd"] = 0.0 if gratis else round(eingang / 1e6 * pin + r["tokens"]["output"] / 1e6 * pout, 4)
        r["kosten_quelle"] = "gratis (QuiteQue)" if gratis else "QuiteQue-Preis %s/%s $ je Mio Tokens" % (pin, pout)
    elif cost_state is not None:
        r["kosten_usd"] = round(cost_state, 4)
        r["kosten_quelle"] = "Schätzung von Claude Code (cost-state)"
    else:
        r["kosten_usd"], r["kosten_quelle"] = None, "unbekannt"
    return r


def sitzung(wer, modell="", pfad=""):
    """Wertet die Sitzung aus (Name, id8 oder tmux-Name) – oder direkt eine Protokolldatei (pfad)."""
    if pfad:
        r = auswerten(pfad, modell, False, live_preis=False)
        r["sitzung"] = os.path.basename(pfad)
        return r
    tn = _tmux_name(wer)
    p = protokoll_finden(tn)
    if not p:
        raise NichtGefunden("kein Protokoll für %s (Sitzung hat noch nichts geschrieben?)" % tn)
    m = modell or _skript_wert(tn, "CLAU_TMUX_CLI_MODEL_OVERRIDE")
    r = auswerten(p, m, _tmux_laeuft(tn))
    r["sitzung"] = tn
    r["protokoll"] = p
    r.update(bedient_auswerten(served_lesen(tn), m))
    st = strom_lesen(tn)
    if st:
        r["strom_usd"] = st["strom_usd"]
        r["strom_preis_usd_per_kwh"] = st["strom_preis_usd_per_kwh"]
        r["strom_geschaetzt"] = st["strom_geschaetzt"]
    ti = timings_lesen(tn)
    if ti:
        r["timings"] = ti
    b = budget_lesen(tn)
    if b:
        r["budget"] = b
        try:
            import modelle_live
            r["budget_quiteque"] = modelle_live.budget_stand(b.get("id") or "clau-" + tn[5:])
        except Exception:
            r["budget_quiteque"] = None
    if not r.get("engine") and (m or "").startswith("owl:"):      # Steckbrief: engine aus /v1/models, wenn QuiteQue sie meldet
        try:
            import modelle_live
            for n in modelle_live.modelle(kennung=m[4:], live=False)["modelle"]:
                r["engine"] = n.get("engine")
        except Exception:
            pass
    return r


def warten(wer, limit=3600, takt=5):
    tn = _tmux_name(wer)
    ende = time.time() + limit
    while time.time() < ende:
        if not _tmux_laeuft(tn):
            return True
        time.sleep(takt)
    return False


def text(r):
    t = r["tokens"]
    z = ["Sitzung   %s   Status: %s" % (r.get("sitzung", "?"), r["status"]),
         "Modell    %s   Harness: %s %s" % (r.get("modell") or "-", r["harness"], r.get("harness_version") or ""),
         "Dauer     %d min %d s   Anfragen: %d" % (r["dauer_s"] // 60, r["dauer_s"] % 60, r["anfragen"]),
         "Tokens    input %d · Cache gelesen %d · Cache geschrieben %d · Reasoning %d · output %d" % (
             t["input"], t["cache_gelesen"], t["cache_geschrieben"], t["reasoning"], t["output"]),
         "Werkzeuge %d Aufrufe, %d Fehler: %s" % (r["toolaufrufe"], r["fehler"],
                                                ", ".join("%s×%d" % kv for kv in r["toolaufrufe_je_tool"].items()) or "-"),
         "Bilder    %d Bildblöcke, %d Bild-Reads, %d Screenshots" % (r["bilder"]["bildbloecke"], r["bilder"]["bild_reads"], r["bilder"].get("screenshots", 0)),
         "Kosten    %s  (%s)" % ("-" if r["kosten_usd"] is None else "$%.4f" % r["kosten_usd"], r["kosten_quelle"])]
    if r.get("ergebnisdateien"):
        z.append("Dateien   " + ", ".join(r["ergebnisdateien"][:12]))
    if r.get("modell_angefordert") is not None and "triage" in r:
        z.append("Bedient   angefordert %s, geantwortet %s, Triage %s, Engine %s%s" % (
            r["modell_angefordert"], ", ".join("%s×%d" % kv for kv in (r["modell_bedient"] or {}).items()) or "-",
            r["triage"] or "-", r.get("engine") or "-", "  ⚠ anderes Modell" if r.get("abweichung") else ""))
        if r.get("hinweis_bedient"):
            z.append("Hinweis   " + r["hinweis_bedient"])
    if r.get("bilder_dateien") is not None:
        z.append("Bilddateien %d abgelegt" % len(r["bilder_dateien"]))
    if r.get("strom_usd") is not None:
        z.append("Strom     $%.4f%s%s" % (r["strom_usd"],
                   ("  (%s $/kWh)" % r["strom_preis_usd_per_kwh"]) if r.get("strom_preis_usd_per_kwh") is not None else "",
                   "  geschätzt" if r.get("strom_geschaetzt") else ""))
    ti = r.get("timings")
    if ti:
        z.append("Zeit      %d Anfragen mit Timings, %d ohne" % (ti["anfragen_mit"], ti["anfragen_ohne"]))
        if "anteil_warten_prozent" in ti:
            z.append("          Warten %s%% · Prefill %s%% · Streaming %s%%" % (
                ti["anteil_warten_prozent"], ti["anteil_prefill_prozent"], ti["anteil_streaming_prozent"]))
        if "decode_tokens_per_s_durchschnitt" in ti:
            z.append("          decode %s tok/s (max %s) · prompt %s tok/s (max %s)" % (
                ti.get("decode_tokens_per_s_durchschnitt", "-"), ti.get("decode_tokens_per_s_maximum", "-"),
                ti.get("prompt_tokens_per_s_durchschnitt", "-"), ti.get("prompt_tokens_per_s_maximum", "-")))
        z.append("          Hinweis: " + ti["hinweis"])
    if r.get("budget"):
        b = r["budget"]
        z.append("Budget    %s – %s%s%s" % (b.get("zustand"), ("%d von %d Tokens" % (b["tokens"], b["limit_tokens"])) if b.get("limit_tokens") else "%d Tokens" % b["tokens"],
                                          (", %.4f von %.4f $" % (b["usd"], b["limit_usd"])) if b.get("limit_usd") else "",
                                          "  (Runde %d)" % b["runde"] if b.get("runde") else ""))
    if r.get("hinweis_reasoning"):
        z.append("Hinweis   " + r["hinweis_reasoning"])
    return "\n".join(z)


def main(argv):
    js, wait, modell, pfad, wer, bilder = False, None, "", "", "", ""
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            js = True
        elif a == "--wait":
            wait = 3600
            if i + 1 < len(argv) and argv[i + 1].isdigit():
                i += 1
                wait = int(argv[i])
        elif a == "--modell" and i + 1 < len(argv):
            i += 1
            modell = argv[i]
        elif a == "--bilder" and i + 1 < len(argv):
            i += 1
            bilder = argv[i]
        elif a == "--pfad" and i + 1 < len(argv):
            i += 1
            pfad = argv[i]
        elif not a.startswith("-") and not wer:
            wer = a
        else:
            print("unbekannte Option: %s" % a, file=sys.stderr)
            return 2
        i += 1
    if not wer and not pfad:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        zeitlimit = False
        if wait is not None and wer:
            zeitlimit = not warten(wer, wait)
        r = sitzung(wer, modell, pfad)
    except NichtGefunden as e:
        print(str(e), file=sys.stderr)
        return 1
    if zeitlimit:
        r["zeitlimit"] = True
    if bilder:
        p = pfad or r.get("protokoll")
        r["bilder_dateien"] = [os.path.join(bilder, n) for n in bilder_ablegen(p, bilder)] if p else []
        r["bilder"]["abgelegt"] = len(r["bilder_dateien"])
    print(json.dumps(r, ensure_ascii=False, indent=1) if js else text(r))
    if zeitlimit:
        return 3
    return 1 if (wait is not None and r["status"] == "abgebrochen") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
