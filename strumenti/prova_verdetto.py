#!/usr/bin/env python3
"""prova_verdetto.py v1.0 — il verdetto della pagina "Previsione" deve avere gli stessi valori dell'app, prima di pubblicare.
Per ogni previsione in Previsioni/ confronta vento minimo e massimo, raffica e la sua ora calcolati da
fd_previsione.sintesi_pagina (pagina) con quelli di build_site.sintesi (app); se il file contiene gia' i valori
della pagina (fd_previsione >= 1.62) controlla anche quelli salvati.
Uso (dalla radice del repository): python3 strumenti/prova_verdetto.py
"""
import datetime as dt, glob, json, os, sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)
import build_site as BS          # noqa: E402
import fd_previsione as FP       # noqa: E402


def versione(P):
    return tuple(int(x) for x in str(P.get("versione") or "0").split("."))


def differenze(P, S):
    """Elenco delle differenze tra i valori della pagina (S) e quelli dell'app per la previsione P."""
    app = BS.sintesi(P, dt.datetime.strptime(P["titolo"].split()[-1], "%d/%m/%Y").date())
    R = S.get("raffica") or {}
    coppie = [("vento minimo", S["vento"]["min"], app["vento_min"]), ("vento massimo", S["vento"]["max"], app["vento_max"]),
              ("raffica", R.get("kn"), app["raff_max"])]
    out = [f"{n}: pagina {a}, app {b}" for n, a, b in coppie if a != b]
    if R and not any(f"{o['ora']}:00" == R.get("ora") and o["raff"] == R.get("kn") for o in app["ore"]):
        out.append(f"ora della raffica: {R.get('ora')} non corrisponde al valore {R.get('kn')}")
    if "zona" in R:
        out.append("raffica con il nome di una zona di calcolo")
    return out


def main():
    errori, n = [], 0
    for f in sorted(glob.glob(os.path.join(RADICE, "Previsioni", "previsione_*.json"))):
        P = json.load(open(f, encoding="utf-8"))
        if not (P.get("striscia") or {}).get("ore") or "vento" not in P:
            continue
        n += 1
        prove = [FP.sintesi_pagina(P)]
        if versione(P) >= (1, 62):
            if not P.get("sintesi"):
                errori.append(f"{os.path.basename(f)}: mancano i valori del verdetto")
            else:
                prove.append(P["sintesi"])
        errori += sorted({f"{os.path.basename(f)}: {d}" for S in prove for d in differenze(P, S)})
    if not n:
        errori.append("nessuna previsione da controllare")
    print(f"Prova del verdetto: {n} previsioni, {len(errori)} errori")
    for e in errori[:20]:
        print("  " + e)
    sys.exit(1 if errori else 0)


if __name__ == "__main__":
    main()
