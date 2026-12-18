#!/usr/bin/env python3
"""clau_phase.py — Phase der laufenden Modellanfrage je Sitzung: queue · prefill · denkt · streamt · ruht.

Der Proxy (owl_proxy.py) schreibt je Sitzung <usage>/<sid>.status.json mit dem Zustand
  queue/modell (Anfrage gesendet, noch kein Token) · rechnet (erste Zeile da) · denkt (reasoning_content) · streamt (content/tool_calls) · ruht
Warten und Prefill sind vom Client aus nicht zu trennen (QuiteQue schickt Header erst mit dem ersten Token). Näherung über QuiteQue /queue:
Pool-Kapazität/aktive Anfragen minus Sitzungen, die schon Token liefern = Anfragen, die zugelassen sind und noch rechnen (Prefill); die ältesten
wartenden Anfragen des Modells gelten als Prefill, die übrigen als Queue. Ohne /queue bleibt es bei "wartet".
"""
import json, os, re, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clau_conf  # noqa: E402

USAGE = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "clau", "usage")


def phase_aus(payload):
    """Phase aus einem Backend-Stream-Stück: 'denkt' (reasoning_content), 'streamt' (content/tool_calls), sonst ''."""
    try:
        d = (payload.get("choices") or [{}])[0].get("delta") or {}
    except AttributeError:
        return ""
    if d.get("content") or d.get("tool_calls"):
        return "streamt"
    if d.get("reasoning_content"):
        return "denkt"
    return ""


def _lebt(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def alle_status(ordner=None):
    """{sid: status-dict} aller Sitzungen mit lebendem Proxy."""
    ordner = ordner or USAGE
    aus = {}
    try:
        namen = os.listdir(ordner)
    except OSError:
        return aus
    for n in namen:
        if not n.endswith(".status.json"):
            continue
        try:
            d = json.load(open(os.path.join(ordner, n), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if _lebt(d.get("pid")):
            aus[n[:-len(".status.json")]] = d
    return aus


def queue_info(url=None, timeout=1.5):
    """QuiteQue /queue → {'provider_pools': {...}} oder {} wenn nicht erreichbar."""
    url = (url or clau_conf.qq_url()).rstrip("/") + "/queue"
    user = clau_conf.get("CLAU_QQ_USER", "ccclau") or "ccclau"
    kopf = {"X-OwlTrail-User": user, "X-User": user, "X-Agent-Tool": "clau-panel",
            "X-Request-Context": "panel", "X-Project": "clau"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=kopf), timeout=timeout) as r:
            return json.load(r)
    except Exception:
        return {}


def _modell_id(m):
    z = re.findall(r"\d+", str(m or ""))
    return z[-1] if z else ""


def _pool(q, mid):
    for k, v in ((q or {}).get("provider_pools") or {}).items():
        if k.split(":")[-1] == mid and isinstance(v, dict):
            return v
    return None


def phasen(status, q=None, jetzt=None):
    """{sid: (phase, sekunden)} für alle Sitzungen in `status` (Ausgabe von alle_status)."""
    jetzt = jetzt or time.time()
    aus = {}
    liefert = {}       # Modell-ID → Zahl Sitzungen, die schon Token liefern
    wartend = {}       # Modell-ID → [(seit, sid)]
    for sid, d in status.items():
        z, mid = d.get("zustand"), _modell_id(d.get("modell"))
        seit = max(0, int(jetzt - float(d.get("seit", jetzt))))
        if z in ("denkt", "streamt", "rechnet"):
            liefert[mid] = liefert.get(mid, 0) + 1
            aus[sid] = ({"rechnet": "rechnet"}.get(z, z), seit)
        elif z in ("queue", "modell"):
            wartend.setdefault(mid, []).append((float(d.get("seit", jetzt)), sid))
        elif z == "proxy_fehler":
            aus[sid] = ("Fehler", seit)
        else:
            aus[sid] = ("ruht", seit)
    for mid, lst in wartend.items():
        lst.sort()
        pool = _pool(q, mid)
        zugelassen = max(0, int(pool.get("active", 0)) - liefert.get(mid, 0)) if pool else None
        for i, (seit, sid) in enumerate(lst):
            sek = max(0, int(jetzt - seit))
            if zugelassen is None:
                aus[sid] = ("wartet", sek)
            else:
                aus[sid] = ("prefill" if i < zugelassen else "queue", sek)
    return aus


def text(phase, sek):
    return "%s %ds" % (phase, sek) if phase in ("wartet", "queue", "prefill") else phase


def tempo(d, jetzt=None):
    """(Token, Token/s) der laufenden Anfrage aus dem Proxy-Status, sonst (0, 0.0). Token ≈ gestreamte Stücke."""
    try:
        n = int(d.get("tokens") or 0)
        t0, t1 = float(d.get("t0") or 0), float(d.get("token") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0, 0.0
    if d.get("zustand") not in ("denkt", "streamt") or n <= 0:
        return 0, 0.0
    ende = max(t1, t0)
    dauer = max(0.0, ende - t0)
    return n, (n / dauer if dauer >= 2 else 0.0)


def tempo_text(n, rate):
    """" 340T 18/s" (leer, wenn keine Token fließen)."""
    if n <= 0:
        return ""
    z = "%.1fk" % (n / 1000) if n >= 1000 else str(n)
    return " %sT%s" % (z, " %d/s" % round(rate) if rate >= 1 else "")


def main(a):
    if len(a) >= 1 and a[0] == "liste":          # clau_phase.py liste [sid...] → "sid<TAB>phase"
        st = alle_status()
        ph = phasen(st, queue_info())
        for s in (a[1:] or sorted(ph)):
            if s in ph:
                print("%s\t%s" % (s, text(*ph[s])))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
