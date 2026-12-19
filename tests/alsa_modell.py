"""Modell von aplay -B 200000 an einem ALSA-Gerät: liest 50-ms-Stücke aus der Leitung, Puffer 200 ms, Start bei vollem Puffer,
läuft der Puffer im Betrieb leer: underrun; aplay merkt es beim nächsten Schreiben, bereitet neu vor, Start wieder bei vollem Puffer."""
def alsa_modell(schreiben, ende, sr=24000, puffer_s=0.2, schritt=0.001):
    """schreiben: [(t, n_abtastwerte)], ende: Zeit von stdin.close(). → {"start": t des ersten Tons, "underruns": [(t, ms seit Start)],
    "stille_s": Summe der Lücken, "fertig": t des letzten Tons}"""
    puffer, stueck = int(sr * puffer_s), int(sr * puffer_s / 4)
    w = sorted(schreiben); k = 0
    leitung = 0            # Abtastwerte in der Leitung (vom Programm geschrieben, von aplay noch nicht gelesen)
    hat = 0                # von aplay gelesen, wartet auf ein volles 50-ms-Stück
    fuell = 0.0            # im ALSA-Puffer
    laeuft, xrun_t, start_t, erster = False, None, None, None
    under, t, zu = [], w[0][0] if w else 0.0, False
    while True:
        while k < len(w) and w[k][0] <= t: leitung += w[k][1]; k += 1
        if not zu and t >= ende and k >= len(w): zu = True
        # aplay: Stück vollmachen, dann in den Puffer (blockiert, wenn kein Platz)
        if hat < stueck and leitung: n = min(stueck - hat, leitung); hat += n; leitung -= n
        if (hat >= stueck or (zu and hat and not leitung)) and fuell + hat <= puffer:
            if xrun_t is not None:                        # aplay merkt den underrun jetzt
                under.append((xrun_t, round(1000 * (t - start_t), 1), round(1000 * (t - xrun_t), 1))); xrun_t = None; laeuft = False
            fuell += hat; hat = 0
        if not laeuft and xrun_t is None and (fuell >= puffer - 1 or (zu and not leitung and not hat and fuell > 0)):
            laeuft, start_t = True, t
            if erster is None: erster = t
        if laeuft and xrun_t is None:
            fuell -= sr * schritt
            if fuell <= 0:
                fuell = 0.0
                if zu and not leitung and not hat: return {"start": erster, "underruns": under, "fertig": t}
                xrun_t = t
        if xrun_t is not None and zu and not leitung and not hat: return {"start": erster, "underruns": under, "fertig": xrun_t}   # leer am Ende: kein underrun
        t += schritt
        if t > ende + 30: return {"start": erster, "underruns": under, "fertig": None}
