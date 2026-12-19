"""netzschutz.py – Dashboard im WLAN nur verschlüsselt (, Prüfung „Momo zum Download“: im WLAN ging das Passwort lesbar
durchs Netz).

Zwei Ports: der gewohnte (8080) und HTTPS (8443). Über Tailscale (100.64.0.0/10, fd7a:115c:a1e0::/48) und vom Gerät selbst (auch Tailscale
Serve) bleibt 8080 wie bisher: Tailscale verschlüsselt selbst (und verwirft 100.64.0.0/10 von anderen Schnittstellen; ist Tailscale aus
oder ohne netfilter, oder vergibt ein WLAN selbst 100.64-Adressen, gilt das nicht). Selbst signiert heißt: schützt gegen Mitlesen, nicht
gegen einen Angreifer mitten in der Leitung; den Fingerabdruck nennt das Protokoll beim Start. Der bessere Weg bleibt Tailscale. Jeder andere Absender auf 8080 bekommt nur eine Umleitung auf
https://…:8443, die Seite selbst nicht. Das Zertifikat erzeugt jeder Momo beim ersten Start selbst (openssl, selbst signiert, 10 Jahre),
nichts davon liegt im Code. Klappt das nicht, läuft 8080 wie bisher weiter und das Protokoll sagt warum: aussperren ist schlimmer.
"""
import fcntl, hashlib, html, ipaddress, os, socket, ssl, subprocess, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HTTPS_PORT = int(os.environ.get("MOMO_HTTPS_PORT", "8443"))
ORDNER = os.environ.get("MOMO_TLS_ORDNER", "/opt/momo/tls")
VERTRAUT = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "::1/128", "100.64.0.0/10", "fd7a:115c:a1e0::/48")]
_L = threading.Lock()
_GEMELDET = set()


def _melden(text):
    if text not in _GEMELDET: _GEMELDET.add(text); print(f"  Netzschutz: {text}", flush=True)


def vertraut(adresse):
    """Vom Gerät selbst oder über Tailscale? Tailscale verwirft selbst Pakete mit 100.64.0.0/10 von anderen Schnittstellen."""
    try:
        a = ipaddress.ip_address(str(adresse).split("%")[0])
        if getattr(a, "ipv4_mapped", None): a = a.ipv4_mapped
        return any(a in n for n in VERTRAUT)
    except ValueError: return False


def _namen():
    h = socket.gethostname()
    return [h, h + ".local", "localhost"]


def _passt(crt, key):
    try: ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(crt, key); return True
    except (ssl.SSLError, OSError): return False


def fingerabdruck(crt):
    """SHA-256 des Zertifikats, wie ihn der Browser unter „Zertifikat anzeigen“ zeigt: daran erkennt man das echte von einem untergeschobenen."""
    try:
        with open(crt, encoding="ascii") as f: der = ssl.PEM_cert_to_DER_cert(f.read())
        h = hashlib.sha256(der).hexdigest().upper(); return ":".join(h[i:i + 2] for i in range(0, len(h), 2))
    except Exception: return None


def zertifikat(ordner=ORDNER):
    """→ (crt, key) oder None. Erzeugt beides beim ersten Aufruf (oder wenn das Paar nicht zusammenpasst); der Schlüssel ist nur für
    den Nutzer von Momo lesbar. Dashboard und Einschalt-Dienst sind zwei Prozesse: die Dateisperre lässt nur einen erzeugen."""
    crt, key = os.path.join(ordner, "momo.crt"), os.path.join(ordner, "momo.key")
    with _L:
        try:
            os.makedirs(ordner, mode=0o700, exist_ok=True)
            with open(os.path.join(ordner, ".sperre"), "w") as sp:
                fcntl.flock(sp, fcntl.LOCK_EX)
                if os.path.exists(crt) and os.path.exists(key) and _passt(crt, key): return crt, key
                tmp_c, tmp_k = f"{crt}.{os.getpid()}", f"{key}.{os.getpid()}"
                san = ",".join("DNS:" + n for n in _namen())
                basis = ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "3650",
                         "-subj", "/CN=" + socket.gethostname(), "-keyout", tmp_k, "-out", tmp_c]
                r = subprocess.run(basis + ["-addext", "subjectAltName=" + san], capture_output=True, timeout=60)
                if r.returncode != 0: r = subprocess.run(basis, capture_output=True, timeout=60)     # altes openssl ohne -addext
                if r.returncode != 0:
                    for t in (tmp_c, tmp_k):
                        if os.path.exists(t): os.unlink(t)
                    _melden("Zertifikat nicht erzeugt: " + r.stderr.decode(errors="replace").strip()[-160:]); return None
                os.chmod(tmp_k, 0o600); os.replace(tmp_k, key); os.replace(tmp_c, crt)
                _melden(f"Zertifikat erzeugt in {ordner}")
                return crt, key
        except Exception as e:
            _melden(f"Zertifikat nicht erzeugt: {type(e).__name__}: {str(e)[:120]}"); return None


def kontext(ordner=ORDNER):
    z = zertifikat(ordner)
    if not z: return None
    try:
        k = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); k.minimum_version = ssl.TLSVersion.TLSv1_2; k.load_cert_chain(*z); return k
    except Exception as e:
        _melden(f"Zertifikat unbrauchbar: {type(e).__name__}: {str(e)[:120]}"); return None


class _Umleiten(BaseHTTPRequestHandler):
    """Antwort auf 8080 für Absender außerhalb von Tailscale: nur der Verweis auf HTTPS, keine Seite und keine Anmeldung."""
    def log_message(self, *a): pass

    def _weiter(self):
        host = (self.headers.get("Host") or "").strip()
        if host.startswith("["): host = host[:host.find("]") + 1] if "]" in host else ""
        else: host = host.split(":")[0]
        if not host or not all(c.isalnum() or c in ".-:[]" for c in host): host = socket.gethostname() + ".local"
        ziel = f"https://{host}:{self.server.https_port}{self.path if self.path.startswith('/') else '/'}"
        z = html.escape(ziel)
        b = f'<!doctype html><meta charset="utf-8"><p>Im WLAN ist das Dashboard nur verschlüsselt erreichbar: <a href="{z}">{z}</a></p>'.encode()
        self.send_response(308); self.send_header("Location", ziel); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.send_header("Connection", "close"); self.end_headers()
        if self.command != "HEAD": self.wfile.write(b)

    do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = _weiter


class _Http(ThreadingHTTPServer):
    daemon_threads = True

    def finish_request(self, request, client_address):
        if self.https_port and not vertraut(client_address[0]): _Umleiten(request, client_address, self)
        else: self.RequestHandlerClass(request, client_address, self)


class _Https(ThreadingHTTPServer):
    """Handschlag im Faden der Verbindung, nicht in accept(): ein langsamer Absender hält sonst alle anderen auf."""
    daemon_threads = True

    def finish_request(self, request, client_address):
        request.settimeout(15)
        try: s = self.kontext.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError): return
        s.settimeout(None)
        self.RequestHandlerClass(s, client_address, self)


def server(port, handler, host="0.0.0.0", https_port=HTTPS_PORT, ordner=ORDNER):
    """Startet HTTP auf port und, wenn möglich, HTTPS auf https_port. → Liste der laufenden Server (zum Stoppen)."""
    k = kontext(ordner) if https_port else None
    alle = []
    if k is not None:
        try:
            s = _Https((host, https_port), handler); s.kontext = k; alle.append(s)
        except OSError as e: _melden(f"HTTPS-Port {https_port} nicht frei ({e.strerror})"); k = None
    h = _Http((host, port), handler); h.https_port = https_port if k is not None else 0; alle.insert(0, h)
    if k is None: _melden("ohne HTTPS: im WLAN geht das Passwort unverschlüsselt durchs Netz (über Tailscale verschlüsselt)")
    else: _melden(f"HTTPS auf {https_port}, Fingerabdruck des Zertifikats {fingerabdruck(os.path.join(ordner, 'momo.crt'))}")
    for s in alle: threading.Thread(target=s.serve_forever, daemon=True).start()
    return alle


def stoppen(alle):
    for s in alle or []:
        try: s.shutdown(); s.server_close()
        except Exception: pass
