#!/usr/bin/env python3
"""Gespräch am Gerät beide Arme, Handgelenk, Greifer, „Kannst du bitte …?“, Suche durch „im Internet“, Stellungen."""
import os, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import gelenk_bewegen as B, gesten_dirigent as GD, koerpergefuehl as K

F = []
def ok(b, was):
    print(("ok   " if b else "FEHL ") + was)
    if not b: F.append(was)

# Arme, Hände, Greifer, Handgelenk
ok(GD.befehl_aus_text("Beide Arme hoch") == "Arme hoch" and B.aus_text("Beide Arme hoch") is None, "„Beide Arme hoch“ → Studio-Geste Arme hoch")
ok(GD.befehl_aus_text("Kannst du bitte beide Arme heben?") == "Arme hoch", "„Kannst du bitte beide Arme heben?“")
ok(GD.befehl_aus_text("Beide Armen hoch") == "Arme hoch", "Whisper „Armen“")
ok(GD.befehl_aus_text("Arme runter") == "Ruhe" and GD.befehl_aus_text("lass die Arme sinken") == "Ruhe"
   and GD.befehl_aus_text("rechten Arm runter") == "Ruhe", "Arme runter → Ruhe")
ok(GD.befehl_aus_text("Kannst du winken?") is None, "echte Frage ohne bitte/mal bleibt Frage")
ok(B.aus_text("Momo, heb mal deinen linken Arm hoch") == {"arm_l_1": -120.0}, "Anrede mit Komma")
ok(B.aus_text("Kannst du bitte deinen Greifer aufmachen?") == {"arm_r_1": -40.0, "arm_r_5": -90.0}, "Greifer aufmachen")
g = B.aus_text("Greifer auf und zu")
ok(isinstance(g, list) and len(g) == 4 and g[-1]["arm_r_5"] == 0.0, "Greifer auf und zu: vier Stufen")
h = B.aus_text("Hände auf")
ok(h == {"arm_l_1": -40.0, "arm_r_1": -40.0, "arm_l_5": -90.0, "arm_r_5": -90.0}, "Hände (Mehrzahl) = beide")
hg = B.aus_text("dreh dein rechtes Handgelenk")
ok(isinstance(hg, list) and hg[0]["arm_r_4"] == 70.0 and hg[1]["arm_r_4"] == -70.0, "Handgelenk drehen hin und her")
ok(B.aus_text("dreh deine Handgelenke")[0].keys() >= {"arm_l_4", "arm_r_4"}, "Handgelenke = beide")
ok(B.aus_text("streck den Arm nach außen") == {"arm_r_2": 70.0}, "Arm zur Seite")
ok(B.aus_text("Kopf nach oben") == {"head_pitch": 30.0} and B.aus_text("guck nach unten") == {"head_pitch": -25.0}, "Kopf hoch/runter")
ok(B.aus_text("neig den Kopf nach links") == {"head_roll": 20.0}, "Kopf neigen")
for t in ("Du bist im Internet", "Beide Arme hoch. Guck dir nicht gucken. Du bist im Internet.", "mach die Hand nicht auf",
          "Ich hebe die Arme", "Hebst du den Arm?", "heb den Arm und öffne die Hand", "meine Hand tut weh"):
    ok(B.aus_text(t) is None, f"nichts bei „{t}“")

# Stufen-Geste: fährt auf, zu, zurück in Grundstellung, innerhalb der Grenzen
ge = B.geste(B.aus_text("Greifer auf und zu"))
ok(ge is not None and ge["arme"] and not ge["beim_gehen"], "Greifer-Geste ist eine Arm-Geste (nicht beim Gehen)")
w5 = [b["arm_r_5"] for b in ge["bilder"]]
ok(min(w5) == -90.0 and w5[0] == 0.0 and w5[-1] == 0.0, "Greifer: 0 → −90 … → 0")
offen = [i for i in range(1, len(w5)) if w5[i - 1] > -89.9 and w5[i] <= -89.9]
ok(len(offen) == 2, "Greifer zweimal ganz offen")
lo, hi = B.grenzen("arm_r_4")
ok(all(lo <= b["arm_r_4"] <= hi for b in B.geste(hg)["bilder"]), "Handgelenk in den Grenzen")
ok(B.geste([{}, {"arm_x_9": 3}]) is None, "leere/unbekannte Stufen: nichts")

# Suche
src = open(os.path.join(os.path.dirname(B.__file__), "gespraech.py"), encoding="utf-8").read()
i, j = src.index("SUCH_BITTE = re.compile"), src.index("AKTUELL = re.compile")
ns = {"re": re}; exec(src[i:j], ns); S = ns["SUCH_BITTE"]
for t in ("Beide Arme hoch. Guck dir nicht gucken. Du bist im Internet.", "Du bist im Internet", "guck nach unten", "schau nach links"):
    ok(not S.search(t), f"keine Suche bei „{t}“")
for t in ("such im Internet nach Pinguinen", "schau mal nach, wann der Zug fährt", "kannst du das online nachschauen", "google mal Momo",
          "schau im Internet nach"):
    ok(bool(S.search(t)), f"Suche bei „{t}“")

# Stellungen und was er kann
class H: ist = {"neck_pitch": 12, "head_pitch": -15, "head_yaw": 20, "head_roll": 0}; ist_echt = None; da = [1, 2, 3, 4]; an = True
class A:
    ist = {"arm_r_1": -120, "arm_r_2": 8, "arm_r_3": -45, "arm_r_4": 0, "arm_r_5": -90,
           "arm_l_1": 0, "arm_l_2": 8, "arm_l_3": -45, "arm_l_4": 40, "arm_l_5": 0}
    da = list(range(10)); an = True
class N: da = ["l", "r"]; gehalten = (1, 1)
z = {"_t": time.monotonic(), "mode": "stand", "beine": {"left_knee": 60, "right_knee": 58}}
t = K.zustand_text(H(), A(), z, None, ant=N())
for w in ("Kopf nach links gedreht", "schaut nach unten", "rechter Arm oben", "Greifer offen", "linker Arm unten", "Handgelenk gedreht",
          "Greifer zu", "Antennen hängen", "Handgelenke drehen", "Greifer (deine Hände) öffnen und schließen", "Behaupte nie"):
    ok(w in t, f"Lage enthält „{w}“")
ok(not re.search(r"\d+\s*°", t.split("Deine Stellung")[1]), "Stellung ohne Gradzahlen")
class A2(A): an = False
ok("ohne Kraft, zuletzt gemessen" in K.zustand_text(H(), A2(), z, None), "Arme ohne Kraft: ehrlich")
ok("Antennen" not in K.stellung_text(None, None, None, None), "ohne Teile: keine Erfindung")
ok("Deine Stellung" in K.zustand_text(H(), None, None, None) and "Was du selbst bewegen kannst" in K.zustand_text(None, None), "alte Aufrufe gehen weiter")

print("\n" + ("ALLES GRÜN" if not F else f"{len(F)} FEHLER"))
sys.exit(1 if F else 0)
