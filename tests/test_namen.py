#!/usr/bin/env python3
"""Freie Namen dürfen nie eine Anfrage zerstören.   Aufruf: python3 tests/test_namen.py [-k <teil>]

Läuft vollständig in einem Wegwerf-HOME: echtes clau.sh und echter owl_proxy.py, Attrappen für claude,
tmux und den QuiteQue-Server. Je Name: neu anlegen, umbenennen, fortsetzen, je eine Anfrage. Nur Linux.
"""
import json
import os
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import clau_header  # noqa: E402

ERLAUBT = {"x-owltrail-user", "x-owl-max-wait", "x-agent-tool", "x-request-context", "x-project", "x-user"}
NAMEN = {
    "umlaut": "Kätzchen".encode(),
    "halbes_zeichen": b"Katzensp\xc3ielLokal",
    "japanisch": "日本語".encode(),
    "emoji": "🐱 Spiel".encode(),
    "crlf": b"a\r\nX-Evil: 1",
    "pfad": b"../../etc",
    "shell": b"a'b\"c$(touch PWNED1)`touch PWNED2`",
    "minus_n": b"-n",
    "leerzeichen": b"     ",
    "lang": b"x" * 500,
    "tab_nul": b"ta\tb\x00rest",
}

anfragen = []          # Header jeder Anfrage an den Attrappen-Server


class Server(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self._antwort({"data": [{"id": "137", "numerical_id": "137", "context_window": 99328, "status": "OK", "name": "t"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        anfragen.append([(k.lower(), v) for k, v in self.headers.items()])
        self._antwort({"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 5, "completion_tokens": 1}})

    def _antwort(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys, urllib.request, urllib.error
a = sys.argv[1:]
if a[:1] == ["--version"]: print("9.9.9 (Claude Code)"); sys.exit(0)
if a[:1] == ["agents"]: print("[]"); sys.exit(0)
def nach(f): return a[a.index(f) + 1] if f in a else None
sid = nach("--session-id") or nach("--resume")
if sid:
    cwd = os.getcwd()
    d = os.path.join(os.environ["HOME"], ".claude/projects", "".join(c if c.isascii() and c.isalnum() else "-" for c in cwd))
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, sid + ".jsonl")
    if not os.path.exists(p):
        open(p, "w").write(json.dumps({"type": "user", "cwd": cwd, "message": {"role": "user", "content": "hallo"}}) + "\n")
base = os.environ.get("ANTHROPIC_BASE_URL")
open(os.environ["HOME"] + "/auto.log", "a").write("%s\n" % os.environ.get("CLAUDE_CODE_AUTO_MODE_SERVER", "-"))
open(os.environ["HOME"] + "/rechte.log", "a").write("sandbox=%s bypass=%s\n" % (os.environ.get("IS_SANDBOX", ""), "--dangerously-skip-permissions" in a))
if base:
    req = urllib.request.Request(base + "/v1/messages", json.dumps({"model": "claude-sonnet-4-6", "max_tokens": 10,
        "messages": [{"role": "user", "content": "hi"}]}).encode(), {"Content-Type": "application/json"})
    try: erg = urllib.request.urlopen(req, timeout=20).status
    except urllib.error.HTTPError as e: erg = e.code
    except Exception as e: erg = repr(e)
    open(os.environ["HOME"] + "/claude.log", "a").write("%s %s\n" % (erg, "resume" if "--resume" in a else "neu"))
for arg in a:
    if arg.startswith("--mcp-config"):
        wert = arg.split("=", 1)[1] if "=" in arg else nach(arg)
        if wert and wert.lstrip().startswith("{"): json.loads(wert)
'''


class Basis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-namen.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.home, self.proj, bin_ = (os.path.join(self.t, n) for n in ("home", "proj", "bin"))
        for d in (self.home, self.proj, bin_):
            os.makedirs(d)
        for name, text in (("claude", CLAUDE), ("tmux", "#!/bin/sh\nexit 1\n")):
            with open(os.path.join(bin_, name), "w") as f:
                f.write(text)
            os.chmod(os.path.join(bin_, name), 0o755)
        self.env = {"HOME": self.home, "PATH": bin_ + ":" + os.environ["PATH"], "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
                    "XDG_CACHE_HOME": self.t + "/cache", "XDG_DATA_HOME": self.t + "/data",
                    "XDG_CONFIG_HOME": self.t + "/cfg", "OWL_BASE_URL": self.url, "CLAU_TMP_BASE": self.t + "/tmp"}
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_UPDATE_CHECK=0\nCLAU_MODEL="owl:137"\nCLAU_BACKEND="claude"\nCLAU_WEBSEARCH="1"\n')
        anfragen.clear()

    def clau(self, eingabe=b"", *args):
        r = subprocess.run(["bash", REPO + "/clau.sh", *args], input=eingabe, cwd=self.proj, env=self.env,
                           capture_output=True, timeout=120)
        aus = (r.stdout + r.stderr).decode("utf-8", "replace")
        for muster in ("Traceback", "unbound variable", "syntax error", "UnicodeEncodeError", "command not found"):
            self.assertNotIn(muster, aus)
        self.assertEqual(r.returncode, 0, aus[-1500:])
        return aus

    def titel(self):
        for d, _, fs in os.walk(self.home + "/.claude/projects"):
            if ".clau-session-titles.json" in fs:
                with open(d + "/.clau-session-titles.json", encoding="utf-8") as f:      # muss gültiges UTF-8 sein
                    return json.load(f)
        return {}

    def pruefe_anfragen(self, anzahl, projekt=None):
        with open(self.home + "/claude.log") as f:
            erg = [z.split()[0] for z in f]
        self.assertEqual(erg, ["200"] * anzahl)
        self.assertEqual(len(anfragen), anzahl)
        for kopf in anfragen:
            x = [(k, v) for k, v in kopf if k.startswith("x-")]
            self.assertLessEqual({k for k, _ in x}, ERLAUBT, "zusätzlicher Header")
            self.assertEqual(len(x), len(dict(x)))
            for k, v in x:
                self.assertRegex(v, r"^[ -~]{1,80}$", k)
            for k in ("x-project", "x-agent-tool", "x-request-context"):
                self.assertIn(k, dict(x))
        if projekt is not None:
            self.assertEqual(dict(anfragen[-1])["x-project"], projekt)

    def nichts_ausgefuehrt(self):
        treffer = [os.path.join(d, f) for d, _, fs in os.walk(self.t) for f in fs if f.startswith("PWNED")]
        self.assertEqual(treffer, [], "Shell-Code aus einem Namen wurde ausgeführt")


class Ablauf(Basis):
    def durchlauf(self, roh):
        tippbar = roh.split(b"\n")[0]
        erwartet = clau_header.anzeigename(tippbar.replace(b"\0", b""))
        if not erwartet:                       # nur Leerzeichen: clau fragt noch einmal
            tippbar, erwartet = tippbar + b"\nErsatz", "Ersatz"
        # 1) neu anlegen
        aus = self.clau(b"n\n" + tippbar + b"\nq\n")
        self.assertEqual(list(self.titel().values()), [erwartet], aus[-800:])
        self.pruefe_anfragen(1, clau_header.header_wert(erwartet))
        # 2) umbenennen (Eingabe), 3) fortsetzen
        neu = clau_header.anzeigename(("R " + erwartet).encode())
        aus = self.clau(b"1\n3\nR " + tippbar.split(b"\n")[-1] + b"\nq\n")
        self.assertEqual(list(self.titel().values()), [neu], aus[-800:])
        aus = self.clau(b"1\n1\nq\n")
        self.assertIn(neu, aus)
        self.pruefe_anfragen(2)
        # Umbenennen über die Kommandozeile (nimmt auch Zeilenumbrüche), dann fortsetzen
        if b"\0" not in roh:
            sid = next(iter(self.titel()))
            self.clau(b"", "--rename", sid, os.fsdecode(roh))
            erw = clau_header.anzeigename(roh)
            self.assertEqual(self.titel().get(sid, ""), erw)
            self.clau(b"1\n1\nq\n")
            self.pruefe_anfragen(3)
        self.clau(b"m\n0\nq\n")                  # Liste und Konfiguration lassen sich weiter laden
        self.nichts_ausgefuehrt()

    def test_auto_modus_hinweis(self):
        """Hinter dem Proxy: Variable gesetzt (kein Hinweis); mit echtem Claude-Modell: nicht angefasst."""
        self.clau(b"n\nauto\nq\n")
        with open(self.home + "/auto.log") as f:
            self.assertEqual(f.read().split(), ["0"])
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_UPDATE_CHECK=0\nCLAU_MODEL="sonnet"\nCLAU_BACKEND="claude"\n')
        self.clau(b"n\nclaude\nq\n")          # neue Session: das Modell des Ordners gilt
        with open(self.home + "/auto.log") as f:
            self.assertEqual(f.read().split(), ["0", "-"])

    def rechte(self):
        with open(self.home + "/rechte.log") as f:
            return f.read().split("\n")[-2]

    @unittest.skipUnless(os.getuid() == 0, "nur als root")
    def test_root_owl_ohne_pruefung(self):
        """Autonomie 0 + root + owl-Modell: Rechte-Option mit IS_SANDBOX=1; abschaltbar; echte Claude-Modelle unberührt."""
        self.clau(b"n\nrechte\nq\n")
        self.assertEqual(self.rechte(), "sandbox=1 bypass=True")
        with open(self.proj + "/.clau.conf", "a") as f:
            f.write('CLAU_OWL_BYPASS="0"\n')
        self.clau(b"1\n1\nq\n")
        self.assertEqual(self.rechte(), "sandbox= bypass=False")
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_UPDATE_CHECK=0\nCLAU_MODEL="sonnet"\nCLAU_BACKEND="claude"\n')
        self.clau(b"n\nechtes-claude\nq\n")
        self.assertEqual(self.rechte(), "sandbox= bypass=False")
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_UPDATE_CHECK=0\nCLAU_MODEL="owl:137"\nCLAU_BACKEND="claude"\nCLAU_INTERACTION_LEVEL="2"\n')
        self.clau(b"n\nstufe2\nq\n")
        self.assertEqual(self.rechte(), "sandbox= bypass=False")

    @unittest.skipUnless(os.getuid() == 0, "nur als root")
    def test_pruefung_je_session_im_aktionsmenue(self):
        self.clau(b"n\nsess\nq\n")
        self.assertEqual(self.rechte(), "sandbox=1 bypass=True")
        aus = self.clau(b"1\np\n0\nq\n")                      # umschalten, ohne zu starten
        self.assertIn("p) Aktionen prüfen: aus — das Modell darf alles, keine Prüfung (Verzeichnis)", aus)
        self.assertIn("Aktionen prüfen: an — der Auto-Modus prüft jede Aktion", aus)
        self.assertIn("(diese Session)", aus)
        self.clau(b"1\n1\nq\n")                                # fortsetzen: jetzt mit Prüfung
        self.assertEqual(self.rechte(), "sandbox= bypass=False")
        self.clau(b"1\np\n1\nq\n")                            # zurückschalten und fortsetzen
        self.assertEqual(self.rechte(), "sandbox=1 bypass=True")
        with open(self.proj + "/.clau.conf", "w") as f:           # echtes Claude-Modell: Punkt gar nicht erst sichtbar
            f.write('CLAU_UPDATE_CHECK=0\nCLAU_MODEL="sonnet"\nCLAU_BACKEND="claude"\n')
        self.clau(b"n\nechtes\nq\n")
        sid = [k for k, v in self.titel().items() if v == "echtes"][0]
        aus = self.clau(b"2\n0\nq\n")
        self.assertNotIn("p) Aktionen prüfen", aus)

    def test_altlast_wird_geheilt(self):
        """Namen aus früheren Versionen: halbes Zeichen in Konfiguration und Titeldatei."""
        self.clau(b"n\nalt\nq\n")
        sid = next(iter(self.titel()))
        pfad = next(d for d, _, fs in os.walk(self.home) if ".clau-session-titles.json" in fs) + "/.clau-session-titles.json"
        with open(pfad, "wb") as f:
            f.write(b'{"%s": "Katzensp\xc3ielLokal", "andere": "bleibt"}' % sid.encode())
        with open(self.proj + "/.clau.conf", "ab") as f:
            f.write(b'CLAU_SESSION_NAME="Katzensp\xc3ielLokal"\n')
        verlauf = pfad.replace(".clau-session-titles.json", sid + ".jsonl")
        with open(verlauf, "rb") as f:
            vorher = f.read()
        aus = self.clau(b"1\n1\nq\n")
        self.assertIn("repariert", aus)
        self.assertEqual(self.titel(), {sid: "Katzensp�ielLokal", "andere": "bleibt"})
        self.assertEqual(dict((k, v) for k, v in anfragen[-1])["x-project"], "Katzensp?ielLokal")
        with open(verlauf, "rb") as f:
            self.assertEqual(f.read(), vorher)

    def test_log_je_sitzung_und_status(self):
        self.clau(b"n\nlog\nq\n")
        self.clau(b"1\n1\nq\n")
        sid = next(iter(self.titel()))
        logs = sorted(os.listdir(self.t + "/cache/clau/proxy"))
        self.assertEqual(len(logs), 2, logs)
        for name in logs:
            self.assertRegex(name, r"^%s-137-\d+\.log$" % sid)
        zeiger = self.t + "/cache/clau/owl_proxy.log"
        self.assertIn(os.path.basename(os.readlink(zeiger)), logs)
        # Status eines lebenden Proxys erscheint im Session-Menü, der eines toten nicht
        pfad = self.t + "/data/clau/usage/%s.status.json" % sid
        for pid, erwartet in ((os.getpid(), True), (2 ** 22 + 1, False)):
            with open(pfad, "w") as f:
                json.dump({"zustand": "queue", "seit": time.time() - 5, "pid": pid}, f)
            self.assertEqual("wartet auf Antwort" in self.clau(b"1\n0\nq\n"), erwartet)

    def test_team_mcp(self):
        """Namen landen als Daten in der MCP-Konfiguration, nie im Python-Quelltext."""
        skript = ('set -euo pipefail; source <(sed -n "/^_owl_mcp_config_base() {/,/^}/p" "$1/clau.sh"); '
                  'team_active() { true; }; team_pi_active() { false; }; _paperless_server_json() { :; }; '
                  'team_exec_model() { echo 121; }; _owl_activity_env() { :; }; '
                  'LLM_STATUS_MCP_SCRIPT=$1/llm_status_mcp.py WEBSEARCH_MCP_SCRIPT=$1/websearch_mcp.py '
                  'OWL_BASE_URL=http://x QQ_USER=u OWL_HDR_PROJECT="$2"; _owl_mcp_config_base')
        name = 'a"b\'\'\'c$(touch PWNED3)\\'
        r = subprocess.run(["bash", "-c", skript, "_", REPO, name], cwd=self.proj, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["mcpServers"]["websearch"]["env"]["OWL_HDR_PROJECT"], name)
        self.nichts_ausgefuehrt()

    def test_tmux_startskript(self):
        """Der Name steht in einer Textdatei und wird beim Anzeigen nie ausgeführt."""
        code = 'source <(sed -n "/^_ist_schlicht() /p;/^_name_sauber() {/,/^}/p;/^_tmux_display_name() {/,/^}/p" "$1/clau.sh"); _tmux_display_name clau-x'
        os.makedirs(self.t + "/cache/clau/tmux")
        with open(self.t + "/cache/clau/tmux/clau-x.name", "wb") as f:
            f.write(NAMEN["shell"] + b"\n")
        r = subprocess.run(["bash", "-c", 'CLAU_DIR="$1"; ' + code, "_", REPO], cwd=self.proj, env=self.env, capture_output=True)
        self.assertEqual(r.stdout.strip(), NAMEN["shell"])
        self.nichts_ausgefuehrt()


for _k, _v in NAMEN.items():
    setattr(Ablauf, "test_name_" + _k, lambda self, v=_v: self.durchlauf(v))


class Proxy(Basis):
    def starte(self, **env):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        e = dict(self.env, OWL_BASE_URL=self.url + "/v1", OWL_MODEL="137", OWL_STATUS_FILE=self.t + "/st.json")
        e.update(env)
        p = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=e,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stderr.close()))
        for _ in range(100):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=1)
                break
            except Exception:
                time.sleep(0.1)
        return "http://127.0.0.1:%d/v1/messages" % port

    def frage(self, url):
        req = urllib.request.Request(url, json.dumps({"model": "m", "max_tokens": 5,
                                     "messages": [{"role": "user", "content": "hi"}]}).encode())
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_kaputte_umgebung(self):
        url = self.starte(OWL_HDR_PROJECT=os.fsdecode(b"Katzensp\xc3ielLokal"), OWL_HDR_USER="a\r\nX-Evil: 1",
                          OWL_HDR_AGENT_TOOL="🐱", OWL_PROXY_USER="Jürgen\n")
        self.assertEqual(self.frage(url)[0], 200)
        k = dict((a, b) for a, b in anfragen[-1])
        self.assertEqual((k["x-project"], k["x-user"], k["x-agent-tool"], k["x-owltrail-user"], k["x-request-context"]),
                         ("Katzensp?ielLokal", "aX-Evil: 1", "?", "Juergen", "unbenannt"))
        self.assertNotIn("x-evil", k)

    def test_nicht_sendbar_wird_400(self):
        os.makedirs(self.t + "/cfg/clau")
        with open(self.t + "/cfg/clau/backends.json", "w") as f:
            json.dump({"137": {"url": self.url + "/v1", "model": "x", "api_key": "geheim日"}}, f)
        url = self.starte(OWL_MODEL="d137")
        code, text = self.frage(url)
        self.assertEqual(code, 400, text)
        self.assertIn("Anfrage wurde nicht gesendet", text)
        self.assertIn("Authorization", text)
        self.assertNotIn("geheim", text)
        self.assertEqual(anfragen, [])
        with open(self.t + "/st.json") as f:
            self.assertEqual(json.load(f)["zustand"], "proxy_fehler")


class Eingabe(Basis):
    def tippe(self, funktion):
        """Tippt in einem Terminal OHNE iutf8: Katzensp, ä, Rücktaste, iel."""
        import termios
        skript = ('CLAU_DIR="%s"; source <(sed -n "/^_ist_schlicht() /p;/^_name_sauber() {/,/^}/p;/^_name_lesen() {/,/^}/p" '
                  '"$CLAU_DIR/clau.sh"); stty -iutf8; echo BEREIT; %s; printf "ERGEBNIS[%%s]\\n" "$NAME_EINGABE"' % (REPO, funktion))
        pid, fd = pty.fork()
        if pid == 0:
            os.execvpe("bash", ["bash", "-c", skript], self.env)
        aus = b""

        def lies(bis):
            nonlocal aus
            ende = time.time() + 15
            while bis not in aus and time.time() < ende:
                if select.select([fd], [], [], 0.2)[0]:
                    try:
                        aus += os.read(fd, 1024)
                    except OSError:
                        break
        lies(b"BEREIT")
        time.sleep(0.5)
        os.write(fd, "Katzenspä".encode() + b"\x7fiel\r")
        lies(b"ERGEBNIS[")
        lies(b"]\r\n")
        os.waitpid(pid, 0)
        return aus.split(b"ERGEBNIS[")[1].split(b"]\r\n")[0]

    def test_ruecktaste_ursache(self):
        self.assertEqual(self.tippe("IFS= read -r NAME_EINGABE"), b"Katzensp\xc3iel")

    def test_ruecktaste_behoben(self):
        self.assertEqual(self.tippe('_name_lesen "Name: "'), b"Katzenspiel")


class Einheit(unittest.TestCase):
    def test_header_wert(self):
        h = clau_header.header_wert
        self.assertEqual(h("Kätzchen Straße ÄÖÜ"), "Kaetzchen Strasse AeOeUe")
        self.assertEqual(h("a\r\nX-Evil: 1"), "aX-Evil: 1")
        self.assertEqual(h("日本語"), "???")
        self.assertEqual(h("   "), "unbenannt")
        self.assertEqual(h(None), "unbenannt")
        self.assertEqual(len(h("ä" * 500)), 80)
        self.assertEqual(h(os.fsdecode(b"Katzensp\xc3ielLokal")), "Katzensp?ielLokal")
        self.assertEqual(h("a\udcc3b"), "a?b")
        self.assertEqual(h("x\ud800y")[0], "x")
        self.assertEqual(h("ä"), "ae")


if __name__ == "__main__":
    unittest.main(verbosity=2)
