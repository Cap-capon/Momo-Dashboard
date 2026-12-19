#!/usr/bin/env python3
"""gesten_echt.py – Gesten aus der Bibliothek (gesten.py) so umrechnen, dass der echte Momo sie fahren darf.

Quelle bleibt 05_mockups/quelle/animation/gesten.py (Studio, Training und Momo nutzen dieselben Keyframes). Am Jetson gelten
strengere Grenzen als im Studio:
  - Kopf höchstens 30 °/s und 120 °/s².
    Viele Kopf-Gesten der Bibliothek sind viel schneller (Ablehnen ±25° in 0,3 s ≈ 250 °/s).
  - Arme höchstens ARM_TEMPO / ARM_BESCHL (MESSEN: noch nicht festgelegt).
  - Beine nie: die gehören der Lauf-Policy auf dem Rückenmark. Hier fallen sie heraus.
Umrechnung je Geste: erst die Zeit strecken (höchstens STRECKEN_MAX-fach, damit die Geste nicht zäh wird), was dann noch zu schnell
ist, glättet dieselbe Tempo-/Beschleunigungsgrenze wie am Gerät (schnelles Wackeln wird dabei kleiner). Gespeichert wird genau
die Bewegung, die der echte Momo macht. Danach wird jede Stellung noch einmal gegen die Regeln von gesten.py (regelverstoesse) geprüft.

Ausgabe gesten_echt.json (neben dieser Datei, wird mit auf den Jetson kopiert):
  {"quelle", "ruhe": {gelenk: grad}, "fps": 30, "gesten": {Name: {gruppe, text, dauer, bilder: [{gelenk: grad}, …] (30 je Sekunde),
   gestreckt, ausschlag (erreichter Anteil des Studio-Ausschlags je Gruppe), arme, beim_gehen, display}}}
beim_gehen: Kopf-Gesten ja; von den Arm-Gesten nur Winken mit einem Arm (Karte „Kopf + Winken nach Prüfung“;
            ob Winken beim Gehen wirklich freigegeben ist, entscheidet gesten_dirigent.WINKEN_BEIM_GEHEN).

Aufruf (Mac, Ordner 09_code/inbetriebnahme):
  python3 gesten_echt.py                       gesten_echt.json aus ../../05_mockups/quelle/animation/gesten.py neu erzeugen
  python3 gesten_echt.py --zeigen              Tabelle: wie stark jede Geste gestreckt/verkleinert wird
"""
import argparse, importlib.util, json, math, os, sys

HIER = os.path.dirname(os.path.abspath(__file__))
QUELLE = os.path.normpath(os.path.join(HIER, "..", "..", "05_mockups", "quelle", "animation", "gesten.py"))
DATEI = os.path.join(HIER, "gesten_echt.json")

KOPF = ("neck_pitch", "head_pitch", "head_yaw", "head_roll")
ANTENNEN = ("antenne_l", "antenne_r")
ARME = tuple(f"arm_{s}_{i}" for s in "lr" for i in range(1, 6))
GELENKE = KOPF + ANTENNEN + ARME

KOPF_TEMPO, KOPF_BESCHL = 30.0, 120.0          # wie hals.py TEMPO_GRAD_S / BESCHL_GRAD_S2
ARM_TEMPO, ARM_BESCHL = 120.0, 480.0           # MESSEN: Arme sind leicht (STS3215/3032 an 12 V); erst am echten Arm prüfen
# Kopfbewegung wie hals.py statt der zu schnellen Bibliothek, wenn der Kopf sonst unter ERSATZ_AB seines Ausschlags käme:
# Gelenk, Ausschlag (°), Dauer je Mal (s), wie oft (Spitzentempo π·A/T bzw. 2π·A/T bleibt unter 30 °/s, Beschleunigung unter 120 °/s²)
KOPF_ERSATZ = {"Ablehnen": ("head_yaw", 6.0, 1.4, 2), "Wütend (gespielt)": ("head_yaw", 5.0, 1.3, 2),
               "Zustimmen": ("head_pitch", -6.0, 1.0, 2), "Freuen": ("head_pitch", -5.0, 1.0, 2),
               "Erschrecken": ("head_pitch", 6.0, 1.4, 1), "Zwinkern": ("head_roll", 5.0, 1.4, 1)}
ERSATZ_AB = 0.5
GRENZEN_GRAD = {}                              # aus gelenke.BAUPLAN (beim Import gefüllt, unten)
STRECKEN_MAX = 2.0                             # höchstens so viel langsamer als im Studio; der Rest wird kleiner
FPS = 30                                       # Bilder je Sekunde in gesten_echt.json (Takt von hals.py)
GLATT_V, GLATT_A = 1.5, 6.0                    # weicher Übergang u·u·(3−2u): Spitzentempo 1,5·A/T, Spitzenbeschleunigung 6·A/T²

# Diese Gruppen/Gesten kommen nicht auf den Jetson: Beine (Körper), Prüfabläufe (Bereiche)
WEGLASSEN_GRUPPEN = ("Bereiche", "Körper")
BEIM_GEHEN_ARME = ("Winken rechts", "Winken links")
# Gesicht (Display) zur Geste: Ausdruck aus gesicht.h (gen_faces.py). Nicht genannt: das Display bleibt, wie es ist.
DISPLAY = {"Begrüßen": "freude", "Hallo": "freude", "Winken rechts": "freude", "Winken links": "freude", "Zustimmen": "freude",
           "Ablehnen": "skeptisch", "Fragen": "neugierig", "Nachdenken": "nachdenklich", "Freuen": "begeistert", "Stolz": "stolz",
           "Traurig": "traurig", "Wütend (gespielt)": "wuetend", "Erschrecken": "erschrocken", "Angst": "aengstlich",
           "Verlegen": "verlegen", "Verliebt": "verliebt", "Zwinkern": "zwinkern", "Gähnen": "muede", "Umschauen": "suchend",
           "Arme hoch": "begeistert", "Hand geben": "freude", "Zeigen": "neugierig", "Schulterzucken": "verwirrt",
           "Annehmen und zurückgeben": "konzentriert", "Hände öffnen": "neugierig"}


def _grenzen_laden():
    sys.path.insert(0, HIER)
    import gelenke
    GRENZEN_GRAD.update({g: (gelenke.BAUPLAN[g][3], gelenke.BAUPLAN[g][4]) for g in KOPF + ARME})


_grenzen_laden()


def quelle_laden(pfad=QUELLE):
    spec = importlib.util.spec_from_file_location("momo_gesten_quelle", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _spitzen(keys, gelenke):
    """Größtes Tempo und größte Beschleunigung (weicher Übergang je Abschnitt) über die genannten Gelenke."""
    v = a = 0.0
    for (t0, q0), (t1, q1) in zip(keys, keys[1:]):
        dt = t1 - t0
        if dt <= 1e-9: continue
        for g in gelenke:
            d = abs(q1.get(g, 0.0) - q0.get(g, 0.0))
            v, a = max(v, GLATT_V * d / dt), max(a, GLATT_A * d / dt / dt)
    return v, a


def _stellung_keys(keys, t):
    """Stellung der Bibliothek zur Zeit t (weicher Übergang wie gesten.stellung)."""
    if t <= keys[0][0]: return dict(keys[0][1])
    for (t0, q0), (t1, q1) in zip(keys, keys[1:]):
        if t0 <= t <= t1:
            u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            u = u * u * (3 - 2 * u)
            return {g: q0.get(g, 0.0) + (q1.get(g, 0.0) - q0.get(g, 0.0)) * u for g in set(q0) | set(q1)}
    return dict(keys[-1][1])


def rampe(ist, v, ziel, dt, tempo, beschl):
    """Ein Takt zum Ziel mit Tempo- und Beschleunigungsgrenze, rechtzeitig bremsen (wie hals.Hals.schritt). → (neu, v)."""
    rest = ziel - ist
    k = beschl * dt
    if dt <= 0: return ist, v
    if abs(rest) <= 0.5 * k * dt and abs(v) <= 0.5 * k: return ziel, 0.0   # kann in diesem Takt anhalten: einrasten (Sprung ≤ beschl)
    v_brems = k * (math.sqrt(0.25 + 2 * abs(rest) / (k * dt)) - 0.5)
    v_soll = math.copysign(min(tempo, v_brems), rest)
    v_neu = max(v - k, min(v + k, v_soll))                              # Tempo ändert sich höchstens um beschl·dt; kommt das Ziel
    return ist + v_neu * dt, v_neu                                      # entgegen, fährt er kurz darüber hinaus statt hart zu stoppen


def kopf_ersatz(name, dauer_vorher):
    """Schnelles Kopfschütteln/-nicken der Bibliothek ist für den echten Kopf zu schnell; kleiner gerechnet bliebe nur Zittern.
    Dafür die Kopfbewegung wie hals.GESTEN, Antennen bleiben.
    → [(t, {kopfgelenk: grad})] oder None."""
    e = KOPF_ERSATZ.get(name)
    if not e: return None
    gelenk, a, T, n = e
    t0 = max(0.0, (dauer_vorher - T * n) / 2)                   # in der Mitte der (gestreckten) Geste
    keys, schritte = [], int(T * n * FPS)
    for i in range(schritte + 1):
        tt = i / FPS
        w = a * (1 - math.cos(2 * math.pi * tt / T)) / 2 if gelenk == "head_pitch" else a * math.sin(2 * math.pi * tt / T)
        keys.append((t0 + tt, {gelenk: w}))
    return keys


def umrechnen(keys, ruhe, name=""):
    """keys [(t, {gelenk: grad})] → (bilder mit FPS je Sekunde [{gelenk: grad}], Streckung, {gruppe: Ausschlag-Faktor}).
    1. Zeit strecken (höchstens STRECKEN_MAX). 2. Was dann noch zu schnell wäre, wird je Gruppe um die Ruhestellung herum kleiner
    (Form bleibt gleich, alle Gelenke einer Gruppe gleich viel). Schnelles Schütteln/Nicken bekommt stattdessen die Kopfbewegung von
    hals.py (kopf_ersatz). 3. Zur Sicherheit noch durch dieselbe Tempo-/Beschleunigungsgrenze wie am Gerät (rampe) und in die
    Grenzen. Die Bilder sind also das, was der echte Momo wirklich macht (Studio und Training können sie so abspielen)."""
    gruppen = {"kopf": (KOPF, KOPF_TEMPO, KOPF_BESCHL), "arme": (ARME, ARM_TEMPO, ARM_BESCHL)}
    spitzen = {n: _spitzen(keys, g) for n, (g, _, _) in gruppen.items()}
    noetig = 1.0
    for n, (g, vmax, amax) in gruppen.items():
        v, a = spitzen[n]
        noetig = max(noetig, v / vmax, math.sqrt(a / amax) if a > 0 else 0.0)
    s = min(STRECKEN_MAX, noetig)
    k = {}
    for n, (g, vmax, amax) in gruppen.items():
        v, a = spitzen[n]
        k[n] = min(1.0, vmax * s / v if v > 0 else 1.0, amax * s * s / a if a > 0 else 1.0)
    ersatz = kopf_ersatz(name, keys[-1][0] * s) if k["kopf"] < ERSATZ_AB else None
    if ersatz: k["kopf"] = 1.0
    f = {**{g: k["kopf"] for g in KOPF}, **{g: k["arme"] for g in ARME}}
    gestreckt = [(t * s, {g: ruhe.get(g, 0.0) + (q.get(g, ruhe.get(g, 0.0)) - ruhe.get(g, 0.0)) * f.get(g, 1.0) for g in GELENKE}) for t, q in keys]
    grenze = {**{g: (KOPF_TEMPO, KOPF_BESCHL) for g in KOPF}, **{g: (ARM_TEMPO, ARM_BESCHL) for g in ARME}}
    ist = {g: ruhe.get(g, 0.0) for g in GELENKE}
    v = dict.fromkeys(GELENKE, 0.0)
    dt, ende = 1.0 / FPS, max(gestreckt[-1][0], ersatz[-1][0] if ersatz else 0.0)
    bilder, i = [], 0
    while True:
        t = i * dt
        soll = _stellung_keys(gestreckt, t)
        if ersatz:
            for g in KOPF: soll[g] = ruhe.get(g, 0.0)
            soll.update(_stellung_keys(ersatz, t) if ersatz[0][0] <= t <= ersatz[-1][0] else {})
        for g in GELENKE:
            z = soll.get(g, ruhe.get(g, 0.0))
            if g in grenze:
                ist[g], v[g] = rampe(ist[g], v[g], z, dt, *grenze[g])
                lo, hi = GRENZEN_GRAD[g]
                if not lo <= ist[g] <= hi: ist[g] = max(lo, min(hi, ist[g])); v[g] = 0.0
            else: ist[g] = z                                   # Antennen: wie antennen.py (eigener weicher Übergang)
        su = ist["neck_pitch"] + ist["head_pitch"]                 # Summe Hals + Kopf nicken (−30 … +20) auch nach Rampe und Runden
        if su > 19.99: ist["head_pitch"] -= su - 19.99
        elif su < -29.99: ist["head_pitch"] += -29.99 - su
        bilder.append({g: round(ist[g], 2) for g in GELENKE})
        i += 1
        if t >= ende and all(abs(ist[g] - ruhe.get(g, 0.0)) < 0.05 and abs(v[g]) < 1e-6 for g in GELENKE): break
        if t > ende + 10: raise ValueError("kommt nicht zur Ruhe zurück")
    bilder[-1] = {g: round(ruhe.get(g, 0.0), 2) for g in GELENKE}
    return bilder, s, {n: round(x, 2) for n, x in k.items()}, bool(ersatz)


def erzeugen(mod):
    ruhe = {g: float(mod.RUHE.get(g, 0.0)) for g in GELENKE}
    aus, fehler = {}, []
    for name, g in mod.G.items():
        if g["gruppe"] in WEGLASSEN_GRUPPEN: continue
        bilder, s, k, ers = umrechnen(g["keyframes"], ruhe, name)
        for i, q in enumerate(bilder):                              # Regeln aus gesten.py (Kopplung Hals/Kopf, Antennen, Greifer …)
            f = mod.regelverstoesse(q)
            if f: fehler.append(f"{name} t={i / FPS:.2f}: {f[0]}"); break
        arme = any(abs(q[a] - ruhe[a]) > 0.5 for q in bilder for a in ARME)
        aus[name] = dict(gruppe=g["gruppe"], text=g.get("text", ""), dauer=round((len(bilder) - 1) / FPS, 3), bilder=bilder,
                         gestreckt=round(s, 2), ausschlag=k, kopf_ersatz=ers, arme=arme,
                         beim_gehen=(not arme) or name in BEIM_GEHEN_ARME, display=DISPLAY.get(name))
    if fehler: raise ValueError("Regelverstoß nach dem Umrechnen: " + "; ".join(fehler))
    return {"quelle": "05_mockups/quelle/animation/gesten.py", "ruhe": ruhe, "fps": FPS,
            "grenzen_tempo": {"kopf": [KOPF_TEMPO, KOPF_BESCHL], "arme": [ARM_TEMPO, ARM_BESCHL], "strecken_max": STRECKEN_MAX},
            "gesten": aus}


def laden(pfad=DATEI):
    """gesten_echt.json lesen. → dict oder None."""
    try:
        with open(pfad, encoding="utf-8") as f: d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("gesten"), dict) else None
    except Exception:
        return None


def stellung(geste, t, fps=FPS):
    """Stellung zur Zeit t (s): zwischen zwei Bildern gerade verbunden (die Bilder liegen 1/FPS auseinander). → {gelenk: grad}."""
    b = geste["bilder"]
    x = max(0.0, t * fps)
    i = int(x)
    if i >= len(b) - 1: return dict(b[-1])
    u = x - i
    return {g: b[i][g] + (b[i + 1][g] - b[i][g]) * u for g in b[i]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quelle", default=QUELLE)
    ap.add_argument("--zeigen", action="store_true")
    a = ap.parse_args()
    d = erzeugen(quelle_laden(a.quelle))
    if a.zeigen:
        for n, g in d["gesten"].items():
            print(f"{n:26s} {g['dauer']:5.1f} s  gestreckt ×{g['gestreckt']:.2f}  Kopf ×{g['ausschlag']['kopf']:.2f}{' (Kopf wie hals.py)' if g['kopf_ersatz'] else ''}  Arme ×{g['ausschlag']['arme']:.2f}"
                  f"  {'beim Gehen' if g['beim_gehen'] else 'nur im Stand'}")
        return
    with open(DATEI, "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(d['gesten'])} Gesten → {DATEI}")


if __name__ == "__main__":
    main()
