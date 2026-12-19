"""OhneAufruftext aus gespraech.py ohne Momos Pakete prüfen: python3 tests/test_aufruftext.py"""
import ast, os, sys
q = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gespraech.py"), encoding="utf-8").read()
raum = {}; exec(ast.unparse([k for k in ast.parse(q).body if getattr(k, "name", "") == "OhneAufruftext"][0]), raum)
AUFRUF = "<tool_call>\n<function=ueberblick>\n<parameter=a>Eins. Zwei.</parameter>\n</function>\n</tool_call>"
FAELLE = [(AUFRUF, ""), ("Hallo! " + AUFRUF + " Und weiter.", "Hallo!  Und weiter."), ("Gut. <tool_call>\n<function=x>", "Gut. "), ("<function=x></function>Ja.", "Ja."),
          ("3 < 4 und <b>fett</b> <", "3 < 4 und <b>fett</b> <"), ("[freude] Hallo.", "[freude] Hallo."), (AUFRUF * 2, "")]
schlecht = 0
for ein, soll in FAELLE:
    for n in (1, 2, 3, 7, 11, 500):
        f = raum["OhneAufruftext"](); ist = "".join(f(ein[i:i + n]) for i in range(0, len(ein), n)) + f("", schluss=True)
        if ist != soll: schlecht += 1; print("FEHLT", n, repr(ein), "→", repr(ist))
print("ALLES GRÜN" if not schlecht else f"{schlecht} FEHLER"); sys.exit(bool(schlecht))
