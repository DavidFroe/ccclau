#!/usr/bin/env python3
"""clau_phase.py: Phase aus Stream-Stücken, Status-Dateien, Queue-/Prefill-Näherung über QuiteQue /queue (Attrappe)."""
import http.server, json, os, sys, tempfile, threading, time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HIER))
import clau_phase as P  # noqa: E402

fehler = []
def pruefe(n, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + n + ((" – " + str(info)) if (info and not ok) else ""))
    if not ok: fehler.append(n)

# 1. Phase aus Stream-Stücken
pruefe("reasoning_content → denkt", P.phase_aus({"choices": [{"delta": {"reasoning_content": "hm"}}]}) == "denkt")
pruefe("content → streamt", P.phase_aus({"choices": [{"delta": {"content": "Hallo"}}]}) == "streamt")
pruefe("tool_calls → streamt", P.phase_aus({"choices": [{"delta": {"tool_calls": [{}]}}]}) == "streamt")
pruefe("nur role → leer", P.phase_aus({"choices": [{"delta": {"role": "assistant"}}]}) == "")
pruefe("kaputt → leer", P.phase_aus({"choices": []}) == "" and P.phase_aus("x") == "")
pruefe("content gewinnt gegen reasoning im selben Stück", P.phase_aus({"choices": [{"delta": {"reasoning_content": "a", "content": "b"}}]}) == "streamt")

# 2. Zuordnung: Modell 141, Kapazität 2, 2 aktiv; A liefert Token → 1 zugelassen (Prefill), älteste Wartende zuerst
jetzt = 1000.0
def st(z, seit, m="141"): return {"zustand": z, "seit": seit, "pid": os.getpid(), "modell": m}
status = {"A": st("denkt", 900), "B": st("queue", 950), "C": st("queue", 970), "D": st("queue", 990), "E": st("ruht", 100), "F": st("streamt", 800, "126")}
q = {"provider_pools": {"propellera:141": {"capacity": 2, "active": 2}, "propellera:126": {"capacity": 1, "active": 1}}}
r = P.phasen(status, q, jetzt)
pruefe("A denkt", r["A"][0] == "denkt")
pruefe("älteste Wartende (B) = prefill", r["B"] == ("prefill", 50), r["B"])
pruefe("C, D = queue", r["C"][0] == "queue" and r["D"][0] == "queue", (r["C"], r["D"]))
pruefe("E ruht", r["E"][0] == "ruht")
pruefe("anderes Modell getrennt gezählt (F streamt)", r["F"][0] == "streamt")
r = P.phasen(status, {}, jetzt)
pruefe("ohne /queue: wartet", r["B"][0] == "wartet" and r["D"][0] == "wartet", r)
r = P.phasen({"X": st("queue", 990)}, {"provider_pools": {"propellera:141": {"capacity": 2, "active": 0}}}, jetzt)
pruefe("Pool frei, aber Anfrage offen: queue", r["X"][0] == "queue", r)
pruefe("Text mit Sekunden", P.text("queue", 12) == "queue 12s" and P.text("denkt", 3) == "denkt")

# 3. Status-Dateien: nur lebende Proxys
d = tempfile.mkdtemp()
json.dump(st("denkt", time.time()), open(os.path.join(d, "live.status.json"), "w"))
tot = st("denkt", time.time()); tot["pid"] = 2 ** 22 + 12345
json.dump(tot, open(os.path.join(d, "tot.status.json"), "w"))
a = P.alle_status(d)
pruefe("nur lebende Proxys", list(a) == ["live"], a)

# 4. /queue per HTTP (Attrappe, prüft Pflicht-Header)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        ok = all(s.headers.get(h) for h in ("X-OwlTrail-User", "X-User", "X-Agent-Tool", "X-Request-Context", "X-Project"))
        s.send_response(200 if ok else 400); s.send_header("Content-Type", "application/json"); s.end_headers()
        s.wfile.write(json.dumps(q if ok else {"detail": "header"}).encode())
    def log_message(*a): pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
got = P.queue_info("http://127.0.0.1:%d" % srv.server_address[1])
pruefe("queue_info sendet alle fünf Header", "propellera:141" in (got.get("provider_pools") or {}), got)
pruefe("queue_info bei totem Server → {}", P.queue_info("http://127.0.0.1:9", timeout=0.5) == {})
srv.shutdown()
print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok"); sys.exit(1 if fehler else 0)
