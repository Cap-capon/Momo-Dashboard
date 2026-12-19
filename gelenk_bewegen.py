#!/usr/bin/env python3
"""gelenk_bewegen.py – Momo bewegt einzelne Gelenke selbst (Arme, Hände, Kopf), auf Zuruf oder weil er es selbst entscheidet.

seine Gelenke bewegen können. Das gleiche mit den Beinen.“ Bis dahin gab es nur fertige Gesten („Arme hoch“ mit beiden Armen).

Aus einem Wunsch {gelenk: Grad} wird eine Geste im Format von gesten_echt.json: von der Grundstellung langsam hin (TEMPO_GRAD_S),
halten, langsam zurück. Sie läuft über den Gesten-Dirigenten, also mit allen bisherigen Sperren: Not-Aus und Sturz, Arme nur
eingerichtet und im Stand (oder Schalter „Im Ständer“), beim Gehen keine Arme. Grenzen: Bauplan hier, kalibrierte Grenzen und
Kopplungsregeln in arme.py/hals.py in jedem Takt. Beine: nicht hier – die gehören dem Rückenmark (Lauf-Policy), siehe Übergabe.
"""
import re

import gelenke as G

FPS = 30
TEMPO_GRAD_S = 40.0          # so schnell fährt ein Gelenk hin und zurück (Gesten: Arme 120, Kopf 30)
KOPF_TEMPO_GRAD_S = 25.0
HALTEN_S = (0.5, 30.0)       # so lange darf er eine Stellung halten
HALTEN_VORGABE_S = 4.0

RUHE = {"neck_pitch": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0, "antenne_l": 10.0, "antenne_r": 10.0,
        "arm_l_1": 0.0, "arm_l_2": 8.0, "arm_l_3": -45.0, "arm_l_4": 0.0, "arm_l_5": 0.0,
        "arm_r_1": 0.0, "arm_r_2": 8.0, "arm_r_3": -45.0, "arm_r_4": 0.0, "arm_r_5": 0.0}
KOPF = ("neck_pitch", "head_pitch", "head_yaw", "head_roll")
ARME = tuple(f"arm_{s}_{i}" for s in "lr" for i in range(1, 6))
GELENKE = KOPF + ARME

# Bedeutung fürs Gehirn (Momos Sicht: links = Momos linke Seite)
BEDEUTUNG = {
    "arm_l_1": "linke Schulter vor/hoch: 0 = Arm hängt, −60 = nach vorn, −120 = ganz nach oben",
    "arm_r_1": "rechte Schulter vor/hoch: 0 = Arm hängt, −60 = nach vorn, −120 = ganz nach oben",
    "arm_l_2": "linker Arm seitlich abspreizen: 8 = am Körper, 70 = weit zur Seite",
    "arm_r_2": "rechter Arm seitlich abspreizen: 8 = am Körper, 70 = weit zur Seite",
    "arm_l_3": "linker Ellbogen: −45 = Grundstellung angewinkelt, 0 = gestreckt, −110 = ganz gebeugt",
    "arm_r_3": "rechter Ellbogen: −45 = Grundstellung angewinkelt, 0 = gestreckt, −110 = ganz gebeugt",
    "arm_l_4": "linkes Handgelenk drehen: −90 … 90",
    "arm_r_4": "rechtes Handgelenk drehen: −90 … 90",
    "arm_l_5": "linke Hand/Greifer: 0 = zu, −90 = ganz offen",
    "arm_r_5": "rechte Hand/Greifer: 0 = zu, −90 = ganz offen",
    "head_yaw": "Kopf drehen: + = nach links, − = nach rechts",
    "head_pitch": "Kopf nicken: + = nach oben, − = nach unten",
    "head_roll": "Kopf zur Seite neigen: + = links, − = rechts",
    "neck_pitch": "Hals: nur kleine Werte, nahe 0 lassen",
}


def grenzen(n):
    b = G.BAUPLAN[n]
    return float(b[3]), float(b[4])


def wunsch_pruefen(wunsch):
    """{gelenk: grad} → (sauber, fehler). Unbekannte Gelenke und keine Zahl: Fehler; Werte in die Bauplan-Grenzen geklemmt."""
    sauber, fehler = {}, []
    for n, w in (wunsch or {}).items():
        if n not in GELENKE: fehler.append(f"{n} kenne ich nicht"); continue
        try: w = float(w)
        except (TypeError, ValueError): fehler.append(f"{n}: keine Zahl"); continue
        if w != w: fehler.append(f"{n}: keine Zahl"); continue
        lo, hi = grenzen(n)
        sauber[n] = max(lo, min(hi, w))
    return sauber, fehler


def geste(wunsch, halten_s=HALTEN_VORGABE_S, name="Gelenke bewegen"):
    """Geste im Format von gesten_echt.json: Grundstellung → Ziel → halten → Grundstellung. → dict oder None (nichts zu tun)."""
    ziel, _ = wunsch_pruefen(wunsch)
    if not ziel: return None
    halten_s = max(HALTEN_S[0], min(HALTEN_S[1], float(halten_s or HALTEN_VORGABE_S)))
    hin = max(0.6, max(abs(w - RUHE[n]) / (KOPF_TEMPO_GRAD_S if n in KOPF else TEMPO_GRAD_S) for n, w in ziel.items()))
    weg = [(0.0, RUHE), (hin, dict(RUHE, **ziel)), (hin + halten_s, dict(RUHE, **ziel)), (2 * hin + halten_s, RUHE)]
    dauer = weg[-1][0]
    bilder = []
    for i in range(int(dauer * FPS) + 1):
        t = i / FPS
        for (t0, a), (t1, b) in zip(weg, weg[1:]):
            if t0 <= t <= t1:
                u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
                u = u * u * (3 - 2 * u)                     # weich anfahren und abbremsen
                bilder.append({k: round(a[k] + (b[k] - a[k]) * u, 2) for k in RUHE}); break
    return {"gruppe": "Gelenke", "text": name, "dauer": round(dauer, 3), "fps": FPS, "bilder": bilder,
            "arme": any(n in ARME for n in ziel), "beim_gehen": not any(n in ARME for n in ziel), "display": None, "ziel": ziel}


def werkzeug():
    """Werkzeug „bewegen“ fürs große Gehirn."""
    text = "; ".join(f"{n} ({grenzen(n)[0]:.0f} bis {grenzen(n)[1]:.0f}): {BEDEUTUNG[n]}" for n in GELENKE)
    return {"type": "function", "function": {
        "name": "bewegen",
        "description": "Einzelne eigene Gelenke bewegen (Arm heben, Hand öffnen, Ellbogen strecken, Kopf drehen), wenn dich jemand darum "
                       "bittet oder du es selbst willst. Momo fährt langsam hin, hält die Stellung und geht dann von selbst in die "
                       "Grundstellung zurück. Nur Arme/Hände/Kopf, die Beine nicht. Gelenke in Grad: " + text,
        "parameters": {"type": "object", "properties": {
            "gelenke": {"type": "object", "description": "gelenk → Grad, z. B. {\"arm_r_1\": -120} für rechten Arm hoch",
                        "additionalProperties": {"type": "number"}},
            "halten_s": {"type": "number", "description": "so lange halten (0,5 bis 30 s, sonst 4 s)"}},
            "required": ["gelenke"]}}}


# ───────── schneller Weg ohne Sprachmodell: kurze, eindeutige Bitten ─────────
_SEITE = r"(?P<seite>recht\w*|link\w*|beide\w*)"
_ZERO = r"^\W*(?:(?:hey|hallo|ok|okay)\s+)?(?:momo\W+)?(?:bitte\s+|mal\s+)*"
SPRACHE = [
    (re.compile(_ZERO + r"(?:heb|hebe)\w*\s+(?:mal\s+)?(?:deinen\s+|den\s+)?" + _SEITE + r"\s+arm(?:\s+(?:hoch|an))?\W*(?:bitte|momo)?\W*$", re.I),
     {"arm_{s}_1": -120.0}),
    (re.compile(_ZERO + r"(?:deinen\s+|den\s+)?" + _SEITE + r"\s+arm\s+(?:hoch|nach oben)\W*(?:bitte|momo)?\W*$", re.I), {"arm_{s}_1": -120.0}),
    (re.compile(_ZERO + r"(?:streck|strecke)\w*\s+(?:mal\s+)?(?:deinen\s+|den\s+)?" + _SEITE + r"\s+arm(?:\s+(?:aus|nach vorn\w*))?\W*(?:bitte|momo)?\W*$", re.I),
     {"arm_{s}_1": -70.0, "arm_{s}_3": 0.0}),
    (re.compile(_ZERO + r"(?:öffne|oeffne|mach)\w*\s+(?:mal\s+)?(?:deine\s+|die\s+)?" + _SEITE + r"\s+hand(?:\s+auf)?\W*(?:bitte|momo)?\W*$", re.I),
     {"arm_{s}_1": -40.0, "arm_{s}_5": -90.0}),
    (re.compile(_ZERO + r"(?:schließ|schliess|schließe|schliesse)\w*\s+(?:mal\s+)?(?:deine\s+|die\s+)?" + _SEITE + r"\s+hand\W*(?:bitte|momo)?\W*$", re.I),
     {"arm_{s}_5": 0.0}),
    (re.compile(_ZERO + r"(?:dreh|drehe)\w*\s+(?:mal\s+)?(?:deinen\s+|den\s+)?kopf\s+nach\s+(?P<kseite>links|rechts)\W*(?:bitte|momo)?\W*$", re.I),
     {"head_yaw": "{k}30"}),
]


def aus_text(text):
    """Kurze Bitte („heb deinen rechten Arm“, „öffne deine linke Hand“, „dreh den Kopf nach links“) → {gelenk: grad} oder None."""
    t = str(text or "").strip()
    if not t or "?" in t or len(t) > 80: return None
    for r, muster in SPRACHE:
        m = r.match(t)
        if not m: continue
        d = m.groupdict()
        seiten = "lr" if (d.get("seite") or "").lower().startswith("beide") else ("r" if (d.get("seite") or "").lower().startswith("recht") else "l")
        aus = {}
        for k, v in muster.items():
            if "{k}" in str(v): aus[k] = (30.0 if d["kseite"].lower() == "links" else -30.0); continue
            for s in seiten: aus[k.format(s=s)] = v
        return aus
    return None


BEIN_GRAD = 8.0
BEIN_TEMPO_GRAD_S = 8.0
BEIN_TEILE = {r"knie": "knee", r"(?:fuß|fuss|fußgelenk|fussgelenk|knöchel|knoechel|sprunggelenk)": "ankle",
              r"hüfte|huefte|oberschenkel": "hip_pitch"}
BEIN_SPRACHE = re.compile(_ZERO + r"(?:beweg|bewege|wackel|wackle|wackele)\w*\s+(?:mal\s+)?(?:mit\s+)?(?:deinem|deinen|dein|deine|dem|den|das|die)?\s*"
                          r"(?P<seite>recht\w*|link\w*)\s+(?P<teil>[a-zäöüß]+)\W*(?:bitte|momo)?\W*$", re.I)
BEIN_NAME = {"knee": "Knie", "ankle": "Fußgelenk", "hip_pitch": "Hüfte"}


def bein_aus_text(text):
    """„wackel mit deinem linken Knie“ → "left_knee" oder None."""
    t = str(text or "").strip()
    if not t or "?" in t or len(t) > 80: return None
    m = BEIN_SPRACHE.match(t)
    if not m: return None
    teil = next((v for k, v in BEIN_TEILE.items() if re.fullmatch(k, m["teil"], re.I)), None)
    if teil is None: return None
    return ("right_" if m["seite"].lower().startswith("recht") else "left_") + teil


def bein_pruefen(n, z, jetzt, staender, lauf_art, werkstatt, frisch_s=0.5):
    """Darf Momo dieses Beingelenk jetzt wackeln? → (ok, Grund)."""
    if n not in G.BAUPLAN or n not in getattr(G, "BEINE", ()): return False, "Dieses Gelenk kenne ich nicht"
    if not staender: return False, "Meine Beine bewege ich nur, wenn ich im Ständer hänge (Schalter auf der Seite Gesten)"
    if werkstatt is not None: return False, "Gerade werden meine Gelenke eingerichtet"
    if lauf_art not in (None, "aus"): return False, "Erst Laufen und Stehen ausschalten"
    if not z or jetzt - z.get("_t", -1e9) > frisch_s: return False, "Mein Rückenmark meldet sich gerade nicht"
    if z.get("fall") or z.get("stop"): return False, "Not-Aus oder Sturz: keine Bewegung"
    if z.get("mode") != "torque_off": return False, "Meine Beine haben gerade Kraft, so bewege ich sie nicht einzeln"
    links, teil = n.startswith("left"), n.split("_", 1)[1]
    if teil == "hip_pitch": return True, f"meine {'linke' if links else 'rechte'} Hüfte"
    return True, f"mein {'linkes' if links else 'rechtes'} {BEIN_NAME[teil]}"
