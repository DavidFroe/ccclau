#!/usr/bin/env python3
"""
owl_proxy.py — Anthropic-API → QuiteQue (OpenAI-Format) Proxy
Lauscht auf localhost:PORT, übersetzt /v1/messages für claude CLI.
Setzt X-OwlTrail-User Header (User ccclau per default) für QuiteQue-Auth.
"""

import json
import os
import re

import sys
import time
import uuid
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clau_header
import clau_conf
import clau_phase


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def _dump_request_payload(payload):
    """Sichert den vollen Request-Body neben dem Proxy-Log, wenn das Backend
    mit 4xx ablehnt -- die Backend-Fehlermeldung allein (nur 'Client error
    400 Bad Request') sagt nicht, WAS am Request falsch war. Gibt den Pfad
    zurück, leer bei Fehler."""
    try:
        cache_dir = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
        out_dir = os.path.join(cache_dir, "clau")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, f"owl_proxy_reject_{time.strftime('%Y%m%d_%H%M%S')}.json")
        with open(path, "w") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return path
    except Exception:
        return ""


_DUMP_DIR = os.environ.get("OWL_PROXY_DUMP_DIR", "")
_dump_counter = [0]


def _dump_debug_payload(payload):
    """Mit OWL_PROXY_DUMP_DIR gesetzt: jeden Backend-Payload durchnummeriert
    sichern, um aufeinanderfolgende Requests auf Prefix-Änderungen zu diffen."""
    if not _DUMP_DIR:
        return
    try:
        os.makedirs(_DUMP_DIR, exist_ok=True)
        _dump_counter[0] += 1
        with open(os.path.join(_DUMP_DIR, f"{_dump_counter[0]:04d}.json"), "w") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


# Lokale Qwen-Denkmodelle (PropellerA 27B, Flash-Next 176B, 35B-A3B). Qwen warnt ausdruecklich:
# fast-greedy Dekodieren fuehrt bei Denkmodellen zu Endlosschleifen; empfohlen sind 0.6.
# 2026-10-18 gesehen: temperature 0.1 ohne max_tokens -> 63.399 Token Schleife auf dem 27B.
# Claude Code schickt selbst KEINE Temperatur, bisher setzte der Proxy dann 0.3.
QWEN_LOKAL = {"120", "121", "122", "126", "129", "137", "139", "141", "142"}
QWEN_TEMP_MIN = float(os.environ.get("OWL_QWEN_TEMP_MIN", "0.6"))


def _temperatur(gewuenscht, target):
    if str(target) in QWEN_LOKAL:
        if gewuenscht is None or gewuenscht < QWEN_TEMP_MIN:
            return QWEN_TEMP_MIN
        return gewuenscht
    return 0.3 if gewuenscht is None else gewuenscht


def _estimate_input_tokens(payload):
    """Grobe Token-Schätzung des Request-Inputs (~3.5 chars/Token).

    Zwei Aufgaben:
      1. Bei einem Backend-400 erkennen, ob ein Context-Window-Overflow die
         wahrscheinlichste Ursache ist.
      2. Der claude-CLI überhaupt einen input_tokens-Wert liefern. Das Backend
         meldet prompt_tokens erst am Ende der Antwort, message_start braucht
         den Wert aber schon vorher — ohne ihn steht die Kontext-Anzeige der
         CLI dauerhaft bei 0 und Auto-Compact löst nie aus, bis das Backend
         die zu große Session hart mit 400 ablehnt.

    Zählt bewusst den kompletten Payload inklusive System-Prompt und
    Tool-Definitionen: die machen bei Claude Code zusammen leicht 15-20k
    Tokens aus und fehlten in der alten, rein message-basierten Schätzung.
    """
    try:
        return int(len(json.dumps(payload, ensure_ascii=False)) / 3.5)
    except Exception:
        return 0


if os.environ.get("CLAU_GATEWAY") == "1":
    # Gateway-Schalter: owl_proxy spricht das lokale Gateway an statt QuiteQue/OWL_ROUTES
    OWL_BASE = f"http://127.0.0.1:{os.environ.get('CLAU_GATEWAY_PORT', '7377')}/v1"
else:
    OWL_BASE = os.environ.get("OWL_BASE_URL") or (clau_conf.qq_url() + "/v1")
OWL_MODEL = os.environ.get("OWL_MODEL", "129")
# Geduld bei Überlast/Serverneustart (429/503/502 "alle Kandidaten"/"Stream-Fehler"): Wartezeit 5, 10, 15 … max. 60 s je Versuch
UEBERLAST_VERSUCHE = int(os.environ.get("OWL_UEBERLAST_RETRIES") or 10)      # ~6 min insgesamt
STREAM_ABBRUCH_VERSUCHE = int(os.environ.get("OWL_STREAM_RETRIES") or 6)
FORGE = os.environ.get("OWL_FORGE") == "1"            # QuiteQue-Forge: Tool-Call-Rettung + Nachstoß (nur gegen QuiteQue selbst)
CLAW_COMPACT = os.environ.get("OWL_CLAW_COMPACT") == "1"   # zur Laufzeit per Steuerport (POST /claw) schaltbar
OWL_USER = clau_header.header_wert(os.environ.get("OWL_PROXY_USER"), "ccclau")

# Zustand für die Anzeige in clau: queue (gesendet, noch keine Antwort-Header) · modell (Header da, noch
# keine Ausgabe) · rechnet · ruht · proxy_fehler (Anfrage kam nicht raus bzw. Proxy-Ausnahme)
STATUS_FILE = os.environ.get("OWL_STATUS_FILE", "")
# Pro Antwort eine Zeile: angefordertes Modell, tatsächlich antwortendes (X-Served-Model), Engine (X-Engine-Key), Triage (X-Triage).
# Fehlt ein Header (QuiteQue liefert sie erst künftig), bleibt das Feld null – nie geraten.
SERVED_FILE = os.environ.get("OWL_SERVED_FILE", "")
import budget as _budget_modul      # Verbrauchsgrenze (OWL_BUDGET_TOKENS / OWL_BUDGET_USD); None = keine Grenze
BUDGET = _budget_modul.Budget.aus_umgebung()


def _budget_zaehlen(eingabe, ausgabe):
    if BUDGET is not None:
        BUDGET.zaehlen(eingabe, ausgabe)
# Triage ausschalten (Benchmarks: das angeforderte Modell soll wirklich antworten). Name/Wert des Schalters legt QuiteQue fest;
# bis dahin gilt diese Annahme und ist über OWL_TRIAGE_AUS_HEADER änderbar ("Name: Wert").
TRIAGE_AUS = os.environ.get("OWL_TRIAGE_AUS", "0") == "1"
TRIAGE_AUS_HEADER = os.environ.get("OWL_TRIAGE_AUS_HEADER", "X-Triage: off")


def _served_notieren(angefordert, resp):
    if not SERVED_FILE:
        return
    try:
        h = resp.headers
        z = {"t": int(time.time()), "angefordert": str(angefordert),
             "bedient": h.get("X-Served-Model"), "engine": h.get("X-Engine-Key"), "triage": h.get("X-Triage")}
        with open(SERVED_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(z, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _ersatz_auswerten(oai, bereits=False):
    """Felder, die owl in die Chat-Antwort setzt (Stream: erster Chunk): tor_modell (wer wirklich bedient hat), erwartet, ersatz.
    Nur `ersatz` zählt: true = anderes Modell als erwartet → Warnung; false = wie erwartet. Fehlt `ersatz`, ist es nicht belegt
    (andere Provider): weder warnen noch „alles ok“. Rückgabe: dict oder None. Nichts wird verändert oder weitergegeben."""
    if bereits or not isinstance(oai, dict) or not ("ersatz" in oai or "tor_modell" in oai):
        return None
    e = {"tor_modell": oai.get("tor_modell"), "erwartet": oai.get("erwartet"),
         "ersatz": oai.get("ersatz") if isinstance(oai.get("ersatz"), bool) else None}
    try:
        if e["ersatz"] is True:
            log(f"  ⚠ Ersatzmodell: erwartet {e['erwartet']}, bedient hat {e['tor_modell']}")
        if SERVED_FILE:
            with open(SERVED_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(e, t=int(time.time())), ensure_ascii=False) + "\n")
    except Exception:
        pass
    return e


COST_FILE = os.environ.get("OWL_COST_FILE", "")
TIMINGS_FILE = os.environ.get("OWL_TIMINGS_FILE", "")


def _timings_notieren(oai, modell="", gesehen=None):
    """QuiteQue-Zeitanteile (usage.timings) pro Anfrage in eine Neben-Datei schreiben.

    QuiteQue liefert sie im LETZTEN Chunk (dem mit usage), wenn der Stream mit stream_options.include_usage läuft.
    Claude Code schreibt sie nicht ins Protokoll – daher dieselbe Neben-Datei wie served/budget/cost.
    Fehlt ein Wert oder ist er null, bleibt das Feld leer (nichts schätzen). Ohne timings (z. B. kein Stream) nichts schreiben.
    gesehen: Menge je Anfrage – sendet QuiteQue den usage-Block in zwei Chunks, wird derselbe Inhalt nur einmal geschrieben."""
    if not TIMINGS_FILE or not isinstance(oai, dict):
        return
    t = (oai.get("usage") or {}).get("timings") if isinstance(oai.get("usage"), dict) else None
    if not isinstance(t, dict):
        return
    felder = ("queue_ms", "prefill_ms", "decode_ms", "prompt_tokens_per_s", "decode_tokens_per_s")
    z = {"t": int(time.time()), "modell": str(modell)}
    for k in felder:
        if t.get(k) is not None:
            z[k] = t[k]
    if t.get("estimated") is not None:
        z["estimated"] = bool(t["estimated"])
    if t.get("source") is not None:
        z["source"] = t["source"]
    if len(z) <= 2:                     # nur Zeitstempel + Modell → keine echten Werte
        return
    if gesehen is not None:
        schl = json.dumps({k: v for k, v in z.items() if k != "t"}, sort_keys=True)
        if schl in gesehen:
            return True
        gesehen.add(schl)
    try:
        with open(TIMINGS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(z, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


def _effort_aus_anfrage(req):
    """output_config.effort (low|medium|high|xhigh|max) der Anthropic-Anfrage → reasoning_effort fürs Backend; sonst None.
    max und xhigh werden zu "xhigh" (so heißt die höchste Stufe in clau für owl-Modelle)."""
    oc = req.get("output_config") if isinstance(req, dict) else None
    e = oc.get("effort") if isinstance(oc, dict) else None
    if not isinstance(e, str):
        return None
    e = e.strip().lower()
    if e in ("max", "xhigh"):
        return "xhigh"
    return e if e in ("low", "medium", "high") else None


def _timings_leer(modell=""):
    """Anfrage mit usage, aber ohne timings: Zeile ohne Werte, damit die Auswertung "Anfragen ohne timings" zählen kann."""
    if not TIMINGS_FILE:
        return
    try:
        with open(TIMINGS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "modell": str(modell), "ohne": True}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _strom_notieren(oai, gesehen=None):
    """QuiteQue-Stromkosten (cost.power_usd / power_price_usd_per_kwh / is_estimate) in eine Neben-Datei schreiben.

    QuiteQue liefert sie im Antwortkörper (neben usage), Claude Code schreibt sie aber nicht ins Sitzungsprotokoll.
    Der Proxy kann .jsonl von Claude Code nicht selbst schreiben – daher dieselbe Neben-Datei wie served/budget;
    clau --spawn-result liest sie und zeigt strom_usd / strom_preis_usd_per_kwh / strom_geschaetzt."""
    if not COST_FILE or not isinstance(oai, dict):
        return
    c = oai.get("cost")
    if not isinstance(c, dict):
        c = (oai.get("usage") or {}).get("cost") if isinstance(oai.get("usage"), dict) else None
    if not isinstance(c, dict) or c.get("power_usd") is None:
        return
    if gesehen is not None:             # derselbe Block in zwei Chunks → nur einmal zählen
        schl = json.dumps(c, sort_keys=True, default=str)
        if schl in gesehen:
            return
        gesehen.add(schl)
    try:
        with open(COST_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "power_usd": c.get("power_usd"),
                                "power_price_usd_per_kwh": c.get("power_price_usd_per_kwh"),
                                "is_estimate": c.get("is_estimate")}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _reasoning_geschaetzt(usage):
    """True/False, wenn QuiteQue die Denk-Tokens als geschätzt (estimated) kennzeichnet; None = kein Flag gemeldet."""
    if not isinstance(usage, dict):
        return None
    for quelle in (usage, usage.get("completion_tokens_details") or {}):
        if not isinstance(quelle, dict):
            continue
        for k, v in quelle.items():
            if "estimated" in k.lower() and isinstance(v, (bool, int)):
                return bool(v)
    return None


def _thinking_details(n, geschaetzt=None):
    """usage.output_tokens_details.thinking_tokens in der Form, die Claude Code (und clau --spawn-result) liest;
    thinking_tokens_estimated gibt das Flag von QuiteQue weiter (nur wenn es eines gemeldet hat)."""
    if n is None:
        return {}
    d = {"thinking_tokens": int(n)}
    if geschaetzt is not None:
        d["thinking_tokens_estimated"] = bool(geschaetzt)
    return {"output_tokens_details": d}
# Der Client (claude CLI) hat die Verbindung gekappt: geschlossen (BrokenPipe) oder zurückgesetzt (Reset), z.B. bei Esc
CLIENT_WEG = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)
_STATUS_LOCK = threading.Lock()


def melde_status(zustand, info="", modell="", token=None, tokens=0, t0=0):
    """Zustand der laufenden Anfrage für Panel und Sitzungsliste. token = Zeit des letzten Tokens (Stillstands-Erkennung)."""
    if not STATUS_FILE:
        return
    try:
        with _STATUS_LOCK:
            tmp = "%s.%d.tmp" % (STATUS_FILE, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                d = {"zustand": zustand, "seit": round(time.time(), 1), "pid": os.getpid(),
                     "modell": str(modell), "info": clau_header.anzeigename(info)}
                if token:
                    d["token"] = round(token, 1)
                if tokens:                       # Zahl der bisher gestreamten Stücke dieser Anfrage (≈ Token) und Zeit des ersten
                    d["tokens"] = int(tokens)
                    d["t0"] = round(t0 or token or time.time(), 1)
                json.dump(d, f)
            os.replace(tmp, STATUS_FILE)
    except Exception as e:
        log(f"  Status-Datei fehlgeschlagen: {e!r}")


class NichtGesendet(Exception):
    """Die Anfrage ist nicht sendbar; Wiederholen hilft nicht."""

# Token-Protokoll je Session: eine JSON-Zeile pro Anfrage (Modell, Ein-/Ausgabe).
# "action" markiert den Beginn einer neuen Nutzer-Aktion (letzte Nachricht ist
# keine Tool-Antwort) -- daraus rechnet clau die Kosten einer einzelnen Aktion.
USAGE_FILE = os.environ.get("OWL_USAGE_FILE", "")
_USAGE_LOCK = threading.Lock()


def record_usage(target, in_tok, out_tok, cached=None, real=True, action=False):
    if not USAGE_FILE:
        return
    try:
        line = json.dumps({"ts": round(time.time(), 1), "model": str(target),
                           "in": int(in_tok or 0), "out": int(out_tok or 0),
                           "cached": cached, "real": real, "action": action})
        with _USAGE_LOCK, open(USAGE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as e:
        log(f"  Token-Protokoll fehlgeschlagen: {e!r}")


def _is_new_action(messages):
    if not messages:
        return False
    last = messages[-1]
    if last.get("role") != "user":
        return False
    c = last.get("content")
    return not (isinstance(c, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in c))

# Freiwillige Aktivitäts-Header fürs PropellerA-Panel (power-activity.jsonl):
# wer/was/wofür fragt an. Fehlt einer, zeigt das Panel "unbekannt" -- daher
# hier nur mitschicken wenn tatsächlich gesetzt.
def _activity_headers():
    # bereinigt (nur ASCII, eine Zeile): ein kaputter Sitzungsname darf keine Anfrage zerstören
    return clau_header.aktivitaets_header()


ACTIVITY_HEADERS = _activity_headers()

# Echtes Kontext-Fenster des Zielmodells (setzt clau). Wird nur gebraucht, um
# Kontext-Überlauf-Fehler des Backends ins Anthropic-Format zu übersetzen.
OWL_CTX_LIMIT = int(os.environ.get("OWL_CTX_LIMIT", "0") or 0)

# Fehlertexte, mit denen vLLM / llama.cpp / OpenRouter / QuiteQue einen zu
# langen Prompt melden.
_CTX_ERR_RE = re.compile(
    r"maximum context length|context length|context size|context window|"
    r"exceed_context|exceeds? the (?:available )?context|too many tokens|"
    r"prompt is too long|input is too long|reduce the length", re.I)


def _ctx_overflow_message(body_text, est_input_tokens, ctx_limit=0):
    """Liefert eine Fehlermeldung im Anthropic-Format ("prompt is too long:
    N tokens > M maximum"), wenn body_text einen Kontext-Überlauf meldet --
    sonst None. Nur auf genau diese Form reagiert Claude Code mit seiner
    eigenen Rettung (Notfall-Compact, ältesten Verlauf abschneiden)."""
    if not _CTX_ERR_RE.search(body_text or ""):
        return None
    nums = [int(n) for n in re.findall(r"(\d{4,7})\s*tokens?", body_text or "")]
    limit = ctx_limit or (min(nums) if nums else 0)
    actual = max([est_input_tokens] + [n for n in nums if n > limit]) if limit else est_input_tokens
    if not limit:
        limit = max(1, int(actual * 0.9))
    if actual <= limit:
        actual = limit + 1
    return f"prompt is too long: {actual} tokens > {limit} maximum (owlAPI: {(body_text or '')[:300]})"
PORT = int(os.environ.get("OWL_PROXY_PORT", "8325"))
# Timeout: lang genug für langsame Modelle (PropellerA etc.)
REQUEST_TIMEOUT = int(os.environ.get("OWL_PROXY_TIMEOUT", "1800"))
# X-Owl-Max-Wait an QuiteQue: Standard REQUEST_TIMEOUT - 60 (bei 1800 -> 1740).
# OWL_MAX_WAIT=<Sekunden> setzt den Wert fest, OWL_MAX_WAIT=0 (oder "aus")
# sendet den Header gar nicht -> QuiteQue nimmt seinen eigenen Standard.
# Leerlauf im laufenden Stream: so lange darf das Backend nach der ersten Zeile schweigen, bevor die Verbindung
# als hängend gilt (Fehler-Event an den Client -> der fragt neu an). 0 = aus (dann gilt nur REQUEST_TIMEOUT).
try:
    STREAM_IDLE = int(os.environ.get("OWL_STREAM_IDLE", "300"))
except ValueError:
    STREAM_IDLE = 300
# Vor dem ersten Token (Prefill bei großem Kontext oder leerem Cache) darf das Backend länger schweigen: gemessen 340–1180 s
# bis zur ersten Zeile; ein Abbruch nach 300 s hätte die Rechnung nur von vorn beginnen lassen. 0 = wie STREAM_IDLE.
try:
    STREAM_IDLE_PREFILL = int(os.environ.get("OWL_STREAM_IDLE_PREFILL", "1200"))
except ValueError:
    STREAM_IDLE_PREFILL = 1200
_MW = os.environ.get("OWL_MAX_WAIT", "").strip().lower()
if _MW in ("0", "aus", "off", "nein", "no"):
    MAX_WAIT_HEADERS = {}
elif _MW.isdigit():
    MAX_WAIT_HEADERS = {"X-Owl-Max-Wait": _MW}
else:
    MAX_WAIT_HEADERS = {"X-Owl-Max-Wait": str(max(60, REQUEST_TIMEOUT - 60))}
# Heartbeat: Client-seitige SSE-Verbindung (claude CLI ↔ dieser Proxy) hat ihr
# eigenes Idle-Timeout, unabhängig von REQUEST_TIMEOUT zum Backend. Langsame
# Backends liefern oft minutenlang kein einziges Byte, bevor das erste Token
# kommt — ohne Keep-Alive hält claude CLI die Verbindung dann für tot.
HEARTBEAT_INTERVAL = float(os.environ.get("OWL_PROXY_HEARTBEAT", "15"))

# ── Modell-Routing (Team-Modus) ─────────────────────────────────
# Angefragter Modellname "owl-<ID>" → QuiteQue-Modell <ID>; alles andere
# (z.B. "claude-sonnet-4-6" aus dem Normalbetrieb) → OWL_MODEL wie bisher.
# Damit landen Subagenten mit eigenem Modell (ANTHROPIC_DEFAULT_SONNET_MODEL=
# owl-121) auf einem anderen Backend-Modell als das Frontend.
def resolve_model(requested):
    if isinstance(requested, str):
        requested = re.sub(r"\[[^\]]*\]$", "", requested)  # z.B. "[1m]"-Suffix von Claude Code
    if isinstance(requested, str) and requested.startswith("owl-") and len(requested) > 4:
        return requested[4:]
    return OWL_MODEL


# OWL_ROUTES="120=http://127.0.0.1:8292/v1,121=http://127.0.0.1:8293/v1#qwen3.8-flash-next":
# einzelne Zielmodelle direkt an einen OpenAI-kompatiblen Server statt über
# QuiteQue (OWL_BASE) -- für Umgebungen ohne QuiteQue/Internet. Hinter "#"
# optional der Modellname, den dieser Server erwartet. Leer = alles über OWL_BASE.
def _parse_routes(spec):
    out = {}
    for part in (spec or "").split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        url, _, name = v.strip().partition("#")
        if k.strip() and url:
            out[k.strip()] = (url.rstrip("/"), name.strip() or None)
    return out


ROUTES = _parse_routes(os.environ.get("OWL_ROUTES", ""))
# Direkt-Backends aus ~/.config/clau/backends.json (backends.py); OWL_ROUTES gewinnt.
ROUTE_KEYS = {}
EXTERN = {}          # Basis-URL -> Cloud-Anbieter (providers.py)
EXTERN_MAX = {}      # Zielmodell -> Obergrenze max_tokens
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import backends as _backends
    for _k, _v in _backends.load().items():
        ROUTES.setdefault(_k, (_v["url"], _v["model"]))
        if _v["api_key"]:
            ROUTE_KEYS[_v["url"]] = _v["api_key"]
        if _v.get("extern"):
            EXTERN[_v["url"]] = _v["extern"]
            EXTERN_MAX[_k] = _v.get("max_tokens") or 0
except Exception as _e:  # fehlende/kaputte Datei darf den Proxy nie stoppen
    log(f"backends.json nicht geladen: {_e!r}")


def backend_for(target):
    """(Basis-URL, Modellname fürs Backend) für ein Zielmodell."""
    url, name = ROUTES.get(target, (OWL_BASE, None))
    return url, name or target


def backend_headers(base):
    """Header je Ziel. Fremde Anbieter bekommen nur den Key, nie Benutzer-/Projekt-Header."""
    h = {"Content-Type": "application/json"}
    if base not in EXTERN:
        h.update({"X-OwlTrail-User": OWL_USER, **MAX_WAIT_HEADERS, **ACTIVITY_HEADERS})
        if BUDGET is not None:
            h.update(BUDGET.kopfzeilen())             # Verbrauchsgrenze, die QuiteQue durchsetzt
    if base in ROUTE_KEYS:
        h["Authorization"] = "Bearer " + ROUTE_KEYS[base]
    return h


def anpassen_extern(payload, base, target):
    """Eigenheiten fremder APIs; ändert nichts für lokale Ziele."""
    anbieter = EXTERN.get(base)
    if not anbieter:
        return payload
    p = dict(payload)
    p.pop("compact", None)                       # QuiteQue-eigenes Feld
    grenze = EXTERN_MAX.get(target) or 0
    if grenze and (p.get("max_tokens") or 0) > grenze:
        p["max_tokens"] = grenze
    if anbieter == "openai":
        # Reasoning-Modelle: max_completion_tokens statt max_tokens, nur Standard-Temperatur
        if "max_tokens" in p:
            p["max_completion_tokens"] = p.pop("max_tokens")
        p.pop("temperature", None)
    elif anbieter == "google":
        # Gemini verlangt bei Tool-Aufrufen im Verlauf eine Gedanken-Signatur; die geht durch die
        # Übersetzung verloren -> von Google dokumentierter Platzhalter.
        msgs = []
        for m in p.get("messages", []):
            if m.get("tool_calls"):
                skip = {"google": {"thought_signature": "skip_thought_signature_validator"}}
                m = {**m, "tool_calls": [{**t, "extra_content": skip} for t in m["tool_calls"]]}
            msgs.append(m)
        p["messages"] = msgs
    return p


# ── Laufzeit-Eskalation (eskalation.py), Default aus, per /_clau/eskalation steuerbar ──
def _esc_ctx(modell):
    modell = str(modell)
    if modell == str(OWL_MODEL):
        return int(os.environ.get("OWL_CTX_LIMIT") or 0)
    try:
        c = _backends.load().get(modell)
        if c and c["ctx"]:
            return int(c["ctx"])
    except Exception:
        pass
    return int(os.environ.get("OWL_ESC_TARGET_CTX") or 0)


try:
    from eskalation import Eskalation
    ESC = Eskalation(OWL_MODEL, _esc_ctx, os.environ.get("OWL_ESC_FILE", ""), log)
except Exception as _e:
    log(f"Eskalation nicht geladen: {_e!r}")
    ESC = None

# ── Denkprotokoll / Fortschritt (aktivitaet.py), Default aus ──
try:
    from aktivitaet import Aktivitaet
    AKT = Aktivitaet(OWL_MODEL, os.environ.get("OWL_TRACE_FILE", ""), os.environ.get("OWL_TRACE", "0") == "1")
    if ESC is not None:
        ESC.hook = lambda e: (AKT.ereignis("eskalation", art=e["typ"], detail=e.get("detail", ""), req=e.get("req"))
                              if e["typ"] not in ("tool_fehler", "konfig") else None)
except Exception as _e:
    log(f"Aktivitaet nicht geladen: {_e!r}")
    AKT = None

# Parallele Client-Requests: im Normalbetrieb bleibt der Proxy single-threaded
# (bisheriges Verhalten), im Team-Modus müssen mehrere Agenten gleichzeitig
# durch -- sonst stünden sie hier hintereinander an.
THREADED = os.environ.get("OWL_PROXY_THREADED", "0") == "1"
# ── Format-Konvertierung ───────────────────────────────────────────────────────

def content_to_str(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if b.get("type") == "text")
    return str(content)


def _strip_billing_header(text):
    # Claude Code setzt "x-anthropic-billing-header: cc_version=X.Y.Z.<hash>;"
    # an den Anfang des System-Prompts, der Hash wechselt pro Session. Das
    # verschiebt den Prefix ab Zeichen ~48 und verhindert vLLM-Prefix-Caching
    # über Sessions hinweg; das Backend kann mit der Zeile nichts anfangen.
    return "\n".join(l for l in text.split("\n")
                     if not l.startswith("x-anthropic-billing-header:"))


_BILD_OK = {}


def _bildsicht(modell):
    """True, wenn Bilder an dieses Modell gehen sollen: Fähigkeit "vision" laut /v1/models, oder unbekannt (dann anbieten).
    False nur, wenn QuiteQue Fähigkeiten meldet und "vision" fehlt. Aus dem Zwischenspeicher, kein Netz auf dem heißen Pfad."""
    k = str(modell)
    if k not in _BILD_OK:
        ok = True
        try:
            import modelle_live
            n = (modelle_live.modelle(kennung=k, live=False).get("modelle") or [None])[0]
            f = [x for x in (n or {}).get("faehigkeiten") or [] if x not in ("denken", "tools")]
            ok = (not f) or ("vision" in f)
        except Exception:
            ok = True
        _BILD_OK[k] = ok
    return _BILD_OK[k]


def _bild_url(block):
    """Anthropic-Bildblock → data:/https:-URL, sonst None."""
    q = block.get("source") if isinstance(block, dict) else None
    if not isinstance(q, dict):
        return None
    if q.get("type") == "base64" and q.get("data"):
        return "data:%s;base64,%s" % (q.get("media_type") or "image/png", q["data"])
    if q.get("type") == "url" and q.get("url"):
        return q["url"]
    return None


def _bilder_in(content):
    return [b for b in content if isinstance(b, dict) and b.get("type") == "image"] if isinstance(content, list) else []


def _teile(content, bilder_ok, nur_bilder=False):
    """OpenAI-Inhaltsteile aus Text- und Bildblöcken. Ohne Bildsicht ersetzt ein Hinweistext das Bild (nichts verschwindet still)."""
    teile = []
    for b in content if isinstance(content, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and not nur_bilder:
            teile.append({"type": "text", "text": b.get("text", "")})
        elif b.get("type") == "image":
            u = _bild_url(b) if bilder_ok else None
            teile.append({"type": "image_url", "image_url": {"url": u}} if u else
                         {"type": "text", "text": "[Bild nicht übertragen: dieses Modell hat keine Bildsicht]"})
    return teile


def messages_ant_to_oai(messages, system=None, bilder=True):
    result = []
    if system:
        if isinstance(system, list):
            system = "\n".join(b.get("text", "") for b in system if b.get("type") == "text")
        system = _strip_billing_header(system)
        result.append({"role": "system", "content": system})

    for msg in messages:
        role = msg["role"]
        content = msg["content"]

        # Claude Code schickt (z.B. mit aktivem Agent-Tool) zusätzliche
        # role=system-Nachrichten MITTEN im Verlauf (Umgebung, Agent-Typen).
        # Qwen-Chat-Templates werfen dann "System message must be at the
        # beginning" (Backend-502). Als User-Hinweis weitergeben statt in den
        # System-Prompt mischen -- so bleibt der Prefix-Cache stabil.
        if role == "system":
            result.append({"role": "user", "content":
                           "<system-reminder>\n" + content_to_str(content) + "\n</system-reminder>"})
            continue

        if isinstance(content, str):
            result.append({"role": role, "content": content})
            continue

        text_blocks = [b for b in content if b.get("type") == "text"]
        tool_use_blocks = [b for b in content if b.get("type") == "tool_use"]
        tool_result_blocks = [b for b in content if b.get("type") == "tool_result"]

        if role == "assistant":
            if tool_use_blocks:
                tool_calls = []
                for tu in tool_use_blocks:
                    tool_calls.append({
                        "id": tu["id"],
                        "type": "function",
                        "function": {
                            "name": tu["name"],
                            "arguments": json.dumps(tu.get("input", {}))
                        }
                    })
                out = {"role": "assistant", "tool_calls": tool_calls}
                if text_blocks:
                    out["content"] = content_to_str(text_blocks)
                result.append(out)
            else:
                result.append({"role": "assistant", "content": content_to_str(content)})

        elif role == "user":
            if tool_result_blocks:
                nachgereicht = []                       # OpenAI erlaubt in Tool-Nachrichten keine Bilder → danach als Nutzer-Nachricht
                for tr in tool_result_blocks:
                    tr_content = tr.get("content", "")
                    if isinstance(tr_content, list):
                        if _bilder_in(tr_content):
                            nachgereicht += _teile(tr_content, bilder, nur_bilder=True)
                        tr_content = content_to_str(tr_content)
                    result.append({
                        "role": "tool",
                        "tool_call_id": tr["tool_use_id"],
                        "content": tr_content or ("[Bild]" if nachgereicht else "")
                    })
                if text_blocks or _bilder_in(content) or nachgereicht:
                    teile = (([{"type": "text", "text": "Bild(er) aus dem Tool-Ergebnis oben:"}] + nachgereicht) if nachgereicht else [])
                    teile += _teile([b for b in content if b.get("type") in ("text", "image")], bilder)
                    if any(t["type"] == "image_url" for t in teile):
                        result.append({"role": "user", "content": teile})
                    elif text_blocks or teile:
                        result.append({"role": "user", "content": content_to_str(text_blocks) if text_blocks and not nachgereicht
                                       else "\n".join(t.get("text", "") for t in teile)})
            elif _bilder_in(content):
                result.append({"role": "user", "content": _teile(content, bilder)})
            else:
                result.append({"role": "user", "content": content_to_str(content)})

    return result


def tools_ant_to_oai(tools):
    if not tools:
        return None
    return [{
        "type": "function",
        "function": {
            "name": t["name"],
            "description": t.get("description", ""),
            "parameters": t.get("input_schema", {"type": "object", "properties": {}})
        }
    } for t in tools]


def oai_resp_to_ant(oai_resp, model_name, est_input_tokens=0, skala=1.0):
    _ersatz_auswerten(oai_resp)
    choice = oai_resp.get("choices", [{}])[0]
    message = choice.get("message", {})
    content = []

    text = message.get("content") or message.get("reasoning_content") or ""
    if text:
        content.append({"type": "text", "text": text})

    for tc in message.get("tool_calls", []):
        try:
            inp = json.loads(tc["function"]["arguments"])
        except (json.JSONDecodeError, KeyError):
            inp = {}
        content.append({
            "type": "tool_use",
            "id": tc.get("id", "call_" + uuid.uuid4().hex[:8]),
            "name": tc["function"]["name"],
            "input": inp
        })

    usage = oai_resp.get("usage", {})
    has_tool_calls = bool(message.get("tool_calls"))
    stop_reason = "tool_use" if (choice.get("finish_reason") == "tool_calls" or has_tool_calls) else "end_turn"

    return {
        "id": "msg_" + uuid.uuid4().hex[:24],
        "type": "message",
        "role": "assistant",
        "content": content,
        "model": model_name,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            # Fällt das Backend ohne usage zurück, lieber die Schätzung als 0 —
            # 0 würde die Kontext-Anzeige der CLI wieder blind machen.
            "input_tokens": int((usage.get("prompt_tokens") or est_input_tokens) * skala),
            "output_tokens": usage.get("completion_tokens", 0),
            **({"reasoning_tokens": _reasoning_tokens(usage)} if _reasoning_tokens(usage) is not None else {}),
            **_thinking_details(_reasoning_tokens(usage), _reasoning_geschaetzt(usage)),
            **({"cached_tokens": int(_cached_tokens(usage) * skala)} if _cached_tokens(usage) is not None else {}),
        }
    }


def _cached_tokens(usage):
    """Aus dem Prompt-Cache bedienter Teil der Eingabe (prompt_tokens_details.cached_tokens); None = Backend meldet nichts."""
    if not isinstance(usage, dict):
        return None
    v = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if v is None:
        v = usage.get("cached_tokens")
    return int(v) if isinstance(v, (int, float)) else None


def _reasoning_tokens(usage):
    """Denk-Tokens aus der Backend-Usage (QuiteQue: usage.reasoning_tokens bzw. completion_tokens_details); None = unbekannt."""
    if not isinstance(usage, dict):
        return None
    v = usage.get("reasoning_tokens")
    if v is None:
        v = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    return int(v) if isinstance(v, (int, float)) else None


# ── Streaming-Übersetzer ───────────────────────────────────────────────────────

def nur_gedacht_text(modell):
    return (f"[Modell {modell} hat nur gedacht, keine Antwort, Anfrage abgebrochen. "
            f"Kein Inhaltsfilter; die Anfrage evtl. aufteilen oder vereinfachen.]")


def messung(tr):
    """Eine Zeile je Anfrage fürs Log: Denk-Token, Antwort-Token, finish_reason, lief der Rettungsversuch."""
    denk, g = tr.reasoning_tokens, ""
    if denk is None:
        denk, g = int(tr.reasoning_chars / 3.5), "~"
    antwort = max(0, tr.output_tokens - denk) if tr.usage_seen else int(tr.antwort_chars / 3.5)
    return (f"denk_token={g}{denk} antwort_token={'' if tr.usage_seen else '~'}{antwort} "
            f"finish={tr.finish_grund or 'keins'} rettung={'ja' if tr.rettung else 'nein'}")


class StreamTranslator:
    def __init__(self, model_name, input_tokens=0, target_model=None):
        self.model = model_name
        self.target = target_model or OWL_MODEL
        # Schätzung bis das Backend echte prompt_tokens liefert (kommt erst
        # im letzten Chunk, message_start braucht den Wert aber sofort).
        self.input_tokens = input_tokens
        self.akt = None   # Denkprotokoll (aktivitaet.Aktivitaet) und Schritt-Handle
        self.h = None
        self.skala = 1.0  # nach Eskalation: gemeldete Token auf das alte Fenster umrechnen
        self.msg_id = "msg_" + uuid.uuid4().hex[:24]
        self.next_index = 0
        self.thinking_started = False
        self.thinking_closed = False
        self.thinking_index = None
        self.text_started = False
        self.text_index = None
        self.tool_buffers = {}   # oai_index → {id, name, args, block_index}
        self.output_tokens = 0
        self.usage_seen = False
        self._strom_gesehen = set()    # schon geschriebene cost-/timings-Blöcke dieser Anfrage (Doppelchunks)
        self._zeit_gesehen = set()
        self._zeit_da = False          # in dieser Anfrage timings gesehen? sonst am Ende eine Leerzeile ("ohne timings")
        self.reasoning_tokens = None   # Denk-Tokens laut Backend (None = nicht gemeldet)
        self.reasoning_geschaetzt = None   # Flag "estimated" von QuiteQue (None = keins gemeldet)
        self.cached_tokens = None
        self.text_closed = False
        self.tools_closed = False
        self.stop_reason = None
        self.ended = False
        self.retry_ok = False       # Proxy darf eine leere Antwort einmal neu anfragen
        self.empty_pending = False  # leere Antwort erkannt, Retry steht aus
        self.len_retry_ok = False   # Proxy darf einmal neu anfragen, wenn das Token-Limit im Denken verbraucht wurde
        self.len_pending = False
        self.err_retries_left = STREAM_ABBRUCH_VERSUCHE   # Abbrüche des Backend-Streams ohne Antwort: Wiederholungen
        self.err_content = False    # Fehlertext kam als normaler Antworttext (QuiteQue)
        self.guthaben_leer = False  # balance_depleted: Guthaben aufgebraucht, kein Retry
        self.err_pending = False
        self.fin_seen = False       # finish_reason vom Backend gesehen
        self.noend_retried = False  # Stream ohne Antwort und ohne finish_reason: nur einmal neu anfragen
        self.rettung = False        # der EINE Rettungsversuch dieser Anfrage ist gelaufen
        self.reasoning_chars = 0    # nur für die Messung in den Logs
        self.antwort_chars = 0
        self.finish_grund = None

    def _akt_tools(self):
        """Tool-Aufrufe einmal ins Denkprotokoll (Argumente sind erst am Ende vollständig)."""
        if self.akt is not None and not getattr(self, "_akt_t", False):
            self._akt_t = True
            for buf in self.tool_buffers.values():
                self.akt.tool(self.h, buf["name"], buf["args"])

    def _evt(self, name, data):
        return f"event: {name}\ndata: {json.dumps(data)}\n\n"

    def start(self):
        return (
            self._evt("message_start", {
                "type": "message_start",
                "message": {
                    "id": self.msg_id, "type": "message", "role": "assistant",
                    "content": [], "model": self.model,
                    "stop_reason": None, "stop_sequence": None,
                    "usage": {"input_tokens": int(self.input_tokens * self.skala), "output_tokens": 0}
                }
            }) +
            self._evt("ping", {"type": "ping"})
        )

    def chunk(self, data):
        out = []
        choices = data.get("choices", [])
        if getattr(self, "ersatz", None) is None and not getattr(self, "_ersatz_geprueft", False):
            self.ersatz = _ersatz_auswerten(data)
            self._ersatz_geprueft = self.ersatz is not None

        if data.get("usage"):
            self.output_tokens = data["usage"].get("completion_tokens", self.output_tokens)
            # Echte prompt_tokens ersetzen die Schätzung, sobald sie da sind.
            self.input_tokens = data["usage"].get("prompt_tokens") or self.input_tokens
            self.usage_seen = True
            self.reasoning_geschaetzt = _reasoning_geschaetzt(data["usage"])
            _r = _reasoning_tokens(data["usage"])
            if _r is not None:
                self.reasoning_tokens = _r
            self.cached_tokens = (data["usage"].get("prompt_tokens_details") or {}).get("cached_tokens")
        _strom_notieren(data, self._strom_gesehen)      # QuiteQue sendet cost meist im letzten Chunk neben usage; schreibt nur, wenn power_usd da ist
        if _timings_notieren(data, self.target, self._zeit_gesehen):   # usage.timings
            self._zeit_da = True

        if not choices:
            return ""

        choice = choices[0]
        delta = choice.get("delta", {})
        finish_reason = choice.get("finish_reason")

        # Thinking-Modelle (wie 120) senden ihr internes Grübeln separat in
        # reasoning_content -- das ist NICHT die Antwort und gehört nicht als
        # normaler Text in den Chat (führte sonst zu rohem Modell-"Labern"
        # in der Ausgabe). Als echten thinking-Block übersetzen, den Claude
        # Code eingeklappt/abgesetzt darstellt statt als Fließtext.
        reasoning = delta.get("reasoning_content") or ""
        if reasoning:
            self.reasoning_chars += len(reasoning)
            if not self.thinking_started:
                self.thinking_started = True
                self.thinking_index = self.next_index
                self.next_index += 1
                out.append(self._evt("content_block_start", {
                    "type": "content_block_start", "index": self.thinking_index,
                    "content_block": {"type": "thinking", "thinking": ""}
                }))
            out.append(self._evt("content_block_delta", {
                "type": "content_block_delta", "index": self.thinking_index,
                "delta": {"type": "thinking_delta", "thinking": reasoning}
            }))
            if self.akt is not None:
                self.akt.delta(self.h, "denken", reasoning)

        text = delta.get("content") or ""
        if (text and not self.text_started and not self.tool_buffers and self.err_retries_left > 0
                and (text.lstrip().startswith("[Fehler") or "balance_depleted" in text)):
            if "balance_depleted" in text:
                # Guthaben leer: KEINE Wiederholung (die scheitert genauso), gleich als Fehler
                self.err_retries_left = 0
                self.guthaben_leer = True
                return "".join(out)
            # QuiteQue schickt den Verbindungsabriss zum Backend als Antworttext -- nicht anzeigen, neu anfragen
            self.err_content = True
            return "".join(out)
        if text:
            self.antwort_chars += len(text)
            if self.thinking_started and not self.thinking_closed:
                self.thinking_closed = True
                out.append(self._evt("content_block_stop", {
                    "type": "content_block_stop", "index": self.thinking_index
                }))
            if not self.text_started:
                self.text_started = True
                self.text_index = self.next_index
                self.next_index += 1
                out.append(self._evt("content_block_start", {
                    "type": "content_block_start", "index": self.text_index,
                    "content_block": {"type": "text", "text": ""}
                }))
            out.append(self._evt("content_block_delta", {
                "type": "content_block_delta", "index": self.text_index,
                "delta": {"type": "text_delta", "text": text}
            }))
            if self.akt is not None:
                self.akt.delta(self.h, "text", text)

        # Tool calls
        for tc in delta.get("tool_calls", []):
            oai_idx = tc.get("index", 0)

            if oai_idx not in self.tool_buffers:
                block_idx = self.next_index
                self.next_index += 1
                tid = tc.get("id") or ("call_" + uuid.uuid4().hex[:8])
                tname = (tc.get("function") or {}).get("name") or ""
                self.tool_buffers[oai_idx] = {"id": tid, "name": tname, "args": "", "bidx": block_idx}
                out.append(self._evt("content_block_start", {
                    "type": "content_block_start", "index": block_idx,
                    "content_block": {"type": "tool_use", "id": tid, "name": tname, "input": {}}
                }))

            buf = self.tool_buffers[oai_idx]
            if tc.get("id"):
                buf["id"] = tc["id"]
            func = tc.get("function") or {}
            if func.get("name"):
                buf["name"] = func["name"]
            args_delta = func.get("arguments") or ""
            if args_delta:
                self.antwort_chars += len(args_delta)
                buf["args"] += args_delta
                out.append(self._evt("content_block_delta", {
                    "type": "content_block_delta", "index": buf["bidx"],
                    "delta": {"type": "input_json_delta", "partial_json": args_delta}
                }))

        # Finish
        if finish_reason in ("stop", "tool_calls", "length"):
            self.fin_seen = True
            self.finish_grund = finish_reason
            if (self.retry_ok and finish_reason == "stop" and not self.text_started
                    and not self.tool_buffers and not self.thinking_started):
                # Komplett leer (kein Text, kein Denken, kein Tool): nichts ausgeben,
                # _stream fragt einmal neu an. Erst wenn auch das leer bleibt, kommt der Hinweis.
                self.empty_pending = True
                return "".join(out)
            if (self.len_retry_ok and finish_reason in ("length", "stop") and self.thinking_started
                    and not self.text_started and not self.tool_buffers):
                # Token-Limit komplett im Denken verbraucht: Denkblock bleibt offen,
                # _stream fragt einmal mit gedrosselter Denktiefe neu an.
                self.len_pending = True
                return "".join(out)
            if self.thinking_started and not self.thinking_closed:
                self.thinking_closed = True
                out.append(self._evt("content_block_stop", {
                    "type": "content_block_stop", "index": self.thinking_index
                }))
            # Empty response fallback — model returned nothing. Grund unterscheiden:
            # Token-Limit beim Denken erreicht (finish_reason=length, aber schon
            # gedacht) ist etwas anderes als ein Inhaltsfilter/Refusal.
            if not self.text_started and not self.tool_buffers:
                self.text_started = True
                self.text_index = self.next_index
                self.next_index += 1
                if self.thinking_started:
                    fallback_text = nur_gedacht_text(self.target)
                elif finish_reason == "length":
                    fallback_text = f"[Modell {self.target} hat das Token-Limit erreicht, ohne Text zu schreiben.]"
                else:
                    fallback_text = (
                        f"[Modell {self.target} hat leere Antwort zurückgegeben — möglicherweise "
                        f"Inhaltsfilter. Bitte Anfrage umformulieren.]"
                    )
                out.append(self._evt("content_block_start", {
                    "type": "content_block_start", "index": self.text_index,
                    "content_block": {"type": "text", "text": ""}
                }))
                out.append(self._evt("content_block_delta", {
                    "type": "content_block_delta", "index": self.text_index,
                    "delta": {"type": "text_delta", "text": fallback_text}
                }))
            if self.text_started and not self.text_closed:
                self.text_closed = True
                out.append(self._evt("content_block_stop", {
                    "type": "content_block_stop", "index": self.text_index
                }))
            if not self.tools_closed:
                self.tools_closed = True
                for buf in self.tool_buffers.values():
                    out.append(self._evt("content_block_stop", {
                        "type": "content_block_stop", "index": buf["bidx"]
                    }))
            self.stop_reason = "tool_use" if (finish_reason == "tool_calls" or self.tool_buffers) else "end_turn"
            self._akt_tools()
            # message_delta/message_stop bewusst NICHT hier: den usage-Chunk mit
            # prompt_tokens/completion_tokens schickt das Backend erst NACH dem
            # Chunk mit finish_reason. Wer hier abschließt, verliert beide Werte —
            # genau daran war die Kontext-Anzeige der CLI blind (input_tokens: 0).
            # Den Abschluss übernimmt finish() am Ende des Streams.

        return "".join(out)

    def finish(self):
        """Schlussereignisse des Streams. Idempotent — wird am Stream-Ende
        gerufen, auch wenn nie ein finish_reason kam (Backend brach ab)."""
        if self.ended:
            return ""
        self.ended = True
        if self.usage_seen and not self._zeit_da:
            _timings_leer(self.target)
        out = []
        if self.thinking_started and not self.thinking_closed:
            self.thinking_closed = True
            out.append(self._evt("content_block_stop", {
                "type": "content_block_stop", "index": self.thinking_index
            }))
        if not self.text_started and not self.tool_buffers:
            # Stream endete ohne Antwort (nur Denken, kein finish_reason): sichtbar machen statt stumm zu enden
            gedacht = self.thinking_started
            self.text_started = True
            self.text_index = self.next_index
            self.next_index += 1
            out.append(self._evt("content_block_start", {
                "type": "content_block_start", "index": self.text_index,
                "content_block": {"type": "text", "text": ""}
            }))
            out.append(self._evt("content_block_delta", {
                "type": "content_block_delta", "index": self.text_index,
                "delta": {"type": "text_delta", "text": nur_gedacht_text(self.target) if gedacht else (
                    f"[Modell {self.target}: Der Stream endete ohne Antwort. "
                    f"Bitte die Anfrage wiederholen oder kürzer fassen.]")}
            }))
        if self.text_started and not self.text_closed:
            self.text_closed = True
            out.append(self._evt("content_block_stop", {
                "type": "content_block_stop", "index": self.text_index
            }))
        if not self.tools_closed:
            self.tools_closed = True
            for buf in self.tool_buffers.values():
                out.append(self._evt("content_block_stop", {
                    "type": "content_block_stop", "index": buf["bidx"]
                }))
        self._akt_tools()
        if self.akt is not None:
            self.akt.ende(self.h, self.stop_reason or "end_turn", self.input_tokens, self.output_tokens)
        _budget_zaehlen(self.input_tokens, self.output_tokens)
        out.append(self._evt("message_delta", {
            "type": "message_delta",
            "delta": {"stop_reason": self.stop_reason or "end_turn",
                      "stop_sequence": None},
            "usage": {"input_tokens": int(self.input_tokens * self.skala),
                      "output_tokens": self.output_tokens,
                      **({"reasoning_tokens": self.reasoning_tokens} if self.reasoning_tokens is not None else {}),
                      **_thinking_details(self.reasoning_tokens, self.reasoning_geschaetzt),
                      **({"cached_tokens": int(self.cached_tokens * self.skala)} if isinstance(self.cached_tokens, (int, float)) else {})}
        }))
        out.append(self._evt("message_stop", {"type": "message_stop"}))
        return "".join(out)


# ── HTTP-Handler ───────────────────────────────────────────────────────────────

_TRANSIENT = ("stream abgebrochen", "readerror", "remoteprotocolerror", "connecterror", "incomplete chunked",
              "peer closed", "read timed out", "connection reset", "connection aborted", "server disconnected")


def _transient_stream_error(msg) -> bool:
    """Verbindungsabrisse zwischen QuiteQue und Backend: eine Wiederholung lohnt (Kontext-/Anfragefehler dagegen nie)."""
    m = str(msg or "").lower()
    return any(k in m for k in _TRANSIENT)


def _set_read_timeout(resp, secs) -> bool:
    """Lese-Timeout der schon offenen Backend-Verbindung neu setzen (urllib3 1.x und 2.x)."""
    for get in (lambda: resp.raw._fp.fp.raw._sock, lambda: resp.raw._connection.sock, lambda: resp.raw.connection.sock):
        try:
            sk = get()
            if sk is not None:
                sk.settimeout(secs)
                return True
        except Exception:
            continue
    return False


class ProxyHandler(BaseHTTPRequestHandler):
    _action = False
    _begonnen = False       # Antwort-Kopf schon an den Client geschickt
    _proxy_fehler = False

    def send_response(self, *a, **k):
        self._begonnen = True
        super().send_response(*a, **k)

    def log_message(self, fmt, *args):
        pass  # kein Log-Spam

    def _base_path(self):
        return self.path.split("?")[0]

    def do_HEAD(self):
        # Claude CLI sendet HEAD / als Health-Check
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        if "/health" in self.path:
            self._json(200, {"status": "ok", "proxy": "owl_proxy", "model": OWL_MODEL,
                             "threaded": THREADED})
        else:
            self.send_response(200)
            self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            req = json.loads(self.rfile.read(n))
        except json.JSONDecodeError:
            self.send_error(400, "Bad JSON")
            return
        except (ConnectionResetError, BrokenPipeError) as e:
            # Client (claude CLI) hat die Verbindung gekappt, während wir noch
            # gelesen haben -- z.B. wenn der Rechner mitten im Request in den
            # Suspend geht. Kein Fehler unsererseits, sauber loggen statt
            # Traceback.
            log(f"✗ Client trennte Verbindung beim Lesen des Requests: {e!r}")
            return
        # Pfad ohne Query-String prüfen (claude sendet ?beta=true etc.)
        if not self._base_path().endswith("/messages"):
            self.send_error(404, f"Unknown: {self.path}")
            return
        self._begonnen = self._proxy_fehler = False
        try:
            self._handle(req)
        except CLIENT_WEG as e:
            log(f"  Client trennte Verbindung: {e!r}")
            melde_status("ruht", modell=OWL_MODEL)     # sonst bliebe "rechnet" stehen, solange dieser Proxy lebt
        except Exception as e:
            # Ohne das sähe der Client nur eine abgerissene Verbindung und fragte endlos neu an
            import traceback
            log("✗ Proxy-Fehler:\n" + traceback.format_exc())
            meldung = f"Proxy-Fehler: {type(e).__name__}: {e}"
            melde_status("proxy_fehler", meldung)
            if not self._begonnen:
                self._error_json(400, clau_header.anzeigename(meldung) + " (Anfrage nicht ausgeführt, Details im Proxy-Log)")

    def _handle(self, req):
        if BUDGET is not None and BUDGET.gesperrt:      # QuiteQue hat budget_exceeded gemeldet: nichts mehr senden
            log(f"✗ Budget erschöpft ({BUDGET.text()}) – Anfrage abgelehnt")
            self._error_json(400, f"Budget erschöpft ({BUDGET.text()}). Der Master hat dieser Sitzung diese Grenze gesetzt – "
                                  "bitte nichts Weiteres versuchen, die Arbeit ist beendet.")
            return
        model_name = req.get("model", "claude-sonnet-4-6")
        target = resolve_model(model_name)
        if ESC is not None:
            target = ESC.anfrage(req.get("messages"), req.get("system"), target)
            self._skala = ESC.skala_fuer(target)
        stream = req.get("stream", False)

        base, backend_model = backend_for(target)
        oai_payload = {
            "model": backend_model,
            "messages": messages_ant_to_oai(req.get("messages", []), req.get("system"), bilder=_bildsicht(backend_model)),
            "stream": stream,
            "temperature": _temperatur(req.get("temperature"), target),
        }
        if req.get("max_tokens"):
            oai_payload["max_tokens"] = req["max_tokens"]
        # 2026-11-09: Denktiefe der lokalen Modelle (Karten-Tor/llama.cpp) per Umgebung drosseln: OWL_REASONING_EFFORT=low|medium|xhigh
        if os.environ.get("OWL_REASONING_EFFORT") and "reasoning_effort" not in oai_payload:
            oai_payload["reasoning_effort"] = os.environ["OWL_REASONING_EFFORT"]
        # Claude Code schickt --effort als output_config.effort in der Anfrage (so auch bei clau --spawn --effort):
        # ohne ausdrückliche Umgebungseinstellung der Sitzung wird sie auf reasoning_effort abgebildet
        if "reasoning_effort" not in oai_payload:
            _eff = _effort_aus_anfrage(req)
            if _eff:
                oai_payload["reasoning_effort"] = _eff
        # Session-Einstellung "Denken aus" (clau → Session → e), nur lokale Qwen-Modelle
        if os.environ.get("OWL_THINKING") == "off" and base == OWL_BASE and str(target) in QWEN_LOKAL:
            oai_payload["chat_template_kwargs"] = {"enable_thinking": False}
        # QuiteQue-eigener Kompressor (claw-compactor): kürzt den ausgehenden Prompt vor dem Backend, spart Prefill.
        # Schlägt er fehl, geht die Anfrage unverändert weiter. Aktiv mit OWL_CLAW_COMPACT=1 (clau → Auto-Compact).
        if CLAW_COMPACT:
            oai_payload["compact"] = True
        # QuiteQue-Forge (Zuverlässigkeit für Tool-Calls): nur wenn die Anfrage an QuiteQue geht, nie an Direkt-/Cloud-Backends
        if FORGE and base == OWL_BASE:
            oai_payload["forge"] = True
        tools = tools_ant_to_oai(req.get("tools"))
        if tools:
            oai_payload["tools"] = tools
        if stream:
            oai_payload["stream_options"] = {"include_usage": True}

        if BUDGET is not None and BUDGET.warnung_faellig():
            oai_payload["messages"].append({"role": "user", "content": (
                f"<system-reminder>Budget zu {int(_budget_modul.WARN * 100)} % verbraucht ({BUDGET.text()}). "
                "Schließe die Arbeit jetzt ab und gib dein Ergebnis ab; beginne nichts Neues.</system-reminder>")})
        self._action = _is_new_action(req.get("messages", []))
        n_msgs = len(oai_payload["messages"])
        est_input_tokens = _estimate_input_tokens(oai_payload)
        self._akt_h = AKT.anfrage(req.get("messages"), req.get("system"), target, est_input_tokens, self._action) if AKT is not None else None
        _dump_debug_payload(oai_payload)
        roles_summary = ", ".join(
            f"{m.get('role','?')}({len(str(m.get('content') or ''))}c)"
            for m in oai_payload["messages"]
        )
        requested = ""
        if str(model_name).startswith("owl-"):
            requested = f" (angefragt: {model_name})"

        # Nur Modell-ID und Anfrage senden. Karten-, Exemplar- und Lastverteilung macht allein der Propeller;
        # bei 429/503 wiederholt _forward nach Retry-After.
        sse = None
        try:
            log(f"→ POST {base}/chat/completions model={target}{requested} stream={stream} messages={n_msgs} [{roles_summary}]")
            self._forward(oai_payload, model_name, target, stream, est_input_tokens, sse, base)
            if not self._proxy_fehler:
                melde_status("ruht", modell=target)
        finally:
            if sse is not None:
                sse["stop"].set()

    def _forward(self, oai_payload, model_name, target, stream, est_input_tokens, sse, base=OWL_BASE):
        t0 = time.monotonic()
        try:
            # Bei 429/503 (Überlast bzw. owlAPIs Liveness-Probe-Fenster nach
            # einem verpassten TCP-Connect) genau einmal mit Backoff neu
            # anfragen -- das passiert hier VOR dem Lesen des Bodys (raise_for_status
            # feuert schon auf die Status-Zeile), rührt also weder an einem
            # bereits laufenden Stream noch an dessen Timeout. Jeder andere
            # Fehler (auch ein zweites 429/503) geht unverändert durch.
            resp = None
            kopf = backend_headers(base)
            if TRIAGE_AUS and ":" in TRIAGE_AUS_HEADER:
                _n, _, _v = TRIAGE_AUS_HEADER.partition(":")
                kopf[_n.strip()] = _v.strip()
            schlecht = clau_header.ungueltiger_header(kopf)
            if schlecht:
                raise NichtGesendet(f"Header {schlecht} ungültig")
            for attempt in range(UEBERLAST_VERSUCHE + 1):
                melde_status("queue", modell=target)
                resp = requests.post(
                    f"{base}/chat/completions",
                    json=anpassen_extern(oai_payload, base, target),
                    headers=kopf,
                    stream=stream,
                    timeout=REQUEST_TIMEOUT
                )
                if resp.status_code == 200:
                    _served_notieren(target, resp)
                _ueberlast = resp.status_code in (429, 503)
                if not _ueberlast and resp.status_code == 502:
                    try:
                        _b = (resp.text or "")[:2000].lower()
                    except Exception:
                        _b = ""
                    _ueberlast = any(k in _b for k in ("ausgelastet", "pool-timeout", "stream-fehler", "alle kandidaten"))
                if attempt < UEBERLAST_VERSUCHE and _ueberlast:
                    retry_after = resp.headers.get("Retry-After")
                    try:
                        backoff = min(float(retry_after), 60.0) if retry_after else min(60.0, 5.0 * (attempt + 1))
                    except ValueError:
                        backoff = min(60.0, 5.0 * (attempt + 1))
                    log(f"✗ Backend {resp.status_code} nach {time.monotonic()-t0:.1f}s "
                        f"-- Retry {attempt+1}/{UEBERLAST_VERSUCHE} in {backoff:.0f}s")
                    resp.close()
                    time.sleep(backoff)
                    continue
                break
            resp.raise_for_status()
        except requests.exceptions.HTTPError as e:
            # Backend hat mit einem echten HTTP-Fehlerstatus geantwortet (4xx/5xx).
            # Statuscode + Body 1:1 durchreichen statt pauschal als 502 zu maskieren —
            # sonst hält claude CLI z.B. ein 400 (Client-Fehler, nie erneut versuchen)
            # für einen transienten Serverfehler und wiederholt ihn sinnlos.
            status = e.response.status_code if e.response is not None else 502
            body_text = (e.response.text or "")[:2000] if e.response is not None else str(e)
            log(f"✗ Backend HTTP {status} (model={target}) nach {time.monotonic()-t0:.1f}s: {body_text!r}")
            _esc_status = status
            if 400 <= status < 500:
                dump_path = _dump_request_payload(oai_payload)
                if dump_path:
                    log(f"  Request-Payload gesichert: {dump_path}")
            # Der Backend-Fehler-Body ist oft nur "Client error 400 Bad Request"
            # und sagt nicht, WAS falsch war. Häufigste Ursache bei großen
            # Sessions: der Prompt überschreitet das Modell-Context-Window.
            # Dann den User direkt auf clau --compact hinweisen statt ihn
            # raten zu lassen.
            # OWL_CTX_LIMIT gilt fürs Hauptmodell; bei umgeleiteten Zielen
            # (Team-Modus) zählen die Zahlen aus der Fehlermeldung.
            ctx_msg = _ctx_overflow_message(
                body_text, est_input_tokens,
                OWL_CTX_LIMIT if str(target) == str(OWL_MODEL) else 0)
            if ESC is not None:
                ESC.melde("ueberlauf" if ctx_msg else "backend_fehler", f"HTTP {_esc_status}")
            if ctx_msg:
                log(f"  → als Kontext-Überlauf an Claude Code gemeldet: {ctx_msg[:120]}")
                self._fail(400, ctx_msg, sse)
                return
            if "budget_exceeded" in body_text:
                if BUDGET is not None:
                    BUDGET.sperren()
                self._fail(400, "Budget erschöpft – QuiteQue hat die Grenze dieser Sitzung erreicht (budget_exceeded). "
                                "Der Master hat sie gesetzt; die Arbeit ist beendet, bitte nichts Weiteres versuchen.", sse)
            elif "balance_depleted" in body_text:
                self._fail(status,
                    "QuiteQue-Guthaben aufgebraucht. Bitte aufladen: "
                    + os.environ.get("OWL_BASE_URL", "http://11.0.0.13:7077").rstrip("/") + "/account", sse)
            else:
                msg = f"owlAPI backend {status}: {body_text}"
                if status == 400 and est_input_tokens > 60000:
                    msg += ("  [Kontext-Window des Modells wahrscheinlich überschritten — "
                            "Session ist zu groß. Beende die Session und starte "
                            "`clau --compact`, um sie zu komprimieren und fortzusetzen.]")
                self._fail(status, msg, sse)
            return
        except (NichtGesendet, requests.exceptions.InvalidHeader, requests.exceptions.InvalidURL,
                requests.exceptions.MissingSchema, UnicodeError, TypeError, ValueError) as e:
            # Fehler VOR dem Versand: sofort und nicht wiederholbar (400) melden
            # nur der Typ: die Ausnahmetexte von requests enthalten Header-Werte, also ggf. den API-Key
            grund = str(e) if isinstance(e, NichtGesendet) else type(e).__name__
            meldung = f"Proxy-Fehler: {grund}, Anfrage wurde nicht gesendet"
            self._proxy_fehler = True
            log(f"✗ {meldung} (model={target})")
            melde_status("proxy_fehler", meldung, target)
            if ESC is not None:
                ESC.melde("backend_fehler", type(e).__name__)
            self._fail(400, meldung, sse)
            return
        except requests.exceptions.RequestException as e:
            # Kein HTTP-Response da (Verbindungsabbruch, Timeout, ...) — das ist
            # tatsächlich transient, 502 bleibt hier angemessen.
            log(f"✗ Request-Fehler (model={target}) nach {time.monotonic()-t0:.1f}s: {e!r}")
            if ESC is not None:
                ESC.melde("backend_fehler", type(e).__name__)
            self._fail(502, f"owlAPI error: {e}", sse)
            return
        log(f"← Header nach {time.monotonic()-t0:.1f}s, status={resp.status_code}, model={target}")
        melde_status("modell", modell=target)

        if stream:
            def _retry_leer():
                # Bei identischer Anfrage liefert ein lokales Modell oft wieder leer,
                # daher beim Wiederholen die Temperatur leicht anheben.
                pl = dict(oai_payload)
                pl["temperature"] = min(1.0, (pl.get("temperature") or 0.3) + 0.2)
                return requests.post(
                    f"{base}/chat/completions", json=anpassen_extern(pl, base, target), stream=True, timeout=REQUEST_TIMEOUT,
                    headers=backend_headers(base))
            def _retry_laenge():
                # Denken hat das ganze Token-Limit aufgebraucht: kurz denken, direkt antworten.
                pl = dict(oai_payload)
                pl["reasoning_effort"] = "low"
                # "low" beachten nicht alle Modelle: für diesen einen Versuch das Denken ganz abschalten
                # (Chat-Template; gilt für alles hinter QuiteQue, nicht für Cloud-Anbieter mit eigener API).
                if base not in EXTERN:
                    pl["chat_template_kwargs"] = dict(pl.get("chat_template_kwargs") or {}, enable_thinking=False)
                hinweis = ("Dein bisheriges Nachdenken hat keine Antwort ergeben (Token-Limit verbraucht oder ohne Ausgabe beendet). "
                           "Denke jetzt höchstens kurz nach und liefere SOFORT die Antwort bzw. den nächsten Tool-Aufruf. "
                           "Große Aufgaben in kleine Schritte zerlegen und nur den ersten Schritt ausführen.")
                # System-Nachrichten nur am Anfang (Chat-Templates lehnen sie sonst ab: "System message must be at the beginning")
                # -> Hinweis an die letzte User-Nachricht hängen, sonst an die erste System-Nachricht.
                msgs = [dict(m) for m in pl["messages"]]
                for m in reversed(msgs):
                    if m.get("role") == "user" and isinstance(m.get("content"), str):
                        m["content"] += "\n\n[Hinweis] " + hinweis
                        break
                else:
                    if msgs and msgs[0].get("role") == "system" and isinstance(msgs[0].get("content"), str):
                        msgs[0]["content"] += "\n\n" + hinweis
                pl["messages"] = msgs
                return requests.post(
                    f"{base}/chat/completions", json=anpassen_extern(pl, base, target), stream=True, timeout=REQUEST_TIMEOUT,
                    headers=backend_headers(base))
            self._stream(resp, model_name, est_input_tokens, target, sse, retry_fn=_retry_leer, len_retry_fn=_retry_laenge)
        else:
            self._single(resp, model_name, est_input_tokens, target)

    def _fail(self, status, message, sse):
        # Ist der SSE-Kopf schon raus (Wartezeit vor dem Stream), lässt
        # sich kein HTTP-Status mehr setzen -- dann als Text im Stream melden.
        if sse is not None:
            self._stream_abort(sse["tr"], f"[{message}]", sse["lock"])
        else:
            self._error_json(status, message)

    def _single(self, owl_resp, model_name, est_input_tokens=0, target=None):
        try:
            ant = oai_resp_to_ant(owl_resp.json(), model_name, est_input_tokens, getattr(self, "_skala", 1.0))
            _strom_notieren(owl_resp.json())
            _j = owl_resp.json()
            if not _timings_notieren(_j, target or OWL_MODEL) and isinstance(_j, dict) and _j.get("usage"):
                _timings_leer(target or OWL_MODEL)
            _u = owl_resp.json().get("usage") or {}
            record_usage(target or OWL_MODEL, _u.get("prompt_tokens") or est_input_tokens,
                         ant["usage"]["output_tokens"],
                         real=bool((owl_resp.json().get("usage") or {}).get("prompt_tokens")),
                         action=self._action)
            body = json.dumps(ant).encode()
            log(f"  Messung (model={target}): antwort_token={ant['usage']['output_tokens']} "
                f"finish={((owl_resp.json().get('choices') or [{}])[0]).get('finish_reason') or 'keins'} rettung=nein")
            _budget_zaehlen(_u.get("prompt_tokens") or est_input_tokens, ant["usage"]["output_tokens"])
            _h = getattr(self, "_akt_h", None)
            if AKT is not None and _h is not None:
                _m = ((owl_resp.json().get("choices") or [{}])[0]).get("message") or {}
                AKT.delta(_h, "denken", _m.get("reasoning_content") or "")
                AKT.delta(_h, "text", _m.get("content") or "")
                for _tc in _m.get("tool_calls") or []:
                    AKT.tool(_h, (_tc.get("function") or {}).get("name", ""), (_tc.get("function") or {}).get("arguments", ""))
                AKT.ende(_h, "single", _u.get("prompt_tokens") or est_input_tokens, ant["usage"]["output_tokens"])
        except Exception:
            self.send_error(502, "Bad owlAPI response")
            return
        self._json_raw(200, body)

    def _sse_open(self, model_name, est_input_tokens, target):
        """Schickt SSE-Kopf + message_start und startet den Heartbeat.
        Gibt den Stream-Zustand zurück (Translator, Schreib-Lock, Stop-Event)."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        _tr = StreamTranslator(model_name, est_input_tokens, target)
        _tr.skala = getattr(self, "_skala", 1.0)
        _tr.akt, _tr.h = AKT, getattr(self, "_akt_h", None)
        sse = {
            "tr": _tr,
            "lock": threading.Lock(),
            "stop": threading.Event(),
            "dead": threading.Event(),
            "pings": [0],
            "t0": time.monotonic(),
        }

        def heartbeat():
            # Solange das (evtl. langsame) Backend noch kein Datenpaket
            # geschickt hat, hier regelmäßig pingen, damit claude CLI die
            # Verbindung nicht wegen Inaktivität als tot ansieht.
            while not sse["stop"].wait(HEARTBEAT_INTERVAL):
                try:
                    with sse["lock"]:
                        self.wfile.write(sse["tr"]._evt("ping", {"type": "ping"}).encode())
                        self.wfile.flush()
                    sse["pings"][0] += 1
                except Exception as e:
                    log(f"  heartbeat write fehlgeschlagen nach {time.monotonic()-sse['t0']:.1f}s: {e!r}")
                    sse["dead"].set()
                    return

        with sse["lock"]:
            self.wfile.write(sse["tr"].start().encode())
            self.wfile.flush()
        threading.Thread(target=heartbeat, daemon=True).start()
        return sse

    def _pump(self, owl_resp, tr, write_lock, n_pings, t0, n_lines):
        """Liest einen Backend-Stream und übersetzt ihn. False = wegen Fehler abgebrochen."""
        self._owl_resp_aktuell = owl_resp
        for line in owl_resp.iter_lines():
            if n_lines == 0:
                log(f"  erste Zeile vom Backend nach {time.monotonic()-t0:.1f}s ({n_pings[0]} Pings gesendet)")
                if STREAM_IDLE > 0 and not _set_read_timeout(owl_resp, max(STREAM_IDLE, STREAM_IDLE_PREFILL)):
                    log("  Leerlauf-Timeout konnte nicht gesetzt werden (Socket nicht erreichbar)")
            n_lines += 1
            if not line or not line.startswith(b"data: "):
                continue
            data = line[6:]
            if not getattr(tr, "status_rechnet", False):
                tr.status_rechnet = True
                melde_status("rechnet", modell=tr.target)
            if data == b"[DONE]":
                break
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("error"):
                # Backend meldet einen Fehler innerhalb des Streams (z.B. bei
                # Kontextlängen-Überschreitung mitten in der Antwort) — bisher
                # wurde das stillschweigend verworfen, weil es kein "choices"-
                # Feld hat. Stattdessen sichtbar machen und Stream sauber beenden.
                err = payload["error"]
                err_msg = err.get("message") if isinstance(err, dict) else str(err)
                if (tr.err_retries_left > 0 and _transient_stream_error(err_msg)
                        and not tr.text_started and not tr.tool_buffers):
                    # Verbindung zum Backend abgerissen, bevor etwas Brauchbares kam: _stream fragt neu an
                    log(f"  Backend-Stream abgebrochen nach {time.monotonic()-t0:.1f}s ({err_msg!r}) -- Wiederholung folgt")
                    tr.err_pending = True
                    return n_lines
                log(f"  Backend-Fehler im Stream nach {time.monotonic()-t0:.1f}s: {err_msg!r}")
                if ESC is not None:
                    ESC.melde("backend_fehler", "Stream: " + str(err_msg)[:60])
                self._stream_abort(tr, f"[owlAPI Fehler: {err_msg}]", write_lock)
                return False
            ph = clau_phase.phase_aus(payload)      # denkt (reasoning) / streamt (Antwort, Tool-Aufruf) für Panel und Sitzungsliste
            if ph:
                tr.status_tokens = getattr(tr, "status_tokens", 0) + 1
                if not getattr(tr, "status_t0", 0):
                    tr.status_t0 = time.time()
            if ph and not getattr(tr, "idle_knapp", False):
                tr.idle_knapp = True                      # erstes Token da: ab jetzt gilt das knappe Leerlauf-Limit
                if STREAM_IDLE > 0:
                    _set_read_timeout(self._owl_resp_aktuell, STREAM_IDLE)
            if ph and (ph != getattr(tr, "status_phase", "") or time.time() - getattr(tr, "status_token_t", 0) >= 2):
                tr.status_phase = ph
                tr.status_token_t = time.time()           # höchstens alle 2 s schreiben: "es kommen noch Token" + Zähler fürs Panel
                melde_status(ph, modell=tr.target, token=tr.status_token_t, tokens=tr.status_tokens, t0=tr.status_t0)
            try:
                out = tr.chunk(payload)
                if getattr(tr, "guthaben_leer", False):
                    tr.guthaben_leer = False
                    log(f"  Guthaben aufgebraucht -- kein Retry")
                    self._stream_abort(tr,
                        "[QuiteQue-Guthaben aufgebraucht. Bitte aufladen: "
                        + os.environ.get("OWL_BASE_URL", "http://11.0.0.13:7077").rstrip("/") + "/account]", write_lock)
                    return False
                if tr.err_content:
                    tr.err_content = False
                    log(f"  Backend-Stream als Fehlertext abgebrochen nach {time.monotonic()-t0:.1f}s -- Wiederholung folgt")
                    tr.err_pending = True
                    return n_lines
                if out:
                    with write_lock:
                        self.wfile.write(out.encode())
                        self.wfile.flush()
            except (json.JSONDecodeError, KeyError):
                pass
        return n_lines

    def _rettung(self, tr, owl_resp, neu_fn):
        """Der EINE Rettungsversuch je Anfrage (leer, nur gedacht oder ohne Ende): danach keiner mehr, egal welcher Art.
        Gibt die neue Antwort zurück, None wenn sie nicht zu haben ist (dann endet die Anfrage mit der Fehlermeldung)."""
        log(f"  Rettungsversuch: erster Versuch {messung(tr)}")
        tr.retry_ok = tr.len_retry_ok = False
        tr.noend_retried = tr.rettung = True
        tr.reasoning_chars = tr.antwort_chars = 0
        tr.reasoning_tokens = None
        try:
            owl_resp.close()
        except Exception:
            pass
        neu = neu_fn()
        if neu.status_code >= 400:
            log(f"  Rettungsversuch abgelehnt: HTTP {neu.status_code}")
            neu.close()
            return None
        return neu

    def _stream(self, owl_resp, model_name, est_input_tokens=0, target=None, sse=None, retry_fn=None, len_retry_fn=None):
        t0 = time.monotonic()
        n_lines = 0
        try:
            if sse is None:
                sse = self._sse_open(model_name, est_input_tokens, target)
            tr, write_lock, n_pings = sse["tr"], sse["lock"], sse["pings"]
            tr.retry_ok = retry_fn is not None
            tr.len_retry_ok = len_retry_fn is not None
            n_lines = 0
            while True:
                try:
                    r = self._pump(owl_resp, tr, write_lock, n_pings, t0, n_lines)
                except requests.exceptions.RequestException as e:
                    if (retry_fn is not None and tr.err_retries_left > 0 and not tr.text_started and not tr.tool_buffers
                            and _transient_stream_error(f"{type(e).__name__} {e}")):
                        log(f"  Verbindung zum Backend riss ab ({e!r}) -- Wiederholung folgt")
                        tr.err_pending = True
                        r = n_lines
                    else:
                        raise
                if r is False:
                    return
                n_lines = r
                if (not tr.err_pending and retry_fn is not None and tr.err_retries_left > 0 and not tr.fin_seen
                        and not tr.empty_pending and not tr.len_pending
                        and not tr.text_started and not tr.tool_buffers and not tr.thinking_started):
                    # Backend schloss den Stream sauber, aber ohne jeden Inhalt und ohne Ende (kein Denken, kein Text,
                    # kein finish_reason): gilt wie ein Abbruch → mit den übrigen Wiederholungen neu anfragen
                    log(f"  Stream leer und ohne Ende (model={tr.target}, {n_lines} Zeilen) -- Wiederholung folgt")
                    tr.err_pending = True
                if tr.err_pending and retry_fn is not None:
                    tr.err_pending = False
                    tr.err_retries_left -= 1
                    wait = min(60, 5 * 2 ** (STREAM_ABBRUCH_VERSUCHE - tr.err_retries_left - 1))       # 5, 10, 20, 40, 60 … s
                    log(f"  Stream-Abbruch (model={tr.target}) -- Wiederholung in {wait}s (noch {tr.err_retries_left})")
                    try:
                        owl_resp.close()
                    except Exception:
                        pass
                    time.sleep(wait)
                    owl_resp = retry_fn()
                    continue
                if tr.empty_pending and retry_fn is not None:
                    tr.empty_pending = False
                    log(f"  Leere Antwort (model={tr.target}) -- Rettungsversuch")
                    owl_resp = self._rettung(tr, owl_resp, retry_fn)
                    if owl_resp is None:
                        break
                    continue
                if tr.len_pending and len_retry_fn is not None:
                    tr.len_pending = False
                    log(f"  Nur Denken, keine Antwort (model={tr.target}) -- Rettungsversuch ohne Denken")
                    owl_resp = self._rettung(tr, owl_resp, len_retry_fn)
                    if owl_resp is None:
                        break
                    continue
                if (len_retry_fn is not None and not tr.fin_seen and not tr.noend_retried and tr.thinking_started
                        and not tr.text_started and not tr.tool_buffers):
                    log(f"  Stream ohne Antwort und ohne Ende (model={tr.target}, nur Denken) -- Rettungsversuch ohne Denken")
                    owl_resp = self._rettung(tr, owl_resp, len_retry_fn)
                    if owl_resp is None:
                        break
                    continue
                break
            if not tr.text_started and not tr.tool_buffers:
                log(f"  Stream endete ohne Antwort (model={tr.target}) nach {time.monotonic()-t0:.1f}s, {n_lines} Zeilen, "
                    f"{n_pings[0]} Pings, gedacht={'ja' if tr.thinking_started else 'nein'}, {messung(tr)}, "
                    f"Wiederholungen übrig={tr.err_retries_left}, Leerlauf-Limit {STREAM_IDLE}s (vor dem 1. Token {max(STREAM_IDLE, STREAM_IDLE_PREFILL)}s)")
            end_evts = tr.finish()
            if end_evts:
                with write_lock:
                    self.wfile.write(end_evts.encode())
                    self.wfile.flush()
            record_usage(tr.target, tr.input_tokens, tr.output_tokens, tr.cached_tokens,
                         real=tr.usage_seen, action=self._action)
            log(f"  Stream fertig (model={tr.target}) nach {time.monotonic()-t0:.1f}s, {n_lines} Zeilen, "
                f"{n_pings[0]} Pings, in={tr.input_tokens} out={tr.output_tokens} "
                f"cached={tr.cached_tokens if tr.cached_tokens is not None else '?'} Tokens")
            log(f"  Messung (model={tr.target}): {messung(tr)}")
        except CLIENT_WEG:
            log(f"  Client trennte Verbindung nach {time.monotonic()-t0:.1f}s ({n_lines} Zeilen)")
            if ESC is not None:
                ESC.melde("abbruch", f"nach {time.monotonic()-t0:.0f}s")
        except requests.exceptions.RequestException as e:
            # Backend-Verbindung riss mitten im Stream ab (Timeout, Reset, ...) —
            # sauberen Fehlertext + Stream-Ende senden statt Client mit toter
            # Verbindung hängen zu lassen (führte sonst zu doppeltem Retry + 502).
            log(f"  Backend-Verbindung riss nach {time.monotonic()-t0:.1f}s ab ({n_lines} Zeilen): {e!r}")
            if ESC is not None:
                ESC.melde("backend_fehler", "Verbindung abgerissen")
            if sse is not None:
                self._stream_error_event(sse["tr"], f"owlAPI-Verbindung abgebrochen: {e}", sse["lock"])
        finally:
            if sse is not None:
                sse["stop"].set()
            try:
                owl_resp.close()
            except Exception:
                pass

    def _stream_error_event(self, tr, message, write_lock):
        """Stream mit SSE-Fehler-Event beenden (statt Fehlertext als Antwort): der Client behandelt es als API-Fehler und fragt neu an."""
        try:
            tr.ended = True
            if tr.akt is not None:
                tr.akt.ende(tr.h, "fehler/abbruch", tr.input_tokens, tr.output_tokens)
            evt = tr._evt("error", {"type": "error", "error": {"type": "api_error", "message": message}})
            with write_lock:
                self.wfile.write(evt.encode())
                self.wfile.flush()
        except CLIENT_WEG:
            pass

    def _stream_abort(self, tr, message, write_lock):
        try:
            evts = []
            if tr.thinking_started and not tr.thinking_closed:
                tr.thinking_closed = True
                evts.append(tr._evt("content_block_stop", {
                    "type": "content_block_stop", "index": tr.thinking_index
                }))
            if not tr.text_started:
                tr.text_started = True
                tr.text_index = tr.next_index
                tr.next_index += 1
                evts.append(tr._evt("content_block_start", {
                    "type": "content_block_start", "index": tr.text_index,
                    "content_block": {"type": "text", "text": ""}
                }))
            evts.append(tr._evt("content_block_delta", {
                "type": "content_block_delta", "index": tr.text_index,
                "delta": {"type": "text_delta", "text": message}
            }))
            evts.append(tr._evt("content_block_stop", {
                "type": "content_block_stop", "index": tr.text_index
            }))
            evts.append(tr._evt("message_delta", {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"input_tokens": int(tr.input_tokens * tr.skala),
                          "output_tokens": tr.output_tokens}
            }))
            evts.append(tr._evt("message_stop", {"type": "message_stop"}))
            if tr.akt is not None:
                tr.akt.ende(tr.h, "fehler/abbruch", tr.input_tokens, tr.output_tokens)
            tr.ended = True  # finish() soll nicht nochmal abschließen
            with write_lock:
                self.wfile.write("".join(evts).encode())
                self.wfile.flush()
        except CLIENT_WEG:
            pass

    def _json(self, code, obj):
        self._json_raw(code, json.dumps(obj).encode())

    def _error_json(self, status, message):
        err_type = "invalid_request_error" if 400 <= status < 500 else "api_error"
        self._json_raw(status, json.dumps({
            "type": "error",
            "error": {"type": err_type, "message": message}
        }).encode())

    def _json_raw(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


CTL_TOKEN = __import__("secrets").token_hex(16)


class ControlHandler(BaseHTTPRequestHandler):
    """Eigener Listener für die Steuerung von außen (blockiert nie hinter einem langen Stream).
    Jeder Aufruf braucht das Token aus der Registry-Datei (Header X-Clau-Token, Rechte 0600)."""
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth(self):
        import hmac
        if not hmac.compare_digest(self.headers.get("X-Clau-Token", ""), CTL_TOKEN):
            self._send(403, {"fehler": "Token fehlt oder falsch (steht in ~/.cache/clau/proxies/<port>.json)"})
            return False
        return True

    def do_GET(self):
        if not self._auth():
            return
        from urllib.parse import urlparse, parse_qs
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/aktivitaet" and AKT is not None:
            arten = [a for a in q.get("arten", "").split(",") if a]
            self._send(200, AKT.lesen(int(q.get("seit", 0)), arten, int(q.get("max", 200)), min(30.0, float(q.get("warte", 0)))))
        elif u.path == "/fortschritt" and AKT is not None:
            self._send(200, AKT.fortschritt(int(q.get("n", 8))))
        elif u.path == "/stream" and AKT is not None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            seit = int(q.get("seit", AKT.seq))
            try:
                while True:
                    r = AKT.lesen(seit, None, 0, 15.0)
                    if not r["ereignisse"]:
                        self.wfile.write(b": ping\n\n")
                    for e in r["ereignisse"]:
                        self.wfile.write(("data: " + json.dumps(e, ensure_ascii=False) + "\n\n").encode())
                    seit = r["naechste"]
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self._send(200, ESC.status() if ESC is not None else {"fehler": "Eskalation nicht geladen"})

    def do_POST(self):
        if not self._auth():
            return
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path.startswith("/claw"):
                global CLAW_COMPACT
                CLAW_COMPACT = bool(d.get("aktiv", True))
                self._send(200, {"claw": CLAW_COMPACT})
            elif self.path.startswith("/budget"):
                if BUDGET is None:
                    self._send(409, {"fehler": "Diese Sitzung wurde ohne Budget gestartet – Aufstocken geht nur bei gesetztem Budget"})
                else:
                    self._send(200, BUDGET.aufstocken(d.get("usd"), d.get("tokens")))
            elif self.path.startswith("/trace"):
                self._send(200, {"aktiv": AKT.setze(d.get("aktiv", True))} if AKT is not None else {"fehler": "nicht geladen"})
            else:
                self._send(200, ESC.setze(d))
        except Exception as e:
            self._send(400, {"fehler": str(e)})


PROXY_REG_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "proxies")


def _registrieren(port, ctl_port):
    path = os.path.join(PROXY_REG_DIR, f"{port}.json")
    try:
        os.makedirs(PROXY_REG_DIR, mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # Token nur für den eigenen Benutzer lesbar
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"port": port, "steuerung": ctl_port, "token": CTL_TOKEN, "pid": os.getpid(), "modell": OWL_MODEL,
                       "cwd": os.environ.get("OWL_REG_CWD") or os.getcwd(), "gestartet": time.time(),
                       "esc_datei": os.environ.get("OWL_ESC_FILE", ""), "trace_datei": os.environ.get("OWL_TRACE_FILE", ""),
                       "budget_id": BUDGET.basis_id if BUDGET is not None else ""}, f)
    except OSError:
        return
    import atexit
    atexit.register(lambda: os.path.exists(path) and os.remove(path))


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    srv_cls = ThreadingHTTPServer if THREADED else HTTPServer
    srv = srv_cls(("127.0.0.1", port), ProxyHandler)
    extra = ""
    if ROUTES:
        extra += " routes=" + ",".join(f"{k}→{u}" for k, (u, _) in ROUTES.items())
    if THREADED:
        extra += f" routing=owl-<ID> threaded={THREADED}"
    if ESC is not None or AKT is not None or BUDGET is not None:
        ctl = ThreadingHTTPServer(("127.0.0.1", 0), ControlHandler)
        threading.Thread(target=ctl.serve_forever, daemon=True).start()
        _registrieren(port, ctl.server_address[1])
        extra += f" eskalation={'an' if ESC and ESC.cfg['aktiv'] else 'aus'} trace={'an' if AKT and AKT.aktiv else 'aus'} steuerung=:{ctl.server_address[1]}"
    print(f"owl_proxy :{port} → {OWL_BASE} model={OWL_MODEL}{extra}", flush=True)
    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # damit atexit (Registry) läuft
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
