#!/usr/bin/env python3
"""wiki_vorfuehr.py – Gedächtnis für den Vorführ-Modus (Videos, Gäste).

Die Seite „Gedächtnis“ zeigt im Vorführ-Modus nicht Momos laufendes Gedächtnis, sondern einen ausgesuchten Auszug daraus
(vorfuehr_gedaechtnis.json neben der Datenbank, von Hand durchgesehen; „wir nehmen unseren und ändern
dann ab“). Was dort nicht steht, kommt nie ins Bild, auch nichts neu Gelerntes. Fehlt die Datei oder ist sie beschädigt,
erscheinen die erfundenen Einträge unten. Gleiche Klasse (wiki.Wiki), eigene Datei im Zwischenspeicher des Systems. Momos Antworten benutzen sie nicht. Was er über sich
selbst sagt, stimmt (momo_vorfuehrung.md). Die Nummern beginnen weit über denen der echten Einträge, damit ein Löschknopf
auf einer noch offenen Seite nie einen echten Eintrag trifft."""
import json, os, tempfile, threading, time

ERSTE_NUMMER = 900_000_000
AUSZUG = os.environ.get("MOMO_VORFUEHR_GEDAECHTNIS", "/opt/momo/gedaechtnis/vorfuehr_gedaechtnis.json")
ERFUNDEN = "Beispielgedächtnis für den Vorführ-Modus, alle Menschen sind erfunden"
# (Thema, Text, Art, über wen, von wem, vor wie vielen Tagen, wie oft bestätigt)
EINTRAEGE = [
    ("Mein Gehirn", "Ich denke mit einem Computer in meinem Rucksack.", "wissen", [], "Oskar", 38, 6),
    ("Mein Körper", "Mein Körper kommt aus dem 3D-Drucker.", "wissen", [], "Oskar", 38, 5),
    ("Meine Sprachen", "Ich spreche Deutsch, Englisch, Vietnamesisch und Spanisch.", "wissen", [], "Lina", 36, 4),
    ("Lina", "Lina trinkt morgens am liebsten Tee mit Minze.", "person", ["Lina"], "Lina", 35, 3),
    ("Klavier", "Lina lernt gerade ein neues Stück auf dem Klavier.", "ereignis", ["Lina"], "Lina", 20, 3),
    ("Klavier", "Oskar kann auf dem Klavier nur ein einziges Lied.", "wissen", ["Oskar"], "Lina", 18, 2),
    ("Balkon", "Auf dem Balkon wachsen Tomaten und Minze.", "ort", [], "Lina", 33, 4),
    ("Tomaten", "Lina gießt die Tomaten jeden zweiten Abend.", "gewohnheit", ["Lina"], "Oskar", 21, 3),
    ("Minze", "Frische Minze kommt in den Tee und in die Limonade.", "wissen", [], "Lina", 19, 2),
    ("Wandern", "Lina wandert gern und sammelt dabei Steine.", "person", ["Lina"], "Lina", 14, 2),
    ("Steine", "Der glatte graue Stein im Regal kommt von einer Wanderung.", "ding", ["Lina"], "Lina", 12, 1),
    ("Oskar", "Oskar lötet gern und hört dabei Radio.", "person", ["Oskar"], "Oskar", 34, 4),
    ("Werkbank", "Auf der Werkbank liegt immer ein Schraubendreher zu viel.", "ort", ["Oskar"], "Lina", 30, 3),
    ("Schraubendreher", "Der kleine Schraubendreher hat einen gelben Griff.", "ding", [], "Oskar", 28, 2),
    ("Radio", "Beim Löten läuft das Radio leise im Hintergrund.", "gewohnheit", ["Oskar"], "Oskar", 25, 2),
    ("3D-Drucker", "Der 3D-Drucker braucht für ein großes Teil eine ganze Nacht.", "ding", [], "Oskar", 24, 3),
    ("Kaffee", "Oskar trinkt seinen Kaffee schwarz.", "person", ["Oskar"], "Oskar", 22, 5),
    ("Schach", "Oskar und Frida spielen am Wochenende Schach.", "gewohnheit", ["Oskar", "Frida"], "Frida", 16, 4),
    ("Frida", "Frida mag Dinosaurier und kennt sehr viele Namen.", "person", ["Frida"], "Frida", 32, 5),
    ("Dinosaurier", "Fridas Lieblingsdinosaurier ist der Triceratops.", "wissen", ["Frida"], "Frida", 31, 4),
    ("Triceratops", "Der Triceratops hatte drei Hörner und fraß Pflanzen.", "wissen", [], "Frida", 31, 2),
    ("Malen", "Frida hat ein Bild von mir gemalt, mit langen Antennen.", "ereignis", ["Frida"], "Frida", 15, 3),
    ("Bild am Kühlschrank", "Das Bild von Frida hängt am Kühlschrank.", "ding", ["Frida"], "Lina", 14, 2),
    ("Spanisch", "Frida übt mit mir Spanisch, gerade sind es die Farben.", "ereignis", ["Frida"], "Frida", 6, 3),
    ("Farben", "Grün heißt auf Spanisch verde.", "wissen", [], "Frida", 6, 2),
    ("Mochi", "Mochi ist eine Katze mit weißen Pfoten.", "person", ["Mochi"], "Lina", 33, 6),
    ("Fensterbank", "Mochi schläft am liebsten auf der Fensterbank.", "ort", ["Mochi"], "Frida", 27, 4),
    ("Staubsauger", "Vor dem Staubsauger läuft Mochi weg.", "gewohnheit", ["Mochi"], "Oskar", 17, 3),
    ("Futter", "Mochi bekommt morgens und abends Futter.", "gewohnheit", ["Mochi"], "Lina", 13, 2),
    ("Sofa", "Vor dem Sofa liegt ein runder Teppich.", "ort", [], "Lina", 29, 2),
    ("Teppich", "Auf dem Teppich muss ich beim Gehen besonders aufpassen.", "wissen", [], "Oskar", 9, 2),
    ("Kuchen", "Zum Geburtstag von Frida gibt es Schokoladenkuchen.", "ereignis", ["Frida"], "Lina", 8, 2),
    ("Regen", "Wenn es regnet, spielen alle drinnen.", "wissen", [], "Frida", 7, 1),
    ("Sterne", "Oskar zeigt Frida abends die Sterne.", "ereignis", ["Oskar", "Frida"], "Frida", 5, 2),
    ("Großer Wagen", "Der Große Wagen besteht aus sieben hellen Sternen.", "wissen", [], "Oskar", 5, 2),
    ("Frühstück", "Am Sonntag frühstücken alle zusammen.", "gewohnheit", ["Lina", "Oskar", "Frida"], "Lina", 4, 3),
]
GESPRAECHE = [(["Frida"], "Frida hat die Farben auf Spanisch geübt.", 6), (["Oskar", "Frida"], "Es ging um die Sterne und den Großen Wagen.", 5),
              (["Lina"], "Lina hat vom Klavier und vom Balkon erzählt.", 3), (["Oskar"], "Oskar hat ein neues Teil gedruckt.", 2)]
GESICHTER, STIMMEN = ("Lina", "Oskar", "Frida"), ("Lina", "Oskar")
_sperre, _stand = threading.Lock(), {"wiki": None, "datei": None, "kopf": None}


def _leer():
    import wiki
    w = wiki.Wiki(os.path.join(tempfile.mkdtemp(prefix="momo_vorfuehr_"), "gedaechtnis.db"))
    with w.l:
        w.db.execute("INSERT INTO eintraege (id, thema, text) VALUES (?, 'x', 'x')", (ERSTE_NUMMER,)); w.db.commit()
    return w


def _dazu(w, thema, text, art, ueber, von, erstellt, bestaetigt, n):
    eid = w.lernen(thema, text, art, ueber, von[0] if von else "", sicher=0.9)
    with w.l:
        for p in von[1:]: w.db.execute("INSERT INTO quellen (eintrag, person) VALUES (?,?)", (eid, p))
        w.db.execute("UPDATE eintraege SET erstellt=?, bestaetigt=?, n_bestaetigt=? WHERE id=?", (erstellt, bestaetigt, n, eid)); w.db.commit()


def _auszug(d):
    """Auszug aus dem echten Gedächtnis → (Wiki, Kopfdaten)."""
    w = _leer()
    for e in d["eintraege"]: _dazu(w, e["thema"], e["text"], e["art"], e["ueber"], e["von"], e["erstellt"], e["bestaetigt"], e["n"])
    w.loeschen(ERSTE_NUMMER)
    return w, {"hinweis": d["hinweis"], "gespraeche": d["gespraeche"], "gesichter": d["gesichter"], "stimmen": d["stimmen"]}


def _erfunden():
    vor = lambda tage: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - tage * 86400))
    w = _leer()
    for thema, text, art, ueber, von, tage, n in EINTRAEGE: _dazu(w, thema, text, art, ueber, [von], vor(tage), vor(tage / (n + 1)), n)
    for wer, text, tage in GESPRAECHE:
        g = w.gespraech(wer, text)
        with w.l: w.db.execute("UPDATE gespraeche SET ende=? WHERE id=?", (vor(tage), g)); w.db.commit()
    w.loeschen(ERSTE_NUMMER)
    return w, {"hinweis": ERFUNDEN, "gespraeche": len(GESPRAECHE), "gesichter": GESICHTER, "stimmen": STIMMEN}


def daten():
    """Antwort für /wiki.json im Vorführ-Modus, gleich aufgebaut wie die echte, dazu "beispiel": Hinweis für die Seite."""
    with _sperre:
        try: marke = os.stat(AUSZUG).st_mtime_ns
        except OSError: marke = 0
        if _stand["wiki"] is None or _stand["datei"] != marke:                # nach einer Änderung an der Datei neu aufbauen
            bau = None
            if marke:
                try:
                    with open(AUSZUG, encoding="utf-8") as f: bau = _auszug(json.load(f))
                except Exception as e: print("  Vorführ-Gedächtnis nicht lesbar, zeige das erfundene:", repr(e)[:100], flush=True)
            _stand["wiki"], _stand["kopf"] = bau or _erfunden(); _stand["datei"] = marke
        w, k = _stand["wiki"], _stand["kopf"]
    d = {"beispiel": k["hinweis"], "graph": w.graph(personen=k["gesichter"]), "eintraege": w.alle(), "steckbriefe": w.steckbriefe(k["gesichter"], k["stimmen"])}
    d["graph"]["zahlen"]["gespraeche"] = d["steckbriefe"][0]["gespraeche"] = k["gespraeche"]
    return d
