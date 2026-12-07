#!/usr/bin/env python3
"""gen_antennen_gesten.py – zieht die Antennen-Spuren aus der Gestenbibliothek und schreibt antennen_gesten.json.

Quelle (einzige Wahrheit): 05_mockups/quelle/animation/gesten.py (Keyframes je Geste, Winkel in Grad,
0 = senkrecht, + = nach außen, Grenzen −15 … 130, regelverstoesse()). Diese Datei nicht von Hand ändern:
Geste in gesten.py ändern, dann  python3 gen_antennen_gesten.py  und antennen_gesten.json auf den Jetson kopieren.
"""
import json, os, sys

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, "..", "..", "05_mockups", "quelle", "animation"))
import gesten  # noqa: E402

aus = {"quelle": "05_mockups/quelle/animation/gesten.py", "ruhe": [gesten.RUHE["antenne_l"], gesten.RUHE["antenne_r"]],
       "grenzen": list(gesten.GRENZEN["antenne_l"]), "gesten": {}}
for name, g in gesten.G.items():
    if g["gruppe"] != "Kopf":
        continue
    keys = [(round(t, 3), round(q["antenne_l"], 1), round(q["antenne_r"], 1)) for t, q in g["keyframes"]]
    if all(l == aus["ruhe"][0] and r == aus["ruhe"][1] for _, l, r in keys):
        continue                                    # Geste ohne Antennenbewegung
    for _, q in g["keyframes"]:
        f = [x for x in gesten.regelverstoesse(q) if "antenne" in x]
        if f: sys.exit(f"{name}: {f}")
    aus["gesten"][name] = {"text": g["text"], "keys": keys}
ziel = os.path.join(HIER, "antennen_gesten.json")
json.dump(aus, open(ziel, "w"), ensure_ascii=False, indent=1)
print(f"{len(aus['gesten'])} Gesten → {ziel}")
