#!/usr/bin/env python3
"""wiki.py – Momos Gedächtnis als kleines Wiki auf der NVMe (, „wie ein kleines Wiki, was er so
gelernt hat, hier ist die NVMe der richtige Ansatz“).

Eine SQLite-Datei (dieselbe wie Gesichter und Stimmen: /opt/momo/gedaechtnis/momo.db), WAL-Modus, Volltextsuche FTS5.
Im Arbeitsspeicher liegt davon nichts: je Antwort werden die passenden Einträge gesucht (höchstens 5) und dem Gehirn
mitgegeben. Kein Postgres: ein Prozess, ein Schreiber, übersteht hartes Ausschalten, Sicherung = eine Datei.

Tabellen
  eintraege      id, thema, text, art (person|ding|ort|ereignis|wissen), sprache, erstellt, bestaetigt, n_bestaetigt,
                 sicher (0…1), ersetzt_durch (id des neueren Eintrags; NULL = gilt)
  quellen        eintrag → von wem gelernt (person), in welchem Gespräch, wann
  bezuege        eintrag → person (über wen der Eintrag etwas sagt)  oder  eintrag → eintrag (Wiki-Link)
  gespraeche     kurze Zusammenfassung je Gespräch (wer, wann, worüber), kein Wortprotokoll
  eintraege_fts  Volltextindex über thema und text (über Trigger aktuell gehalten)

Regeln
  - Korrigieren statt doppeln: neuer Text zum selben Thema und zur selben Person → alter Eintrag bekommt ersetzt_durch.
    Derselbe Text noch einmal → n_bestaetigt + 1, kein neuer Eintrag.
  - Vergessen: vergessen(person) löscht alles, was über die Person ist oder nur von ihr stammt.
  - Gäste-Modus: es wird nichts geschrieben. Einträge zu einer Person nur, wenn Momo sie kennt (Einwilligung beim
    Kennenlernen); das prüft gespraech.py vor dem Aufruf.
  - Nichts hiervon verlässt den Roboter.
"""
import os, re, sqlite3, threading, unicodedata

DB = "/opt/momo/gedaechtnis/momo.db"
ARTEN = ("person", "ding", "ort", "ereignis", "wissen", "gewohnheit")     # gewohnheit: was Momo sich angewöhnen soll
MAX_PROMPT = 5
UNBESTAETIGT = 0.6                 # Einträge mit geringerer Sicherheit gelten als unbestätigt: nicht ins Gespräch, nicht in „Mein Raum“
# Wörter ohne Suchwert (Deutsch, etwas Vietnamesisch)
STOPP = set("""der die das den dem des ein eine einen einem einer eines und oder aber auch nicht kein keine ich du er sie es wir ihr
mich dich sich mir dir uns euch mein dein sein ihr unser euer ist bin bist sind seid war waren hat habe hast haben hatte wird werden
kann kannst können will willst wollen soll muss mag was wer wie wo wann warum wieso welche welcher welches dass ob weil wenn als so
zu zum zur in im an am auf aus bei mit nach von vom vor für über unter um durch gegen ohne bis seit noch schon nur sehr mal mehr
da hier dort dann denn doch ja nein bitte danke momo mir's gern gerne eigentlich gerade heute jetzt immer man etwas alles viel
weißt weiß sag sagen erzähl erzählen kennst kennen gibt geht machen macht
là và của có không tôi bạn mình anh chị em cái này đó gì ở một những các được cho với""".split())

SCHEMA = """
CREATE TABLE IF NOT EXISTS eintraege (
  id INTEGER PRIMARY KEY, thema TEXT NOT NULL, text TEXT NOT NULL, art TEXT NOT NULL DEFAULT 'wissen',
  sprache TEXT NOT NULL DEFAULT 'de', erstellt TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  bestaetigt TEXT NOT NULL DEFAULT (datetime('now','localtime')), n_bestaetigt INTEGER NOT NULL DEFAULT 1,
  sicher REAL NOT NULL DEFAULT 0.8, ersetzt_durch INTEGER REFERENCES eintraege(id) ON DELETE SET NULL);
CREATE TABLE IF NOT EXISTS gespraeche (
  id INTEGER PRIMARY KEY, personen TEXT NOT NULL DEFAULT '', beginn TEXT, ende TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  zusammenfassung TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS quellen (
  id INTEGER PRIMARY KEY, eintrag INTEGER NOT NULL REFERENCES eintraege(id) ON DELETE CASCADE, person TEXT NOT NULL DEFAULT '',
  gespraech INTEGER REFERENCES gespraeche(id) ON DELETE SET NULL, zeit TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS bezuege (
  eintrag INTEGER NOT NULL REFERENCES eintraege(id) ON DELETE CASCADE, person TEXT,
  nach INTEGER REFERENCES eintraege(id) ON DELETE CASCADE, UNIQUE (eintrag, person, nach));
CREATE TABLE IF NOT EXISTS gefragt (
  person TEXT NOT NULL, thema TEXT NOT NULL, zeit TEXT NOT NULL DEFAULT (datetime('now','localtime')), UNIQUE (person, thema));
CREATE INDEX IF NOT EXISTS bezuege_person ON bezuege(person);
CREATE INDEX IF NOT EXISTS quellen_eintrag ON quellen(eintrag);
CREATE INDEX IF NOT EXISTS eintraege_thema ON eintraege(thema);
CREATE VIRTUAL TABLE IF NOT EXISTS eintraege_fts USING fts5(thema, text, content='eintraege', content_rowid='id',
  tokenize="unicode61 remove_diacritics 2");
CREATE TRIGGER IF NOT EXISTS eintraege_ai AFTER INSERT ON eintraege BEGIN
  INSERT INTO eintraege_fts(rowid, thema, text) VALUES (new.id, new.thema, new.text); END;
CREATE TRIGGER IF NOT EXISTS eintraege_ad AFTER DELETE ON eintraege BEGIN
  INSERT INTO eintraege_fts(eintraege_fts, rowid, thema, text) VALUES ('delete', old.id, old.thema, old.text); END;
CREATE TRIGGER IF NOT EXISTS eintraege_au AFTER UPDATE OF thema, text ON eintraege BEGIN
  INSERT INTO eintraege_fts(eintraege_fts, rowid, thema, text) VALUES ('delete', old.id, old.thema, old.text);
  INSERT INTO eintraege_fts(rowid, thema, text) VALUES (new.id, new.thema, new.text); END;
"""


# „Bello ist unser Hund“, „Mia ist eine Katze“: daran erkennt der Steckbrief ein Tier
TIER = re.compile(r"\bist\b(?: \w+){0,3} (hund|hündin|welpe|katze|kater|kätzchen|vogel|papagei|wellensittich|kanarienvogel|hamster|kaninchen|hase|meerschweinchen|"
                  r"pferd|pony|fisch|schildkröte|maus|ratte|schlange|huhn|ziege|schaf|esel)\b", re.I)


# Im Steckbrief zuerst, was ein Mensch ist und mag; was er einmal gesagt oder gefragt hat, kommt danach
NEBENSACHE = re.compile(r"\bhat (zu \w+ )?(gesagt|erzählt|gefragt|festgestellt|mitgeteilt|gemeint|erwähnt|bemerkt)\b|\bfand es\b|\bteilt mit\b|\bin einer bestimmten\b|\bhat sich verändert\b", re.I)


def _kern(t):
    """Für den Vergleich „derselbe Text?“: klein, ohne Satzzeichen und Akzente."""
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return re.sub(r"[^a-z0-9 ]", "", "".join(c for c in t if not unicodedata.combining(c)).replace("ß", "ss")).strip()


def _woerter(frage):
    """Suchwörter aus einem Satz: ohne Füllwörter, ab 3 Buchstaben; lange Wörter als Wortanfang (Beugung, Mehrzahl)."""
    raus = []
    for w in re.findall(r"[^\W\d_]{3,}", unicodedata.normalize("NFC", frage or "").lower()):
        if w in STOPP or w in raus: continue
        raus.append(w)
    return raus[:8]


class Wiki:
    def __init__(self, pfad=None, gast=False):
        self.gast, self.pfad = gast, pfad or DB
        os.makedirs(os.path.dirname(self.pfad), exist_ok=True)
        self.db = sqlite3.connect(self.pfad, check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.l = threading.RLock()
        with self.l:
            self.db.execute("PRAGMA journal_mode=WAL"); self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.executescript(SCHEMA)
            spalten = {r[1] for r in self.db.execute("PRAGMA table_info(eintraege)")}
            if "n_erwaehnt" not in spalten:               # wie oft Momo den Eintrag schon benutzt hat (für Abwechslung)
                self.db.execute("ALTER TABLE eintraege ADD COLUMN n_erwaehnt INTEGER NOT NULL DEFAULT 0")
                self.db.execute("ALTER TABLE eintraege ADD COLUMN erwaehnt TEXT")
            self.db.commit()
        self._alt_uebernehmen()

    # ---------------------------------------------------------------- schreiben
    def _alt_uebernehmen(self):
        """Einmalig: Zeilen der alten Tabelle fakten (person, fakt) als Einträge übernehmen. Sätze, die mit „Ich …“
        anfangen, waren Momos eigene Sätze aus alten Schleifen und bleiben draußen."""
        with self.l:
            if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='fakten'").fetchone(): return 0
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='fakten_uebernommen'").fetchone(): return 0
            zeilen = self.db.execute("SELECT person, fakt FROM fakten ORDER BY id").fetchall()
        n = 0
        for z in zeilen:
            p, f = (z["person"] or "").strip(), (z["fakt"] or "").strip()
            if not f or re.match(r"(ich|mir|mich)\b", f, re.I): continue
            n += bool(self.lernen(" ".join(_woerter(f)[:3]) or f[:30], f, art="person" if p and p != "Wissen" else "wissen",
                                  ueber=[p] if p and p != "Wissen" else [], von=""))
        with self.l:
            self.db.execute("CREATE TABLE IF NOT EXISTS fakten_uebernommen (zeit TEXT)"); self.db.commit()
        return n

    def lernen(self, thema, text, art="wissen", ueber=(), von="", gespraech=None, sprache="de", sicher=0.8):
        """Neuen Eintrag ablegen. ueber = Personen, über die er etwas sagt; von = wer es gesagt hat.
        → id des gültigen Eintrags oder None (Gäste-Modus, leer)."""
        thema, text = " ".join((thema or "").split())[:80], " ".join((text or "").split())[:400]
        if self.gast or not thema or len(text) < 3: return None
        art = art if art in ARTEN else "wissen"
        ueber = sorted({p.strip() for p in ueber if p and p.strip() and p.strip() != "?"})
        with self.l:
            alt = self.db.execute("SELECT e.id, e.text FROM eintraege e WHERE e.ersetzt_durch IS NULL AND lower(e.thema) = lower(?)",
                                  (thema,)).fetchall()
            gleiche_person = []
            for a in alt:                             # nur Einträge über dieselben Personen sind „dasselbe Thema“
                pa = sorted(r["person"] for r in self.db.execute("SELECT person FROM bezuege WHERE eintrag=? AND person IS NOT NULL", (a["id"],)))
                if pa == ueber: gleiche_person.append(a)
            for a in gleiche_person:
                if _kern(a["text"]) == _kern(text):   # schon bekannt: bestätigen
                    self.db.execute("UPDATE eintraege SET bestaetigt=datetime('now','localtime'), n_bestaetigt=n_bestaetigt+1, "
                                    "sicher=min(1.0, sicher+0.05) WHERE id=?", (a["id"],))
                    self.db.execute("INSERT INTO quellen (eintrag, person, gespraech) VALUES (?,?,?)", (a["id"], von or "", gespraech))
                    self.db.commit(); return a["id"]
            c = self.db.execute("INSERT INTO eintraege (thema, text, art, sprache, sicher) VALUES (?,?,?,?,?)",
                                (thema, text, art, sprache, max(0.0, min(1.0, sicher))))
            neu = c.lastrowid
            for a in gleiche_person:                  # Korrektur: der alte gilt nicht mehr, bleibt aber nachlesbar
                self.db.execute("UPDATE eintraege SET ersetzt_durch=? WHERE id=?", (neu, a["id"]))
            self.db.execute("INSERT INTO quellen (eintrag, person, gespraech) VALUES (?,?,?)", (neu, von or "", gespraech))
            for p in ueber:
                self.db.execute("INSERT OR IGNORE INTO bezuege (eintrag, person, nach) VALUES (?,?,NULL)", (neu, p))
            # Wiki-Links: andere gültige Einträge, deren Thema in diesem Text vorkommt (und umgekehrt)
            for r in self.db.execute("SELECT id, thema, text FROM eintraege WHERE ersetzt_durch IS NULL AND id != ?", (neu,)).fetchall():
                t_alt, t_neu = _kern(r["thema"]), _kern(thema)
                if (len(t_alt) >= 3 and re.search(rf"\b{re.escape(t_alt)}", _kern(text))) or \
                   (len(t_neu) >= 3 and re.search(rf"\b{re.escape(t_neu)}", _kern(r["text"]))):
                    self.db.execute("INSERT OR IGNORE INTO bezuege (eintrag, person, nach) VALUES (?,NULL,?)", (neu, r["id"]))
            self.db.commit()
            return neu

    def gespraech(self, personen, zusammenfassung, beginn=None):
        if self.gast: return None
        with self.l:
            c = self.db.execute("INSERT INTO gespraeche (personen, beginn, zusammenfassung) VALUES (?,?,?)",
                                (", ".join(sorted(p for p in personen if p and p != "?")), beginn, " ".join((zusammenfassung or "").split())[:400]))
            self.db.commit(); return c.lastrowid

    def loeschen(self, eid):
        with self.l:
            n = self.db.execute("DELETE FROM eintraege WHERE id=?", (int(eid),)).rowcount
            self.db.commit(); return n

    def zuruecknehmen(self, eid):
        """Einen Eintrag als überholt markieren (nicht löschen): er kommt in keiner Antwort mehr vor, steht aber noch auf der
        Seite „Gedächtnis“. Für „Momo, vergiss das“: ein verhörter Befehl soll nichts endgültig zerstören. → 1 oder 0."""
        with self.l:
            n = self.db.execute("UPDATE eintraege SET ersetzt_durch=id WHERE id=? AND ersetzt_durch IS NULL", (int(eid),)).rowcount
            self.db.commit(); return n

    def quelle_zaehlen(self, von):
        """Wie viele gültige Einträge stammen nur aus dieser Quelle (z. B. „Fernsehen“)? Einträge, die auch ein Mensch bestätigt hat, zählen nicht."""
        with self.l:
            return self.db.execute("SELECT COUNT(*) FROM eintraege WHERE ersetzt_durch IS NULL AND id IN "
                                   "(SELECT eintrag FROM quellen GROUP BY eintrag HAVING SUM(person = ?) > 0 AND SUM(person != ?) = 0)", (von, von)).fetchone()[0]

    def quelle_zuruecknehmen(self, von):
        """Alle Einträge, die nur aus dieser Quelle stammen, als überholt markieren (wie zuruecknehmen: nicht löschen, sie stehen noch auf der
        Seite „Gedächtnis“). Für „Momo, vergiss alles aus dem Fernsehen“. → Zahl der Einträge."""
        with self.l:
            n = self.db.execute("UPDATE eintraege SET ersetzt_durch=id WHERE ersetzt_durch IS NULL AND id IN "
                                "(SELECT eintrag FROM quellen GROUP BY eintrag HAVING SUM(person = ?) > 0 AND SUM(person != ?) = 0)", (von, von)).rowcount
            self.db.commit(); return n

    def ding_verwerfen(self, name):
        """Einen nur gesehenen Gegenstand zurücknehmen („Das ist keine Kaffeemaschine“): Er kommt in keiner Antwort mehr vor, steht
        aber noch auf der Seite „Gedächtnis“. → Zahl der Einträge."""
        with self.l:
            n = self.db.execute("UPDATE eintraege SET ersetzt_durch=id WHERE ersetzt_durch IS NULL AND art='ding' AND lower(thema)=lower(?)", ((name or "").strip(),)).rowcount
            self.db.commit(); return n

    def ding_bekannt(self, name):
        """Hat Momo einen Gegenstand dieses Namens gesehen und gemerkt (auch unbestätigt)?"""
        with self.l:
            return self.db.execute("SELECT 1 FROM eintraege WHERE ersetzt_durch IS NULL AND art='ding' AND lower(thema)=lower(?) LIMIT 1", ((name or "").strip(),)).fetchone() is not None

    def gespraech_verwerfen(self, eids):
        """Die Zusammenfassung der Gespräche leeren, aus denen die Einträge eids stammen: Wer etwas daraus vergessen lässt („Momo, vergiss,
        """
        eids = [int(e) for e in eids]
        if not eids: return 0
        with self.l:
            n = self.db.execute(f"UPDATE gespraeche SET zusammenfassung='' WHERE zusammenfassung != '' AND id IN "
                                f"(SELECT gespraech FROM quellen WHERE gespraech IS NOT NULL AND eintrag IN ({','.join('?' * len(eids))}))", eids).rowcount
            self.db.commit(); return n

    def umbenennen(self, alt, neu):
        """Ein Mensch war falsch geschrieben: den Namen überall ersetzen, in den Bezügen, Quellen, Gesprächen
        und im Wortlaut der Einträge. Nichts wird gelöscht. → Zahl der geänderten Zeilen."""
        alt, neu = (alt or "").strip(), (neu or "").strip()
        if not alt or not neu or alt.lower() == neu.lower(): return 0
        wort = re.compile(rf"(?<![\wäöüß]){re.escape(alt)}(?P<g>'?s)?(?![\wäöüß])", re.I)        # auch der Genitiv („… Fahrrad“ von jemandem)
        ers = lambda m: neu + (m.group("g") or "")
        n = 0
        with self.l:
            n += self.db.execute("UPDATE OR IGNORE bezuege SET person=? WHERE lower(person)=lower(?)", (neu, alt)).rowcount
            self.db.execute("DELETE FROM bezuege WHERE lower(person)=lower(?)", (alt,))          # nur Doppelte (gab es unter dem neuen Namen schon)
            n += self.db.execute("UPDATE quellen SET person=? WHERE lower(person)=lower(?)", (neu, alt)).rowcount
            n += self.db.execute("UPDATE OR IGNORE gefragt SET person=? WHERE lower(person)=lower(?)", (neu, alt)).rowcount
            self.db.execute("DELETE FROM gefragt WHERE lower(person)=lower(?)", (alt,))
            for r in self.db.execute("SELECT id, thema, text FROM eintraege").fetchall():
                th, tx = wort.sub(ers, r["thema"]), wort.sub(ers, r["text"])
                if (th, tx) != (r["thema"], r["text"]):
                    self.db.execute("UPDATE eintraege SET thema=?, text=? WHERE id=?", (th, tx, r["id"])); n += 1
            for g in self.db.execute("SELECT id, personen, zusammenfassung FROM gespraeche").fetchall():
                ps = ",".join((p.replace(p.strip(), neu) if p.strip().lower() == alt.lower() else p) for p in g["personen"].split(","))
                zs = wort.sub(ers, g["zusammenfassung"])
                if (ps, zs) != (g["personen"], g["zusammenfassung"]):
                    self.db.execute("UPDATE gespraeche SET personen=?, zusammenfassung=? WHERE id=?", (ps, zs, g["id"])); n += 1
            self.db.commit()
        return n

    def vergessen(self, person):
        """Alles über die Person und alles, was nur von ihr stammt. → Zahl der gelöschten Einträge."""
        person = (person or "").strip()
        if not person: return 0
        with self.l:
            ids = {r[0] for r in self.db.execute("SELECT eintrag FROM bezuege WHERE lower(person)=lower(?)", (person,))}
            for (e,) in self.db.execute("SELECT DISTINCT eintrag FROM quellen WHERE lower(person)=lower(?)", (person,)).fetchall():
                andere = self.db.execute("SELECT 1 FROM quellen WHERE eintrag=? AND lower(person)!=lower(?) AND person!=''", (e, person)).fetchone()
                if not andere: ids.add(e)
            ids |= {r[0] for r in self.db.execute("SELECT id FROM eintraege WHERE lower(thema)=lower(?)", (person,))}
            for e in ids: self.db.execute("DELETE FROM eintraege WHERE id=?", (e,))
            self.db.execute("DELETE FROM quellen WHERE lower(person)=lower(?)", (person,))
            self.db.execute("DELETE FROM gefragt WHERE lower(person)=lower(?)", (person,))
            for g in self.db.execute("SELECT id, personen FROM gespraeche").fetchall():
                if person.lower() in [p.strip().lower() for p in g["personen"].split(",")]:
                    self.db.execute("DELETE FROM gespraeche WHERE id=?", (g["id"],))
            self.db.commit()
            return len(ids)

    # ---------------------------------------------------------------- lesen
    def suchen(self, frage="", personen=(), n=MAX_PROMPT, nur_treffer=False):
        """Passende gültige Einträge: zuerst Treffer zur Frage (Volltext, bm25), dann Neuestes über die Anwesenden."""
        personen = [p for p in personen if p and p != "?"]
        raus, drin = [], set()
        def dazu(zeilen):
            for z in zeilen:
                if z["id"] not in drin and len(raus) < n: drin.add(z["id"]); raus.append(dict(z))
        with self.l:
            w = _woerter(frage)
            if w:
                q = " OR ".join(f'"{x}"*' if len(x) >= 5 else f'"{x}"' for x in w)
                try:
                    dazu(self.db.execute("SELECT e.* FROM eintraege_fts f JOIN eintraege e ON e.id = f.rowid "
                                         "WHERE eintraege_fts MATCH ? AND e.ersetzt_durch IS NULL AND e.sicher >= 0.6 ORDER BY bm25(eintraege_fts, 4.0, 1.0) LIMIT ?",
                                         (q, max(1, n - min(2, len(personen))))).fetchall())
                except sqlite3.OperationalError:
                    pass
            if personen and not nur_treffer:
                dazu(self.db.execute("SELECT DISTINCT e.* FROM eintraege e JOIN bezuege b ON b.eintrag = e.id WHERE e.ersetzt_durch IS NULL "
                                     "AND b.person IN (%s) ORDER BY e.bestaetigt DESC, e.id DESC LIMIT ?" % ",".join("?" * len(personen)),
                                     (*personen, n)).fetchall())
            for e in raus:
                e["ueber"] = [r[0] for r in self.db.execute("SELECT person FROM bezuege WHERE eintrag=? AND person IS NOT NULL", (e["id"],))]
        return raus

    def gesehen(self, thema, text, art="ding"):
        """Etwas, das Momo nur gesehen hat (Kamera, Bild-Gehirn), gilt erst beim zweiten Mal („er sieht
        Sachen, die nicht da sind“). Erstes Mal: Eintrag mit sicher 0,4 (unbestätigt, wird nirgends benutzt). Wird dasselbe
        Thema bei einem späteren Blick wieder gesehen: sicher 0,8. → "neu", "bestaetigt" oder "bekannt"."""
        if self.gast: return "bekannt"
        with self.l:
            z = self.db.execute("SELECT id, sicher FROM eintraege WHERE ersetzt_durch IS NULL AND lower(thema)=lower(?) AND art=?", (thema, art)).fetchone()
            if z is None:
                self.db.execute("INSERT INTO eintraege (thema, text, art, sicher) VALUES (?,?,?,0.4)", (thema[:80], text[:400], art))
                self.db.commit(); return "neu"
            if z["sicher"] < UNBESTAETIGT:
                self.db.execute("UPDATE eintraege SET sicher=0.8, n_bestaetigt=n_bestaetigt+1, bestaetigt=datetime('now','localtime') WHERE id=?", (z["id"],))
                self.db.commit(); return "bestaetigt"
            return "bekannt"

    def zweifelhaft_machen(self, muster="% gesehen. %"):
        """Einmalig: was das Bild-Gehirn vor dem nach einem einzigen Blick abgelegt hat, gilt als unbestätigt."""
        with self.l:
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='gesehen_geprueft'").fetchone(): return 0
            n = self.db.execute("UPDATE eintraege SET sicher=0.4 WHERE art='ding' AND n_bestaetigt<=1 AND text LIKE ?", (muster,)).rowcount
            self.db.execute("CREATE TABLE gesehen_geprueft (zeit TEXT)"); self.db.commit()
            return n

    def erwaehnt(self, ids):
        with self.l:
            for i in ids:
                self.db.execute("UPDATE eintraege SET n_erwaehnt=n_erwaehnt+1, erwaehnt=datetime('now','localtime') WHERE id=?", (i,))
            self.db.commit()

    def etwas_neues(self, personen=()):
        """Für Momos eigene Bemerkungen: der Eintrag, den er am seltensten benutzt hat (über die Anwesenden, sonst über
        Dinge, Orte, Wissen). So erzählt er nicht immer dasselbe. → Eintrag oder None.
        am zwölften November zweitausendsechsundzwanzig zum ersten Mal gesehen. Was ist denn das für eine Fernbedienung?“)."""
        personen = [p for p in personen if p and p != "?"]
        with self.l:
            z = None
            if personen:
                z = self.db.execute("SELECT DISTINCT e.* FROM eintraege e JOIN bezuege b ON b.eintrag=e.id WHERE e.ersetzt_durch IS NULL AND e.sicher >= 0.6 AND b.person IN (%s) "
                                    "ORDER BY e.n_erwaehnt, e.erwaehnt, random() LIMIT 1" % ",".join("?" * len(personen)), personen).fetchone()
            w = self.db.execute("SELECT * FROM eintraege WHERE ersetzt_durch IS NULL AND sicher >= 0.6 AND art NOT IN ('person', 'gewohnheit') "
                                "AND text NOT LIKE '%habe ich am % gesehen%' AND text NOT LIKE '%im Fernsehen%' ORDER BY n_erwaehnt, erwaehnt, random() LIMIT 1").fetchone()
            if z is None or (w is not None and w["n_erwaehnt"] < z["n_erwaehnt"]): z = w
        return dict(z) if z else None

    def luecke(self, person, themen):
        """Was weiß Momo über die Person noch nicht? themen: [(thema, [suchwörter]), …]. Erstes Thema, das weder in einem
        Eintrag über die Person vorkommt noch schon gefragt wurde. → thema oder None."""
        with self.l:
            texte = " ".join(_kern(r[0] + " " + r[1]) for r in self.db.execute(
                "SELECT e.thema, e.text FROM eintraege e JOIN bezuege b ON b.eintrag=e.id WHERE e.ersetzt_durch IS NULL AND lower(b.person)=lower(?)", (person,)))
            schon = {r[0] for r in self.db.execute("SELECT thema FROM gefragt WHERE lower(person)=lower(?)", (person,))}
        for thema, woerter in themen:
            if thema in schon or any(_kern(w) in texte for w in woerter): continue
            return thema
        return None

    def schon_gefragt(self, person):
        """Themen, nach denen Momo diese Person schon gefragt hat (Tabelle gefragt). → set"""
        with self.l:
            return {r[0] for r in self.db.execute("SELECT thema FROM gefragt WHERE lower(person)=lower(?)", (person,))}

    def gefragt(self, person, thema):
        if self.gast: return
        with self.l:
            self.db.execute("INSERT OR REPLACE INTO gefragt (person, thema) VALUES (?,?)", (person, thema)); self.db.commit()

    def letztes_gespraech(self, person):
        with self.l:
            for g in self.db.execute("SELECT personen, zusammenfassung, ende FROM gespraeche WHERE zusammenfassung != '' ORDER BY id DESC LIMIT 30"):
                if person.lower() in [p.strip().lower() for p in g["personen"].split(",")]: return dict(g)
        return None

    def fuer_prompt(self, frage="", personen=(), nur_treffer=False, n=None):
        """Kurzer Text für die Lage-Zeile des Gehirns, „“ wenn nichts passt. nur_treffer: nur Einträge, die zur Frage
        namens Bumu“ in jeder Lage, und Momo kam in jeder Antwort darauf zurück."""
        if self.gast: return ""
        z = self.suchen(frage, personen, n=3 if nur_treffer else (n or MAX_PROMPT), nur_treffer=nur_treffer)
        if nur_treffer:
            # Auf „Ja, natürlich, die sind Arbeit. …“ kam „Tom meint, ich sei dumm – … arbeiten muss“:
            # ein einzelnes gleiches Wort („Arbeit“) holte einen alten Eintrag in die Lage, Momo sprang ins alte Thema.
            # Ein Eintrag passt nur, wenn zwei Suchwörter der Frage darin vorkommen (bei einer Frage mit „?“ reicht eines).
            w = _woerter(frage); noetig = 1 if "?" in (frage or "") else 2
            def passt(e):
                t = unicodedata.normalize("NFC", f"{e['thema']} {e['text']}").lower()
                return sum(1 for x in w if (x[:5] if len(x) >= 5 else x) in t) >= noetig
            z = [e for e in z if passt(e)]
        self.erwaehnt([e["id"] for e in z])
        return " ".join(f"{e['thema']}: {e['text'].rstrip('.')}." for e in z)

    def gewohnheiten(self, n=6):
        """Was Momo sich angewöhnt hat (neueste zuerst): Sätze für die Lage, damit er sich daran hält."""
        if self.gast: return []
        with self.l:
            return [r[0] for r in self.db.execute("SELECT text FROM eintraege WHERE ersetzt_durch IS NULL AND art='gewohnheit' ORDER BY id DESC LIMIT ?", (n,))]

    def heute_gelernt(self):
        """Zahl der gültigen Einträge, die heute angelegt wurden."""
        with self.l:
            return self.db.execute("SELECT count(*) FROM eintraege WHERE ersetzt_durch IS NULL AND date(erstellt) = date('now','localtime')").fetchone()[0]

    def zahlen(self):
        with self.l:
            e = self.db.execute("SELECT count(*) FROM eintraege WHERE ersetzt_durch IS NULL").fetchone()[0]
            a = self.db.execute("SELECT count(*) FROM eintraege WHERE ersetzt_durch IS NOT NULL").fetchone()[0]
            g = self.db.execute("SELECT count(*) FROM gespraeche").fetchone()[0]
        return {"eintraege": e, "ueberholt": a, "gespraeche": g}

    def themen(self, art=None):
        with self.l:
            return {r[0].lower() for r in self.db.execute("SELECT thema FROM eintraege WHERE ersetzt_durch IS NULL" + (" AND art=?" if art else ""),
                                                          (art,) if art else ())}

    def personen(self):
        with self.l:
            return [r[0] for r in self.db.execute("SELECT DISTINCT person FROM bezuege WHERE person IS NOT NULL ORDER BY person")]

    def alle(self, mit_ueberholten=False, grenze=500):
        """Für die Wiki-Seite der Live-Ansicht."""
        with self.l:
            z = [dict(r) for r in self.db.execute("SELECT * FROM eintraege %s ORDER BY bestaetigt DESC, id DESC LIMIT ?"
                                                  % ("" if mit_ueberholten else "WHERE ersetzt_durch IS NULL"), (grenze,))]
            for e in z:
                e["ueber"] = [r[0] for r in self.db.execute("SELECT person FROM bezuege WHERE eintrag=? AND person IS NOT NULL", (e["id"],))]
                e["von"] = sorted({r[0] for r in self.db.execute("SELECT person FROM quellen WHERE eintrag=? AND person!=''", (e["id"],))})
        return z

    def steckbriefe(self, gesichter=(), stimmen=(), n=6):
        """Wen Momo kennt, je Mensch oder Tier ein Steckbrief für die Gedächtnis-Seite („man sieht
        nicht die Menschen oder Tiere, die er kennt, und was er über diese weiß“).
        → [{"name", "art": "Mensch"|"Tier", "tierart"?, "gesicht", "stimme", "n", "erzaehlt", "seit", "zuletzt", "gespraech"?,
            "wichtig": [{"id", "thema", "text", "n"}]}], wer am meisten Einträge hat zuerst.
        Wichtig = am häufigsten bestätigt, dann am sichersten, dann am neuesten; je Thema nur ein Eintrag."""
        alle = [e for e in self.alle(grenze=2000) if e["sicher"] >= UNBESTAETIGT]
        namen = {}
        for e in alle:
            for p in e["ueber"]: namen.setdefault(_kern(p), p)
        for p in list(gesichter) + list(stimmen):
            if p and p != "?": namen.setdefault(_kern(p), p)
        g_kern, s_kern = {_kern(p) for p in gesichter}, {_kern(p) for p in stimmen}
        raus = []
        for k, name in namen.items():
            if not k: continue
            es = [e for e in alle if any(_kern(p) == k for p in e["ueber"])]
            es.sort(key=lambda e: e["bestaetigt"], reverse=True)
            es.sort(key=lambda e: (bool(NEBENSACHE.search(e["text"])), -e["n_bestaetigt"], -round(e["sicher"], 1)))
            wichtig, themen = [], set()
            for e in es:
                if _kern(e["thema"]) in themen or e["art"] == "gewohnheit": continue
                themen.add(_kern(e["thema"])); wichtig.append({"id": e["id"], "thema": e["thema"], "text": e["text"], "n": e["n_bestaetigt"]})
                if len(wichtig) >= n: break
            tier = None
            for e in es:
                m = TIER.search(e["text"]) if re.search(rf"\b{re.escape(name)}\b", e["text"], re.I) else None
                if m: tier = m.group(1); break
            sb = {"name": name, "art": "Tier" if tier else "Mensch", "gesicht": k in g_kern, "stimme": k in s_kern, "n": len(es),
                  "erzaehlt": sum(1 for e in alle if any(_kern(p) == k for p in e["von"])),
                  "seit": min((e["erstellt"] for e in es), default=""), "zuletzt": max((e["bestaetigt"] for e in es), default=""), "wichtig": wichtig}
            if tier: sb["tierart"] = tier[:1].upper() + tier[1:].lower()
            lg = self.letztes_gespraech(name)
            if lg: sb["gespraech"] = {"ende": lg["ende"], "text": lg["zusammenfassung"][:300]}
            raus.append(sb)
        raus.sort(key=lambda b: (-(b["gesicht"] or b["stimme"]), -b["n"], b["name"].lower()))
        # Momo selbst: was er über sich weiß („Mein Gehirn“, „Mein Kopf“, „Ich …“)
        ich = [e for e in alle if re.match(r"(?i)(mein|meine|ich)\b", e["thema"]) or re.match(r"(?i)(ich|mein|meine)\b", e["text"])]
        ich.sort(key=lambda e: e["bestaetigt"], reverse=True); ich.sort(key=lambda e: (-e["n_bestaetigt"], -round(e["sicher"], 1)))
        wichtig, themen = [], set()
        for e in ich:
            if _kern(e["thema"]) in themen: continue
            themen.add(_kern(e["thema"])); wichtig.append({"id": e["id"], "thema": e["thema"], "text": e["text"], "n": e["n_bestaetigt"]})
            if len(wichtig) >= n: break
        z = self.zahlen()
        momo = {"name": "Momo", "art": "Roboter", "n": len(ich), "wichtig": wichtig, "seit": min((e["erstellt"] for e in alle), default=""),
                "eintraege": z["eintraege"], "gespraeche": z["gespraeche"], "kennt": [b["name"] for b in raus]}
        return [momo] + raus

    def graph(self, grenze=400, personen=()):
        """Wissen als Netz: Knoten = Momo, Personen, Themen, Einträge; Kanten = „über“, „gehört zu“, Wiki-Links, „gelernt von“.
        → {"knoten": [{"id", "art", "name", "text"?}], "kanten": [{"von", "nach", "art"}]}"""
        eintraege = [e for e in self.alle(grenze=grenze) if e["sicher"] >= UNBESTAETIGT]     # Unbestätigtes nicht ins Netz
        knoten, kanten, da = [{"id": "momo", "art": "momo", "name": "Momo"}], [], {"momo"}
        def knoten_dazu(k, art, name, **mehr):
            if k not in da: da.add(k); knoten.append(dict(id=k, art=art, name=name, **mehr))
        ids = {e["id"] for e in eintraege}
        for e in eintraege:
            t = "t:" + _kern(e["thema"])
            ist_person = any(_kern(p) == _kern(e["thema"]) for p in e["ueber"])
            if not ist_person:
                knoten_dazu(t, "thema", e["thema"])
            ek = f"e:{e['id']}"
            knoten_dazu(ek, "eintrag", e["text"][:40] + ("…" if len(e["text"]) > 40 else ""), text=e["text"], sicher=e["sicher"],
                        n=e["n_bestaetigt"], eid=e["id"])
            if not ist_person: kanten.append({"von": ek, "nach": t, "art": "thema"})
            for p in e["ueber"]:
                knoten_dazu("p:" + _kern(p), "person", p); kanten.append({"von": ek, "nach": "p:" + _kern(p), "art": "ueber"})
            for p in e["von"]:
                if p not in e["ueber"]:
                    knoten_dazu("p:" + _kern(p), "person", p); kanten.append({"von": ek, "nach": "p:" + _kern(p), "art": "von"})
        with self.l:
            for r in self.db.execute("SELECT eintrag, nach FROM bezuege WHERE nach IS NOT NULL").fetchall():
                if r[0] in ids and r[1] in ids: kanten.append({"von": f"e:{r[0]}", "nach": f"e:{r[1]}", "art": "link"})
        for p in personen:                                # Menschen, die Momo kennt (Gesicht/Stimme), auch ohne Eintrag
            if p and p != "?": knoten_dazu("p:" + _kern(p), "person", p)
        # Menschen hängen an Momo; Themen nur dann, wenn keiner ihrer Einträge an einem Menschen hängt
        an_mensch = {k["von"] for k in kanten if k["art"] in ("ueber", "von")}
        for k in list(knoten):
            if k["art"] == "person":
                kanten.append({"von": "momo", "nach": k["id"], "art": "kennt"})
            elif k["art"] == "thema" and not any(x["nach"] == k["id"] and x["von"] in an_mensch for x in kanten):
                kanten.append({"von": "momo", "nach": k["id"], "art": "kennt"})
        return {"knoten": knoten, "kanten": kanten, "zahlen": self.zahlen()}
