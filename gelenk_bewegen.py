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
TEMPO_GRAD_S = 80.0          # so schnell fährt ein Gelenk hin und zurück (Gesten: Arme 120, Kopf 30); 40 → 80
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


STUFE_HALTEN_S = 0.5           # Zwischenstufen (Greifer auf → zu, Handgelenk hin → her) so kurz halten


def geste(wunsch, halten_s=HALTEN_VORGABE_S, name="Gelenke bewegen"):
    """Geste im Format von gesten_echt.json: Grundstellung → Ziel → halten → Grundstellung. → dict oder None (nichts zu tun).
    wunsch: {gelenk: grad} oder eine Liste davon."""
    stufen = wunsch if isinstance(wunsch, (list, tuple)) else [wunsch]
    stufen = [z for z in (wunsch_pruefen(w)[0] for w in stufen) if z]
    if not stufen: return None
    halten_s = max(HALTEN_S[0], min(HALTEN_S[1], float(halten_s or HALTEN_VORGABE_S)))

    def fahrt(a, b):
        return max(0.6, max(abs(b[n] - a[n]) / (KOPF_TEMPO_GRAD_S if n in KOPF else TEMPO_GRAD_S) for n in RUHE))

    weg, t, vor = [(0.0, RUHE)], 0.0, RUHE
    for i, z in enumerate(stufen):
        ziel = dict(RUHE, **z)
        t += fahrt(vor, ziel); weg.append((t, ziel))
        t += halten_s if i == len(stufen) - 1 else STUFE_HALTEN_S; weg.append((t, ziel))
        vor = ziel
    t += fahrt(vor, RUHE); weg.append((t, RUHE))
    dauer = weg[-1][0]
    bilder = []
    for i in range(int(dauer * FPS) + 1):
        t = i / FPS
        for (t0, a), (t1, b) in zip(weg, weg[1:]):
            if t0 <= t <= t1:
                u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
                u = u * u * (3 - 2 * u)                     # weich anfahren und abbremsen
                bilder.append({k: round(a[k] + (b[k] - a[k]) * u, 2) for k in RUHE}); break
    alle = {}
    for z in stufen: alle.update(z)
    return {"gruppe": "Gelenke", "text": name, "dauer": round(dauer, 3), "fps": FPS, "bilder": bilder,
            "arme": any(n in ARME for n in alle), "beim_gehen": not any(n in ARME for n in alle), "display": None, "ziel": alle}


def werkzeug():
    """Werkzeug „bewegen“ fürs große Gehirn."""
    text = "; ".join(f"{n} ({grenzen(n)[0]:.0f} bis {grenzen(n)[1]:.0f}): {BEDEUTUNG[n]}" for n in GELENKE)
    return {"type": "function", "function": {
        "name": "bewegen",
        "description": "Einzelne eigene Gelenke bewegen, wenn dich jemand darum bittet oder du es selbst willst: Arm heben, nach vorn "
                       "oder zur Seite, Ellbogen beugen/strecken, Handgelenk drehen (arm_l_4/arm_r_4), Greifer/Hand öffnen und schließen "
                       "(arm_l_5/arm_r_5), Kopf drehen, nicken, neigen. Mehrere Gelenke gleichzeitig gehen. Für eine Folge (z. B. Greifer "
                       "auf und wieder zu, Handgelenk hin und her) gib stufen an. Momo fährt hin, hält die letzte Stellung und geht dann "
                       "von selbst in die Grundstellung zurück. Nur Arme/Hände/Kopf, die Beine nicht. Rufe das Werkzeug wirklich auf, "
                       "bevor du sagst, dass du dich bewegst. Gelenke in Grad: " + text,
        "parameters": {"type": "object", "properties": {
            "gelenke": {"type": "object", "description": "gelenk → Grad, z. B. {\"arm_r_1\": -120} für rechten Arm hoch",
                        "additionalProperties": {"type": "number"}},
            "stufen": {"type": "array", "description": "statt gelenke: mehrere Stellungen nacheinander, z. B. [{\"arm_r_5\": -90}, "
                       "{\"arm_r_5\": 0}] für Greifer auf und zu", "items": {"type": "object", "additionalProperties": {"type": "number"}}},
            "halten_s": {"type": "number", "description": "so lange halten (0,5 bis 30 s, sonst 4 s)"}}}}}


# ───────── schneller Weg ohne Sprachmodell: kurze, eindeutige Bitten ─────────
# (Gespräch am Gerät): „Beide Arme hoch“, „Kannst du bitte …?“, Handgelenk drehen und Greifer auf/zu fehlten. Statt starrer
# Muster: der Satz darf NUR aus bekannten Wörtern bestehen (Befehl, Körperteil, Seite, Richtung, Füllwörter). Alles andere (Aussagen,
# Erzählungen, „nicht“, zweiter Satz) geht ans Gehirn. Beide Arme hoch/runter macht der Dirigent mit den Studio-Gesten „Arme hoch“/„Ruhe“.
_ZERO = r"^\W*(?:(?:hey|hallo|ok|okay)\s+)?(?:momo\W+)?(?:bitte\s+|mal\s+)*"
_FRAGE_BITTE = re.compile(r"^(?:kannst|könntest|koenntest|würdest|wuerdest|magst|willst)\s+du\b", re.I)
_FUELL = set("hey hallo ok okay momo bitte mal doch einmal jetzt kurz nochmal noch schnell langsam du deine deinen dein deinem deiner die den das "
             "der dem ein bisschen stück stueck ganz weit wieder mit nach zur zum".split())
_VERB = {"heb", "hebe", "heben", "streck", "strecke", "strecken", "öffne", "oeffne", "öffnen", "oeffnen", "mach", "mache", "machen",
         "schließ", "schliess", "schließe", "schliesse", "schließen", "schliessen", "dreh", "drehe", "drehen", "beug", "beuge", "beugen",
         "winkel", "winkle", "anwinkeln", "greif", "greife", "greifen", "guck", "gucke", "gucken", "schau", "schaue", "schauen", "sieh",
         "neig", "neige", "neigen", "nimm", "zeig", "zeige", "zeigen", "beweg", "bewege", "bewegen", "spreiz", "spreize", "abspreizen"}
_TEIL = {"arm": "arm", "arme": "arm", "armen": "arm", "hand": "hand", "hände": "hand", "haende": "hand", "greifer": "hand",
         "finger": "hand", "handgelenk": "gelenk", "handgelenke": "gelenk", "kopf": "kopf"}
_PLURAL = {"arme", "armen", "hände", "haende", "handgelenke"}
_SEITE_W = {"rechte": "r", "rechten": "r", "rechtes": "r", "rechter": "r", "linke": "l", "linken": "l", "linkes": "l", "linker": "l",
            "beide": "lr", "beiden": "lr", "beides": "lr"}
_RICHTUNG = {"hoch", "rauf", "oben", "unten", "vorn", "vorne", "seite", "seitlich", "außen", "aussen", "innen", "auf", "zu", "aus",
             "an", "und", "links", "rechts", "her", "hin"}
_ZUSAMMEN = {"aufmachen": ["mach", "auf"], "zumachen": ["mach", "zu"], "aufmache": ["mach", "auf"], "zumache": ["mach", "zu"],
             "hochheben": ["heb", "hoch"], "ausstrecken": ["streck", "aus"], "auseinander": ["auf"], "wegdrehen": ["dreh"]}
_RICHTUNG |= {"runter", "herunter", "unten"}
WORTE = _FUELL | _VERB | set(_TEIL) | set(_SEITE_W) | _RICHTUNG

HAND_SICHTBAR = -40.0             # Schulter so weit nach vorn, dass man Hand und Handgelenk sieht
HANDGELENK_GRAD = 70.0


def _woerter(text):
    t = str(text or "").strip()
    if not t or len(t) > 90: return None
    if t.count("?") > 1 or ("?" in t and not t.rstrip().endswith("?")): return None
    t = re.sub(r"^\W*(?:(?:hey|hallo|ok|okay)\W+)?momo\W+", "", t.rstrip(" ?.!"), flags=re.I)    # „Momo, …“
    t = re.sub(r"\W+momo$", "", t, flags=re.I)
    m = _FRAGE_BITTE.match(t)
    if m: t = t[m.end():]                                # „Kannst du bitte …?“ ist bei Momo eine Bitte
    elif "?" in str(text): return None                   # andere Fragen („Hebst du den Arm?“) beantwortet das Gehirn
    if re.search(r"[,;:]|\.\s", t): return None          # zwei Sätze oder Aufzählung: Gehirn
    w = []
    for x in re.findall(r"[a-zäöüß]+", t.lower()):
        w += _ZUSAMMEN.get(x, [x])
    if not w or len(w) > 12 or any(x not in WORTE for x in w): return None
    return w


def aus_text(text):
    """Kurze Bitte → {gelenk: grad}, Liste von Stufen oder None. Beispiele: „heb deinen rechten Arm“, „streck den linken Arm aus“,
    „mach deinen Greifer auf“, „Hände zu“, „dreh dein rechtes Handgelenk“, „Kannst du bitte die linke Hand öffnen?“,
    „Kopf nach oben“, „dreh den Kopf nach links“, „neig den Kopf nach rechts“."""
    w = _woerter(text)
    if not w: return None
    teile = {_TEIL[x] for x in w if x in _TEIL}
    if not teile and any(x in ("guck", "gucke", "schau", "schaue", "sieh") for x in w): teile = {"kopf"}
    if len(teile) != 1: return None
    teil = teile.pop()
    if "und" in w and not (teil == "hand" and "auf" in w and "zu" in w): return None
    # Seite: Wort davor („rechten“, „beide“), Mehrzahl = beide, sonst rechts. „nach links“ ist eine Richtung, keine Seite.
    nach = {w[i + 1] for i, x in enumerate(w[:-1]) if x == "nach"}
    richt = {x for x in w if x in ("links", "rechts") and x in nach}
    seite = next((_SEITE_W[x] for x in w if x in _SEITE_W), None)
    if seite is None and teil != "kopf":
        seite = "lr" if any(x in _PLURAL for x in w) else ("l" if "links" in w and "links" not in richt else "r")
    hat = lambda *xs: any(x in w or any(y.startswith(x) for y in w) for x in xs)

    if teil == "kopf":
        if hat("neig"):
            if not richt: return None
            return {"head_roll": 20.0 if "links" in richt else -20.0}
        if richt: return {"head_yaw": 30.0 if "links" in richt else -30.0}
        if hat("hoch", "rauf", "oben"): return {"head_pitch": 30.0}
        if hat("unten", "runter", "herunter"): return {"head_pitch": -25.0}
        return None
    s_ = seite or "r"

    def je(d):
        return {k.format(s=s): v for k, v in d.items() for s in s_}

    if teil == "hand":
        auf = je({"arm_{s}_1": HAND_SICHTBAR, "arm_{s}_5": -90.0})
        zu = je({"arm_{s}_1": HAND_SICHTBAR, "arm_{s}_5": 0.0})
        if ("auf" in w and "zu" in w): return [auf, zu, auf, zu]
        if hat("öffne", "oeffne") or "auf" in w: return auf
        if hat("schließ", "schliess", "greif") or "zu" in w: return [auf, zu]          # zu zeigen: erst auf, dann zugreifen
        return None
    if teil == "gelenk":
        if not hat("dreh", "beweg"): return None
        hin = je({"arm_{s}_1": HAND_SICHTBAR, "arm_{s}_4": HANDGELENK_GRAD})
        her = je({"arm_{s}_1": HAND_SICHTBAR, "arm_{s}_4": -HANDGELENK_GRAD})
        return [hin, her]
    # Arm („Arm runter“ = Grundstellung: Dirigent „Ruhe“)
    if hat("runter", "herunter", "unten"): return None
    if hat("seite", "seitlich", "außen", "aussen", "spreiz"): return je({"arm_{s}_2": 70.0})
    if hat("hoch", "rauf", "oben", "heb"):
        if s_ == "lr": return None                       # beide Arme hoch: Studio-Geste „Arme hoch“ über den Dirigenten
        return je({"arm_{s}_1": -120.0})
    if hat("vorn", "streck", "zeig") or "aus" in w: return je({"arm_{s}_1": -70.0, "arm_{s}_3": 0.0})
    if hat("beug", "winkel"): return je({"arm_{s}_1": -30.0, "arm_{s}_3": -100.0})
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
