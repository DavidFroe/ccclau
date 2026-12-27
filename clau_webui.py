#!/usr/bin/env python3
"""clau_webui.py — ccclauwebui: ein Rahmen für Chat (Open WebUI), Git (Gitea) und Wiki (Second Brain).

Läuft unter Linux und Windows, nur Python-Standardbibliothek, Standardport 80. Die Programme werden nicht verändert
oder eingebaut, nur eingebettet; so gibt es bei Updates keine Anpassungen.

  /                 Rahmen mit den Reitern Chat · Git · Wiki
  /wiki/            Wiki des Second Brain (nur Lesen): Seitenliste, Suche, Seiten als Markdown dargestellt
  /api/status       JSON: was läuft, welche Adressen
  Chat: CLAU_WEBUI_CHAT_URL (Open WebUI); Git: CLAU_WEBUI_GIT_URL, sonst die eigene Gitea-Instanz von ccclau
  (gitea_mgr.py, sofern in den Einstellungen eingeschaltet; der Rahmen hält sie am Leben).

  clau_webui.py start|stop|status|run [--port 80] [--host 127.0.0.1]

Sicherheit: bindet nur 127.0.0.1, außer mit --host; jede andere Adresse verlangt ein Passwort (CLAU_WEBUI_PASSWORT,
HTTP-Basic, Benutzer „clau“). Host-Kopfzeile wird geprüft. Das Wiki ist nur lesbar; alles wird HTML-maskiert, Links nur http/https/mailto.
Port unter 1024 braucht unter Linux root oder eine Freigabe — sonst --port 81 o. ä.
Standard aus; `clau --webui on` (Standardport 80) prüft vorher, ob der Port frei ist: belegt → Warnung, ccclauwebui bleibt AUS.
"""
import argparse
import base64
import hmac
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
from clau_plattform import WINDOWS, pid_alive  # noqa: E402

IDENT = "clau-webui"
THEMA_RE = re.compile(r"^[A-Za-z0-9ÄÖÜäöüß_.\- ]{1,120}$")
STANDARD_PORT = 80


def zustand():
    base = os.environ.get("CLAU_WEBUI_STATE")
    if not base:
        if WINDOWS:
            base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "clau", "webui")
        else:
            base = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "clau", "webui")
    os.makedirs(base, exist_ok=True)
    return base


def pid_datei():
    return os.path.join(zustand(), "webui.pid")


# ── Wiki ───────────────────────────────────────────────────────────────────

def wiki_ordner():
    from brain import ordner
    return ordner("wiki")


def seiten():
    d = wiki_ordner()
    try:
        return sorted(n[:-3] for n in os.listdir(d) if n.endswith(".md") and not n.startswith((".", "_")))
    except OSError:
        return []


def seite_lesen(thema):
    if not THEMA_RE.match(thema) or thema.startswith((".", "_")):
        return None
    d = os.path.realpath(wiki_ordner())
    p = os.path.realpath(os.path.join(d, thema + ".md"))
    if not p.startswith(d + os.sep) or not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read(2 * 1024 * 1024)


def _url_ok(u):
    return bool(re.match(r"^(https?://|mailto:)", u, re.I))


def _inline(t, vorhandene):
    t = html.escape(t, quote=True)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?![*\w])", r"<em>\1</em>", t)

    def wl(m):
        ziel = html.unescape(m.group(1)).strip()
        name = ziel.split("|")[0]
        if name in vorhandene:
            return '<a href="/wiki/%s">%s</a>' % (quote(name), html.escape(ziel.split("|")[-1]))
        return html.escape(ziel.split("|")[-1])
    t = re.sub(r"\[\[([^\]]+)\]\]", wl, t)

    def link(m):
        text, url = m.group(1), html.unescape(m.group(2)).strip()
        if _url_ok(url):
            return '<a href="%s" rel="noopener noreferrer" target="_blank">%s</a>' % (html.escape(url, quote=True), text)
        mm = re.match(r"^(?:\./)?([^/#?]+)\.md$", url)
        if mm and mm.group(1) in vorhandene:
            return '<a href="/wiki/%s">%s</a>' % (quote(mm.group(1)), text)
        return text
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)


def markdown(roh, vorhandene):
    """Kleiner, sicherer Markdown-Wandler: alles wird maskiert, keine rohen HTML-Blöcke, keine Skripte."""
    meta = {}
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", roh, re.S)
    if m:
        for z in m.group(1).splitlines():
            if ":" in z:
                k, v = z.split(":", 1)
                meta[k.strip()] = v.strip().strip("\"'")
        roh = roh[m.end():]
    aus, absatz, liste, code = [], [], None, None

    def zu():
        nonlocal absatz, liste
        if absatz:
            aus.append("<p>%s</p>" % _inline(" ".join(absatz), vorhandene))
            absatz = []
        if liste:
            aus.append("</%s>" % liste)
            liste = None
    for z in roh.splitlines():
        if code is not None:
            if z.strip().startswith("```"):
                aus.append("<pre><code>%s</code></pre>" % html.escape("\n".join(code)))
                code = None
            else:
                code.append(z)
            continue
        if z.strip().startswith("```"):
            zu()
            code = []
            continue
        h = re.match(r"^(#{1,6})\s+(.*)$", z)
        if h:
            zu()
            aus.append("<h%d>%s</h%d>" % (len(h.group(1)), _inline(h.group(2), vorhandene), len(h.group(1))))
            continue
        li = re.match(r"^\s*([-*]|\d+\.)\s+(.*)$", z)
        if li:
            art = "ol" if li.group(1)[0].isdigit() else "ul"
            if absatz:
                zu()
            if liste != art:
                if liste:
                    aus.append("</%s>" % liste)
                aus.append("<%s>" % art)
                liste = art
            aus.append("<li>%s</li>" % _inline(li.group(2), vorhandene))
            continue
        if re.match(r"^\s*(-{3,}|\*{3,})\s*$", z):
            zu()
            aus.append("<hr>")
            continue
        bq = re.match(r"^>\s?(.*)$", z)
        if bq:
            zu()
            aus.append("<blockquote>%s</blockquote>" % _inline(bq.group(1), vorhandene))
            continue
        if not z.strip():
            zu()
            continue
        if liste:
            zu()
        absatz.append(z.strip())
    if code is not None:
        aus.append("<pre><code>%s</code></pre>" % html.escape("\n".join(code)))
    zu()
    return "\n".join(aus), meta


CSS = ("body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#222;background:#fff}"
       "header{display:flex;gap:.25rem;align-items:center;padding:.4rem .8rem;background:#1f2937}"
       "header a{color:#e5e7eb;text-decoration:none;padding:.35rem .8rem;border-radius:.4rem}"
       "header a:hover,header a:focus{background:#374151}header b{color:#fff;margin-right:1rem}"
       "header .r{margin-left:auto;font-size:.85rem}iframe{border:0;width:100%;height:calc(100vh - 3rem)}"
       "main{max-width:60rem;margin:1rem auto;padding:0 1rem}pre{background:#f3f4f6;padding:.6rem;overflow:auto}"
       "code{background:#f3f4f6;padding:0 .2rem}blockquote{border-left:4px solid #d1d5db;margin:0;padding-left:1rem;color:#555}"
       "input[type=search]{padding:.4rem;width:60%}.meta{color:#666;font-size:.85rem}li{margin:.15rem 0}")


def seite(titel, innen, csp_extra=""):
    return ("<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>%s</title><style>%s</style></head><body>%s</body></html>" % (html.escape(titel), CSS, innen))


# ── Server ─────────────────────────────────────────────────────────────────

def _origin(url):
    u = urlparse(url or "")
    return "%s://%s" % (u.scheme, u.netloc) if u.scheme in ("http", "https") and u.netloc else ""


class Handler(BaseHTTPRequestHandler):
    server_version = "ccclauwebui/1.0"

    def log_message(self, *a):
        pass

    def _senden(self, code, body, typ="text/html; charset=utf-8", csp=None, extra=None):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp or "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def _host_ok(self):
        h = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        ok = {"127.0.0.1", "localhost", "::1", self.server.server_address[0].lower()}
        ok |= {x.strip().lower() for x in (os.environ.get("CLAU_WEBUI_HOSTS") or "").split(",") if x.strip()}
        return h in ok or self.server.server_address[0] in ("0.0.0.0", "::")

    def _auth_ok(self):
        pw = self.server.passwort
        if not pw:
            return True
        a = self.headers.get("Authorization", "")
        if not a.startswith("Basic "):
            return False
        try:
            benutzer, _, kennwort = base64.b64decode(a[6:]).decode("utf-8", "replace").partition(":")
        except ValueError:
            return False
        return hmac.compare_digest(benutzer, "clau") and hmac.compare_digest(kennwort, pw)

    def do_GET(self):
        if not self._host_ok():
            return self._senden(403, "Host nicht erlaubt", "text/plain; charset=utf-8")
        if not self._auth_ok():
            return self._senden(401, "Anmeldung erforderlich", "text/plain; charset=utf-8",
                                extra={"WWW-Authenticate": 'Basic realm="ccclauwebui", charset="UTF-8"'})
        u = urlparse(self.path)
        p = unquote(u.path)
        if p == "/":
            return self._rahmen(parse_qs(u.query))
        if p == "/api/status":
            return self._senden(200, json.dumps(self.server.status(), ensure_ascii=False), "application/json")
        if p.startswith("/hinweis/"):
            return self._hinweis(p[9:])
        if p == "/wiki" or p == "/wiki/":
            return self._wiki_index(parse_qs(u.query))
        if p.startswith("/wiki/"):
            return self._wiki_seite(p[6:])
        self._senden(404, seite("Nicht gefunden", "<main><h1>Nicht gefunden</h1></main>"))

    def _rahmen(self, q):
        s = self.server.status()
        chat, git = s["chat"], s["git"]
        ziele = {"chat": chat or "/hinweis/chat", "git": git or "/hinweis/git", "wiki": "/wiki/"}
        aktiv = (q.get("tab") or ["wiki"])[0]
        if aktiv not in ziele:
            aktiv = "wiki"
        src = ziele[aktiv]
        kopf = ("<header><b>ccclau</b>"
                '<a href="/?tab=chat">Chat</a><a href="/?tab=git">Git</a><a href="/?tab=wiki">Wiki</a>'
                '<span class="r"><a href="%s" target="_blank" rel="noopener">in eigenem Fenster ↗</a></span></header>' % html.escape(src, quote=True))
        frame = '<iframe name="inhalt" src="%s" title="%s"></iframe>' % (html.escape(src, quote=True), aktiv)
        frames = " ".join(x for x in ("'self'", _origin(chat), _origin(git)) if x)
        csp = "default-src 'none'; style-src 'unsafe-inline'; frame-src %s; frame-ancestors 'self'" % frames
        self._senden(200, seite("ccclau", kopf + frame), csp=csp)

    def _hinweis(self, was):
        text = {
            "chat": "<h1>Chat</h1><p>Open WebUI ist hier noch nicht eingetragen.</p><p>Adresse setzen: <code>CLAU_WEBUI_CHAT_URL=http://127.0.0.1:3001</code> "
                    "(Open WebUI selbst starten, z. B. mit der <code>docker-compose.yml</code>). Danach den Rahmen neu starten.</p>"
                    "<p>Agenten aus Open WebUI steuern: <code>clau --tools-api</code>.</p>",
            "git": "<h1>Git</h1><p>Die eigene Gitea-Instanz von ccclau ist aus oder nicht installiert.</p>"
                   "<p>Einschalten: im ccclau-Menü Einstellungen → Gitea (oder <code>python3 gitea_mgr.py set enabled true</code> und "
                   "<code>python3 gitea_mgr.py install</code>). Oder eine andere Gitea eintragen: <code>CLAU_WEBUI_GIT_URL=…</code>.</p>",
        }.get(was)
        if not text:
            return self._senden(404, seite("Nicht gefunden", "<main><h1>Nicht gefunden</h1></main>"))
        self._senden(200, seite("Hinweis", "<main>%s</main>" % text))

    def _wiki_index(self, q):
        alle = seiten()
        frage = (q.get("q") or [""])[0].strip()[:200]
        innen = ['<main><h1>Wiki</h1><form method="get" action="/wiki/"><input type="search" name="q" value="%s" placeholder="Suchen …"> '
                 '<button>Suchen</button></form>' % html.escape(frage, quote=True)]
        if frage:
            try:
                from brain.suche import suchen
                treffer = suchen(frage, wiki_ordner(), n=20)
            except Exception as e:  # noqa: BLE001 — Suche ist Zusatz
                treffer, e_text = [], str(e)
                innen.append("<p>Suche nicht möglich: %s</p>" % html.escape(e_text))
            innen.append("<h2>%d Treffer</h2><ul>" % len(treffer))
            for t in treffer:
                if t["seite"] in alle:
                    innen.append('<li><a href="/wiki/%s">%s</a><br><span class="meta">%s</span></li>' % (
                        quote(t["seite"]), html.escape(t.get("titel") or t["seite"]), html.escape((t.get("auszug") or "")[:240])))
            innen.append("</ul>")
        else:
            innen.append("<h2>%d Seiten</h2>" % len(alle))
            innen.append("<ul>%s</ul>" % "".join('<li><a href="/wiki/%s">%s</a></li>' % (quote(s), html.escape(s)) for s in alle)
                         if alle else "<p>Noch keine Seiten. Das Wiki entsteht aus dem Second Brain (<code>brain/</code>).</p>")
        innen.append("</main>")
        self._senden(200, seite("Wiki", "".join(innen)))

    def _wiki_seite(self, thema):
        roh = seite_lesen(thema)
        if roh is None:
            return self._senden(404, seite("Nicht gefunden", '<main><h1>Seite nicht gefunden</h1><p><a href="/wiki/">zur Liste</a></p></main>'))
        text, meta = markdown(roh, set(seiten()))
        zeilen = []
        for k in ("quelle", "paperless_url"):
            v = meta.get(k)
            if v:
                zeilen.append("%s: %s" % (html.escape(k), ('<a href="%s" rel="noopener noreferrer" target="_blank">%s</a>' % (html.escape(v, quote=True), html.escape(v)))
                                          if _url_ok(v) else html.escape(v)))
        kopf = '<p class="meta"><a href="/wiki/">← Wiki</a>%s</p>' % ((" · " + " · ".join(zeilen)) if zeilen else "")
        self._senden(200, seite(thema, "<main>%s%s</main>" % (kopf, text)))


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, adresse, passwort):
        super().__init__(adresse, Handler)
        self.passwort = passwort
        self.gitea_url = ""

    def status(self):
        git = os.environ.get("CLAU_WEBUI_GIT_URL") or self.gitea_url
        chat = os.environ.get("CLAU_WEBUI_CHAT_URL") or ""
        return {"ident": IDENT, "pid": os.getpid(), "port": self.server_address[1], "chat": chat if _origin(chat) else "",
                "git": git if _origin(git) else "", "wiki_seiten": len(seiten())}


def gitea_halten(srv):
    """Eigene Gitea-Instanz von ccclau sicherstellen (Lease auf diesen Prozess), falls eingeschaltet."""
    try:
        import gitea_mgr
        info = gitea_mgr.up(os.getpid())
        if info and info.get("url"):
            srv.gitea_url = info["url"]
    except Exception as e:  # noqa: BLE001 — optional
        print("Gitea: %s" % e, file=sys.stderr)


def loopback(host):
    return host in ("127.0.0.1", "localhost", "::1")


def run(host, port):
    pw = os.environ.get("CLAU_WEBUI_PASSWORT") or ""
    if not loopback(host) and not pw:
        print("Abbruch: Für %s ist ein Passwort nötig (CLAU_WEBUI_PASSWORT). Ohne Passwort nur 127.0.0.1." % host, file=sys.stderr)
        return 2
    try:
        srv = Server((host, port), pw)
    except PermissionError:
        print("Abbruch: Port %d braucht Rechte. Anderen Port wählen (--port 81) oder starten mit root/Administrator." % port, file=sys.stderr)
        return 3
    except OSError as e:
        print("Abbruch: Port %d nicht frei (%s). Anderen Port wählen: --port 81" % (port, e), file=sys.stderr)
        return 3
    with open(pid_datei(), "w") as f:
        f.write("%d\n%d\n" % (os.getpid(), port))
    threading.Thread(target=gitea_halten, args=(srv,), daemon=True).start()
    print("ccclauwebui läuft auf http://%s:%d/" % (host, port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            os.unlink(pid_datei())
        except OSError:
            pass
    return 0


def _lies_pid():
    try:
        z = open(pid_datei()).read().split()
        return int(z[0]), int(z[1])
    except (OSError, ValueError, IndexError):
        return None, None


def _ist_unser(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/status" % port, timeout=3) as r:
            return json.loads(r.read()).get("ident") == IDENT
    except urllib.error.HTTPError as e:
        return e.code == 401 and "ccclauwebui" in (e.headers.get("WWW-Authenticate") or "")
    except (OSError, ValueError):
        return False


def port_pruefen(host, port):
    """(frei, Grund): kann ccclauwebui auf host:port lauschen? Läuft dort schon unser eigener Server, gilt der Port als frei."""
    import socket
    pid, p0 = _lies_pid()
    if pid and pid_alive(pid) and p0 == port and _ist_unser(port):
        return True, "läuft schon (PID %d)" % pid
    s = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True, ""
    except PermissionError:
        return False, "Port %d braucht Rechte (root/Administrator oder Freigabe)" % port
    except OSError as e:
        return False, "Port %d ist belegt (%s)" % (port, e.strerror or e)
    finally:
        s.close()


def status():
    pid, port = _lies_pid()
    if pid and pid_alive(pid):
        print("läuft: PID %d, Port %d (http://127.0.0.1:%d/)" % (pid, port, port))
        return 0
    print("läuft nicht")
    return 1


def start(host, port):
    pid, p0 = _lies_pid()
    if pid and pid_alive(pid):
        print("läuft schon: PID %d, Port %d" % (pid, p0))
        return 0
    log = open(os.path.join(zustand(), "webui.log"), "ab")
    kw = {}
    if WINDOWS:
        kw["creationflags"] = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "run", "--host", host, "--port", str(port)],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, **kw)
    for _ in range(40):
        time.sleep(0.25)
        if p.poll() is not None:
            log.flush()
            try:
                letzte = open(os.path.join(zustand(), "webui.log"), encoding="utf-8", errors="replace").read().strip().splitlines()[-2:]
            except OSError:
                letzte = []
            print("Start fehlgeschlagen. %s" % " ".join(letzte), file=sys.stderr)
            return p.returncode or 1
        if _lies_pid()[0] == p.pid:
            print("ccclauwebui läuft: http://%s:%d/ (PID %d)" % ("127.0.0.1" if loopback(host) else host, port, p.pid))
            return 0
    print("Start dauert ungewöhnlich lange — Log: %s" % os.path.join(zustand(), "webui.log"), file=sys.stderr)
    return 1


def stop():
    pid, port = _lies_pid()
    if not pid or not pid_alive(pid):
        print("läuft nicht")
        try:
            os.unlink(pid_datei())
        except OSError:
            pass
        return 0
    if not _ist_unser(port):
        print("Abbruch: Auf Port %d antwortet nicht ccclauwebui — PID %d wird nicht beendet." % (port, pid), file=sys.stderr)
        return 1
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        import signal
        os.kill(pid, signal.SIGTERM)
    for _ in range(40):
        if not pid_alive(pid):
            break
        time.sleep(0.1)
    try:
        os.unlink(pid_datei())
    except OSError:
        pass
    print("beendet")
    return 0


def main():
    ap = argparse.ArgumentParser(description="ccclauwebui")
    ap.add_argument("befehl", nargs="?", default="status", choices=["start", "stop", "status", "run", "pruefen"])
    ap.add_argument("--host", default=os.environ.get("CLAU_WEBUI_HOST") or "127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("CLAU_WEBUI_PORT") or STANDARD_PORT))
    a = ap.parse_args()
    if a.befehl == "run":
        return run(a.host, a.port)
    if a.befehl == "start":
        return start(a.host, a.port)
    if a.befehl == "stop":
        return stop()
    if a.befehl == "pruefen":
        frei, grund = port_pruefen(a.host, a.port)
        if not frei:
            print(grund, file=sys.stderr)
        return 0 if frei else 1
    return status()


if __name__ == "__main__":
    sys.exit(main())
