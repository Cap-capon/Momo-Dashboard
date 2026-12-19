#!/usr/bin/env python3
"""faehigkeiten.py – Fähigkeiten als Bausteine (Soll N-4).

Eine neue Fähigkeit ist eine Datei im Ordner faehigkeiten/ neben dem Programm. Nach dem Neustart kennt das große Gehirn sie als
Werkzeug; gespraech.py muss dafür nicht geändert werden. Eine Datei enthält:

    NAME = "wuerfel"                       # Name des Werkzeugs: Kleinbuchstaben, Ziffern, Unterstrich
    BESCHREIBUNG = "Würfelt …"             # wann das große Gehirn es benutzen soll
    PARAMETER = {"seiten": {"type": "integer", "description": "…"}}      # JSON-Schema der Angaben
    NOETIG = []                            # Pflicht-Angaben (kann fehlen)
    def ausfuehren(momo, **angaben): …     # → Text für das große Gehirn (was dabei herauskam; es formuliert daraus die Antwort)

momo ist der laufende Roboter. Für eigenen Zustand (ein laufendes Spiel) steht momo.baustein bereit: ein dict je Baustein, nur im
Arbeitsspeicher. Bausteine speichern nichts über Menschen und schicken nichts ins Netz; wer das braucht, baut es im Hauptprogramm.
Eine Datei mit Fehler wird übersprungen und im Protokoll genannt; die anderen laufen.
"""
import importlib.util
import os
import re

ORDNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "faehigkeiten")


def laden(ordner=None, vergeben=()):
    """Alle Bausteine laden. vergeben: Namen, die es als Werkzeug schon gibt (werden nicht überschrieben). → {Name: Modul}"""
    ordner, raus = ordner or ORDNER, {}
    try: dateien = sorted(f for f in os.listdir(ordner) if f.endswith(".py") and not f.startswith("_"))
    except OSError: return raus
    for f in dateien:
        try:
            spec = importlib.util.spec_from_file_location("faehigkeit_" + f[:-3], os.path.join(ordner, f))
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            name = getattr(m, "NAME", "")
            if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", name or ""): raise ValueError("NAME fehlt oder ist ungültig")
            if name in vergeben or name in raus: raise ValueError(f"den Namen „{name}“ gibt es schon")
            if not isinstance(getattr(m, "BESCHREIBUNG", None), str) or len(m.BESCHREIBUNG) < 10: raise ValueError("BESCHREIBUNG fehlt")
            if not isinstance(getattr(m, "PARAMETER", None), dict): raise ValueError("PARAMETER fehlt")
            if not callable(getattr(m, "ausfuehren", None)): raise ValueError("ausfuehren() fehlt")
            raus[name] = m
        except Exception as e:
            print(f"  Fähigkeiten: {f} übersprungen ({repr(e)[:120]})", flush=True)
    return raus


def werkzeuge(mods):
    """Die Bausteine als Werkzeug-Beschreibungen für das Sprachmodell."""
    return [{"type": "function", "function": {"name": n, "description": m.BESCHREIBUNG,
                                              "parameters": {"type": "object", "properties": m.PARAMETER, "required": list(getattr(m, "NOETIG", []))}}} for n, m in mods.items()]


def ausfuehren(mods, name, momo, angaben):
    """Einen Baustein ausführen. → Text (auch bei Fehler: ein Satz, mit dem das Gehirn weiterkommt) oder None, wenn es den Baustein nicht gibt."""
    m = mods.get(name)
    if m is None: return None
    if not hasattr(momo, "baustein"): momo.baustein = {}
    momo.baustein.setdefault(name, {})
    try:
        r = m.ausfuehren(momo, **{k: v for k, v in (angaben or {}).items() if k in m.PARAMETER})
        return str(r) if r else "erledigt"
    except Exception as e:
        print(f"  Fähigkeit {name}:", repr(e)[:160], flush=True)
        return "Das hat gerade nicht geklappt. Sag das ehrlich."
