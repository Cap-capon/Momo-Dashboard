#!/usr/bin/env python3
"""messwerte.py – wertet /opt/momo/messwerte.jsonl aus (schreibt gespraech.py laufend, nur Zahlen, keine Inhalte).

Zielwerte aus 01_briefing/Projektbriefing.md und 06_dev_handoff/04_Software_Gehirn.md:
  M2  Antwortbeginn ≤ 3 s nach Sprechende
      erster Ton der Stimme < 0,8 s, Stimme schneller als Echtzeit (RTF < 1), kein Haken
"""
import argparse, json, statistics as st, sys

ap = argparse.ArgumentParser()
ap.add_argument("--datei", default="/opt/momo/messwerte.jsonl")
ap.add_argument("--seit", default="")
a = ap.parse_args()
try:
    z = [json.loads(l) for l in open(a.datei) if l.strip()]
except OSError:
    sys.exit(f"{a.datei} fehlt – läuft gespraech.py schon?")
z = [x for x in z if x.get("zeit", "") >= a.seit]


def reihe(art, feld):
    return [x[feld] for x in z if x.get("art") == art and isinstance(x.get(feld), (int, float)) and x[feld] >= 0]


def zeile(name, werte, ziel=None, kleiner=True, einheit=" s"):
    if not werte:
        print(f"  {name:34s} –"); return None
    w = sorted(werte); p90 = w[min(len(w) - 1, int(0.9 * len(w)))]
    ok = "" if ziel is None else ("  ✓" if (p90 <= ziel if kleiner else p90 >= ziel) else "  ✗")
    print(f"  {name:34s} Median {st.median(w):.2f}{einheit}  90 % {p90:.2f}{einheit}  max {w[-1]:.2f}{einheit}  (n = {len(w)})"
          + (f"  Ziel {'≤' if kleiner else '≥'} {ziel}{einheit}{ok}" if ziel is not None else ""))
    return p90


s = [x for x in z if x.get("art") == "start"]
print("Start:")
for x in s[-3:]:
    print(f"  {x['zeit']}: frei vor dem Laden {x.get('vor_laden')} MB → nach Qwen3 {x.get('nach_qwen3')} → nach Whisper "
          f"{x.get('nach_whisper')} → nach Stimme {x.get('nach_stimme')} → alles {x.get('nach_allem')} MB; "
          f"Stimme {'✓' if x.get('stimme') else '✗'}, Sehen {'✓' if x.get('sehen') else '✗'}, "
          f"Stimmerkennung {'✓' if x.get('stimmerkennung') else '✗'}")
print("Gespräch:")
zeile("Antwortbeginn nach Sprechende", reihe("antwort", "antwortbeginn_s"), 3.0)
zeile("Hören (Whisper)", reihe("hoeren", "whisper_s"))
zeile("erster Satz von Qwen3", [x["erster_satz_s"] for x in z if x.get("art") == "antwort" and x.get("erster_satz_s", -1) >= 0])
zeile("erster Ton nach Satzbeginn", reihe("antwort", "erster_ton_s"), 0.8)
zeile("Echtzeitfaktor Stimme (RTF)", reihe("antwort", "rtf"), 1.0, einheit="")
zeile("Prompt neu gerechnet (Token)", reihe("antwort", "prompt_token"), einheit="")
zeile("Qwen3 Token je Sekunde", reihe("antwort", "token_je_s"), einheit="")
a_ = [x for x in z if x.get("art") == "antwort" and "hakt" in x]
if a_: print(f"  Stimme hat gehakt: {sum(1 for x in a_ if x['hakt'])} von {len(a_)} Antworten")
print("Zustände:")
for art in ("aufwachen", "einschlafen", "begruessung", "beruehrung"):
    e = [x for x in z if x.get("art") == art]
    if not e: continue
    zusatz = ""
    if art == "aufwachen":
        zusatz = " (" + ", ".join(f"{g}: {sum(1 for x in e if x.get('grund') == g)}" for g in sorted({x.get('grund') for x in e})) + ")"
    if art == "begruessung":
        zusatz = f" (mit Namen: {sum(1 for x in e if x.get('bekannt'))}, nach dem Aufwachen: {sum(1 for x in e if x.get('nach_aufwachen'))})"
    if art == "beruehrung":
        zusatz = " (" + ", ".join(f"{g}: {sum(1 for x in e if x.get('geste') == g)}" for g in sorted({x.get('geste') for x in e})) + ")"
    print(f"  {art:12s} {len(e)}×{zusatz}")
