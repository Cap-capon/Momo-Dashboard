#!/usr/bin/env python3
"""stand.py – Programmstand festhalten: md5 jeder Datei im Programmordner → stand.json (daneben).

Plan_Werkstatt_im_Studio.md, Phase 0: momo_update.sh ruft das vor dem
Kopieren auf; stand.json geht mit auf den Jetson. Die Werkstatt im Momo-Studio vergleicht so den Stand auf dem Mac mit dem auf Momo
(„Momo hat den neuesten Stand“ / „Update steht aus“, welche Dateien sich ändern). Nur Dateinamen und Prüfsummen, keine Inhalte.
Aufruf: python3 stand.py [ordner]  ·  python3 stand.py --vergleich stand_a.json stand_b.json
"""
import hashlib, json, os, sys, time

AUSLASSEN = {"__pycache__", ".DS_Store", "stand.json"}


def stand(ordner):
    d = {}
    for wurzel, dirs, dateien in os.walk(ordner):
        dirs[:] = sorted(x for x in dirs if x not in AUSLASSEN)
        for n in sorted(dateien):
            if n in AUSLASSEN or n.endswith(".pyc"): continue
            p = os.path.join(wurzel, n)
            h = hashlib.md5()
            with open(p, "rb") as f:
                for teil in iter(lambda: f.read(1 << 20), b""): h.update(teil)
            d[os.path.relpath(p, ordner)] = h.hexdigest()
    return {"erstellt": time.strftime("%Y-%m-%d %H:%M:%S"), "dateien": d}


def vergleich(a, b):
    """→ (neu, geaendert, weg): Dateien, die in b neu, anders oder nicht mehr da sind (gegenüber a)."""
    da, db = a.get("dateien", {}), b.get("dateien", {})
    return (sorted(set(db) - set(da)), sorted(k for k in db if k in da and da[k] != db[k]), sorted(set(da) - set(db)))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--vergleich"]:
        n, g, w = vergleich(json.load(open(sys.argv[2])), json.load(open(sys.argv[3])))
        print(json.dumps({"neu": n, "geaendert": g, "weg": w, "gleich": not (n or g or w)}, ensure_ascii=False, indent=1))
    else:
        o = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
        s = stand(o)
        json.dump(s, open(os.path.join(o, "stand.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        print(f"stand.json: {len(s['dateien'])} Dateien, {s['erstellt']}")
