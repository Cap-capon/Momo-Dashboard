"""Schutz im Netz: Dashboard im WLAN nur HTTPS, vital.json des Pi nur mit Schlüssel, Firewall-Regeln."""
import os as _os, sys as _sys
if not _os.path.isdir(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "rueckenmark")):
    print("übersprungen: braucht Momo-Spine als Ordner „rueckenmark“ daneben (README, Installation)"); _sys.exit(0)
import http.client, json, os, socket, ssl, stat, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler

HIER = os.path.dirname(os.path.abspath(__file__)); INB = os.path.dirname(HIER)
sys.path.insert(0, INB); sys.path.insert(0, os.path.join(os.path.dirname(INB), "rueckenmark"))
FEHLER = []


def check(name, ok, info=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {info}"))
    if not ok: FEHLER.append(name)


def frei():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


import netzschutz as N
import anmeldung

print("Wer gilt als vertraut")
for a, soll in (("127.0.0.1", True), ("::1", True), ("100.64.0.10", True), ("100.64.0.1", True), ("100.128.0.1", False),
                ("fd7a:115c:a1e0::5", True), ("::ffff:100.101.1.2", True), ("192.168.178.20", False), ("10.0.0.5", False), ("unsinn", False)):
    check(f"{a}: {'vertraut' if soll else 'nur HTTPS'}", N.vertraut(a) == soll)

print("Zertifikat erzeugt Momo selbst")
d = tempfile.mkdtemp()
z = N.zertifikat(d)
check("Zertifikat und Schlüssel da", z is not None and all(os.path.exists(x) for x in z), z)
check("Schlüssel nur für den Nutzer lesbar", z is not None and stat.S_IMODE(os.stat(z[1]).st_mode) == 0o600, oct(os.stat(z[1]).st_mode) if z else "")
alt = open(z[1], "rb").read()
check("zweiter Aufruf erzeugt nichts neu", N.zertifikat(d) == z and open(z[1], "rb").read() == alt)
d2 = tempfile.mkdtemp(); z2 = N.zertifikat(d2); open(z2[0], "w").write(open(z[0]).read())       # Paar passt nicht mehr zusammen
check("unpassendes Paar wird neu erzeugt", N.zertifikat(d2) == z2 and N._passt(*z2))
check("Fingerabdruck im Format des Browsers", len(N.fingerabdruck(z[0]) or "") == 95)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps({"pfad": self.path, "tls": isinstance(self.connection, ssl.SSLSocket), "sicher": anmeldung._sicher(self)}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    do_POST = do_GET


print("Über Tailscale oder vom Gerät: 8080 wie bisher")
p, ps = frei(), frei()
alle = N.server(p, H, host="127.0.0.1", https_port=ps, ordner=d)
check("zwei Server laufen (HTTP und HTTPS)", len(alle) == 2)
with urllib.request.urlopen(f"http://127.0.0.1:{p}/bewegung") as r: a = json.loads(r.read())
check("Seite kommt, ohne Secure-Cookie", a == {"pfad": "/bewegung", "tls": False, "sicher": ""}, a)

print("Aus dem WLAN: nur Umleitung auf HTTPS")
echt = N.vertraut; N.vertraut = lambda adr: False
for meth in ("GET", "POST"):
    c = http.client.HTTPConnection("127.0.0.1", p, timeout=5); c.request(meth, "/anmelden?x=1", body=b"pw=geheim" if meth == "POST" else None, headers={"Host": "momo.local:8080"})
    r = c.getresponse(); body = r.read()
    check(f"{meth}: 308 auf https://momo.local:{ps}/anmelden?x=1", r.status == 308 and r.getheader("Location") == f"https://momo.local:{ps}/anmelden?x=1", (r.status, r.getheader("Location")))
    check(f"{meth}: keine Seite, kein Formular", b"pfad" not in body)
c = http.client.HTTPConnection("127.0.0.1", p, timeout=5); c.request("GET", "/", headers={"Host": "evil.example/@x"}); r = c.getresponse(); r.read()
check("unsinniger Host: Umleitung auf den eigenen Namen", r.getheader("Location", "").startswith("https://" + socket.gethostname()), r.getheader("Location"))
c = http.client.HTTPConnection("127.0.0.1", p, timeout=5); c.request("GET", '/"><svg/onload=x>', headers={"Host": "momo.local"}); r = c.getresponse(); body = r.read()
check("Umleitungsseite maskiert den Pfad", b"<svg" not in body, body[:200])
c = http.client.HTTPConnection("127.0.0.1", p, timeout=5); c.request("GET", "/", headers={"Host": "[fe80::1]:8080"}); r = c.getresponse(); r.read()
check("IPv6-Adresse im Host bleibt in Klammern", r.getheader("Location") == f"https://[fe80::1]:{ps}/", r.getheader("Location"))
k = ssl.create_default_context(); k.check_hostname = False; k.verify_mode = ssl.CERT_NONE
with urllib.request.urlopen(f"https://127.0.0.1:{ps}/bewegung", context=k) as r: a = json.loads(r.read())
check("HTTPS liefert die Seite, Cookies mit Secure", a == {"pfad": "/bewegung", "tls": True, "sicher": "; Secure"}, a)
s = socket.create_connection(("127.0.0.1", ps)); time.sleep(0.3)
t0 = time.time()
with urllib.request.urlopen(f"https://127.0.0.1:{ps}/x", context=k, timeout=5) as r: r.read()
check("ein stummer Absender hält andere nicht auf", time.time() - t0 < 2, time.time() - t0); s.close()
N.vertraut = echt
N.stoppen(alle)

print("Ohne Zertifikat: kein Aussperren")
p2 = frei()
alle = N.server(p2, H, host="127.0.0.1", https_port=frei(), ordner="/dev/null/geht_nicht")
N.vertraut = lambda adr: False
with urllib.request.urlopen(f"http://127.0.0.1:{p2}/x") as r: a = json.loads(r.read())
check("nur HTTP, Seite kommt weiter", len(alle) == 1 and a["pfad"] == "/x", (len(alle), a))
N.vertraut = echt; N.stoppen(alle)

print("vital.json des Pi nur mit Schlüssel")
import vital as V, rueckenmark as R
sd = tempfile.mkdtemp(); sdat = os.path.join(sd, "vital_schluessel")
s1 = V.schluessel(sdat)
check("Pi legt Schlüssel an, nur für den Nutzer lesbar", s1 and len(s1) == 64 and stat.S_IMODE(os.stat(sdat).st_mode) == 0o600)
check("Rückenmark liest denselben", R.vital_schluessel(sdat) == s1 and V.schluessel(sdat) == s1)
sd2 = tempfile.mkdtemp(); sdat2 = os.path.join(sd2, "vital_schluessel")
check("Rückenmark legt an, vital.py liest denselben", R.vital_schluessel(sdat2) == V.schluessel(sdat2))
pv = frei()
pr = subprocess.Popen([sys.executable, os.path.join(INB, "vital.py"), "--dienst", str(pv)], env=dict(os.environ, MOMO_VITAL_SCHLUESSEL=sdat),
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        try: socket.create_connection(("127.0.0.1", pv), timeout=0.2).close(); break
        except OSError: time.sleep(0.2)
    for pfad in ("/vital.json", "/vital", "/vital.json?seite=1"):
        try: urllib.request.urlopen(f"http://127.0.0.1:{pv}{pfad}"); code = 200
        except urllib.error.HTTPError as e: code = e.code
        check(f"ohne Schlüssel {pfad}: 401", code == 401, code)
    try: urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{pv}/vital.json", headers={V.KOPF: "falsch"})); code = 200
    except urllib.error.HTTPError as e: code = e.code
    check("falscher Schlüssel: 401", code == 401, code)
    V.RUECKENMARK = f"http://127.0.0.1:{pv}"
    V._VS[0] = None; V._schluessel_holen = lambda: None
    a = V.rueckenmark()
    check("Jetson ohne Schlüssel vom Rückenmark: klare Meldung", "Schlüssel" in a.get("fehlt", ""), a)
    geholt = []; V._schluessel_holen = lambda: geholt.append(1) or s1
    a = V.rueckenmark()
    check("Jetson holt den Schlüssel über die Leitung, dann Werte", "fehlt" not in a and isinstance(a, dict) and geholt == [1], a)
    a = V.rueckenmark()
    check("danach ohne neues Holen", "fehlt" not in a and geholt == [1], geholt)
finally:
    pr.terminate(); pr.wait()


class Leitung:
    def __init__(s): s.raus = []
    def senden(s, e): s.raus.append(e)


print("Rückenmark gibt den Schlüssel über die Leitung heraus")
os.environ["MOMO_VITAL_SCHLUESSEL"] = sdat
rm = R.Rueckenmark.__new__(R.Rueckenmark) if hasattr(R, "Rueckenmark") else None
if rm is not None:
    rm.l = Leitung(); rm.nachricht({"t": "werkstatt", "op": "vital_schluessel"}, 0.0)
    check("Antwort mit Schlüssel", rm.l.raus == [{"t": "werkstatt", "op": "vital_schluessel", "ok": True, "schluessel": s1}], rm.l.raus)
else:
    check("Klasse Rueckenmark gefunden", False, [n for n in dir(R) if n[0].isupper()][:20])

print("Firewall-Regeln")
q = open(os.path.join(INB, "momo_firewall.sh"), encoding="utf-8").read()
for teil in ('iifname "tailscale0" accept', "tcp dport { 22, 8080, 8443 } accept", "policy drop", "ct state established,related accept",
             "udp dport 41641 accept", "udp dport 5353 accept", "--on-active=$RUECKWEG_S", "-c -f"):
    check(f"enthält {teil}", teil in q)
r = subprocess.run(["sh", "-n", os.path.join(INB, "momo_firewall.sh")], capture_output=True)
check("Skript ohne Syntaxfehler", r.returncode == 0, r.stderr)
de = open(os.path.join(INB, "dienst_einrichten.sh"), encoding="utf-8").read(); mu = open(os.path.join(INB, "momo_update.sh"), encoding="utf-8").read()
check("Einrichtung: Firewall nur zur Probe, sudo nur für bestaetigen/stand", "momo-firewall an" in de and "NOPASSWD: /usr/local/bin/momo-firewall bestaetigen, /usr/local/bin/momo-firewall stand" in de)
check("Update bestätigt über eine wirklich neue Verbindung, nur nach fertiger Einrichtung", "ControlMaster=no" in mu and "PIPESTATUS[0]" in mu)

print("\nALLES GRÜN" if not FEHLER else f"\n{len(FEHLER)} FEHLER")
