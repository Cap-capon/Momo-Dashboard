"""luefter.py – Lüfter des Jetson im Dashboard (Seite „Körper“) umstellen, bleibt nach einem Neustart so.

Kühlung reicht nicht, der Lüfter soll per Software hochgestellt werden können, und die Einstellung muss einen
Neustart überleben, an wie aus. Der Lüfter gehört nvfancontrol (NVIDIA): Die Stufe steht in /etc/nvfancontrol.conf
(FAN_DEFAULT_PROFILE) und gilt dadurch auch nach dem Neustart. Umstellen darf nur /usr/local/bin/momo-luefter (dienst_einrichten.sh,
sudo-Regel nur für genau dieses Programm).
"""
import glob, re, subprocess

KONF = "/etc/nvfancontrol.conf"
STUFEN = {"leise": "quiet", "kuehl": "cool", "voll": "voll"}       # leise = ab Werk (NVIDIA)
NAMEN = {"leise": "leise (ab Werk)", "kuehl": "kühl", "voll": "immer voll"}


def _lies(pfad):
    try:
        with open(pfad) as f: return f.read()
    except OSError: return None


def stand():
    """→ {"stufe": "leise" | "kuehl" | "voll" | None, "pwm_prozent": int | None, "stufen": [...]}"""
    m = re.search(r"^\s*FAN_DEFAULT_PROFILE\s+(\S+)", _lies(KONF) or "", re.M)
    profil = m.group(1) if m else None
    stufe = next((s for s, p in STUFEN.items() if p == profil), None)
    pwm = None
    for p in sorted(glob.glob("/sys/devices/platform/pwm-fan/hwmon/hwmon*/pwm1")):
        w = _lies(p)
        if w and w.strip().isdigit(): pwm = round(int(w) * 100 / 255); break
    return {"stufe": stufe, "pwm_prozent": pwm, "stufen": [{"id": s, "name": NAMEN[s]} for s in STUFEN]}


def setzen(stufe):
    """→ None oder Fehlertext."""
    if stufe not in STUFEN: return "unbekannte Stufe"
    try: p = subprocess.run(["sudo", "-n", "/usr/local/bin/momo-luefter", stufe], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e: return f"Lüfter nicht umgestellt: {type(e).__name__}"
    if p.returncode != 0: return "Lüfter nicht umgestellt: " + ((p.stderr or p.stdout).strip()[-160:] or f"Fehler {p.returncode}") + " (einmal momo_update.sh laufen lassen)"
    return None
