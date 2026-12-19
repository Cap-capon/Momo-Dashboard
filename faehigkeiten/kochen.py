"""Kochbegleiter: ein Rezept Schritt für Schritt."""

NAME = "kochen"
BESCHREIBUNG = ("Kochbegleiter, Schritt für Schritt. aktion start: du übergibst das Gericht, die Zutaten und alle Schritte der Reihe nach (je Schritt ein kurzer Satz); "
                "das Werkzeug merkt sie sich. Danach sagst du immer nur den Schritt, den das Werkzeug liefert: weiter = nächster Schritt, nochmal = denselben, "
                "zurueck = den vorigen, zutaten = die Zutaten, ende = aufhören. Benutze es, sobald jemand mit dir kochen oder backen will.")
PARAMETER = {"aktion": {"type": "string", "enum": ["start", "weiter", "nochmal", "zurueck", "zutaten", "ende"]},
             "gericht": {"type": "string"}, "zutaten": {"type": "array", "items": {"type": "string"}, "description": "nur bei start"},
             "schritte": {"type": "array", "items": {"type": "string"}, "description": "nur bei start: alle Schritte der Reihe nach"}}
NOETIG = ["aktion"]


def ausfuehren(momo, aktion="weiter", gericht="", zutaten=None, schritte=None):
    z = momo.baustein[NAME]
    if aktion == "start":
        schritte = [" ".join(str(s).split()) for s in (schritte or []) if str(s).strip()][:40]
        if not schritte: return "Die Schritte fehlen. Überlege dir das Rezept und übergib alle Schritte."
        z.clear(); z.update(gericht=str(gericht or "das Gericht")[:80], zutaten=[str(x)[:80] for x in (zutaten or [])][:40], schritte=schritte, i=-1)
        zt = ("Zutaten: " + ", ".join(z["zutaten"]) + ". ") if z["zutaten"] else ""
        return f"Gemerkt: {z['gericht']}, {len(schritte)} Schritte. {zt}Nenne die Zutaten und frag, ob alles bereitliegt. Mit „weiter“ kommt Schritt 1."
    if "schritte" not in z: return "Es läuft kein Rezept. Frag, was gekocht werden soll, und beginne mit aktion start."
    if aktion == "ende":
        g = z["gericht"]; z.clear(); return f"Der Kochbegleiter für {g} ist beendet."
    if aktion == "zutaten": return ("Zutaten: " + ", ".join(z["zutaten"]) + ".") if z["zutaten"] else "Zutaten wurden nicht übergeben."
    n = len(z["schritte"])
    if aktion == "weiter": z["i"] += 1
    elif aktion == "zurueck": z["i"] = max(0, z["i"] - 1)
    elif z["i"] < 0: z["i"] = 0
    if z["i"] >= n:
        g = z["gericht"]; z.clear(); return f"Das war der letzte Schritt. {g} ist fertig. Wünsch guten Appetit."
    return f"Schritt {z['i'] + 1} von {n}: {z['schritte'][z['i']]}" + (" Das ist der letzte Schritt." if z["i"] == n - 1 else " Warte, bis der Mensch „weiter“ sagt.")
