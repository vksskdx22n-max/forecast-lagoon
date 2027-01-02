#!/usr/bin/env python3
"""controlla_dirette.py v1.2 — sentinella dei dati in diretta e delle allerte (a ogni giro, dopo la pubblicazione).
Legge il Worker: /adesso (vento, livello, onda, pressione), /allerta/stato e i dati aperti del vento usati dalle allerte.
Il blocco anti-bot delle letture programmate non e' un errore: le allerte usano i dati aperti, che qui vengono controllati.
Onda ferma alla fonte (pagina della Piattaforma aggiornata ma senza altezza significativa): solo avviso, non errore.
v1.2: se una stazione di zona e' ferma ma /adesso usa il ripiego (campo "ripiego", Worker 2.25) e' solo un avviso;
e' errore se il ripiego non c'e' o e' fermo anch'esso. Le allerte restano sulle sole stazioni di zona: se i dati aperti di una
stazione di zona sono fermi, e' errore, salvo quella gia' coperta dal ripiego in /adesso (avviso: allerte senza misure).
Esce con errore se manca qualcosa: il giro risulta fallito, il sito resta pubblicato. La visibilita' non e' controllata.
"""
import datetime as dt, json, re, subprocess, sys, time

URL = "https://fd-cpsm-proxy.ennioweb.workers.dev"
ZONE = (("nord", "Nord"), ("centro", "Centro"), ("sud", "Sud"))
STAZIONI_ALLERTE = {"1028": "Laguna Nord", "1038": "Diga Sud Lido", "1032": "Malamocco Porto", "1021": "Piattaforma",
                    "1024": "Diga Sud Chioggia", "1033": "Chioggia Porto"}
VECCHI_MIN = 60                 # dati aperti del vento piu' vecchi: allerte senza misure
TENTATIVI, PAUSA = 3, 20
ONDA_VECCHIA_MIN = 45           # come il Worker
PAGINA_VECCHIA_MIN = 60         # pagina della Piattaforma piu' vecchia: non prova nulla


def leggi_testo(percorso):
    r = subprocess.run(["curl", "-s", "--compressed", "-m", "30", URL + percorso], capture_output=True, text=True)
    return r.stdout


def leggi(percorso):
    try:
        return json.loads(leggi_testo(percorso))
    except ValueError:
        return None


def onda_ferma_alla_fonte(html, adesso):
    """Ritorna True solo se e' provato: pagina aggiornata, colonna "Alt. sign" presente e vuota (o -999)
    in tutte le righe degli ultimi 45 minuti. In ogni caso dubbio (pagina anti-bot, vecchia, diversa) False."""
    testa, separa, corpo = (html or "").partition("</thead>")
    colonne = [re.sub(r"<[^>]+>", " ", h) for h in re.findall(r"<th[^>]*>([\s\S]*?)</th>", testa)]
    i = next((n for n, h in enumerate(colonne) if re.search(r"Alt\.\s*sign", h, re.I)), None)
    if not separa or i is None:
        return False
    righe = []
    for tr in re.findall(r"<tr>([\s\S]*?)</tr>", corpo):
        c = [re.sub(r"<[^>]*>", "", x).strip() for x in re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr)]
        try:                                      # data in ora solare (UTC+1)
            t = dt.datetime.strptime(c[0][:16], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone(dt.timedelta(hours=1)))
            righe.append((t, c[i]))
        except (IndexError, ValueError):
            continue
    if not righe or (adesso - max(t for t, _ in righe)).total_seconds() > PAGINA_VECCHIA_MIN * 60:
        return False
    recenti = [v for t, v in righe if (adesso - t).total_seconds() <= ONDA_VECCHIA_MIN * 60]
    if len(recenti) < 3:
        return False

    def manca(v):
        if not v:
            return True
        try:
            return float(v.replace(",", ".")) < 0
        except ValueError:
            return False
    return all(manca(v) for v in recenti)


def esamina(scarica, adesso, pagina=leggi_testo, avvisi=None):
    errori = []
    J = scarica("/adesso")
    coperte = set()                               # stazioni di zona sostituite in /adesso dal ripiego
    if isinstance(J, dict):
        for z in (J.get("zone") or {}).values():
            if (z or {}).get("ripiego", {}).get("vento") and z.get("stazione_originale"):
                coperte.add(z["stazione_originale"])
    if not isinstance(J, dict) or "zone" not in J:
        errori.append("Dati in diretta: il Worker non risponde a /adesso")
    else:
        for k, nome in ZONE:
            z = (J["zone"] or {}).get(k) or {}
            rip = z.get("ripiego") or {}
            if not z.get("disponibile"):
                errori.append(f"Dati in diretta: vento {nome} non disponibile")
            elif rip.get("vento") and avvisi is not None:
                avvisi.append(f"Dati in diretta: vento {nome} da {rip['vento']} (stazione di zona ferma)")
            if not (z.get("livello") or {}).get("disponibile"):
                errori.append(f"Dati in diretta: marea {nome} non disponibile")
            elif rip.get("livello") and avvisi is not None:
                avvisi.append(f"Dati in diretta: marea {nome} da {rip['livello']} (stazione di zona ferma)")
        for k, nome in (("onda", "onda"), ("pressione", "pressione")):
            if not (J.get(k) or {}).get("disponibile"):
                if k == "onda" and avvisi is not None and onda_ferma_alla_fonte(pagina("/misure/Piattaforma"), adesso):
                    avvisi.append("Dati in diretta: onda ferma alla fonte (Piattaforma CNR senza misura)")
                else:
                    errori.append(f"Dati in diretta: {nome} non disponibile")
    S = scarica("/allerta/stato")
    if not isinstance(S, dict) or not S.get("versione"):
        errori.append("Allerte: stato non leggibile")
    V = scarica("/vento")
    if not isinstance(V, list):
        errori.append("Allerte: dati aperti del vento non leggibili")
    else:
        ferme = []
        for ident, nome in STAZIONI_ALLERTE.items():
            x = next((r for r in V if str(r.get("ID_stazione")) == ident), None)
            try:                                  # data in ora solare (UTC+1)
                t = dt.datetime.strptime(x["data"][:16], "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone(dt.timedelta(hours=1)))
                vecchio = not x.get("valore") or (adesso - t).total_seconds() > VECCHI_MIN * 60
            except (TypeError, KeyError, ValueError):
                vecchio = True
            if vecchio:
                ferme.append(nome)
        coperte_ferme = [n for n in ferme if any(n in c for c in coperte)]
        ferme = [n for n in ferme if n not in coperte_ferme]
        if coperte_ferme and avvisi is not None:
            avvisi.append("Allerte: dati aperti del vento fermi per " + ", ".join(coperte_ferme) + " (allerte senza misure; /adesso usa il ripiego)")
        elif coperte_ferme:
            ferme += coperte_ferme
        if ferme:
            errori.append("Allerte: dati aperti del vento fermi o assenti per " + ", ".join(ferme))
    return errori


def controlla(scarica=leggi, orologio=lambda: dt.datetime.now(dt.timezone.utc), pausa=PAUSA,
              pagina=leggi_testo, avvisi=None):
    """Un errore vale solo se resta fino all'ultimo tentativo."""
    for i in range(TENTATIVI):
        if avvisi is not None:
            avvisi.clear()                    # valgono quelli dell'ultimo tentativo
        errori = esamina(scarica, orologio(), pagina, avvisi)
        if not errori:
            break
        if i < TENTATIVI - 1:
            time.sleep(pausa)
    return errori


if __name__ == "__main__":
    A = []
    E = controlla(avvisi=A)
    for a in A:
        print("::warning::" + a)
    for e in E:
        print("::error::" + e)
    print(f"controlla_dirette: {len(E)} problemi" if E else "controlla_dirette: dati in diretta e allerte regolari")
    sys.exit(1 if E else 0)
