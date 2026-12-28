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
import webui_sitzungen as ws  # noqa: E402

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


# ── Einstellungen (Menü „Frontend → Weboberfläche“): ~/.config/clau/webui.json, nur für diesen Benutzer lesbar ──

def konfig_pfad():
    if WINDOWS:
        basis = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        basis = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(basis, "clau", "webui.json")


def konfig_lesen():
    try:
        with open(konfig_pfad(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def konfig_schreiben(d):
    p = konfig_pfad()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".%d.tmp" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)


def konfig_setzen(schluessel, wert):
    d = konfig_lesen()
    if schluessel == "port":
        if not str(wert).isdigit() or not (1 <= int(wert) <= 65535):
            raise ValueError("Port muss eine Zahl von 1 bis 65535 sein")
        d["port"] = int(wert)
    elif schluessel == "host":
        wert = str(wert).strip()
        if not re.match(r"^[0-9A-Za-z.:\-]{1,100}$", wert):
            raise ValueError("ungültige Adresse")
        d["host"] = wert
    elif schluessel == "netze":
        liste = netze_aus_text(wert)
        if liste:
            d["netze"] = liste
        else:
            d.pop("netze", None)
    elif schluessel == "passwort":
        if wert:
            if len(wert) < 8:
                raise ValueError("Passwort: mindestens 8 Zeichen")
            d["passwort"] = wert
        else:
            d.pop("passwort", None)
    else:
        raise ValueError("unbekannte Einstellung: %s" % schluessel)
    konfig_schreiben(d)


def netz_normieren(t):
    """'11.0.0.*' | '11.0.*.*' | '10.0.0.0/24' | '192.168.1.5' -> CIDR-Text; sonst ValueError."""
    import ipaddress
    t = str(t).strip()
    if "*" in t:
        teile = t.split(".")
        if len(teile) != 4 or not all(x == "*" or x.isdigit() for x in teile):
            raise ValueError("Netz nicht lesbar: %s" % t)
        n = sum(1 for x in teile if x != "*")
        if any(x == "*" for x in teile[:n]):
            raise ValueError("Sterne nur am Ende: %s (z. B. 11.0.0.*)" % t)
        t = ".".join([x for x in teile if x != "*"] + ["0"] * (4 - n)) + "/%d" % (8 * n)
    try:
        return str(ipaddress.ip_network(t, strict=False))
    except ValueError:
        raise ValueError("Netz nicht lesbar: %s (z. B. 11.0.0.0/24 oder 11.0.0.*)" % t)


def netze_aus_text(text):
    return [netz_normieren(x) for x in re.split(r"[,\s;]+", str(text).strip()) if x]


def erlaubte_netze():
    """Liste von CIDR-Netzen, aus denen die Seite erreichbar ist (leer = keine Einschränkung). Umgebung CLAU_WEBUI_NETZE hat Vorrang."""
    roh = os.environ.get("CLAU_WEBUI_NETZE")
    if roh is None:
        roh = konfig_lesen().get("netze") or ""
    if isinstance(roh, list):
        roh = ",".join(roh)
    try:
        return netze_aus_text(roh)
    except ValueError:
        return ["0.0.0.0/32"]              # kaputte Angabe: lieber niemanden hereinlassen als alle


def adresse_erlaubt(ip, netze):
    import ipaddress
    if not netze:
        return True
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_loopback:
        return True
    return any(a in ipaddress.ip_network(n, strict=False) for n in netze if (":" in n) == (a.version == 6))


def host_fuer_netze(netze):
    """Eigene Adresse, die in einem der Netze liegt (nicht öffentlich), sonst ''. Dort lauscht die Seite, damit die Rechner im Netz sie erreichen."""
    import ipaddress
    for a, art, _iface in lokale_adressen():
        if art in ("lokal", "öffentlich"):
            continue
        ip = ipaddress.ip_address(a)
        if any(ip in ipaddress.ip_network(n, strict=False) for n in netze):
            return a
    return ""


def netz_vorschlaege():
    """[(Netz, Schnittstelle, Art)] der eigenen nicht öffentlichen Netze (z. B. 11.0.0.0/8 an wg1)."""
    import ipaddress
    aus = []
    try:
        r = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=5)
        for iface, cidr in re.findall(r"^\d+:\s+(\S+)\s+inet (\d+\.\d+\.\d+\.\d+/\d+)", r.stdout, re.M):
            ifc = ipaddress.ip_interface(cidr)
            if ifc.ip.is_loopback or ifc.network.prefixlen >= 32:
                continue
            vpn = bool(re.match(r"^(wg|tun|tap|tailscale|zt|ppp)", iface))
            if vpn or ifc.ip.is_private:
                aus.append((str(ifc.network), iface, "vpn" if vpn else "privat"))
    except (OSError, subprocess.SubprocessError):
        pass
    return aus


def wirksam_host():
    return os.environ.get("CLAU_WEBUI_HOST") or konfig_lesen().get("host") or "127.0.0.1"


def wirksam_port():
    k = konfig_lesen().get("port")
    return int(os.environ.get("CLAU_WEBUI_PORT") or k or STANDARD_PORT)


def wirksam_passwort():
    return os.environ.get("CLAU_WEBUI_PASSWORT") or konfig_lesen().get("passwort") or ""


def lokale_adressen():
    """[(Adresse, Art, Schnittstelle)] der eigenen IPv4-Adressen; Art: lokal | vpn | privat | öffentlich.
    VPN = Schnittstelle wg*/tun*/tap*/tailscale*/zt*/ppp* (WireGuard-Netze wie 11.0.0.x sind keine RFC-1918-Adressen, aber nicht öffentlich erreichbar).
    Öffentliche Adressen bietet das Menü nicht an."""
    import ipaddress
    paare = []
    try:
        r = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=5)
        paare = re.findall(r"^\d+:\s+(\S+)\s+inet (\d+\.\d+\.\d+\.\d+)", r.stdout, re.M)
    except (OSError, subprocess.SubprocessError):
        pass
    if not paare:
        import socket
        try:
            paare = [("?", x[4][0]) for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        except OSError:
            paare = []
    aus, gesehen = [], set()
    for iface, a in paare:
        if a in gesehen:
            continue
        gesehen.add(a)
        ip = ipaddress.ip_address(a)
        art = ("lokal" if ip.is_loopback else "vpn" if re.match(r"^(wg|tun|tap|tailscale|zt|ppp)", iface)
               else "privat" if ip.is_private else "öffentlich")
        aus.append((a, art, iface))
    return aus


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


SITZUNGEN_CSS = (
    "*{box-sizing:border-box}body{font:17px/1.4 system-ui,sans-serif;margin:0;background:#f3f4f6;color:#111}"
    "header{position:sticky;top:0;z-index:2;display:flex;gap:.5rem;align-items:center;padding:.6rem .8rem;background:#1f2937;color:#fff}"
    "header b{flex:1}header button{background:#374151;color:#fff;border:0;border-radius:.5rem;padding:.55rem .9rem;font-size:1rem}"
    "main{padding:.6rem;max-width:44rem;margin:0 auto}.k{background:#fff;border-radius:.7rem;padding:.8rem;margin:.5rem 0;box-shadow:0 1px 2px #0002}"
    ".k:active{background:#e5e7eb}.zl{display:flex;justify-content:space-between;gap:.5rem;align-items:center}.n{font-weight:600;word-break:break-all}"
    ".m{color:#6b7280;font-size:.85rem}.b{font-size:.8rem;padding:.1rem .5rem;border-radius:1rem;background:#d1d5db;white-space:nowrap}"
    ".b.laeuft,.b.arbeitet{background:#bbf7d0}.b.fertig{background:#bfdbfe}.b.wartet{background:#fde68a}"
    ".bar{height:.4rem;background:#e5e7eb;border-radius:.2rem;margin-top:.4rem}.bar i{display:block;height:100%;background:#2563eb;border-radius:.2rem}"
    "pre{background:#111827;color:#e5e7eb;padding:.6rem;border-radius:.6rem;overflow:auto;max-height:55vh;font:13px/1.35 ui-monospace,monospace;white-space:pre-wrap;word-break:break-word}"
    "textarea{width:100%;min-height:5rem;font:inherit;padding:.6rem;border:1px solid #9ca3af;border-radius:.6rem}"
    ".z{display:flex;gap:.5rem;margin:.5rem 0;flex-wrap:wrap}.z button,.z label{flex:1;min-width:8rem;text-align:center;border:0;border-radius:.6rem;"
    "padding:.8rem;font-size:1.05rem;background:#2563eb;color:#fff}.z label{background:#4b5563}.z input{display:none}"
    "#st{min-height:1.4rem;font-size:.9rem;color:#374151}.fehler{color:#b91c1c}")

SITZUNGEN_JS = r"""
const $=s=>document.querySelector(s);let aktiv=null,t1=null,t2=null;
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
async function api(p,o){const r=await fetch(p,Object.assign({headers:{'X-Clau':'1'}},o||{}));const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.fehler||('Fehler '+r.status));return j;}
function meld(t,f){const e=$('#st');e.textContent=t;e.className=f?'fehler':'';}
async function liste(){
  try{const d=await api('/api/sitzungen');const w=$('#liste');w.textContent='';
    if(!d.length){w.appendChild(el('p','m','Keine Sitzungen.'));return;}
    for(const s of d){const k=el('div','k');const z=el('div','zl');z.appendChild(el('span','n',s.name||s.tmux));
      z.appendChild(el('span','b '+(s.zustand||''),s.zustand||'?'));k.appendChild(z);
      let m=s.tmux+(s.still_min!=null?' · steht seit '+s.still_min+' min':'')+(s.eltern?' · Sub von '+s.eltern:'');k.appendChild(el('div','m',m));
      if(s.fortschritt&&s.fortschritt.text)k.appendChild(el('div','m',(s.fortschritt.prozent!=null?s.fortschritt.prozent+' % · ':'')+s.fortschritt.text));
      if(s.fortschritt&&s.fortschritt.prozent!=null){const b=el('div','bar');const i=el('i');i.style.width=Math.max(0,Math.min(100,+s.fortschritt.prozent))+'%';b.appendChild(i);k.appendChild(b);}
      k.onclick=()=>oeffnen(s);w.appendChild(k);}
  }catch(e){meld(e.message,1);}}
async function lesen(){if(!aktiv)return;try{const d=await api('/api/sitzung/'+aktiv.tmux+'/lesen?n=60');const p=$('#aus');const unten=p.scrollTop+p.clientHeight>=p.scrollHeight-30;p.textContent=d.text||'';if(unten)p.scrollTop=p.scrollHeight;}catch(e){meld(e.message,1);}}
function oeffnen(s){aktiv=s;$('#liste').hidden=true;$('#detail').hidden=false;$('#titel').textContent=s.name||s.tmux;$('#zurueck').hidden=false;meld('');lesen();clearInterval(t2);t2=setInterval(lesen,4000);}
function zurueck(){aktiv=null;clearInterval(t2);$('#liste').hidden=false;$('#detail').hidden=true;$('#zurueck').hidden=true;$('#titel').textContent='Sitzungen';liste();}
async function senden(){const x=$('#text');const t=x.value.trim();if(!t||!aktiv)return;meld('sende …');
  try{const d=await api('/api/sitzung/'+aktiv.tmux+'/senden',{method:'POST',headers:{'X-Clau':'1','Content-Type':'application/json'},body:JSON.stringify({text:t})});x.value='';meld('✓ '+(d.meldung||'abgeschickt'));setTimeout(lesen,1500);}catch(e){meld(e.message,1);}}
async function datei(inp){const f=inp.files[0];if(!f||!aktiv)return;meld('lade '+f.name+' hoch …');
  try{const q='?name='+encodeURIComponent(f.name)+'&melden=1&text='+encodeURIComponent($('#text').value.trim());
    const d=await api('/api/sitzung/'+aktiv.tmux+'/datei'+q,{method:'POST',headers:{'X-Clau':'1','X-Dateiname':encodeURIComponent(f.name)},body:f});
    $('#text').value='';meld('✓ Datei übergeben: '+(d.name||f.name));setTimeout(lesen,1500);}catch(e){meld(e.message,1);}inp.value='';}
$('#zurueck').onclick=zurueck;$('#neu').onclick=()=>aktiv?lesen():liste();$('#senden').onclick=senden;
$('#datei').onchange=e=>datei(e.target);$('#foto').onchange=e=>datei(e.target);
liste();t1=setInterval(()=>{if(!aktiv)liste();},6000);
"""


def sitzungen_seite(nonce):
    innen = ('<header><button id="zurueck" hidden>←</button><b id="titel">Sitzungen</b><button id="neu">↻</button></header>'
             '<main><div id="st"></div><div id="liste"></div><div id="detail" hidden><pre id="aus"></pre>'
             '<textarea id="text" placeholder="Nachricht an die Sitzung …" maxlength="8000"></textarea>'
             '<div class="z"><button id="senden">Senden</button>'
             '<label>Datei<input type="file" id="datei"></label>'
             '<label>Foto<input type="file" id="foto" accept="image/*" capture="environment"></label></div></div>'
             '</main><script nonce="%s">%s</script>' % (nonce, SITZUNGEN_JS))
    return ("<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">"
            "<meta name=\"theme-color\" content=\"#1f2937\"><title>ccclau Sitzungen</title><style>%s</style></head><body>%s</body></html>"
            % (SITZUNGEN_CSS, innen))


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
        try:
            self.end_headers()
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass                                       # Gegenstelle hat die Verbindung schon geschlossen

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
        ok = hmac.compare_digest(benutzer, "clau") and hmac.compare_digest(kennwort, pw)
        if not ok:
            self.server.fehlversuch(self.client_address[0])
        return ok

    def _netz_ok(self):
        return adresse_erlaubt(self.client_address[0], self.server.netze)

    def _gesperrt(self):
        return self.server.gesperrt(self.client_address[0])

    def _json(self, code, obj):
        self._senden(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def _api_ok(self):
        """Gemeinsame Prüfung für die Sitzungs-API: Host, Sperre, Anmeldung. Gibt True zurück oder hat schon geantwortet."""
        if not self._host_ok():
            self._senden(403, "Host nicht erlaubt", "text/plain; charset=utf-8")
            return False
        if not self._netz_ok():
            self._senden(403, "Adresse nicht erlaubt", "text/plain; charset=utf-8")
            return False
        if self._gesperrt():
            self._senden(429, "Zu viele Anmeldeversuche, später erneut versuchen", "text/plain; charset=utf-8")
            return False
        if not self._auth_ok():
            self._senden(401, "Anmeldung erforderlich", "text/plain; charset=utf-8",
                         extra={"WWW-Authenticate": 'Basic realm="ccclauwebui", charset="UTF-8"'})
            return False
        return True

    def do_POST(self):
        if not self._api_ok():
            return
        if self.headers.get("X-Clau") != "1":                    # blockt Anfragen von fremden Seiten (kein Preflight für eigene Header)
            return self._json(403, {"fehler": "Header X-Clau fehlt"})
        u = urlparse(self.path)
        m = re.match(r"^/api/sitzung/(clau-[A-Za-z0-9_-]{1,60})/(senden|datei)$", unquote(u.path))
        if not m:
            return self._json(404, {"fehler": "unbekannt"})
        tn, was = m.groups()
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            laenge = 0
        if was == "senden":
            if laenge <= 0 or laenge > 64 * 1024:
                return self._json(400, {"fehler": "Text fehlt oder zu groß"})
            try:
                text = json.loads(self.rfile.read(laenge).decode("utf-8", "replace")).get("text", "")
            except ValueError:
                return self._json(400, {"fehler": "kein gültiges JSON"})
            ok, meld = ws.senden(tn, text)
            return self._json(200 if ok else 409, {"ok": ok, "meldung": meld, "fehler": "" if ok else meld})
        q = parse_qs(u.query)
        name = (q.get("name") or [self.headers.get("X-Dateiname") or "datei"])[0]
        pfad, fehler = ws.datei_speichern(tn, name, self.rfile, laenge)
        if not pfad:
            return self._json(413 if "groß" in fehler else 400, {"fehler": fehler})
        meld = ""
        if (q.get("melden") or ["0"])[0] == "1":
            ok, meld = ws.datei_melden(tn, pfad, (q.get("text") or [""])[0])
            if not ok:
                return self._json(409, {"ok": False, "name": os.path.basename(pfad), "fehler": "Datei gespeichert, aber nicht gemeldet: " + meld})
        self._json(200, {"ok": True, "name": os.path.basename(pfad), "meldung": meld})

    def do_GET(self):
        if not self._host_ok():
            return self._senden(403, "Host nicht erlaubt", "text/plain; charset=utf-8")
        if not self._netz_ok():
            return self._senden(403, "Adresse nicht erlaubt", "text/plain; charset=utf-8")
        if self._gesperrt():
            return self._senden(429, "Zu viele Anmeldeversuche, später erneut versuchen", "text/plain; charset=utf-8")
        if not self._auth_ok():
            return self._senden(401, "Anmeldung erforderlich", "text/plain; charset=utf-8",
                                extra={"WWW-Authenticate": 'Basic realm="ccclauwebui", charset="UTF-8"'})
        u = urlparse(self.path)
        p = unquote(u.path)
        if p == "/":
            return self._rahmen(parse_qs(u.query))
        if p in ("/sitzungen", "/sitzungen/", "/m"):
            nonce = base64.urlsafe_b64encode(os.urandom(12)).decode("ascii")
            return self._senden(200, sitzungen_seite(nonce), csp=("default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-%s'; "
                                                           "connect-src 'self'; img-src 'self' data:; frame-ancestors 'self'" % nonce))
        if p == "/api/sitzungen":
            return self._json(200, ws.liste())
        m = re.match(r"^/api/sitzung/(clau-[A-Za-z0-9_-]{1,60})/lesen$", p)
        if m:
            try:
                n = int((parse_qs(u.query).get("n") or ["40"])[0])
            except ValueError:
                n = 40
            text = ws.lesen(m.group(1), n)
            return self._json(200, {"text": text}) if text is not None else self._json(404, {"fehler": "Sitzung nicht gefunden"})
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
        ziele = {"chat": chat or "/hinweis/chat", "git": git or "/hinweis/git", "wiki": "/wiki/", "sitzungen": "/sitzungen"}
        aktiv = (q.get("tab") or ["wiki"])[0]
        if aktiv not in ziele:
            aktiv = "wiki"
        src = ziele[aktiv]
        kopf = ("<header><b>ccclau</b>"
                '<a href="/?tab=chat">Chat</a><a href="/?tab=git">Git</a><a href="/?tab=wiki">Wiki</a><a href="/?tab=sitzungen">Sitzungen</a>'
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
        self._fehl = {}
        self._fehl_lock = threading.Lock()
        self.netze = erlaubte_netze()                   # Zugriff nur aus diesen Netzen (leer = alle, die die Adresse erreichen)

    def fehlversuch(self, ip):
        with self._fehl_lock:
            jetzt = time.time()
            z = [t for t in self._fehl.get(ip, []) if jetzt - t < 300]
            z.append(jetzt)
            self._fehl[ip] = z

    def gesperrt(self, ip):
        """Ab 10 falschen Anmeldungen in 5 Minuten wird die Adresse bis zum Ablauf gesperrt (gilt nicht für loopback ohne Passwort)."""
        with self._fehl_lock:
            jetzt = time.time()
            return len([t for t in self._fehl.get(ip, []) if jetzt - t < 300]) >= 10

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


def netze_alle_privat(netze):
    import ipaddress
    return bool(netze) and all(ipaddress.ip_network(n, strict=False).is_private for n in netze)


def ohne_passwort_erlaubt(host, netze):
    """Ohne Passwort nur, wenn ein Netz eingetragen ist (Zugriff nur von dort) und die Seite entweder an einer eigenen, nicht öffentlichen Adresse
    lauscht oder auf allen Adressen (0.0.0.0) – Letzteres nur, wenn alle Netze private Bereiche sind (10.x, 172.16–31.x, 192.168.x): aus dem
    Internet kommt keine Verbindung mit so einer Absenderadresse zustande. Nie ohne Netz, nie an der öffentlichen Adresse."""
    if not netze:
        return False
    if host == "0.0.0.0":
        return netze_alle_privat(netze)
    if host in ("::", ""):
        return False
    return any(a == host and art in ("vpn", "privat") for a, art, _i in lokale_adressen())


def run(host, port):
    pw = wirksam_passwort()
    if not loopback(host) and not pw:
        if not ohne_passwort_erlaubt(host, erlaubte_netze()):
            print("Abbruch: Für %s ist ein Passwort nötig (CLAU_WEBUI_PASSWORT) – oder ein Netz eintragen (Menü Frontend → Weboberfläche → 7) "
                  "und eine VPN-/WLAN-Adresse wählen. Ohne beides nur 127.0.0.1." % host, file=sys.stderr)
            return 2
        print("Hinweis: ohne Passwort, Zugriff nur aus %s" % ", ".join(erlaubte_netze()), file=sys.stderr)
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
        return False, ("Port %d ist NICHT belegt, aber dieser Benutzer darf ihn nicht öffnen (Ports unter 1024 brauchen root). "
                       "Nimm einen Port ab 1024, z. B. 8080 (Menü Weboberfläche → 3)" % port)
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


def konfig_befehl(argv):
    """clau_webui.py konfig zeigen | wert host|port|passwort-da | setzen host|port <W> | passwort (Kennwort von stdin) | passwort-zufall | passwort-loeschen | adressen"""
    w = argv[0] if argv else "zeigen"
    try:
        if w == "zeigen":
            k = konfig_lesen()
            print(json.dumps({"host": wirksam_host(), "port": wirksam_port(), "passwort": bool(wirksam_passwort()), "netze": erlaubte_netze(),
                              "gespeichert": {x: (k[x] if x != "passwort" else True) for x in k}}, ensure_ascii=False))
        elif w == "wert" and len(argv) == 2 and argv[1] in ("host", "port"):
            print(wirksam_host() if argv[1] == "host" else wirksam_port())
        elif w == "setzen" and len(argv) == 3 and argv[1] in ("host", "port", "netze"):
            konfig_setzen(argv[1], argv[2])
            if argv[1] == "netze" and konfig_lesen().get("netze") and loopback(wirksam_host()):
                netze = konfig_lesen()["netze"]
                h = host_fuer_netze(netze)                           # die Seite muss dort lauschen, wo das Netz sie erreicht
                if h:
                    konfig_setzen("host", h)
                    print("Adresse der Seite: %s" % h)
                elif netze_alle_privat(netze):
                    konfig_setzen("host", "0.0.0.0")                 # Netz nicht direkt am Rechner (z. B. hinter einem Router/VPN-Gegenstellen)
                    print("Adresse der Seite: alle Adressen (0.0.0.0), angenommen werden nur Anfragen aus %s" % ", ".join(netze))
                else:
                    d = konfig_lesen(); d.pop("netze", None); konfig_schreiben(d)
                    print("Fehler: %s sieht öffentlich aus und liegt an keiner Adresse dieses Rechners – so könnte die Seite aus dem Internet erreichbar werden. "
                          "Nichts gespeichert. Für ein VPN-Netz an diesem Rechner (z. B. wg1) stimmt die Eingabe meist, wenn der Rechner dort eine Adresse hat." % ", ".join(netze), file=sys.stderr)
                    return 1
        elif w == "netze":
            print("\n".join(erlaubte_netze()))
        elif w == "netz-vorschlaege":
            for n, iface, art in netz_vorschlaege():
                print("%s\t%s\t%s" % (n, iface, art))
        elif w == "passwort":
            konfig_setzen("passwort", sys.stdin.readline().rstrip("\n"))
        elif w == "passwort-zufall":
            import secrets
            pw = secrets.token_urlsafe(12)
            konfig_setzen("passwort", pw)
            print(pw)
        elif w == "passwort-loeschen":
            konfig_setzen("passwort", "")
        elif w == "adressen":
            for a, art, iface in lokale_adressen():
                print("%s\t%s\t%s" % (a, art, iface))
        else:
            print(konfig_befehl.__doc__, file=sys.stderr)
            return 2
    except ValueError as e:
        print("Fehler: %s" % e, file=sys.stderr)
        return 1
    return 0


def main():
    if sys.argv[1:2] == ["konfig"]:
        return konfig_befehl(sys.argv[2:])
    ap = argparse.ArgumentParser(description="ccclauwebui")
    ap.add_argument("befehl", nargs="?", default="status", choices=["start", "stop", "status", "run", "pruefen"])
    ap.add_argument("--host", default=wirksam_host())
    ap.add_argument("--port", type=int, default=wirksam_port())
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
