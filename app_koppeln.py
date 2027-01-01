#!/usr/bin/env python3
"""Eine App mit dem Bot koppeln (wie WPS), benutzt von front_instanz.py.

Solange das Fenster offen ist, bekommt die erste App, die fragt, Token und Port des Websocket-Kanals. Der kleine
Server lauscht nur auf der gewählten Adresse und nur in dieser Zeit. Wer in dem Netz zuerst fragt, ist drin und kann
über den Bot wie ein Admin handeln; die Verbindung ist unverschlüsselt: nur im eigenen Netz oder über VPN.

Suchen:   GET  http://<adresse>:8769/koppeln → {"scharf": true, "rechner": "<Name>"}   (verbraucht nichts, kein Token)
Koppeln:  POST http://<adresse>:8769/koppeln, JSON {"geraet": "<Name>"} → {"token": "…", "botPort": 8765, "rechner": "<Name>"}
Beide mit dem Kopf "X-Clau-Koppeln: 1".
"""
import ipaddress
import json
import os
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("CLAU_KOPPEL_PORT", "8769"))
VPN = ("wg", "tun", "tailscale", "zt")
VIRTUELL = ("lo", "docker", "br-", "veth", "virbr", "lxc", "lxd", "cni", "flannel", "vmnet", "vboxnet", "podman")
EIGENE_ENDUNGEN = (".local", ".lan", ".home.arpa", ".fritz.box")


def erlaubt(schnittstelle, adresse):
    """Kommt als App-Adresse in Frage: eigenes Netz oder VPN; nichts Virtuelles, nichts Öffentliches."""
    try:
        a = ipaddress.ip_address(adresse)
    except ValueError:
        return False
    if a.version != 4 or a.is_loopback or a.is_link_local or a.is_unspecified or a.is_multicast:
        return False
    if schnittstelle.startswith(VIRTUELL):
        return False
    return schnittstelle.startswith(VPN) or a.is_private or a in ipaddress.ip_network("100.64.0.0/10")


ALLE = "0.0.0.0"


def _ip_ausgabe():
    try:
        return subprocess.run(["ip", "-o", "-4", "addr", "show", "up"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def alle_erlaubt(ausgabe=None):
    """Darf auf allen Adressen gelauscht werden? Nur wenn keine echte Schnittstelle eine öffentliche Adresse hat.
    Ohne "ip" lässt sich das nicht prüfen → nein."""
    if ausgabe is None:
        ausgabe = _ip_ausgabe()
    echte = []
    for zeile in ausgabe.splitlines():
        teile = zeile.split()
        if len(teile) > 3 and teile[2] == "inet":
            schnittstelle, adresse = teile[1].split("@")[0], teile[3].split("/")[0]
            if not schnittstelle.startswith(VIRTUELL) and not adresse.startswith("169.254."):
                echte.append(erlaubt(schnittstelle, adresse))
    return bool(echte) and all(echte)


def netz_adressen(ausgabe=None):
    """[(Schnittstelle, Adresse)] dieses Rechners, VPN zuerst. [ausgabe]: die von `ip -o -4 addr show` (Tests)."""
    if ausgabe is None:
        ausgabe = _ip_ausgabe()
    funde = []
    for zeile in ausgabe.splitlines():
        teile = zeile.split()
        if len(teile) > 3 and teile[2] == "inet":
            schnittstelle, adresse = teile[1].split("@")[0], teile[3].split("/")[0]
            if erlaubt(schnittstelle, adresse):
                funde.append((schnittstelle, adresse))
    if not ausgabe:   # ohne "ip" (Mac): die Adresse, über die der Standardweg geht
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.0.2.1", 9))   # UDP-connect sendet nichts
            if erlaubt("netz", s.getsockname()[0]):
                funde.append(("netz", s.getsockname()[0]))
        except OSError:
            pass
        finally:
            s.close()
    return sorted(funde, key=lambda f: not f[0].startswith(VPN))


class Fenster:
    """Genau einer kommt rein: ein Telegram-Nutzer oder eine App."""

    def __init__(self):
        self.zu = threading.Event()
        self._schloss = threading.Lock()
        self.sieger = None
        self.app = None   # (Gerätename, Adresse)

    def nehmen(self, wer, app=None):
        with self._schloss:
            if self.sieger:
                return False
            self.sieger, self.app = wer, app
        self.zu.set()
        return True


def eigener_name(host):
    """Host-Kopf nur mit Adresse oder Namen aus dem eigenen Netz: sonst könnte eine fremde Webseite ihren Domainnamen
    auf diese Adresse zeigen lassen (DNS-Rebinding) und die Antwort im Browser lesen."""
    host = host.rsplit(":", 1)[0].lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(host) and ("." not in host or host.endswith(EIGENE_ENDUNGEN))


class _Anfrage(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *a):
        pass

    def _antwort(self, status, d):
        b = json.dumps(d).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _von_der_app(self):
        # Der eigene Kopf zwingt Browser zu einer Vorabfrage (OPTIONS), die hier nie beantwortet wird.
        return (self.path == "/koppeln" and self.headers.get("X-Clau-Koppeln") == "1"
                and eigener_name(self.headers.get("Host", "")))

    def do_GET(self):
        """Für die Suche der App: nur „hier wartet jemand“."""
        if not self._von_der_app():
            return self._antwort(403, {"fehler": "nicht erlaubt"})
        if self.server.fenster.sieger:
            return self._antwort(409, {"fehler": "schon vergeben"})
        self._antwort(200, {"scharf": True, "rechner": self.server.angebot["rechner"]})

    def do_POST(self):
        if not self._von_der_app():
            return self._antwort(403, {"fehler": "nicht erlaubt"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 <= n <= 4096:
                raise ValueError(n)
            geraet = json.loads(self.rfile.read(n) or b"{}").get("geraet", "")
        except (ValueError, AttributeError):
            return self._antwort(400, {"fehler": "unverständlich"})
        # Der Name kommt von außen und landet im Terminal: keine Steuerzeichen.
        geraet = "".join(c for c in str(geraet) if c.isprintable()).strip()[:60] or "unbenannt"
        if not self.server.fenster.nehmen("app", (geraet, self.client_address[0])):
            return self._antwort(409, {"fehler": "schon vergeben"})
        self._antwort(200, self.server.angebot)


def server_starten(adresse, angebot, fenster, port=None):
    """Lauscht auf [adresse] bis shutdown()+server_close(); das wartet auf laufende Antworten."""
    s = ThreadingHTTPServer((adresse, PORT if port is None else port), _Anfrage)
    s.daemon_threads = False
    s.fenster, s.angebot = fenster, angebot
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
    return s
