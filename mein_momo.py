"""mein_momo.py – was nur ein bestimmter Momo über seine Menschen und sein Zuhause weiß.

Die Seele (momo_seele.md) und der Code gelten für jeden Momo. Namen, Wohnort, Adresse, Kosenamen und die eigene
Baugeschichte stehen nur in privat/ (in der Seele als Ersatz einzelner Zeilen, damit Verbesserungen der Seele weiter ankommen) neben dem Programm (privat/mein_momo.json, privat/momo_entstehung.md,
privat/momo_vorfuehrung.md). Fehlt der Ordner, startet Momo leer und lernt alles selbst. github_export.py lässt
privat/ weg. MOMO_PRIVAT zeigt auf einen anderen Ordner (die Prüfsuite setzt einen leeren).
"""
import json, os

HIER = os.path.dirname(os.path.abspath(__file__))
ORDNER = os.environ.get("MOMO_PRIVAT", os.path.join(HIER, "privat"))


def _laden():
    try:
        with open(os.path.join(ORDNER, "mein_momo.json"), encoding="utf-8") as f: d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


DATEN = _laden()


def wert(name, sonst=""):
    v = DATEN.get(name)
    return v if isinstance(v, str) and v.strip() else sonst


def ueber_mich():
    return [str(z).strip() for z in DATEN.get("ueber_mich") or [] if str(z).strip()]


def ueber_mich_sprache(sprache):
    return str((DATEN.get("ueber_mich_sprachen") or {}).get(sprache) or "").strip()


def selbstwissen(allgemein):
    """Allgemeines Selbstwissen [(Thema, Satz)], Einträge aus privat/ ersetzen gleiche Themen oder kommen dazu."""
    eigen = [(str(t), str(s)) for t, s in (DATEN.get("selbstwissen") or []) if t and s]
    ersatz = dict(eigen)
    raus = [(t, ersatz.pop(t, s)) for t, s in allgemein]
    return raus + [(t, s) for t, s in eigen if t in ersatz]


def seele(text):
    """Die ausgelieferte Seele mit den eigenen Zeilen dieses Momo („seele_ersatz“: [allgemeine Zeile, eigene Zeile]), Rest unverändert."""
    for allgemein, eigen in DATEN.get("seele_ersatz") or []:
        text = text.replace(str(allgemein), str(eigen))
    return text


def datei(name):
    p = os.path.join(ORDNER, name)
    return p if os.path.isfile(p) else os.path.join(HIER, name)
