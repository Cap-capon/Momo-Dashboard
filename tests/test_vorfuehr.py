#!/usr/bin/env python3
"""Vorführ-Modus im Dashboard: echtes Gedächtnis, Merkzettel und alte Sätze kommen nicht auf die Seiten. Echter Handler, echte wiki.Wiki."""
import io, json, os, sys, tempfile
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HIER))
T = tempfile.mkdtemp(); os.environ.update(MOMO_NETZ_DB=T + "/n.db", MOMO_NETZ_AUSKUNFT="0", MOMO_ORTE=T + "/o.json", MOMO_SICHERUNGEN=T, MOMO_VORFUEHR_GEDAECHTNIS=T + "/vorfuehr.json")
import momo_blick as B, anmeldung, einstellungen, wiki, wiki_vorfuehr
einstellungen.DATEI, einstellungen.ORDNER = T + "/einstellungen.json", T
anmeldung.behandeln = lambda h: False
FEHLT = []


def check(name, ok, detail=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {detail}"))
    if not ok: FEHLT.append(name)


def ruf(pfad, post=None):
    h = B.Handler.__new__(B.Handler); b = json.dumps(post or {}).encode()
    h.path, h.headers, h.rfile, h.wfile, h.code = pfad, {"Content-Length": str(len(b))}, io.BytesIO(b), io.BytesIO(), []
    h.send_response = lambda c, *a: h.code.append(c); h.send_header = lambda *a: None; h.end_headers = lambda: None
    (h.do_POST if post is not None else h.do_GET)()
    return h.code[0], h.wfile.getvalue().decode()


B.WIKI = w = wiki.Wiki(T + "/echt.db"); eid = w.lernen("Geheimthema", "Geheimperson wohnt im Geheimweg.", "person", ["Geheimperson"], "Geheimperson")
B.ALLTAG = lambda: {"listen": {"einkauf": ["Geheimkauf"]}}
B.ereignis("sagt", "Geheimsatz vorher"); B.LOG.append((1, "00:00:00", "Du: Geheimzeile vorher")); B._log["nr"] = 1

check("aus: das echte Gedächtnis ist da", "Geheimperson" in ruf("/wiki.json")[1] and "beispiel" not in json.loads(ruf("/wiki.json")[1]))
check("aus: Merkzettel und Protokoll sind da", "Geheimkauf" in ruf("/alltag.json")[1] and "Geheimzeile" in ruf("/log.json?ab=0")[1])
json.dump({"vorfuehr": True}, open(einstellungen.DATEI, "w"))
alles = "".join(ruf(p)[1] for p in ("/wiki.json", "/alltag.json", "/log.json?ab=0", "/puls.json", "/wiki"))
check("an: nichts Echtes in Gedächtnis, Merkzettel, Protokoll", "Geheim" not in alles)
check("an: alte Sätze kommen nicht in die Live-Ansicht", not [e for e in B.EREIGNISSE if e[0] > B._vorfuehr["ereignis"]])
d = json.loads(ruf("/wiki.json")[1]); namen = {k["name"] for k in d["graph"]["knoten"] if k["art"] == "person"}
check("an: erfundenes Gedächtnis, als Beispiel gekennzeichnet", d["beispiel"] == wiki_vorfuehr.ERFUNDEN and namen == {"Lina", "Oskar", "Frida", "Mochi"} and len(d["eintraege"]) == len(wiki_vorfuehr.EINTRAEGE), (namen, len(d["eintraege"])))
check("Mochi gilt als Tier, Menschen als Menschen", {b["name"]: b["art"] for b in d["steckbriefe"]} == {"Momo": "Roboter", "Lina": "Mensch", "Oskar": "Mensch", "Frida": "Mensch", "Mochi": "Tier"}, [(b["name"], b["art"]) for b in d["steckbriefe"]])
check("Nummern weit über echten Einträgen", min(e["id"] for e in d["eintraege"]) > wiki_vorfuehr.ERSTE_NUMMER > eid)
check("an: Löschen trifft keinen echten Eintrag", ruf("/wiki/loeschen", {"id": eid})[0] == 400 and len(w.alle()) == 1)
A = {"hinweis": "Auszug", "gespraeche": 79, "gesichter": ["Ada"], "stimmen": [], "eintraege": [
    {"thema": "Schulter", "text": "Ada baut an der Schulter.", "art": "ereignis", "ueber": ["Ada"], "von": ["Ada", "Fernsehen"], "erstellt": "2026-11-12 15:00:00", "bestaetigt": "2026-11-13 15:00:00", "n": 3}]}
json.dump(A, open(wiki_vorfuehr.AUSZUG, "w")); x = json.loads(ruf("/wiki.json")[1])
check("Auszug liegt da: nur seine Einträge, mit Datum, Quellen und Gesprächszahl", x["beispiel"] == "Auszug" and [(e["text"], e["von"], e["erstellt"], e["n_bestaetigt"]) for e in x["eintraege"]]
      == [("Ada baut an der Schulter.", ["Ada", "Fernsehen"], "2026-11-12 15:00:00", 3)] and x["graph"]["zahlen"]["gespraeche"] == 79, x["eintraege"])
open(wiki_vorfuehr.AUSZUG, "w").write("{kaputt"); x = json.loads(ruf("/wiki.json")[1])
check("Auszug beschädigt: das erfundene Gedächtnis, nie das echte", x["beispiel"] == wiki_vorfuehr.ERFUNDEN and "Geheim" not in json.dumps(x))
json.dump({"vorfuehr": False}, open(einstellungen.DATEI, "w"))
check("wieder aus: echtes Gedächtnis unverändert, Nummer aus der Vorführung löscht nichts", "Geheimperson" in ruf("/wiki.json")[1] and ruf("/wiki/loeschen", {"id": d["eintraege"][0]["id"]})[0] == 400 and len(w.alle()) == 1)
print("\n" + (f"{len(FEHLT)} FEHLT: " + "; ".join(FEHLT) if FEHLT else "ALLES GRÜN")); sys.exit(bool(FEHLT))
